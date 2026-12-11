"""Pruebas funcionales y de seguridad contra el sistema desplegado.

Requisitos: el sistema levantado (docker compose up) y los secretos generados.
Ejecutar:   pytest -v pruebas/test_integracion.py

Cada prueba indica entre corchetes la amenaza STRIDE que comprueba.
"""
import base64
import json
import secrets
import socket
import ssl
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from cliente_oidc import BASE, CA, CONTEXTO_TLS, cliente_api, obtener_token

LUCIA = "a0000000-0000-4000-8000-000000000003"


@pytest.fixture(scope="module")
def tokens():
    resultado = {}
    # Los responsables de las pruebas tienen el TOTP preconfigurado; ana.admin y
    # carlos.encargado se reservan para la demo con el QR en el móvil.
    for u in ["lucia.empleada", "prueba.encargado", "prueba.admin", "ines.auditora", "marta.otra"]:
        resultado[u] = obtener_token(u)
        time.sleep(1)  # respetamos el límite de peticiones del login en el gateway
    return resultado


def api(tokens, usuario=None):
    return cliente_api(tokens[usuario] if usuario else None)


def fichar_lo_que_toque(c: httpx.Client) -> dict:
    estado = c.get("/api/v1/fichajes/estado").json()
    r = c.post("/api/v1/fichajes", json={"tipo": estado["acciones_permitidas"][0]})
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------- Spoofing
def test_sin_token_401(tokens):
    """[S] Sin token no se accede a ninguna API."""
    assert api(tokens).get("/api/v1/fichajes/estado").status_code == 401
    assert api(tokens).get("/api/v1/empleados").status_code == 401


def test_token_con_carga_modificada_401(tokens):
    """[S/T] Cambiar el rol dentro del JWT invalida la firma."""
    cab, carga, firma = tokens["lucia.empleada"].split(".")
    datos = json.loads(base64.urlsafe_b64decode(carga + "=" * (-len(carga) % 4)))
    datos["realm_access"]["roles"] = ["administrador"]
    nueva = base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()
    r = cliente_api(f"{cab}.{nueva}.{firma}").get("/api/v1/empleados")
    assert r.status_code == 401


def test_token_alg_none_401(tokens):
    """[S] Un token sin firma (alg: none) se rechaza."""
    cab = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    carga = tokens["lucia.empleada"].split(".")[1]
    assert cliente_api(f"{cab}.{carga}.").get("/api/v1/fichajes/estado").status_code == 401


def test_mfa_obligatorio_para_encargado():
    """[S] Un encargado no obtiene token solo con la contraseña."""
    with pytest.raises(PermissionError, match="segundo factor"):
        obtener_token("prueba.encargado", con_totp=False)


@pytest.mark.parametrize("usuario", ["ana.admin", "carlos.encargado"])
def test_responsable_sin_totp_debe_configurarlo(usuario):
    """[S] Un responsable sin doble factor no entra: o configura el TOTP (QR) o, si ya lo tiene, se le pide."""
    with pytest.raises(PermissionError, match="configurar el doble factor|segundo factor"):
        obtener_token(usuario, con_totp=False)


def test_contrasena_incorrecta_rechazada():
    """[S] Credenciales erróneas no dan token."""
    with pytest.raises(PermissionError):
        obtener_token("lucia.empleada", clave="no-es-la-clave-123")


# ------------------------------------------------------- Elevation of privilege
@pytest.mark.parametrize("metodo,ruta,cuerpo", [
    ("GET", "/api/v1/empleados", None),
    ("POST", "/api/v1/empleados", {"nombre": "X", "apellidos": "Y", "email": "x@empresa-demo.es", "rol": "administrador"}),
    ("GET", "/api/v1/auditoria/verificacion", None),
    ("GET", "/api/v1/fichajes", None),
    ("POST", "/api/v1/correcciones/1/resolver", {"aprobar": True}),
])
def test_empleado_no_accede_a_funciones_de_otros_roles(tokens, metodo, ruta, cuerpo):
    """[E] Control de acceso por rol en el servidor (RBAC)."""
    r = api(tokens, "lucia.empleada").request(metodo, ruta, json=cuerpo)
    assert r.status_code == 403


def test_auditor_es_solo_lectura(tokens):
    """[E] La auditora no puede fichar ni dar altas."""
    c = api(tokens, "ines.auditora")
    assert c.post("/api/v1/fichajes", json={"tipo": "entrada"}).status_code == 403
    assert c.post(f"/api/v1/empleados/{LUCIA}/baja").status_code == 403


# ---------------------------------------------------------------- Tampering
def test_no_se_puede_elegir_la_hora_ni_fichar_por_otro(tokens):
    """[T] Campos extra (momento, empleado_id) se rechazan con 422."""
    r = api(tokens, "lucia.empleada").post("/api/v1/fichajes", json={
        "tipo": "entrada", "momento": "2026-01-01T08:00:00Z", "empleado_id": str(uuid.uuid4())})
    assert r.status_code == 422


def test_transiciones_invalidas_409(tokens):
    """[T] No se puede registrar un tipo de fichaje que no toca."""
    c = api(tokens, "lucia.empleada")
    estado = c.get("/api/v1/fichajes/estado").json()
    prohibido = next(t for t in ["entrada", "pausa", "reanudacion", "salida"] if t not in estado["acciones_permitidas"])
    assert c.post("/api/v1/fichajes", json={"tipo": prohibido}).status_code == 409


def test_fichar_devuelve_hora_del_servidor_y_huella(tokens):
    """[R] Cada fichaje lleva hora del servidor y huella HMAC de 64 hex."""
    antes = datetime.now(timezone.utc)
    f = fichar_lo_que_toque(api(tokens, "lucia.empleada"))
    momento = datetime.fromisoformat(f["momento"])
    assert abs((momento - antes).total_seconds()) < 30
    assert len(f["hash"]) == 64


# ------------------------------------------------------ Information disclosure
def test_aislamiento_entre_empresas(tokens):
    """[I] Marta (otra empresa) no ve fichajes ni puede pedir correcciones de Lucía."""
    f = fichar_lo_que_toque(api(tokens, "lucia.empleada"))
    marta = api(tokens, "marta.otra")
    mios = marta.get("/api/v1/fichajes/mios?dias=31").json()
    assert all(x["empleado_id"] != LUCIA for x in mios)
    r = marta.post("/api/v1/correcciones", json={
        "registro_id": f["id"], "momento_propuesto": datetime.now(timezone.utc).isoformat(), "motivo": "intento ajeno"})
    assert r.status_code == 404


def test_listado_de_plantilla_no_expone_dni(tokens):
    """[I] El listado de empleados no incluye el DNI (minimización)."""
    empleados = api(tokens, "prueba.admin").get("/api/v1/empleados").json()
    assert empleados and all("dni" not in e and "dni_cifrado" not in e for e in empleados)


def test_consola_admin_keycloak_no_accesible(tokens):
    """[I/E] La consola de administración de Keycloak no está publicada."""
    with httpx.Client(verify=CONTEXTO_TLS) as c:
        assert c.get(f"{BASE}/auth/admin/").status_code == 403
        assert c.get(f"{BASE}/auth/realms/master/").status_code == 403


def test_cabeceras_de_seguridad(tokens):
    """[I] HSTS, CSP, anti-clickjacking y no-store en la API."""
    with httpx.Client(verify=CONTEXTO_TLS) as c:
        h = c.get(f"{BASE}/").headers
        assert "max-age=31536000" in h["strict-transport-security"]
        assert "default-src 'self'" in h["content-security-policy"]
        assert h["x-frame-options"] == "DENY"
    assert api(tokens, "lucia.empleada").get("/api/v1/fichajes/estado").headers["cache-control"] == "no-store"


def test_tls_antiguo_rechazado():
    """[I] El gateway solo acepta TLS 1.3."""
    host = BASE.split("://")[1].split("/")[0]
    contexto = ssl.create_default_context(cafile=CA)
    contexto.maximum_version = ssl.TLSVersion.TLSv1_2
    with pytest.raises(ssl.SSLError):
        with socket.create_connection((host.split(":")[0], int(host.split(":")[1]) if ":" in host else 443)) as s:
            with contexto.wrap_socket(s, server_hostname=host.split(":")[0]):
                pass


# ------------------------------------------- Correcciones y separación de funciones
def test_flujo_de_correccion_completo(tokens):
    """[R/T] El empleado pide, el encargado aprueba y el original sigue intacto."""
    lucia = api(tokens, "lucia.empleada")
    original = fichar_lo_que_toque(lucia)
    propuesta = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    s = lucia.post("/api/v1/correcciones", json={
        "registro_id": original["id"], "momento_propuesto": propuesta, "motivo": "Llegué antes y olvidé fichar"})
    assert s.status_code == 201, s.text
    r = api(tokens, "prueba.encargado").post(f"/api/v1/correcciones/{s.json()['id']}/resolver", json={"aprobar": True})
    assert r.status_code == 200 and r.json()["estado"] == "aprobada"
    registros = lucia.get("/api/v1/fichajes/mios").json()
    assert any(x["id"] == original["id"] and x["momento"] == original["momento"] for x in registros)
    assert any(x["tipo"] == "correccion" and x["corrige_a"] == original["id"] for x in registros)


def test_encargado_no_aprueba_sus_propias_correcciones(tokens):
    """[E/R] Separación de funciones."""
    encargado = api(tokens, "prueba.encargado")
    f = fichar_lo_que_toque(encargado)
    s = encargado.post("/api/v1/correcciones", json={
        "registro_id": f["id"], "momento_propuesto": datetime.now(timezone.utc).isoformat(), "motivo": "Prueba propia"})
    assert s.status_code == 201
    assert encargado.post(f"/api/v1/correcciones/{s.json()['id']}/resolver", json={"aprobar": True}).status_code == 403


# ---------------------------------------------------------------- Auditoría
def test_verificacion_de_integridad(tokens):
    """[T/R] La auditora verifica que la cadena de la empresa está íntegra."""
    r = api(tokens, "ines.auditora").get("/api/v1/auditoria/verificacion")
    assert r.status_code == 200
    assert r.json()["integra"] is True and r.json()["total_registros"] > 0


# ------------------------------------------------------- Alta y baja (ciclo de vida)
def test_alta_primer_acceso_y_baja_con_corte_inmediato(tokens):
    """[S/E] Alta por invitación, cambio obligatorio de contraseña y baja con revocación instantánea."""
    admin = api(tokens, "prueba.admin")
    correo = f"prueba.{secrets.token_hex(3)}@eventosdelsur-demo.es"
    alta = admin.post("/api/v1/empleados", json={
        "nombre": "Prueba", "apellidos": "Integración", "email": correo, "rol": "empleado", "dni": "12345678Z"})
    assert alta.status_code == 201, alta.text
    datos = alta.json()
    with pytest.raises(PermissionError, match="cambiar la contraseña"):
        obtener_token(correo, clave=datos["clave_temporal"])
    token = obtener_token(correo, clave=datos["clave_temporal"], nueva_clave=f"Nueva-{secrets.token_urlsafe(12)}")
    nuevo = cliente_api(token)
    perfil = nuevo.get("/api/v1/empleados/yo").json()
    assert perfil["dni"] == "12345678Z"          # descifrado solo para el propio empleado
    assert nuevo.get("/api/v1/fichajes/estado").status_code == 200

    assert admin.post(f"/api/v1/empleados/{datos['empleado']['id']}/baja").status_code == 200
    # El token que ya tenía deja de valer al instante, aunque aún no haya caducado.
    assert nuevo.get("/api/v1/fichajes/estado").status_code == 401


# ---------------------------------------------------------- Denial of service
def test_limite_de_peticiones():
    """[D] El gateway corta ráfagas de peticiones (429)."""
    with httpx.Client(verify=CONTEXTO_TLS) as c:
        codigos = [c.get(f"{BASE}/api/v1/fichajes/estado").status_code for _ in range(120)]
    assert 429 in codigos


def test_cuerpo_demasiado_grande(tokens):
    """[D] Peticiones de más de 64 KB se rechazan en el gateway."""
    time.sleep(3)  # dejamos que se recupere el límite de la prueba anterior
    r = api(tokens, "lucia.empleada").post("/api/v1/correcciones", content=b"x" * 70000,
                                          headers={"Content-Type": "application/json"})
    assert r.status_code == 413

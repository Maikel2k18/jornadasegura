"""Cliente de pruebas que inicia sesión como lo haría el navegador.

Sigue el flujo real Authorization Code + PKCE contra Keycloak (formulario de
login y, si el rol lo exige, código TOTP). Así las pruebas no necesitan
habilitar flujos inseguros como el "password grant".
"""
import base64
import ssl
import hashlib
import os
import secrets
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pyotp
from bs4 import BeautifulSoup

BASE = os.environ.get("JS_URL", "https://localhost")
REALM = f"{BASE}/auth/realms/jornadasegura/protocol/openid-connect"
CLIENTE = "jornadasegura-web"
SECRETOS = Path(os.environ.get("JS_SECRETOS", Path(__file__).resolve().parent.parent / "secretos"))
# Certificado de la CA local para validar HTTPS sin desactivar la verificación.
CA = os.environ.get("JS_CA", str(SECRETOS / "certs" / "ca.crt"))
CONTEXTO_TLS = ssl.create_default_context(cafile=CA)


def clave_demo() -> str:
    return (SECRETOS / "clave_demo.txt").read_text().strip()


_ULTIMO_TOTP = Path(os.environ.get("TMPDIR", "/tmp")) / "jornadasegura_totp_usado.json"


def esperar_codigo_nuevo(usuario: str) -> None:
    """Keycloak rechaza reutilizar un código TOTP (anti-replay) y cuenta el intento
    como fallo para el bloqueo por fuerza bruta. Si ya usamos el código de este
    intervalo para ese usuario (aunque sea en otra ejecución), esperamos al siguiente."""
    import json
    usados = json.loads(_ULTIMO_TOTP.read_text()) if _ULTIMO_TOTP.exists() else {}
    intervalo = int(time.time() // 30)
    if usados.get(usuario) == intervalo:
        time.sleep(30.5 - time.time() % 30)
        intervalo = int(time.time() // 30)
    usados[usuario] = intervalo
    _ULTIMO_TOTP.write_text(json.dumps(usados))


def codigo_totp() -> str:
    # Keycloak guarda el secreto TOTP como texto y lo entrega a la app de
    # autenticación codificado en Base32: hacemos lo mismo para generar el código.
    bruto = (SECRETOS / "otp_demo.txt").read_text().strip().encode()
    return pyotp.TOTP(base64.b32encode(bruto).decode()).now()


def _formulario(html: str, id_form: str) -> str:
    form = BeautifulSoup(html, "html.parser").find("form", id=id_form)
    if form is None:
        raise RuntimeError(f"No aparece el formulario {id_form}")
    return form["action"]


def _seguir_keycloak(http: httpx.Client, r: httpx.Response) -> httpx.Response:
    """Sigue las redirecciones internas de Keycloak (acciones requeridas) pero se
    detiene en la redirección final a la aplicación, que lleva el código."""
    while r.status_code == 302 and "/auth/realms/" in r.headers["Location"]:
        r = http.get(r.headers["Location"])
    return r


def obtener_token(usuario: str, clave: str | None = None, con_totp: bool = True,
                  nueva_clave: str | None = None) -> str:
    verificador = secrets.token_urlsafe(64)
    reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    estado = secrets.token_urlsafe(16)
    with httpx.Client(verify=CONTEXTO_TLS, follow_redirects=False, timeout=15) as http:
        r = http.get(f"{REALM}/auth", params={
            "client_id": CLIENTE, "response_type": "code", "scope": "openid",
            "redirect_uri": f"{BASE}/", "state": estado,
            "code_challenge": reto, "code_challenge_method": "S256",
        })
        r = _seguir_keycloak(http, http.post(_formulario(r.text, "kc-form-login"),
                             data={"username": usuario, "password": clave or clave_demo()}))
        if r.status_code == 200 and "kc-totp-settings-form" in r.text:
            # Responsable sin doble factor todavía: Keycloak le enseña el QR para configurarlo.
            raise PermissionError("Keycloak exige configurar el doble factor (muestra el QR)")
        if r.status_code == 200 and "kc-otp-login-form" in r.text:
            if not con_totp:
                raise PermissionError("Keycloak exige el segundo factor")
            esperar_codigo_nuevo(usuario)
            r = _seguir_keycloak(http, http.post(_formulario(r.text, "kc-otp-login-form"),
                                                 data={"otp": codigo_totp()}))
        if r.status_code == 200 and "kc-passwd-update-form" in r.text:
            # Primer acceso con contraseña temporal: Keycloak obliga a cambiarla.
            if not nueva_clave:
                raise PermissionError("Keycloak exige cambiar la contraseña temporal")
            r = _seguir_keycloak(http, http.post(_formulario(r.text, "kc-passwd-update-form"),
                                 data={"password-new": nueva_clave, "password-confirm": nueva_clave}))
        if r.status_code != 302:
            raise PermissionError(f"Login rechazado para {usuario}")
        destino = parse_qs(urlparse(r.headers["Location"]).query)
        assert destino["state"][0] == estado, "El state no coincide (posible CSRF)"
        r = http.post(f"{REALM}/token", data={
            "grant_type": "authorization_code", "client_id": CLIENTE, "code": destino["code"][0],
            "redirect_uri": f"{BASE}/", "code_verifier": verificador,
        })
        r.raise_for_status()
        return r.json()["access_token"]


def cliente_api(token: str | None) -> httpx.Client:
    cabeceras = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(base_url=BASE, verify=CONTEXTO_TLS, headers=cabeceras, timeout=15)

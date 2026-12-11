"""Microservicio Fichajes: registro inmutable de la jornada laboral."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from comun.aplicacion import crear_aplicacion
from comun.bd import transaccion_empresa
from comun.configuracion import leer_secreto
from comun.seguridad import Usuario, requiere_roles

from .cadena import HASH_INICIAL, calcular_hash, verificar_cadena
from .esquemas import (EstadoJornada, Fichaje, NuevaSolicitud, NuevoFichaje, Resolucion,
                       Solicitud, TipoFichaje, Verificacion)

app = crear_aplicacion("JornadaSegura · Fichajes", "Registro de jornada con hash encadenado")

# Transiciones válidas: evita fichajes sin sentido (dos entradas seguidas, una
# salida sin entrada...) que luego invalidarían el cálculo de horas.
TRANSICIONES: dict[str | None, list[TipoFichaje]] = {
    None: [TipoFichaje.entrada],
    "salida": [TipoFichaje.entrada],
    "entrada": [TipoFichaje.pausa, TipoFichaje.salida],
    "reanudacion": [TipoFichaje.pausa, TipoFichaje.salida],
    "pausa": [TipoFichaje.reanudacion, TipoFichaje.salida],
}

COLUMNAS = ("id, empleado_id, tipo::text AS tipo, momento, corrige_a, momento_corregido, "
            "motivo, registrado_por, hash")

_clave_hmac: bytes | None = None


def clave_hmac() -> bytes:
    global _clave_hmac
    if _clave_hmac is None:
        _clave_hmac = leer_secreto("HMAC_CLAVE").encode()
    return _clave_hmac


def _ultimo_fichaje(conexion, empleado_id: uuid.UUID):
    # Las correcciones no cambian el estado actual: solo cuentan los fichajes normales.
    return conexion.execute(text(
        f"SELECT {COLUMNAS} FROM registros WHERE empleado_id = :e AND tipo <> 'correccion' "
        "ORDER BY id DESC LIMIT 1"), {"e": empleado_id}).mappings().first()


def _insertar_registro(conexion, usuario: Usuario, *, empleado_id: uuid.UUID, tipo: str,
                       corrige_a: int | None = None, momento_corregido: datetime | None = None,
                       motivo: str | None = None):
    """Inserta un registro enlazándolo con el último de la empresa."""
    # Bloqueo por empresa durante la transacción: dos fichajes simultáneos de la
    # misma empresa se encadenan uno detrás de otro en vez de colgar del mismo anterior.
    conexion.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:e, 0))"),
                     {"e": str(usuario.empresa_id)})
    anterior = conexion.execute(text(
        "SELECT hash FROM registros ORDER BY id DESC LIMIT 1")).scalar() or HASH_INICIAL
    # La hora sale del reloj del servidor de base de datos, nunca del cliente.
    momento = conexion.execute(text("SELECT clock_timestamp()")).scalar()
    huella = calcular_hash(
        clave_hmac(), empresa_id=usuario.empresa_id, empleado_id=empleado_id, tipo=tipo,
        momento=momento, corrige_a=corrige_a, momento_corregido=momento_corregido,
        motivo=motivo, registrado_por=usuario.id, hash_anterior=anterior,
    )
    return conexion.execute(text(
        "INSERT INTO registros (empresa_id, empleado_id, tipo, momento, corrige_a, "
        "momento_corregido, motivo, registrado_por, hash_anterior, hash) "
        "VALUES (:empresa, :empleado, :tipo, :momento, :corrige_a, :momento_corregido, "
        ":motivo, :registrado_por, :anterior, :hash) "
        f"RETURNING {COLUMNAS}"),
        {"empresa": usuario.empresa_id, "empleado": empleado_id, "tipo": tipo,
         "momento": momento, "corrige_a": corrige_a, "momento_corregido": momento_corregido,
         "motivo": motivo, "registrado_por": usuario.id, "anterior": anterior, "hash": huella},
    ).mappings().one()


# ------------------------------------------------------------------ fichar
@app.post("/api/v1/fichajes", response_model=Fichaje, status_code=status.HTTP_201_CREATED)
def fichar(datos: NuevoFichaje, usuario: Usuario = Depends(requiere_roles("empleado", "encargado"))):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        ultimo = _ultimo_fichaje(conexion, usuario.id)
        permitidas = TRANSICIONES[ultimo["tipo"] if ultimo else None]
        if datos.tipo not in permitidas:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"No puedes registrar '{datos.tipo.value}' ahora mismo")
        # El empleado siempre ficha para sí mismo: el id sale del token, no del cuerpo.
        return _insertar_registro(conexion, usuario, empleado_id=usuario.id, tipo=datos.tipo.value)


@app.get("/api/v1/fichajes/estado", response_model=EstadoJornada)
def estado(usuario: Usuario = Depends(requiere_roles("empleado", "encargado"))):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        ultimo = _ultimo_fichaje(conexion, usuario.id)
    return EstadoJornada(ultimo=ultimo, acciones_permitidas=TRANSICIONES[ultimo["tipo"] if ultimo else None])


@app.get("/api/v1/fichajes/mios", response_model=list[Fichaje])
def mis_fichajes(dias: int = Query(7, ge=1, le=31),
                 usuario: Usuario = Depends(requiere_roles("empleado", "encargado"))):
    desde = datetime.now(timezone.utc) - timedelta(days=dias)
    with transaccion_empresa(usuario.empresa_id) as conexion:
        return conexion.execute(text(
            f"SELECT {COLUMNAS} FROM registros WHERE empleado_id = :e AND momento >= :d "
            "ORDER BY id DESC"), {"e": usuario.id, "d": desde}).mappings().all()


@app.get("/api/v1/fichajes", response_model=list[Fichaje])
def fichajes_empresa(
    empleado_id: uuid.UUID | None = None,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    usuario: Usuario = Depends(requiere_roles("encargado", "administrador", "auditor")),
):
    hasta = hasta or datetime.now(timezone.utc)
    desde = desde or hasta - timedelta(days=7)
    # Rango acotado: evita consultas enormes que tumben el servicio (DoS).
    if hasta - desde > timedelta(days=31) or desde > hasta:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El rango máximo es de 31 días")
    # Sin filtro de empresa en la consulta: lo pone PostgreSQL con RLS.
    with transaccion_empresa(usuario.empresa_id) as conexion:
        return conexion.execute(text(
            f"SELECT {COLUMNAS} FROM registros WHERE momento BETWEEN :d AND :h "
            "AND (CAST(:e AS uuid) IS NULL OR empleado_id = CAST(:e AS uuid)) "
            "ORDER BY id DESC LIMIT 1000"),
            {"d": desde, "h": hasta, "e": str(empleado_id) if empleado_id else None}).mappings().all()


# ------------------------------------------------------------ correcciones
@app.post("/api/v1/correcciones", response_model=Solicitud, status_code=status.HTTP_201_CREATED)
def solicitar_correccion(datos: NuevaSolicitud,
                         usuario: Usuario = Depends(requiere_roles("empleado", "encargado"))):
    if datos.momento_propuesto > datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No se puede proponer una hora futura")
    with transaccion_empresa(usuario.empresa_id) as conexion:
        original = conexion.execute(text(
            "SELECT empleado_id, tipo::text AS tipo FROM registros WHERE id = :id"),
            {"id": datos.registro_id}).mappings().first()
        # Mismo mensaje si no existe o si es de otro: no revelamos qué ids existen.
        if not original or original["empleado_id"] != usuario.id or original["tipo"] == "correccion":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichaje no encontrado")
        pendiente = conexion.execute(text(
            "SELECT 1 FROM solicitudes_correccion WHERE registro_id = :id AND estado = 'pendiente'"),
            {"id": datos.registro_id}).first()
        if pendiente:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ya hay una corrección pendiente para ese fichaje")
        return conexion.execute(text(
            "INSERT INTO solicitudes_correccion (empresa_id, registro_id, empleado_id, momento_propuesto, motivo) "
            "VALUES (:empresa, :registro, :empleado, :momento, :motivo) "
            "RETURNING id, registro_id, empleado_id, momento_propuesto, motivo, estado::text AS estado, "
            "creada_en, resuelta_por, resuelta_en"),
            {"empresa": usuario.empresa_id, "registro": datos.registro_id, "empleado": usuario.id,
             "momento": datos.momento_propuesto, "motivo": datos.motivo}).mappings().one()


@app.get("/api/v1/correcciones", response_model=list[Solicitud])
def listar_correcciones(estado: str = Query("pendiente", pattern="^(pendiente|aprobada|rechazada)$"),
                        usuario: Usuario = Depends(requiere_roles("empleado", "encargado", "administrador"))):
    # Un empleado solo ve sus solicitudes; encargados y administradores, las de la empresa.
    solo_mias = not usuario.tiene_alguno("encargado", "administrador")
    with transaccion_empresa(usuario.empresa_id) as conexion:
        return conexion.execute(text(
            "SELECT s.id, s.registro_id, s.empleado_id, s.momento_propuesto, s.motivo, s.estado::text AS estado, "
            "s.creada_en, s.resuelta_por, s.resuelta_en, r.tipo::text AS tipo_original, r.momento AS momento_original "
            "FROM solicitudes_correccion s JOIN registros r ON r.id = s.registro_id "
            "WHERE s.estado = CAST(:estado AS jornada.estado_solicitud) "
            "AND (NOT :solo_mias OR s.empleado_id = :yo) ORDER BY s.id DESC LIMIT 200"),
            {"estado": estado, "solo_mias": solo_mias, "yo": usuario.id}).mappings().all()


@app.post("/api/v1/correcciones/{solicitud_id}/resolver", response_model=Solicitud)
def resolver_correccion(solicitud_id: int, datos: Resolucion,
                        usuario: Usuario = Depends(requiere_roles("encargado", "administrador"))):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        solicitud = conexion.execute(text(
            "SELECT * FROM solicitudes_correccion WHERE id = :id AND estado = 'pendiente' FOR UPDATE"),
            {"id": solicitud_id}).mappings().first()
        if not solicitud:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitud no encontrada o ya resuelta")
        # Separación de funciones: nadie aprueba sus propias correcciones.
        if solicitud["empleado_id"] == usuario.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes resolver tus propias correcciones")
        if datos.aprobar:
            # El original no se toca: la corrección es un registro NUEVO enlazado a él.
            _insertar_registro(conexion, usuario, empleado_id=solicitud["empleado_id"], tipo="correccion",
                               corrige_a=solicitud["registro_id"],
                               momento_corregido=solicitud["momento_propuesto"], motivo=solicitud["motivo"])
        try:
            return conexion.execute(text(
                "UPDATE solicitudes_correccion SET estado = CAST(:estado AS jornada.estado_solicitud), "
                "resuelta_por = :yo, resuelta_en = now() WHERE id = :id "
                "RETURNING id, registro_id, empleado_id, momento_propuesto, motivo, estado::text AS estado, "
                "creada_en, resuelta_por, resuelta_en"),
                {"estado": "aprobada" if datos.aprobar else "rechazada", "yo": usuario.id,
                 "id": solicitud_id}).mappings().one()
        except IntegrityError:
            raise HTTPException(status.HTTP_409_CONFLICT, "No se pudo resolver la solicitud")


# --------------------------------------------------------------- auditoría
@app.get("/api/v1/auditoria/verificacion", response_model=Verificacion)
def verificar_integridad(usuario: Usuario = Depends(requiere_roles("administrador", "auditor"))):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        filas = conexion.execute(text(
            "SELECT id, empresa_id, empleado_id, tipo::text AS tipo, momento, corrige_a, "
            "momento_corregido, motivo, registrado_por, hash_anterior, hash FROM registros ORDER BY id"))
        resultado = verificar_cadena(clave_hmac(), filas)
    return Verificacion(
        integra=resultado.integra, total_registros=resultado.total,
        primer_registro_alterado=resultado.primer_registro_alterado,
        motivo=resultado.motivo, verificado_en=datetime.now(timezone.utc),
    )

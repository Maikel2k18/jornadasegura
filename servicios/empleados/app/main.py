"""Microservicio Empleados: empresas, centros de trabajo y plantilla."""
import json
import logging
import uuid
from datetime import datetime
from enum import Enum

from fastapi import Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from comun.aplicacion import crear_aplicacion
from comun.bd import transaccion_empresa
from comun.configuracion import leer_secreto
from comun.seguridad import Usuario, requiere_roles, usuario_actual, verificador

from .keycloak_admin import AdminKeycloak, ErrorKeycloak

app = crear_aplicacion("JornadaSegura · Empleados", "Empresas, centros y plantilla")
registro = logging.getLogger("empleados")

_admin_kc: AdminKeycloak | None = None
_clave_cifrado: str | None = None


def admin_kc() -> AdminKeycloak:
    global _admin_kc
    if _admin_kc is None:
        _admin_kc = AdminKeycloak()
    return _admin_kc


def clave_cifrado() -> str:
    global _clave_cifrado
    if _clave_cifrado is None:
        _clave_cifrado = leer_secreto("CIFRADO_CLAVE")
    return _clave_cifrado


class Rol(str, Enum):
    empleado = "empleado"
    encargado = "encargado"
    administrador = "administrador"
    auditor = "auditor"


class Empleado(BaseModel):
    id: uuid.UUID
    nombre: str
    apellidos: str
    email: str
    rol: str
    centro_id: uuid.UUID | None
    centro: str | None = None
    activo: bool
    alta_en: datetime
    baja_en: datetime | None = None


class Perfil(Empleado):
    empresa: str
    dni: str | None = None


class Centro(BaseModel):
    id: uuid.UUID
    nombre: str
    direccion: str | None


class NuevoEmpleado(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre: str = Field(min_length=1, max_length=80, pattern=r"^[\w' .-]+$")
    apellidos: str = Field(min_length=1, max_length=120, pattern=r"^[\w' .-]+$")
    email: EmailStr
    dni: str | None = Field(default=None, pattern=r"^[0-9XYZ][0-9]{7}[A-Z]$")
    rol: Rol
    centro_id: uuid.UUID | None = None

    @field_validator("dni")
    @classmethod
    def letra_dni(cls, valor: str | None) -> str | None:
        # Comprobamos la letra de control: un DNI mal escrito se detecta al darlo de alta.
        if valor is None:
            return valor
        numero = int(valor[:-1].replace("X", "0").replace("Y", "1").replace("Z", "2"))
        if "TRWAGMYFPDXBNJZSQVHLCKE"[numero % 23] != valor[-1]:
            raise ValueError("Letra del DNI/NIE incorrecta")
        return valor


class AltaRealizada(BaseModel):
    empleado: Empleado
    clave_temporal: str
    aviso: str


SELECT_EMPLEADO = ("SELECT e.id, e.nombre, e.apellidos, e.email, e.rol::text AS rol, e.centro_id, "
                   "c.nombre AS centro, e.activo, e.alta_en, e.baja_en "
                   "FROM empleados e LEFT JOIN centros c ON c.id = e.centro_id")


def _auditar(conexion, usuario: Usuario, accion: str, objetivo: uuid.UUID, detalle: dict) -> None:
    conexion.execute(text(
        "INSERT INTO eventos_auditoria (empresa_id, actor_id, accion, objetivo_id, detalle) "
        "VALUES (:e, :a, :accion, :o, CAST(:d AS jsonb))"),
        {"e": usuario.empresa_id, "a": usuario.id, "accion": accion, "o": objetivo, "d": json.dumps(detalle)})


@app.get("/api/v1/empleados/yo", response_model=Perfil)
def mi_perfil(usuario: Usuario = Depends(usuario_actual)):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        fila = conexion.execute(text(
            "SELECT e.id, e.nombre, e.apellidos, e.email, e.rol::text AS rol, e.centro_id, "
            "c.nombre AS centro, e.activo, e.alta_en, e.baja_en, em.nombre AS empresa, "
            "pgp_sym_decrypt(e.dni_cifrado, :clave) AS dni "
            "FROM empleados e JOIN empresas em ON em.id = e.empresa_id "
            "LEFT JOIN centros c ON c.id = e.centro_id WHERE e.id = :id"),
            {"id": usuario.id, "clave": clave_cifrado()}).mappings().first()
    if not fila:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Perfil no encontrado")
    return fila


@app.get("/api/v1/empleados", response_model=list[Empleado])
def listar_empleados(usuario: Usuario = Depends(requiere_roles("encargado", "administrador", "auditor"))):
    # El DNI no sale en el listado (minimización de datos): solo lo ve el propio empleado.
    with transaccion_empresa(usuario.empresa_id) as conexion:
        return conexion.execute(text(f"{SELECT_EMPLEADO} ORDER BY e.activo DESC, e.apellidos")).mappings().all()


@app.get("/api/v1/centros", response_model=list[Centro])
def listar_centros(usuario: Usuario = Depends(usuario_actual)):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        return conexion.execute(text("SELECT id, nombre, direccion FROM centros ORDER BY nombre")).mappings().all()


@app.post("/api/v1/empleados", response_model=AltaRealizada, status_code=status.HTTP_201_CREATED)
def alta_empleado(datos: NuevoEmpleado, usuario: Usuario = Depends(requiere_roles("administrador"))):
    with transaccion_empresa(usuario.empresa_id) as conexion:
        if datos.centro_id and not conexion.execute(
                text("SELECT 1 FROM centros WHERE id = :c"), {"c": datos.centro_id}).first():
            # RLS hace que un centro de otra empresa simplemente "no exista".
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Centro no válido")
        try:
            # La empresa del nuevo usuario es SIEMPRE la del administrador que lo da de alta.
            nuevo_id, temporal = admin_kc().crear_usuario(
                email=datos.email, nombre=datos.nombre, apellidos=datos.apellidos,
                empresa_id=str(usuario.empresa_id), rol=datos.rol.value)
        except ErrorKeycloak as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error))
        try:
            conexion.execute(text(
                "INSERT INTO empleados (id, empresa_id, centro_id, nombre, apellidos, email, dni_cifrado, rol) "
                "VALUES (:id, :empresa, :centro, :nombre, :apellidos, :email, "
                "CASE WHEN CAST(:dni AS text) IS NULL THEN NULL "
                "ELSE pgp_sym_encrypt(CAST(:dni AS text), :clave, 'cipher-algo=aes256') END, "
                "CAST(:rol AS plantilla.rol_usuario))"),
                {"id": nuevo_id, "empresa": usuario.empresa_id, "centro": datos.centro_id,
                 "nombre": datos.nombre, "apellidos": datos.apellidos, "email": datos.email,
                 "dni": datos.dni, "clave": clave_cifrado(), "rol": datos.rol.value})
            _auditar(conexion, usuario, "alta_empleado", uuid.UUID(nuevo_id), {"rol": datos.rol.value})
        except IntegrityError:
            # Si la base de datos rechaza el alta, deshacemos también el usuario de Keycloak
            # para no dejar una cuenta huérfana con acceso.
            admin_kc().eliminar_usuario(nuevo_id)
            raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un empleado con ese correo")
        fila = conexion.execute(text(f"{SELECT_EMPLEADO} WHERE e.id = :id"), {"id": nuevo_id}).mappings().one()
    registro.info("Alta de %s por %s", nuevo_id, usuario.id)
    aviso = "Entrega la contraseña temporal por un canal seguro; se pedirá cambiarla en el primer acceso."
    if datos.rol in (Rol.encargado, Rol.administrador):
        aviso += " Al ser un rol con privilegios, deberá configurar el doble factor (TOTP)."
    return AltaRealizada(empleado=fila, clave_temporal=temporal, aviso=aviso)


@app.post("/api/v1/empleados/{empleado_id}/baja", response_model=Empleado)
def baja_empleado(empleado_id: uuid.UUID, usuario: Usuario = Depends(requiere_roles("administrador"))):
    if empleado_id == usuario.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No puedes darte de baja a ti mismo")
    with transaccion_empresa(usuario.empresa_id) as conexion:
        fila = conexion.execute(text(
            "UPDATE empleados SET activo = false, baja_en = now() WHERE id = :id AND activo "
            "RETURNING id"), {"id": empleado_id}).first()
        if not fila:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Empleado no encontrado o ya dado de baja")
        try:
            admin_kc().desactivar_y_cerrar_sesiones(str(empleado_id))
        except ErrorKeycloak:
            # Si no podemos cortar el acceso en Keycloak, no damos la baja por hecha.
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "No se pudo cortar el acceso; inténtalo de nuevo")
        # Corte inmediato: los tokens que ya tenga (hasta 10 min) dejan de valer en todos los servicios.
        verificador().revocar(str(empleado_id))
        _auditar(conexion, usuario, "baja_empleado", empleado_id, {})
        resultado = conexion.execute(text(f"{SELECT_EMPLEADO} WHERE e.id = :id"), {"id": empleado_id}).mappings().one()
    registro.info("Baja de %s por %s", empleado_id, usuario.id)
    return resultado

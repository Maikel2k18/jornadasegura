"""Validación de JWT y control de acceso por roles, compartido por los microservicios.

Cada servicio valida el token por su cuenta aunque el gateway ya lo haya visto:
si un atacante llegara a la red interna, no le bastaría con saltarse el gateway
(defensa en profundidad).
"""
import logging
import uuid
from dataclasses import dataclass
from typing import Callable

import jwt
import redis
from fastapi import Depends, HTTPException, Request, status

from .configuracion import config_comun

registro = logging.getLogger("seguridad")

ROLES_VALIDOS = {"empleado", "encargado", "administrador", "auditor"}


@dataclass(frozen=True)
class Usuario:
    id: uuid.UUID
    empresa_id: uuid.UUID
    roles: frozenset[str]
    nombre: str
    email: str

    def tiene_alguno(self, *roles: str) -> bool:
        return bool(self.roles.intersection(roles))


class VerificadorJWT:
    def __init__(self) -> None:
        cfg = config_comun()
        # PyJWKClient guarda en caché las claves públicas y solo vuelve a
        # Keycloak si llega un token firmado con una clave (kid) que no conoce.
        self._jwks = jwt.PyJWKClient(cfg.jwks_url, cache_keys=True, lifespan=300)
        self._emisor = cfg.emisor
        self._audiencia = cfg.audiencia
        self._redis = redis.Redis.from_url(
            cfg.redis_url, password=cfg.redis_clave, socket_timeout=2, decode_responses=True
        )

    def verificar(self, token: str) -> dict:
        try:
            clave = self._jwks.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                clave.key,
                # Lista cerrada de algoritmos: impide ataques de "alg: none" o de
                # confusión RS256/HS256 con la clave pública como secreto.
                algorithms=["RS256"],
                audience=self._audiencia,
                issuer=self._emisor,
                options={"require": ["exp", "iat", "iss", "sub", "aud"]},
                leeway=10,
            )
        except jwt.ExpiredSignatureError:
            raise _no_autenticado("El token ha caducado")
        except (jwt.InvalidTokenError, jwt.PyJWKClientError) as error:
            # No devolvemos el detalle al cliente para no dar pistas al atacante.
            registro.warning("Token rechazado: %s", error)
            raise _no_autenticado("Token no válido")

    def esta_revocado(self, usuario_id: str) -> bool:
        try:
            return self._redis.exists(f"revocado:{usuario_id}") == 1
        except redis.RedisError:
            # Si no podemos comprobar la lista de revocados, denegamos (fallo seguro):
            # preferimos un error temporal a dejar pasar a un empleado dado de baja.
            registro.error("Redis no disponible: no se puede comprobar la revocación")
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Servicio no disponible")

    def revocar(self, usuario_id: str, segundos: int = 900) -> None:
        # Basta con recordar la baja mientras viva el último token emitido
        # (10 min + margen): Keycloak ya no emitirá tokens nuevos a ese usuario.
        self._redis.set(f"revocado:{usuario_id}", "1", ex=segundos)


_verificador: VerificadorJWT | None = None


def verificador() -> VerificadorJWT:
    global _verificador
    if _verificador is None:
        _verificador = VerificadorJWT()
    return _verificador


def _no_autenticado(mensaje: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, mensaje, headers={"WWW-Authenticate": "Bearer"}
    )


def usuario_actual(request: Request) -> Usuario:
    cabecera = request.headers.get("Authorization", "")
    tipo, _, token = cabecera.partition(" ")
    if tipo.lower() != "bearer" or not token:
        raise _no_autenticado("Falta el token de acceso")

    v = verificador()
    datos = v.verificar(token)
    if v.esta_revocado(datos["sub"]):
        raise _no_autenticado("Acceso revocado")

    try:
        empresa = uuid.UUID(datos.get("empresa_id", ""))
        usuario_id = uuid.UUID(datos["sub"])
    except ValueError:
        # Un usuario sin empresa asignada no puede ver nada (mínimo privilegio).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuario sin empresa asignada")

    roles = frozenset(datos.get("realm_access", {}).get("roles", [])) & ROLES_VALIDOS
    if not roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuario sin rol en la aplicación")

    return Usuario(
        id=usuario_id,
        empresa_id=empresa,
        roles=roles,
        nombre=datos.get("name", ""),
        email=datos.get("email", ""),
    )


def requiere_roles(*roles: str) -> Callable[..., Usuario]:
    """Dependencia de FastAPI: deja pasar solo a usuarios con alguno de los roles."""

    def comprobar(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if not usuario.tiene_alguno(*roles):
            registro.warning("Acceso denegado a %s (roles %s)", usuario.id, sorted(usuario.roles))
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permiso para esta acción")
        return usuario

    return comprobar

"""Lectura de configuración y secretos comunes a todos los microservicios."""
import os
from functools import lru_cache


def leer_secreto(nombre: str) -> str:
    """Devuelve un secreto leyéndolo del fichero indicado en NOMBRE_FILE.

    Los secretos llegan como ficheros (Docker secrets, montados en /run/secrets)
    y no como variables de entorno, porque las variables se ven con
    `docker inspect` y se heredan a cualquier proceso hijo.
    """
    ruta = os.environ.get(f"{nombre}_FILE")
    if not ruta:
        raise RuntimeError(f"Falta la variable {nombre}_FILE con la ruta del secreto")
    with open(ruta, encoding="utf-8") as fichero:
        valor = fichero.read().strip()
    if not valor:
        raise RuntimeError(f"El secreto {nombre} está vacío")
    return valor


def obligatoria(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre}")
    return valor


class ConfigComun:
    """Valores que todos los servicios necesitan para validar tokens."""

    def __init__(self) -> None:
        # JWKS: dirección interna (red de identidad) desde la que bajar las claves públicas.
        self.jwks_url = obligatoria("KEYCLOAK_JWKS_URL")
        # Emisor público: debe coincidir exactamente con el "iss" de los tokens.
        self.emisor = obligatoria("KEYCLOAK_EMISOR")
        self.audiencia = os.environ.get("JWT_AUDIENCIA", "jornadasegura-api")
        self.redis_url = obligatoria("REDIS_URL")
        self.redis_clave = leer_secreto("REDIS_CLAVE")


@lru_cache
def config_comun() -> ConfigComun:
    return ConfigComun()

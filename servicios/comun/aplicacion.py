"""Creación de la aplicación FastAPI con los ajustes de seguridad comunes."""
import json
import logging
import os
import sys
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class FormatoJSON(logging.Formatter):
    """Logs en JSON de una línea: fáciles de enviar a un SIEM y difíciles de falsear
    con saltos de línea inyectados (los campos van escapados)."""

    def format(self, r: logging.LogRecord) -> str:
        return json.dumps(
            {"momento": self.formatTime(r), "nivel": r.levelname, "origen": r.name, "mensaje": r.getMessage()},
            ensure_ascii=False,
        )


def configurar_logs() -> None:
    manejador = logging.StreamHandler(sys.stdout)
    manejador.setFormatter(FormatoJSON())
    logging.basicConfig(level=logging.INFO, handlers=[manejador], force=True)


def crear_aplicacion(titulo: str, descripcion: str) -> FastAPI:
    configurar_logs()
    desarrollo = os.environ.get("ENTORNO", "produccion") == "desarrollo"
    # La documentación interactiva solo en desarrollo: en producción no
    # regalamos el mapa completo de la API a quien la escanee.
    app = FastAPI(
        title=titulo,
        description=descripcion,
        version="1.0.0",
        docs_url="/docs" if desarrollo else None,
        redoc_url=None,
        openapi_url="/openapi.json" if desarrollo else None,
    )
    registro = logging.getLogger("peticiones")

    @app.middleware("http")
    async def registrar_peticion(request: Request, call_next):
        inicio = time.perf_counter()
        respuesta = await call_next(request)
        registro.info(
            "%s %s -> %s (%.0f ms)", request.method, request.url.path,
            respuesta.status_code, (time.perf_counter() - inicio) * 1000,
        )
        # Las respuestas de la API contienen datos personales: que nadie las cachee.
        respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    @app.exception_handler(RequestValidationError)
    async def error_validacion(request: Request, exc: RequestValidationError):
        # Pydantic ya ha rechazado la entrada; devolvemos qué campo falla sin
        # reflejar el valor enviado (evita devolver tal cual contenido malicioso).
        campos = [".".join(str(p) for p in e["loc"][1:]) for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": "Datos no válidos", "campos": campos})

    @app.exception_handler(Exception)
    async def error_inesperado(request: Request, exc: Exception):
        # Nunca devolver la traza al cliente: revelaría rutas, versiones y consultas.
        logging.getLogger("errores").exception("Error no controlado en %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Error interno"})

    @app.get("/salud", include_in_schema=False)
    def salud():
        return {"estado": "ok"}

    return app

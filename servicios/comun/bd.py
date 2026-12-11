"""Acceso a PostgreSQL con aislamiento por empresa (Row-Level Security)."""
import os
import uuid
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import URL

from .configuracion import leer_secreto, obligatoria

_motor = None


def motor():
    global _motor
    if _motor is None:
        url = URL.create(
            "postgresql+psycopg",
            username=obligatoria("BD_USUARIO"),
            password=leer_secreto("BD_CLAVE"),
            host=obligatoria("BD_HOST"),
            port=int(os.environ.get("BD_PUERTO", "5432")),
            database=obligatoria("BD_NOMBRE"),
        )
        _motor = create_engine(
            url,
            pool_size=5,
            max_overflow=5,
            pool_pre_ping=True,
            # "prefer" usa TLS si el servidor lo ofrece; en producción se pondría
            # "verify-full" con la CA interna (ver documento, S-SDLC pendiente).
            connect_args={"sslmode": os.environ.get("BD_SSLMODE", "prefer"),
                          "application_name": os.environ.get("SERVICIO", "jornadasegura")},
        )
    return _motor


@contextmanager
def transaccion_empresa(empresa_id: uuid.UUID) -> Iterator[Connection]:
    """Abre una transacción en la que PostgreSQL solo deja ver la empresa indicada.

    set_config(..., true) equivale a SET LOCAL: el valor muere con la transacción,
    así una conexión reutilizada del pool nunca arrastra la empresa de otro usuario.
    """
    with motor().begin() as conexion:
        conexion.execute(
            text("SELECT set_config('app.empresa_id', :empresa, true)"),
            {"empresa": str(empresa_id)},
        )
        yield conexion

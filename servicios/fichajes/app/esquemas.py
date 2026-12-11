"""Esquemas de entrada y salida de la API (Pydantic).

extra="forbid" hace que cualquier campo no previsto se rechace: el cliente no
puede colar, por ejemplo, un "momento" o un "empleado_id" para fichar por otro.
"""
import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TipoFichaje(str, Enum):
    entrada = "entrada"
    pausa = "pausa"
    reanudacion = "reanudacion"
    salida = "salida"


class NuevoFichaje(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo: TipoFichaje


class Fichaje(BaseModel):
    id: int
    empleado_id: uuid.UUID
    tipo: str
    momento: datetime
    corrige_a: int | None = None
    momento_corregido: datetime | None = None
    motivo: str | None = None
    registrado_por: uuid.UUID
    hash: str


class EstadoJornada(BaseModel):
    ultimo: Fichaje | None
    acciones_permitidas: list[TipoFichaje]


class NuevaSolicitud(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registro_id: int = Field(gt=0)
    momento_propuesto: datetime
    motivo: str = Field(min_length=5, max_length=500)

    @field_validator("momento_propuesto")
    @classmethod
    def con_zona_horaria(cls, valor: datetime) -> datetime:
        # Sin zona horaria la hora es ambigua (¿Canarias? ¿UTC?) y el registro legal no puede serlo.
        if valor.tzinfo is None:
            raise ValueError("La fecha debe incluir zona horaria")
        return valor

    @field_validator("motivo")
    @classmethod
    def sin_caracteres_control(cls, valor: str) -> str:
        if any(ord(c) < 32 and c not in "\n\t" for c in valor):
            raise ValueError("El motivo contiene caracteres no permitidos")
        return valor.strip()


class Solicitud(BaseModel):
    id: int
    registro_id: int
    empleado_id: uuid.UUID
    momento_propuesto: datetime
    motivo: str
    estado: str
    creada_en: datetime
    resuelta_por: uuid.UUID | None = None
    resuelta_en: datetime | None = None
    tipo_original: str | None = None
    momento_original: datetime | None = None


class Resolucion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aprobar: bool


class Verificacion(BaseModel):
    integra: bool
    total_registros: int
    primer_registro_alterado: int | None
    motivo: str | None
    verificado_en: datetime

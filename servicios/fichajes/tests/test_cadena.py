"""Pruebas del hash encadenado: cualquier cambio en un registro antiguo se detecta."""
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from app.cadena import HASH_INICIAL, calcular_hash, verificar_cadena

CLAVE = b"clave-de-prueba-no-usar-en-produccion"
EMPRESA = uuid.uuid4()
EMPLEADO = uuid.uuid4()


@dataclass(frozen=True)
class Fila:
    id: int
    empresa_id: uuid.UUID
    empleado_id: uuid.UUID
    tipo: str
    momento: datetime
    corrige_a: int | None
    momento_corregido: datetime | None
    motivo: str | None
    registrado_por: uuid.UUID
    hash_anterior: str
    hash: str


def construir_cadena(tipos: list[str]) -> list[Fila]:
    filas, anterior = [], HASH_INICIAL
    inicio = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    for i, tipo in enumerate(tipos, start=1):
        datos = dict(empresa_id=EMPRESA, empleado_id=EMPLEADO, tipo=tipo,
                     momento=inicio + timedelta(hours=i), corrige_a=None,
                     momento_corregido=None, motivo=None, registrado_por=EMPLEADO)
        huella = calcular_hash(CLAVE, hash_anterior=anterior, **datos)
        filas.append(Fila(id=i, hash_anterior=anterior, hash=huella, **datos))
        anterior = huella
    return filas


def test_cadena_intacta_es_valida():
    resultado = verificar_cadena(CLAVE, construir_cadena(["entrada", "pausa", "reanudacion", "salida"]))
    assert resultado.integra and resultado.total == 4


def test_cambiar_la_hora_de_un_fichaje_se_detecta():
    filas = construir_cadena(["entrada", "pausa", "reanudacion", "salida"])
    # Simula a alguien con acceso a la BD que adelanta la salida una hora.
    filas[3] = replace(filas[3], momento=filas[3].momento - timedelta(hours=1))
    resultado = verificar_cadena(CLAVE, filas)
    assert not resultado.integra and resultado.primer_registro_alterado == 4


def test_borrar_un_registro_intermedio_se_detecta():
    filas = construir_cadena(["entrada", "pausa", "reanudacion", "salida"])
    del filas[1]
    resultado = verificar_cadena(CLAVE, filas)
    assert not resultado.integra and resultado.primer_registro_alterado == 3


def test_recalcular_la_cadena_sin_la_clave_no_sirve():
    filas = construir_cadena(["entrada", "salida"])
    # El atacante cambia un dato y recalcula todas las huellas con una clave que no es la buena.
    falsas, anterior = [], HASH_INICIAL
    for f in filas:
        f = replace(f, tipo="pausa" if f.id == 1 else f.tipo, hash_anterior=anterior)
        campos = {k: getattr(f, k) for k in ("empresa_id", "empleado_id", "tipo", "momento", "corrige_a",
                                              "momento_corregido", "motivo", "registrado_por")}
        f = replace(f, hash=calcular_hash(b"clave-adivinada", hash_anterior=anterior, **campos))
        falsas.append(f)
        anterior = f.hash
    assert not verificar_cadena(CLAVE, falsas).integra


def test_la_huella_no_depende_de_la_zona_horaria():
    momento_utc = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    momento_madrid = momento_utc.astimezone(timezone(timedelta(hours=1)))
    comun = dict(empresa_id=EMPRESA, empleado_id=EMPLEADO, tipo="entrada", corrige_a=None,
                 momento_corregido=None, motivo=None, registrado_por=EMPLEADO, hash_anterior=HASH_INICIAL)
    assert calcular_hash(CLAVE, momento=momento_utc, **comun) == calcular_hash(CLAVE, momento=momento_madrid, **comun)

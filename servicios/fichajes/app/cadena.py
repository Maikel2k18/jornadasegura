"""Hash encadenado de los registros de jornada.

Cada registro guarda HMAC-SHA256(clave, datos del registro + huella del anterior).
Si alguien cambia un fichaje antiguo directamente en la base de datos, su huella
deja de coincidir y, como el siguiente registro incluye esa huella, toda la cadena
posterior queda rota: la manipulación se detecta.

Se usa HMAC con clave secreta (y no un SHA-256 simple) porque, sin la clave, un
atacante con acceso a la base de datos tampoco puede recalcular la cadena entera
para tapar el cambio.
"""
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

HASH_INICIAL = "0" * 64


def _fecha(valor: datetime | None) -> str:
    # Siempre UTC y con microsegundos: el mismo instante debe dar siempre el
    # mismo texto, se lea de donde se lea.
    if valor is None:
        return ""
    return valor.astimezone(timezone.utc).isoformat(timespec="microseconds")


def calcular_hash(clave: bytes, *, empresa_id, empleado_id, tipo: str, momento: datetime,
                  corrige_a: int | None, momento_corregido: datetime | None,
                  motivo: str | None, registrado_por, hash_anterior: str) -> str:
    contenido = {
        "empresa_id": str(empresa_id),
        "empleado_id": str(empleado_id),
        "tipo": tipo,
        "momento": _fecha(momento),
        "corrige_a": corrige_a,
        "momento_corregido": _fecha(momento_corregido),
        "motivo": motivo or "",
        "registrado_por": str(registrado_por),
        "hash_anterior": hash_anterior,
    }
    # JSON con claves ordenadas y sin espacios: una representación única de los
    # datos (concatenar con separadores permitiría ambigüedades con el motivo).
    canonico = json.dumps(contenido, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hmac.new(clave, canonico.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass
class ResultadoVerificacion:
    integra: bool
    total: int
    primer_registro_alterado: int | None = None
    motivo: str | None = None


def verificar_cadena(clave: bytes, filas: Iterable) -> ResultadoVerificacion:
    """Recorre los registros de una empresa en orden y recalcula cada huella."""
    anterior = HASH_INICIAL
    total = 0
    for fila in filas:
        total += 1
        if fila.hash_anterior != anterior:
            return ResultadoVerificacion(False, total, fila.id, "Falta un registro o se ha cambiado el orden")
        esperado = calcular_hash(
            clave,
            empresa_id=fila.empresa_id, empleado_id=fila.empleado_id, tipo=fila.tipo,
            momento=fila.momento, corrige_a=fila.corrige_a,
            momento_corregido=fila.momento_corregido, motivo=fila.motivo,
            registrado_por=fila.registrado_por, hash_anterior=fila.hash_anterior,
        )
        # compare_digest compara en tiempo constante (no filtra información por tiempos).
        if not hmac.compare_digest(esperado, fila.hash):
            return ResultadoVerificacion(False, total, fila.id, "Los datos del registro no coinciden con su huella")
        anterior = fila.hash
    return ResultadoVerificacion(True, total)

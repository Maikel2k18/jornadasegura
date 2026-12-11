"""Siembra de un historial de fichajes de demostración. Solo para entornos de demo.

Se ejecuta dentro del contenedor (lo lanza scripts/sembrar_demo.sh), recibiendo por
la entrada estándar la plantilla que imprime la siembra de Empleados.

Por qué no se hace por la API: la API no deja fichar con fecha pasada (la hora la pone
el servidor), y así debe ser. Para tener dos semanas de historial hay que escribir
directamente en la BD calculando cada huella con la clave HMAC, igual que lo haría el
servicio. Eso solo lo puede hacer quien ya tiene acceso al contenedor y a la clave,
que es el riesgo residual documentado en la memoria (apartado 6.3). Para que no sirva
para reescribir un historial real, se niega a ejecutarse si ya hay fichajes.
"""
import json
import random
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import text

from comun.bd import transaccion_empresa
from comun.configuracion import leer_secreto

from .cadena import HASH_INICIAL, calcular_hash

try:
    from zoneinfo import ZoneInfo
    ZONA = ZoneInfo("Europe/Madrid")
except Exception:  # imagen sin base de datos de zonas horarias: hora de invierno peninsular
    ZONA = timezone(timedelta(hours=1))

DIAS = 14
# (entrada, inicio de pausa, salida)
TURNOS = {"manana": (time(8, 0), time(12, 30), time(16, 0)),
          "tarde": (time(14, 0), time(18, 30), time(22, 0))}


@dataclass
class Evento:
    momento: datetime
    empleado_id: str
    tipo: str
    registrado_por: str
    clave: str | None = None            # para poder referenciar este fichaje desde una corrección
    corrige: str | None = None           # clave del fichaje que corrige
    momento_corregido: datetime | None = None
    motivo: str | None = None


def aviso(mensaje: str) -> None:
    print(mensaje, file=sys.stderr)


def dias_laborables(hoy: date) -> list[date]:
    return [hoy - timedelta(days=d) for d in range(DIAS, -1, -1) if (hoy - timedelta(days=d)).weekday() < 5]


def generar(plantilla: dict, ahora: datetime) -> tuple[list[Evento], list[dict]]:
    # Semilla fija: la demo sale igual cada vez que se siembra.
    azar = random.Random(2026)
    hoy = ahora.date()
    dias = dias_laborables(hoy)
    encargado = plantilla["encargado_id"]
    eventos: list[Evento] = []

    def hora(dia: date, base: time, margen: int) -> datetime:
        return (datetime.combine(dia, base, ZONA)
                + timedelta(minutes=azar.randint(-margen, margen), seconds=azar.randint(0, 59)))

    for e in plantilla["empleados"]:
        entrada_t, pausa_t, salida_t = TURNOS[e["turno"]]
        for dia in dias:
            if dia == hoy and e["demo"]:
                continue
            entrada = hora(dia, entrada_t, 12)
            pausa = hora(dia, pausa_t, 20)
            vuelta = pausa + timedelta(minutes=azar.randint(25, 40))
            salida = hora(dia, salida_t, 10)
            if azar.random() < 0.15:  # algunos días con horas extra
                salida += timedelta(minutes=azar.randint(30, 120))
            for tipo, momento in (("entrada", entrada), ("pausa", pausa),
                                  ("reanudacion", vuelta), ("salida", salida)):
                if momento <= ahora:
                    eventos.append(Evento(momento, e["id"], tipo, e["id"],
                                          clave=f"{e['id']}|{dia}|{tipo}"))

    def buscar(empleado: str, dia: date, tipo: str) -> Evento | None:
        return next((x for x in eventos if x.clave == f"{empleado}|{dia}|{tipo}"), None)

    nuevos = [e["id"] for e in plantilla["empleados"] if not e["demo"]]
    lucia = next(e["id"] for e in plantilla["empleados"] if e["demo"])
    pasados = [d for d in dias if d < hoy]
    solicitudes: list[dict] = []

    # Olvidos con corrección ya aprobada: se fichó tarde y el encargado corrigió la hora.
    for empleado, dia, motivo in ((nuevos[3], pasados[-7], "Llegué a las 8:00 pero el lector no tenía cobertura"),
                                  (nuevos[4], pasados[-9], "Olvidé fichar la salida y lo hice al llegar a casa")):
        tipo = "entrada" if "Llegué" in motivo else "salida"
        original = buscar(empleado, dia, tipo)
        if not original:
            continue
        correcto = original.momento
        original.momento += timedelta(minutes=55 if tipo == "entrada" else 95)
        resuelta = datetime.combine(dia + timedelta(days=1), time(9, 10), ZONA)
        eventos.append(Evento(resuelta, empleado, "correccion", encargado, corrige=original.clave,
                              momento_corregido=correcto, motivo=motivo))
        solicitudes.append({"registro": original.clave, "empleado": empleado, "propuesto": correcto,
                            "motivo": motivo, "estado": "aprobada",
                            "creada": datetime.combine(dia, time(22, 30) if tipo == "salida" else time(10, 0), ZONA),
                            "resuelta_por": encargado, "resuelta_en": resuelta})

    # Correcciones pendientes, para que el encargado tenga algo que revisar en la demo.
    for empleado, dia, tipo, retraso, motivo in (
            (lucia, pasados[-2], "entrada", 40, "Entré a las 8:00; el móvil se quedó sin batería al llegar"),
            (nuevos[0], pasados[-1], "salida", 70, "Salí a las 16:00 y fiché más tarde desde el aparcamiento")):
        original = buscar(empleado, dia, tipo)
        if not original:
            continue
        correcto = original.momento
        original.momento += timedelta(minutes=retraso)
        solicitudes.append({"registro": original.clave, "empleado": empleado, "propuesto": correcto,
                            "motivo": motivo, "estado": "pendiente",
                            "creada": min(original.momento + timedelta(hours=2), ahora)})

    eventos.sort(key=lambda x: x.momento)
    return eventos, solicitudes


def main() -> int:
    plantilla = json.loads(sys.stdin.read())
    empresa = uuid.UUID(plantilla["empresa_id"])
    clave_hmac = leer_secreto("HMAC_CLAVE").encode()
    ahora = datetime.now(ZONA)

    with transaccion_empresa(empresa) as conexion:
        if conexion.execute(text("SELECT count(*) FROM registros")).scalar():
            aviso("No se siembra: ya hay fichajes. La siembra solo funciona en un sistema recién creado\n"
                  "(docker compose down -v && docker compose up -d), para que no pueda usarse\n"
                  "para reescribir un historial real.")
            return 1

        eventos, solicitudes = generar(plantilla, ahora)
        ids: dict[str, int] = {}
        anterior = HASH_INICIAL
        for ev in eventos:
            corrige_a = ids[ev.corrige] if ev.corrige else None
            huella = calcular_hash(
                clave_hmac, empresa_id=empresa, empleado_id=ev.empleado_id, tipo=ev.tipo,
                momento=ev.momento, corrige_a=corrige_a, momento_corregido=ev.momento_corregido,
                motivo=ev.motivo, registrado_por=ev.registrado_por, hash_anterior=anterior)
            nuevo_id = conexion.execute(text(
                "INSERT INTO registros (empresa_id, empleado_id, tipo, momento, corrige_a, momento_corregido, "
                "motivo, registrado_por, hash_anterior, hash) VALUES (:empresa, :empleado, :tipo, :momento, "
                ":corrige_a, :momento_corregido, :motivo, :registrado_por, :anterior, :hash) RETURNING id"),
                {"empresa": empresa, "empleado": ev.empleado_id, "tipo": ev.tipo, "momento": ev.momento,
                 "corrige_a": corrige_a, "momento_corregido": ev.momento_corregido, "motivo": ev.motivo,
                 "registrado_por": ev.registrado_por, "anterior": anterior, "hash": huella}).scalar()
            if ev.clave:
                ids[ev.clave] = nuevo_id
            anterior = huella

        for s in solicitudes:
            conexion.execute(text(
                "INSERT INTO solicitudes_correccion (empresa_id, registro_id, empleado_id, momento_propuesto, "
                "motivo, estado, creada_en, resuelta_por, resuelta_en) VALUES (:empresa, :registro, :empleado, "
                ":propuesto, :motivo, CAST(:estado AS jornada.estado_solicitud), :creada, :resuelta_por, :resuelta_en)"),
                {"empresa": empresa, "registro": ids[s["registro"]], "empleado": s["empleado"],
                 "propuesto": s["propuesto"], "motivo": s["motivo"], "estado": s["estado"],
                 "creada": s["creada"], "resuelta_por": s.get("resuelta_por"), "resuelta_en": s.get("resuelta_en")})

    aviso(f"  {len(eventos)} fichajes encadenados y {len(solicitudes)} solicitudes de corrección")
    return 0


if __name__ == "__main__":
    sys.exit(main())

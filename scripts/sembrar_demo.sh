#!/usr/bin/env bash
# Rellena la demo con datos realistas: 6 empleados más y dos semanas de fichajes,
# con correcciones aprobadas y pendientes. SOLO para entornos de demostración.
#
# Uso (con el sistema levantado y recién creado):
#   ./scripts/sembrar_demo.sh
#
# Si ya hay fichajes, la parte de Fichajes se niega a ejecutarse: para volver a
# sembrar, primero  docker compose down -v  y  docker compose up -d.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -s secretos/clave_demo.txt ] || { echo "Falta secretos/clave_demo.txt: ejecuta ./scripts/generar_secretos.sh"; exit 1; }

echo "== Plantilla de demo (Keycloak y BD de Empleados)"
# La contraseña viaja por la entrada estándar, no como argumento: así no aparece
# en la lista de procesos ni en el historial de la terminal.
plantilla=$(docker compose exec -T empleados python -m app.sembrar_demo < secretos/clave_demo.txt)

echo "== Historial de fichajes de dos semanas (BD de Fichajes)"
printf '%s' "$plantilla" | docker compose exec -T fichajes python -m app.sembrar_demo

echo
echo "Listo. Los empleados nuevos (javier.montaje, rocio.logistica, david.accesos,"
echo "elena.backstage, sara.barras, nuria.taquilla) usan la contraseña de demo."
echo "Entra como carlos.encargado para ver el equipo y las correcciones pendientes,"
echo "o como ines.auditora para verificar que la cadena está íntegra."

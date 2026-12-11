#!/usr/bin/env bash
# Demostración del requisito "registros inmutables".
#
# 1. El usuario del servicio intenta cambiar un fichaje      -> PostgreSQL lo niega (permisos).
# 2. El propietario de la tabla lo intenta                    -> el trigger lo impide.
# 3. Un superusuario (insider con control total de la BD) desactiva el trigger y
#    adelanta una hora un fichaje                             -> lo consigue...
#    ...pero la verificación de auditoría lo detecta porque no conoce la clave HMAC.
# 4. Al final se deja el dato como estaba (--no-restaurar para dejarlo alterado).
#
# Uso:  ./pruebas/simular_manipulacion.sh [--no-restaurar]
set -uo pipefail

PSQL=${PSQL:-"docker compose exec -T bd_fichajes psql -v ON_ERROR_STOP=0 -q -d fichajes"}

sql() {  # sql <usuario> <consulta>
  $PSQL -U "$1" -At -c "$2" 2>&1 | sed 's/^/    /'
}

ID=$(sql postgres "SELECT max(id) FROM jornada.registros WHERE tipo <> 'correccion'" | tr -d ' ')
[ -n "$ID" ] || { echo "No hay fichajes todavía: ficha alguno desde la app."; exit 1; }
ORIGINAL=$(sql postgres "SELECT momento FROM jornada.registros WHERE id = $ID" | sed 's/^ *//')
EMPRESA=$(sql postgres "SELECT empresa_id FROM jornada.registros WHERE id = $ID" | tr -d ' ')
echo "Registro elegido: nº $ID, momento original $ORIGINAL"
echo

echo "1) Como fichajes_app (el usuario del microservicio):"
sql fichajes_app "UPDATE jornada.registros SET momento = momento - interval '1 hour' WHERE id = $ID"
sql fichajes_app "DELETE FROM jornada.registros WHERE id = $ID"
echo
echo "2) Como fichajes_propietario (dueño de la tabla):"
echo "   a) sin indicar empresa, Row-Level Security no le deja ver la fila (0 filas afectadas):"
SALIDA=$(sql fichajes_propietario "UPDATE jornada.registros SET momento = momento - interval '1 hour' WHERE id = $ID RETURNING id")
echo "${SALIDA:-    UPDATE 0 (ninguna fila visible)}"
echo "   b) indicando la empresa, salta el trigger de inmutabilidad:"
sql fichajes_propietario "SELECT set_config('app.empresa_id', '$EMPRESA', false); UPDATE jornada.registros SET momento = momento - interval '1 hour' WHERE id = $ID"
echo
echo "3) Como superusuario, desactivando el trigger (ataque interno con control total):"
sql postgres "ALTER TABLE jornada.registros DISABLE TRIGGER registros_inmutables;
              UPDATE jornada.registros SET momento = momento - interval '1 hour' WHERE id = $ID;
              ALTER TABLE jornada.registros ENABLE TRIGGER registros_inmutables;
              SELECT 'Nuevo momento: ' || momento FROM jornada.registros WHERE id = $ID;"
echo
echo "   -> Ahora entra como ines.auditora y pulsa «Verificar ahora» (o: GET /api/v1/auditoria/verificacion)."

if [ "${1:-}" != "--no-restaurar" ]; then
  read -r -p "   Pulsa Intro para restaurar el valor original... " _
  sql postgres "ALTER TABLE jornada.registros DISABLE TRIGGER registros_inmutables;
                UPDATE jornada.registros SET momento = '$ORIGINAL' WHERE id = $ID;
                ALTER TABLE jornada.registros ENABLE TRIGGER registros_inmutables;"
  echo "   Restaurado. La verificación vuelve a dar la cadena como íntegra."
fi

"""Siembra de plantilla de demostración. Solo para entornos de demo.

Se ejecuta dentro del contenedor (lo lanza scripts/sembrar_demo.sh):
    docker compose exec -T empleados python -m app.sembrar_demo < secretos/clave_demo.txt

Crea 6 empleados ficticios en Keycloak y en la BD de Empleados con la contraseña de
demo, que llega por la entrada estándar y no como argumento o variable de entorno
para que no quede en el historial de la terminal ni en `docker inspect`.

Por la salida estándar imprime (en JSON) la plantilla que debe fichar, para que la
siembra de Fichajes la use: los servicios no comparten base de datos.
"""
import json
import sys
import uuid

from sqlalchemy import text

from comun.bd import transaccion_empresa

from .keycloak_admin import AdminKeycloak, ErrorKeycloak

EMPRESA = uuid.UUID("7b1f3c2a-0000-4000-8000-000000000001")
NORTE = uuid.UUID("c0000000-0000-4000-8000-000000000001")
SUR = uuid.UUID("c0000000-0000-4000-8000-000000000002")
CARLOS = "a0000000-0000-4000-8000-000000000002"

# (usuario, nombre, apellidos, centro, turno)
NUEVOS = [
    ("javier.montaje", "Javier", "Montaje Demo", NORTE, "manana"),
    ("rocio.logistica", "Rocío", "Logística Demo", NORTE, "manana"),
    ("david.accesos", "David", "Accesos Demo", NORTE, "tarde"),
    ("elena.backstage", "Elena", "Backstage Demo", SUR, "manana"),
    ("sara.barras", "Sara", "Barras Demo", SUR, "tarde"),
    ("nuria.taquilla", "Nuria", "Taquilla Demo", SUR, "tarde"),
]

# Usuarios de demo que ya existen: tendrán historial, pero no fichajes de hoy, para
# que quien haga la demo pueda empezar pulsando «Fichar entrada».
EXISTENTES = [
    ("a0000000-0000-4000-8000-000000000003", "manana"),  # Lucía
    ("a0000000-0000-4000-8000-000000000004", "tarde"),   # Pablo
    (CARLOS, "manana"),                                   # Carlos (encargado)
]


def aviso(mensaje: str) -> None:
    # Los mensajes van a stderr: stdout queda solo para el JSON que lee Fichajes.
    print(mensaje, file=sys.stderr)


def main() -> int:
    clave = sys.stdin.read().strip()
    if len(clave) < 12:
        aviso("ERROR: no ha llegado la contraseña de demo por la entrada estándar")
        return 1

    keycloak = AdminKeycloak()
    plantilla = []
    with transaccion_empresa(EMPRESA) as conexion:
        for usuario, nombre, apellidos, centro, turno in NUEVOS:
            email = f"{usuario}@jornadasegura.test"
            fila = conexion.execute(text("SELECT id FROM empleados WHERE email = :e"), {"e": email}).first()
            if fila:
                # Volver a ejecutar la siembra no duplica a nadie.
                aviso(f"  ya existía {usuario}")
                empleado_id = str(fila.id)
            else:
                try:
                    empleado_id, _ = keycloak.crear_usuario(
                        email=email, nombre=nombre, apellidos=apellidos, empresa_id=str(EMPRESA),
                        rol="empleado", usuario=usuario, clave_fija=clave)
                except ErrorKeycloak as error:
                    aviso(f"ERROR al crear {usuario} en Keycloak: {error}")
                    return 1
                conexion.execute(text(
                    "INSERT INTO empleados (id, empresa_id, centro_id, nombre, apellidos, email, rol) "
                    "VALUES (:id, :empresa, :centro, :nombre, :apellidos, :email, 'empleado')"),
                    {"id": empleado_id, "empresa": EMPRESA, "centro": centro, "nombre": nombre,
                     "apellidos": apellidos, "email": email})
                aviso(f"  creado {usuario}")
            plantilla.append({"id": empleado_id, "turno": turno, "demo": False})

    plantilla += [{"id": i, "turno": t, "demo": True} for i, t in EXISTENTES]
    print(json.dumps({"empresa_id": str(EMPRESA), "encargado_id": CARLOS, "empleados": plantilla}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

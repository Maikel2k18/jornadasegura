#!/bin/sh
# Inicialización de la base de datos del servicio Empleados.
# La ejecuta la imagen oficial de PostgreSQL la primera vez que arranca
# (carpeta /docker-entrypoint-initdb.d). Es un .sh y no un .sql porque
# las contraseñas llegan como Docker secrets (ficheros) y SQL no puede leerlos.
set -eu

CLAVE_PROPIETARIO=$(cat "${CLAVE_PROPIETARIO_FILE}")
CLAVE_APP=$(cat "${CLAVE_APP_FILE}")

psql -v ON_ERROR_STOP=1 \
     --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
     -v clave_propietario="${CLAVE_PROPIETARIO}" \
     -v clave_app="${CLAVE_APP}" \
     -f /esquema/esquema.sql

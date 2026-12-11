#!/usr/bin/env bash
# Genera todos los secretos y certificados que necesita JornadaSegura en local.
# Nada de esto se sube a Git (ver .gitignore): cada miembro del equipo genera los suyos.
#
# Uso:  ./scripts/generar_secretos.sh
# Volver a ejecutarlo NO sobrescribe lo que ya existe (así no rompes una BD ya creada).
set -euo pipefail

# Git Bash (Windows) convierte los argumentos que empiezan por "/" en rutas de
# Windows y estropea el "-subj /CN=..." de openssl. Lo desactivamos, y por eso
# openssl se ejecuta siempre dentro de la carpeta de certificados con nombres de
# fichero sin ruta (el openssl de Windows no entiende rutas como /c/Users/...).
# En Linux y macOS esta variable no tiene ningún efecto.
export MSYS_NO_PATHCONV=1

# Ejecuta openssl y, si falla, enseña el error en vez de pararse en silencio.
ossl() {
  local salida
  if ! salida=$(openssl "$@" 2>&1); then
    echo "ERROR de openssl ($1):" >&2
    echo "$salida" >&2
    return 1
  fi
}

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
S="$RAIZ/secretos"
C="$S/certs"
mkdir -p "$C"
umask 077

# Base32 hecho en bash puro: Git Bash no trae el comando base32 y en Windows
# "python3" suele ser un acceso directo a la Microsoft Store que no hace nada.
b32() {
  local hex bits="" salida="" i j byte
  local alfabeto=ABCDEFGHIJKLMNOPQRSTUVWXYZ234567
  hex=$(od -An -v -tx1 | tr -d ' \n')
  for ((i = 0; i < ${#hex}; i += 2)); do
    byte=$((16#${hex:i:2}))
    for ((j = 7; j >= 0; j--)); do bits+=$(((byte >> j) & 1)); done
  done
  while ((${#bits} % 5)); do bits+=0; done
  for ((i = 0; i < ${#bits}; i += 5)); do salida+=${alfabeto:$((2#${bits:i:5})):1}; done
  printf '%s' "$salida"
}

aleatorio() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-32}"; }

secreto() {  # secreto <nombre> [longitud]
  local f="$S/$1.txt"
  [ -s "$f" ] || { aleatorio "${2:-32}" > "$f"; echo "  creado secretos/$1.txt"; }
}

echo "== Contraseñas y claves"
secreto bd_identidad
secreto bd_empleados_super       # superusuario de PostgreSQL: solo para mantenimiento
secreto bd_empleados_propietario
secreto bd_empleados_app
secreto bd_fichajes_super
secreto bd_fichajes_propietario
secreto bd_fichajes_app
secreto redis
secreto keycloak_admin 24
secreto svc_empleados 40
secreto hmac_fichajes 64        # clave del hash encadenado: si se pierde, no se puede verificar el histórico
secreto cifrado_empleados 48    # clave de pgcrypto para el DNI
[ -s "$S/clave_demo.txt" ] || { echo -n "Demo-$(aleatorio 14)" > "$S/clave_demo.txt"; echo "  creado secretos/clave_demo.txt"; }
[ -s "$S/otp_demo.txt" ] || { openssl rand 20 | b32 > "$S/otp_demo.txt"; echo "  creado secretos/otp_demo.txt"; }

echo "== Certificados"
# Si se lanzó "docker compose up" antes de tener los certificados, Docker crea
# carpetas vacías con sus nombres. Las quitamos (rmdir solo borra carpetas vacías).
for f in ca.crt ca.key fichajes.crt fichajes.key empleados.crt empleados.key \
         gateway-cliente.crt gateway-cliente.key localhost.crt localhost.key; do
  [ -d "$C/$f" ] && rmdir "$C/$f" && echo "  quitada la carpeta vacía $f que había creado Docker"
done
for f in "$S"/*.txt; do
  [ -d "$f" ] && rmdir "$f" && echo "  quitada la carpeta vacía $(basename "$f")"
done
cd "$C"
# CA interna: firma los certificados de mTLS entre el gateway y los microservicios.
if [ ! -s ca.crt ]; then
  ossl req -x509 -newkey rsa:4096 -sha256 -days 825 -nodes \
    -keyout ca.key -out ca.crt -subj "/CN=JornadaSegura CA interna" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign"
  echo "  creada la CA interna"
fi

certificado() {  # certificado <nombre> <SAN> <uso: serverAuth|clientAuth>
  local n=$1 san=$2 uso=$3
  [ -s "$n.crt" ] && return 0
  ossl req -newkey rsa:2048 -nodes -keyout "$n.key" -out "$n.csr" -subj "/CN=$n"
  printf "basicConstraints=critical,CA:FALSE\nsubjectAltName=%s\nextendedKeyUsage=%s\nkeyUsage=critical,digitalSignature,keyEncipherment\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n" "$san" "$uso" > "$n.ext"
  ossl x509 -req -in "$n.csr" -CA ca.crt -CAkey ca.key -CAcreateserial \
    -out "$n.crt" -days 365 -sha256 -extfile "$n.ext"
  rm -f "$n.csr" "$n.ext"
  echo "  certificado $n ($uso)"
}

certificado fichajes  "DNS:fichajes,DNS:localhost"  serverAuth
certificado empleados "DNS:empleados,DNS:localhost" serverAuth
certificado gateway-cliente "DNS:gateway" clientAuth
# Certificado público para https://localhost. En producción lo pondría Let's Encrypt (ACME).
certificado localhost "DNS:localhost,IP:127.0.0.1" serverAuth
cd "$RAIZ"

# Los contenedores corren con usuarios sin privilegios distintos del tuyo:
# necesitan poder leer los ficheros montados como secretos.
chmod 644 "$S"/*.txt "$C"/*.crt "$C"/*.key
chmod 600 "$C/ca.key"

echo "== Fichero .env para docker compose (Keycloak no admite secretos en fichero)"
if [ ! -s "$RAIZ/.env" ]; then
  cat > "$RAIZ/.env" <<EOF
KC_BOOTSTRAP_ADMIN_PASSWORD=$(cat "$S/keycloak_admin.txt")
KC_DB_PASSWORD=$(cat "$S/bd_identidad.txt")
JS_SECRETO_SVC_EMPLEADOS=$(cat "$S/svc_empleados.txt")
JS_CLAVE_DEMO=$(cat "$S/clave_demo.txt")
JS_OTP_DEMO=$(cat "$S/otp_demo.txt")
EOF
  chmod 600 "$RAIZ/.env"
  echo "  creado .env"
fi

cat <<EOF

Listo. Para entrar en https://localhost:

  Contraseña de todos los usuarios de demo:  $(cat "$S/clave_demo.txt")

  lucia.empleada, pablo.empleado   empleados
  ines.auditora                    auditora (solo lectura)
  marta.otra                       empleada de otra empresa (para ver el aislamiento)
  carlos.encargado, ana.admin      encargado y administradora: la primera vez Keycloak
                                   enseña un QR para escanear con tu app de autenticación

  prueba.admin, prueba.encargado   solo para las pruebas automáticas (TOTP preconfigurado)
EOF

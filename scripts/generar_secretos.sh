#!/usr/bin/env bash
# Genera todos los secretos y certificados que necesita JornadaSegura en local.
# Nada de esto se sube a Git (ver .gitignore): cada miembro del equipo genera los suyos.
#
# Uso:  ./scripts/generar_secretos.sh
# Volver a ejecutarlo NO sobrescribe lo que ya existe (así no rompes una BD ya creada).
set -euo pipefail

# Git Bash (Windows) convierte los argumentos que empiezan por "/" en rutas de
# Windows y estropea el "-subj /CN=..." de openssl. Esto lo desactiva; en Linux
# y macOS no tiene ningún efecto.
export MSYS_NO_PATHCONV=1

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
S="$RAIZ/secretos"
C="$S/certs"
mkdir -p "$C"
umask 077

# Base32 sin depender de Python (en Windows "python3" suele ser un acceso
# directo a la Microsoft Store que no hace nada).
b32() {
  if command -v base32 >/dev/null 2>&1; then base32 | tr -d '\n='
  elif command -v python3 >/dev/null 2>&1 && python3 -c "" 2>/dev/null; then python3 -c "import base64,sys;print(base64.b32encode(sys.stdin.buffer.read()).decode().rstrip('='),end='')"
  else python -c "import base64,sys;print(base64.b32encode(sys.stdin.buffer.read()).decode().rstrip('='),end='')"
  fi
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
# CA interna: firma los certificados de mTLS entre el gateway y los microservicios.
if [ ! -s "$C/ca.crt" ]; then
  openssl req -x509 -newkey rsa:4096 -sha256 -days 825 -nodes \
    -keyout "$C/ca.key" -out "$C/ca.crt" -subj "/CN=JornadaSegura CA interna" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
  echo "  creada la CA interna"
fi

certificado() {  # certificado <nombre> <SAN> <uso: serverAuth|clientAuth>
  local n=$1 san=$2 uso=$3
  [ -s "$C/$n.crt" ] && return
  openssl req -newkey rsa:2048 -nodes -keyout "$C/$n.key" -out "$C/$n.csr" -subj "/CN=$n" 2>/dev/null
  printf "basicConstraints=critical,CA:FALSE\nsubjectAltName=%s\nextendedKeyUsage=%s\nkeyUsage=critical,digitalSignature,keyEncipherment\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n" "$san" "$uso" > "$C/$n.ext"
  openssl x509 -req -in "$C/$n.csr" -CA "$C/ca.crt" -CAkey "$C/ca.key" -CAcreateserial \
    -out "$C/$n.crt" -days 365 -sha256 -extfile "$C/$n.ext" 2>/dev/null
  rm -f "$C/$n.csr" "$C/$n.ext"
  echo "  certificado $n ($uso)"
}

certificado fichajes  "DNS:fichajes,DNS:localhost"  serverAuth
certificado empleados "DNS:empleados,DNS:localhost" serverAuth
certificado gateway-cliente "DNS:gateway" clientAuth
# Certificado público para https://localhost. En producción lo pondría Let's Encrypt (ACME).
certificado localhost "DNS:localhost,IP:127.0.0.1" serverAuth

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

Listo. Usuarios de demostración (contraseña común en secretos/clave_demo.txt):
  ana.admin, carlos.encargado  -> además piden código TOTP
  lucia.empleada, pablo.empleado, ines.auditora, marta.otra
Para el TOTP, añade esta clave en tu app de autenticación (Google Authenticator, Aegis...).
Keycloak guarda el secreto como texto y lo entrega en Base32, por eso se codifica aquí:
  $(printf '%s' "$(cat "$S/otp_demo.txt")" | b32)
EOF

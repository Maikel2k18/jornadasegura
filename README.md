# JornadaSegura

Plataforma de registro de jornada (fichajes) con arquitectura de microservicios segura.
Proyecto de Ingeniería III · Grado en Ingeniería de la Ciberseguridad · Universidad Europea.

**Autores:** Miguel Ángel Ruiz Miranda, Iris Carolina Fernández González, Paola Lisseth Torres Coreas.

## Qué incluye

| Componente | Tecnología | Función |
|---|---|---|
| `gateway/` | Traefik v3 | Única entrada (443). TLS 1.3, HSTS, CSP, límite de peticiones, mTLS hacia las APIs |
| `identidad/` | Keycloak 26 | Login OIDC + PKCE, MFA TOTP para encargados y administradores, JWT RS256 de 10 min |
| `servicios/empleados/` | Python 3.12 + FastAPI | Empresas, centros y plantilla. Alta por invitación, baja con corte inmediato, DNI cifrado |
| `servicios/fichajes/` | Python 3.12 + FastAPI | Registro de jornada inmutable con hash encadenado HMAC-SHA256, correcciones y auditoría |
| `servicios/comun/` | — | Validación de JWT, control de acceso por roles, revocación y RLS (compartido) |
| `bd/` | PostgreSQL 16 | Una base de datos por servicio, usuarios con mínimo privilegio y Row-Level Security |
| `frontend/` | React + TypeScript (PWA) | App para fichar desde el móvil y panel web para encargados y administración |
| Redis | Redis 7 | Lista de tokens revocados (bajas) |

## Requisitos

- Docker Desktop (o Docker Engine) con Docker Compose v2
- `openssl` (viene con macOS, Linux y Git Bash)
- Puertos 80 y 443 libres

## Despliegue

```bash
# 1. Generar contraseñas, claves y certificados (no se suben a Git)
./scripts/generar_secretos.sh

# 2. Construir y levantar todo
docker compose up -d --build

# 3. Esperar a que todo esté "healthy" (Keycloak tarda ~1 minuto la primera vez)
docker compose ps
```

Abre **https://localhost**. El certificado lo firma la CA local del proyecto: para que el navegador
no avise, importa `secretos/certs/ca.crt` como autoridad de confianza (en macOS: doble clic →
Llavero → «Confiar siempre»), o acepta el aviso solo en tu equipo de desarrollo.

### Usuarios de demostración

`generar_secretos.sh` imprime al terminar la contraseña común de todos ellos (es aleatoria y
distinta en cada equipo; también está en `secretos/clave_demo.txt`).

| Usuario | Rol | Notas |
|---|---|---|
| `lucia.empleada`, `pablo.empleado` | empleado | |
| `ines.auditora` | auditor (solo lectura) | |
| `marta.otra` | empleado de **otra empresa** | Para comprobar el aislamiento entre empresas |
| `carlos.encargado` | encargado | La primera vez Keycloak muestra un **QR** para configurar el doble factor |
| `ana.admin` | administrador | Igual: QR la primera vez y código TOTP después |
| `prueba.admin`, `prueba.encargado` | administrador, encargado | Solo para las pruebas automáticas (TOTP preconfigurado) |

Para el QR sirve cualquier app de autenticación (Google Authenticator, Microsoft Authenticator,
Aegis, FreeOTP). Keycloak no acepta el mismo código dos veces y bloquea el usuario tras 5 fallos.

### En Windows (Git Bash)

1. Docker Desktop instalado y arrancado (motor WSL 2).
2. Clona o descomprime el proyecto en una carpeta normal, por ejemplo `C:\proyectos\jornadasegura`.
   Evita Escritorio y Documentos si están sincronizados con OneDrive: Docker da problemas montando
   ficheros desde ahí.
3. Abre **Git Bash** en esa carpeta y ejecuta los mismos comandos:
   `./scripts/generar_secretos.sh` y `docker compose up -d --build`.
4. Para confiar en el certificado: doble clic en `secretos\certs\ca.crt` → Instalar certificado →
   Usuario actual → *Entidades de certificación raíz de confianza*. Reinicia el navegador.

El fichero `.gitattributes` obliga a usar finales de línea de Linux: si Git para Windows los
convirtiera a CRLF, los scripts que crean las bases de datos fallarían dentro del contenedor.

### Datos de demostración (opcional)

Con el sistema recién levantado, esto añade 6 empleados más y dos semanas de fichajes
(con pausas, horas extra y correcciones aprobadas y pendientes) para que la app no esté vacía:

```bash
./scripts/sembrar_demo.sh
```

Los fichajes con fecha pasada no se pueden crear por la API (la hora la pone el servidor), así
que el script escribe dentro del contenedor de Fichajes calculando cada huella con la clave
HMAC. Por eso **solo sirve en un sistema recién creado**: si ya hay fichajes, se niega, para que
no pueda usarse para reescribir un historial real. Para volver a empezar:
`docker compose down -v && docker compose up -d`.

## Pruebas

```bash
# Unitarias (no necesitan el sistema levantado)
cd servicios/fichajes && pip install -r requirements.txt pytest && pytest -v
cd servicios/empleados && pip install -r requirements.txt pytest && pytest -v

# Integración y seguridad contra el sistema levantado (27 pruebas, etiquetadas con STRIDE)
pip install pytest httpx pyotp beautifulsoup4
pytest -v pruebas/test_integracion.py

# Demostración de inmutabilidad: intenta alterar un fichaje y comprueba que la auditoría lo detecta
./pruebas/simular_manipulacion.sh
```

## Seguridad: decisiones principales

- **Una sola puerta**: solo el gateway publica puertos. El resto de contenedores están en redes
  `internal` sin salida a Internet, y cada base de datos en su propia red.
- **Defensa en profundidad**: cada microservicio valida el JWT por su cuenta (firma RS256, emisor,
  audiencia, caducidad) aunque el gateway ya esté delante.
- **Registro inmutable**: el usuario del servicio no tiene `UPDATE` ni `DELETE`, un trigger lo impide
  también al propietario y el hash encadenado con HMAC detecta cualquier cambio hecho por un superusuario.
- **Contenedores endurecidos**: sin root, `read_only`, `cap_drop: ALL`, `no-new-privileges`,
  límites de CPU y memoria, y secretos montados como ficheros (Docker secrets).

El análisis STRIDE completo y la justificación de cada decisión están en el documento de la entrega.

## Estructura

```
bd/                 esquemas SQL e inicialización de cada base de datos
docs/               diagramas (componentes y entidad-relación)
frontend/           PWA React + TypeScript
gateway/            configuración de Traefik
identidad/          realm de Keycloak (clientes, roles, flujo de login con MFA)
pruebas/            pruebas de integración y simulación de manipulación
scripts/            generación de secretos y certificados
servicios/          microservicios FastAPI y módulo común de seguridad
docker-compose.yml  despliegue completo
```

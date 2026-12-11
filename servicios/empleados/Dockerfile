# Imagen del microservicio Empleados. Se construye con contexto servicios/
# para poder copiar el módulo común de seguridad.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICIO=empleados

# Usuario sin privilegios: si alguien consigue ejecutar código dentro del
# contenedor, no es root.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /srv
COPY empleados/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY comun ./comun
COPY empleados/app ./app

USER 10001
EXPOSE 8443

# HTTPS con verificación del cliente (mTLS): solo acepta conexiones de quien
# presente un certificado firmado por la CA interna (el gateway).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8443", \
     "--ssl-certfile", "/run/secrets/tls_empleados_cert", \
     "--ssl-keyfile", "/run/secrets/tls_empleados_clave", \
     "--ssl-ca-certs", "/run/secrets/ca_interna", \
     "--ssl-cert-reqs", "2", \
     "--no-server-header"]

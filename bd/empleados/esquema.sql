-- =====================================================================
-- Base de datos del microservicio Empleados (empresas, centros, plantilla)
-- =====================================================================

CREATE ROLE empleados_propietario LOGIN PASSWORD :'clave_propietario';
CREATE ROLE empleados_app LOGIN PASSWORD :'clave_app';

REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- pgcrypto va en su propio esquema para no mezclar funciones de terceros
-- con nuestras tablas. Lo crea el superusuario porque es una extensión.
CREATE SCHEMA cifrado;
CREATE EXTENSION pgcrypto WITH SCHEMA cifrado;
GRANT USAGE ON SCHEMA cifrado TO empleados_app;

CREATE SCHEMA plantilla AUTHORIZATION empleados_propietario;
GRANT USAGE ON SCHEMA plantilla TO empleados_app;
ALTER ROLE empleados_app SET search_path = plantilla, cifrado;

SET ROLE empleados_propietario;
SET search_path = plantilla;

CREATE TYPE rol_usuario AS ENUM ('empleado', 'encargado', 'administrador', 'auditor');

CREATE TABLE empresas (
    id          UUID          PRIMARY KEY,
    nombre      VARCHAR(150)  NOT NULL,
    cif         VARCHAR(9)    NOT NULL UNIQUE CHECK (cif ~ '^[A-Z][0-9]{7}[0-9A-J]$'),
    creada_en   TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE centros (
    id          UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    empresa_id  UUID          NOT NULL REFERENCES empresas(id),
    nombre      VARCHAR(120)  NOT NULL,
    direccion   VARCHAR(250),
    UNIQUE (empresa_id, nombre)
);

CREATE TABLE empleados (
    -- Mismo identificador que el usuario en Keycloak ("sub" del JWT):
    -- así los servicios enlazan datos sin guardar contraseñas en ningún sitio.
    id            UUID          PRIMARY KEY,
    empresa_id    UUID          NOT NULL REFERENCES empresas(id),
    centro_id     UUID          REFERENCES centros(id),
    nombre        VARCHAR(80)   NOT NULL,
    apellidos     VARCHAR(120)  NOT NULL,
    email         VARCHAR(254)  NOT NULL UNIQUE CHECK (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    -- El DNI es un dato personal: se guarda cifrado (pgcrypto, AES) y la clave
    -- vive fuera de la base de datos, en un Docker secret del servicio.
    dni_cifrado   BYTEA,
    rol           rol_usuario   NOT NULL,
    activo        BOOLEAN       NOT NULL DEFAULT true,
    alta_en       TIMESTAMPTZ   NOT NULL DEFAULT now(),
    baja_en       TIMESTAMPTZ,
    CONSTRAINT baja_coherente CHECK ((activo AND baja_en IS NULL) OR (NOT activo AND baja_en IS NOT NULL))
);
CREATE INDEX idx_empleados_empresa ON empleados (empresa_id, activo);

-- Rastro de acciones administrativas (altas, bajas). Solo se añaden filas.
CREATE TABLE eventos_auditoria (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id  UUID          NOT NULL,
    actor_id    UUID          NOT NULL,
    accion      VARCHAR(40)   NOT NULL,
    objetivo_id UUID,
    detalle     JSONB         NOT NULL DEFAULT '{}'::jsonb,
    momento     TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Row-Level Security: aislamiento entre empresas (multi-cliente).
ALTER TABLE empresas ENABLE ROW LEVEL SECURITY;
ALTER TABLE empresas FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON empresas
    USING (id = current_setting('app.empresa_id', true)::uuid);

ALTER TABLE centros ENABLE ROW LEVEL SECURITY;
ALTER TABLE centros FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON centros
    USING (empresa_id = current_setting('app.empresa_id', true)::uuid);

ALTER TABLE empleados ENABLE ROW LEVEL SECURITY;
ALTER TABLE empleados FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON empleados
    USING (empresa_id = current_setting('app.empresa_id', true)::uuid)
    WITH CHECK (empresa_id = current_setting('app.empresa_id', true)::uuid);

ALTER TABLE eventos_auditoria ENABLE ROW LEVEL SECURITY;
ALTER TABLE eventos_auditoria FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON eventos_auditoria
    USING (empresa_id = current_setting('app.empresa_id', true)::uuid)
    WITH CHECK (empresa_id = current_setting('app.empresa_id', true)::uuid);

-- Permisos mínimos del servicio.
REVOKE ALL ON ALL TABLES IN SCHEMA plantilla FROM PUBLIC;
GRANT SELECT ON empresas, centros TO empleados_app;
GRANT SELECT, INSERT ON empleados TO empleados_app;
-- Dar de baja solo cambia estas dos columnas; el resto de la ficha no se puede editar desde el servicio.
GRANT UPDATE (activo, baja_en) ON empleados TO empleados_app;
GRANT SELECT, INSERT ON eventos_auditoria TO empleados_app;

RESET ROLE;

-- ---------------------------------------------------------------------
-- Datos de demostración (empresa ficticia). Los identificadores coinciden
-- con los usuarios de demo del realm de Keycloak.
-- Se insertan como superusuario, que no está sujeto a RLS.
-- ---------------------------------------------------------------------
INSERT INTO plantilla.empresas (id, nombre, cif) VALUES
    ('7b1f3c2a-0000-4000-8000-000000000001', 'Eventos del Sur Demo S.L.', 'B12345674');

INSERT INTO plantilla.centros (id, empresa_id, nombre, direccion) VALUES
    ('c0000000-0000-4000-8000-000000000001', '7b1f3c2a-0000-4000-8000-000000000001', 'Recinto Norte', 'Polígono Ficticio, nave 1'),
    ('c0000000-0000-4000-8000-000000000002', '7b1f3c2a-0000-4000-8000-000000000001', 'Recinto Sur', 'Avenida Inventada, 12');

INSERT INTO plantilla.empleados (id, empresa_id, centro_id, nombre, apellidos, email, rol) VALUES
    ('a0000000-0000-4000-8000-000000000001', '7b1f3c2a-0000-4000-8000-000000000001', NULL, 'Ana', 'Admin Demo', 'ana.admin@jornadasegura.test', 'administrador'),
    ('a0000000-0000-4000-8000-000000000002', '7b1f3c2a-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'Carlos', 'Encargado Demo', 'carlos.encargado@jornadasegura.test', 'encargado'),
    ('a0000000-0000-4000-8000-000000000003', '7b1f3c2a-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'Lucía', 'Empleada Demo', 'lucia.empleada@jornadasegura.test', 'empleado'),
    ('a0000000-0000-4000-8000-000000000004', '7b1f3c2a-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002', 'Pablo', 'Empleado Demo', 'pablo.empleado@jornadasegura.test', 'empleado'),
    ('a0000000-0000-4000-8000-000000000005', '7b1f3c2a-0000-4000-8000-000000000001', NULL, 'Inés', 'Auditora Demo', 'ines.auditora@jornadasegura.test', 'auditor'),
    -- Usuarios que solo usan las pruebas automáticas: tienen el TOTP ya configurado
    -- para que los tests no choquen con el móvil de quien hace la demo con Ana y Carlos.
    ('a0000000-0000-4000-8000-000000000007', '7b1f3c2a-0000-4000-8000-000000000001', NULL, 'Admin', 'Pruebas Automáticas', 'prueba.admin@jornadasegura.test', 'administrador'),
    ('a0000000-0000-4000-8000-000000000008', '7b1f3c2a-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002', 'Encargado', 'Pruebas Automáticas', 'prueba.encargado@jornadasegura.test', 'encargado');

-- Segunda empresa: sirve para demostrar que una empresa no ve los datos de otra.
INSERT INTO plantilla.empresas (id, nombre, cif) VALUES
    ('7b1f3c2a-0000-4000-8000-000000000002', 'Hostelería Ejemplo Demo S.L.', 'B87654321');
INSERT INTO plantilla.empleados (id, empresa_id, centro_id, nombre, apellidos, email, rol) VALUES
    ('a0000000-0000-4000-8000-000000000006', '7b1f3c2a-0000-4000-8000-000000000002', NULL, 'Marta', 'Otra Empresa Demo', 'marta.otra@jornadasegura.test', 'empleado');

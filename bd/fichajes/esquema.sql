-- =====================================================================
-- Base de datos del microservicio Fichajes (registro de jornada)
-- Requisito clave: ningún fichaje puede modificarse ni borrarse sin que
-- se note, ni siquiera por un administrador con acceso a la base de datos.
-- =====================================================================

-- Dos roles separados: el propietario crea las tablas y el servicio se
-- conecta con un usuario que solo tiene los permisos imprescindibles.
-- Si alguien roba la cadena de conexión del servicio, no puede alterar el esquema.
CREATE ROLE fichajes_propietario LOGIN PASSWORD :'clave_propietario';
CREATE ROLE fichajes_app LOGIN PASSWORD :'clave_app';

-- Cerramos el esquema public: por defecto cualquiera puede crear objetos ahí.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA jornada AUTHORIZATION fichajes_propietario;
GRANT USAGE ON SCHEMA jornada TO fichajes_app;
ALTER ROLE fichajes_app SET search_path = jornada;

SET ROLE fichajes_propietario;
SET search_path = jornada;

CREATE TYPE tipo_fichaje AS ENUM ('entrada', 'pausa', 'reanudacion', 'salida', 'correccion');
CREATE TYPE estado_solicitud AS ENUM ('pendiente', 'aprobada', 'rechazada');

-- ---------------------------------------------------------------------
-- registros: el registro legal de jornada (art. 34.9 ET).
-- Cada fila guarda la huella de la anterior de su empresa (hash encadenado).
-- ---------------------------------------------------------------------
CREATE TABLE registros (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id         UUID          NOT NULL,
    empleado_id        UUID          NOT NULL,  -- "sub" del usuario en Keycloak
    tipo               tipo_fichaje  NOT NULL,
    -- La hora la pone siempre el servidor: el móvil del empleado no es de fiar.
    momento            TIMESTAMPTZ   NOT NULL,
    -- Solo en correcciones: a qué registro corrige y qué hora propone.
    corrige_a          BIGINT        REFERENCES registros(id),
    momento_corregido  TIMESTAMPTZ,
    motivo             VARCHAR(500),
    registrado_por     UUID          NOT NULL,  -- quién lo grabó (empleado o encargado)
    hash_anterior      CHAR(64)      NOT NULL,
    hash               CHAR(64)      NOT NULL UNIQUE,
    -- Restricciones: la base de datos rechaza datos incoherentes aunque la API falle.
    CONSTRAINT correccion_completa CHECK (
        (tipo = 'correccion' AND corrige_a IS NOT NULL AND momento_corregido IS NOT NULL AND motivo IS NOT NULL)
        OR (tipo <> 'correccion' AND corrige_a IS NULL AND momento_corregido IS NULL)
    ),
    CONSTRAINT hash_hex CHECK (hash ~ '^[0-9a-f]{64}$' AND hash_anterior ~ '^[0-9a-f]{64}$'),
    -- Dos registros no pueden colgar del mismo anterior: la cadena de cada
    -- empresa nunca se bifurca, ni siquiera con fichajes simultáneos.
    CONSTRAINT cadena_sin_bifurcar UNIQUE (empresa_id, hash_anterior)
);
CREATE INDEX idx_registros_empresa_id ON registros (empresa_id, id);
CREATE INDEX idx_registros_empleado ON registros (empleado_id, momento);

-- Segunda barrera además de los permisos: un trigger que impide UPDATE y
-- DELETE incluso al propietario de la tabla. Solo un superusuario podría
-- desactivarlo, y aun así el hash encadenado delataría el cambio.
CREATE FUNCTION impedir_modificacion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Los registros de jornada son inmutables: operación % no permitida', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

CREATE TRIGGER registros_inmutables
    BEFORE UPDATE OR DELETE ON registros
    FOR EACH ROW EXECUTE FUNCTION impedir_modificacion();
CREATE TRIGGER registros_sin_truncate
    BEFORE TRUNCATE ON registros
    FOR EACH STATEMENT EXECUTE FUNCTION impedir_modificacion();

-- ---------------------------------------------------------------------
-- solicitudes_correccion: el empleado pide corregir, el encargado decide.
-- Esta tabla sí cambia de estado; el registro legal no se toca nunca.
-- ---------------------------------------------------------------------
CREATE TABLE solicitudes_correccion (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id         UUID              NOT NULL,
    registro_id        BIGINT            NOT NULL REFERENCES registros(id),
    empleado_id        UUID              NOT NULL,
    momento_propuesto  TIMESTAMPTZ       NOT NULL,
    motivo             VARCHAR(500)      NOT NULL CHECK (length(trim(motivo)) >= 5),
    estado             estado_solicitud  NOT NULL DEFAULT 'pendiente',
    creada_en          TIMESTAMPTZ       NOT NULL DEFAULT now(),
    resuelta_por       UUID,
    resuelta_en        TIMESTAMPTZ,
    CONSTRAINT resolucion_coherente CHECK (
        (estado = 'pendiente' AND resuelta_por IS NULL AND resuelta_en IS NULL)
        OR (estado <> 'pendiente' AND resuelta_por IS NOT NULL AND resuelta_en IS NOT NULL)
    )
);
CREATE INDEX idx_solicitudes_empresa_estado ON solicitudes_correccion (empresa_id, estado);

-- ---------------------------------------------------------------------
-- Row-Level Security: cada consulta solo ve las filas de la empresa del
-- usuario. El servicio fija app.empresa_id en cada transacción a partir del
-- JWT; si un fallo en el código olvidara filtrar, la base de datos lo hace.
-- FORCE hace que la regla se aplique también al propietario.
-- ---------------------------------------------------------------------
ALTER TABLE registros ENABLE ROW LEVEL SECURITY;
ALTER TABLE registros FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON registros
    USING (empresa_id = current_setting('app.empresa_id', true)::uuid)
    WITH CHECK (empresa_id = current_setting('app.empresa_id', true)::uuid);

ALTER TABLE solicitudes_correccion ENABLE ROW LEVEL SECURITY;
ALTER TABLE solicitudes_correccion FORCE ROW LEVEL SECURITY;
CREATE POLICY aislamiento_empresa ON solicitudes_correccion
    USING (empresa_id = current_setting('app.empresa_id', true)::uuid)
    WITH CHECK (empresa_id = current_setting('app.empresa_id', true)::uuid);

-- ---------------------------------------------------------------------
-- Permisos mínimos del servicio:
--  * registros: solo leer e insertar (nunca UPDATE ni DELETE).
--  * solicitudes: insertar, leer y cambiar ÚNICAMENTE las columnas de resolución.
-- ---------------------------------------------------------------------
REVOKE ALL ON ALL TABLES IN SCHEMA jornada FROM PUBLIC;
GRANT SELECT, INSERT ON registros TO fichajes_app;
GRANT SELECT, INSERT ON solicitudes_correccion TO fichajes_app;
GRANT UPDATE (estado, resuelta_por, resuelta_en) ON solicitudes_correccion TO fichajes_app;

RESET ROLE;

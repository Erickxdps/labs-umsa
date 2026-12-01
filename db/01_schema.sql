-- =====================================================================
--  Sistema de Control de Uso de Laboratorios — Carrera de Informática UMSA
--  Esquema de base de datos (PostgreSQL 14+)
--
--  Las reglas de negocio críticas viven en el MOTOR, no solo en la app:
--    * choques de horario   -> restricciones EXCLUDE (GiST)
--    * capacidad / fechas   -> CHECK + triggers
--    * trazabilidad         -> trigger genérico de auditoría (JSONB)
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;   -- '=' dentro de índices GiST
CREATE EXTENSION IF NOT EXISTS citext;       -- correos/usuarios sin distinguir mayúsculas

-- Rango de horas del día (PostgreSQL no trae uno nativo para TIME)
DO $$ BEGIN
    CREATE TYPE timerange AS RANGE (subtype = time);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------------------------------------------------------------------
--  Catálogos
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS laboratorio (
    id            serial PRIMARY KEY,
    codigo        varchar(20)  NOT NULL UNIQUE,
    nombre        varchar(100) NOT NULL,
    ubicacion     varchar(150),
    -- Capacidad y equipos son opcionales: se completan cuando el encargado tenga el dato real
    capacidad     smallint     CHECK (capacidad BETWEEN 1 AND 200),
    nro_equipos   smallint     CHECK (nro_equipos BETWEEN 0 AND 200),
    estado        varchar(15)  NOT NULL DEFAULT 'operativo'
                  CHECK (estado IN ('operativo', 'mantenimiento', 'cerrado')),
    descripcion   text,
    creado_en     timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS docente (
    id            serial PRIMARY KEY,
    ci            varchar(15)  UNIQUE,                -- opcional (dato personal)
    titulo        varchar(10),                        -- Lic., M.Sc., Ph.D., Ing.
    nombres       varchar(80)  NOT NULL,
    apellidos     varchar(80)  NOT NULL,
    email         citext       UNIQUE,
    telefono      varchar(20),
    categoria     varchar(20)  CHECK (categoria IN ('titular', 'interino', 'invitado', 'auxiliar')),
    activo        boolean      NOT NULL DEFAULT true,
    creado_en     timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS materia (
    id            serial PRIMARY KEY,
    sigla         varchar(12)  NOT NULL UNIQUE,
    nombre        varchar(120) NOT NULL,
    semestre      smallint     CHECK (semestre BETWEEN 1 AND 10),
    activa        boolean      NOT NULL DEFAULT true
);

-- Periodo académico: "I/2026", "II/2026", "VERANO/2026"...
CREATE TABLE IF NOT EXISTS gestion (
    id            serial PRIMARY KEY,
    nombre        varchar(20)  NOT NULL UNIQUE,
    fecha_inicio  date         NOT NULL,
    fecha_fin     date         NOT NULL,
    activa        boolean      NOT NULL DEFAULT false,
    CHECK (fecha_fin > fecha_inicio),
    -- Dos gestiones no pueden compartir días (si no, los choques de horario se escaparían)
    CONSTRAINT ex_gestion_fechas EXCLUDE USING gist (daterange(fecha_inicio, fecha_fin, '[]') WITH &&)
);
-- Solo puede haber UNA gestión activa a la vez
CREATE UNIQUE INDEX IF NOT EXISTS ux_gestion_una_activa ON gestion (activa) WHERE activa;

-- ---------------------------------------------------------------------
--  Usuarios del sistema
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuario (
    id             serial PRIMARY KEY,
    username       citext       NOT NULL UNIQUE,
    nombre         varchar(120) NOT NULL,
    password_hash  varchar(255) NOT NULL,
    rol            varchar(10)  NOT NULL CHECK (rol IN ('admin', 'encargado', 'docente')),
    docente_id     int UNIQUE REFERENCES docente(id) ON DELETE RESTRICT,
    activo         boolean      NOT NULL DEFAULT true,
    ultimo_acceso  timestamptz,
    creado_en      timestamptz  NOT NULL DEFAULT now(),
    -- un usuario con rol docente debe estar vinculado a su ficha de docente
    CHECK (rol <> 'docente' OR docente_id IS NOT NULL)
);

-- ---------------------------------------------------------------------
--  Horario regular (asignación semanal de laboratorio por materia/paralelo)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS horario (
    id              serial PRIMARY KEY,
    gestion_id      int NOT NULL REFERENCES gestion(id)     ON DELETE CASCADE,
    laboratorio_id  int NOT NULL REFERENCES laboratorio(id) ON DELETE RESTRICT,
    docente_id      int NOT NULL REFERENCES docente(id)     ON DELETE RESTRICT,
    materia_id      int NOT NULL REFERENCES materia(id)     ON DELETE RESTRICT,
    paralelo        varchar(3) NOT NULL DEFAULT 'A',
    dia_semana      smallint   NOT NULL CHECK (dia_semana BETWEEN 1 AND 6),  -- 1=lunes … 6=sábado
    hora_inicio     time       NOT NULL,
    hora_fin        time       NOT NULL,
    CHECK (hora_fin > hora_inicio),
    CHECK (hora_inicio >= '06:45' AND hora_fin <= '22:00'),
    -- Un laboratorio no puede tener dos clases que se crucen el mismo día
    CONSTRAINT ex_horario_lab EXCLUDE USING gist (
        gestion_id WITH =, laboratorio_id WITH =, dia_semana WITH =,
        timerange(hora_inicio, hora_fin) WITH &&),
    -- Un docente no puede dictar dos clases DISTINTAS a la vez. La misma clase
    -- (materia + paralelo) sí puede ocupar varios laboratorios: "LASIN 1 y LASIN 2".
    CONSTRAINT ex_horario_docente EXCLUDE USING gist (
        gestion_id WITH =, docente_id WITH =, dia_semana WITH =,
        (materia_id::text || '-' || paralelo) WITH <>,
        timerange(hora_inicio, hora_fin) WITH &&)
);

-- ---------------------------------------------------------------------
--  Reservas eventuales (clases de reposición, exámenes, talleres)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reserva (
    id              serial PRIMARY KEY,
    laboratorio_id  int  NOT NULL REFERENCES laboratorio(id) ON DELETE RESTRICT,
    docente_id      int  NOT NULL REFERENCES docente(id)     ON DELETE RESTRICT,
    materia_id      int  REFERENCES materia(id)              ON DELETE RESTRICT,
    fecha           date NOT NULL,
    hora_inicio     time NOT NULL,
    hora_fin        time NOT NULL,
    motivo          varchar(200) NOT NULL,
    estado          varchar(10)  NOT NULL DEFAULT 'pendiente'
                    CHECK (estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')),
    respuesta       varchar(200),
    solicitado_por  int REFERENCES usuario(id),
    atendido_por    int REFERENCES usuario(id),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    CHECK (hora_fin > hora_inicio),
    -- Dos reservas vigentes no pueden cruzarse en el mismo laboratorio
    CONSTRAINT ex_reserva_lab EXCLUDE USING gist (
        laboratorio_id WITH =, fecha WITH =,
        timerange(hora_inicio, hora_fin) WITH &&)
        WHERE (estado IN ('pendiente', 'aprobada')),
    -- Un docente no puede tener dos reservas vigentes a la misma hora
    CONSTRAINT ex_reserva_docente EXCLUDE USING gist (
        docente_id WITH =, fecha WITH =,
        timerange(hora_inicio, hora_fin) WITH &&)
        WHERE (estado IN ('pendiente', 'aprobada'))
);

-- ---------------------------------------------------------------------
--  Registro de uso (la bitácora: quién usó qué laboratorio y cuándo)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS registro_uso (
    id               serial PRIMARY KEY,
    laboratorio_id   int  NOT NULL REFERENCES laboratorio(id) ON DELETE RESTRICT,
    docente_id       int  NOT NULL REFERENCES docente(id)     ON DELETE RESTRICT,
    materia_id       int  REFERENCES materia(id)              ON DELETE RESTRICT,
    horario_id       int  REFERENCES horario(id)              ON DELETE SET NULL,
    reserva_id       int  REFERENCES reserva(id)              ON DELETE SET NULL,
    paralelo         varchar(3),
    fecha            date NOT NULL DEFAULT current_date,
    hora_ingreso     time NOT NULL,
    hora_salida      time,
    nro_estudiantes  smallint NOT NULL DEFAULT 0 CHECK (nro_estudiantes >= 0),
    tema             varchar(200) NOT NULL,
    observaciones    text,
    registrado_por   int REFERENCES usuario(id),
    creado_en        timestamptz NOT NULL DEFAULT now(),
    CHECK (hora_salida IS NULL OR hora_salida > hora_ingreso),
    -- Un uso viene del horario regular, de una reserva o es eventual (nunca de ambos)
    CONSTRAINT ck_uso_origen_unico CHECK (num_nonnulls(horario_id, reserva_id) <= 1),
    -- Un laboratorio no puede estar ocupado por dos clases a la vez.
    -- Sin hora de salida el rango queda abierto [ingreso, ∞): ocupado el resto del día.
    CONSTRAINT ex_uso_lab EXCLUDE USING gist (
        laboratorio_id WITH =, fecha WITH =,
        timerange(hora_ingreso, hora_salida) WITH &&),
    -- Un docente no puede dar dos clases distintas a la vez
    -- (la misma clase repartida en dos laboratorios sí se permite)
    CONSTRAINT ex_uso_docente EXCLUDE USING gist (
        docente_id WITH =, fecha WITH =,
        (coalesce(materia_id, 0)::text || '-' || coalesce(paralelo, '')) WITH <>,
        timerange(hora_ingreso, hora_salida) WITH &&)
);

-- ---------------------------------------------------------------------
--  Incidencias de equipos / infraestructura
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS incidencia (
    id                serial PRIMARY KEY,
    laboratorio_id    int NOT NULL REFERENCES laboratorio(id) ON DELETE RESTRICT,
    registro_uso_id   int REFERENCES registro_uso(id) ON DELETE SET NULL,
    nro_equipo        varchar(10),
    tipo              varchar(15) NOT NULL
                      CHECK (tipo IN ('hardware', 'software', 'red', 'electrico', 'mobiliario', 'otro')),
    prioridad         varchar(6)  NOT NULL DEFAULT 'media' CHECK (prioridad IN ('baja', 'media', 'alta')),
    descripcion       text NOT NULL,
    estado            varchar(12) NOT NULL DEFAULT 'abierta'
                      CHECK (estado IN ('abierta', 'en_proceso', 'resuelta')),
    solucion          text,
    reportado_por     int REFERENCES usuario(id),
    fecha_reporte     timestamptz NOT NULL DEFAULT now(),
    fecha_resolucion  timestamptz,
    CHECK ((estado = 'resuelta') = (fecha_resolucion IS NOT NULL)),
    CHECK (fecha_resolucion IS NULL OR fecha_resolucion >= fecha_reporte)
);

-- ---------------------------------------------------------------------
--  Auditoría
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS auditoria (
    id          bigserial PRIMARY KEY,
    tabla       varchar(40) NOT NULL,
    operacion   char(1)     NOT NULL CHECK (operacion IN ('I', 'U', 'D')),
    registro_id int,
    antes       jsonb,
    despues     jsonb,
    usuario     varchar(60),
    fecha       timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
--  Índices para las consultas frecuentes
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_uso_fecha            ON registro_uso (fecha);
CREATE INDEX IF NOT EXISTS ix_uso_docente          ON registro_uso (docente_id, fecha);
CREATE INDEX IF NOT EXISTS ix_uso_abierto          ON registro_uso (laboratorio_id, fecha) WHERE hora_salida IS NULL;
CREATE INDEX IF NOT EXISTS ix_uso_horario_fecha    ON registro_uso (horario_id, fecha) WHERE horario_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_uso_reserva          ON registro_uso (reserva_id) WHERE reserva_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_reserva_fecha        ON reserva (fecha);
CREATE INDEX IF NOT EXISTS ix_reserva_docente      ON reserva (docente_id, fecha);
CREATE INDEX IF NOT EXISTS ix_incidencia_lab_abierta ON incidencia (laboratorio_id, estado) WHERE estado <> 'resuelta';
CREATE INDEX IF NOT EXISTS ix_incidencia_uso       ON incidencia (registro_uso_id) WHERE registro_uso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_auditoria_fecha      ON auditoria (fecha DESC);
CREATE INDEX IF NOT EXISTS ix_auditoria_registro   ON auditoria (tabla, registro_id, fecha DESC);

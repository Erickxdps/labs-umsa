-- =====================================================================
--  Lógica en el motor: funciones, triggers y vistas
-- =====================================================================

-- ---------------------------------------------------------------------
--  1. Validaciones de registro_uso (al insertar o al cambiar el dato)
--     * el laboratorio debe estar operativo
--     * no superar la capacidad del laboratorio
--     * el docente debe estar activo
--     * no se registran usos de fechas futuras
--       (no se usa un CHECK con current_date porque no sería inmutable)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_validar_uso() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_lab laboratorio%ROWTYPE;
    v_activo boolean;
BEGIN
    SELECT * INTO v_lab FROM laboratorio WHERE id = NEW.laboratorio_id;

    IF (TG_OP = 'INSERT' OR NEW.laboratorio_id IS DISTINCT FROM OLD.laboratorio_id)
       AND v_lab.estado <> 'operativo' THEN
        RAISE EXCEPTION 'El laboratorio % está en estado "%" y no puede usarse',
            v_lab.codigo, v_lab.estado USING ERRCODE = 'check_violation';
    END IF;

    IF v_lab.capacidad IS NOT NULL AND NEW.nro_estudiantes > v_lab.capacidad THEN
        RAISE EXCEPTION 'El laboratorio % tiene capacidad para % estudiantes (se indicaron %)',
            v_lab.codigo, v_lab.capacidad, NEW.nro_estudiantes USING ERRCODE = 'check_violation';
    END IF;

    IF (TG_OP = 'INSERT' OR NEW.fecha IS DISTINCT FROM OLD.fecha) AND NEW.fecha > current_date THEN
        RAISE EXCEPTION 'No se puede registrar el uso de una fecha futura (%)',
            to_char(NEW.fecha, 'DD/MM/YYYY') USING ERRCODE = 'check_violation';
    END IF;

    IF TG_OP = 'INSERT' OR NEW.docente_id IS DISTINCT FROM OLD.docente_id THEN
        SELECT activo INTO v_activo FROM docente WHERE id = NEW.docente_id;
        IF NOT v_activo THEN
            RAISE EXCEPTION 'El docente está inactivo' USING ERRCODE = 'check_violation';
        END IF;
    END IF;

    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS tg_validar_uso ON registro_uso;
CREATE TRIGGER tg_validar_uso BEFORE INSERT OR UPDATE ON registro_uso
    FOR EACH ROW EXECUTE FUNCTION fn_validar_uso();

-- ---------------------------------------------------------------------
--  2. Reserva vs. horario regular (en ambos sentidos).
--     Las EXCLUDE solo comparan filas de una misma tabla; el cruce entre
--     tablas se resuelve con triggers. Se valida laboratorio Y docente.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_validar_reserva() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_choque record;
BEGIN
    IF NEW.estado NOT IN ('pendiente', 'aprobada') THEN
        RETURN NEW;
    END IF;

    SELECT m.sigla, h.paralelo, h.hora_inicio, h.hora_fin,
           (h.laboratorio_id = NEW.laboratorio_id) AS mismo_lab
      INTO v_choque
      FROM horario h
      JOIN gestion g ON g.id = h.gestion_id
      JOIN materia m ON m.id = h.materia_id
     WHERE (h.laboratorio_id = NEW.laboratorio_id OR h.docente_id = NEW.docente_id)
       AND NEW.fecha BETWEEN g.fecha_inicio AND g.fecha_fin
       AND h.dia_semana = extract(isodow FROM NEW.fecha)
       AND timerange(h.hora_inicio, h.hora_fin) && timerange(NEW.hora_inicio, NEW.hora_fin)
     LIMIT 1;

    IF FOUND THEN
        RAISE EXCEPTION '%',
            CASE WHEN v_choque.mismo_lab
                 THEN format('El laboratorio tiene clase regular de %s paralelo %s (%s - %s)',
                             v_choque.sigla, v_choque.paralelo,
                             to_char(v_choque.hora_inicio, 'HH24:MI'), to_char(v_choque.hora_fin, 'HH24:MI'))
                 ELSE format('El docente tiene clase regular de %s paralelo %s en otro laboratorio (%s - %s)',
                             v_choque.sigla, v_choque.paralelo,
                             to_char(v_choque.hora_inicio, 'HH24:MI'), to_char(v_choque.hora_fin, 'HH24:MI'))
            END USING ERRCODE = 'exclusion_violation';
    END IF;

    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS tg_validar_reserva ON reserva;
CREATE TRIGGER tg_validar_reserva BEFORE INSERT OR UPDATE ON reserva
    FOR EACH ROW EXECUTE FUNCTION fn_validar_reserva();

CREATE OR REPLACE FUNCTION fn_validar_horario_reserva() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_res record;
BEGIN
    SELECT r.fecha, r.hora_inicio, r.hora_fin INTO v_res
      FROM reserva r
      JOIN gestion g ON g.id = NEW.gestion_id
     WHERE r.estado IN ('pendiente', 'aprobada')
       AND (r.laboratorio_id = NEW.laboratorio_id OR r.docente_id = NEW.docente_id)
       AND r.fecha BETWEEN greatest(g.fecha_inicio, current_date) AND g.fecha_fin
       AND extract(isodow FROM r.fecha) = NEW.dia_semana
       AND timerange(r.hora_inicio, r.hora_fin) && timerange(NEW.hora_inicio, NEW.hora_fin)
     ORDER BY r.fecha
     LIMIT 1;

    IF FOUND THEN
        RAISE EXCEPTION 'Choca con una reserva vigente del % (% - %)',
            to_char(v_res.fecha, 'DD/MM/YYYY'),
            to_char(v_res.hora_inicio, 'HH24:MI'), to_char(v_res.hora_fin, 'HH24:MI')
            USING ERRCODE = 'exclusion_violation';
    END IF;

    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS tg_validar_horario_reserva ON horario;
CREATE TRIGGER tg_validar_horario_reserva BEFORE INSERT OR UPDATE ON horario
    FOR EACH ROW EXECUTE FUNCTION fn_validar_horario_reserva();

-- ---------------------------------------------------------------------
--  3. Al resolver una incidencia se sella la fecha automáticamente
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_incidencia_fecha() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.estado = 'resuelta' AND NEW.fecha_resolucion IS NULL THEN
        NEW.fecha_resolucion := now();
    ELSIF NEW.estado <> 'resuelta' THEN
        NEW.fecha_resolucion := NULL;
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS tg_incidencia_fecha ON incidencia;
CREATE TRIGGER tg_incidencia_fecha BEFORE INSERT OR UPDATE ON incidencia
    FOR EACH ROW EXECUTE FUNCTION fn_incidencia_fecha();

-- ---------------------------------------------------------------------
--  4. Auditoría genérica: guarda el antes/después en JSONB.
--     * nunca guarda password_hash
--     * ignora los cambios que solo tocan ultimo_acceso (cada login)
--     La app indica quién hizo el cambio con set_config('app.usuario', ...)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_auditar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario text := coalesce(nullif(current_setting('app.usuario', true), ''), session_user);
    v_old jsonb;
    v_new jsonb;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN v_old := to_jsonb(OLD) - 'password_hash'; END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN v_new := to_jsonb(NEW) - 'password_hash'; END IF;

    IF TG_OP = 'INSERT' THEN
        INSERT INTO auditoria (tabla, operacion, registro_id, despues, usuario)
        VALUES (TG_TABLE_NAME, 'I', NEW.id, v_new, v_usuario);
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        IF (v_old - 'ultimo_acceso') = (v_new - 'ultimo_acceso')
           -- un cambio de contraseña sí se registra (sin el hash)
           AND (to_jsonb(OLD) -> 'password_hash') IS NOT DISTINCT FROM (to_jsonb(NEW) -> 'password_hash') THEN
            RETURN NEW;
        END IF;
        INSERT INTO auditoria (tabla, operacion, registro_id, antes, despues, usuario)
        VALUES (TG_TABLE_NAME, 'U', NEW.id, v_old, v_new, v_usuario);
        RETURN NEW;
    ELSE
        INSERT INTO auditoria (tabla, operacion, registro_id, antes, usuario)
        VALUES (TG_TABLE_NAME, 'D', OLD.id, v_old, v_usuario);
        RETURN OLD;
    END IF;
END $$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['laboratorio','docente','materia','gestion','horario',
                             'reserva','registro_uso','incidencia','usuario'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS tg_auditar ON %I', t);
        EXECUTE format('CREATE TRIGGER tg_auditar AFTER INSERT OR UPDATE OR DELETE ON %I
                        FOR EACH ROW EXECUTE FUNCTION fn_auditar()', t);
    END LOOP;
END $$;

-- ---------------------------------------------------------------------
--  5. Vistas para la aplicación y los reportes
-- ---------------------------------------------------------------------

-- Detalle legible de cada uso, con su duración en minutos
CREATE OR REPLACE VIEW v_uso_detalle AS
SELECT u.id, u.fecha, u.hora_ingreso, u.hora_salida,
       CASE WHEN u.hora_salida IS NOT NULL
            THEN (extract(epoch FROM u.hora_salida - u.hora_ingreso) / 60)::int END AS minutos,
       u.nro_estudiantes, u.tema, u.observaciones, u.paralelo,
       u.laboratorio_id, l.codigo AS lab_codigo, l.nombre AS lab_nombre,
       u.docente_id, concat_ws(' ', d.titulo, d.nombres, d.apellidos) AS docente,
       u.materia_id, m.sigla, m.nombre AS materia,
       CASE WHEN u.horario_id IS NOT NULL THEN 'regular'
            WHEN u.reserva_id IS NOT NULL THEN 'reserva'
            ELSE 'eventual' END AS origen,
       u.horario_id, u.reserva_id
  FROM registro_uso u
  JOIN laboratorio l ON l.id = u.laboratorio_id
  JOIN docente d     ON d.id = u.docente_id
  LEFT JOIN materia m ON m.id = u.materia_id;

-- Horario regular legible
CREATE OR REPLACE VIEW v_horario_detalle AS
SELECT h.id, h.gestion_id, g.nombre AS gestion, h.dia_semana,
       (ARRAY['Lunes','Martes','Miércoles','Jueves','Viernes','Sábado'])[h.dia_semana] AS dia,
       h.hora_inicio, h.hora_fin, h.paralelo,
       h.laboratorio_id, l.codigo AS lab_codigo,
       h.docente_id, concat_ws(' ', d.titulo, d.nombres, d.apellidos) AS docente,
       h.materia_id, m.sigla, m.nombre AS materia
  FROM horario h
  JOIN gestion g     ON g.id = h.gestion_id
  JOIN laboratorio l ON l.id = h.laboratorio_id
  JOIN docente d     ON d.id = h.docente_id
  JOIN materia m     ON m.id = h.materia_id;

-- Estado actual de cada laboratorio (para el tablero "en vivo")
CREATE OR REPLACE VIEW v_estado_laboratorios AS
SELECT l.id, l.codigo, l.nombre, l.ubicacion, l.capacidad, l.nro_equipos, l.estado,
       u.id AS uso_id, u.hora_ingreso, u.nro_estudiantes,
       concat_ws(' ', d.titulo, d.nombres, d.apellidos) AS docente, m.sigla,
       (SELECT count(*) FROM incidencia i
         WHERE i.laboratorio_id = l.id AND i.estado <> 'resuelta') AS incidencias_abiertas,
       l.descripcion
  FROM laboratorio l
  LEFT JOIN registro_uso u ON u.laboratorio_id = l.id
                          AND u.fecha = current_date AND u.hora_salida IS NULL
  LEFT JOIN docente d ON d.id = u.docente_id
  LEFT JOIN materia m ON m.id = u.materia_id;

-- ---------------------------------------------------------------------
--  6. Cumplimiento: clases programadas vs. clases realmente registradas.
--     Genera cada sesión esperada del horario entre dos fechas (solo las
--     que ya terminaron) y la cruza con la bitácora.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_cumplimiento(p_desde date, p_hasta date)
RETURNS TABLE (
    docente_id int, docente text,
    programadas bigint, registradas bigint, porcentaje numeric
) LANGUAGE sql STABLE AS $$
    WITH dias AS (
        SELECT d::date AS fecha FROM generate_series(p_desde, p_hasta, interval '1 day') d
    ),
    esperadas AS (
        SELECT h.id AS horario_id, h.docente_id, dias.fecha
          FROM horario h
          JOIN gestion g ON g.id = h.gestion_id
          JOIN dias ON dias.fecha BETWEEN g.fecha_inicio AND g.fecha_fin
                   AND extract(isodow FROM dias.fecha) = h.dia_semana
         WHERE dias.fecha < current_date
            OR (dias.fecha = current_date AND h.hora_fin <= localtime)
    )
    SELECT d.id, concat_ws(' ', d.titulo, d.nombres, d.apellidos),
           count(*) AS programadas,
           count(u.id) AS registradas,
           round(100.0 * count(u.id) / nullif(count(*), 0), 1)
      FROM esperadas e
      JOIN docente d ON d.id = e.docente_id
      LEFT JOIN LATERAL (
            SELECT r.id FROM registro_uso r
             WHERE r.horario_id = e.horario_id AND r.fecha = e.fecha
             LIMIT 1) u ON true
     GROUP BY d.id, d.apellidos, d.nombres
     ORDER BY 5 NULLS LAST, 2;
$$;

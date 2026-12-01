"""Las reglas de negocio se cumplen dentro de PostgreSQL, aunque alguien
inserte datos sin pasar por la aplicación."""
from datetime import date, timedelta

import psycopg
import pytest
from psycopg import errors


def ids(db):
    lab = db.execute("SELECT id, capacidad FROM laboratorio WHERE codigo = 'LAB-1'").fetchone()
    docs = [r[0] for r in db.execute("SELECT id FROM docente ORDER BY id")]
    gest = db.execute("SELECT id FROM gestion WHERE activa").fetchone()[0]
    mat = db.execute("SELECT id FROM materia ORDER BY id LIMIT 1").fetchone()[0]
    return lab, docs, gest, mat


def un_domingo_pasado():
    d = date.today() - timedelta(days=7)
    while d.isoweekday() != 7:
        d -= timedelta(days=1)
    return d


def test_horario_no_permite_choque_de_laboratorio(db):
    (lab, _), docs, gest, mat = ids(db)
    # Lunes 08:00-10:00 en LAB-1 ya está ocupado en la demo
    with pytest.raises(errors.ExclusionViolation) as e:
        db.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                         dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,'Z',1,'09:00','11:00')""",
                   (gest, lab, docs[7], mat))
    assert e.value.diag.constraint_name == "ex_horario_lab"


def test_horario_permite_clases_contiguas(db):
    (lab, _), docs, gest, mat = ids(db)
    # 10:00 termina una y empieza otra: los rangos [) no se solapan
    with db.transaction(force_rollback=True):
        db.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                         dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,'Z',1,'06:45','08:00')""",
                   (gest, lab, docs[7], mat))


def test_horario_no_permite_docente_en_dos_labs(db):
    _, docs, gest, mat = ids(db)
    otro_lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-2'").fetchone()[0]
    # El docente 1 (Quispe) tiene lunes 08:00-10:00 en LAB-1
    with pytest.raises(errors.ExclusionViolation) as e:
        db.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                         dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,'Z',1,'08:30','09:30')""",
                   (gest, otro_lab, docs[0], mat))
    assert e.value.diag.constraint_name == "ex_horario_docente"


def test_uso_supera_capacidad(db):
    (lab, cap), docs, _, _ = ids(db)
    with pytest.raises(errors.CheckViolation, match="capacidad"):
        db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso, hora_salida,
                         nro_estudiantes, tema) VALUES (%s,%s,%s,'07:00','07:30',%s,'x')""",
                   (lab, docs[0], un_domingo_pasado(), cap + 1))


def test_uso_fecha_futura(db):
    (lab, _), docs, _, _ = ids(db)
    with pytest.raises(errors.CheckViolation, match="futura"):
        db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso, tema)
                      VALUES (%s,%s,current_date + 3,'07:00','x')""", (lab, docs[0]))


def test_uso_abierto_bloquea_el_resto_del_dia(db):
    (lab, _), docs, _, _ = ids(db)
    dom = un_domingo_pasado()
    with db.transaction(force_rollback=True):
        db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso, tema)
                      VALUES (%s,%s,%s,'09:00','sin salida')""", (lab, docs[0], dom))
        with pytest.raises(errors.ExclusionViolation) as e:
            with db.transaction():
                db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso,
                                 hora_salida, tema) VALUES (%s,%s,%s,'15:00','16:00','otro')""",
                           (lab, docs[1], dom))
        assert e.value.diag.constraint_name == "ex_uso_lab"
        # Antes del ingreso sí está libre
        db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso, hora_salida, tema)
                      VALUES (%s,%s,%s,'07:00','08:30','temprano')""", (lab, docs[1], dom))


def test_laboratorio_en_mantenimiento_no_se_usa(db):
    lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'P4-LAB'").fetchone()[0]
    _, docs, _, _ = ids(db)
    with db.transaction(force_rollback=True):
        db.execute("UPDATE laboratorio SET estado = 'mantenimiento' WHERE id = %s", (lab,))
        with pytest.raises(errors.CheckViolation, match="mantenimiento"):
            db.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, fecha, hora_ingreso, tema)
                          VALUES (%s,%s,%s,'07:00','x')""", (lab, docs[0], un_domingo_pasado()))


def test_reserva_choca_con_horario_regular(db):
    (lab, _), docs, _, _ = ids(db)
    # Próximo lunes: LAB-1 tiene INF-121 A de 08:00 a 10:00
    d = date.today() + timedelta(days=1)
    while d.isoweekday() != 1:
        d += timedelta(days=1)
    with pytest.raises(errors.ExclusionViolation, match="clase regular"):
        db.execute("""INSERT INTO reserva (laboratorio_id, docente_id, fecha, hora_inicio, hora_fin, motivo)
                      VALUES (%s,%s,%s,'09:00','11:00','choque')""", (lab, docs[7], d))


def test_reserva_rechazada_no_bloquea(db):
    (lab, _), docs, _, _ = ids(db)
    d = date.today() + timedelta(days=1)
    while d.isoweekday() != 7:
        d += timedelta(days=1)
    with db.transaction(force_rollback=True):
        for estado in ("rechazada", "aprobada"):
            db.execute("""INSERT INTO reserva (laboratorio_id, docente_id, fecha, hora_inicio, hora_fin, motivo, estado)
                          VALUES (%s,%s,%s,'09:00','11:00','x',%s)""", (lab, docs[7], d, estado))


def test_gestiones_no_se_solapan(db):
    with pytest.raises(errors.ExclusionViolation):
        db.execute("INSERT INTO gestion (nombre, fecha_inicio, fecha_fin) "
                   "SELECT 'CHOQUE', fecha_inicio + 10, fecha_fin + 10 FROM gestion WHERE activa")


def test_solo_una_gestion_activa(db):
    with pytest.raises(errors.UniqueViolation):
        db.execute("INSERT INTO gestion (nombre, fecha_inicio, fecha_fin, activa) "
                   "VALUES ('X/1990', '1990-01-01', '1990-06-01', true)")


def test_auditoria_registra_y_no_guarda_hash(db):
    with db.transaction(force_rollback=True):
        db.execute("SELECT set_config('app.usuario', 'tester', true)")
        db.execute("UPDATE usuario SET password_hash = 'nuevo' WHERE username = 'encargado'")
        fila = db.execute("SELECT usuario, operacion, antes, despues FROM auditoria "
                          "WHERE tabla = 'usuario' ORDER BY id DESC LIMIT 1").fetchone()
        assert fila[0] == "tester" and fila[1] == "U"
        assert "password_hash" not in fila[2] and "password_hash" not in fila[3]


def test_login_no_genera_ruido_en_auditoria(db):
    with db.transaction(force_rollback=True):
        antes = db.execute("SELECT count(*) FROM auditoria").fetchone()[0]
        db.execute("UPDATE usuario SET ultimo_acceso = now() WHERE username = 'admin'")
        assert db.execute("SELECT count(*) FROM auditoria").fetchone()[0] == antes


def test_incidencia_resuelta_sella_fecha(db):
    with db.transaction(force_rollback=True):
        i = db.execute("SELECT id FROM incidencia WHERE estado = 'abierta' LIMIT 1").fetchone()[0]
        db.execute("UPDATE incidencia SET estado = 'resuelta', solucion = 'ok' WHERE id = %s", (i,))
        assert db.execute("SELECT fecha_resolucion FROM incidencia WHERE id = %s", (i,)).fetchone()[0]


def test_cumplimiento_entre_0_y_100(db):
    filas = db.execute("SELECT programadas, registradas, porcentaje "
                       "FROM fn_cumplimiento(current_date - 60, current_date)").fetchall()
    assert filas
    for prog, reg, pct in filas:
        assert 0 <= reg <= prog and 0 <= pct <= 100


def test_misma_clase_puede_ocupar_dos_laboratorios(db):
    """Caso real del SSA: INF-323 A se dicta en "LASIN 1 y LASIN 2" a la misma hora."""
    _, docs, gest, mat = ids(db)
    lab2 = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-2'").fetchone()[0]
    lab1 = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-1'").fetchone()[0]
    with db.transaction(force_rollback=True):
        for lab in (lab1, lab2):
            db.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                             dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,'Q',6,'18:00','20:00')""",
                       (gest, lab, docs[7], mat))
        # Pero una clase DISTINTA del mismo docente a esa hora sigue prohibida
        with pytest.raises(errors.ExclusionViolation):
            with db.transaction():
                db.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                                 dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,'R',6,'19:00','21:00')""",
                           (gest, lab1, docs[7], mat))

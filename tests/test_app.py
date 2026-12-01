"""Pruebas de la aplicación web: acceso por rol, flujos principales y seguridad."""
from datetime import date, timedelta

import pytest

from .conftest import Sesion, iniciar

PAGINAS_GESTOR = ["/", "/usos/", "/usos/nuevo", "/horarios/", "/horarios/nuevo", "/reservas/",
                  "/reservas/nueva", "/incidencias/", "/incidencias/nueva", "/laboratorios",
                  "/laboratorios/nuevo", "/docentes", "/docentes/nuevo", "/materias", "/materias/nueva",
                  "/reportes/", "/mi-cuenta"]
PAGINAS_ADMIN = ["/gestiones", "/usuarios", "/usuarios/nuevo", "/reportes/auditoria"]


def test_sin_sesion_redirige_al_login(client):
    r = client.get("/usos/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_login_incorrecto(client):
    s = Sesion(client)
    s.get("/login")
    r = s.post("/login", {"username": "admin", "password": "mala"}, follow_redirects=True)
    assert "incorrectos".encode() in r.data


def test_post_sin_csrf_es_rechazado(client):
    r = client.post("/login", data={"username": "admin", "password": "labs2026"})
    assert r.status_code == 400


def test_login_no_redirige_a_otro_sitio(client):
    s = Sesion(client)
    s.get("/login")
    r = s.post("/login?next=//evil.com", {"username": "admin", "password": "labs2026"})
    assert r.headers["Location"] == "/"


@pytest.mark.parametrize("url", PAGINAS_GESTOR + PAGINAS_ADMIN)
def test_admin_ve_todas_las_paginas(admin, url):
    assert admin.get(url).status_code == 200, url


@pytest.mark.parametrize("url", PAGINAS_ADMIN)
def test_encargado_no_entra_a_administracion(encargado, url):
    r = encargado.get(url)
    assert r.status_code == 302


@pytest.mark.parametrize("url", ["/reportes/", "/docentes", "/materias", "/gestiones", "/usuarios"])
def test_docente_no_entra_a_gestion(docente, url):
    assert docente.get(url).status_code == 302


@pytest.mark.parametrize("url", ["/", "/usos/", "/usos/nuevo", "/horarios/", "/reservas/", "/reservas/nueva",
                                 "/incidencias/", "/incidencias/nueva", "/laboratorios"])
def test_docente_ve_sus_paginas(docente, url):
    assert docente.get(url).status_code == 200, url


def test_docente_solo_ve_sus_registros(docente, db):
    r = docente.get("/usos/?desde=2000-01-01")
    otros = db.execute("SELECT apellidos FROM docente WHERE apellidos NOT LIKE 'Quispe%'").fetchall()
    # La columna Docente no se muestra y no aparecen temas de otros docentes
    assert b"<th>Docente</th>" not in r.data
    uso_ajeno = db.execute("SELECT u.id FROM registro_uso u JOIN docente d ON d.id = u.docente_id "
                           "WHERE d.apellidos NOT LIKE 'Quispe%' LIMIT 1").fetchone()[0]
    assert docente.get(f"/usos/{uso_ajeno}").status_code == 404
    assert otros


def test_excel_se_descarga(encargado):
    r = encargado.get("/reportes/excel")
    assert r.status_code == 200
    assert r.data[:2] == b"PK"  # los .xlsx son archivos zip


def test_registrar_uso_y_marcar_salida(encargado, db):
    lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-2'").fetchone()[0]
    doc = db.execute("SELECT id FROM docente WHERE apellidos LIKE 'Alanoca%'").fetchone()[0]
    d = date.today() - timedelta(days=1)
    while d.isoweekday() != 7:
        d -= timedelta(days=1)
    r = encargado.post("/usos/nuevo", {"laboratorio_id": lab, "docente_id": doc, "fecha": d.isoformat(),
                                       "hora_ingreso": "07:00", "nro_estudiantes": "12",
                                       "tema": "Prueba automática"})
    assert r.status_code == 302
    uso = db.execute("SELECT id, horario_id FROM registro_uso WHERE tema = 'Prueba automática'").fetchone()
    assert uso and uso[1] is None  # un domingo no hay clase regular: es eventual
    # Es de otro día: sin hora de salida debe pedirla
    encargado.post(f"/usos/{uso[0]}/salida", {})
    assert db.execute("SELECT hora_salida FROM registro_uso WHERE id = %s", (uso[0],)).fetchone()[0] is None
    encargado.post(f"/usos/{uso[0]}/salida", {"hora_salida": "08:30"})
    assert str(db.execute("SELECT hora_salida FROM registro_uso WHERE id = %s", (uso[0],)).fetchone()[0]) == "08:30:00"
    db.execute("DELETE FROM registro_uso WHERE id = %s", (uso[0],))


def test_choque_muestra_mensaje_amigable(encargado, db):
    gest = db.execute("SELECT id FROM gestion WHERE activa").fetchone()[0]
    lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LAB-1'").fetchone()[0]
    doc = db.execute("SELECT id FROM docente WHERE apellidos LIKE 'Alanoca%'").fetchone()[0]
    mat = db.execute("SELECT id FROM materia LIMIT 1").fetchone()[0]
    r = encargado.post("/horarios/nuevo", {"laboratorio_id": lab, "docente_id": doc, "materia_id": mat,
                                           "paralelo": "Z", "dia_semana": "1", "hora_inicio": "09:00",
                                           "hora_fin": "11:00"})
    assert r.status_code == 200
    assert "ya tiene otra clase".encode() in r.data
    assert db.execute("SELECT count(*) FROM horario WHERE gestion_id = %s AND paralelo = 'Z'",
                      (gest,)).fetchone()[0] == 0


def test_docente_solicita_reserva_pendiente(docente, db):
    lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-2'").fetchone()[0]
    d = date.today() + timedelta(days=1)
    while d.isoweekday() != 6:
        d += timedelta(days=1)
    r = docente.post("/reservas/nueva", {"laboratorio_id": lab, "fecha": d.isoformat(), "hora_inicio": "16:00",
                                         "hora_fin": "18:00", "motivo": "Reserva de prueba"})
    assert r.status_code == 302
    estado, rid = db.execute("SELECT estado, id FROM reserva WHERE motivo = 'Reserva de prueba'").fetchone()
    assert estado == "pendiente"
    # Un docente no puede aprobar
    assert docente.post(f"/reservas/{rid}/aprobar").status_code == 403
    db.execute("DELETE FROM reserva WHERE id = %s", (rid,))


def test_docente_no_registra_por_otro(docente, db):
    lab = db.execute("SELECT id FROM laboratorio WHERE codigo = 'LASIN-2'").fetchone()[0]
    otro = db.execute("SELECT id FROM docente WHERE apellidos LIKE 'Rojas%'").fetchone()[0]
    d = date.today() - timedelta(days=1)
    docente.post("/usos/nuevo", {"laboratorio_id": lab, "docente_id": otro, "fecha": d.isoformat(),
                                 "hora_ingreso": "06:50", "hora_salida": "06:55", "nro_estudiantes": "1",
                                 "tema": "Intento ajeno"})
    fila = db.execute("SELECT d.apellidos FROM registro_uso u JOIN docente d ON d.id = u.docente_id "
                      "WHERE tema = 'Intento ajeno'").fetchone()
    # Se ignora el docente_id enviado: el registro queda a nombre del propio docente
    assert fila is None or fila[0].startswith("Quispe")
    db.execute("DELETE FROM registro_uso WHERE tema = 'Intento ajeno'")


def test_cambiar_contrasena(client, db):
    s = iniciar(client, "torrez")
    s.post("/mi-cuenta", {"actual": "labs2026", "nueva": "otraClave99", "repetir": "otraClave99"})
    client.post("/logout", data={"csrf": s.csrf})
    iniciar(client, "torrez", "otraClave99")
    from werkzeug.security import generate_password_hash
    db.execute("UPDATE usuario SET password_hash = %s WHERE username = 'torrez'",
               (generate_password_hash("labs2026"),))


def test_grilla_acomoda_clases_que_se_cruzan():
    from datetime import time as t
    from app.horarios import acomodar_columnas
    clases = [dict(hora_inicio=t(8), hora_fin=t(10), lab_codigo=x) for x in ("LASIN 1", "LASIN 2", "P3-Lab4")]
    clases.append(dict(hora_inicio=t(10), hora_fin=t(12), lab_codigo="P3-Lab4"))
    acomodar_columnas(clases)
    assert sorted(c["col"] for c in clases[:3]) == [0, 1, 2] and all(c["ncols"] == 3 for c in clases[:3])
    assert clases[3]["col"] == 0 and clases[3]["ncols"] == 1

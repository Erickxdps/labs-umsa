"""Bitácora de uso de laboratorios: ingreso, salida, historial."""
from datetime import timedelta

import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import formularios as f
from .auth import es_gestor, login_required, roles
from .db import ahora, execute, get_db, mensaje_error, query

bp = Blueprint("usos", __name__, url_prefix="/usos")


def puede_tocar(uso) -> bool:
    return es_gestor() or uso["docente_id"] == g.user["docente_id"]


def vincular_origen(lab_id, docente_id, fecha, hora_ini, hora_fin):
    """Busca la clase regular o la reserva aprobada que corresponde a este uso."""
    fin = hora_fin or hora_ini
    h = query("""
        SELECT h.id, h.materia_id, h.paralelo FROM horario h
          JOIN gestion gs ON gs.id = h.gestion_id
         WHERE h.laboratorio_id = %s AND h.docente_id = %s
           AND %s BETWEEN gs.fecha_inicio AND gs.fecha_fin
           AND h.dia_semana = extract(isodow FROM %s::date)
           AND timerange(h.hora_inicio - interval '30 min', h.hora_fin) && timerange(%s, %s, '[]')
         ORDER BY h.hora_inicio LIMIT 1""", (lab_id, docente_id, fecha, fecha, hora_ini, fin), one=True)
    if h:
        return h["id"], None, h
    r = query("""
        SELECT id, materia_id FROM reserva
         WHERE laboratorio_id = %s AND docente_id = %s AND fecha = %s AND estado = 'aprobada'
           AND timerange(hora_inicio - interval '30 min', hora_fin) && timerange(%s, %s, '[]')
         LIMIT 1""", (lab_id, docente_id, fecha, hora_ini, fin), one=True)
    if r:
        return None, r["id"], r
    return None, None, None


@bp.route("/")
@login_required
def lista():
    hoy = ahora().date()
    desde = f.arg_fecha("desde", hoy - timedelta(days=30))
    hasta = f.arg_fecha("hasta", hoy)
    lab_id = f.arg_int("lab")
    docente_id = g.user["docente_id"] if g.user["rol"] == "docente" else f.arg_int("docente")
    usos = query("""
        SELECT * FROM v_uso_detalle
         WHERE fecha BETWEEN %(d)s AND %(h)s
           AND (%(lab)s::int IS NULL OR laboratorio_id = %(lab)s)
           AND (%(doc)s::int IS NULL OR docente_id = %(doc)s)
         ORDER BY fecha DESC, hora_ingreso DESC
         LIMIT 500""", {"d": desde, "h": hasta, "lab": lab_id, "doc": docente_id})
    total_min = sum(u["minutos"] or 0 for u in usos)
    labs = query("SELECT id, codigo FROM laboratorio ORDER BY codigo")
    docentes = query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente ORDER BY apellidos")
    return render_template("usos/lista.html", usos=usos, desde=desde, hasta=hasta, lab_id=lab_id,
                           docente_id=docente_id, labs=labs, docentes=docentes, total_min=total_min)


@bp.route("/nuevo", methods=["GET", "POST"])
@login_required
def nuevo():
    if g.user["rol"] == "docente" and not g.user["docente_id"]:
        abort(403)
    momento = ahora()
    uso = {"fecha": momento.date().isoformat(), "hora_ingreso": momento.strftime("%H:%M"),
           "laboratorio_id": request.args.get("lab")}
    if request.method == "POST":
        try:
            lab_id = f.entero("laboratorio_id", "Laboratorio")
            docente_id = (g.user["docente_id"] if g.user["rol"] == "docente"
                          else f.entero("docente_id", "Docente"))
            materia_id = f.entero("materia_id", "Materia", requerido=False)
            paralelo = f.texto("paralelo", "Paralelo", requerido=False, max_len=3)
            fecha = f.fecha("fecha", "Fecha")
            hora_ingreso = f.hora("hora_ingreso", "Hora de ingreso")
            hora_salida = f.hora("hora_salida", "Hora de salida", requerido=False)
            nro = f.entero("nro_estudiantes", "Nro. de estudiantes", minimo=0, maximo=200)
            tema = f.texto("tema", "Tema / actividad")
            obs = f.texto("observaciones", "Observaciones", requerido=False, max_len=2000)
            if hora_salida and hora_salida <= hora_ingreso:
                raise f.ErrorFormulario("La hora de salida debe ser posterior a la de ingreso.")
            if fecha > momento.date():
                raise f.ErrorFormulario("No se puede registrar una fecha futura.")
            if g.user["rol"] == "docente" and fecha < momento.date() - timedelta(days=2):
                raise f.ErrorFormulario("Solo puede registrar usos de los últimos 2 días; "
                                        "para fechas anteriores acuda al encargado.")
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            horario_id, reserva_id, origen = vincular_origen(lab_id, docente_id, fecha, hora_ingreso, hora_salida)
            if origen:
                materia_id = materia_id or origen.get("materia_id")
                paralelo = paralelo or origen.get("paralelo")
            try:
                fila = execute("""
                    INSERT INTO registro_uso (laboratorio_id, docente_id, materia_id, horario_id, reserva_id,
                        paralelo, fecha, hora_ingreso, hora_salida, nro_estudiantes, tema, observaciones,
                        registrado_por)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (lab_id, docente_id, materia_id, horario_id, reserva_id, paralelo, fecha, hora_ingreso,
                     hora_salida, nro, tema, obs, g.user["id"]))
            except psycopg.Error as e:
                flash(mensaje_error(e), "error")
            else:
                flash("Uso registrado" + (" (vinculado a su clase del horario)." if horario_id else
                                          " (vinculado a la reserva)." if reserva_id else "."), "ok")
                return redirect(url_for(".detalle", id=fila["id"]))
        uso = request.form
    return render_template("usos/form.html", uso=uso, **opciones())


def opciones():
    return {
        "labs": query("SELECT id, codigo, nombre, capacidad FROM laboratorio WHERE estado = 'operativo' "
                      "ORDER BY codigo"),
        "docentes": query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente WHERE activo "
                          "ORDER BY apellidos"),
        "materias": query("SELECT id, sigla, nombre FROM materia WHERE activa ORDER BY sigla"),
    }


@bp.route("/ingreso/<int:horario_id>", methods=["POST"])
@login_required
def ingreso_rapido(horario_id):
    """El docente marca el ingreso a su clase del horario con un clic."""
    h = query("SELECT * FROM horario WHERE id = %s", (horario_id,), one=True)
    if not h or (g.user["rol"] == "docente" and h["docente_id"] != g.user["docente_id"]):
        abort(404)
    try:
        tema = f.texto("tema", "Tema de la clase")
        nro = f.entero("nro_estudiantes", "Nro. de estudiantes", requerido=False, minimo=0, maximo=200) or 0
    except f.ErrorFormulario as e:
        flash(str(e), "error")
        return redirect(url_for("panel.inicio"))
    momento = ahora()
    # Una misma clase puede ocupar varios laboratorios (p. ej. "LASIN 1 y LASIN 2"):
    # se registra el ingreso en todos a la vez, dentro de una sola transacción.
    clases = query("""SELECT * FROM horario WHERE gestion_id = %s AND docente_id = %s AND materia_id = %s
                        AND paralelo = %s AND dia_semana = %s AND hora_inicio = %s ORDER BY id""",
                   (h["gestion_id"], h["docente_id"], h["materia_id"], h["paralelo"], h["dia_semana"],
                    h["hora_inicio"]))
    try:
        with get_db().transaction():
            for c in clases:
                get_db().execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, materia_id, horario_id,
                                   paralelo, fecha, hora_ingreso, nro_estudiantes, tema, registrado_por)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                 (c["laboratorio_id"], c["docente_id"], c["materia_id"], c["id"], c["paralelo"],
                                  momento.date(), momento.time().replace(microsecond=0),
                                  nro if c["id"] == h["id"] else 0, tema, g.user["id"]))
        extra = f" en {len(clases)} laboratorios" if len(clases) > 1 else ""
        flash(f"Ingreso registrado a las {momento:%H:%M}{extra}.", "ok")
    except psycopg.Error as e:
        flash(mensaje_error(e), "error")
    return redirect(url_for("panel.inicio"))


@bp.route("/<int:id>")
@login_required
def detalle(id):
    uso = query("SELECT * FROM v_uso_detalle WHERE id = %s", (id,), one=True)
    if not uso or not puede_tocar(uso):
        abort(404)
    incidencias = query("SELECT * FROM incidencia WHERE registro_uso_id = %s ORDER BY fecha_reporte", (id,))
    return render_template("usos/detalle.html", uso=uso, incidencias=incidencias)


@bp.route("/<int:id>/salida", methods=["POST"])
@login_required
def salida(id):
    uso = query("SELECT * FROM registro_uso WHERE id = %s", (id,), one=True)
    if not uso or not puede_tocar(uso):
        abort(404)
    if uso["hora_salida"]:
        flash("Ese uso ya tiene la salida registrada.", "error")
        return redirect(url_for(".detalle", id=id))
    try:
        hora_salida = f.hora("hora_salida", "Hora de salida", requerido=False)
        nro = f.entero("nro_estudiantes", "Nro. de estudiantes", requerido=False, minimo=0, maximo=200)
        obs = f.texto("observaciones", "Observaciones", requerido=False, max_len=2000)
    except f.ErrorFormulario as e:
        flash(str(e), "error")
        return redirect(url_for(".detalle", id=id))
    momento = ahora()
    if hora_salida is None:
        hora_salida = momento.time().replace(microsecond=0)
        # Si el uso quedó abierto desde otro día, no se puede inferir la hora: debe indicarse
        if uso["fecha"] != momento.date():
            flash("Este uso es de otro día: indique la hora real de salida.", "error")
            return redirect(url_for(".detalle", id=id))
    try:
        execute("""UPDATE registro_uso SET hora_salida = %s,
                       nro_estudiantes = coalesce(%s, nro_estudiantes),
                       observaciones = coalesce(%s, observaciones)
                   WHERE id = %s""", (hora_salida, nro, obs, id))
        flash(f"Salida registrada a las {hora_salida:%H:%M}.", "ok")
    except psycopg.Error as e:
        flash(mensaje_error(e), "error")
    return redirect(f.destino_seguro(request.form.get("volver"), url_for(".detalle", id=id)))


@bp.route("/<int:id>/eliminar", methods=["POST"])
@roles("admin")
def eliminar(id):
    execute("DELETE FROM registro_uso WHERE id = %s", (id,))
    flash("Registro de uso eliminado.", "ok")
    return redirect(url_for(".lista"))

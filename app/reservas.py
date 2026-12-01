"""Reservas eventuales: el docente solicita, el encargado aprueba o rechaza."""
import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import formularios as f
from .auth import es_gestor, login_required, roles
from .db import ahora, execute, mensaje_error, query

bp = Blueprint("reservas", __name__, url_prefix="/reservas")


@bp.route("/")
@login_required
def lista():
    estado = request.args.get("estado", "")
    docente_id = g.user["docente_id"] if g.user["rol"] == "docente" else None
    reservas = query("""
        SELECT r.*, l.codigo AS lab_codigo, m.sigla, d.apellidos || ', ' || d.nombres AS docente,
               ua.nombre AS atendido_nombre
          FROM reserva r
          JOIN laboratorio l ON l.id = r.laboratorio_id
          JOIN docente d ON d.id = r.docente_id
          LEFT JOIN materia m ON m.id = r.materia_id
          LEFT JOIN usuario ua ON ua.id = r.atendido_por
         WHERE (%(e)s = '' OR r.estado = %(e)s)
           AND (%(doc)s::int IS NULL OR r.docente_id = %(doc)s)
         ORDER BY (r.estado = 'pendiente') DESC, r.fecha DESC, r.hora_inicio
         LIMIT 300""", {"e": estado, "doc": docente_id})
    return render_template("reservas/lista.html", reservas=reservas, estado=estado)


@bp.route("/nueva", methods=["GET", "POST"])
@login_required
def nueva():
    if g.user["rol"] == "docente" and not g.user["docente_id"]:
        abort(403)
    reserva = {"laboratorio_id": request.args.get("lab")}
    if request.method == "POST":
        try:
            lab_id = f.entero("laboratorio_id", "Laboratorio")
            docente_id = (g.user["docente_id"] if g.user["rol"] == "docente"
                          else f.entero("docente_id", "Docente"))
            materia_id = f.entero("materia_id", "Materia", requerido=False)
            fecha = f.fecha("fecha", "Fecha")
            hi = f.hora("hora_inicio", "Hora de inicio")
            hf = f.hora("hora_fin", "Hora de fin")
            motivo = f.texto("motivo", "Motivo", max_len=200)
            if hf <= hi:
                raise f.ErrorFormulario("La hora de fin debe ser posterior a la de inicio.")
            if fecha < ahora().date():
                raise f.ErrorFormulario("No se puede reservar una fecha pasada.")
            if fecha.isoweekday() == 7:
                raise f.ErrorFormulario("Los laboratorios no atienden los domingos.")
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            # Si la registra el encargado, queda aprobada directamente
            estado = "aprobada" if es_gestor() else "pendiente"
            try:
                execute("""INSERT INTO reserva (laboratorio_id, docente_id, materia_id, fecha, hora_inicio,
                               hora_fin, motivo, estado, solicitado_por, atendido_por)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (lab_id, docente_id, materia_id, fecha, hi, hf, motivo, estado, g.user["id"],
                         g.user["id"] if estado == "aprobada" else None))
            except psycopg.Error as e:
                flash(mensaje_error(e), "error")
            else:
                flash("Reserva registrada y aprobada." if estado == "aprobada"
                      else "Solicitud enviada; el encargado de laboratorio la revisará.", "ok")
                return redirect(url_for(".lista"))
        reserva = request.form
    return render_template(
        "reservas/form.html", reserva=reserva,
        labs=query("SELECT id, codigo, nombre FROM laboratorio WHERE estado = 'operativo' ORDER BY codigo"),
        docentes=query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente WHERE activo "
                       "ORDER BY apellidos"),
        materias=query("SELECT id, sigla, nombre FROM materia WHERE activa ORDER BY sigla"))


@bp.route("/<int:id>/<accion>", methods=["POST"])
@login_required
def atender(id, accion):
    r = query("SELECT * FROM reserva WHERE id = %s", (id,), one=True)
    if not r:
        abort(404)
    if accion == "cancelar":
        if not (es_gestor() or r["docente_id"] == g.user["docente_id"]):
            abort(403)
        nuevo = "cancelada"
    elif accion in ("aprobar", "rechazar"):
        if not es_gestor():
            abort(403)
        nuevo = "aprobada" if accion == "aprobar" else "rechazada"
    else:
        abort(404)
    if r["estado"] not in ("pendiente", "aprobada") or (accion != "cancelar" and r["estado"] != "pendiente"):
        flash("Esa reserva ya fue atendida.", "error")
        return redirect(url_for(".lista"))
    respuesta = (request.form.get("respuesta") or "").strip()[:200] or None
    try:
        execute("UPDATE reserva SET estado = %s, respuesta = coalesce(%s, respuesta), atendido_por = %s "
                "WHERE id = %s", (nuevo, respuesta, g.user["id"], id))
        flash(f"Reserva {nuevo}.", "ok")
    except psycopg.Error as e:
        flash(mensaje_error(e), "error")
    return redirect(url_for(".lista"))

"""Incidencias de equipos e infraestructura de los laboratorios."""
import psycopg
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import formularios as f
from .auth import login_required, roles
from .db import execute, mensaje_error, query

bp = Blueprint("incidencias", __name__, url_prefix="/incidencias")

TIPOS = ("hardware", "software", "red", "electrico", "mobiliario", "otro")


@bp.route("/")
@login_required
def lista():
    estado = request.args.get("estado", "pendientes")
    lab_id = f.arg_int("lab")
    incidencias = query("""
        SELECT i.*, l.codigo AS lab_codigo, u.nombre AS reportado_nombre
          FROM incidencia i
          JOIN laboratorio l ON l.id = i.laboratorio_id
          LEFT JOIN usuario u ON u.id = i.reportado_por
         WHERE (%(e)s = 'todas' OR (%(e)s = 'pendientes' AND i.estado <> 'resuelta') OR i.estado = %(e)s)
           AND (%(lab)s::int IS NULL OR i.laboratorio_id = %(lab)s)
         ORDER BY (i.estado = 'resuelta'), CASE i.prioridad WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END,
                  i.fecha_reporte DESC
         LIMIT 300""", {"e": estado, "lab": lab_id})
    labs = query("SELECT id, codigo FROM laboratorio ORDER BY codigo")
    return render_template("incidencias/lista.html", incidencias=incidencias, estado=estado,
                           labs=labs, lab_id=lab_id)


@bp.route("/nueva", methods=["GET", "POST"])
@login_required
def nueva():
    inc = {"laboratorio_id": request.args.get("lab"), "registro_uso_id": request.args.get("uso")}
    if request.method == "POST":
        try:
            datos = (f.entero("laboratorio_id", "Laboratorio"),
                     f.entero("registro_uso_id", "Uso", requerido=False),
                     f.texto("nro_equipo", "Nro. de equipo", requerido=False, max_len=10),
                     f.opcion("tipo", "Tipo", TIPOS),
                     f.opcion("prioridad", "Prioridad", ("baja", "media", "alta")),
                     f.texto("descripcion", "Descripción", max_len=2000))
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            try:
                execute("""INSERT INTO incidencia (laboratorio_id, registro_uso_id, nro_equipo, tipo,
                               prioridad, descripcion, reportado_por)
                           VALUES (%s,%s,%s,%s,%s,%s,%s)""", (*datos, g.user["id"]))
            except psycopg.Error as e:
                flash(mensaje_error(e), "error")
            else:
                flash("Incidencia reportada. Gracias por avisar.", "ok")
                if datos[1]:
                    return redirect(url_for("usos.detalle", id=datos[1]))
                return redirect(url_for(".lista"))
        inc = request.form
    labs = query("SELECT id, codigo, nombre FROM laboratorio ORDER BY codigo")
    return render_template("incidencias/form.html", inc=inc, labs=labs, tipos=TIPOS)


@bp.route("/<int:id>/estado", methods=["POST"])
@roles("admin", "encargado")
def cambiar_estado(id):
    try:
        estado = f.opcion("estado", "Estado", ("abierta", "en_proceso", "resuelta"))
        solucion = f.texto("solucion", "Solución", requerido=(estado == "resuelta"), max_len=2000)
    except f.ErrorFormulario as e:
        flash(str(e), "error")
        return redirect(url_for(".lista"))
    execute("UPDATE incidencia SET estado = %s, solucion = coalesce(%s, solucion) WHERE id = %s",
            (estado, solucion, id))
    flash("Incidencia actualizada.", "ok")
    return redirect(f.destino_seguro(request.form.get("volver"), url_for(".lista")))

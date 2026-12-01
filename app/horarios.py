"""Horario regular de la gestión: grilla semanal por laboratorio o por docente."""
import psycopg
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import formularios as f
from .auth import login_required, roles
from .db import execute, mensaje_error, query

bp = Blueprint("horarios", __name__, url_prefix="/horarios")

# Franjas típicas de la carrera (periodos de 1 h 30 min aprox.)
FRANJAS = ["06:45", "08:00", "09:30", "11:00", "12:30", "14:00", "15:30", "17:00", "18:30", "20:00", "21:30"]


def acomodar_columnas(clases):
    """Asigna columnas a las clases que se cruzan en un mismo día (vista de varios laboratorios),
    para que en la grilla se muestren lado a lado en vez de taparse."""
    grupo, fin_grupo = [], None
    def cerrar(g):
        for c in g:
            c["ncols"] = max(x["col"] for x in g) + 1
    for c in sorted(clases, key=lambda x: (x["hora_inicio"], x["lab_codigo"])):
        if fin_grupo is not None and c["hora_inicio"] >= fin_grupo:
            cerrar(grupo)
            grupo, fin_grupo = [], None
        ocupadas = {x["col"] for x in grupo if x["hora_fin"] > c["hora_inicio"]}
        c["col"] = next(i for i in range(len(grupo) + 1) if i not in ocupadas)
        grupo.append(c)
        fin_grupo = max(fin_grupo or c["hora_fin"], c["hora_fin"])
    cerrar(grupo)


def gestion_activa():
    return query("SELECT * FROM gestion WHERE activa", one=True)


def opciones_formulario():
    return {
        "labs": query("SELECT id, codigo, nombre FROM laboratorio WHERE estado <> 'cerrado' ORDER BY codigo"),
        "docentes": query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente "
                          "WHERE activo ORDER BY apellidos, nombres"),
        "materias": query("SELECT id, sigla, nombre FROM materia WHERE activa ORDER BY sigla"),
    }


@bp.route("/")
@login_required
def ver():
    gestion = gestion_activa()
    lab_id = f.arg_int("lab")
    docente_id = f.arg_int("docente")
    if g.user["rol"] == "docente" and not lab_id:
        docente_id = g.user["docente_id"]
    labs = query("SELECT id, codigo, nombre FROM laboratorio ORDER BY codigo")
    # Al entrar sin filtros se muestra el primer laboratorio; "Todos" (lab=) muestra la semana completa
    if "lab" not in request.args and not docente_id and labs:
        lab_id = labs[0]["id"]

    clases = []
    if gestion:
        clases = query("""
            SELECT * FROM v_horario_detalle
             WHERE gestion_id = %(g)s
               AND (%(lab)s::int IS NULL OR laboratorio_id = %(lab)s)
               AND (%(doc)s::int IS NULL OR docente_id = %(doc)s)
             ORDER BY dia_semana, hora_inicio""",
                       {"g": gestion["id"], "lab": lab_id, "doc": docente_id})

    # Organiza las clases por día para la grilla
    por_dia = {d: [] for d in range(1, 7)}
    for c in clases:
        por_dia[c["dia_semana"]].append(c)
    for lista in por_dia.values():
        acomodar_columnas(lista)

    docentes = query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente "
                     "WHERE activo ORDER BY apellidos") if g.user["rol"] != "docente" else []
    return render_template("horarios/grilla.html", gestion=gestion, por_dia=por_dia, clases=clases,
                           labs=labs, docentes=docentes, lab_id=lab_id, docente_id=docente_id)


@bp.route("/nuevo", methods=["GET", "POST"])
@bp.route("/<int:id>/editar", methods=["GET", "POST"])
@roles("admin", "encargado")
def form(id=None):
    gestion = gestion_activa()
    if not gestion:
        flash("Primero active una gestión académica.", "error")
        return redirect(url_for("catalogos.gestiones") if g.user["rol"] == "admin" else url_for(".ver"))
    clase = query("SELECT * FROM horario WHERE id = %s", (id,), one=True) if id else None
    if id and not clase:
        return redirect(url_for(".ver"))
    if not clase:
        clase = {k: request.args.get(k) for k in ("laboratorio_id", "dia_semana", "hora_inicio")}

    if request.method == "POST":
        try:
            datos = (f.entero("laboratorio_id", "Laboratorio"),
                     f.entero("docente_id", "Docente"),
                     f.entero("materia_id", "Materia"),
                     f.texto("paralelo", "Paralelo", max_len=3).upper(),
                     f.entero("dia_semana", "Día", minimo=1, maximo=6),
                     f.hora("hora_inicio", "Hora de inicio"),
                     f.hora("hora_fin", "Hora de fin"))
            if datos[6] <= datos[5]:
                raise f.ErrorFormulario("La hora de fin debe ser posterior a la de inicio.")
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            try:
                if id:
                    execute("""UPDATE horario SET laboratorio_id=%s, docente_id=%s, materia_id=%s, paralelo=%s,
                               dia_semana=%s, hora_inicio=%s, hora_fin=%s WHERE id=%s""", (*datos, id))
                else:
                    execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id,
                               paralelo, dia_semana, hora_inicio, hora_fin)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", (gestion["id"], *datos))
            except psycopg.Error as e:
                flash(mensaje_error(e), "error")
            else:
                flash("Clase guardada en el horario.", "ok")
                return redirect(url_for(".ver", lab=datos[0]))
        clase = request.form
    return render_template("horarios/form.html", clase=clase, id=id, gestion=gestion,
                           **opciones_formulario())


@bp.route("/<int:id>/eliminar", methods=["POST"])
@roles("admin", "encargado")
def eliminar(id):
    fila = execute("DELETE FROM horario WHERE id = %s RETURNING laboratorio_id", (id,))
    flash("Clase quitada del horario.", "ok")
    return redirect(url_for(".ver", lab=fila["laboratorio_id"] if fila else None))

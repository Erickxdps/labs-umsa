"""Catálogos: laboratorios, docentes, materias, gestiones y usuarios."""
import psycopg
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from . import formularios as f
from .auth import ROLES, login_required, roles
from .db import execute, mensaje_error, query

bp = Blueprint("catalogos", __name__)


def guardar(sql, params, ok_msg, destino):
    """Ejecuta el INSERT/UPDATE y traduce los errores del motor."""
    try:
        execute(sql, params)
    except psycopg.Error as e:
        flash(mensaje_error(e), "error")
        return None
    flash(ok_msg, "ok")
    return redirect(destino)


def eliminar(tabla, id_, ok_msg, destino):
    try:
        execute(f"DELETE FROM {tabla} WHERE id = %s", (id_,))  # tabla: constante interna
        flash(ok_msg, "ok")
    except psycopg.Error as e:
        flash(mensaje_error(e), "error")
    return redirect(destino)


# ---------------------------------------------------------------------------
#  Laboratorios
# ---------------------------------------------------------------------------
@bp.route("/laboratorios")
@login_required
def laboratorios():
    labs = query("""
        SELECT l.*, e.uso_id, e.docente, e.sigla, e.incidencias_abiertas,
               (SELECT count(*) FROM horario h JOIN gestion gs ON gs.id = h.gestion_id AND gs.activa
                 WHERE h.laboratorio_id = l.id) AS clases_semana
          FROM laboratorio l JOIN v_estado_laboratorios e ON e.id = l.id
         ORDER BY l.codigo""")
    return render_template("catalogos/laboratorios.html", labs=labs)


@bp.route("/laboratorios/nuevo", methods=["GET", "POST"])
@bp.route("/laboratorios/<int:id>/editar", methods=["GET", "POST"])
@roles("admin", "encargado")
def laboratorio_form(id=None):
    lab = query("SELECT * FROM laboratorio WHERE id = %s", (id,), one=True) if id else None
    if id and not lab:
        return redirect(url_for(".laboratorios"))
    if request.method == "POST":
        try:
            datos = (f.texto("codigo", "Código", max_len=20),
                     f.texto("nombre", "Nombre", max_len=100),
                     f.texto("ubicacion", "Ubicación", requerido=False, max_len=150),
                     f.entero("capacidad", "Capacidad", requerido=False, minimo=1, maximo=200),
                     f.entero("nro_equipos", "Nro. de equipos", requerido=False, minimo=0, maximo=200),
                     f.opcion("estado", "Estado", ("operativo", "mantenimiento", "cerrado")),
                     f.texto("descripcion", "Descripción", requerido=False, max_len=1000))
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            if id:
                r = guardar("""UPDATE laboratorio SET codigo=%s, nombre=%s, ubicacion=%s, capacidad=%s,
                               nro_equipos=%s, estado=%s, descripcion=%s WHERE id=%s""",
                            (*datos, id), "Laboratorio actualizado.", url_for(".laboratorios"))
            else:
                r = guardar("""INSERT INTO laboratorio (codigo, nombre, ubicacion, capacidad,
                               nro_equipos, estado, descripcion) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                            datos, "Laboratorio registrado.", url_for(".laboratorios"))
            if r:
                return r
        lab = request.form
    return render_template("catalogos/laboratorio_form.html", lab=lab, id=id)


@bp.route("/laboratorios/<int:id>/eliminar", methods=["POST"])
@roles("admin")
def laboratorio_eliminar(id):
    return eliminar("laboratorio", id, "Laboratorio eliminado.", url_for(".laboratorios"))


# ---------------------------------------------------------------------------
#  Docentes
# ---------------------------------------------------------------------------
@bp.route("/docentes")
@roles("admin", "encargado")
def docentes():
    buscar = request.args.get("q", "").strip()
    docentes = query("""
        SELECT d.*, u.username,
               (SELECT count(*) FROM horario h JOIN gestion gs ON gs.id = h.gestion_id AND gs.activa
                 WHERE h.docente_id = d.id) AS clases_semana
          FROM docente d LEFT JOIN usuario u ON u.docente_id = d.id
         WHERE %(q)s = '' OR d.nombres || ' ' || d.apellidos ILIKE '%%' || %(q)s || '%%' OR d.ci = %(q)s
         ORDER BY d.activo DESC, d.apellidos, d.nombres""", {"q": buscar})
    return render_template("catalogos/docentes.html", docentes=docentes, q=buscar)


@bp.route("/docentes/nuevo", methods=["GET", "POST"])
@bp.route("/docentes/<int:id>/editar", methods=["GET", "POST"])
@roles("admin", "encargado")
def docente_form(id=None):
    doc = query("SELECT * FROM docente WHERE id = %s", (id,), one=True) if id else None
    if id and not doc:
        return redirect(url_for(".docentes"))
    if request.method == "POST":
        try:
            datos = (f.texto("ci", "CI", requerido=False, max_len=15),
                     f.texto("titulo", "Título", requerido=False, max_len=10),
                     f.texto("nombres", "Nombres", max_len=80),
                     f.texto("apellidos", "Apellidos", max_len=80),
                     f.email("email"),
                     f.texto("telefono", "Teléfono", requerido=False, max_len=20),
                     (f.opcion("categoria", "Categoría", ("", "titular", "interino", "invitado", "auxiliar")) or None),
                     f.casilla("activo"))
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            if id:
                r = guardar("""UPDATE docente SET ci=%s, titulo=%s, nombres=%s, apellidos=%s, email=%s, telefono=%s,
                               categoria=%s, activo=%s WHERE id=%s""",
                            (*datos, id), "Docente actualizado.", url_for(".docentes"))
            else:
                r = guardar("""INSERT INTO docente (ci, titulo, nombres, apellidos, email, telefono, categoria, activo)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                            datos, "Docente registrado.", url_for(".docentes"))
            if r:
                return r
        doc = request.form
    return render_template("catalogos/docente_form.html", doc=doc, id=id)


@bp.route("/docentes/<int:id>/eliminar", methods=["POST"])
@roles("admin")
def docente_eliminar(id):
    return eliminar("docente", id, "Docente eliminado.", url_for(".docentes"))


# ---------------------------------------------------------------------------
#  Materias
# ---------------------------------------------------------------------------
@bp.route("/materias")
@roles("admin", "encargado")
def materias():
    materias = query("SELECT * FROM materia ORDER BY semestre NULLS LAST, sigla")
    return render_template("catalogos/materias.html", materias=materias)


@bp.route("/materias/nueva", methods=["GET", "POST"])
@bp.route("/materias/<int:id>/editar", methods=["GET", "POST"])
@roles("admin", "encargado")
def materia_form(id=None):
    mat = query("SELECT * FROM materia WHERE id = %s", (id,), one=True) if id else None
    if id and not mat:
        return redirect(url_for(".materias"))
    if request.method == "POST":
        try:
            datos = (f.texto("sigla", "Sigla", max_len=12).upper(),
                     f.texto("nombre", "Nombre", max_len=120),
                     f.entero("semestre", "Semestre", requerido=False, minimo=1, maximo=10),
                     f.casilla("activa"))
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            if id:
                r = guardar("UPDATE materia SET sigla=%s, nombre=%s, semestre=%s, activa=%s WHERE id=%s",
                            (*datos, id), "Materia actualizada.", url_for(".materias"))
            else:
                r = guardar("INSERT INTO materia (sigla, nombre, semestre, activa) VALUES (%s,%s,%s,%s)",
                            datos, "Materia registrada.", url_for(".materias"))
            if r:
                return r
        mat = request.form
    return render_template("catalogos/materia_form.html", mat=mat, id=id)


@bp.route("/materias/<int:id>/eliminar", methods=["POST"])
@roles("admin")
def materia_eliminar(id):
    return eliminar("materia", id, "Materia eliminada.", url_for(".materias"))


# ---------------------------------------------------------------------------
#  Gestiones académicas
# ---------------------------------------------------------------------------
@bp.route("/gestiones", methods=["GET", "POST"])
@roles("admin")
def gestiones():
    if request.method == "POST":
        try:
            datos = (f.texto("nombre", "Nombre", max_len=20).upper(),
                     f.fecha("fecha_inicio", "Fecha de inicio"),
                     f.fecha("fecha_fin", "Fecha de fin"))
            if datos[2] <= datos[1]:
                raise f.ErrorFormulario("La fecha de fin debe ser posterior a la de inicio.")
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            r = guardar("INSERT INTO gestion (nombre, fecha_inicio, fecha_fin) VALUES (%s,%s,%s)",
                        datos, "Gestión creada.", url_for(".gestiones"))
            if r:
                return r
    lista = query("""SELECT g.*, (SELECT count(*) FROM horario h WHERE h.gestion_id = g.id) AS clases
                       FROM gestion g ORDER BY fecha_inicio DESC""")
    return render_template("catalogos/gestiones.html", gestiones=lista)


@bp.route("/gestiones/<int:id>/activar", methods=["POST"])
@roles("admin")
def gestion_activar(id):
    # Dos sentencias en la misma transacción: nunca quedan dos activas
    execute("UPDATE gestion SET activa = false WHERE activa AND id <> %s", (id,))
    execute("UPDATE gestion SET activa = true WHERE id = %s", (id,))
    flash("Gestión activada.", "ok")
    return redirect(url_for(".gestiones"))


@bp.route("/gestiones/<int:id>/eliminar", methods=["POST"])
@roles("admin")
def gestion_eliminar(id):
    return eliminar("gestion", id, "Gestión eliminada (con su horario).", url_for(".gestiones"))


# ---------------------------------------------------------------------------
#  Usuarios
# ---------------------------------------------------------------------------
@bp.route("/usuarios")
@roles("admin")
def usuarios():
    lista = query("""SELECT u.*, d.apellidos || ', ' || d.nombres AS docente
                       FROM usuario u LEFT JOIN docente d ON d.id = u.docente_id
                      ORDER BY u.activo DESC, u.rol, u.username""")
    return render_template("catalogos/usuarios.html", usuarios=lista)


@bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@bp.route("/usuarios/<int:id>/editar", methods=["GET", "POST"])
@roles("admin")
def usuario_form(id=None):
    usr = query("SELECT * FROM usuario WHERE id = %s", (id,), one=True) if id else None
    if id and not usr:
        return redirect(url_for(".usuarios"))
    if request.method == "POST":
        try:
            username = f.texto("username", "Usuario", max_len=40).lower()
            nombre = f.texto("nombre", "Nombre", max_len=120)
            rol = f.opcion("rol", "Rol", tuple(ROLES))
            docente_id = f.entero("docente_id", "Docente", requerido=(rol == "docente"))
            if rol != "docente":
                docente_id = None
            activo = f.casilla("activo")
            password = request.form.get("password", "")
            if (not id or password) and len(password) < 8:
                raise f.ErrorFormulario("La contraseña debe tener al menos 8 caracteres.")
            if id == g.user["id"] and (rol != "admin" or not activo):
                raise f.ErrorFormulario("No puede quitarse a sí mismo el rol de administrador ni desactivarse.")
        except f.ErrorFormulario as e:
            flash(str(e), "error")
        else:
            if id:
                sql = ("UPDATE usuario SET username=%s, nombre=%s, rol=%s, docente_id=%s, activo=%s"
                       + (", password_hash=%s" if password else "") + " WHERE id=%s")
                params = [username, nombre, rol, docente_id, activo]
                if password:
                    params.append(generate_password_hash(password))
                r = guardar(sql, (*params, id), "Usuario actualizado.", url_for(".usuarios"))
            else:
                r = guardar("""INSERT INTO usuario (username, nombre, rol, docente_id, activo, password_hash)
                               VALUES (%s,%s,%s,%s,%s,%s)""",
                            (username, nombre, rol, docente_id, activo, generate_password_hash(password)),
                            "Usuario creado.", url_for(".usuarios"))
            if r:
                return r
        usr = request.form
    docentes = query("SELECT id, apellidos || ', ' || nombres AS nombre FROM docente "
                     "WHERE activo ORDER BY apellidos")
    return render_template("catalogos/usuario_form.html", usr=usr, id=id, docentes=docentes)

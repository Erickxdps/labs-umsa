"""Inicio de sesión y control de acceso por roles."""
from functools import wraps

from flask import (Blueprint, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import execute, query

bp = Blueprint("auth", __name__)

ROLES = {"admin": "Administrador", "encargado": "Encargado de laboratorio", "docente": "Docente"}


def cargar_usuario():
    uid = session.get("uid")
    g.user = None
    if uid:
        g.user = query("SELECT id, username, nombre, rol, docente_id FROM usuario "
                       "WHERE id = %s AND activo", (uid,), one=True)
        if g.user is None:
            session.clear()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def roles(*permitidos):
    """Restringe la vista a ciertos roles. Ej.: @roles('admin', 'encargado')."""
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if g.user["rol"] not in permitidos:
                flash("No tiene permiso para acceder a esa sección.", "error")
                return redirect(url_for("panel.inicio"))
            return view(*args, **kwargs)
        return wrapper
    return deco


def es_gestor() -> bool:
    return g.user is not None and g.user["rol"] in ("admin", "encargado")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        u = query("SELECT id, username, password_hash, activo FROM usuario WHERE username = %s",
                  (username,), one=True)
        if u and u["activo"] and check_password_hash(u["password_hash"], password):
            session.clear()
            session["uid"] = u["id"]
            session["username"] = u["username"]
            session.permanent = True
            execute("UPDATE usuario SET ultimo_acceso = now() WHERE id = %s", (u["id"],))
            from .formularios import destino_seguro
            return redirect(destino_seguro(request.args.get("next"), url_for("panel.inicio")))
        flash("Usuario o contraseña incorrectos.", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/mi-cuenta", methods=["GET", "POST"])
@login_required
def mi_cuenta():
    if request.method == "POST":
        actual = request.form.get("actual", "")
        nueva = request.form.get("nueva", "")
        repetir = request.form.get("repetir", "")
        u = query("SELECT password_hash FROM usuario WHERE id = %s", (g.user["id"],), one=True)
        if not check_password_hash(u["password_hash"], actual):
            flash("La contraseña actual no es correcta.", "error")
        elif len(nueva) < 8:
            flash("La nueva contraseña debe tener al menos 8 caracteres.", "error")
        elif nueva != repetir:
            flash("Las contraseñas no coinciden.", "error")
        else:
            execute("UPDATE usuario SET password_hash = %s WHERE id = %s",
                    (generate_password_hash(nueva), g.user["id"]))
            flash("Contraseña actualizada.", "ok")
            return redirect(url_for("panel.inicio"))
    return render_template("mi_cuenta.html")

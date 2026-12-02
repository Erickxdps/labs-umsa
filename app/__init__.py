"""Sistema de Control de Uso de Laboratorios — Informática UMSA."""
import os
import secrets
from datetime import date, datetime, time, timedelta

from dotenv import load_dotenv
from flask import Flask, abort, request, session

from . import db

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]


def create_app(config: dict | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-cambiar-en-produccion"),
        DATABASE_URL=os.environ.get(
            "DATABASE_URL", "postgresql://labs_app:labs_dev_2026@localhost:5433/labs_umsa"),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
    )
    if config:
        app.config.update(config)

    app.teardown_appcontext(db.close_db)

    from . import auth, catalogos, horarios, incidencias, panel, reportes, reservas, usos
    app.before_request(auth.cargar_usuario)
    for mod in (auth, panel, catalogos, horarios, usos, reservas, incidencias, reportes):
        app.register_blueprint(mod.bp)

    # --- Protección CSRF simple (token por sesión en todos los POST) ---------
    @app.before_request
    def csrf():
        if request.method == "POST" and not app.config.get("TESTING_NO_CSRF"):
            token = session.get("csrf")
            if not token or token != request.form.get("csrf"):
                abort(400, "Token CSRF inválido. Recargue la página e intente de nuevo.")

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    # --- Utilidades para las plantillas -------------------------------------
    @app.context_processor
    def utilidades():
        from .auth import ROLES, es_gestor
        return {"csrf_token": csrf_token, "ROLES": ROLES, "DIAS": DIAS,
                "es_gestor": es_gestor, "hoy": db.ahora().date()}

    # Un dato vacío (NULL en la base) nunca se muestra como "None"
    app.jinja_env.finalize = lambda v: "" if v is None else v

    @app.template_filter("hora")
    def f_hora(v):
        return v.strftime("%H:%M") if isinstance(v, (time, datetime)) else (v or "—")

    @app.template_filter("fecha")
    def f_fecha(v):
        return v.strftime("%d/%m/%Y") if isinstance(v, (date, datetime)) else (v or "—")

    @app.template_filter("fechahora")
    def f_fechahora(v):
        return v.strftime("%d/%m/%Y %H:%M") if isinstance(v, datetime) else (v or "—")

    @app.template_filter("duracion")
    def f_duracion(minutos):
        if minutos is None:
            return "en curso"
        h, m = divmod(int(minutos), 60)
        return f"{h} h {m:02d} min" if h else f"{m} min"

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def error_http(e):
        from flask import render_template
        return render_template("error.html", error=e), e.code

    return app

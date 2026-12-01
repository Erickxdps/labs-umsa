"""Acceso a PostgreSQL con SQL explícito (psycopg 3).

Una conexión por petición, guardada en flask.g. Cada petición es una
transacción: se confirma al final si todo salió bien y se revierte si hubo error.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from flask import current_app, g, session


ZONA = ZoneInfo("America/La_Paz")


def ahora() -> datetime:
    """Fecha y hora de Bolivia, sin importar la zona horaria del servidor."""
    return datetime.now(ZONA).replace(tzinfo=None)


def get_db() -> psycopg.Connection:
    if "db" not in g:
        g.db = psycopg.connect(current_app.config["DATABASE_URL"], row_factory=dict_row)
        # La VM en la nube suele estar en UTC: current_date/now() deben ser hora de Bolivia
        g.db.execute("SET TIME ZONE 'America/La_Paz'")
        # Para que los triggers de auditoría sepan quién hizo el cambio
        usuario = session.get("username") or "anonimo"
        g.db.execute("SELECT set_config('app.usuario', %s, false)", (usuario,))
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is None:
        return
    try:
        if exc is None:
            db.commit()
        else:
            db.rollback()
    finally:
        db.close()


def query(sql: str, params=None, one: bool = False):
    cur = get_db().execute(sql, params)
    if cur.description is None:
        return None
    return cur.fetchone() if one else cur.fetchall()


def execute(sql: str, params=None):
    """Ejecuta dentro de un SAVEPOINT: si falla, la transacción sigue utilizable."""
    db = get_db()
    with db.transaction():
        cur = db.execute(sql, params)
        return cur.fetchone() if cur.description else None


# ---------------------------------------------------------------------------
#  Traducción de errores del motor a mensajes entendibles por el usuario
# ---------------------------------------------------------------------------
MENSAJES_RESTRICCION = {
    "ex_horario_lab": "Ese laboratorio ya tiene otra clase en ese día y horario.",
    "ex_horario_docente": "El docente ya tiene otra clase asignada en ese día y horario.",
    "ex_reserva_lab": "Ya existe una reserva vigente que se cruza con ese horario.",
    "ex_uso_lab": "El laboratorio ya está ocupado en ese horario (o tiene un uso sin marcar salida).",
    "ex_uso_docente": "El docente ya tiene un uso registrado que se cruza con ese horario.",
    "ux_gestion_una_activa": "Solo puede haber una gestión activa.",
    "ex_gestion_fechas": "Las fechas se cruzan con otra gestión ya registrada.",
    "ex_reserva_docente": "El docente ya tiene otra reserva vigente que se cruza con ese horario.",
}


def mensaje_error(e: Exception) -> str:
    diag = getattr(e, "diag", None)
    restriccion = getattr(diag, "constraint_name", None) if diag else None
    if restriccion in MENSAJES_RESTRICCION:
        return MENSAJES_RESTRICCION[restriccion]
    if isinstance(e, errors.UniqueViolation):
        detalle = getattr(diag, "message_detail", "") or ""
        m = re.search(r"\((\w+)\)=\((.*?)\)", detalle)
        return f"Ya existe un registro con {m.group(1)} = «{m.group(2)}»." if m else "Registro duplicado."
    if isinstance(e, errors.ForeignKeyViolation):
        return "No se puede eliminar: el registro está siendo usado en otra parte del sistema."
    if isinstance(e, errors.CheckViolation | errors.ExclusionViolation | errors.RaiseException):
        # Los triggers lanzan mensajes ya redactados para el usuario
        msg = getattr(diag, "message_primary", None)
        if msg and not msg.startswith("new row"):
            return msg
        return "Los datos no cumplen las reglas del sistema (revise horas, capacidad y fechas)."
    if isinstance(e, errors.DataError):
        return "Algún dato tiene un formato inválido."
    return "Error inesperado en la base de datos."

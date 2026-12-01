"""Lectura y validación de datos de formularios.

Toda validación aquí es para dar mensajes claros al usuario; las reglas
críticas se vuelven a verificar dentro de PostgreSQL.
"""
import re
from datetime import date, datetime, time

from flask import request


class ErrorFormulario(ValueError):
    pass


def texto(campo: str, etiqueta: str, requerido=True, max_len=200) -> str | None:
    v = (request.form.get(campo) or "").strip()
    if not v:
        if requerido:
            raise ErrorFormulario(f"El campo «{etiqueta}» es obligatorio.")
        return None
    if len(v) > max_len:
        raise ErrorFormulario(f"«{etiqueta}» admite como máximo {max_len} caracteres.")
    return v


def entero(campo: str, etiqueta: str, requerido=True, minimo=None, maximo=None) -> int | None:
    v = (request.form.get(campo) or "").strip()
    if not v:
        if requerido:
            raise ErrorFormulario(f"El campo «{etiqueta}» es obligatorio.")
        return None
    try:
        n = int(v)
    except ValueError:
        raise ErrorFormulario(f"«{etiqueta}» debe ser un número entero.") from None
    if minimo is not None and n < minimo:
        raise ErrorFormulario(f"«{etiqueta}» debe ser al menos {minimo}.")
    if maximo is not None and n > maximo:
        raise ErrorFormulario(f"«{etiqueta}» no puede ser mayor que {maximo}.")
    return n


def fecha(campo: str, etiqueta: str, requerido=True) -> date | None:
    v = (request.form.get(campo) or "").strip()
    if not v:
        if requerido:
            raise ErrorFormulario(f"El campo «{etiqueta}» es obligatorio.")
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ErrorFormulario(f"«{etiqueta}» no es una fecha válida.") from None


def hora(campo: str, etiqueta: str, requerido=True) -> time | None:
    v = (request.form.get(campo) or "").strip()
    if not v:
        if requerido:
            raise ErrorFormulario(f"El campo «{etiqueta}» es obligatorio.")
        return None
    try:
        return datetime.strptime(v[:5], "%H:%M").time()
    except ValueError:
        raise ErrorFormulario(f"«{etiqueta}» no es una hora válida (HH:MM).") from None


def opcion(campo: str, etiqueta: str, opciones) -> str:
    v = request.form.get(campo)
    if v not in opciones:
        raise ErrorFormulario(f"Seleccione un valor válido para «{etiqueta}».")
    return v


def email(campo: str, etiqueta: str = "Correo", requerido=False) -> str | None:
    v = texto(campo, etiqueta, requerido=requerido, max_len=120)
    if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        raise ErrorFormulario("El correo no tiene un formato válido.")
    return v


def casilla(campo: str) -> bool:
    return request.form.get(campo) in ("1", "on", "true")


def destino_seguro(valor: str | None, defecto: str) -> str:
    """Solo permite redirigir a rutas internas (evita open redirect)."""
    if valor and valor.startswith("/") and not valor.startswith("//") and "\\" not in valor:
        return valor
    return defecto


def arg_fecha(nombre: str, defecto: date) -> date:
    """Fecha desde la URL (?desde=2026-03-01); si es inválida usa el valor por defecto."""
    try:
        return date.fromisoformat(request.args.get(nombre, ""))
    except ValueError:
        return defecto


def arg_int(nombre: str) -> int | None:
    v = request.args.get(nombre, "")
    return int(v) if v.isdigit() else None

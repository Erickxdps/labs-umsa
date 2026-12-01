"""Reportes (pantalla y Excel) y bitácora de auditoría."""
from datetime import timedelta
from io import BytesIO

from flask import Blueprint, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import formularios as f
from .auth import roles
from .db import ahora, query

bp = Blueprint("reportes", __name__, url_prefix="/reportes")


def rango():
    hoy = ahora().date()
    return f.arg_fecha("desde", hoy.replace(day=1)), f.arg_fecha("hasta", hoy)


def datos_reportes(desde, hasta):
    p = {"d": desde, "h": hasta}
    return {
        "por_docente": query("""
            SELECT docente_id, docente, count(*) AS sesiones,
                   round(coalesce(sum(minutos), 0) / 60.0, 1) AS horas,
                   coalesce(sum(nro_estudiantes), 0) AS estudiantes,
                   count(*) FILTER (WHERE origen = 'regular') AS regulares,
                   count(*) FILTER (WHERE origen <> 'regular') AS extra
              FROM v_uso_detalle WHERE fecha BETWEEN %(d)s AND %(h)s
             GROUP BY docente_id, docente ORDER BY horas DESC""", p),
        "por_lab": query("""
            SELECT l.codigo, l.nombre, count(u.id) AS sesiones,
                   round(coalesce(sum(u.minutos), 0) / 60.0, 1) AS horas,
                   round(avg(u.nro_estudiantes)::numeric, 1) AS prom_estudiantes,
                   round(100.0 * avg(u.nro_estudiantes::numeric / l.capacidad), 0) AS ocupacion
              FROM laboratorio l
              LEFT JOIN v_uso_detalle u ON u.laboratorio_id = l.id AND u.fecha BETWEEN %(d)s AND %(h)s
             GROUP BY l.id ORDER BY l.codigo""", p),
        "por_materia": query("""
            SELECT sigla, materia, count(*) AS sesiones, round(coalesce(sum(minutos), 0) / 60.0, 1) AS horas
              FROM v_uso_detalle WHERE fecha BETWEEN %(d)s AND %(h)s AND sigla IS NOT NULL
             GROUP BY sigla, materia ORDER BY horas DESC LIMIT 15""", p),
        "por_dia": query("""
            SELECT extract(isodow FROM fecha)::int AS dia, count(*) AS sesiones
              FROM v_uso_detalle WHERE fecha BETWEEN %(d)s AND %(h)s GROUP BY 1 ORDER BY 1""", p),
        "cumplimiento": query("SELECT * FROM fn_cumplimiento(%(d)s, %(h)s)", p),
    }


@bp.route("/")
@roles("admin", "encargado")
def ver():
    desde, hasta = rango()
    datos = datos_reportes(desde, hasta)
    total_h = sum(float(r["horas"]) for r in datos["por_docente"])
    total_s = sum(r["sesiones"] for r in datos["por_docente"])
    max_dia = max((r["sesiones"] for r in datos["por_dia"]), default=0)
    return render_template("reportes/ver.html", desde=desde, hasta=hasta, total_h=total_h,
                           total_s=total_s, max_dia=max_dia, **datos)


@bp.route("/excel")
@roles("admin", "encargado")
def excel():
    desde, hasta = rango()
    datos = datos_reportes(desde, hasta)
    detalle = query("SELECT * FROM v_uso_detalle WHERE fecha BETWEEN %s AND %s ORDER BY fecha, hora_ingreso",
                    (desde, hasta))

    wb = Workbook()
    titulo = f"Uso de laboratorios — Informática UMSA — del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"
    hojas = [
        ("Por docente", ["Docente", "Sesiones", "Horas", "Estudiantes atendidos", "Regulares", "Extra"],
         [(r["docente"], r["sesiones"], float(r["horas"]), r["estudiantes"], r["regulares"], r["extra"])
          for r in datos["por_docente"]]),
        ("Por laboratorio", ["Código", "Laboratorio", "Sesiones", "Horas", "Prom. estudiantes", "Ocupación %"],
         [(r["codigo"], r["nombre"], r["sesiones"], float(r["horas"]),
           float(r["prom_estudiantes"] or 0), float(r["ocupacion"] or 0)) for r in datos["por_lab"]]),
        ("Cumplimiento", ["Docente", "Clases programadas", "Clases registradas", "Cumplimiento %"],
         [(r["docente"], r["programadas"], r["registradas"], float(r["porcentaje"] or 0))
          for r in datos["cumplimiento"]]),
        ("Detalle", ["Fecha", "Laboratorio", "Docente", "Materia", "Paralelo", "Ingreso", "Salida",
                     "Minutos", "Estudiantes", "Tema", "Origen", "Observaciones"],
         [(u["fecha"], u["lab_codigo"], u["docente"], u["sigla"], u["paralelo"], u["hora_ingreso"],
           u["hora_salida"], u["minutos"], u["nro_estudiantes"], u["tema"], u["origen"], u["observaciones"])
          for u in detalle]),
    ]
    cabecera = PatternFill("solid", fgColor="1F3A5F")
    for i, (nombre, columnas, filas) in enumerate(hojas):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = nombre
        ws.append([titulo])
        ws["A1"].font = Font(bold=True, size=12)
        ws.append([])
        ws.append(columnas)
        for c in ws[3]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = cabecera
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        for fila in filas:
            ws.append(list(fila))
        for col in range(1, len(columnas) + 1):
            letra = get_column_letter(col)
            largo = max((len(str(c.value)) for c in ws[letra][2:] if c.value is not None), default=8)
            ws.column_dimensions[letra].width = min(max(largo + 2, 10), 50)
        ws.freeze_panes = "A4"
        if nombre == "Detalle":
            for fila in ws.iter_rows(min_row=4):
                fila[0].number_format = "DD/MM/YYYY"
                fila[5].number_format = fila[6].number_format = "HH:MM"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"uso_laboratorios_{desde}_{hasta}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/auditoria")
@roles("admin")
def auditoria():
    tabla = request.args.get("tabla", "")
    hoy = ahora().date()
    desde = f.arg_fecha("desde", hoy - timedelta(days=7))
    filas = query("""SELECT * FROM auditoria
                      WHERE (%(t)s = '' OR tabla = %(t)s) AND fecha >= %(d)s
                      ORDER BY fecha DESC LIMIT 300""", {"t": tabla, "d": desde})
    # Para las actualizaciones, muestra solo los campos que cambiaron
    for a in filas:
        if a["operacion"] == "U" and a["antes"] and a["despues"]:
            a["cambios"] = {k: (a["antes"].get(k), v) for k, v in a["despues"].items()
                            if a["antes"].get(k) != v and k != "password_hash"}
        else:
            datos = a["despues"] or a["antes"] or {}
            a["cambios"] = {k: v for k, v in datos.items() if k != "password_hash"}
    tablas = [r["tabla"] for r in query("SELECT DISTINCT tabla FROM auditoria ORDER BY 1")]
    return render_template("reportes/auditoria.html", filas=filas, tabla=tabla, tablas=tablas, desde=desde)

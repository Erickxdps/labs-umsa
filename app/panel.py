"""Panel principal: tablero en vivo (encargado/admin) o "mi clase" (docente)."""
from flask import Blueprint, g, render_template

from .auth import login_required
from .db import ahora, query

bp = Blueprint("panel", __name__)


@bp.route("/")
@login_required
def inicio():
    momento = ahora()
    hoy, hora = momento.date(), momento.time()
    dia = hoy.isoweekday()
    ctx = {"momento": momento}

    ctx["labs"] = query("SELECT * FROM v_estado_laboratorios ORDER BY codigo")
    # Gestión activa y semana de clases en curso (para la portada del panel)
    ctx["gestion"] = query("SELECT * FROM gestion WHERE activa", one=True)
    if ctx["gestion"] and ctx["gestion"]["fecha_inicio"] <= hoy <= ctx["gestion"]["fecha_fin"]:
        ctx["semana"] = (hoy - ctx["gestion"]["fecha_inicio"]).days // 7 + 1
        ctx["semanas"] = (ctx["gestion"]["fecha_fin"] - ctx["gestion"]["fecha_inicio"]).days // 7 + 1

    if g.user["rol"] == "docente":
        doc = g.user["docente_id"]
        # Clases de hoy del docente, marcando si ya registró el ingreso
        ctx["clases_hoy"] = query("""
            SELECT h.*, u.id AS uso_id, u.hora_salida
              FROM v_horario_detalle h
              JOIN gestion gs ON gs.id = h.gestion_id AND gs.activa
              LEFT JOIN registro_uso u ON u.horario_id = h.id AND u.fecha = %s
             WHERE h.docente_id = %s AND h.dia_semana = %s
             ORDER BY h.hora_inicio""", (hoy, doc, dia))
        # Se puede marcar ingreso desde 20 min antes hasta el final de la clase
        for c in ctx["clases_hoy"]:
            ini = c["hora_inicio"].hour * 60 + c["hora_inicio"].minute
            fin = c["hora_fin"].hour * 60 + c["hora_fin"].minute
            ahora_min = hora.hour * 60 + hora.minute
            c["marcable"] = c["uso_id"] is None and ini - 20 <= ahora_min <= fin
            c["en_curso"] = ini <= ahora_min <= fin
        ctx["abiertos"] = query("SELECT * FROM v_uso_detalle WHERE docente_id = %s AND hora_salida IS NULL "
                                "ORDER BY fecha, hora_ingreso", (doc,))
        ctx["mis_reservas"] = query("""
            SELECT r.*, l.codigo AS lab_codigo FROM reserva r JOIN laboratorio l ON l.id = r.laboratorio_id
             WHERE r.docente_id = %s AND r.fecha >= %s AND r.estado IN ('pendiente', 'aprobada')
             ORDER BY r.fecha, r.hora_inicio LIMIT 5""", (doc, hoy))
        ctx["mes"] = query("""
            SELECT count(*) AS sesiones, round(coalesce(sum(minutos), 0) / 60.0, 1) AS horas
              FROM v_uso_detalle WHERE docente_id = %s AND date_trunc('month', fecha) = date_trunc('month', %s::date)
        """, (doc, hoy), one=True)
        return render_template("panel_docente.html", **ctx)

    ctx["kpi"] = query("""
        SELECT
          (SELECT count(*) FROM registro_uso WHERE fecha = %(h)s) AS usos_hoy,
          (SELECT count(*) FROM registro_uso WHERE fecha = %(h)s AND hora_salida IS NULL) AS en_curso,
          (SELECT round(coalesce(sum(extract(epoch FROM hora_salida - hora_ingreso)), 0) / 3600, 1)
             FROM registro_uso WHERE date_trunc('month', fecha) = date_trunc('month', %(h)s::date)) AS horas_mes,
          (SELECT count(*) FROM incidencia WHERE estado <> 'resuelta') AS incidencias,
          (SELECT count(*) FROM reserva WHERE estado = 'pendiente' AND fecha >= %(h)s) AS reservas_pend,
          (SELECT count(*) FROM registro_uso WHERE hora_salida IS NULL AND fecha < %(h)s) AS olvidados
    """, {"h": hoy}, one=True)
    # Próximas clases de hoy según el horario (y si ya se registraron)
    ctx["agenda"] = query("""
        SELECT h.*, u.id AS uso_id, u.hora_salida
          FROM v_horario_detalle h
          JOIN gestion gs ON gs.id = h.gestion_id AND gs.activa
          LEFT JOIN registro_uso u ON u.horario_id = h.id AND u.fecha = %s
         WHERE h.dia_semana = %s
         ORDER BY h.hora_inicio, h.lab_codigo""", (hoy, dia))
    ctx["reservas_hoy"] = query("""
        SELECT r.*, l.codigo AS lab_codigo, d.apellidos || ', ' || d.nombres AS docente
          FROM reserva r JOIN laboratorio l ON l.id = r.laboratorio_id JOIN docente d ON d.id = r.docente_id
         WHERE r.fecha = %s AND r.estado = 'aprobada' ORDER BY r.hora_inicio""", (hoy,))
    ctx["hora"] = hora
    return render_template("panel.html", **ctx)

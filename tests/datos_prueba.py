"""Datos FICTICIOS usados solo por las pruebas automáticas (no se cargan en producción)."""
import random
import unicodedata
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
from werkzeug.security import generate_password_hash

# ---------------------------------------------------------------------------
#  Datos de demostración (ficticios, pero con la estructura real de la carrera)
# ---------------------------------------------------------------------------
LABS = [
    ("LAB-1", "Laboratorio 1", "Edificio de Informática, 2.º patio Monoblock, piso 2", 40, 40),
    ("LAB-2", "Laboratorio 2", "Edificio de Informática, 2.º patio Monoblock, piso 2", 35, 35),
    ("P4-LAB", "Laboratorio Piso 4", "Edificio de Informática, 2.º patio Monoblock, piso 4", 30, 30),
    ("LASIN-1", "LASIN Sala 1", "1.er patio Monoblock Central (acceso calle J. J. Pérez)", 45, 45),
    ("LASIN-2", "LASIN Sala 2", "1.er patio Monoblock Central (acceso calle J. J. Pérez)", 30, 28),
]
MATERIAS = [
    ("INF-111", "Introducción a la Informática", 1), ("INF-113", "Laboratorio de Computación", 1),
    ("INF-121", "Algoritmos y Programación", 2), ("INF-131", "Estructura de Datos y Algoritmos", 3),
    ("INF-132", "Base de Datos I", 3), ("INF-143", "Taller de Programación", 4),
    ("INF-151", "Sistemas Operativos", 5), ("INF-161", "Diseño y Administración de Base de Datos", 6),
    ("INF-163", "Ingeniería de Software", 6), ("INF-272", "Taller de Base de Datos", 7),
    ("INF-273", "Telemática", 7), ("INF-281", "Taller de Sistemas de Información", 8),
]
DOCENTES = [
    ("4876512", "María Elena", "Quispe Mamani", "titular"), ("3398210", "Carlos Alberto", "Rojas Vargas", "titular"),
    ("6021457", "Ana Lucía", "Choque Flores", "interino"), ("5512983", "Jorge Luis", "Mendoza Ticona", "titular"),
    ("7145320", "Patricia", "Gutiérrez Limachi", "invitado"), ("4210876", "Rodrigo", "Calle Apaza", "titular"),
    ("8034512", "Daniela", "Torrez Huanca", "auxiliar"), ("3987654", "Fernando", "Alanoca Poma", "interino"),
]
# (lab, docente, materia, paralelo, día, inicio, fin)
HORARIO = [
    (0, 0, 2, "A", 1, "08:00", "10:00"), (0, 0, 2, "B", 3, "08:00", "10:00"), (0, 1, 3, "A", 2, "10:00", "12:00"),
    (0, 1, 3, "A", 4, "10:00", "12:00"), (0, 6, 0, "A", 5, "14:00", "16:00"), (1, 2, 4, "A", 1, "10:00", "12:00"),
    (1, 2, 4, "B", 3, "14:00", "16:00"), (1, 3, 7, "A", 2, "08:00", "10:00"), (1, 3, 9, "A", 4, "18:30", "20:30"),
    (2, 4, 6, "A", 1, "14:00", "16:00"), (2, 4, 6, "B", 2, "14:00", "16:00"), (2, 5, 10, "A", 3, "10:00", "12:00"),
    (3, 6, 1, "A", 1, "12:00", "14:00"), (3, 6, 1, "B", 2, "12:00", "14:00"), (3, 7, 5, "A", 3, "16:00", "18:00"),
    (3, 7, 11, "A", 5, "08:00", "10:00"), (4, 5, 8, "A", 4, "14:00", "16:00"), (4, 0, 2, "C", 5, "10:00", "12:00"),
    (0, 3, 9, "B", 6, "08:00", "10:00"), (1, 1, 3, "B", 5, "16:00", "18:00"),
]
TEMAS = ["Práctica guiada", "Laboratorio evaluado", "Ejercicios en clase", "Proyecto en equipos",
         "Repaso para el parcial", "Introducción al tema", "Configuración del entorno", "Defensa de prácticas"]
TEMAS_MATERIA = {
    "INF-121": ["Arreglos y matrices", "Recursividad", "Ordenamiento burbuja e inserción", "Funciones en C++"],
    "INF-131": ["Listas enlazadas", "Pilas y colas", "Árboles binarios de búsqueda", "Grafos: BFS y DFS"],
    "INF-132": ["Modelo entidad-relación", "Normalización 3FN", "Consultas SELECT con JOIN", "Subconsultas"],
    "INF-151": ["Procesos y fork()", "Planificación de CPU", "Hilos POSIX", "Semáforos y exclusión mutua"],
    "INF-161": ["Índices B-tree", "Transacciones y aislamiento", "Triggers en PL/pgSQL", "Respaldo con pg_dump"],
    "INF-272": ["Procedimientos almacenados", "Vistas materializadas", "Optimización con EXPLAIN"],
    "INF-273": ["Subredes y VLSM", "Configuración de routers", "Captura con Wireshark"],
}


def sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


ZONA = ZoneInfo("America/La_Paz")


def _crear_reserva(cx, cur, rnd, lab_ids, doc_ids, mat_ids, usuarios_doc, hoy, f,
                   lab, doc, mat, hi, hf, motivo, estado):
    with cx.transaction():
        rid = cur.execute("""INSERT INTO reserva (laboratorio_id, docente_id, materia_id, fecha, hora_inicio,
                                 hora_fin, motivo, estado, solicitado_por, atendido_por, respuesta)
                             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                          (lab_ids[lab], doc_ids[doc], mat_ids[mat] if mat is not None else None, f, hi, hf,
                           motivo, estado, usuarios_doc[doc], None if estado == "pendiente" else 1,
                           "El ambiente está reservado para mantenimiento" if estado == "rechazada" else None)
                          ).fetchone()[0]
        if estado == "aprobada" and f < hoy:
            cur.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, materia_id, reserva_id, fecha,
                               hora_ingreso, hora_salida, nro_estudiantes, tema, registrado_por)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (lab_ids[lab], doc_ids[doc], mat_ids[mat] if mat is not None else None, rid, f, hi, hf,
                         rnd.randint(10, 25), motivo, usuarios_doc[doc]))


def cargar_demo(cx):
    rnd = random.Random(2026)
    hoy = datetime.now(ZONA).date()
    cur = cx.cursor()

    lab_ids = [cur.execute("""INSERT INTO laboratorio (codigo, nombre, ubicacion, capacidad, nro_equipos, descripcion)
                              VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                           (*l, "Windows 11 / Ubuntu 24.04 · VS Code, Code::Blocks, PostgreSQL, NetBeans")
                           ).fetchone()[0] for l in LABS]
    mat_ids = [cur.execute("INSERT INTO materia (sigla, nombre, semestre) VALUES (%s,%s,%s) RETURNING id",
                           m).fetchone()[0] for m in MATERIAS]
    doc_ids = [cur.execute("""INSERT INTO docente (ci, nombres, apellidos, categoria, email)
                              VALUES (%s,%s,%s,%s,%s) RETURNING id""",
                           (*d[:3], d[3], sin_tildes(f"{d[1].split()[0]}.{d[2].split()[0]}@demo.umsa.bo".lower()))
                           ).fetchone()[0] for d in DOCENTES]

    # Gestión que contiene a hoy (II: agosto–diciembre, I: febrero–julio)
    if hoy.month >= 8:
        nombre, ini, fin = f"II/{hoy.year}", date(hoy.year, 8, 3), date(hoy.year, 12, 19)
    else:
        nombre, ini, fin = f"I/{hoy.year}", date(hoy.year, 2, 2), date(hoy.year, 7, 11)
    gid = cur.execute("INSERT INTO gestion (nombre, fecha_inicio, fecha_fin, activa) VALUES (%s,%s,%s,true) "
                      "RETURNING id", (nombre, ini, fin)).fetchone()[0]

    horarios = []
    for lab, doc, mat, par, dia, hi, hf in HORARIO:
        hid = cur.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id, paralelo,
                                 dia_semana, hora_inicio, hora_fin) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                          (gid, lab_ids[lab], doc_ids[doc], mat_ids[mat], par, dia, hi, hf)).fetchone()[0]
        horarios.append((hid, lab, doc, mat, par, dia, time.fromisoformat(hi), time.fromisoformat(hf)))

    # Usuarios: admin, encargado y una cuenta por docente
    clave = generate_password_hash("labs2026")
    cur.execute("INSERT INTO usuario (username, nombre, rol, password_hash) VALUES "
                "('admin', 'Administrador del sistema', 'admin', %s), "
                "('encargado', 'Encargado de Laboratorio', 'encargado', %s)", (clave, clave))
    usuarios_doc = {}
    for i, (d, did) in enumerate(zip(DOCENTES, doc_ids)):
        user = sin_tildes(d[2].split()[0].lower())
        usuarios_doc[i] = cur.execute(
            "INSERT INTO usuario (username, nombre, rol, docente_id, password_hash) "
            "VALUES (%s, %s, 'docente', %s, %s) RETURNING id",
            (user, f"{d[1]} {d[2]}", did, clave)).fetchone()[0]

    # Bitácora: clases desde el inicio de la gestión (o 10 semanas atrás) hasta hoy
    desde = max(ini, hoy - timedelta(weeks=10))
    ahora_t = datetime.now(ZONA).time()
    n = 0
    dia = desde
    while dia <= hoy:
        for hid, lab, doc, mat, par, dsem, hi, hf in horarios:
            if dia.isoweekday() != dsem:
                continue
            if dia == hoy and hi > ahora_t:
                continue
            # cada docente tiene su propio nivel de cumplimiento
            if rnd.random() > (0.97 - doc * 0.035):
                continue
            ing = (datetime.combine(dia, hi) + timedelta(minutes=rnd.randint(-5, 12))).time()
            sal = (datetime.combine(dia, hf) - timedelta(minutes=rnd.randint(0, 15))).time()
            if dia == hoy and hf > ahora_t:
                sal = None  # clase en curso ahora mismo
            sigla = MATERIAS[mat][0]
            tema = rnd.choice(TEMAS_MATERIA.get(sigla, []) + TEMAS)
            cap = LABS[lab][3]
            cur.execute("""INSERT INTO registro_uso (laboratorio_id, docente_id, materia_id, horario_id, paralelo,
                               fecha, hora_ingreso, hora_salida, nro_estudiantes, tema, registrado_por)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (lab_ids[lab], doc_ids[doc], mat_ids[mat], hid, par, dia, ing, sal,
                         rnd.randint(int(cap * .5), cap), tema, usuarios_doc[doc]))
            n += 1
        dia += timedelta(days=1)

    # Reservas: algunas pasadas (usadas), aprobadas futuras y pendientes
    reservas = [(-12, 0, 1, 4, "16:00", "18:00", "Examen de recuperación", "aprobada"),
                (-5, 3, 3, 3, "18:00", "20:00", "Taller de PostgreSQL para auxiliares", "aprobada"),
                (2, 1, 2, 4, "08:00", "10:00", "Clase de reposición", "aprobada"),
                (3, 4, 5, 8, "10:00", "12:00", "Defensa de proyectos", "pendiente"),
                (5, 2, 4, 6, "16:30", "18:30", "Práctica adicional de hilos", "pendiente"),
                (-3, 0, 7, None, "18:00", "20:00", "Curso de Git", "rechazada")]
    for dd, lab, doc, mat, hi, hf, motivo, estado in reservas:
        # Prueba días sucesivos hasta encontrar uno sin choques (los valida el propio motor)
        for intento in range(10):
            f = hoy + timedelta(days=dd + intento * (1 if dd >= 0 else -1))
            if f.isoweekday() == 7:
                continue
            try:
                _crear_reserva(cx, cur, rnd, lab_ids, doc_ids, mat_ids, usuarios_doc, hoy, f,
                               lab, doc, mat, hi, hf, motivo, estado)
                break
            except psycopg.Error:
                continue


    incidencias = [(0, "PC-07", "hardware", "alta", "La PC no enciende; la fuente hace un chasquido.", "abierta"),
                   (1, "PC-15", "software", "media", "PostgreSQL no inicia: falta el servicio tras la actualización.", "en_proceso"),
                   (3, None, "red", "alta", "Sin internet en la fila 3 (switch del rack apagado).", "abierta"),
                   (2, "PC-02", "hardware", "baja", "El mouse no funciona.", "resuelta"),
                   (4, None, "electrico", "media", "Dos tomacorrientes sin energía junto a la ventana.", "resuelta")]
    for lab, eq, tipo, prio, desc, est in incidencias:
        cur.execute("""INSERT INTO incidencia (laboratorio_id, nro_equipo, tipo, prioridad, descripcion, estado,
                           solucion, reportado_por, fecha_reporte)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s, now() - %s * interval '1 day')""",
                    (lab_ids[lab], eq, tipo, prio, desc, est,
                     "Se reemplazó el componente / se restableció el servicio." if est == "resuelta" else None,
                     usuarios_doc[rnd.randrange(len(DOCENTES))], rnd.randint(1, 20)))
    print(f"· Demo cargada: {len(LABS)} laboratorios, {len(DOCENTES)} docentes, {len(HORARIO)} clases, "
          f"{n} usos, gestión {nombre}")
    print("  Usuarios (contraseña labs2026): admin, encargado, " +
          ", ".join(sin_tildes(d[2].split()[0].lower()) for d in DOCENTES))



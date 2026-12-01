"""Carga los datos REALES extraídos del SSA de Informática UMSA.

Fuente: db/datos_reales/ssa_horarios_2026.txt (copiado del SSA, ver cabecera del archivo).
Solo se registra lo que figura en la fuente:
  * laboratorios: los ambientes de las clases cuyo código es de laboratorio (P#-Lab#, LASIN #)
  * docentes y materias: todos los que figuran en el horario
  * horario: solo las clases que se dictan en laboratorios
Lo que la fuente no dice (capacidad, CI, semestre, categoría) queda vacío.

Uso:
    python scripts/cargar_reales.py --gestion "II/2026" --inicio 2026-08-03 --fin 2026-12-19 \\
        [--gestion-anterior "I/2026" --inicio-anterior 2026-03-02 --fin-anterior 2026-07-18]
"""
import argparse
import csv
import os
import re
import secrets
import sys
import unicodedata
from datetime import date
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RAIZ / "db" / "datos_reales" / "ssa_horarios_2026.txt"
DIAS = {"LUNES": 1, "MARTES": 2, "MIERCOLES": 3, "JUEVES": 4, "VIERNES": 5, "SABADO": 6}
PERIODOS = {"PRIMERO": "I", "SEGUNDO": "II"}
ES_LAB = re.compile(r"^(P\d+-Lab\d+|LASIN \d+)$", re.I)
TITULOS = ("Lic.", "Ing.", "M.Sc.", "Ph.D.")
# Laboratorios confirmados por el usuario (2026-12-01) que no aparecen en el horario del SSA consultado
LABS_CONFIRMADOS = ["P3-Lab2", "P3-Lab3"]
# Capacidad indicada por el usuario (2026-12-01): salas LASIN 70 puestos, el resto 50
def capacidad_de(codigo: str) -> int:
    return 70 if codigo.upper().startswith("LASIN") else 50


def sin_tildes(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()


def leer_fuente():
    """Devuelve una lista de clases: dict(periodo, sigla, materia, paralelo, docente, sesiones)."""
    clases = []
    for linea in FUENTE.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        periodo, sigla, materia, paralelo, docente, horario = [p.strip() for p in linea.split("|")]
        sesiones = []
        for tramo in horario.split(";"):
            m = re.match(r"(.+?) de (\d\d:\d\d) a (\d\d:\d\d) - (.+)", tramo.strip())
            if not m:
                raise ValueError(f"Horario no reconocido: {tramo!r}")
            dias = [DIAS[d.strip()] for d in m.group(1).split(" y ")]
            ambientes = [a.strip() for a in m.group(4).split(" y ")]
            sesiones.append((dias, m.group(2), m.group(3), ambientes))
        clases.append(dict(periodo=periodo, sigla=sigla, materia=materia, paralelo=paralelo,
                           docente=docente, sesiones=sesiones))
    return clases


def separar_nombre(completo: str):
    """'M.Sc. GROVER ALEX RODRIGUEZ RAMIREZ' -> ('M.Sc.', 'Grover Alex', 'Rodriguez Ramirez').
    Convención boliviana: las dos últimas palabras son los apellidos."""
    titulo = next((t for t in TITULOS if completo.startswith(t + " ")), None)
    resto = completo[len(titulo) + 1:] if titulo else completo
    partes = resto.title().split()
    return titulo, " ".join(partes[:-2]), " ".join(partes[-2:])


def nombre_lab(codigo: str) -> str:
    m = re.match(r"P(\d+)-Lab(\d+)", codigo, re.I)
    return f"Laboratorio {m.group(2)} — Piso {m.group(1)}" if m else codigo


def cargar(cx, gestiones: dict, clave_inicial: str | None = None):
    """clave_inicial=None genera una contraseña aleatoria por docente (recomendado en producción)."""
    clases = leer_fuente()
    cur = cx.cursor()

    # Gestiones (las fechas las da quien ejecuta el script, desde el calendario oficial)
    gest_ids = {}
    for periodo, (nombre, ini, fin) in gestiones.items():
        gest_ids[periodo] = cur.execute(
            """INSERT INTO gestion (nombre, fecha_inicio, fecha_fin) VALUES (%s,%s,%s)
               ON CONFLICT (nombre) DO UPDATE SET fecha_inicio = EXCLUDED.fecha_inicio,
                                                  fecha_fin = EXCLUDED.fecha_fin RETURNING id""",
            (nombre, ini, fin)).fetchone()[0]
    activa = max(gestiones, key=lambda p: gestiones[p][1])
    cur.execute("UPDATE gestion SET activa = false WHERE activa AND id <> %s", (gest_ids[activa],))
    cur.execute("UPDATE gestion SET activa = true WHERE id = %s", (gest_ids[activa],))

    # Laboratorios: solo ambientes de laboratorio que aparecen en la fuente
    labs = sorted({a for c in clases for s in c["sesiones"] for a in s[3] if ES_LAB.match(a)}
                  | set(LABS_CONFIRMADOS))
    lab_ids = {}
    for codigo in labs:
        piso = re.match(r"P(\d+)-", codigo)
        lab_ids[codigo] = cur.execute(
            """INSERT INTO laboratorio (codigo, nombre, ubicacion, capacidad) VALUES (%s,%s,%s,%s)
               ON CONFLICT (codigo) DO UPDATE SET nombre = EXCLUDED.nombre, capacidad = EXCLUDED.capacidad
               RETURNING id""",
            (codigo, nombre_lab(codigo), f"Piso {piso.group(1)}" if piso else None,
             capacidad_de(codigo))).fetchone()[0]

    # Materias
    mat_ids = {}
    for c in clases:
        if c["sigla"] not in mat_ids:
            mat_ids[c["sigla"]] = cur.execute(
                """INSERT INTO materia (sigla, nombre) VALUES (%s,%s)
                   ON CONFLICT (sigla) DO UPDATE SET nombre = EXCLUDED.nombre RETURNING id""",
                (c["sigla"], c["materia"].title())).fetchone()[0]

    # Docentes y sus cuentas de usuario
    doc_ids, usuarios = {}, []  # usuarios: (username, nombre, contraseña)
    for c in clases:
        if c["docente"] in doc_ids:
            continue
        titulo, nombres, apellidos = separar_nombre(c["docente"])
        fila = cur.execute("SELECT id FROM docente WHERE nombres = %s AND apellidos = %s",
                           (nombres, apellidos)).fetchone()
        if fila:
            doc_ids[c["docente"]] = fila[0]
            continue
        did = cur.execute("""INSERT INTO docente (titulo, nombres, apellidos) VALUES (%s,%s,%s) RETURNING id""",
                          (titulo, nombres, apellidos)).fetchone()[0]
        doc_ids[c["docente"]] = did
        # usuario: inicial del nombre + primer apellido (jcayoja); si se repite, se agrega el 2.º apellido
        base = sin_tildes((nombres[0] + apellidos.split()[0]).lower())
        user = base
        if cur.execute("SELECT 1 FROM usuario WHERE username = %s", (user,)).fetchone():
            user = base + sin_tildes(apellidos.split()[1][0].lower())
        clave = clave_inicial or secrets.token_urlsafe(9)
        nombre_completo = f"{titulo + ' ' if titulo else ''}{nombres} {apellidos}"
        cur.execute("""INSERT INTO usuario (username, nombre, rol, docente_id, password_hash)
                       VALUES (%s,%s,'docente',%s,%s)""",
                    (user, nombre_completo, did, generate_password_hash(clave)))
        usuarios.append((user, nombre_completo, clave))

    # Horario: solo las sesiones en laboratorio
    n = 0
    for c in clases:
        if c["periodo"] not in gest_ids:
            continue
        gid = gest_ids[c["periodo"]]
        for dias, hi, hf, ambientes in c["sesiones"]:
            for amb in ambientes:
                if not ES_LAB.match(amb):
                    continue
                for dia in dias:
                    cur.execute("""INSERT INTO horario (gestion_id, laboratorio_id, docente_id, materia_id,
                                       paralelo, dia_semana, hora_inicio, hora_fin)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                                (gid, lab_ids[amb], doc_ids[c["docente"]], mat_ids[c["sigla"]],
                                 c["paralelo"], dia, hi, hf))
                    n += 1

    print(f"· {len(labs)} laboratorios: {', '.join(labs)}")
    print(f"· {len(doc_ids)} docentes, {len(mat_ids)} materias, {n} bloques de horario en laboratorio")
    print(f"· Gestión activa: {gestiones[activa][0]}")
    if usuarios and clave_inicial:
        print(f"· Cuentas de docente creadas (contraseña inicial «{clave_inicial}»): "
              + ", ".join(u for u, _, _ in usuarios))
    elif usuarios:
        # Contraseñas aleatorias: se entregan a cada docente y nunca se suben al repositorio
        archivo = RAIZ / "cuentas_docentes.csv"
        nuevo = not archivo.exists()
        with open(archivo, "a", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            if nuevo:
                w.writerow(["usuario", "nombre", "contraseña_inicial"])
            w.writerows(usuarios)
        archivo.chmod(0o600)
        print(f"· {len(usuarios)} cuentas de docente con contraseña aleatoria → {archivo}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gestion", required=True, help='nombre, p. ej. "II/2026" (SEGUNDO 2026 en el SSA)')
    ap.add_argument("--inicio", required=True, type=date.fromisoformat)
    ap.add_argument("--fin", required=True, type=date.fromisoformat)
    ap.add_argument("--gestion-anterior", help='p. ej. "I/2026" (PRIMERO 2026 en el SSA)')
    ap.add_argument("--inicio-anterior", type=date.fromisoformat)
    ap.add_argument("--fin-anterior", type=date.fromisoformat)
    ap.add_argument("--clave-inicial", help="misma contraseña para todas las cuentas docentes (solo para "
                    "pruebas locales); si se omite, se genera una aleatoria por docente en cuentas_docentes.csv")
    args = ap.parse_args()

    def periodo_ssa(nombre):  # "II/2026" -> "SEGUNDO 2026"
        rom, anio = nombre.split("/")
        return {v: k for k, v in PERIODOS.items()}[rom] + " " + anio

    gestiones = {periodo_ssa(args.gestion): (args.gestion, args.inicio, args.fin)}
    if args.gestion_anterior:
        gestiones[periodo_ssa(args.gestion_anterior)] = (args.gestion_anterior, args.inicio_anterior,
                                                          args.fin_anterior)
    load_dotenv(RAIZ / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta DATABASE_URL (archivo .env).")
    with psycopg.connect(url) as cx:
        cx.execute("SET TIME ZONE 'America/La_Paz'")
        cx.execute("SELECT set_config('app.usuario', 'carga_ssa', false)")
        cargar(cx, gestiones, args.clave_inicial)
    print("Listo.")


if __name__ == "__main__":
    main()

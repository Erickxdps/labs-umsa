"""Crea o actualiza la estructura de la base de datos.

Uso:
    python scripts/init_db.py                  # aplica el esquema (idempotente)
    python scripts/init_db.py --reset          # BORRA todo y recrea el esquema vacío
    python scripts/init_db.py --admin USUARIO  # crea un administrador (pide contraseña)

Los datos reales se cargan después con scripts/cargar_reales.py.
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")
URL = os.environ.get("DATABASE_URL", "postgresql://labs_app:labs_dev_2026@localhost:5433/labs_umsa")


def aplicar_esquema(cx, reset: bool):
    if reset:
        cx.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        print("· Esquema borrado")
    # La base trabaja en hora de Bolivia aunque el servidor esté en UTC
    db = cx.execute("SELECT current_database()").fetchone()[0]
    cx.execute(f'ALTER DATABASE "{db}" SET timezone = \'America/La_Paz\'')
    cx.execute("SET TIME ZONE 'America/La_Paz'")
    for archivo in sorted((RAIZ / "db").glob("*.sql")):
        cx.execute(archivo.read_text(encoding="utf-8"))
        print(f"· Aplicado {archivo.name}")


def crear_admin(cx, username: str, password: str, nombre: str = "Administrador del sistema"):
    cx.execute("""INSERT INTO usuario (username, nombre, rol, password_hash)
                  VALUES (%s, %s, 'admin', %s)
                  ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash,
                                                       rol = 'admin', activo = true""",
               (username, nombre, generate_password_hash(password)))
    print(f"· Administrador «{username}» listo")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="BORRA todos los datos y recrea el esquema")
    ap.add_argument("--admin", metavar="USUARIO", help="crea o restablece un administrador")
    args = ap.parse_args()
    if args.reset and input("Esto BORRA todos los datos. Escriba SI para continuar: ") != "SI":
        sys.exit("Cancelado.")
    with psycopg.connect(URL) as cx:
        cx.execute("SELECT set_config('app.usuario', 'init_db', false)")
        aplicar_esquema(cx, args.reset)
        if args.admin:
            pw = getpass.getpass(f"Contraseña para {args.admin}: ")
            if len(pw) < 8:
                sys.exit("La contraseña debe tener al menos 8 caracteres.")
            crear_admin(cx, args.admin, pw)
    print("Listo.")


if __name__ == "__main__":
    main()

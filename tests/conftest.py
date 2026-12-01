"""Fixtures: base de datos de pruebas recreada con la demo en cada sesión."""
import os
import re
import sys
from pathlib import Path

import psycopg
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
URL_TEST = os.environ.get("TEST_DATABASE_URL",
                          "postgresql://labs_app:labs_dev_2026@localhost:5433/labs_umsa_test")
os.environ["DATABASE_URL"] = URL_TEST

from app import create_app  # noqa: E402
from scripts import init_db  # noqa: E402
from tests import datos_prueba  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def base_demo():
    with psycopg.connect(URL_TEST) as cx:
        init_db.aplicar_esquema(cx, reset=True)
        datos_prueba.cargar_demo(cx)


@pytest.fixture
def db():
    with psycopg.connect(URL_TEST, autocommit=True) as cx:
        cx.execute("SET TIME ZONE 'America/La_Paz'")
        yield cx


@pytest.fixture
def app():
    return create_app({"DATABASE_URL": URL_TEST, "TESTING": True})


@pytest.fixture
def client(app):
    return app.test_client()


class Sesion:
    """Cliente con sesión iniciada que agrega el token CSRF a cada POST."""

    def __init__(self, client):
        self.c = client
        self.csrf = None

    def get(self, url, **kw):
        r = self.c.get(url, **kw)
        m = re.search(rb'name="csrf" value="([^"]+)"', r.data)
        if m:
            self.csrf = m.group(1).decode()
        return r

    def post(self, url, data=None, **kw):
        if self.csrf is None:
            self.get("/")
        data = dict(data or {})
        data.setdefault("csrf", self.csrf)
        return self.c.post(url, data=data, **kw)


def iniciar(client, usuario, clave="labs2026"):
    s = Sesion(client)
    s.get("/login")
    r = s.post("/login", {"username": usuario, "password": clave})
    assert r.status_code == 302, f"no pudo ingresar {usuario}"
    s.get("/")
    return s


@pytest.fixture
def admin(client):
    return iniciar(client, "admin")


@pytest.fixture
def encargado(client):
    return iniciar(client, "encargado")


@pytest.fixture
def docente(client):
    return iniciar(client, "quispe")

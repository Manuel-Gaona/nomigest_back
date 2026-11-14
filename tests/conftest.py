import pytest

from app import create_app
from app.cli import cargar_demo
from app.config import TestConfig
from app.extensions import db


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        cargar_demo()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _login(client, usuario, password):
    respuesta = client.post("/api/auth/login", json={"nombre_usuario": usuario, "password": password})
    assert respuesta.status_code == 200, respuesta.get_json()
    return {"Authorization": f"Bearer {respuesta.get_json()['access_token']}"}


@pytest.fixture()
def admin(client):
    return _login(client, "admin", "admin12345")


@pytest.fixture()
def rh(client):
    return _login(client, "rh", "rh123456")


@pytest.fixture()
def empleado(client):
    return _login(client, "lhernandez", "empleado123")

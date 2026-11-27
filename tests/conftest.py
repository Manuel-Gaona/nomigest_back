import json
import os
import time
import uuid
from datetime import datetime, timezone

import pytest

from app import create_app
from app.cli import cargar_demo
from app.config import TestConfig
from app.extensions import db
from app.utils.observabilidad import cerrar_handlers_observabilidad

def _default_log_dir():
    back_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
    monitoreo = os.path.abspath(os.path.join(back_dir, os.pardir, "nomigest_monitoreo"))
    if os.path.isdir(monitoreo):
        return os.path.join(monitoreo, "logs")
    return os.path.join(back_dir, "logs")


_LOG_DIR_DEFAULT = _default_log_dir()
_CORRIDA_ID = uuid.uuid4().hex[:10]
_RESUMEN_CORRIDA = {"inicio": 0.0, "total": 0, "passed": 0, "failed": 0, "skipped": 0}


def _escribir_log_prueba(payload):
    if os.environ.get("NOMIGEST_TEST_LOG_DESACTIVADO") == "1":
        return
    log_dir = os.environ.get("NOMIGEST_LOG_DIR", _LOG_DIR_DEFAULT)
    os.makedirs(log_dir, exist_ok=True)
    ruta = os.path.join(log_dir, "pruebas_funcionales.jsonl")
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def pytest_sessionstart(session):
    _RESUMEN_CORRIDA["inicio"] = time.perf_counter()
    _RESUMEN_CORRIDA["total"] = 0
    _RESUMEN_CORRIDA["passed"] = 0
    _RESUMEN_CORRIDA["failed"] = 0
    _RESUMEN_CORRIDA["skipped"] = 0


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when != "call" and not (rep.when == "setup" and rep.failed):
        return

    resultado = "PASSED" if rep.passed else ("SKIPPED" if rep.skipped else "FAILED")
    _RESUMEN_CORRIDA["total"] += 1
    _RESUMEN_CORRIDA[resultado.lower()] += 1

    archivo = os.path.basename(str(item.fspath))
    modulo = archivo.removeprefix("test_").removesuffix(".py")
    detalle_error = None
    if rep.failed and rep.longreprtext:
        detalle_error = rep.longreprtext.splitlines()[-1][:300]

    _escribir_log_prueba(
        {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "origen": "pruebas_funcionales",
            "nivel": "ERROR" if rep.failed else "INFO",
            "corrida_id": _CORRIDA_ID,
            "evento": "caso_prueba",
            "modulo": modulo,
            "prueba": item.name,
            "resultado": resultado,
            "duracion_ms": round(rep.duration * 1000.0, 2),
            "detalle_error": detalle_error,
        }
    )


def pytest_sessionfinish(session, exitstatus):
    total = _RESUMEN_CORRIDA["total"]
    passed = _RESUMEN_CORRIDA["passed"]
    failed = _RESUMEN_CORRIDA["failed"]
    duracion_ms = round((time.perf_counter() - _RESUMEN_CORRIDA["inicio"]) * 1000.0, 2)
    tasa = round((passed / total) * 100.0, 2) if total else 0.0
    _escribir_log_prueba(
        {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "origen": "pruebas_funcionales",
            "nivel": "ERROR" if failed > 0 else "INFO",
            "corrida_id": _CORRIDA_ID,
            "evento": "resumen_corrida",
            "modulo": "suite_completa",
            "prueba": "resumen_pytest",
            "resultado": "PASSED" if failed == 0 and exitstatus == 0 else "FAILED",
            "total": total,
            "passed": passed,
            "failed": failed,
            "skipped": _RESUMEN_CORRIDA["skipped"],
            "tasa_exito_pct": tasa,
            "duracion_ms": duracion_ms,
        }
    )


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        cargar_demo()
        yield app
        db.session.remove()
        db.drop_all()
    cerrar_handlers_observabilidad(app)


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

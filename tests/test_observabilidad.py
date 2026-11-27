import json
import os

from app import create_app
from app.cli import cargar_demo
from app.config import TestConfig
from app.extensions import db
from app.utils.observabilidad import cerrar_handlers_observabilidad, sanitizar_datos


def test_salud_vivo_y_listo(client):
    r_salud = client.get("/api/salud")
    assert r_salud.status_code == 200
    datos = r_salud.get_json()
    assert datos["estado"] == "ok"
    assert datos["bd_ok"] is True

    r_vivo = client.get("/api/salud/vivo")
    assert r_vivo.status_code == 200
    assert r_vivo.get_json()["estado"] == "ok"

    r_listo = client.get("/api/salud/listo")
    assert r_listo.status_code == 200
    assert r_listo.get_json()["bd_ok"] is True


def test_request_id_y_metricas_prometheus(client, rh):
    r = client.get("/api/tablero", headers={**rh, "X-Request-ID": "traza-prueba-01"})
    assert r.status_code == 200
    assert r.headers.get("X-Request-ID") == "traza-prueba-01"

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    cuerpo = r_metrics.get_data(as_text=True)
    assert "nomigest_http_requests_total" in cuerpo
    assert "nomigest_http_request_duration_seconds_bucket" in cuerpo
    assert "nomigest_db_up 1" in cuerpo


def test_sanitizar_datos_oculta_secretos():
    entrada = {
        "nombre_usuario": "admin",
        "password": "MiPasswordSecreto",
        "pin": "1234",
        "anidado": {"access_token": "jwt.xxx.yyy", "rol": "Administrador"},
    }
    limpio = sanitizar_datos(entrada)
    assert limpio["password"] == "***"
    assert limpio["pin"] == "***"
    assert limpio["anidado"]["access_token"] == "***"
    assert limpio["nombre_usuario"] == "admin"
    assert limpio["anidado"]["rol"] == "Administrador"


def test_escritura_logs_jsonl_acceso_y_auditoria(tmp_path):
    class ConfigLogsTemp(TestConfig):
        LOG_HABILITADO = True
        LOG_DIR = str(tmp_path)

    app_temp = create_app(ConfigLogsTemp)
    try:
        with app_temp.app_context():
            db.create_all()
            cargar_demo()

            cliente = app_temp.test_client()
            r_login = cliente.post(
                "/api/auth/login",
                json={"nombre_usuario": "admin", "password": "admin12345"},
            )
            assert r_login.status_code == 200
            token = r_login.get_json()["access_token"]
            cliente.get("/api/tablero", headers={"Authorization": f"Bearer {token}"})

            db.session.remove()
            db.drop_all()
    finally:
        cerrar_handlers_observabilidad(app_temp)

    ruta_acceso = os.path.join(tmp_path, "api_acceso.jsonl")
    ruta_auditoria = os.path.join(tmp_path, "api_auditoria.jsonl")
    assert os.path.exists(ruta_acceso)
    assert os.path.exists(ruta_auditoria)

    with open(ruta_acceso, encoding="utf-8") as f:
        lineas_acceso = [json.loads(line) for line in f if line.strip()]
    assert len(lineas_acceso) >= 2
    assert any(l["ruta"] == "/api/tablero" and l["usuario"] == "admin" for l in lineas_acceso)

    with open(ruta_auditoria, encoding="utf-8") as f:
        contenido_auditoria = f.read()
        lineas_aud = [json.loads(line) for line in contenido_auditoria.splitlines() if line.strip()]
    assert any(l["evento"] == "auth.login_exitoso" for l in lineas_aud)
    assert "admin12345" not in contenido_auditoria

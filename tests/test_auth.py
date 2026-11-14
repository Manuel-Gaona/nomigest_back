def test_login_incorrecto(client):
    r = client.post("/api/auth/login", json={"nombre_usuario": "admin", "password": "malo"})
    assert r.status_code == 401
    assert "incorrectos" in r.get_json()["error"]


def test_login_devuelve_privilegios(client):
    r = client.post("/api/auth/login", json={"nombre_usuario": "rh", "password": "rh123456"})
    datos = r.get_json()
    assert "nomina" in datos["usuario"]["privilegios"]
    assert "usuarios" not in datos["usuario"]["privilegios"]


def test_rol_sin_privilegio_recibe_403(client, rh):
    assert client.get("/api/usuarios", headers=rh).status_code == 403


def test_usuario_inactivo_no_inicia_sesion(client, admin):
    r = client.post("/api/usuarios", headers=admin, json={"nombre_usuario": "temporal", "password": "12345678", "rol_id": 2})
    assert r.status_code == 201
    uid = r.get_json()["id"]
    assert client.delete(f"/api/usuarios/{uid}", headers=admin).get_json()["activo"] is False
    r = client.post("/api/auth/login", json={"nombre_usuario": "temporal", "password": "12345678"})
    assert r.status_code == 403


def test_logout_revoca_token(client, admin):
    assert client.post("/api/auth/logout", headers=admin).status_code == 200
    assert client.get("/api/auth/me", headers=admin).status_code == 401


def test_recuperar_password_marca_usuario(client, admin):
    client.post("/api/auth/recuperar", json={"nombre_usuario": "rh"})
    r = client.get("/api/usuarios?solicita_restablecer=1", headers=admin)
    assert [u["nombre_usuario"] for u in r.get_json()["items"]] == ["rh"]


def test_rol_guarda_privilegios(client, admin):
    r = client.post("/api/roles", headers=admin, json={"nombre": "Auditor", "privilegios": ["nomina", "recibos"]})
    assert r.status_code == 201
    assert set(r.get_json()["privilegios"]) == {"nomina", "recibos"}
    admin_rol = client.get("/api/roles", headers=admin).get_json()["items"][0]
    r = client.put(f"/api/roles/{admin_rol['id']}", headers=admin, json={"privilegios": []})
    assert r.status_code == 409

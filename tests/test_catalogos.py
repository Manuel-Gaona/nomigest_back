def test_alta_empleado_valida_campos(client, rh):
    r = client.post("/api/empleados", headers=rh, json={"nombre": "Sin datos"})
    assert r.status_code == 422
    assert "numero_empleado" in r.get_json()["errores"]


def test_crud_empleado_y_baja_logica(client, rh):
    nuevo = {
        "numero_empleado": "E100", "nombre": "Pedro", "apellido_paterno": "Ramírez",
        "departamento_id": 1, "horario_id": 1, "fecha_ingreso": "2024-01-15",
        "periodicidad_pago": "quincenal", "salario_diario": 500,
    }
    r = client.post("/api/empleados", headers=rh, json=nuevo)
    assert r.status_code == 201, r.get_json()
    eid = r.get_json()["id"]

    r = client.put(f"/api/empleados/{eid}", headers=rh, json={"puesto": "Supervisor", "id": 999})
    assert r.get_json()["id"] == eid and r.get_json()["puesto"] == "Supervisor"

    client.delete(f"/api/empleados/{eid}", headers=rh)
    activos = client.get("/api/empleados?q=Pedro", headers=rh).get_json()["items"]
    todos = client.get("/api/empleados?q=Pedro&inactivos=1", headers=rh).get_json()["items"]
    assert activos == [] and len(todos) == 1


def test_no_elimina_departamento_con_empleados(client, rh):
    assert client.delete("/api/departamentos/1", headers=rh).status_code == 409


def test_generar_periodos_mensuales(client, rh):
    r = client.post("/api/periodos/generar", headers=rh, json={"tipo_periodo": "mensual", "ejercicio": 2030})
    assert r.get_json()["creados"] == 12
    r = client.get("/api/periodos?tipo_periodo=mensual&ejercicio=2030", headers=rh)
    assert r.get_json()["total"] == 12


def test_periodo_no_se_traslapa(client, rh):
    r = client.post("/api/periodos", headers=rh, json={
        "tipo_periodo": "quincenal", "fecha_inicial": "2026-01-05", "fecha_final": "2026-01-10"})
    assert r.status_code == 422

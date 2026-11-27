from datetime import date

from app.models import Periodo


def _periodo_actual(tipo="quincenal"):
    hoy = date.today()
    return Periodo.query.filter(
        Periodo.tipo_periodo == tipo, Periodo.fecha_inicial <= hoy, Periodo.fecha_final >= hoy
    ).first()


def test_incidencia_falta_descuenta_dias_pagados(client, rh):
    periodo = _periodo_actual()
    # Incapacidad sin folio ni tipo debe fallar con 422
    r_bad = client.post(
        "/api/incidencias",
        headers=rh,
        json={
            "empleado_id": 1,
            "tipo": "incapacidad",
            "fecha_inicial": periodo.fecha_inicial.isoformat(),
            "dias": 2,
            "justificada": False,
        },
    )
    assert r_bad.status_code == 422
    assert "folio" in r_bad.get_json()["errores"]

    # Alta de falta injustificada de 2 días dentro del periodo vigente
    r_ok = client.post(
        "/api/incidencias",
        headers=rh,
        json={
            "empleado_id": 1,
            "tipo": "falta",
            "fecha_inicial": periodo.fecha_inicial.isoformat(),
            "dias": 2,
            "justificada": False,
            "observaciones": "Falta injustificada de prueba",
        },
    )
    assert r_ok.status_code == 201, r_ok.get_json()

    # No permite traslape en las mismas fechas (409)
    r_dup = client.post(
        "/api/incidencias",
        headers=rh,
        json={
            "empleado_id": 1,
            "tipo": "falta",
            "fecha_inicial": periodo.fecha_inicial.isoformat(),
            "dias": 1,
            "justificada": False,
        },
    )
    assert r_dup.status_code == 409

    # Verificar que reduce los días pagados al calcular la nómina de E001
    r_nom = client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id, "empleado_ids": [1]})
    assert r_nom.status_code == 200
    recibo_id = r_nom.get_json()["vista"]["empleados"][0]["recibo"]["id"]
    recibo = client.get(f"/api/recibos/{recibo_id}", headers=rh).get_json()
    assert recibo["faltas"] == 2
    assert recibo["dias_pagados"] < recibo["dias_periodo"]


def test_configuracion_fiscal_y_parametros(client, admin):
    r_get = client.get("/api/configuracion", headers=admin)
    assert r_get.status_code == 200
    r_put = client.put("/api/configuracion", headers=admin, json={"dias_aguinaldo": 20})
    assert r_put.status_code == 200
    assert r_put.get_json()["dias_aguinaldo"] == 20

    r_params = client.get("/api/configuracion/parametros", headers=admin)
    assert r_params.status_code == 200 and r_params.get_json()["total"] >= 1

    r_tarifa = client.get("/api/configuracion/tarifa-isr", headers=admin)
    assert r_tarifa.status_code == 200 and len(r_tarifa.get_json()["renglones"]) > 0


def test_tablero_y_opciones_por_rol(client, admin, rh, empleado):
    assert client.get("/api/opciones", headers=admin).status_code == 200

    t_admin = client.get("/api/tablero", headers=admin)
    assert t_admin.status_code == 200
    assert t_admin.get_json()["empleados_activos"] == 4

    t_rh = client.get("/api/tablero", headers=rh)
    assert t_rh.status_code == 200
    assert "empleados_activos" in t_rh.get_json()

    t_emp = client.get("/api/tablero", headers=empleado)
    assert t_emp.status_code == 200
    assert "recibos_por_firmar" in t_emp.get_json()


def test_nomina_aguinaldo(client, rh):
    periodo = _periodo_actual()
    r = client.post(
        "/api/nomina/calcular",
        headers=rh,
        json={"periodo_id": periodo.id, "tipo": "aguinaldo"},
    )
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["vista"]["tipo"] == "aguinaldo"
    assert r.get_json()["resumen"]["calculados"] >= 1

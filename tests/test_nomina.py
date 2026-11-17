from datetime import date

from app.models import Periodo
from app.services.fiscal import calcular_isr


def _periodo_actual(tipo="quincenal"):
    hoy = date.today()
    return Periodo.query.filter(
        Periodo.tipo_periodo == tipo, Periodo.fecha_inicial <= hoy, Periodo.fecha_final >= hoy
    ).first()


def test_isr_tarifa_mensual(app):
    # Base 10,000 mensual: 371.83 + (10000 - 6332.06) * 10.88% = 770.90
    assert str(calcular_isr(10000, 30.4, 2026)) == "770.90"


def test_calcular_publicar_y_firmar(client, rh, empleado):
    periodo = _periodo_actual()
    r = client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id})
    assert r.status_code == 200, r.get_json()
    vista = r.get_json()["vista"]
    assert r.get_json()["resumen"]["calculados"] == 3  # empleados quincenales
    fila = next(f for f in vista["empleados"] if f["numero_empleado"] == "E001")
    recibo = fila["recibo"]
    assert recibo["neto"] == round(recibo["total_percepciones"] - recibo["total_deducciones"], 2)

    # Sin publicar el empleado no ve el recibo
    assert client.get("/api/portal/recibos", headers=empleado).get_json()["total"] == 0
    client.post("/api/nomina/publicar", headers=rh, json={"periodo_id": periodo.id})
    mis = client.get("/api/portal/recibos", headers=empleado).get_json()["items"]
    assert len(mis) == 1

    rid = mis[0]["id"]
    assert client.post(f"/api/portal/recibos/{rid}/firmar", headers=empleado, json={"pin": "0000"}).status_code == 422
    r = client.post(f"/api/portal/recibos/{rid}/firmar", headers=empleado, json={"pin": "1234"})
    assert r.get_json()["estado"] == "firmado"

    # Un recibo firmado no se modifica ni se recalcula
    assert client.post(f"/api/recibos/{rid}/recalcular", headers=rh).status_code == 409
    r = client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id})
    assert r.get_json()["resumen"]["omitidos"][0]["motivo"] == "Recibo firmado"
    assert client.get(f"/api/recibos/{rid}/verificar-firma", headers=rh).get_json()["integro"] is True


def test_editar_linea_y_recalcular_impuestos(client, rh):
    periodo = _periodo_actual()
    vista = client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id}).get_json()["vista"]
    rid = vista["empleados"][0]["recibo"]["id"]
    recibo = client.post(f"/api/recibos/{rid}/detalles", headers=rh,
                         json={"concepto_id": 6, "importe": 1000}).get_json()
    isr_antes = next(d["importe"] for d in recibo["deducciones"] if d["codigo"] == "ISR")
    recibo = client.post(f"/api/recibos/{rid}/recalcular-impuestos", headers=rh).get_json()
    isr_despues = next(d["importe"] for d in recibo["deducciones"] if d["codigo"] == "ISR")
    assert recibo["editado"] is True and isr_despues > isr_antes


def test_sueldo_bruto_capturado(client, rh):
    periodo = _periodo_actual()
    eid = client.get("/api/empleados?q=E003", headers=rh).get_json()["items"][0]["id"]
    r = client.post("/api/nomina/calcular", headers=rh,
                    json={"periodo_id": periodo.id, "empleado_ids": [eid], "sueldo_bruto": 12450})
    fila = next(f for f in r.get_json()["vista"]["empleados"] if f["empleado_id"] == eid)
    recibo = client.get(f"/api/recibos/{fila['recibo']['id']}", headers=rh).get_json()
    assert next(p["importe"] for p in recibo["percepciones"] if p["codigo"] == "SUELDO") == 12450


def test_cerrar_bloquea_edicion(client, rh):
    periodo = _periodo_actual()
    client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id})
    assert client.post("/api/nomina/cerrar", headers=rh, json={"periodo_id": periodo.id}).status_code == 200
    assert client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id}).status_code == 409
    assert client.post("/api/nomina/reabrir", headers=rh, json={"periodo_id": periodo.id}).status_code == 200


def test_aclaracion_bloquea_firma_hasta_respuesta(client, rh, empleado):
    periodo = _periodo_actual()
    client.post("/api/nomina/calcular", headers=rh, json={"periodo_id": periodo.id})
    client.post("/api/nomina/publicar", headers=rh, json={"periodo_id": periodo.id})
    rid = client.get("/api/portal/recibos", headers=empleado).get_json()["items"][0]["id"]
    r = client.post(f"/api/portal/recibos/{rid}/aclaraciones", headers=empleado,
                    json={"mensaje": "No veo mi bono de asistencia."})
    assert r.status_code == 201
    assert client.post(f"/api/portal/recibos/{rid}/firmar", headers=empleado, json={"pin": "1234"}).status_code == 409
    aid = client.get("/api/aclaraciones?estado=pendiente", headers=rh).get_json()["items"][0]["id"]
    client.post(f"/api/aclaraciones/{aid}/responder", headers=rh, json={"respuesta": "Ya está incluido."})
    assert client.post(f"/api/portal/recibos/{rid}/firmar", headers=empleado, json={"pin": "1234"}).status_code == 200


def test_simulador_isr(client, rh):
    r = client.post("/api/nomina/simular", headers=rh, json={"sueldo_bruto": 12450, "tipo_periodo": "quincenal"})
    datos = r.get_json()
    assert datos["sueldo_neto"] == round(datos["sueldo_bruto"] - datos["total_deducciones"], 2)

from datetime import date, timedelta

from app.models import Periodo


def _periodo_id():
    hoy = date.today()
    return Periodo.query.filter(
        Periodo.tipo_periodo == "quincenal", Periodo.fecha_inicial <= hoy, Periodo.fecha_final >= hoy
    ).first().id


def test_percepcion_monto_mayor_a_cero(client, rh):
    r = client.post("/api/movimientos", headers=rh, json={
        "empleado_id": 1, "concepto_id": 6, "periodo_id": _periodo_id(), "monto": 0})
    assert r.status_code == 422 and "monto" in r.get_json()["errores"]


def test_percepcion_requiere_periodo_si_no_es_recurrente(client, rh):
    r = client.post("/api/movimientos", headers=rh, json={"empleado_id": 1, "concepto_id": 6, "monto": 100})
    assert r.status_code == 422 and "periodo_id" in r.get_json()["errores"]


def test_deduccion_respeta_art110(client, rh):
    # Laura gana 650 diarios; fracción I permite 30% del excedente del salario mínimo
    prestamo = {"empleado_id": 1, "concepto_id": 13, "periodo_id": _periodo_id(), "monto": 50000}
    r = client.post("/api/movimientos", headers=rh, json=prestamo)
    assert r.status_code == 422 and "art. 110" in r.get_json()["error"]
    prestamo["monto"] = 200
    assert client.post("/api/movimientos", headers=rh, json=prestamo).status_code == 201


def test_infonavit_tope_20_por_ciento(client, rh):
    credito = {"empleado_id": 1, "numero_credito": "1234567890", "tipo_descuento": "cuota_fija",
               "valor_descuento": 9000, "fecha_inicio": "2025-01-01"}
    assert client.post("/api/infonavit", headers=rh, json=credito).status_code == 422
    credito["valor_descuento"] = 1500
    r = client.post("/api/infonavit", headers=rh, json=credito)
    assert r.status_code == 201 and r.get_json()["descuento_periodo"] > 0


def test_solicitud_vacaciones_y_aprobacion(client, rh, empleado):
    inicio = date.today() + timedelta(days=30)
    r = client.post("/api/portal/solicitudes", headers=empleado, json={
        "tipo": "vacaciones", "fecha_inicial": inicio.isoformat(),
        "fecha_final": (inicio + timedelta(days=2)).isoformat(), "motivo": "Viaje"})
    assert r.status_code == 201 and r.get_json()["estado"] == "pendiente"
    sid = r.get_json()["id"]
    r = client.post(f"/api/solicitudes/{sid}/aprobar", headers=rh, json={})
    assert r.get_json()["estado"] == "aprobado"
    assert client.post(f"/api/solicitudes/{sid}/rechazar", headers=rh, json={}).status_code == 409


def test_vacaciones_no_exceden_saldo(client, rh):
    inicio = date.today() + timedelta(days=60)
    r = client.post("/api/solicitudes", headers=rh, json={
        "empleado_id": 1, "tipo": "vacaciones", "fecha_inicial": inicio.isoformat(),
        "fecha_final": (inicio + timedelta(days=60)).isoformat()})
    assert r.status_code == 422


def test_horas_extra_solo_requiere_horas(client, rh):
    r = client.post("/api/movimientos", headers=rh, json={
        "empleado_id": 1, "concepto_id": 5, "periodo_id": _periodo_id()})
    assert r.status_code == 422 and "cantidad" in r.get_json()["errores"]
    r = client.post("/api/movimientos", headers=rh, json={
        "empleado_id": 1, "concepto_id": 5, "periodo_id": _periodo_id(), "cantidad": 4})
    assert r.status_code == 201

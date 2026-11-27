"""Endpoints generales: estado del servidor, healthchecks y opciones fijas para formularios."""
import os
import time
import uuid

from flask import Blueprint, current_app

from ..extensions import db
from ..models.catalogos import FRACCIONES_ART110, PERIODICIDADES
from ..models.movimientos import TIPOS_DESCUENTO_INFONAVIT
from ..models.solicitudes import TIPOS_INCAPACIDAD, TIPOS_INCIDENCIA, TIPOS_SOLICITUD
from ..utils.auth import requiere
from ..utils.observabilidad import actualizar_estado_bd, ahora_iso

bp = Blueprint("general", __name__)


def _verificar_readiness():
    """Valida conectividad real con BD y permisos de escritura en logs."""
    inicio = time.perf_counter()
    bd_ok = False
    error_bd = None
    try:
        db.session.execute(db.text("SELECT 1"))
        bd_ok = True
    except Exception as exc:
        error_bd = str(exc)

    latencia_bd_ms = round((time.perf_counter() - inicio) * 1000.0, 2)
    actualizar_estado_bd(bd_ok)

    logs_ok = True
    error_logs = None
    if current_app.config.get("LOG_HABILITADO", True):
        log_dir = current_app.config["LOG_DIR"]
        try:
            os.makedirs(log_dir, exist_ok=True)
            prueba = os.path.join(log_dir, f".healthcheck_{uuid.uuid4().hex}")
            with open(prueba, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(prueba)
        except OSError as exc:
            logs_ok = False
            error_logs = str(exc)

    listo = bd_ok and logs_ok
    cuerpo = {
        "estado": "ok" if listo else "degradado",
        "servicio": "NomiGest API",
        "bd_ok": bd_ok,
        "logs_ok": logs_ok,
        "latencia_bd_ms": latencia_bd_ms,
        "timestamp": ahora_iso(),
    }
    if error_bd:
        cuerpo["error_bd"] = error_bd
    if error_logs:
        cuerpo["error_logs"] = error_logs
    return cuerpo, (200 if listo else 503)


def _opciones(valores):
    if isinstance(valores, dict):
        return [{"valor": k, "nombre": v} for k, v in valores.items()]
    return [{"valor": v, "nombre": v.replace("_", " ").capitalize()} for v in valores]


@bp.get("/salud")
def salud():
    return _verificar_readiness()


@bp.get("/salud/vivo")
def salud_vivo():
    return {"estado": "ok", "servicio": "NomiGest API", "timestamp": ahora_iso()}, 200


@bp.get("/salud/listo")
def salud_listo():
    return _verificar_readiness()


@bp.get("/opciones")
@requiere()
def opciones():
    """Listas de valores fijos que usa la app en sus formularios."""
    return {
        "periodicidades": _opciones(PERIODICIDADES),
        "tipos_calculo": _opciones(
            {"importe": "Importe fijo", "porcentaje": "Porcentaje", "horas_extra": "Horas extra (dobles)"}
        ),
        "tipos_concepto": _opciones({"percepcion": "Percepción", "deduccion": "Deducción"}),
        "fracciones_art110": _opciones({k: f"{k} · {v}" for k, v in FRACCIONES_ART110.items()}),
        "tipos_descuento_infonavit": _opciones(TIPOS_DESCUENTO_INFONAVIT),
        "tipos_solicitud": _opciones(TIPOS_SOLICITUD),
        "tipos_incidencia": _opciones(TIPOS_INCIDENCIA),
        "tipos_incapacidad": _opciones(TIPOS_INCAPACIDAD),
        "zonas_salario": _opciones({"general": "General", "frontera": "Zona libre de la frontera norte"}),
        "tipos_nomina": _opciones({"ordinaria": "Ordinaria", "aguinaldo": "Aguinaldo"}),
    }

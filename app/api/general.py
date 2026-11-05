"""Endpoints generales: estado del servidor y opciones fijas para formularios."""
from flask import Blueprint

from ..models.catalogos import FRACCIONES_ART110, PERIODICIDADES
from ..models.movimientos import TIPOS_DESCUENTO_INFONAVIT
from ..models.solicitudes import TIPOS_INCAPACIDAD, TIPOS_INCIDENCIA, TIPOS_SOLICITUD
from ..utils.auth import requiere

bp = Blueprint("general", __name__)


def _opciones(valores):
    if isinstance(valores, dict):
        return [{"valor": k, "nombre": v} for k, v in valores.items()]
    return [{"valor": v, "nombre": v.replace("_", " ").capitalize()} for v in valores]


@bp.get("/salud")
def salud():
    return {"estado": "ok", "servicio": "NomiGest API"}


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

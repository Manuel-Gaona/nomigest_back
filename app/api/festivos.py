"""Días festivos (descanso obligatorio): no cuentan como días hábiles de vacaciones."""
from datetime import date

from flask import Blueprint, request

from ..extensions import db
from ..models import DiaFestivo
from ..services.periodos import cargar_festivos
from ..utils.auth import requiere
from ..utils.consultas import lista, obtener_o_404
from ..utils.validacion import Validador

bp = Blueprint("festivos", __name__)


def _validar(crear, festivo=None):
    v = Validador(crear=crear)
    v.fecha("fecha")
    v.texto("descripcion", max_len=120)
    datos = v.validar()
    if datos.get("fecha"):
        repetido = DiaFestivo.query.filter_by(fecha=datos["fecha"])
        if festivo is not None:
            repetido = repetido.filter(DiaFestivo.id != festivo.id)
        if repetido.first():
            v.error("fecha", "Ya existe un día festivo en esa fecha.")
    return v.validar()


@bp.get("")
@requiere("catalogos", "vacaciones")
def listar():
    ejercicio = request.args.get("ejercicio", date.today().year, type=int)
    consulta = DiaFestivo.query.filter(
        DiaFestivo.fecha >= date(ejercicio, 1, 1), DiaFestivo.fecha <= date(ejercicio, 12, 31)
    )
    return lista(consulta.order_by(DiaFestivo.fecha))


@bp.post("")
@requiere("catalogos")
def crear():
    festivo = DiaFestivo(**_validar(crear=True))
    db.session.add(festivo)
    db.session.commit()
    return festivo.to_dict(), 201



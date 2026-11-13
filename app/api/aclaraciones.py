"""Aclaraciones de recibos (RDF0802): dudas de los empleados que atiende RH."""
from datetime import datetime, timezone

from flask import Blueprint, request

from ..extensions import db
from ..models import Aclaracion
from ..utils.auth import requiere, usuario_actual
from ..utils.consultas import lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("aclaraciones", __name__)


@bp.get("")
@requiere("recibos")
def listar():
    """?estado=pendiente|atendida"""
    consulta = Aclaracion.query
    if request.args.get("estado") in ("pendiente", "atendida"):
        consulta = consulta.filter(Aclaracion.estado == request.args["estado"])
    return lista(consulta.order_by(Aclaracion.estado.desc(), Aclaracion.creado_en.desc()))


@bp.get("/<int:id_>")
@requiere("recibos")
def detalle(id_):
    return obtener_o_404(Aclaracion, id_).to_dict()


@bp.post("/<int:id_>/responder")
@requiere("recibos")
def responder(id_):
    aclaracion = obtener_o_404(Aclaracion, id_)
    if aclaracion.estado != "pendiente":
        raise ErrorApi("La aclaración ya fue atendida.", 409)
    v = Validador()
    v.texto("respuesta", max_len=2000)
    aclaracion.respuesta = v.validar()["respuesta"]
    aclaracion.estado = "atendida"
    aclaracion.atendida_por_id = usuario_actual().id
    aclaracion.atendida_en = datetime.now(timezone.utc)
    db.session.commit()
    return aclaracion.to_dict()

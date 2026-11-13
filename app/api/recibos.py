"""Recibos de nómina: detalle, edición de líneas, recálculo y publicación."""
from datetime import datetime, timezone

from flask import Blueprint, request

from ..extensions import db
from ..models import Concepto, DetalleRecibo, Nomina, Periodo, Recibo
from ..services import nomina as servicio
from ..utils.auth import requiere
from ..utils.consultas import lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import cuerpo_json

bp = Blueprint("recibos", __name__)


def _recibo(id_):
    return obtener_o_404(Recibo, id_, "Recibo no encontrado.")


def _linea(recibo, detalle_id):
    linea = db.session.get(DetalleRecibo, detalle_id)
    if linea is None or linea.recibo_id != recibo.id:
        raise ErrorApi("Línea no encontrada.", 404)
    return linea


@bp.get("")
@requiere("nomina", "recibos")
def listar():
    """?empleado_id=&estado=&periodo_id="""
    consulta = Recibo.query.join(Nomina).join(Periodo)
    if request.args.get("empleado_id", type=int):
        consulta = consulta.filter(Recibo.empleado_id == request.args.get("empleado_id", type=int))
    if request.args.get("periodo_id", type=int):
        consulta = consulta.filter(Nomina.periodo_id == request.args.get("periodo_id", type=int))
    if request.args.get("estado"):
        consulta = consulta.filter(Recibo.estado == request.args["estado"])
    return lista(consulta.order_by(Periodo.fecha_inicial.desc()), lambda r: r.resumen())


@bp.get("/<int:id_>")
@requiere("nomina", "recibos")
def detalle(id_):
    return _recibo(id_).to_dict()


@bp.delete("/<int:id_>")
@requiere("nomina")
def quitar(id_):
    """Quita al empleado de la nómina."""
    servicio.quitar_recibo(_recibo(id_))
    db.session.commit()
    return {"mensaje": "Empleado quitado de la nómina."}


@bp.post("/<int:id_>/detalles")
@requiere("nomina")
def agregar_linea(id_):
    """{"concepto_id", "cantidad", "gravado", "exento"} o {"concepto_id", "importe"}"""
    recibo = _recibo(id_)
    datos = cuerpo_json()
    try:
        concepto = db.session.get(Concepto, int(datos.get("concepto_id")))
    except (TypeError, ValueError):
        concepto = None
    if concepto is None or not concepto.activo:
        raise ErrorApi("Selecciona un concepto válido.", 422, {"concepto_id": "Concepto inválido."})
    if concepto.codigo in servicio.CODIGOS_IMPUESTOS:
        raise ErrorApi("El ISR y el IMSS se agregan con 'Recalcular ISR/IMSS'.", 422)
    servicio.agregar_linea(recibo, concepto, datos)
    db.session.commit()
    return recibo.to_dict(), 201


@bp.put("/<int:id_>/detalles/<int:detalle_id>")
@requiere("nomina")
def editar_linea(id_, detalle_id):
    recibo = _recibo(id_)
    servicio.actualizar_linea(_linea(recibo, detalle_id), cuerpo_json())
    db.session.commit()
    return recibo.to_dict()


@bp.delete("/<int:id_>/detalles/<int:detalle_id>")
@requiere("nomina")
def eliminar_linea(id_, detalle_id):
    recibo = _recibo(id_)
    servicio.eliminar_linea(_linea(recibo, detalle_id))
    db.session.commit()
    return recibo.to_dict()


@bp.post("/<int:id_>/recalcular-impuestos")
@requiere("nomina")
def recalcular_impuestos(id_):
    recibo = servicio.recalcular_impuestos(_recibo(id_))
    db.session.commit()
    return recibo.to_dict()


@bp.post("/<int:id_>/recalcular")
@requiere("nomina")
def recalcular(id_):
    """Descarta las ediciones manuales y recalcula desde cero."""
    recibo = servicio.recalcular_recibo(_recibo(id_))
    db.session.commit()
    if recibo is None:
        raise ErrorApi("El empleado ya no tiene días en el periodo; se quitó de la nómina.", 409)
    return recibo.to_dict()


@bp.post("/<int:id_>/publicar")
@requiere("nomina", "recibos")
def publicar(id_):
    recibo = _recibo(id_)
    if recibo.estado != "calculado":
        raise ErrorApi("El recibo ya fue publicado.", 409)
    recibo.estado = "publicado"
    recibo.publicado_en = datetime.now(timezone.utc)
    db.session.commit()
    return recibo.to_dict()


@bp.get("/<int:id_>/verificar-firma")
@requiere("nomina", "recibos")
def verificar_firma(id_):
    """Comprueba que el contenido del recibo no cambió después de firmarse."""
    recibo = _recibo(id_)
    if recibo.estado != "firmado":
        return {"firmado": False}
    return {
        "firmado": True,
        "firmado_en": recibo.firmado_en.isoformat(),
        "integro": servicio.huella_recibo(recibo) == recibo.firma_hash,
    }

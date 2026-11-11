"""Créditos Infonavit (RDF0603): el descuento se aplica en cada nómina del empleado."""
from flask import Blueprint, request

from ..extensions import db
from ..models import CreditoInfonavit, Empleado
from ..models.movimientos import TIPOS_DESCUENTO_INFONAVIT
from ..services.art110 import importe_infonavit, validar_descuento
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, lista, obtener_o_404
from ..utils.validacion import Validador

bp = Blueprint("infonavit", __name__)


def _validar(crear):
    v = Validador(crear=crear)
    v.referencia("empleado_id", Empleado)
    numero = v.texto("numero_credito", max_len=20)
    v.opcion("tipo_descuento", list(TIPOS_DESCUENTO_INFONAVIT))
    v.decimal("valor_descuento", mayor_que=0)
    v.fecha("fecha_inicio")
    if numero and not numero.isdigit():
        v.error("numero_credito", "El número de crédito solo admite dígitos.")
    datos = v.validar()
    if datos.get("tipo_descuento") == "porcentaje" and datos.get("valor_descuento", 0) > 100:
        v.error("valor_descuento", "El porcentaje no puede ser mayor a 100.")
    return v.validar()


def _con_estimado(credito):
    datos = credito.to_dict()
    datos["descuento_periodo"] = float(
        importe_infonavit(credito.empleado, credito.tipo_descuento, credito.valor_descuento)
    )
    return datos


def _validar_tope(credito):
    importe = importe_infonavit(credito.empleado, credito.tipo_descuento, credito.valor_descuento)
    validar_descuento(credito.empleado, "III", importe, excluir_credito=credito.id)


@bp.get("")
@requiere("deducciones")
def listar():
    consulta = filtrar_activos(CreditoInfonavit.query, CreditoInfonavit)
    if request.args.get("empleado_id", type=int):
        consulta = consulta.filter(CreditoInfonavit.empleado_id == request.args.get("empleado_id", type=int))
    return lista(consulta.order_by(CreditoInfonavit.creado_en.desc()), _con_estimado)


@bp.post("")
@requiere("deducciones")
def crear():
    credito = CreditoInfonavit(activo=True, **_validar(crear=True))
    credito.empleado = db.session.get(Empleado, credito.empleado_id)
    _validar_tope(credito)
    db.session.add(credito)
    db.session.commit()
    return _con_estimado(credito), 201


@bp.get("/<int:id_>")
@requiere("deducciones")
def detalle(id_):
    return _con_estimado(obtener_o_404(CreditoInfonavit, id_))


@bp.put("/<int:id_>")
@requiere("deducciones")
def modificar(id_):
    credito = obtener_o_404(CreditoInfonavit, id_)
    for campo, valor in _validar(crear=False).items():
        setattr(credito, campo, valor)
    credito.empleado = db.session.get(Empleado, credito.empleado_id)
    _validar_tope(credito)
    db.session.commit()
    return _con_estimado(credito)


@bp.delete("/<int:id_>")
@requiere("deducciones")
def eliminar(id_):
    """Suspende el descuento (por ejemplo, al liquidarse el crédito)."""
    credito = obtener_o_404(CreditoInfonavit, id_)
    credito.activo = False
    db.session.commit()
    return _con_estimado(credito)

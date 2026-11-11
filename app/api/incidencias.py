"""Faltas e incapacidades: reducen los días pagados y cotizados de la nómina."""
from datetime import timedelta

from flask import Blueprint, request

from ..extensions import db
from ..models import Empleado, Incidencia
from ..models.solicitudes import TIPOS_INCAPACIDAD, TIPOS_INCIDENCIA
from ..utils.auth import requiere
from ..utils.consultas import filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("incidencias", __name__)


def _validar(crear, incidencia=None):
    v = Validador(crear=crear)
    v.referencia("empleado_id", Empleado)
    v.opcion("tipo", list(TIPOS_INCIDENCIA))
    v.fecha("fecha_inicial")
    v.entero("dias", minimo=1, maximo=365)
    v.booleano("justificada")
    v.texto("folio", requerido=False, max_len=20)
    v.opcion("tipo_incapacidad", list(TIPOS_INCAPACIDAD), requerido=False)
    v.texto("observaciones", requerido=False, max_len=250)
    datos = v.validar()
    tipo = datos.get("tipo", incidencia.tipo if incidencia else None)
    if tipo == "incapacidad":
        if not datos.get("folio", incidencia.folio if incidencia else None):
            v.error("folio", "Captura el folio de la incapacidad del IMSS.")
        if not datos.get("tipo_incapacidad", incidencia.tipo_incapacidad if incidencia else None):
            v.error("tipo_incapacidad", "Selecciona el tipo de incapacidad.")
    return v.validar()


def _aplicar(incidencia, datos):
    for campo, valor in datos.items():
        setattr(incidencia, campo, valor)
    incidencia.fecha_final = incidencia.fecha_inicial + timedelta(days=incidencia.dias - 1)
    if incidencia.tipo == "falta":
        incidencia.folio = incidencia.tipo_incapacidad = None
    else:
        incidencia.justificada = False
    traslape = Incidencia.query.filter(
        Incidencia.empleado_id == incidencia.empleado_id,
        Incidencia.fecha_inicial <= incidencia.fecha_final,
        Incidencia.fecha_final >= incidencia.fecha_inicial,
    )
    if incidencia.id:
        traslape = traslape.filter(Incidencia.id != incidencia.id)
    if traslape.first():
        raise ErrorApi("El empleado ya tiene una falta o incapacidad en esas fechas.", 409)


@bp.get("")
@requiere("incidencias")
def listar():
    consulta = Incidencia.query.join(Empleado)
    if request.args.get("tipo") in TIPOS_INCIDENCIA:
        consulta = consulta.filter(Incidencia.tipo == request.args["tipo"])
    if request.args.get("empleado_id", type=int):
        consulta = consulta.filter(Incidencia.empleado_id == request.args.get("empleado_id", type=int))
    consulta = filtrar_texto(consulta, [Empleado.nombre, Empleado.apellido_paterno, Incidencia.folio])
    return lista(consulta.order_by(Incidencia.fecha_inicial.desc()))


@bp.post("")
@requiere("incidencias")
def crear():
    incidencia = Incidencia(justificada=False)
    _aplicar(incidencia, _validar(crear=True))
    db.session.add(incidencia)
    db.session.commit()
    return incidencia.to_dict(), 201


@bp.get("/<int:id_>")
@requiere("incidencias")
def detalle(id_):
    return obtener_o_404(Incidencia, id_).to_dict()


@bp.put("/<int:id_>")
@requiere("incidencias")
def modificar(id_):
    incidencia = obtener_o_404(Incidencia, id_)
    _aplicar(incidencia, _validar(crear=False, incidencia=incidencia))
    db.session.commit()
    return incidencia.to_dict()


@bp.delete("/<int:id_>")
@requiere("incidencias")
def eliminar(id_):
    db.session.delete(obtener_o_404(Incidencia, id_))
    db.session.commit()
    return {"mensaje": "Registro eliminado."}

"""Vacaciones y permisos (RF09): registro, consulta y aprobación por RH."""
from flask import Blueprint, request

from ..extensions import db
from ..models import Empleado, Solicitud
from ..models.solicitudes import ESTADOS_SOLICITUD, TIPOS_SOLICITUD
from ..services.solicitudes import preparar_solicitud, resolver
from ..utils.auth import requiere, usuario_actual
from ..utils.consultas import filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("solicitudes", __name__)


def validar_datos(crear=True, con_empleado=True):
    v = Validador(crear=crear)
    if con_empleado:
        v.referencia("empleado_id", Empleado)
    v.opcion("tipo", list(TIPOS_SOLICITUD))
    v.fecha("fecha_inicial")
    v.fecha("fecha_final")
    v.texto("motivo", requerido=False, max_len=250)
    return v.validar()


@bp.get("")
@requiere("vacaciones")
def listar():
    consulta = Solicitud.query.join(Empleado)
    estado = request.args.get("estado")
    if estado in ESTADOS_SOLICITUD:
        consulta = consulta.filter(Solicitud.estado == estado)
    if request.args.get("tipo") in TIPOS_SOLICITUD:
        consulta = consulta.filter(Solicitud.tipo == request.args["tipo"])
    if request.args.get("empleado_id", type=int):
        consulta = consulta.filter(Solicitud.empleado_id == request.args.get("empleado_id", type=int))
    consulta = filtrar_texto(consulta, [Empleado.nombre, Empleado.apellido_paterno, Solicitud.motivo])
    return lista(consulta.order_by(Solicitud.creado_en.desc()))


@bp.post("")
@requiere("vacaciones")
def crear():
    datos = validar_datos()
    solicitud = Solicitud(estado="pendiente", **datos)
    solicitud.empleado = db.session.get(Empleado, datos["empleado_id"])
    preparar_solicitud(solicitud)
    db.session.add(solicitud)
    db.session.commit()
    return solicitud.to_dict(), 201


@bp.get("/<int:id_>")
@requiere("vacaciones")
def detalle(id_):
    return obtener_o_404(Solicitud, id_).to_dict()


@bp.post("/<int:id_>/aprobar")
@requiere("vacaciones")
def aprobar(id_):
    return _resolver(id_, "aprobado")


@bp.post("/<int:id_>/rechazar")
@requiere("vacaciones")
def rechazar(id_):
    return _resolver(id_, "rechazado")


def _resolver(id_, estado):
    v = Validador()
    v.texto("comentario", requerido=False, max_len=250)
    comentario = v.validar().get("comentario")
    solicitud = resolver(obtener_o_404(Solicitud, id_), estado, usuario_actual(), comentario)
    db.session.commit()
    return solicitud.to_dict()


@bp.delete("/<int:id_>")
@requiere("vacaciones")
def eliminar(id_):
    solicitud = obtener_o_404(Solicitud, id_)
    if solicitud.estado != "pendiente":
        raise ErrorApi("Solo se pueden cancelar solicitudes pendientes.", 409)
    db.session.delete(solicitud)
    db.session.commit()
    return {"mensaje": "Solicitud cancelada."}

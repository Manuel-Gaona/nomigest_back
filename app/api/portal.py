"""Portal del empleado (RF08 y parte de RF09): sus recibos, firma con PIN,
aclaraciones y solicitudes de vacaciones/permisos."""
import re

from flask import Blueprint

from ..extensions import db
from ..models import Aclaracion, Nomina, Periodo, Recibo, Solicitud
from ..services.nomina import firmar_recibo
from ..services.solicitudes import preparar_solicitud
from ..services.vacaciones import saldo_vacaciones
from ..utils.auth import empleado_actual, requiere
from ..utils.consultas import lista
from ..utils.errores import ErrorApi
from ..utils.observabilidad import registrar_auditoria
from ..utils.validacion import Validador
from .solicitudes import validar_datos

bp = Blueprint("portal", __name__)

PIN = re.compile(r"^\d{4}$")


def _mi_recibo(id_):
    """Recibo propio y ya publicado (los calculados aún no los ve el empleado)."""
    recibo = db.session.get(Recibo, id_)
    if recibo is None or recibo.empleado_id != empleado_actual().id or recibo.estado == "calculado":
        raise ErrorApi("Recibo no encontrado.", 404)
    return recibo


@bp.get("/perfil")
@requiere("portal")
def perfil():
    empleado = empleado_actual()
    datos = empleado.to_dict()
    datos["saldo_vacaciones"] = saldo_vacaciones(empleado)
    return datos


@bp.post("/pin")
@requiere("portal")
def cambiar_pin():
    """Crea el PIN de firma o lo cambia (pide el PIN actual si ya existe)."""
    empleado = empleado_actual()
    v = Validador()
    v.texto("pin_actual", requerido=bool(empleado.pin_hash))
    nuevo = v.texto("pin_nuevo")
    if nuevo and not PIN.match(nuevo):
        v.error("pin_nuevo", "El PIN debe tener 4 dígitos.")
    datos = v.validar()
    if empleado.pin_hash and not empleado.check_pin(datos["pin_actual"]):
        registrar_auditoria("portal.cambiar_pin", resultado="error", modulo="portal")
        raise ErrorApi("El PIN actual no es correcto.", 422)
    empleado.set_pin(nuevo)
    db.session.commit()
    registrar_auditoria("portal.cambiar_pin", resultado="ok", detalle={"empleado_id": empleado.id}, modulo="portal")
    return {"mensaje": "PIN guardado."}


@bp.get("/recibos")
@requiere("portal")
def mis_recibos():
    consulta = (
        Recibo.query.join(Nomina)
        .join(Periodo)
        .filter(Recibo.empleado_id == empleado_actual().id, Recibo.estado != "calculado")
        .order_by(Periodo.fecha_inicial.desc())
    )
    return lista(consulta, lambda r: r.resumen())


@bp.get("/recibos/<int:id_>")
@requiere("portal")
def mi_recibo(id_):
    return _mi_recibo(id_).to_dict()


@bp.post("/recibos/<int:id_>/firmar")
@requiere("portal")
def firmar(id_):
    """'De acuerdo' + PIN: registra la firma con fecha y hora (RDF0803, RDF0804)."""
    recibo = _mi_recibo(id_)
    v = Validador()
    v.texto("pin")
    firmar_recibo(recibo, empleado_actual(), v.validar()["pin"])
    db.session.commit()
    registrar_auditoria(
        "portal.firmar_recibo",
        resultado="ok",
        detalle={"recibo_id": recibo.id, "empleado_id": recibo.empleado_id},
        modulo="portal",
    )
    return recibo.to_dict()


@bp.post("/recibos/<int:id_>/aclaraciones")
@requiere("portal")
def tengo_dudas(id_):
    """'Tengo dudas': envía la duda a Recursos Humanos (RDF0802)."""
    recibo = _mi_recibo(id_)
    if recibo.estado == "firmado":
        raise ErrorApi("El recibo ya está firmado.", 409)
    v = Validador()
    v.texto("mensaje", min_len=5, max_len=2000)
    aclaracion = Aclaracion(recibo=recibo, mensaje=v.validar()["mensaje"], estado="pendiente")
    db.session.add(aclaracion)
    db.session.commit()
    return aclaracion.to_dict(), 201


@bp.get("/solicitudes")
@requiere("portal")
def mis_solicitudes():
    consulta = Solicitud.query.filter_by(empleado_id=empleado_actual().id)
    return lista(consulta.order_by(Solicitud.creado_en.desc()))


@bp.post("/solicitudes")
@requiere("portal")
def solicitar():
    empleado = empleado_actual()
    solicitud = Solicitud(estado="pendiente", empleado_id=empleado.id, empleado=empleado,
                          **validar_datos(con_empleado=False))
    preparar_solicitud(solicitud)
    db.session.add(solicitud)
    db.session.commit()
    return solicitud.to_dict(), 201


@bp.delete("/solicitudes/<int:id_>")
@requiere("portal")
def cancelar_solicitud(id_):
    solicitud = db.session.get(Solicitud, id_)
    if solicitud is None or solicitud.empleado_id != empleado_actual().id:
        raise ErrorApi("Solicitud no encontrada.", 404)
    if solicitud.estado != "pendiente":
        raise ErrorApi("Solo se pueden cancelar solicitudes pendientes.", 409)
    db.session.delete(solicitud)
    db.session.commit()
    return {"mensaje": "Solicitud cancelada."}

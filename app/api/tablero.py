"""Tablero de inicio: indicadores según los privilegios del usuario."""
from flask import Blueprint

from ..models import Aclaracion, Empleado, Nomina, Periodo, Recibo, Solicitud, Usuario
from ..utils.auth import requiere, usuario_actual

bp = Blueprint("tablero", __name__)


@bp.get("")
@requiere()
def tablero():
    usuario = usuario_actual()
    datos = {"usuario": usuario.nombre_usuario, "rol": usuario.rol.nombre}

    if usuario.tiene("empleados", "nomina"):
        datos["empleados_activos"] = Empleado.query.filter_by(activo=True).count()
    if usuario.tiene("vacaciones"):
        datos["solicitudes_pendientes"] = Solicitud.query.filter_by(estado="pendiente").count()
    if usuario.tiene("recibos"):
        datos["aclaraciones_pendientes"] = Aclaracion.query.filter_by(estado="pendiente").count()
    if usuario.tiene("usuarios"):
        datos["restablecer_password"] = Usuario.query.filter_by(solicita_restablecer=True, activo=True).count()
    if usuario.tiene("nomina", "recibos"):
        ultima = (
            Nomina.query.join(Periodo)
            .filter(Nomina.num_empleados > 0)
            .order_by(Periodo.fecha_inicial.desc())
            .first()
        )
        datos["ultima_nomina"] = ultima.to_dict() if ultima else None
    if usuario.tiene("portal") and usuario.empleado:
        recibos = Recibo.query.filter(
            Recibo.empleado_id == usuario.empleado.id, Recibo.estado == "publicado"
        ).count()
        datos["recibos_por_firmar"] = recibos
    return datos

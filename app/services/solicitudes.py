"""Reglas de las solicitudes de vacaciones y permisos (RF09)."""
from datetime import datetime, timezone

from ..models import Solicitud
from ..utils.errores import ErrorApi
from .vacaciones import dias_habiles, saldo_vacaciones


def preparar_solicitud(solicitud):
    """Calcula los días hábiles y valida traslapes y saldo de vacaciones."""
    empleado = solicitud.empleado
    if solicitud.fecha_final < solicitud.fecha_inicial:
        raise ErrorApi("La fecha final debe ser igual o posterior a la inicial.", 422)
    solicitud.dias = dias_habiles(empleado, solicitud.fecha_inicial, solicitud.fecha_final)
    if solicitud.dias == 0:
        raise ErrorApi("El rango no incluye días laborables del empleado.", 422)

    traslape = Solicitud.query.filter(
        Solicitud.empleado_id == empleado.id,
        Solicitud.estado.in_(("pendiente", "aprobado")),
        Solicitud.fecha_inicial <= solicitud.fecha_final,
        Solicitud.fecha_final >= solicitud.fecha_inicial,
    )
    if solicitud.id:
        traslape = traslape.filter(Solicitud.id != solicitud.id)
    if traslape.first():
        raise ErrorApi("Ya existe una solicitud pendiente o aprobada en esas fechas.", 409)

    if solicitud.tipo == "vacaciones":
        saldo = saldo_vacaciones(empleado, solicitud.fecha_inicial, excluir_id=solicitud.id)
        if solicitud.dias > saldo["dias_disponibles"]:
            raise ErrorApi(
                f"El empleado solo tiene {saldo['dias_disponibles']} día(s) de vacaciones disponibles "
                f"y la solicitud abarca {solicitud.dias}.",
                422,
            )
    return solicitud


def resolver(solicitud, estado, usuario, comentario=None):
    if solicitud.estado != "pendiente":
        raise ErrorApi("Solo se pueden resolver solicitudes pendientes.", 409)
    if estado == "aprobado":
        preparar_solicitud(solicitud)
    solicitud.estado = estado
    solicitud.comentario_resolucion = comentario
    solicitud.resuelto_por_id = usuario.id
    solicitud.resuelto_en = datetime.now(timezone.utc)
    return solicitud

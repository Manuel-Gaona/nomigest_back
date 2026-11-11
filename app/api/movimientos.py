"""Percepciones (RF05) y deducciones/préstamos (RF06) capturadas a los empleados.

`tipo` (percepcion / deduccion) lo determina el concepto. Cada tipo exige su
privilegio: `percepciones` o `deducciones`.
"""
from flask import Blueprint, request

from ..extensions import db
from ..models import Concepto, Empleado, Movimiento, Periodo
from ..services.art110 import importe_estimado, validar_descuento
from ..utils.auth import requiere, usuario_actual
from ..utils.consultas import arg_bool, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("movimientos", __name__)

PRIVILEGIO = {"percepcion": "percepciones", "deduccion": "deducciones"}


def _exigir(tipo):
    if not usuario_actual().tiene(PRIVILEGIO[tipo]):
        raise ErrorApi("No tienes permiso para registrar este tipo de movimiento.", 403)


def _validar(crear, movimiento=None):
    v = Validador(crear=crear)
    empleado = v.referencia("empleado_id", Empleado)
    concepto = v.referencia("concepto_id", Concepto)
    v.referencia("periodo_id", Periodo, requerido=False)
    v.booleano("recurrente")
    v.decimal("cantidad", requerido=False, mayor_que=0)
    v.decimal("monto", requerido=False, mayor_que=0)
    v.texto("descripcion", requerido=False, max_len=200)
    datos = v.validar()

    concepto = concepto or (movimiento.concepto if movimiento else None)
    empleado = empleado or (movimiento.empleado if movimiento else None)
    if concepto and concepto.es_sistema:
        v.error("concepto_id", "Ese concepto lo calcula la nómina automáticamente.")
    if concepto and concepto.tipo_calculo == "horas_extra":
        # El importe sale del salario por hora; se capturan solo las horas
        datos["monto"] = 0
        if not datos.get("cantidad", movimiento.cantidad if movimiento else None):
            v.error("cantidad", "Captura el número de horas extra.")
    elif crear and datos.get("monto") is None:
        v.error("monto", "El monto debe ser numérico y mayor a cero.")
    if concepto and concepto.tipo_calculo == "porcentaje" and (datos.get("monto") or 0) > 100:
        v.error("monto", "El porcentaje no puede ser mayor a 100.")
    recurrente = datos.get("recurrente", movimiento.recurrente if movimiento else False)
    periodo_id = datos.get("periodo_id", movimiento.periodo_id if movimiento else None)
    if not recurrente and not periodo_id:
        v.error("periodo_id", "Selecciona el periodo (o marca el movimiento como recurrente).")
    v.validar()
    return datos, empleado, concepto, recurrente, periodo_id


def _validar_art110(movimiento, empleado, concepto, periodo_id):
    if concepto.tipo != "deduccion":
        return
    importe = importe_estimado(empleado, concepto, movimiento.monto, movimiento.cantidad)
    validar_descuento(empleado, concepto.fraccion_art110, importe, periodo_id,
                      excluir_movimiento=movimiento.id)


@bp.get("")
@requiere("percepciones", "deducciones")
def listar():
    """Historial por periodo: ?tipo=percepcion|deduccion&periodo_id=&empleado_id="""
    tipo = request.args.get("tipo", "percepcion")
    if tipo not in PRIVILEGIO:
        raise ErrorApi("Tipo inválido.")
    _exigir(tipo)
    consulta = Movimiento.query.join(Concepto).filter(Concepto.tipo == tipo)
    if not arg_bool("inactivos"):
        consulta = consulta.filter(Movimiento.activo.is_(True))
    periodo_id = request.args.get("periodo_id", type=int)
    if periodo_id:
        # Los recurrentes aplican en todos los periodos
        consulta = consulta.filter(db.or_(Movimiento.periodo_id == periodo_id, Movimiento.recurrente.is_(True)))
    empleado_id = request.args.get("empleado_id", type=int)
    if empleado_id:
        consulta = consulta.filter(Movimiento.empleado_id == empleado_id)
    return lista(consulta.order_by(Movimiento.creado_en.desc()))


@bp.post("")
@requiere("percepciones", "deducciones")
def crear():
    datos, empleado, concepto, recurrente, periodo_id = _validar(crear=True)
    _exigir(concepto.tipo)
    movimiento = Movimiento(
        empleado_id=empleado.id,
        concepto_id=concepto.id,
        concepto=concepto,
        periodo_id=None if recurrente else periodo_id,
        recurrente=recurrente,
        cantidad=datos.get("cantidad") or 1,
        monto=datos["monto"],
        descripcion=datos.get("descripcion"),
        activo=True,
    )
    _validar_art110(movimiento, empleado, concepto, periodo_id)
    db.session.add(movimiento)
    db.session.commit()
    return movimiento.to_dict(), 201


@bp.get("/<int:id_>")
@requiere("percepciones", "deducciones")
def detalle(id_):
    movimiento = obtener_o_404(Movimiento, id_)
    _exigir(movimiento.concepto.tipo)
    return movimiento.to_dict()


@bp.put("/<int:id_>")
@requiere("percepciones", "deducciones")
def modificar(id_):
    movimiento = obtener_o_404(Movimiento, id_)
    _exigir(movimiento.concepto.tipo)
    datos, empleado, concepto, recurrente, periodo_id = _validar(crear=False, movimiento=movimiento)
    if concepto.tipo != movimiento.concepto.tipo:
        raise ErrorApi("No se puede cambiar una percepción por una deducción.", 409)
    for campo, valor in datos.items():
        if valor is not None or campo == "descripcion":
            setattr(movimiento, campo, valor)
    if movimiento.monto is None or (concepto.tipo_calculo != "horas_extra" and movimiento.monto <= 0):
        raise ErrorApi("El monto debe ser numérico y mayor a cero.", 422, {"monto": "Monto inválido."})
    movimiento.concepto = concepto
    if recurrente:
        movimiento.periodo_id = None
    _validar_art110(movimiento, empleado, concepto, periodo_id)
    db.session.commit()
    return movimiento.to_dict()


@bp.delete("/<int:id_>")
@requiere("percepciones", "deducciones")
def eliminar(id_):
    """Cancela el movimiento (deja de aplicarse en nóminas que se calculen después)."""
    movimiento = obtener_o_404(Movimiento, id_)
    _exigir(movimiento.concepto.tipo)
    movimiento.activo = False
    db.session.commit()
    return movimiento.to_dict()

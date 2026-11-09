"""Catálogo de empleados (RF04)."""
import re
from datetime import date

from flask import Blueprint, request

from ..extensions import db
from ..models import Departamento, Empleado, Horario, Nomina, Recibo
from ..models.catalogos import PERIODICIDADES
from ..services.vacaciones import calcular_sdi, saldo_vacaciones
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("empleados", __name__)

# Los módulos que eligen empleados en sus formularios también pueden listarlos
LECTURA = ("empleados", "percepciones", "deducciones", "nomina", "recibos", "vacaciones", "incidencias", "usuarios")

RFC = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$")
CURP = re.compile(r"^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$")
PIN = re.compile(r"^\d{4}$")


def _validar(crear, empleado=None):
    v = Validador(crear=crear)
    v.texto("numero_empleado", max_len=20)
    v.texto("nombre", max_len=80)
    v.texto("apellido_paterno", max_len=80)
    v.texto("apellido_materno", requerido=False, max_len=80)
    rfc = v.texto("rfc", requerido=False, max_len=13, mayusculas=True)
    curp = v.texto("curp", requerido=False, max_len=18, mayusculas=True)
    nss = v.texto("nss", requerido=False, max_len=11)
    email = v.texto("email", requerido=False, max_len=120)
    v.texto("telefono", requerido=False, max_len=20)
    v.texto("puesto", requerido=False, max_len=120)
    v.referencia("departamento_id", Departamento)
    v.referencia("horario_id", Horario)
    v.fecha("fecha_ingreso")
    v.opcion("periodicidad_pago", PERIODICIDADES)
    v.decimal("salario_diario", mayor_que=0)
    v.decimal("sdi", requerido=False, mayor_que=0)
    pin = v.texto("pin", requerido=False)

    if rfc and not RFC.match(rfc):
        v.error("rfc", "RFC con formato inválido.")
    if curp and not CURP.match(curp):
        v.error("curp", "CURP con formato inválido.")
    if nss and not (nss.isdigit() and len(nss) == 11):
        v.error("nss", "El NSS debe tener 11 dígitos.")
    if email and "@" not in email:
        v.error("email", "Correo inválido.")
    if pin and not PIN.match(pin):
        v.error("pin", "El PIN debe tener 4 dígitos.")
    datos = v.validar()

    numero = datos.get("numero_empleado")
    if numero:
        repetido = Empleado.query.filter_by(numero_empleado=numero)
        if empleado is not None:
            repetido = repetido.filter(Empleado.id != empleado.id)
        if repetido.first():
            v.error("numero_empleado", "Ya existe un empleado con ese número.")
    return v.validar()


def _aplicar(empleado, datos):
    pin = datos.pop("pin", None)
    for campo, valor in datos.items():
        setattr(empleado, campo, valor)
    if pin:
        empleado.set_pin(pin)


@bp.get("")
@requiere(*LECTURA)
def listar():
    consulta = Empleado.query.join(Departamento)
    consulta = filtrar_activos(consulta, Empleado)
    consulta = filtrar_texto(
        consulta,
        [
            Empleado.numero_empleado,
            Empleado.nombre,
            Empleado.apellido_paterno,
            Empleado.apellido_materno,
            Empleado.rfc,
            Empleado.puesto,
            Departamento.nombre,
        ],
    )
    if request.args.get("departamento_id", type=int):
        consulta = consulta.filter(Empleado.departamento_id == request.args.get("departamento_id", type=int))
    if request.args.get("periodicidad"):
        consulta = consulta.filter(Empleado.periodicidad_pago == request.args["periodicidad"])
    return lista(consulta.order_by(Empleado.nombre, Empleado.apellido_paterno))


@bp.post("")
@requiere("empleados")
def crear():
    datos = _validar(crear=True)
    empleado = Empleado(activo=True)
    _aplicar(empleado, datos)
    db.session.add(empleado)
    db.session.commit()
    return empleado.to_dict(), 201


@bp.get("/<int:id_>")
@requiere(*LECTURA)
def detalle(id_):
    empleado = obtener_o_404(Empleado, id_)
    datos = empleado.to_dict()
    datos["sdi_calculado"] = float(calcular_sdi(empleado))
    return datos


@bp.put("/<int:id_>")
@requiere("empleados")
def modificar(id_):
    """Modifica cualquier dato excepto el identificador (RDF0402)."""
    empleado = obtener_o_404(Empleado, id_)
    datos = _validar(crear=False, empleado=empleado)
    _aplicar(empleado, datos)
    db.session.commit()
    return empleado.to_dict()


@bp.delete("/<int:id_>")
@requiere("empleados")
def eliminar(id_):
    """Baja lógica: pasa a Inactivo y registra la fecha de baja."""
    empleado = obtener_o_404(Empleado, id_)
    empleado.activo = False
    if empleado.fecha_baja is None:
        empleado.fecha_baja = date.today()
    db.session.commit()
    return empleado.to_dict()


@bp.post("/<int:id_>/reactivar")
@requiere("empleados")
def reactivar(id_):
    empleado = obtener_o_404(Empleado, id_)
    empleado.activo = True
    empleado.fecha_baja = None
    db.session.commit()
    return empleado.to_dict()


@bp.get("/<int:id_>/saldo-vacaciones")
@requiere("empleados", "vacaciones")
def saldo(id_):
    empleado = obtener_o_404(Empleado, id_)
    fecha = request.args.get("fecha")
    try:
        fecha = date.fromisoformat(fecha) if fecha else None
    except ValueError:
        raise ErrorApi("Fecha inválida (use AAAA-MM-DD).")
    return saldo_vacaciones(empleado, fecha)


@bp.get("/<int:id_>/recibos")
@requiere("empleados", "nomina", "recibos")
def recibos(id_):
    obtener_o_404(Empleado, id_)
    consulta = Recibo.query.join(Nomina).filter(Recibo.empleado_id == id_).order_by(Nomina.periodo_id.desc())
    return lista(consulta, lambda r: r.resumen())

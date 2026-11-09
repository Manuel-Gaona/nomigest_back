"""Catálogo de periodos de pago (RF11)."""
from datetime import date

from flask import Blueprint, request

from ..extensions import db
from ..models import Nomina, Periodo
from ..models.catalogos import PERIODICIDADES
from ..services.fiscal import DIAS_PERIODICIDAD
from ..services.periodos import generar_periodos, periodo_sugerido, siguiente_numero
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("periodos", __name__)

LECTURA = ("catalogos", "nomina", "percepciones", "deducciones", "recibos")


def _tiene_nomina(periodo):
    return Nomina.query.filter_by(periodo_id=periodo.id).filter(Nomina.num_empleados > 0).first() is not None


def _validar(crear, periodo=None):
    v = Validador(crear=crear)
    v.opcion("tipo_periodo", PERIODICIDADES)
    v.fecha("fecha_inicial")
    v.fecha("fecha_final")
    v.fecha("fecha_pago", requerido=False)
    v.entero("dias_pago", requerido=False, minimo=1, maximo=31)
    datos = v.validar()

    inicial = datos.get("fecha_inicial", periodo.fecha_inicial if periodo else None)
    final = datos.get("fecha_final", periodo.fecha_final if periodo else None)
    if inicial and final and final < inicial:
        v.error("fecha_final", "La fecha final debe ser posterior a la inicial.")
    tipo = datos.get("tipo_periodo", periodo.tipo_periodo if periodo else None)
    traslape = Periodo.query.filter(
        Periodo.tipo_periodo == tipo,
        Periodo.activo.is_(True),
        Periodo.fecha_inicial <= final,
        Periodo.fecha_final >= inicial,
    )
    if periodo is not None:
        traslape = traslape.filter(Periodo.id != periodo.id)
    if traslape.first():
        v.error("fecha_inicial", "Las fechas se traslapan con otro periodo del mismo tipo.")
    return v.validar()


@bp.get("")
@requiere(*LECTURA)
def listar():
    consulta = filtrar_activos(Periodo.query, Periodo)
    if request.args.get("tipo_periodo"):
        consulta = consulta.filter(Periodo.tipo_periodo == request.args["tipo_periodo"])
    if request.args.get("ejercicio", type=int):
        consulta = consulta.filter(Periodo.ejercicio == request.args.get("ejercicio", type=int))
    if request.args.get("estado"):
        consulta = consulta.filter(Periodo.estado == request.args["estado"])
    consulta = filtrar_texto(consulta, [Periodo.tipo_periodo, Periodo.ejercicio, Periodo.fecha_inicial])
    return lista(consulta.order_by(Periodo.fecha_inicial.desc(), Periodo.tipo_periodo))


@bp.get("/sugerido")
@requiere(*LECTURA)
def sugerido():
    tipo = request.args.get("tipo_periodo", "quincenal")
    periodo = periodo_sugerido(tipo)
    if periodo is None:
        raise ErrorApi(f"No hay periodos de tipo {tipo}.", 404)
    return periodo.to_dict()


@bp.post("")
@requiere("catalogos")
def crear():
    datos = _validar(crear=True)
    tipo, inicial = datos["tipo_periodo"], datos["fecha_inicial"]
    periodo = Periodo(
        tipo_periodo=tipo,
        ejercicio=inicial.year,
        numero=siguiente_numero(tipo, inicial.year),
        fecha_inicial=inicial,
        fecha_final=datos["fecha_final"],
        fecha_pago=datos.get("fecha_pago") or datos["fecha_final"],
        dias_pago=datos.get("dias_pago") or DIAS_PERIODICIDAD[tipo],
        estado="abierto",
        activo=True,
    )
    db.session.add(periodo)
    db.session.commit()
    return periodo.to_dict(), 201


@bp.post("/generar")
@requiere("catalogos")
def generar():
    """Genera todos los periodos de un tipo para un ejercicio."""
    v = Validador()
    v.opcion("tipo_periodo", PERIODICIDADES)
    v.entero("ejercicio", requerido=False, minimo=2000, maximo=2100)
    datos = v.validar()
    ejercicio = datos.get("ejercicio") or date.today().year
    creados = generar_periodos(datos["tipo_periodo"], ejercicio)
    db.session.commit()
    return {"creados": creados, "mensaje": f"Se generaron {creados} periodos."}, 201


@bp.get("/<int:id_>")
@requiere(*LECTURA)
def detalle(id_):
    return obtener_o_404(Periodo, id_).to_dict()


@bp.put("/<int:id_>")
@requiere("catalogos")
def modificar(id_):
    periodo = obtener_o_404(Periodo, id_)
    datos = _validar(crear=False, periodo=periodo)
    cambia_fechas = any(
        campo in datos and datos[campo] != getattr(periodo, campo)
        for campo in ("tipo_periodo", "fecha_inicial", "fecha_final", "dias_pago")
    )
    if cambia_fechas and _tiene_nomina(periodo):
        raise ErrorApi("El periodo ya tiene nómina calculada; no se pueden cambiar sus fechas.", 409)
    for campo, valor in datos.items():
        if valor is not None:
            setattr(periodo, campo, valor)
    if "fecha_inicial" in datos and datos["fecha_inicial"].year != periodo.ejercicio:
        periodo.ejercicio = datos["fecha_inicial"].year
        periodo.numero = siguiente_numero(periodo.tipo_periodo, periodo.ejercicio)
    db.session.commit()
    return periodo.to_dict()


@bp.delete("/<int:id_>")
@requiere("catalogos")
def eliminar(id_):
    periodo = obtener_o_404(Periodo, id_)
    if _tiene_nomina(periodo):
        raise ErrorApi("El periodo tiene nómina calculada y no puede eliminarse.", 409)
    periodo.activo = False
    db.session.commit()
    return periodo.to_dict()


@bp.post("/<int:id_>/reactivar")
@requiere("catalogos")
def reactivar(id_):
    periodo = obtener_o_404(Periodo, id_)
    periodo.activo = True
    db.session.commit()
    return periodo.to_dict()

"""Nómina por periodo (RF07): calcular, publicar recibos, cerrar y reabrir.

Cuerpo de las acciones: {"periodo_id", "tipo": "ordinaria"|"aguinaldo", "empleado_ids": [...]}.
Sin `empleado_ids` se procesan todos los empleados elegibles del periodo.
"""
from datetime import date

from flask import Blueprint, request

from ..extensions import db
from ..models import Configuracion, Nomina, Periodo
from ..models.catalogos import PERIODICIDADES
from ..services import nomina as servicio
from ..services.fiscal import obtener_parametros, simular
from ..services.periodos import periodo_sugerido
from ..utils.auth import requiere
from ..utils.consultas import lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.observabilidad import registrar_auditoria
from ..utils.validacion import Validador

bp = Blueprint("nomina", __name__)


def vista_nomina(periodo, tipo, tipo_periodo):
    """Todo lo que necesita la pantalla de nómina de un periodo."""
    periodos = (
        Periodo.query.filter_by(tipo_periodo=tipo_periodo, activo=True).order_by(Periodo.fecha_inicial).all()
    )
    datos = {
        "tipo_periodo": tipo_periodo,
        "tipo": tipo,
        "periodos": [{"id": p.id, "nombre": p.nombre, "estado": p.estado} for p in periodos],
        "periodo": None,
        "nomina": None,
        "empleados": [],
        "parametros": None,
    }
    if periodo is None:
        return datos
    nomina, filas = servicio.filas_nomina(periodo, tipo)
    params = obtener_parametros(periodo.ejercicio)
    datos.update(
        periodo=periodo.to_dict(),
        nomina=nomina.to_dict() if nomina else None,
        empleados=[
            {
                "empleado_id": emp.id,
                "numero_empleado": emp.numero_empleado,
                "nombre": emp.nombre_completo,
                "departamento": emp.departamento.nombre if emp.departamento else None,
                "salario_diario": float(emp.salario_diario),
                "recibo": recibo.resumen() if recibo else None,
            }
            for emp, recibo in filas
        ],
        parametros={
            "ejercicio": params.ejercicio,
            "uma_diaria": float(params.uma_diaria),
            "salario_minimo": float(params.salario_minimo),
            "subsidio_mensual": float(params.subsidio_mensual),
        },
    )
    return datos


def _accion():
    """Valida el cuerpo común de las acciones y devuelve (periodo, tipo, empleado_ids, datos)."""
    v = Validador()
    periodo = v.referencia("periodo_id", Periodo)
    v.opcion("tipo", ["ordinaria", "aguinaldo"], requerido=False)
    v.decimal("sueldo_bruto", requerido=False, mayor_que=0)
    ids = v.datos.get("empleado_ids")
    if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, int) for i in ids)):
        v.error("empleado_ids", "Debe ser una lista de identificadores.")
    datos = v.validar()
    return periodo, datos.get("tipo") or "ordinaria", ids, datos


def _nomina_existente(periodo, tipo):
    nomina = servicio.obtener_nomina(periodo, tipo)
    if nomina is None:
        raise ErrorApi("La nómina de este periodo aún no se ha calculado.", 404)
    return nomina


@bp.get("")
@requiere("nomina", "recibos")
def vista():
    """?tipo_periodo=quincenal (periodo vigente) o ?periodo_id=&tipo=ordinaria"""
    tipo = request.args.get("tipo", "ordinaria")
    if tipo not in ("ordinaria", "aguinaldo"):
        raise ErrorApi("Tipo de nómina inválido.")
    periodo_id = request.args.get("periodo_id", type=int)
    if periodo_id:
        periodo = obtener_o_404(Periodo, periodo_id)
        tipo_periodo = periodo.tipo_periodo
    else:
        tipo_periodo = request.args.get("tipo_periodo", "quincenal")
        if tipo_periodo not in PERIODICIDADES:
            raise ErrorApi("Tipo de periodo inválido.")
        periodo = periodo_sugerido(tipo_periodo)
    return vista_nomina(periodo, tipo, tipo_periodo)


@bp.post("/calcular")
@requiere("nomina")
def calcular():
    periodo, tipo, ids, datos = _accion()
    nomina = servicio.obtener_nomina(periodo, tipo, crear=True)
    resumen = servicio.calcular_nomina(nomina, ids, datos.get("sueldo_bruto"))
    db.session.commit()
    registrar_auditoria(
        "nomina.calcular",
        resultado="ok",
        detalle={"periodo_id": periodo.id, "tipo": tipo, "calculados": resumen.get("calculados")},
        modulo="nomina",
    )
    return {"resumen": resumen, "vista": vista_nomina(periodo, tipo, periodo.tipo_periodo)}


@bp.post("/publicar")
@requiere("nomina", "recibos")
def publicar():
    periodo, tipo, ids, _ = _accion()
    resumen = servicio.publicar_recibos(_nomina_existente(periodo, tipo), ids)
    db.session.commit()
    registrar_auditoria(
        "nomina.publicar",
        resultado="ok",
        detalle={"periodo_id": periodo.id, "tipo": tipo, "publicados": resumen.get("publicados")},
        modulo="nomina",
    )
    return {"resumen": resumen, "vista": vista_nomina(periodo, tipo, periodo.tipo_periodo)}


@bp.post("/cerrar")
@requiere("nomina")
def cerrar():
    periodo, tipo, _, _ = _accion()
    servicio.cerrar_nomina(_nomina_existente(periodo, tipo))
    db.session.commit()
    registrar_auditoria(
        "nomina.cerrar",
        resultado="ok",
        detalle={"periodo_id": periodo.id, "tipo": tipo},
        modulo="nomina",
    )
    return {"mensaje": "Nómina cerrada.", "vista": vista_nomina(periodo, tipo, periodo.tipo_periodo)}


@bp.post("/reabrir")
@requiere("nomina")
def reabrir():
    periodo, tipo, _, _ = _accion()
    servicio.reabrir_nomina(_nomina_existente(periodo, tipo))
    db.session.commit()
    registrar_auditoria(
        "nomina.reabrir",
        resultado="ok",
        detalle={"periodo_id": periodo.id, "tipo": tipo},
        modulo="nomina",
    )
    return {"mensaje": "Nómina reabierta.", "vista": vista_nomina(periodo, tipo, periodo.tipo_periodo)}


@bp.get("/historial")
@requiere("nomina", "recibos")
def historial():
    consulta = Nomina.query.join(Periodo).filter(Nomina.num_empleados > 0)
    if request.args.get("ejercicio", type=int):
        consulta = consulta.filter(Periodo.ejercicio == request.args.get("ejercicio", type=int))
    return lista(consulta.order_by(Periodo.fecha_inicial.desc(), Nomina.tipo))


@bp.post("/simular")
@requiere("nomina")
def simular_isr():
    """Calculadora: ISR, subsidio e IMSS para un sueldo bruto."""
    v = Validador()
    v.decimal("sueldo_bruto", mayor_que=0)
    v.opcion("tipo_periodo", PERIODICIDADES)
    v.entero("ejercicio", requerido=False, minimo=2000, maximo=2100)
    v.decimal("salario_diario", requerido=False, mayor_que=0)
    datos = v.validar()
    return simular(
        datos["sueldo_bruto"],
        datos["tipo_periodo"],
        datos.get("ejercicio") or date.today().year,
        datos.get("salario_diario"),
        Configuracion.actual().zona_salario,
    )

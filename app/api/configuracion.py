"""Configuración: datos de la empresa, parámetros fiscales anuales y tarifa de ISR."""
from flask import Blueprint, request

from ..extensions import db
from ..models import Configuracion, ParametroAnual, TarifaIsr
from ..models.catalogos import ZONAS_SALARIO
from ..utils.auth import requiere
from ..utils.consultas import lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.observabilidad import registrar_auditoria
from ..utils.validacion import Validador

bp = Blueprint("configuracion", __name__)


@bp.get("")
@requiere("configuracion")
def ver():
    return Configuracion.actual().to_dict()


@bp.put("")
@requiere("configuracion")
def guardar():
    v = Validador(crear=False)
    v.texto("razon_social", max_len=200)
    v.texto("rfc", requerido=False, max_len=13, mayusculas=True)
    v.texto("registro_patronal", requerido=False, max_len=20)
    v.opcion("zona_salario", ZONAS_SALARIO)
    v.entero("dias_aguinaldo", minimo=15, maximo=365)
    v.decimal("prima_vacacional_pct", minimo=25, maximo=100)
    config = Configuracion.actual()
    for campo, valor in v.validar().items():
        setattr(config, campo, valor)
    db.session.commit()
    registrar_auditoria("configuracion.empresa_actualizada", resultado="ok", modulo="configuracion")
    return config.to_dict()


# -- Parámetros anuales ------------------------------------------------------

def _validar_parametro(crear, parametro=None):
    v = Validador(crear=crear)
    v.entero("ejercicio", minimo=2000, maximo=2100)
    for campo in ("uma_diaria", "salario_minimo", "salario_minimo_frontera", "subsidio_limite_mensual"):
        v.decimal(campo, mayor_que=0)
    v.decimal("subsidio_pct_uma", minimo=0, maximo=100)
    datos = v.validar()
    if datos.get("ejercicio"):
        repetido = ParametroAnual.query.filter_by(ejercicio=datos["ejercicio"])
        if parametro is not None:
            repetido = repetido.filter(ParametroAnual.id != parametro.id)
        if repetido.first():
            v.error("ejercicio", "Ya existen parámetros para ese ejercicio.")
    return v.validar()


@bp.get("/parametros")
@requiere("configuracion", "nomina")
def listar_parametros():
    return lista(ParametroAnual.query.order_by(ParametroAnual.ejercicio.desc()))


@bp.post("/parametros")
@requiere("configuracion")
def crear_parametro():
    parametro = ParametroAnual(**_validar_parametro(crear=True))
    db.session.add(parametro)
    db.session.commit()
    return parametro.to_dict(), 201


@bp.put("/parametros/<int:id_>")
@requiere("configuracion")
def modificar_parametro(id_):
    parametro = obtener_o_404(ParametroAnual, id_)
    for campo, valor in _validar_parametro(crear=False, parametro=parametro).items():
        setattr(parametro, campo, valor)
    db.session.commit()
    return parametro.to_dict()


# -- Tarifa de ISR -------------------------------------------------------------

@bp.get("/tarifa-isr")
@requiere("configuracion", "nomina")
def ver_tarifa():
    """?ejercicio=2026 (por defecto el más reciente cargado)."""
    anios = sorted({a for (a,) in db.session.query(TarifaIsr.ejercicio).distinct()}, reverse=True)
    ejercicio = request.args.get("ejercicio", type=int) or (anios[0] if anios else None)
    return {**_tarifa(ejercicio), "ejercicios": anios}


@bp.put("/tarifa-isr")
@requiere("configuracion")
def guardar_tarifa():
    """Reemplaza la tarifa de un ejercicio: {"ejercicio", "renglones": [{limite_inferior, cuota_fija, porcentaje}]}"""
    v = Validador()
    ejercicio = v.entero("ejercicio", minimo=2000, maximo=2100)
    renglones = v.datos.get("renglones")
    if not isinstance(renglones, list) or not renglones:
        v.error("renglones", "Captura al menos un renglón.")
    v.validar()
    nuevos = []
    for i, renglon in enumerate(renglones):
        r = Validador(renglon if isinstance(renglon, dict) else {})
        r.decimal("limite_inferior", minimo=0)
        r.decimal("cuota_fija", minimo=0)
        r.decimal("porcentaje", minimo=0, maximo=100)
        if r.errores:
            raise ErrorApi(f"Renglón {i + 1} inválido.", 422, r.errores)
        nuevos.append(TarifaIsr(ejercicio=ejercicio, **r.limpios))
    limites = [n.limite_inferior for n in nuevos]
    if len(set(limites)) != len(limites):
        raise ErrorApi("Hay límites inferiores repetidos.", 422)
    TarifaIsr.query.filter_by(ejercicio=ejercicio).delete()
    db.session.add_all(nuevos)
    db.session.commit()
    registrar_auditoria(
        "configuracion.tarifa_isr_actualizada",
        resultado="ok",
        detalle={"ejercicio": ejercicio, "renglones": len(nuevos)},
        modulo="configuracion",
    )
    return _tarifa(ejercicio)


def _tarifa(ejercicio):
    filas = TarifaIsr.query.filter_by(ejercicio=ejercicio).order_by(TarifaIsr.limite_inferior).all()
    return {"ejercicio": ejercicio, "renglones": [f.to_dict() for f in filas]}

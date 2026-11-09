"""Catálogo de conceptos de nómina (percepciones y deducciones)."""
from flask import Blueprint, request

from ..extensions import db
from ..models import Concepto
from ..models.catalogos import FRACCIONES_ART110, TIPOS_CALCULO, TIPOS_CONCEPTO
from ..utils.auth import requiere
from ..utils.consultas import arg_bool, filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("conceptos", __name__)

LECTURA = ("catalogos", "percepciones", "deducciones", "nomina")


def _validar(crear, concepto=None):
    v = Validador(crear=crear)
    v.texto("clave", max_len=10, mayusculas=True)
    v.texto("nombre", max_len=120)
    v.opcion("tipo", TIPOS_CONCEPTO)
    v.texto("clave_sat", requerido=False, max_len=3)
    v.booleano("gravable")
    v.opcion("tipo_calculo", TIPOS_CALCULO, requerido=False)
    v.opcion("fraccion_art110", list(FRACCIONES_ART110), requerido=False)
    datos = v.validar()

    tipo = datos.get("tipo", concepto.tipo if concepto else None)
    if datos.get("tipo_calculo") == "horas_extra" and tipo != "percepcion":
        v.error("tipo_calculo", "Las horas extra solo aplican a percepciones.")
    if tipo == "percepcion" and datos.get("fraccion_art110"):
        v.error("fraccion_art110", "La fracción del art. 110 solo aplica a deducciones.")
    if datos.get("clave"):
        repetido = Concepto.query.filter_by(clave=datos["clave"])
        if concepto is not None:
            repetido = repetido.filter(Concepto.id != concepto.id)
        if repetido.first():
            v.error("clave", "Ya existe un concepto con esa clave.")
    return v.validar()


@bp.get("")
@requiere(*LECTURA)
def listar():
    consulta = filtrar_texto(filtrar_activos(Concepto.query, Concepto), [Concepto.clave, Concepto.nombre])
    if request.args.get("tipo"):
        consulta = consulta.filter(Concepto.tipo == request.args["tipo"])
    if arg_bool("capturables"):
        # Solo los que se capturan a mano (los de sistema los calcula la nómina)
        consulta = consulta.filter(db.or_(Concepto.codigo.is_(None), Concepto.codigo == "HORAS_EXTRA"))
    return lista(consulta.order_by(Concepto.tipo.desc(), Concepto.clave))


@bp.post("")
@requiere("catalogos")
def crear():
    concepto = Concepto(activo=True, **_validar(crear=True))
    db.session.add(concepto)
    db.session.commit()
    return concepto.to_dict(), 201


@bp.get("/<int:id_>")
@requiere(*LECTURA)
def detalle(id_):
    return obtener_o_404(Concepto, id_).to_dict()


@bp.put("/<int:id_>")
@requiere("catalogos")
def modificar(id_):
    concepto = obtener_o_404(Concepto, id_)
    datos = _validar(crear=False, concepto=concepto)
    if concepto.es_sistema and any(c in datos for c in ("tipo", "tipo_calculo")):
        raise ErrorApi("No se puede cambiar el tipo de un concepto que calcula el sistema.", 409)
    for campo, valor in datos.items():
        if valor is not None or campo in ("clave_sat", "fraccion_art110"):
            setattr(concepto, campo, valor)
    db.session.commit()
    return concepto.to_dict()


@bp.delete("/<int:id_>")
@requiere("catalogos")
def eliminar(id_):
    concepto = obtener_o_404(Concepto, id_)
    if concepto.es_sistema:
        raise ErrorApi("Los conceptos que calcula el sistema no pueden eliminarse.", 409)
    concepto.activo = False
    db.session.commit()
    return concepto.to_dict()


@bp.post("/<int:id_>/reactivar")
@requiere("catalogos")
def reactivar(id_):
    concepto = obtener_o_404(Concepto, id_)
    concepto.activo = True
    db.session.commit()
    return concepto.to_dict()

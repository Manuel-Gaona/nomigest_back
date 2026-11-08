"""Catálogo de horarios (RF12)."""
from flask import Blueprint

from ..extensions import db
from ..models import Empleado, Horario
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("horarios", __name__)


def _validar(crear):
    v = Validador(crear=crear)
    v.texto("nombre_turno", max_len=80)
    v.hora("hora_entrada")
    v.hora("hora_salida")
    v.decimal("horas_jornada", requerido=False, mayor_que=0, maximo=24)
    dias = v.texto("dias_laborales", requerido=False, max_len=20)
    if dias:
        partes = [d.strip() for d in dias.split(",")]
        if not partes or any(p not in "1234567" or len(p) != 1 for p in partes):
            v.error("dias_laborales", "Use números del 1 (lunes) al 7 (domingo) separados por coma.")
        else:
            v.limpios["dias_laborales"] = ",".join(sorted(set(partes)))
    datos = v.validar()
    entrada, salida = datos.get("hora_entrada"), datos.get("hora_salida")
    if entrada and salida and entrada == salida:
        v.error("hora_salida", "La hora de salida debe ser distinta a la de entrada.")
    return v.validar()


@bp.get("")
@requiere("catalogos", "empleados")
def listar():
    consulta = filtrar_texto(filtrar_activos(Horario.query, Horario), [Horario.nombre_turno])
    return lista(consulta.order_by(Horario.hora_entrada))


@bp.post("")
@requiere("catalogos")
def crear():
    horario = Horario(activo=True, **_validar(crear=True))
    db.session.add(horario)
    db.session.commit()
    return horario.to_dict(), 201



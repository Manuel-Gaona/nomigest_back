"""Catálogo de departamentos (RF10)."""
from flask import Blueprint

from ..extensions import db
from ..models import Departamento, Empleado
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("departamentos", __name__)


def _validar(crear, departamento=None):
    v = Validador(crear=crear)
    v.texto("nombre", max_len=120)
    v.texto("descripcion", requerido=False, max_len=250)
    datos = v.validar()
    if datos.get("nombre"):
        repetido = Departamento.query.filter(db.func.lower(Departamento.nombre) == datos["nombre"].lower())
        if departamento is not None:
            repetido = repetido.filter(Departamento.id != departamento.id)
        if repetido.first():
            v.error("nombre", "Ya existe un departamento con ese nombre.")
    return v.validar()


@bp.get("")
@requiere("catalogos", "empleados")
def listar():
    consulta = filtrar_texto(filtrar_activos(Departamento.query, Departamento),
                             [Departamento.nombre, Departamento.descripcion])
    return lista(consulta.order_by(Departamento.nombre))


@bp.post("")
@requiere("catalogos")
def crear():
    departamento = Departamento(activo=True, **_validar(crear=True))
    db.session.add(departamento)
    db.session.commit()
    return departamento.to_dict(), 201



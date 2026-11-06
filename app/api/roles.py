"""Roles y privilegios (RF03)."""
from flask import Blueprint

from ..extensions import db
from ..models import Privilegio, Rol, Usuario
from ..utils.auth import requiere
from ..utils.consultas import filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("roles", __name__)


def _privilegios(v):
    claves = v.datos.get("privilegios")
    if claves is None:
        return None
    if not isinstance(claves, list):
        v.error("privilegios", "Debe ser una lista de claves.")
        return None
    encontrados = Privilegio.query.filter(Privilegio.clave.in_(claves)).all()
    if len(encontrados) != len(set(claves)):
        v.error("privilegios", "Hay privilegios que no existen.")
    return encontrados


def _validar(crear, rol=None):
    v = Validador(crear=crear)
    v.texto("nombre", min_len=3, max_len=60)
    v.texto("descripcion", requerido=False, max_len=250)
    privilegios = _privilegios(v)
    datos = v.validar()
    if datos.get("nombre"):
        repetido = Rol.query.filter(db.func.lower(Rol.nombre) == datos["nombre"].lower())
        if rol is not None:
            repetido = repetido.filter(Rol.id != rol.id)
        if repetido.first():
            v.error("nombre", "Ya existe un rol con ese nombre.")
    return v.validar(), privilegios


@bp.get("/privilegios")
@requiere("usuarios")
def listar_privilegios():
    return lista(Privilegio.query.order_by(Privilegio.orden))


@bp.get("")
@requiere("usuarios")
def listar():
    consulta = filtrar_texto(filtrar_activos(Rol.query, Rol), [Rol.nombre, Rol.descripcion])
    return lista(consulta.order_by(Rol.id))


@bp.post("")
@requiere("usuarios")
def crear():
    datos, privilegios = _validar(crear=True)
    rol = Rol(nombre=datos["nombre"], descripcion=datos.get("descripcion"), privilegios=privilegios or [])
    db.session.add(rol)
    db.session.commit()
    return rol.to_dict(), 201


@bp.get("/<int:id_>")
@requiere("usuarios")
def detalle(id_):
    return obtener_o_404(Rol, id_).to_dict()


@bp.put("/<int:id_>")
@requiere("usuarios")
def modificar(id_):
    """Guarda la configuración del rol; el menú de sus usuarios cambia al volver a entrar."""
    rol = obtener_o_404(Rol, id_)
    datos, privilegios = _validar(crear=False, rol=rol)
    if rol.es_sistema and (privilegios is not None or "nombre" in datos):
        raise ErrorApi("El rol Administrador siempre tiene todos los privilegios.", 409)
    for campo in ("nombre", "descripcion"):
        if campo in datos:
            setattr(rol, campo, datos[campo])
    if privilegios is not None:
        rol.privilegios = privilegios
    db.session.commit()
    return rol.to_dict()


@bp.delete("/<int:id_>")
@requiere("usuarios")
def eliminar(id_):
    rol = obtener_o_404(Rol, id_)
    if rol.es_sistema:
        raise ErrorApi("El rol Administrador no puede eliminarse.", 409)
    if Usuario.query.filter_by(rol_id=rol.id, activo=True).count():
        raise ErrorApi("Hay usuarios activos con este rol; asígnales otro antes de eliminarlo.", 409)
    rol.activo = False
    db.session.commit()
    return rol.to_dict()


@bp.post("/<int:id_>/reactivar")
@requiere("usuarios")
def reactivar(id_):
    rol = obtener_o_404(Rol, id_)
    rol.activo = True
    db.session.commit()
    return rol.to_dict()

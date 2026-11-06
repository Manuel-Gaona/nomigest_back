"""Catálogo de usuarios (RF02). Solo usuarios con el privilegio `usuarios`."""
from flask import Blueprint

from ..extensions import db
from ..models import Empleado, Rol, Usuario
from ..utils.auth import requiere, usuario_actual
from ..utils.consultas import arg_bool, filtrar_activos, filtrar_texto, lista, obtener_o_404
from ..utils.errores import ErrorApi
from ..utils.validacion import Validador

bp = Blueprint("usuarios", __name__)


def _validar(crear, usuario=None):
    v = Validador(crear=crear)
    v.texto("nombre_usuario", min_len=3, max_len=60)
    v.texto("password", requerido=crear, min_len=8, max_len=128)
    v.referencia("rol_id", Rol)
    v.referencia("empleado_id", Empleado, requerido=False)
    datos = v.validar()

    nombre = datos.get("nombre_usuario")
    if nombre:
        repetido = Usuario.query.filter(db.func.lower(Usuario.nombre_usuario) == nombre.lower())
        if usuario is not None:
            repetido = repetido.filter(Usuario.id != usuario.id)
        if repetido.first():
            v.error("nombre_usuario", "Ya existe un usuario con ese nombre.")
    empleado_id = datos.get("empleado_id")
    if empleado_id:
        empleado = db.session.get(Empleado, empleado_id)
        if empleado.usuario_id and (usuario is None or empleado.usuario_id != usuario.id):
            v.error("empleado_id", "El empleado ya tiene otro usuario vinculado.")
    return v.validar()


def _vincular_empleado(usuario, datos):
    if "empleado_id" not in datos:
        return
    if usuario.empleado and usuario.empleado.id != datos["empleado_id"]:
        usuario.empleado.usuario_id = None
    if datos["empleado_id"]:
        db.session.get(Empleado, datos["empleado_id"]).usuario_id = usuario.id


def _admins_activos(excluir_id):
    return (
        Usuario.query.join(Rol)
        .filter(Rol.es_sistema.is_(True), Usuario.activo.is_(True), Usuario.id != excluir_id)
        .count()
    )


@bp.get("")
@requiere("usuarios")
def listar():
    consulta = Usuario.query.join(Rol).outerjoin(Empleado, Empleado.usuario_id == Usuario.id)
    consulta = filtrar_activos(consulta, Usuario)
    consulta = filtrar_texto(
        consulta, [Usuario.nombre_usuario, Rol.nombre, Empleado.nombre, Empleado.apellido_paterno]
    )
    if arg_bool("solicita_restablecer"):
        consulta = consulta.filter(Usuario.solicita_restablecer.is_(True))
    return lista(consulta.order_by(Usuario.nombre_usuario))


@bp.post("")
@requiere("usuarios")
def crear():
    datos = _validar(crear=True)
    usuario = Usuario(nombre_usuario=datos["nombre_usuario"], rol_id=datos["rol_id"], activo=True)
    usuario.set_password(datos["password"])
    db.session.add(usuario)
    db.session.flush()
    _vincular_empleado(usuario, datos)
    db.session.commit()
    return usuario.to_dict(), 201


@bp.get("/<int:id_>")
@requiere("usuarios")
def detalle(id_):
    return obtener_o_404(Usuario, id_).to_dict()


@bp.put("/<int:id_>")
@requiere("usuarios")
def modificar(id_):
    usuario = obtener_o_404(Usuario, id_)
    datos = _validar(crear=False, usuario=usuario)
    if "rol_id" in datos and usuario.rol.es_sistema and datos["rol_id"] != usuario.rol_id:
        if _admins_activos(usuario.id) == 0:
            raise ErrorApi("Debe quedar al menos un administrador activo.", 409)
    if "nombre_usuario" in datos:
        usuario.nombre_usuario = datos["nombre_usuario"]
    if "rol_id" in datos:
        usuario.rol_id = datos["rol_id"]
    if datos.get("password"):
        usuario.set_password(datos["password"])
        usuario.solicita_restablecer = False
    _vincular_empleado(usuario, datos)
    db.session.commit()
    return usuario.to_dict()


@bp.delete("/<int:id_>")
@requiere("usuarios")
def eliminar(id_):
    """Baja lógica: el usuario pasa a Inactivo y ya no puede iniciar sesión."""
    usuario = obtener_o_404(Usuario, id_)
    if usuario.id == usuario_actual().id:
        raise ErrorApi("No puedes desactivar tu propio usuario.", 409)
    if usuario.rol.es_sistema and _admins_activos(usuario.id) == 0:
        raise ErrorApi("Debe quedar al menos un administrador activo.", 409)
    usuario.activo = False
    db.session.commit()
    return usuario.to_dict()


@bp.post("/<int:id_>/reactivar")
@requiere("usuarios")
def reactivar(id_):
    usuario = obtener_o_404(Usuario, id_)
    usuario.activo = True
    db.session.commit()
    return usuario.to_dict()

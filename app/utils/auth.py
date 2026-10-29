"""Autenticación y control de acceso por privilegios."""
from functools import wraps

from flask import g
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

from ..extensions import db
from .errores import ErrorApi


def usuario_actual():
    return g.get("usuario")


def requiere(*privilegios):
    """Exige sesión válida y, si se indican, al menos uno de los privilegios.

    Uso:
        @bp.get("/")
        @requiere("empleados")
        def listar(): ...
    """

    def decorador(vista):
        @wraps(vista)
        def envoltura(*args, **kwargs):
            from ..models import Usuario

            verify_jwt_in_request()
            usuario = db.session.get(Usuario, int(get_jwt_identity()))
            if usuario is None or not usuario.activo:
                raise ErrorApi("Tu usuario está inactivo.", 401)
            if privilegios and not usuario.tiene(*privilegios):
                raise ErrorApi("No tienes permiso para realizar esta acción.", 403)
            g.usuario = usuario
            return vista(*args, **kwargs)

        return envoltura

    return decorador


def empleado_actual():
    """Empleado ligado al usuario en sesión (portal del empleado)."""
    usuario = usuario_actual()
    if usuario is None or usuario.empleado is None:
        raise ErrorApi("Tu usuario no está ligado a un empleado.", 403)
    return usuario.empleado

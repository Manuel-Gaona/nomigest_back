"""Autenticación y sesión (RF01)."""
from datetime import datetime, timezone

from flask import Blueprint
from flask_jwt_extended import create_access_token, get_jwt

from ..extensions import db
from ..models import TokenRevocado, Usuario
from ..utils.auth import requiere, usuario_actual
from ..utils.errores import ErrorApi
from ..utils.observabilidad import registrar_auditoria
from ..utils.validacion import Validador

bp = Blueprint("auth", __name__)


def sesion(usuario):
    """Datos de sesión que la app guarda tras iniciar sesión."""
    datos = usuario.to_dict()
    datos["privilegios"] = sorted(usuario.privilegios)
    return datos


@bp.post("/login")
def login():
    v = Validador()
    v.texto("nombre_usuario")
    v.texto("password")
    datos = v.validar()

    usuario = Usuario.query.filter(
        db.func.lower(Usuario.nombre_usuario) == datos["nombre_usuario"].lower()
    ).first()
    if usuario is None or not usuario.check_password(datos["password"]):
        registrar_auditoria(
            "auth.login_fallido",
            resultado="error",
            detalle={"nombre_usuario": datos["nombre_usuario"], "motivo": "credenciales_invalidas"},
            modulo="auth",
            usuario_override=datos["nombre_usuario"],
        )
        raise ErrorApi("Usuario o contraseña incorrectos.", 401)
    if not usuario.activo:
        registrar_auditoria(
            "auth.login_fallido",
            resultado="error",
            detalle={"nombre_usuario": usuario.nombre_usuario, "motivo": "usuario_inactivo"},
            modulo="auth",
            usuario_override=usuario.nombre_usuario,
        )
        raise ErrorApi("Tu usuario está inactivo. Contacta al administrador.", 403)
    if usuario.rol is None or not usuario.rol.activo:
        registrar_auditoria(
            "auth.login_fallido",
            resultado="error",
            detalle={"nombre_usuario": usuario.nombre_usuario, "motivo": "rol_inactivo"},
            modulo="auth",
            usuario_override=usuario.nombre_usuario,
        )
        raise ErrorApi("Tu rol está inactivo. Contacta al administrador.", 403)

    usuario.ultimo_acceso = datetime.now(timezone.utc)
    db.session.commit()
    token = create_access_token(identity=str(usuario.id))
    registrar_auditoria(
        "auth.login_exitoso",
        resultado="ok",
        detalle={"rol": usuario.rol.nombre},
        modulo="auth",
        usuario_override=usuario.nombre_usuario,
    )
    return {"access_token": token, "usuario": sesion(usuario)}


@bp.get("/me")
@requiere()
def me():
    return sesion(usuario_actual())


@bp.post("/logout")
@requiere()
def logout():
    db.session.add(TokenRevocado(jti=get_jwt()["jti"]))
    db.session.commit()
    registrar_auditoria("auth.logout", resultado="ok", modulo="auth")
    return {"mensaje": "Sesión cerrada."}


@bp.post("/recuperar")
def recuperar():
    """'¿Olvidaste tu contraseña?': deja la solicitud para que el administrador
    asigne una contraseña nueva. La respuesta es la misma exista o no el usuario."""
    v = Validador()
    v.texto("nombre_usuario")
    datos = v.validar()
    usuario = Usuario.query.filter(
        db.func.lower(Usuario.nombre_usuario) == datos["nombre_usuario"].lower()
    ).first()
    if usuario is not None and usuario.activo:
        usuario.solicita_restablecer = True
        db.session.commit()
        registrar_auditoria(
            "auth.recuperar_solicitado",
            resultado="ok",
            modulo="auth",
            usuario_override=usuario.nombre_usuario,
        )
    return {
        "mensaje": "Si el usuario existe, el administrador recibirá la solicitud y te "
        "proporcionará una contraseña nueva."
    }


@bp.post("/cambiar-password")
@requiere()
def cambiar_password():
    v = Validador()
    v.texto("password_actual")
    v.texto("password_nuevo", min_len=8, max_len=128)
    datos = v.validar()
    usuario = usuario_actual()
    if not usuario.check_password(datos["password_actual"]):
        registrar_auditoria("auth.cambiar_password", resultado="error", modulo="auth")
        raise ErrorApi("La contraseña actual no es correcta.", 422)
    usuario.set_password(datos["password_nuevo"])
    usuario.solicita_restablecer = False
    db.session.commit()
    registrar_auditoria("auth.cambiar_password", resultado="ok", modulo="auth")
    return {"mensaje": "Contraseña actualizada."}

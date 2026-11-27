"""Errores de la API y su conversión a respuestas JSON."""
from flask import jsonify
from werkzeug.exceptions import HTTPException

from ..extensions import db, jwt


class ErrorApi(Exception):
    """Error de negocio con código HTTP. `errores` detalla campos inválidos."""

    codigo = 400

    def __init__(self, mensaje, codigo=None, errores=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        if codigo:
            self.codigo = codigo
        self.errores = errores or {}


class ErrorValidacion(ErrorApi):
    codigo = 422

    def __init__(self, errores):
        super().__init__("Revisa los datos capturados.", errores=errores)


def respuesta_error(mensaje, codigo, errores=None):
    cuerpo = {"error": mensaje}
    if errores:
        cuerpo["errores"] = errores
    return jsonify(cuerpo), codigo


def registrar_manejadores(app):
    @app.errorhandler(ErrorApi)
    def _error_api(e):
        db.session.rollback()
        return respuesta_error(e.mensaje, e.codigo, e.errores)

    @app.errorhandler(HTTPException)
    def _error_http(e):
        mensajes = {
            400: "Solicitud inválida.",
            403: "No tienes permiso para realizar esta acción.",
            404: "Recurso no encontrado.",
            405: "Método no permitido.",
        }
        return respuesta_error(mensajes.get(e.code, e.description), e.code)

    @app.errorhandler(Exception)
    def _error_interno(e):
        from .observabilidad import registrar_error_interno

        db.session.rollback()
        app.logger.exception(e)
        registrar_error_interno(e)
        return respuesta_error("Ocurrió un error inesperado en el servidor.", 500)

    # Mensajes de autenticación JWT en español
    @jwt.unauthorized_loader
    def _sin_token(_motivo):
        return respuesta_error("Inicia sesión para continuar.", 401)

    @jwt.invalid_token_loader
    def _token_invalido(_motivo):
        return respuesta_error("La sesión no es válida. Inicia sesión de nuevo.", 401)

    @jwt.expired_token_loader
    def _token_expirado(_cabecera, _datos):
        return respuesta_error("La sesión expiró. Inicia sesión de nuevo.", 401)

    @jwt.revoked_token_loader
    def _token_revocado(_cabecera, _datos):
        return respuesta_error("La sesión fue cerrada. Inicia sesión de nuevo.", 401)

    @jwt.token_in_blocklist_loader
    def _revisar_revocado(_cabecera, datos):
        from ..models import TokenRevocado

        return TokenRevocado.query.filter_by(jti=datos["jti"]).first() is not None

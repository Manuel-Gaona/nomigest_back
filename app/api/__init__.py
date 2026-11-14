"""Registro de los blueprints de la API: un archivo por módulo.

Para agregar un módulo nuevo cree `app/api/<modulo>.py` con un `bp = Blueprint(...)`
y agréguelo a la lista BLUEPRINTS.
"""
from . import (
    aclaraciones,
    auth,
    conceptos,
    configuracion,
    departamentos,
    empleados,
    festivos,
    general,
    horarios,
    incidencias,
    infonavit,
    movimientos,
    nomina,
    periodos,
    portal,
    recibos,
    roles,
    solicitudes,
    tablero,
    usuarios,
)

BLUEPRINTS = [
    (general.bp, "/api"),
    (auth.bp, "/api/auth"),
    (usuarios.bp, "/api/usuarios"),
    (roles.bp, "/api/roles"),
    (empleados.bp, "/api/empleados"),
    (departamentos.bp, "/api/departamentos"),
    (horarios.bp, "/api/horarios"),
    (periodos.bp, "/api/periodos"),
    (conceptos.bp, "/api/conceptos"),
    (festivos.bp, "/api/festivos"),
    (movimientos.bp, "/api/movimientos"),
    (infonavit.bp, "/api/infonavit"),
    (solicitudes.bp, "/api/solicitudes"),
    (incidencias.bp, "/api/incidencias"),
    (nomina.bp, "/api/nomina"),
    (recibos.bp, "/api/recibos"),
    (aclaraciones.bp, "/api/aclaraciones"),
    (portal.bp, "/api/portal"),
    (configuracion.bp, "/api/configuracion"),
    (tablero.bp, "/api/tablero"),
]


def registrar_blueprints(app):
    for blueprint, prefijo in BLUEPRINTS:
        app.register_blueprint(blueprint, url_prefix=prefijo)

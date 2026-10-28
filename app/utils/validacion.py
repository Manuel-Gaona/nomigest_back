"""Validación sencilla del cuerpo JSON de las peticiones.

Ejemplo:
    v = Validador(request.get_json(), crear=True)
    v.texto("nombre", max_len=120)
    v.decimal("monto", mayor_que=0)
    datos = v.validar()          # lanza ErrorValidacion si algo falla
    for campo, valor in datos.items():
        setattr(objeto, campo, valor)

Con crear=False (modificación) solo se validan y devuelven los campos enviados;
así PUT funciona como actualización parcial.
"""
from datetime import date, time
from decimal import Decimal, InvalidOperation

from flask import request

from .errores import ErrorApi, ErrorValidacion

_FALTA = object()


def cuerpo_json():
    datos = request.get_json(silent=True)
    if datos is None:
        return {}
    if not isinstance(datos, dict):
        raise ErrorApi("Se esperaba un objeto JSON.")
    return datos


class Validador:
    def __init__(self, datos=None, crear=True):
        self.datos = cuerpo_json() if datos is None else datos
        self.crear = crear
        self.errores = {}
        self.limpios = {}

    # -- utilidades ----------------------------------------------------
    def _crudo(self, campo, requerido):
        if campo not in self.datos:
            if requerido and self.crear:
                self.errores[campo] = "Campo obligatorio."
            return _FALTA
        valor = self.datos[campo]
        if isinstance(valor, str):
            valor = valor.strip()
        if valor in (None, ""):
            if requerido:
                self.errores[campo] = "Campo obligatorio."
                return _FALTA
            self.limpios[campo] = None
            return _FALTA
        return valor

    def _guardar(self, campo, valor):
        self.limpios[campo] = valor
        return valor

    def error(self, campo, mensaje):
        self.errores[campo] = mensaje

    def validar(self):
        if self.errores:
            raise ErrorValidacion(self.errores)
        return self.limpios

    # -- tipos -----------------------------------------------------------
    def texto(self, campo, requerido=True, max_len=None, min_len=None, mayusculas=False):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        valor = str(valor)
        if min_len and len(valor) < min_len:
            return self.error(campo, f"Debe tener al menos {min_len} caracteres.")
        if max_len and len(valor) > max_len:
            return self.error(campo, f"Máximo {max_len} caracteres.")
        return self._guardar(campo, valor.upper() if mayusculas else valor)

    def entero(self, campo, requerido=True, minimo=None, maximo=None):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        try:
            valor = int(valor)
        except (TypeError, ValueError):
            return self.error(campo, "Debe ser un número entero.")
        if minimo is not None and valor < minimo:
            return self.error(campo, f"Debe ser mayor o igual a {minimo}.")
        if maximo is not None and valor > maximo:
            return self.error(campo, f"Debe ser menor o igual a {maximo}.")
        return self._guardar(campo, valor)

    def decimal(self, campo, requerido=True, minimo=None, mayor_que=None, maximo=None):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        try:
            valor = Decimal(str(valor))
        except (InvalidOperation, ValueError):
            return self.error(campo, "Debe ser un valor numérico.")
        if not valor.is_finite():
            return self.error(campo, "Debe ser un valor numérico.")
        if mayor_que is not None and valor <= mayor_que:
            return self.error(campo, f"Debe ser mayor a {mayor_que}.")
        if minimo is not None and valor < minimo:
            return self.error(campo, f"Debe ser mayor o igual a {minimo}.")
        if maximo is not None and valor > maximo:
            return self.error(campo, f"Debe ser menor o igual a {maximo}.")
        return self._guardar(campo, valor)

    def booleano(self, campo, requerido=False):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        if isinstance(valor, bool):
            return self._guardar(campo, valor)
        if str(valor).lower() in ("1", "true", "si", "sí"):
            return self._guardar(campo, True)
        if str(valor).lower() in ("0", "false", "no"):
            return self._guardar(campo, False)
        return self.error(campo, "Debe ser verdadero o falso.")

    def fecha(self, campo, requerido=True):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        try:
            return self._guardar(campo, date.fromisoformat(str(valor)[:10]))
        except ValueError:
            return self.error(campo, "Fecha inválida (use AAAA-MM-DD).")

    def hora(self, campo, requerido=True):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        try:
            return self._guardar(campo, time.fromisoformat(str(valor)[:5]))
        except ValueError:
            return self.error(campo, "Hora inválida (use HH:MM).")

    def opcion(self, campo, opciones, requerido=True):
        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        if valor not in opciones:
            return self.error(campo, "Opción no válida.")
        return self._guardar(campo, valor)

    def referencia(self, campo, modelo, requerido=True, solo_activos=True):
        """Valida que exista el registro `modelo` con ese id (y que esté activo)."""
        from ..extensions import db

        valor = self._crudo(campo, requerido)
        if valor is _FALTA:
            return None
        try:
            registro = db.session.get(modelo, int(valor))
        except (TypeError, ValueError):
            registro = None
        if registro is None:
            return self.error(campo, "El registro seleccionado no existe.")
        if solo_activos and getattr(registro, "activo", True) is False:
            return self.error(campo, "El registro seleccionado está inactivo.")
        self._guardar(campo, registro.id)
        return registro

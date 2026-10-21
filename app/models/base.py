from datetime import date, datetime, time, timezone
from decimal import Decimal

from ..extensions import db


def ahora():
    return datetime.now(timezone.utc)


def serializar(valor):
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, datetime):
        return valor.isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, time):
        return valor.strftime("%H:%M")
    return valor


class ModeloBase(db.Model):
    __abstract__ = True

    id = db.Column(db.Integer, primary_key=True)
    creado_en = db.Column(db.DateTime, default=ahora)
    actualizado_en = db.Column(db.DateTime, default=ahora, onupdate=ahora)

    # Columnas que nunca se devuelven en la API
    OCULTOS = ()

    def to_dict(self, excluir=()):
        ocultos = set(excluir) | set(self.OCULTOS)
        return {
            c.name: serializar(getattr(self, c.name))
            for c in self.__table__.columns
            if c.name not in ocultos
        }

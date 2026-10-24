from ..extensions import db
from .base import ModeloBase

TIPOS_DESCUENTO_INFONAVIT = {
    "porcentaje": "Porcentaje del SBC",
    "cuota_fija": "Cuota fija mensual",
    "factor_uma": "Factor de descuento (veces UMA)",
}


class Movimiento(ModeloBase):
    """Percepción o deducción capturada a un empleado (bono, préstamo, horas extra...).

    Si es recurrente se aplica en todas las nóminas ordinarias; si no, solo en su periodo.
    """

    __tablename__ = "movimientos"

    empleado_id = db.Column(db.Integer, db.ForeignKey("empleados.id"), nullable=False, index=True)
    concepto_id = db.Column(db.Integer, db.ForeignKey("conceptos.id"), nullable=False)
    periodo_id = db.Column(db.Integer, db.ForeignKey("periodos.id"))
    recurrente = db.Column(db.Boolean, nullable=False, default=False)
    cantidad = db.Column(db.Numeric(10, 2), nullable=False, default=1)
    # Importe unitario (o porcentaje si el concepto es de tipo porcentaje)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    descripcion = db.Column(db.String(200))
    activo = db.Column(db.Boolean, nullable=False, default=True)

    empleado = db.relationship("Empleado")
    concepto = db.relationship("Concepto")
    periodo = db.relationship("Periodo")

    def to_dict(self):
        datos = super().to_dict()
        datos["tipo"] = self.concepto.tipo
        datos["concepto"] = self.concepto.nombre
        datos["tipo_calculo"] = self.concepto.tipo_calculo
        datos["empleado"] = self.empleado.nombre_completo
        datos["periodo"] = self.periodo.nombre if self.periodo else None
        return datos


class CreditoInfonavit(ModeloBase):
    __tablename__ = "creditos_infonavit"

    empleado_id = db.Column(db.Integer, db.ForeignKey("empleados.id"), nullable=False, index=True)
    numero_credito = db.Column(db.String(20), nullable=False)
    tipo_descuento = db.Column(db.String(12), nullable=False)
    valor_descuento = db.Column(db.Numeric(10, 4), nullable=False)
    fecha_inicio = db.Column(db.Date, nullable=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)

    empleado = db.relationship("Empleado")

    def to_dict(self):
        datos = super().to_dict()
        datos["empleado"] = self.empleado.nombre_completo
        datos["tipo_descuento_nombre"] = TIPOS_DESCUENTO_INFONAVIT.get(self.tipo_descuento)
        return datos

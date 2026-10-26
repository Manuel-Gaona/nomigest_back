from ..extensions import db
from .base import ModeloBase, serializar

TIPOS_NOMINA = ["ordinaria", "aguinaldo"]
ESTADOS_NOMINA = ["abierta", "cerrada"]
# calculado: solo lo ve RH · publicado: el empleado lo consulta · firmado: el empleado
# dio su conformidad con PIN y ya no puede modificarse.
ESTADOS_RECIBO = ["calculado", "publicado", "firmado"]


class Nomina(ModeloBase):
    """Una nómina por periodo y tipo; se crea al calcular el primer recibo."""

    __tablename__ = "nominas"
    __table_args__ = (db.UniqueConstraint("periodo_id", "tipo"),)

    periodo_id = db.Column(db.Integer, db.ForeignKey("periodos.id"), nullable=False)
    tipo = db.Column(db.String(10), nullable=False, default="ordinaria")
    estado = db.Column(db.String(10), nullable=False, default="abierta")
    fecha_calculo = db.Column(db.DateTime)
    num_empleados = db.Column(db.Integer, nullable=False, default=0)
    total_percepciones = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    total_deducciones = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    total_neto = db.Column(db.Numeric(14, 2), nullable=False, default=0)

    periodo = db.relationship("Periodo")
    recibos = db.relationship(
        "Recibo", back_populates="nomina", cascade="all, delete-orphan", order_by="Recibo.id"
    )

    def contar(self, estado):
        return sum(1 for r in self.recibos if r.estado == estado)

    def to_dict(self):
        datos = super().to_dict()
        datos["periodo"] = self.periodo.nombre
        datos["tipo_periodo"] = self.periodo.tipo_periodo
        datos["num_publicados"] = self.contar("publicado")
        datos["num_firmados"] = self.contar("firmado")
        return datos


class Recibo(ModeloBase):
    __tablename__ = "recibos"
    __table_args__ = (db.UniqueConstraint("nomina_id", "empleado_id"),)
    OCULTOS = ("firma_hash",)

    nomina_id = db.Column(db.Integer, db.ForeignKey("nominas.id"), nullable=False, index=True)
    empleado_id = db.Column(db.Integer, db.ForeignKey("empleados.id"), nullable=False, index=True)
    estado = db.Column(db.String(10), nullable=False, default="calculado")
    editado = db.Column(db.Boolean, nullable=False, default=False)
    salario_diario = db.Column(db.Numeric(12, 2), nullable=False)
    sdi = db.Column(db.Numeric(12, 2), nullable=False)
    dias_periodo = db.Column(db.Numeric(8, 2), nullable=False, default=0)
    dias_pagados = db.Column(db.Numeric(8, 2), nullable=False, default=0)
    dias_cotizados = db.Column(db.Numeric(8, 2), nullable=False, default=0)
    faltas = db.Column(db.Integer, nullable=False, default=0)
    dias_incapacidad = db.Column(db.Integer, nullable=False, default=0)
    dias_vacaciones = db.Column(db.Integer, nullable=False, default=0)
    dias_permiso_sin_goce = db.Column(db.Integer, nullable=False, default=0)
    total_gravado = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_exento = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_percepciones = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_deducciones = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    isr_causado = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    subsidio_causado = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    subsidio_aplicado = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    neto = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    publicado_en = db.Column(db.DateTime)
    firmado_en = db.Column(db.DateTime)
    # Huella SHA-256 del contenido del recibo al momento de la firma
    firma_hash = db.Column(db.String(64))

    nomina = db.relationship("Nomina", back_populates="recibos")
    empleado = db.relationship("Empleado")
    detalles = db.relationship(
        "DetalleRecibo", back_populates="recibo", cascade="all, delete-orphan", order_by="DetalleRecibo.id"
    )
    aclaraciones = db.relationship(
        "Aclaracion", back_populates="recibo", cascade="all, delete-orphan", order_by="Aclaracion.id.desc()"
    )

    @property
    def percepciones(self):
        return [d for d in self.detalles if d.tipo == "percepcion"]

    @property
    def deducciones(self):
        return [d for d in self.detalles if d.tipo == "deduccion"]

    @property
    def editable(self):
        return self.estado != "firmado" and self.nomina.estado != "cerrada"

    @property
    def aclaraciones_pendientes(self):
        return sum(1 for a in self.aclaraciones if a.estado == "pendiente")

    def resumen(self):
        """Datos para listados (sin desglose)."""
        datos = super().to_dict()
        datos["empleado"] = self.empleado.nombre_completo
        datos["numero_empleado"] = self.empleado.numero_empleado
        datos["periodo"] = self.nomina.periodo.nombre
        datos["periodo_id"] = self.nomina.periodo_id
        datos["tipo_nomina"] = self.nomina.tipo
        datos["fecha_pago"] = serializar(self.nomina.periodo.fecha_pago)
        datos["editable"] = self.editable
        datos["aclaraciones_pendientes"] = self.aclaraciones_pendientes
        datos["firmado"] = self.estado == "firmado"
        return datos

    def to_dict(self):
        datos = self.resumen()
        datos["departamento"] = self.empleado.departamento.nombre if self.empleado.departamento else None
        datos["percepciones"] = [d.to_dict() for d in self.percepciones]
        datos["deducciones"] = [d.to_dict() for d in self.deducciones]
        datos["aclaraciones"] = [a.to_dict() for a in self.aclaraciones]
        return datos


class DetalleRecibo(ModeloBase):
    __tablename__ = "detalles_recibo"

    recibo_id = db.Column(db.Integer, db.ForeignKey("recibos.id"), nullable=False, index=True)
    concepto_id = db.Column(db.Integer, db.ForeignKey("conceptos.id"))
    codigo = db.Column(db.String(20))  # código de sistema del concepto (SUELDO, ISR, ...)
    tipo = db.Column(db.String(12), nullable=False)
    clave = db.Column(db.String(10), nullable=False)
    clave_sat = db.Column(db.String(3))
    nombre = db.Column(db.String(120), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    gravado = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    exento = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    importe = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    recibo = db.relationship("Recibo", back_populates="detalles")

    def to_dict(self):
        return super().to_dict(excluir=("creado_en", "actualizado_en"))


class Aclaracion(ModeloBase):
    """Duda del empleado sobre su recibo ("Tengo dudas"), atendida por RH."""

    __tablename__ = "aclaraciones"

    recibo_id = db.Column(db.Integer, db.ForeignKey("recibos.id"), nullable=False, index=True)
    mensaje = db.Column(db.Text, nullable=False)
    estado = db.Column(db.String(10), nullable=False, default="pendiente")  # pendiente / atendida
    respuesta = db.Column(db.Text)
    atendida_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    atendida_en = db.Column(db.DateTime)

    recibo = db.relationship("Recibo", back_populates="aclaraciones")
    atendida_por = db.relationship("Usuario")

    def to_dict(self):
        datos = super().to_dict()
        datos["empleado"] = self.recibo.empleado.nombre_completo
        datos["periodo"] = self.recibo.nomina.periodo.nombre
        datos["neto"] = serializar(self.recibo.neto)
        datos["atendida_por"] = self.atendida_por.nombre_usuario if self.atendida_por else None
        return datos

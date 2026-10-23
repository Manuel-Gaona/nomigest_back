from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from .base import ModeloBase


class Empleado(ModeloBase):
    __tablename__ = "empleados"
    OCULTOS = ("pin_hash",)

    numero_empleado = db.Column(db.String(20), nullable=False, unique=True)
    nombre = db.Column(db.String(80), nullable=False)
    apellido_paterno = db.Column(db.String(80), nullable=False)
    apellido_materno = db.Column(db.String(80))
    rfc = db.Column(db.String(13))
    curp = db.Column(db.String(18))
    nss = db.Column(db.String(11))
    email = db.Column(db.String(120))
    telefono = db.Column(db.String(20))
    puesto = db.Column(db.String(120))

    departamento_id = db.Column(db.Integer, db.ForeignKey("departamentos.id"), nullable=False)
    horario_id = db.Column(db.Integer, db.ForeignKey("horarios.id"), nullable=False)
    fecha_ingreso = db.Column(db.Date, nullable=False)
    fecha_baja = db.Column(db.Date)
    periodicidad_pago = db.Column(db.String(12), nullable=False, default="quincenal")
    salario_diario = db.Column(db.Numeric(12, 2), nullable=False)
    # Si se deja vacío se calcula con el factor de integración (aguinaldo + prima vacacional)
    sdi = db.Column(db.Numeric(12, 2))

    # Cuenta con la que el empleado entra al portal (consulta y firma de recibos)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), unique=True)
    pin_hash = db.Column(db.String(256))
    activo = db.Column(db.Boolean, nullable=False, default=True)

    departamento = db.relationship("Departamento")
    horario = db.relationship("Horario")
    usuario = db.relationship("Usuario", back_populates="empleado")

    @property
    def nombre_completo(self):
        partes = [self.nombre, self.apellido_paterno, self.apellido_materno]
        return " ".join(p for p in partes if p)

    def set_pin(self, pin):
        self.pin_hash = generate_password_hash(pin)

    def check_pin(self, pin):
        return bool(self.pin_hash) and check_password_hash(self.pin_hash, pin)

    def to_dict(self):
        datos = super().to_dict()
        datos["nombre_completo"] = self.nombre_completo
        datos["departamento"] = self.departamento.nombre if self.departamento else None
        datos["horario"] = str(self.horario) if self.horario else None
        datos["usuario"] = self.usuario.nombre_usuario if self.usuario else None
        datos["tiene_pin"] = bool(self.pin_hash)
        return datos

    def __str__(self):
        return f"{self.numero_empleado} - {self.nombre_completo}"

from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from .base import ModeloBase, ahora

# Privilegios de la aplicación (clave, nombre, descripción). Cada clave
# habilita un grupo de pantallas en la app y de endpoints en la API.
PRIVILEGIOS = [
    ("usuarios", "Catálogo de usuarios y roles", "Alta, baja y modificación de usuarios; configuración de roles."),
    ("empleados", "Catálogo de empleados", "Alta, baja y modificación de empleados."),
    ("catalogos", "Catálogos generales", "Departamentos, horarios, periodos, conceptos y días festivos."),
    ("percepciones", "Alta de percepciones y bonos", "Registrar bonos y pagos extra a los empleados."),
    ("deducciones", "Registro de deducciones e ISR", "Deducciones, préstamos y créditos Infonavit."),
    ("nomina", "Módulo de nómina", "Calcular, editar, cerrar y reabrir nóminas."),
    ("recibos", "Generación de recibos de pago", "Publicar recibos y atender aclaraciones."),
    ("vacaciones", "Vacaciones y permisos", "Registrar, aprobar y rechazar solicitudes."),
    ("incidencias", "Faltas e incapacidades", "Registrar faltas e incapacidades."),
    ("configuracion", "Configuración fiscal", "Datos de la empresa, parámetros fiscales y tarifa de ISR."),
    ("portal", "Portal del empleado", "Consultar y firmar sus recibos; solicitar vacaciones."),
]

ROL_ADMIN = "Administrador"

rol_privilegios = db.Table(
    "rol_privilegios",
    db.Column("rol_id", db.Integer, db.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    db.Column("privilegio_id", db.Integer, db.ForeignKey("privilegios.id", ondelete="CASCADE"), primary_key=True),
)


class Privilegio(db.Model):
    __tablename__ = "privilegios"

    id = db.Column(db.Integer, primary_key=True)
    clave = db.Column(db.String(40), nullable=False, unique=True)
    nombre = db.Column(db.String(120), nullable=False)
    descripcion = db.Column(db.String(250))
    orden = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {"id": self.id, "clave": self.clave, "nombre": self.nombre, "descripcion": self.descripcion}


class Rol(ModeloBase):
    __tablename__ = "roles"

    nombre = db.Column(db.String(60), nullable=False, unique=True)
    descripcion = db.Column(db.String(250))
    # El rol de sistema (Administrador) siempre conserva todos los privilegios
    es_sistema = db.Column(db.Boolean, nullable=False, default=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)

    privilegios = db.relationship("Privilegio", secondary=rol_privilegios, order_by="Privilegio.orden")

    @property
    def claves(self):
        if self.es_sistema:
            return [p[0] for p in PRIVILEGIOS]
        return [p.clave for p in self.privilegios]

    def to_dict(self):
        datos = super().to_dict()
        datos["privilegios"] = self.claves
        return datos

    def __str__(self):
        return self.nombre


class Usuario(ModeloBase):
    __tablename__ = "usuarios"
    OCULTOS = ("password_hash",)

    nombre_usuario = db.Column(db.String(60), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    rol_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)
    # Se marca cuando el usuario pulsa "¿Olvidaste tu contraseña?"; el administrador
    # asigna una nueva contraseña y la marca se limpia.
    solicita_restablecer = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    ultimo_acceso = db.Column(db.DateTime)

    rol = db.relationship("Rol")
    empleado = db.relationship("Empleado", back_populates="usuario", uselist=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def privilegios(self):
        return set(self.rol.claves) if self.rol and self.rol.activo else set()

    def tiene(self, *claves):
        return bool(self.privilegios & set(claves))

    def to_dict(self):
        datos = super().to_dict()
        datos["rol"] = self.rol.nombre if self.rol else None
        datos["empleado_id"] = self.empleado.id if self.empleado else None
        datos["empleado"] = self.empleado.nombre_completo if self.empleado else None
        return datos

    def __str__(self):
        return self.nombre_usuario


class TokenRevocado(db.Model):
    """Tokens JWT invalidados al cerrar sesión."""

    __tablename__ = "tokens_revocados"

    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(36), nullable=False, unique=True, index=True)
    creado_en = db.Column(db.DateTime, default=ahora)

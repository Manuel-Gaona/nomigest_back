from ..extensions import db
from .base import ModeloBase

TIPOS_SOLICITUD = {
    "vacaciones": "Vacaciones",
    "permiso_con_goce": "Permiso con goce",
    "permiso_sin_goce": "Permiso sin goce",
}
ESTADOS_SOLICITUD = ["pendiente", "aprobado", "rechazado"]

TIPOS_INCIDENCIA = {"falta": "Falta", "incapacidad": "Incapacidad"}
TIPOS_INCAPACIDAD = {
    "01": "Riesgo de trabajo",
    "02": "Enfermedad en general",
    "03": "Maternidad",
}


class Solicitud(ModeloBase):
    """Solicitud de vacaciones o permiso. Se crea Pendiente y RH la aprueba o rechaza."""

    __tablename__ = "solicitudes"

    empleado_id = db.Column(db.Integer, db.ForeignKey("empleados.id"), nullable=False, index=True)
    tipo = db.Column(db.String(20), nullable=False)
    fecha_inicial = db.Column(db.Date, nullable=False)
    fecha_final = db.Column(db.Date, nullable=False)
    dias = db.Column(db.Integer, nullable=False, default=0)  # días hábiles
    motivo = db.Column(db.String(250))
    estado = db.Column(db.String(10), nullable=False, default="pendiente")
    comentario_resolucion = db.Column(db.String(250))
    resuelto_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    resuelto_en = db.Column(db.DateTime)

    empleado = db.relationship("Empleado")
    resuelto_por = db.relationship("Usuario")

    def to_dict(self):
        datos = super().to_dict()
        datos["empleado"] = self.empleado.nombre_completo
        datos["tipo_nombre"] = TIPOS_SOLICITUD.get(self.tipo, self.tipo)
        datos["resuelto_por"] = self.resuelto_por.nombre_usuario if self.resuelto_por else None
        return datos


class Incidencia(ModeloBase):
    """Faltas e incapacidades: reducen los días pagados en la nómina."""

    __tablename__ = "incidencias"

    empleado_id = db.Column(db.Integer, db.ForeignKey("empleados.id"), nullable=False, index=True)
    tipo = db.Column(db.String(12), nullable=False)
    fecha_inicial = db.Column(db.Date, nullable=False)
    fecha_final = db.Column(db.Date, nullable=False)
    dias = db.Column(db.Integer, nullable=False)
    justificada = db.Column(db.Boolean, nullable=False, default=False)  # solo faltas
    folio = db.Column(db.String(20))  # folio IMSS de la incapacidad
    tipo_incapacidad = db.Column(db.String(2))
    observaciones = db.Column(db.String(250))

    empleado = db.relationship("Empleado")

    def to_dict(self):
        datos = super().to_dict()
        datos["empleado"] = self.empleado.nombre_completo
        datos["tipo_nombre"] = TIPOS_INCIDENCIA.get(self.tipo, self.tipo)
        datos["tipo_incapacidad_nombre"] = TIPOS_INCAPACIDAD.get(self.tipo_incapacidad)
        return datos

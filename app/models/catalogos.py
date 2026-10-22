from ..extensions import db
from .base import ModeloBase

PERIODICIDADES = ["semanal", "catorcenal", "quincenal", "mensual"]
ESTADOS_PERIODO = ["abierto", "cerrado"]
TIPOS_CONCEPTO = ["percepcion", "deduccion"]
TIPOS_CALCULO = ["importe", "porcentaje", "horas_extra"]
# Fracciones del art. 110 LFT que permiten descontar del salario
FRACCIONES_ART110 = {
    "I": "Deudas con el patrón (anticipos, préstamos, pagos en exceso)",
    "II": "Renta de habitación (art. 151)",
    "III": "Crédito Infonavit",
    "IV": "Cajas de ahorro y cooperativas",
    "V": "Pensión alimenticia (orden judicial)",
    "VI": "Cuotas sindicales",
    "VII": "Crédito Fonacot",
}
ZONAS_SALARIO = ["general", "frontera"]


class Departamento(ModeloBase):
    __tablename__ = "departamentos"

    nombre = db.Column(db.String(120), nullable=False, unique=True)
    descripcion = db.Column(db.String(250))
    activo = db.Column(db.Boolean, nullable=False, default=True)

    def __str__(self):
        return self.nombre


class Horario(ModeloBase):
    __tablename__ = "horarios"

    nombre_turno = db.Column(db.String(80), nullable=False)
    hora_entrada = db.Column(db.Time, nullable=False)
    hora_salida = db.Column(db.Time, nullable=False)
    horas_jornada = db.Column(db.Numeric(4, 2), nullable=False, default=8)
    # Días ISO separados por coma: 1=lunes ... 7=domingo
    dias_laborales = db.Column(db.String(20), nullable=False, default="1,2,3,4,5")
    activo = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def dias_iso(self):
        return {int(d) for d in self.dias_laborales.split(",") if d.strip().isdigit()}

    def to_dict(self):
        datos = super().to_dict()
        datos["nombre"] = str(self)
        return datos

    def __str__(self):
        return f"{self.nombre_turno} ({self.hora_entrada:%H:%M} - {self.hora_salida:%H:%M})"


class Periodo(ModeloBase):
    __tablename__ = "periodos"
    __table_args__ = (db.UniqueConstraint("tipo_periodo", "ejercicio", "numero"),)

    tipo_periodo = db.Column(db.String(12), nullable=False)
    ejercicio = db.Column(db.Integer, nullable=False)
    numero = db.Column(db.Integer, nullable=False)
    fecha_inicial = db.Column(db.Date, nullable=False)
    fecha_final = db.Column(db.Date, nullable=False)
    fecha_pago = db.Column(db.Date, nullable=False)
    dias_pago = db.Column(db.Integer, nullable=False)
    estado = db.Column(db.String(10), nullable=False, default="abierto")
    activo = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def nombre(self):
        return (
            f"{self.tipo_periodo.capitalize()} {self.ejercicio}-{self.numero:02d} "
            f"({self.fecha_inicial:%d/%m} al {self.fecha_final:%d/%m/%Y})"
        )

    def to_dict(self):
        datos = super().to_dict()
        datos["nombre"] = self.nombre
        return datos

    def __str__(self):
        return self.nombre


class Concepto(ModeloBase):
    __tablename__ = "conceptos"

    clave = db.Column(db.String(10), nullable=False, unique=True)
    nombre = db.Column(db.String(120), nullable=False)
    tipo = db.Column(db.String(12), nullable=False)
    clave_sat = db.Column(db.String(3))  # c_TipoPercepcion o c_TipoDeduccion
    gravable = db.Column(db.Boolean, nullable=False, default=True)
    tipo_calculo = db.Column(db.String(12), nullable=False, default="importe")
    fraccion_art110 = db.Column(db.String(4))  # solo deducciones
    # Código interno de los conceptos que calcula el sistema (SUELDO, ISR, IMSS...)
    codigo = db.Column(db.String(20), unique=True)
    activo = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def es_sistema(self):
        """Los conceptos de sistema los calcula la nómina; no se capturan a mano."""
        return self.codigo is not None and self.codigo != "HORAS_EXTRA"

    def to_dict(self):
        datos = super().to_dict()
        datos["es_sistema"] = self.es_sistema
        datos["nombre_completo"] = str(self)
        return datos

    def __str__(self):
        return f"{self.clave} - {self.nombre}"


class DiaFestivo(ModeloBase):
    __tablename__ = "dias_festivos"

    fecha = db.Column(db.Date, nullable=False, unique=True)
    descripcion = db.Column(db.String(120), nullable=False)


class ParametroAnual(ModeloBase):
    """Valores fiscales por ejercicio (UMA, salario mínimo, subsidio al empleo)."""

    __tablename__ = "parametros_anuales"

    ejercicio = db.Column(db.Integer, nullable=False, unique=True)
    uma_diaria = db.Column(db.Numeric(10, 2), nullable=False)
    salario_minimo = db.Column(db.Numeric(10, 2), nullable=False)
    salario_minimo_frontera = db.Column(db.Numeric(10, 2), nullable=False)
    subsidio_pct_uma = db.Column(db.Numeric(6, 3), nullable=False)
    subsidio_limite_mensual = db.Column(db.Numeric(12, 2), nullable=False)


class TarifaIsr(ModeloBase):
    """Renglón de la tarifa mensual del art. 96 LISR para un ejercicio."""

    __tablename__ = "tarifas_isr"
    __table_args__ = (db.UniqueConstraint("ejercicio", "limite_inferior"),)

    ejercicio = db.Column(db.Integer, nullable=False, index=True)
    limite_inferior = db.Column(db.Numeric(12, 2), nullable=False)
    cuota_fija = db.Column(db.Numeric(12, 2), nullable=False)
    porcentaje = db.Column(db.Numeric(5, 2), nullable=False)


class Configuracion(ModeloBase):
    """Datos de la empresa y prestaciones (un solo registro)."""

    __tablename__ = "configuracion"

    razon_social = db.Column(db.String(200), nullable=False, default="Mi Empresa S.A. de C.V.")
    rfc = db.Column(db.String(13))
    registro_patronal = db.Column(db.String(20))
    zona_salario = db.Column(db.String(10), nullable=False, default="general")
    dias_aguinaldo = db.Column(db.Integer, nullable=False, default=15)
    prima_vacacional_pct = db.Column(db.Numeric(5, 2), nullable=False, default=25)

    @classmethod
    def actual(cls):
        config = cls.query.first()
        if config is None:
            config = cls()
            db.session.add(config)
            db.session.flush()
        return config

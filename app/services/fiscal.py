"""Cálculos fiscales (México): ISR art. 96 LISR, subsidio al empleo y cuotas obrero IMSS.

Los valores de cada ejercicio se administran en las tablas `parametros_anuales` y
`tarifas_isr` (pantalla de Configuración). Los de este módulo son solo de respaldo y
se cargan con `flask seed`. Deben revisarse cada año contra las publicaciones
oficiales: Anexo 8 de la RMF (tarifa), INEGI (UMA), CONASAMI (salario mínimo) y el
decreto del subsidio al empleo.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
CERO = D("0.00")

# Tarifa mensual art. 96 LISR (Anexo 8 RMF, vigente desde 2023):
# (límite inferior, cuota fija, % sobre excedente del límite inferior)
TARIFA_ISR_MENSUAL_2023 = [
    (D("0.01"), D("0.00"), D("1.92")),
    (D("746.05"), D("14.32"), D("6.40")),
    (D("6332.06"), D("371.83"), D("10.88")),
    (D("11128.02"), D("893.63"), D("16.00")),
    (D("12935.83"), D("1182.88"), D("17.92")),
    (D("15487.72"), D("1640.18"), D("21.36")),
    (D("31236.50"), D("5004.12"), D("23.52")),
    (D("49233.01"), D("9236.89"), D("30.00")),
    (D("93993.91"), D("22665.17"), D("32.00")),
    (D("125325.21"), D("32691.18"), D("34.00")),
    (D("375975.62"), D("117912.32"), D("35.00")),
]

# Días que abarca la tarifa para cada periodicidad (tarifa mensual = 30.4 días)
DIAS_TARIFA = {
    "semanal": D("7"),
    "catorcenal": D("14"),
    "quincenal": D("15.2"),
    "mensual": D("30.4"),
}

# Días de salario que se pagan en cada periodicidad
DIAS_PERIODICIDAD = {"semanal": 7, "catorcenal": 14, "quincenal": 15, "mensual": 30}

PARAMETROS_DEFECTO = {
    2024: dict(
        uma_diaria=D("108.57"),
        salario_minimo=D("248.93"),
        salario_minimo_frontera=D("374.89"),
        subsidio_pct_uma=D("11.82"),
        subsidio_limite_mensual=D("9081.00"),
    ),
    2025: dict(
        uma_diaria=D("113.14"),
        salario_minimo=D("278.80"),
        salario_minimo_frontera=D("419.88"),
        subsidio_pct_uma=D("13.8"),
        subsidio_limite_mensual=D("10171.00"),
    ),
    # VERIFICAR contra el DOF antes de calcular nóminas reales: UMA y salarios
    # mínimos 2026; el subsidio repite los valores de 2025 hasta capturar el decreto.
    2026: dict(
        uma_diaria=D("117.31"),
        salario_minimo=D("315.04"),
        salario_minimo_frontera=D("440.87"),
        subsidio_pct_uma=D("13.8"),
        subsidio_limite_mensual=D("10171.00"),
    ),
}

# Cuotas obrero IMSS (% sobre SBC) - LSS
IMSS_OBRERO_EXCEDENTE_3UMA = D("0.40")  # Enfermedad y maternidad, excedente de 3 UMA
IMSS_OBRERO_SBC = [
    ("Prestaciones en dinero", D("0.25")),
    ("Gastos médicos pensionados", D("0.375")),
    ("Invalidez y vida", D("0.625")),
    ("Cesantía en edad avanzada y vejez", D("1.125")),
]
TOPE_SBC_UMAS = D("25")


def r2(valor):
    return D(valor).quantize(D("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Parametros:
    ejercicio: int
    uma_diaria: Decimal
    salario_minimo: Decimal
    salario_minimo_frontera: Decimal
    subsidio_pct_uma: Decimal
    subsidio_limite_mensual: Decimal

    @property
    def uma_mensual(self):
        return r2(self.uma_diaria * D("30.4"))

    @property
    def subsidio_mensual(self):
        return r2(self.uma_mensual * self.subsidio_pct_uma / 100)

    def salario_minimo_zona(self, zona):
        return self.salario_minimo_frontera if zona == "frontera" else self.salario_minimo


def _mas_cercano(anios, ejercicio):
    anteriores = [a for a in anios if a <= ejercicio]
    return max(anteriores) if anteriores else min(anios)


def obtener_parametros(ejercicio):
    """Parámetros del ejercicio; si no existe se usa el más reciente anterior."""
    from ..models import ParametroAnual

    registro = (
        ParametroAnual.query.filter(ParametroAnual.ejercicio <= ejercicio)
        .order_by(ParametroAnual.ejercicio.desc())
        .first()
    ) or ParametroAnual.query.order_by(ParametroAnual.ejercicio).first()
    if registro:
        return Parametros(
            ejercicio=registro.ejercicio,
            uma_diaria=D(registro.uma_diaria),
            salario_minimo=D(registro.salario_minimo),
            salario_minimo_frontera=D(registro.salario_minimo_frontera),
            subsidio_pct_uma=D(registro.subsidio_pct_uma),
            subsidio_limite_mensual=D(registro.subsidio_limite_mensual),
        )
    anio = _mas_cercano(PARAMETROS_DEFECTO, ejercicio)
    return Parametros(ejercicio=anio, **PARAMETROS_DEFECTO[anio])


def tarifa_isr(ejercicio):
    """Renglones (límite, cuota, %) de la tarifa mensual aplicable al ejercicio."""
    from ..models import TarifaIsr

    anios = [a for (a,) in TarifaIsr.query.with_entities(TarifaIsr.ejercicio).distinct()]
    if not anios:
        return TARIFA_ISR_MENSUAL_2023
    anio = _mas_cercano(anios, ejercicio)
    filas = TarifaIsr.query.filter_by(ejercicio=anio).order_by(TarifaIsr.limite_inferior).all()
    return [(D(f.limite_inferior), D(f.cuota_fija), D(f.porcentaje)) for f in filas]


def calcular_isr(base, dias_tarifa, ejercicio):
    """ISR conforme al art. 96 LISR con la tarifa mensual proporcional a los días."""
    base = D(base)
    if base <= 0:
        return D("0.00")
    factor = D(dias_tarifa) / D("30.4")
    for limite, cuota, tasa in reversed(tarifa_isr(ejercicio)):
        limite_periodo = r2(limite * factor)
        if base >= limite_periodo:
            return r2(cuota * factor + (base - limite_periodo) * tasa / 100)
    return D("0.00")


def calcular_subsidio(base, dias_tarifa, parametros):
    """Subsidio al empleo (esquema vigente desde mayo 2024): monto fijo proporcional
    cuando el ingreso mensual equivalente no rebasa el límite."""
    factor = D(dias_tarifa) / D("30.4")
    if base <= 0 or base > parametros.subsidio_limite_mensual * factor:
        return D("0.00")
    return r2(parametros.subsidio_mensual * factor)


def calcular_imss_obrero(sdi, dias, parametros):
    """Cuotas obrero IMSS sobre el salario base de cotización. Devuelve (total, desglose)."""
    dias = D(dias)
    if dias <= 0:
        return D("0.00"), []
    sbc = min(D(sdi), parametros.uma_diaria * TOPE_SBC_UMAS)
    desglose = []
    excedente = max(D("0"), sbc - parametros.uma_diaria * 3)
    desglose.append(
        ("Enfermedad y maternidad (excedente)", r2(excedente * IMSS_OBRERO_EXCEDENTE_3UMA / 100 * dias))
    )
    for nombre, tasa in IMSS_OBRERO_SBC:
        desglose.append((nombre, r2(sbc * tasa / 100 * dias)))
    return r2(sum(m for _, m in desglose)), desglose


def simular(sueldo_bruto, tipo_periodo, ejercicio, salario_diario=None, zona="general"):
    """Cálculo rápido de ISR, subsidio e IMSS para un sueldo bruto (calculadora)."""
    params = obtener_parametros(ejercicio)
    dias_tarifa = DIAS_TARIFA[tipo_periodo]
    dias = D(DIAS_PERIODICIDAD[tipo_periodo])
    bruto = r2(sueldo_bruto)
    sd = r2(D(salario_diario) if salario_diario else bruto / dias)
    gana_minimo = sd <= params.salario_minimo_zona(zona)

    isr = calcular_isr(bruto, dias_tarifa, ejercicio)
    subsidio = CERO if gana_minimo else min(calcular_subsidio(bruto, dias_tarifa, params), isr)
    isr_retenido = CERO if gana_minimo else isr - subsidio
    imss, desglose = (CERO, []) if gana_minimo else calcular_imss_obrero(sd, dias, params)
    return {
        "ejercicio_parametros": params.ejercicio,
        "sueldo_bruto": float(bruto),
        "salario_diario": float(sd),
        "isr_causado": float(isr),
        "subsidio_aplicado": float(subsidio),
        "isr_retenido": float(isr_retenido),
        "imss": float(imss),
        "imss_desglose": [{"concepto": n, "importe": float(m)} for n, m in desglose],
        "total_deducciones": float(isr_retenido + imss),
        "sueldo_neto": float(bruto - isr_retenido - imss),
        "salario_minimo": gana_minimo,
    }

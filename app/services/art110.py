"""Validación de descuentos al salario conforme al art. 110 de la LFT (RDF0604).

Solo se permiten los descuentos de las fracciones del artículo y, en algunas, con
un tope por periodo de pago:

    I   Deudas con el patrón ......... 30% del excedente del salario mínimo
    II  Renta de habitación .......... 10% del salario
    III Crédito Infonavit ............ 20% del salario
    IV  Cajas de ahorro/cooperativas . 30% del excedente del salario mínimo
    V   Pensión alimenticia .......... sin tope (orden de autoridad)
    VI  Cuotas sindicales ............ sin tope
    VII Crédito Fonacot .............. 20% del salario

Los límites aplicables deben confirmarse con el cliente (ver requerimientos).
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import or_

from ..models import Concepto, Configuracion, CreditoInfonavit, Movimiento
from ..utils.errores import ErrorApi
from .fiscal import DIAS_PERIODICIDAD, obtener_parametros, r2

D = Decimal

# fracción: (porcentaje, base) ; base "salario" o "excedente" del salario mínimo
LIMITES = {
    "I": (D(30), "excedente"),
    "II": (D(10), "salario"),
    "III": (D(20), "salario"),
    "IV": (D(30), "excedente"),
    "VII": (D(20), "salario"),
}


def salario_periodo(empleado):
    return D(empleado.salario_diario) * DIAS_PERIODICIDAD[empleado.periodicidad_pago]


def importe_estimado(empleado, concepto, monto, cantidad=1):
    """Importe por periodo de un movimiento de deducción (para validar topes)."""
    if concepto.tipo_calculo == "porcentaje":
        return r2(salario_periodo(empleado) * D(monto) / 100)
    return r2(D(monto) * D(cantidad))


def importe_infonavit(empleado, tipo_descuento, valor, params=None):
    """Descuento Infonavit estimado para un periodo completo del empleado."""
    params = params or obtener_parametros(date.today().year)
    dias = D(DIAS_PERIODICIDAD[empleado.periodicidad_pago])
    valor = D(valor)
    if tipo_descuento == "porcentaje":
        from .vacaciones import calcular_sdi

        sdi = D(empleado.sdi) if empleado.sdi else calcular_sdi(empleado)
        sbc = min(sdi, params.uma_diaria * 25)
        return r2(sbc * dias * valor / 100)
    if tipo_descuento == "cuota_fija":
        return r2(valor * dias / D("30.4"))
    # factor_uma: veces la UMA diaria por día del periodo
    return r2(valor * params.uma_diaria * dias)


def limite_periodo(empleado, fraccion):
    if fraccion not in LIMITES:
        return None
    porcentaje, base = LIMITES[fraccion]
    if base == "salario":
        return r2(salario_periodo(empleado) * porcentaje / 100)
    params = obtener_parametros(date.today().year)
    zona = Configuracion.actual().zona_salario
    excedente = max(D(0), D(empleado.salario_diario) - params.salario_minimo_zona(zona))
    return r2(excedente * DIAS_PERIODICIDAD[empleado.periodicidad_pago] * porcentaje / 100)


def _acumulado(empleado, fraccion, periodo_id, excluir_movimiento=None, excluir_credito=None):
    """Descuentos ya registrados de la misma fracción que aplican al periodo."""
    total = D(0)
    consulta = (
        Movimiento.query.join(Concepto)
        .filter(
            Movimiento.empleado_id == empleado.id,
            Movimiento.activo.is_(True),
            Concepto.tipo == "deduccion",
            Concepto.fraccion_art110 == fraccion,
            or_(Movimiento.recurrente.is_(True), Movimiento.periodo_id == periodo_id),
        )
    )
    if excluir_movimiento:
        consulta = consulta.filter(Movimiento.id != excluir_movimiento)
    for mov in consulta:
        total += importe_estimado(empleado, mov.concepto, mov.monto, mov.cantidad)
    if fraccion == "III":
        creditos = CreditoInfonavit.query.filter_by(empleado_id=empleado.id, activo=True)
        if excluir_credito:
            creditos = creditos.filter(CreditoInfonavit.id != excluir_credito)
        for c in creditos:
            total += importe_infonavit(empleado, c.tipo_descuento, c.valor_descuento)
    return total


def validar_descuento(empleado, fraccion, importe, periodo_id=None, excluir_movimiento=None,
                      excluir_credito=None):
    """Lanza ErrorApi si el descuento no está permitido o rebasa el tope de su fracción."""
    if not fraccion:
        raise ErrorApi(
            "El concepto no corresponde a ningún caso permitido por el art. 110 LFT. "
            "Asígnale una fracción en el catálogo de conceptos."
        )
    limite = limite_periodo(empleado, fraccion)
    if limite is None:
        return
    total = _acumulado(empleado, fraccion, periodo_id, excluir_movimiento, excluir_credito) + D(importe)
    if total > limite:
        raise ErrorApi(
            f"El descuento excede el límite del art. 110 fracción {fraccion} LFT: "
            f"máximo ${limite:,.2f} por periodo y con este registro serían ${total:,.2f}.",
            422,
        )

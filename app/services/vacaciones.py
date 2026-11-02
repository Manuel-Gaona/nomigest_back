"""Vacaciones (LFT art. 76, reforma 2023), antigüedad, SDI y conteo de días hábiles."""
from datetime import date, timedelta
from decimal import Decimal

from ..models import Configuracion, DiaFestivo, Solicitud
from .fiscal import r2

D = Decimal
DIAS_LABORALES_DEFECTO = {1, 2, 3, 4, 5}


def sumar_anios(fecha, anios):
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:  # 29 de febrero
        return fecha.replace(year=fecha.year + anios, day=28)


def anios_cumplidos(fecha_ingreso, fecha_ref=None):
    fecha_ref = fecha_ref or date.today()
    anios = fecha_ref.year - fecha_ingreso.year
    if sumar_anios(fecha_ingreso, anios) > fecha_ref:
        anios -= 1
    return max(anios, 0)


def dias_vacaciones_por_antiguedad(anios):
    """Días de vacaciones que corresponden al cumplir `anios` años de servicio."""
    if anios <= 0:
        return 0
    if anios <= 5:
        return 10 + 2 * anios
    return 22 + 2 * ((anios - 6) // 5)


def factor_integracion(anios_servicio):
    config = Configuracion.actual()
    dias_vac = dias_vacaciones_por_antiguedad(max(anios_servicio, 1))
    prima = D(config.prima_vacacional_pct) / 100
    return D(1) + D(config.dias_aguinaldo) / D(365) + D(dias_vac) * prima / D(365)


def calcular_sdi(empleado, fecha_ref=None):
    # Durante el año de servicio en curso aplica el derecho de ese año (mínimo 1)
    anios = anios_cumplidos(empleado.fecha_ingreso, fecha_ref) + 1
    return r2(D(empleado.salario_diario) * factor_integracion(anios))


def dias_laborales_empleado(empleado):
    if empleado.horario and empleado.horario.dias_iso:
        return empleado.horario.dias_iso
    return DIAS_LABORALES_DEFECTO


def festivos(inicio, fin):
    filas = DiaFestivo.query.filter(DiaFestivo.fecha >= inicio, DiaFestivo.fecha <= fin).all()
    return {f.fecha for f in filas}


def dias_habiles(empleado, inicio, fin):
    """Días laborables del empleado entre dos fechas, excluyendo festivos."""
    if not inicio or not fin or fin < inicio:
        return 0
    laborales = dias_laborales_empleado(empleado)
    no_laborables = festivos(inicio, fin)
    total, dia = 0, inicio
    while dia <= fin:
        if dia.isoweekday() in laborales and dia not in no_laborables:
            total += 1
        dia += timedelta(days=1)
    return total


def saldo_vacaciones(empleado, fecha_ref=None, excluir_id=None):
    """Saldo del periodo vacacional vigente (desde el último aniversario)."""
    fecha_ref = fecha_ref or date.today()
    anios = anios_cumplidos(empleado.fecha_ingreso, fecha_ref)
    derecho = dias_vacaciones_por_antiguedad(anios)
    inicio_periodo = sumar_anios(empleado.fecha_ingreso, anios)
    consulta = Solicitud.query.filter(
        Solicitud.empleado_id == empleado.id,
        Solicitud.tipo == "vacaciones",
        Solicitud.fecha_inicial >= inicio_periodo,
        Solicitud.estado.in_(("pendiente", "aprobado")),
    )
    if excluir_id:
        consulta = consulta.filter(Solicitud.id != excluir_id)
    registros = consulta.all()
    tomados = sum(s.dias for s in registros if s.estado == "aprobado")
    pendientes = sum(s.dias for s in registros if s.estado == "pendiente")
    return {
        "anios_servicio": anios,
        "inicio_periodo": inicio_periodo.isoformat(),
        "proximo_aniversario": sumar_anios(empleado.fecha_ingreso, anios + 1).isoformat(),
        "dias_derecho": derecho,
        "dias_tomados": tomados,
        "dias_pendientes": pendientes,
        "dias_disponibles": derecho - tomados - pendientes,
    }

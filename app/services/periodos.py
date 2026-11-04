"""Generación de periodos de pago y días festivos de la LFT."""
import calendar
from datetime import date, timedelta

from ..extensions import db
from ..models import DiaFestivo, Periodo
from .fiscal import DIAS_PERIODICIDAD


def _n_lunes(anio, mes, n):
    dia = date(anio, mes, 1)
    while dia.weekday() != 0:
        dia += timedelta(days=1)
    return dia + timedelta(weeks=n - 1)


def festivos_lft(anio):
    """Días de descanso obligatorio, art. 74 LFT."""
    dias = [
        (date(anio, 1, 1), "Año nuevo"),
        (_n_lunes(anio, 2, 1), "Día de la Constitución"),
        (_n_lunes(anio, 3, 3), "Natalicio de Benito Juárez"),
        (date(anio, 5, 1), "Día del Trabajo"),
        (date(anio, 9, 16), "Día de la Independencia"),
        (_n_lunes(anio, 11, 3), "Día de la Revolución"),
        (date(anio, 12, 25), "Navidad"),
    ]
    if (anio - 2024) % 6 == 0:
        dias.append((date(anio, 10, 1), "Transmisión del Poder Ejecutivo Federal"))
    return dias


def cargar_festivos(anio):
    existentes = {f.fecha for f in DiaFestivo.query.all()}
    nuevos = 0
    for fecha, descripcion in festivos_lft(anio):
        if fecha not in existentes:
            db.session.add(DiaFestivo(fecha=fecha, descripcion=descripcion))
            nuevos += 1
    return nuevos


def rangos_periodos(tipo, ejercicio):
    if tipo == "quincenal":
        for mes in range(1, 13):
            ultimo = calendar.monthrange(ejercicio, mes)[1]
            yield date(ejercicio, mes, 1), date(ejercicio, mes, 15), 15
            yield date(ejercicio, mes, 16), date(ejercicio, mes, ultimo), 15
    elif tipo == "mensual":
        for mes in range(1, 13):
            ultimo = calendar.monthrange(ejercicio, mes)[1]
            yield date(ejercicio, mes, 1), date(ejercicio, mes, ultimo), 30
    else:
        paso = DIAS_PERIODICIDAD[tipo]
        inicio = date(ejercicio, 1, 1)
        while inicio.year == ejercicio:
            fin = inicio + timedelta(days=paso - 1)
            yield inicio, fin, paso
            inicio = fin + timedelta(days=1)


def generar_periodos(tipo, ejercicio):
    """Genera los periodos de pago del ejercicio. Devuelve cuántos se crearon."""
    existentes = {
        p.numero for p in Periodo.query.filter_by(tipo_periodo=tipo, ejercicio=ejercicio)
    }
    creados = 0
    for numero, (inicio, fin, dias) in enumerate(rangos_periodos(tipo, ejercicio), start=1):
        if numero in existentes:
            continue
        db.session.add(
            Periodo(
                tipo_periodo=tipo,
                ejercicio=ejercicio,
                numero=numero,
                fecha_inicial=inicio,
                fecha_final=fin,
                fecha_pago=fin,
                dias_pago=dias,
            )
        )
        creados += 1
    return creados


def siguiente_numero(tipo, ejercicio):
    ultimo = (
        db.session.query(db.func.max(Periodo.numero))
        .filter(Periodo.tipo_periodo == tipo, Periodo.ejercicio == ejercicio)
        .scalar()
    )
    return (ultimo or 0) + 1


def periodo_sugerido(tipo, hoy=None):
    """Periodo vigente hoy; si no existe, el primero abierto o el último del tipo."""
    hoy = hoy or date.today()
    consulta = Periodo.query.filter_by(tipo_periodo=tipo, activo=True)
    return (
        consulta.filter(Periodo.fecha_inicial <= hoy, Periodo.fecha_final >= hoy).first()
        or consulta.filter_by(estado="abierto").order_by(Periodo.fecha_inicial).first()
        or consulta.order_by(Periodo.fecha_inicial.desc()).first()
    )

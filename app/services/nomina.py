"""Cálculo de nómina: percepciones, deducciones, ISR, subsidio, IMSS e Infonavit.

Flujo:
    1. Cada periodo tiene una nómina por tipo (ordinaria / aguinaldo).
    2. `calcular_nomina` genera o recalcula los recibos de los empleados elegidos.
    3. RH puede editar cada recibo línea por línea mientras la nómina esté abierta
       y el recibo no esté firmado.
    4. `publicar_recibos` deja el recibo visible para el empleado (RDF0704).
    5. El empleado firma con su PIN (`firmar_recibo`); un recibo firmado ya no cambia.
    6. `cerrar_nomina` bloquea el recálculo y la edición (se puede reabrir).
"""
import hashlib
import json
import math
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import or_

from ..extensions import db
from ..models import (
    Concepto,
    Configuracion,
    CreditoInfonavit,
    DetalleRecibo,
    Empleado,
    Incidencia,
    Movimiento,
    Nomina,
    Recibo,
    Solicitud,
)
from ..utils.errores import ErrorApi
from .art110 import importe_infonavit
from .fiscal import (
    DIAS_TARIFA,
    calcular_imss_obrero,
    calcular_isr,
    calcular_subsidio,
    obtener_parametros,
    r2,
)
from .vacaciones import calcular_sdi, dias_habiles

D = Decimal
CERO = D("0.00")
CODIGOS_IMPUESTOS = ("ISR", "IMSS")

# Respaldo por si se borró algún concepto de sistema: clave, nombre, tipo, clave SAT
NOMBRES_SISTEMA = {
    "SUELDO": ("P001", "Sueldo", "percepcion", "001"),
    "VACACIONES": ("P002", "Vacaciones", "percepcion", "001"),
    "PRIMA_VAC": ("P003", "Prima vacacional", "percepcion", "021"),
    "AGUINALDO": ("P004", "Aguinaldo", "percepcion", "002"),
    "ISR": ("D001", "ISR", "deduccion", "002"),
    "IMSS": ("D002", "Cuotas IMSS", "deduccion", "001"),
    "INFONAVIT": ("D003", "Crédito Infonavit", "deduccion", "010"),
}


class ErrorNomina(ErrorApi):
    codigo = 409


def traslape(a_ini, a_fin, b_ini, b_fin):
    ini, fin = max(a_ini, b_ini), min(a_fin, b_fin)
    return (ini, fin) if ini <= fin else None


def conceptos_sistema():
    return {c.codigo: c for c in Concepto.query.filter(Concepto.codigo.isnot(None))}


def nueva_linea(concepto=None, codigo=None, cantidad=0, importe=CERO, exento=CERO, gravado=None):
    """Crea un DetalleRecibo; devuelve None si el importe es cero."""
    importe = r2(importe)
    if importe <= 0:
        return None
    if concepto is not None:
        clave, nombre, tipo, sat = concepto.clave, concepto.nombre, concepto.tipo, concepto.clave_sat
        codigo = concepto.codigo
    else:
        clave, nombre, tipo, sat = NOMBRES_SISTEMA[codigo]
    if tipo == "deduccion":
        gravado, exento = CERO, CERO
    else:
        exento = r2(min(D(exento), importe))
        gravado = importe - exento if gravado is None else r2(gravado)
    return DetalleRecibo(
        concepto_id=concepto.id if concepto is not None else None,
        codigo=codigo,
        tipo=tipo,
        clave=clave,
        clave_sat=sat,
        nombre=nombre,
        cantidad=D(cantidad),
        gravado=gravado,
        exento=exento,
        importe=importe,
    )


def _suma(lineas, tipo, campo="importe"):
    return r2(sum((D(getattr(l, campo)) for l in lineas if l.tipo == tipo), CERO))


# ---------------------------------------------------------------------------
# Selección de empleados y nómina
# ---------------------------------------------------------------------------

def empleados_elegibles(periodo, tipo):
    consulta = Empleado.query.filter(or_(Empleado.activo.is_(True), Empleado.fecha_baja.isnot(None)))
    if tipo == "aguinaldo":
        inicio, fin = date(periodo.ejercicio, 1, 1), date(periodo.ejercicio, 12, 31)
    else:
        inicio, fin = periodo.fecha_inicial, periodo.fecha_final
        consulta = consulta.filter(Empleado.periodicidad_pago == periodo.tipo_periodo)
    return (
        consulta.filter(
            Empleado.fecha_ingreso <= fin,
            or_(Empleado.fecha_baja.is_(None), Empleado.fecha_baja >= inicio),
        )
        .order_by(Empleado.numero_empleado)
        .all()
    )


def obtener_nomina(periodo, tipo="ordinaria", crear=False):
    if tipo not in ("ordinaria", "aguinaldo"):
        raise ErrorNomina("Tipo de nómina inválido.", 400)
    nomina = Nomina.query.filter_by(periodo_id=periodo.id, tipo=tipo).first()
    if nomina is None and crear:
        nomina = Nomina(periodo_id=periodo.id, periodo=periodo, tipo=tipo, estado="abierta")
        db.session.add(nomina)
        db.session.flush()
    return nomina


def filas_nomina(periodo, tipo):
    """(nómina o None, [(empleado, recibo o None)]) para la pantalla de un periodo."""
    nomina = obtener_nomina(periodo, tipo)
    recibos = {r.empleado_id: r for r in nomina.recibos} if nomina else {}
    filas = [(emp, recibos.pop(emp.id, None)) for emp in empleados_elegibles(periodo, tipo)]
    # Recibos de empleados que ya no son elegibles (p. ej. cambiaron de periodicidad)
    filas += [(r.empleado, r) for r in recibos.values()]
    return nomina, filas


# ---------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------

def _dias_en_rango(registros, ini, fin, habiles_de=None):
    total = 0
    for reg in registros:
        rango = traslape(reg.fecha_inicial, reg.fecha_final, ini, fin)
        if rango:
            total += dias_habiles(habiles_de, *rango) if habiles_de else (rango[1] - rango[0]).days + 1
    return total


def _incidencias(emp, ini, fin):
    """Faltas injustificadas, días de incapacidad, permisos sin goce y vacaciones."""
    base = Incidencia.query.filter(
        Incidencia.empleado_id == emp.id,
        Incidencia.fecha_inicial <= fin,
        Incidencia.fecha_final >= ini,
    )
    faltas = _dias_en_rango(base.filter(Incidencia.tipo == "falta", Incidencia.justificada.is_(False)), ini, fin)
    incapacidad = _dias_en_rango(base.filter(Incidencia.tipo == "incapacidad"), ini, fin)

    aprobadas = Solicitud.query.filter(
        Solicitud.empleado_id == emp.id,
        Solicitud.estado == "aprobado",
        Solicitud.fecha_inicial <= fin,
        Solicitud.fecha_final >= ini,
    )
    sin_goce = _dias_en_rango(aprobadas.filter(Solicitud.tipo == "permiso_sin_goce"), ini, fin, emp)
    vacaciones = _dias_en_rango(aprobadas.filter(Solicitud.tipo == "vacaciones"), ini, fin, emp)
    return faltas, incapacidad, sin_goce, vacaciones


def _movimientos(emp, periodo):
    return (
        Movimiento.query.join(Concepto)
        .filter(
            Movimiento.empleado_id == emp.id,
            Movimiento.activo.is_(True),
            Concepto.activo.is_(True),
            or_(Movimiento.recurrente.is_(True), Movimiento.periodo_id == periodo.id),
        )
        .order_by(Movimiento.id)
        .all()
    )


def _impuestos(recibo, lineas, conceptos, params):
    """Calcula ISR (con subsidio) e IMSS obrero a partir de las percepciones gravadas."""
    nomina = recibo.nomina
    periodo = nomina.periodo
    zona = Configuracion.actual().zona_salario
    gravado = _suma(lineas, "percepcion", "gravado")
    gana_minimo = D(recibo.salario_diario) <= params.salario_minimo_zona(zona)

    if nomina.tipo == "aguinaldo":
        # ISR marginal: diferencia del ISR mensual con y sin la percepción gravada
        mensual = D(recibo.salario_diario) * D("30.4")
        isr = r2(
            calcular_isr(mensual + gravado, D("30.4"), periodo.ejercicio)
            - calcular_isr(mensual, D("30.4"), periodo.ejercicio)
        )
        subsidio = CERO
    else:
        dias_tarifa = DIAS_TARIFA[periodo.tipo_periodo]
        isr = calcular_isr(gravado, dias_tarifa, periodo.ejercicio)
        subsidio = calcular_subsidio(gravado, dias_tarifa, params)

    recibo.isr_causado = isr
    recibo.subsidio_causado = CERO if gana_minimo else subsidio
    # Desde 2024 el subsidio solo se acredita contra el ISR, no se entrega en efectivo
    recibo.subsidio_aplicado = CERO if gana_minimo else min(subsidio, isr)
    isr_retenido = CERO if gana_minimo else isr - recibo.subsidio_aplicado
    nuevas = [nueva_linea(conceptos.get("ISR"), "ISR", 1, isr_retenido)]

    if nomina.tipo == "ordinaria" and not gana_minimo:
        # Con salario mínimo la cuota obrera la cubre el patrón (art. 36 LSS)
        imss, _ = calcular_imss_obrero(recibo.sdi, recibo.dias_cotizados, params)
        nuevas.append(nueva_linea(conceptos.get("IMSS"), "IMSS", recibo.dias_cotizados, imss))
    return [l for l in nuevas if l is not None]


def _infonavit(emp, recibo, conceptos, params):
    """Descuento de los créditos Infonavit activos, proporcional a los días cotizados."""
    lineas = []
    dias_completos = D(recibo.dias_periodo) or D(1)
    proporcion = D(recibo.dias_cotizados) / dias_completos
    for credito in CreditoInfonavit.query.filter(
        CreditoInfonavit.empleado_id == emp.id,
        CreditoInfonavit.activo.is_(True),
        CreditoInfonavit.fecha_inicio <= recibo.nomina.periodo.fecha_final,
    ):
        importe = importe_infonavit(emp, credito.tipo_descuento, credito.valor_descuento, params) * proporcion
        lineas.append(nueva_linea(conceptos.get("INFONAVIT"), "INFONAVIT", recibo.dias_cotizados, importe))
    return [l for l in lineas if l is not None]


def actualizar_totales_recibo(recibo):
    lineas = recibo.detalles
    recibo.total_gravado = _suma(lineas, "percepcion", "gravado")
    recibo.total_exento = _suma(lineas, "percepcion", "exento")
    recibo.total_percepciones = _suma(lineas, "percepcion")
    recibo.total_deducciones = _suma(lineas, "deduccion")
    recibo.neto = recibo.total_percepciones - recibo.total_deducciones


def actualizar_totales_nomina(nomina):
    recibos = nomina.recibos
    nomina.num_empleados = len(recibos)
    nomina.total_percepciones = r2(sum((D(r.total_percepciones) for r in recibos), CERO))
    nomina.total_deducciones = r2(sum((D(r.total_deducciones) for r in recibos), CERO))
    nomina.total_neto = r2(sum((D(r.neto) for r in recibos), CERO))


def _recibo_ordinario(emp, nomina, params, conceptos, sueldo_bruto=None):
    periodo = nomina.periodo
    config = Configuracion.actual()
    rango = traslape(
        periodo.fecha_inicial, periodo.fecha_final, emp.fecha_ingreso, emp.fecha_baja or periodo.fecha_final
    )
    if not rango:
        return None
    ini, fin = rango

    dias_periodo = D(periodo.dias_pago)
    if (ini, fin) != (periodo.fecha_inicial, periodo.fecha_final):
        dias_periodo = min(dias_periodo, D((fin - ini).days + 1))

    faltas, incapacidad, sin_goce, vacaciones = _incidencias(emp, ini, fin)
    dias_pagados = max(D(0), dias_periodo - faltas - incapacidad - sin_goce)
    vacaciones = min(vacaciones, int(dias_pagados))
    dias_sueldo = dias_pagados - vacaciones

    sd = D(emp.salario_diario)
    salario_minimo = params.salario_minimo_zona(config.zona_salario)
    recibo = Recibo(
        nomina=nomina,
        empleado_id=emp.id,
        empleado=emp,
        salario_diario=sd,
        sdi=D(emp.sdi) if emp.sdi else calcular_sdi(emp, periodo.fecha_final),
        dias_periodo=dias_periodo,
        dias_pagados=dias_pagados,
        dias_cotizados=max(D(0), dias_periodo - faltas - incapacidad),
        faltas=faltas,
        dias_incapacidad=incapacidad,
        dias_vacaciones=vacaciones,
        dias_permiso_sin_goce=sin_goce,
    )
    # Se agrega a la sesión de inmediato: las consultas siguientes hacen autoflush
    db.session.add(recibo)
    # El sueldo bruto capturado (RDF0701) sustituye al calculado por días
    importe_sueldo = D(sueldo_bruto) if sueldo_bruto is not None else sd * dias_sueldo
    lineas = [nueva_linea(conceptos.get("SUELDO"), "SUELDO", dias_sueldo, importe_sueldo)]
    if vacaciones:
        lineas.append(nueva_linea(conceptos.get("VACACIONES"), "VACACIONES", vacaciones, sd * vacaciones))
        prima = r2(sd * vacaciones * D(config.prima_vacacional_pct) / 100)
        # Exención de 15 UMA por ejercicio (art. 93 fr. XIV LISR); se aplica por pago
        lineas.append(nueva_linea(conceptos.get("PRIMA_VAC"), "PRIMA_VAC", vacaciones, prima,
                                  exento=params.uma_diaria * 15))

    movimientos = _movimientos(emp, periodo)
    base_sueldo = sd * dias_pagados
    for mov in movimientos:
        concepto = mov.concepto
        if concepto.tipo != "percepcion":
            continue
        if concepto.tipo_calculo == "horas_extra":
            jornada = D(emp.horario.horas_jornada) if emp.horario else D(8)
            importe = r2(sd / jornada * 2 * D(mov.cantidad))
            semanas = max(1, math.ceil(dias_periodo / 7))
            if sd <= salario_minimo:
                exento = importe
            else:
                # 50% exento hasta 5 UMA por semana (art. 93 fr. I LISR)
                exento = min(importe / 2, params.uma_diaria * 5 * semanas)
        else:
            if concepto.tipo_calculo == "porcentaje":
                importe = base_sueldo * D(mov.monto) / 100
            else:
                importe = D(mov.monto) * D(mov.cantidad)
            exento = CERO if concepto.gravable else importe
        lineas.append(nueva_linea(concepto, cantidad=mov.cantidad, importe=importe, exento=exento))

    lineas = [l for l in lineas if l is not None]
    lineas += _impuestos(recibo, lineas, conceptos, params)
    lineas += _infonavit(emp, recibo, conceptos, params)

    for mov in movimientos:
        concepto = mov.concepto
        if concepto.tipo != "deduccion" or concepto.es_sistema:
            continue
        if concepto.tipo_calculo == "porcentaje":
            base = _suma(lineas, "percepcion") - _suma(lineas, "deduccion")
            importe = base * D(mov.monto) / 100
        else:
            importe = D(mov.monto) * D(mov.cantidad)
        linea = nueva_linea(concepto, cantidad=mov.cantidad, importe=importe)
        if linea:
            lineas.append(linea)

    recibo.detalles = lineas
    actualizar_totales_recibo(recibo)
    return recibo


def _recibo_aguinaldo(emp, nomina, params, conceptos, sueldo_bruto=None):
    periodo = nomina.periodo
    inicio_anio, fin_anio = date(periodo.ejercicio, 1, 1), date(periodo.ejercicio, 12, 31)
    rango = traslape(inicio_anio, fin_anio, emp.fecha_ingreso, emp.fecha_baja or fin_anio)
    if not rango:
        return None
    dias_trabajados = (rango[1] - rango[0]).days + 1
    dias_anio = (fin_anio - inicio_anio).days + 1
    dias_aguinaldo = r2(D(Configuracion.actual().dias_aguinaldo) * dias_trabajados / dias_anio)

    sd = D(emp.salario_diario)
    recibo = Recibo(
        nomina=nomina,
        empleado_id=emp.id,
        empleado=emp,
        salario_diario=sd,
        sdi=D(emp.sdi) if emp.sdi else calcular_sdi(emp, periodo.fecha_final),
        dias_periodo=D(dias_trabajados),
        dias_pagados=dias_aguinaldo,
    )
    db.session.add(recibo)
    # Exento hasta 30 UMA (art. 93 fr. XIV LISR)
    lineas = [nueva_linea(conceptos.get("AGUINALDO"), "AGUINALDO", dias_aguinaldo, sd * dias_aguinaldo,
                          exento=params.uma_diaria * 30)]
    lineas = [l for l in lineas if l is not None]
    lineas += _impuestos(recibo, lineas, conceptos, params)
    recibo.detalles = lineas
    actualizar_totales_recibo(recibo)
    return recibo


def _validar_abierta(nomina):
    if nomina.estado == "cerrada":
        raise ErrorNomina("La nómina está cerrada y no puede modificarse.")


def calcular_nomina(nomina, empleado_ids=None, sueldo_bruto=None):
    """Calcula (o recalcula) los recibos de los empleados indicados (todos si es None).

    Los recibos firmados no se tocan. `sueldo_bruto` solo se admite para un empleado.
    Devuelve un resumen con calculados y omitidos.
    """
    _validar_abierta(nomina)
    if sueldo_bruto is not None and (empleado_ids is None or len(empleado_ids) != 1):
        raise ErrorNomina("El sueldo bruto solo puede capturarse al calcular un empleado.", 400)
    params = obtener_parametros(nomina.periodo.ejercicio)
    conceptos = conceptos_sistema()
    existentes = {r.empleado_id: r for r in nomina.recibos}
    seleccion = set(empleado_ids) if empleado_ids is not None else None

    calcular = _recibo_aguinaldo if nomina.tipo == "aguinaldo" else _recibo_ordinario
    calculados, omitidos = 0, []
    for emp in empleados_elegibles(nomina.periodo, nomina.tipo):
        if seleccion is not None and emp.id not in seleccion:
            continue
        anterior = existentes.get(emp.id)
        if anterior is not None:
            if anterior.estado == "firmado":
                omitidos.append({"empleado_id": emp.id, "empleado": str(emp), "motivo": "Recibo firmado"})
                continue
            nomina.recibos.remove(anterior)
            db.session.flush()
        recibo = calcular(emp, nomina, params, conceptos, sueldo_bruto)
        if recibo is None:
            omitidos.append({"empleado_id": emp.id, "empleado": str(emp), "motivo": "Sin días en el periodo"})
            continue
        calculados += 1

    actualizar_totales_nomina(nomina)
    nomina.fecha_calculo = datetime.now(timezone.utc)
    return {"calculados": calculados, "omitidos": omitidos}


def publicar_recibos(nomina, empleado_ids=None):
    """Deja visibles para el empleado los recibos calculados (RDF0704)."""
    publicados = 0
    for recibo in nomina.recibos:
        if empleado_ids is not None and recibo.empleado_id not in empleado_ids:
            continue
        if recibo.estado == "calculado":
            recibo.estado = "publicado"
            recibo.publicado_en = datetime.now(timezone.utc)
            publicados += 1
    return {"publicados": publicados}


def cerrar_nomina(nomina):
    _validar_abierta(nomina)
    if not nomina.recibos:
        raise ErrorNomina("La nómina no tiene recibos calculados.")
    nomina.estado = "cerrada"
    if nomina.tipo == "ordinaria":
        nomina.periodo.estado = "cerrado"
    return nomina


def reabrir_nomina(nomina):
    if nomina.estado != "cerrada":
        raise ErrorNomina("La nómina ya está abierta.")
    nomina.estado = "abierta"
    if nomina.tipo == "ordinaria":
        nomina.periodo.estado = "abierto"
    return nomina


def quitar_recibo(recibo):
    _validar_editable(recibo)
    nomina = recibo.nomina
    nomina.recibos.remove(recibo)
    db.session.flush()
    actualizar_totales_nomina(nomina)


# ---------------------------------------------------------------------------
# Edición manual de recibos
# ---------------------------------------------------------------------------

def _validar_editable(recibo):
    _validar_abierta(recibo.nomina)
    if recibo.estado == "firmado":
        raise ErrorNomina("El recibo ya fue firmado por el empleado y no puede modificarse.")


def _tras_edicion(recibo):
    recibo.editado = True
    # Un recibo publicado que se corrige vuelve a "calculado" hasta publicarse de nuevo
    if recibo.estado == "publicado":
        recibo.estado = "calculado"
        recibo.publicado_en = None
    actualizar_totales_recibo(recibo)
    actualizar_totales_nomina(recibo.nomina)


def _importes_linea(concepto, datos, linea=None):
    def valor(nombre, defecto):
        crudo = datos.get(nombre)
        if crudo in (None, ""):
            return defecto
        try:
            numero = D(str(crudo))
        except Exception:
            raise ErrorNomina(f"Valor inválido en {nombre}.", 422)
        if not numero.is_finite() or numero < 0:
            raise ErrorNomina("Los importes no pueden ser negativos.", 422)
        return r2(numero)

    cantidad = valor("cantidad", D(linea.cantidad) if linea else D(1))
    if concepto.tipo == "percepcion":
        gravado = valor("gravado", D(linea.gravado) if linea else None)
        exento = valor("exento", D(linea.exento) if linea else None)
        importe = valor("importe", None)
        if importe is not None and "gravado" not in datos and "exento" not in datos:
            gravado, exento = (importe, CERO) if concepto.gravable else (CERO, importe)
        if gravado is None and exento is None:
            raise ErrorNomina("Indica el importe gravado y/o exento.", 422)
        gravado, exento = gravado or CERO, exento or CERO
        importe = gravado + exento
    else:
        importe = valor("importe", D(linea.importe) if linea else None)
        if importe is None:
            raise ErrorNomina("Indica el importe.", 422)
        gravado = exento = CERO
    if importe <= 0:
        raise ErrorNomina("El importe debe ser mayor a cero.", 422)
    return cantidad, gravado, exento, importe


def agregar_linea(recibo, concepto, datos):
    _validar_editable(recibo)
    cantidad, gravado, exento, importe = _importes_linea(concepto, datos)
    linea = nueva_linea(concepto, cantidad=cantidad, importe=importe, exento=exento, gravado=gravado)
    recibo.detalles.append(linea)
    _tras_edicion(recibo)
    return linea


def actualizar_linea(linea, datos):
    recibo = linea.recibo
    _validar_editable(recibo)
    concepto = db.session.get(Concepto, linea.concepto_id) if linea.concepto_id else None
    if concepto is None:
        concepto = Concepto(tipo=linea.tipo, gravable=True)
    linea.cantidad, linea.gravado, linea.exento, linea.importe = _importes_linea(concepto, datos, linea)
    _tras_edicion(recibo)
    return linea


def eliminar_linea(linea):
    recibo = linea.recibo
    _validar_editable(recibo)
    recibo.detalles.remove(linea)
    _tras_edicion(recibo)


def recalcular_impuestos(recibo):
    """Recalcula ISR, subsidio e IMSS conservando las demás líneas (incluidas las editadas)."""
    _validar_editable(recibo)
    params = obtener_parametros(recibo.nomina.periodo.ejercicio)
    conceptos = conceptos_sistema()
    for linea in [l for l in recibo.detalles if l.codigo in CODIGOS_IMPUESTOS]:
        recibo.detalles.remove(linea)
    for linea in _impuestos(recibo, recibo.detalles, conceptos, params):
        recibo.detalles.append(linea)
    _tras_edicion(recibo)
    return recibo


def recalcular_recibo(recibo):
    """Descarta las ediciones manuales y vuelve a calcular el recibo del empleado."""
    _validar_editable(recibo)
    nomina = recibo.nomina
    empleado_id = recibo.empleado_id
    calcular_nomina(nomina, [empleado_id])
    return next((r for r in nomina.recibos if r.empleado_id == empleado_id), None)


# ---------------------------------------------------------------------------
# Firma del empleado
# ---------------------------------------------------------------------------

def huella_recibo(recibo):
    """SHA-256 del contenido del recibo: permite comprobar que no cambió tras la firma."""
    # Valores normalizados para que la huella sea igual antes y después de guardar
    # (la BD no conserva zona horaria ni, en MySQL, microsegundos)
    contenido = {
        "recibo": recibo.id,
        "empleado": recibo.empleado.numero_empleado,
        "periodo": recibo.nomina.periodo_id,
        "neto": f"{D(recibo.neto):.2f}",
        "lineas": [[d.clave, f"{D(d.importe):.2f}"] for d in recibo.detalles],
        "firmado_en": recibo.firmado_en.replace(tzinfo=None).isoformat(timespec="seconds"),
    }
    return hashlib.sha256(json.dumps(contenido, sort_keys=True).encode()).hexdigest()


def firmar_recibo(recibo, empleado, pin):
    if recibo.empleado_id != empleado.id:
        raise ErrorApi("Recibo no encontrado.", 404)
    if recibo.estado == "firmado":
        raise ErrorNomina("El recibo ya está firmado.")
    if recibo.estado != "publicado":
        raise ErrorNomina("El recibo aún no está disponible para firma.")
    if recibo.aclaraciones_pendientes:
        # El recibo queda pendiente hasta que RH responda la aclaración (RDF0802)
        raise ErrorNomina("Tienes una aclaración pendiente; espera la respuesta de Recursos Humanos.")
    if not empleado.pin_hash:
        raise ErrorApi("Primero crea tu PIN de seguridad.", 428)
    if not empleado.check_pin(str(pin or "")):
        raise ErrorApi("PIN incorrecto.", 422)
    recibo.estado = "firmado"
    recibo.firmado_en = datetime.now(timezone.utc).replace(microsecond=0)
    recibo.firma_hash = huella_recibo(recibo)
    return recibo

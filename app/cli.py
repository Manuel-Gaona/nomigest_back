"""Comandos de consola:

    flask seed            Datos iniciales: privilegios, roles, administrador, conceptos,
                          parámetros fiscales, tarifa de ISR y días festivos.
    flask demo            Datos de demostración (departamentos, horarios, empleados, periodos).
    flask crear-admin     Crea otro usuario administrador.
"""
import unicodedata
from datetime import date, time
from decimal import Decimal

import click

from .extensions import db
from .models import (
    Concepto,
    Configuracion,
    Departamento,
    Empleado,
    Horario,
    Movimiento,
    ParametroAnual,
    Privilegio,
    Rol,
    TarifaIsr,
    Usuario,
)
from .models.seguridad import PRIVILEGIOS, ROL_ADMIN
from .services.fiscal import PARAMETROS_DEFECTO, TARIFA_ISR_MENSUAL_2023
from .services.periodos import cargar_festivos, generar_periodos

ROLES_BASE = {
    "Recursos Humanos": ["empleados", "catalogos", "percepciones", "deducciones", "nomina",
                         "recibos", "vacaciones", "incidencias"],
    "Contabilidad": ["percepciones", "deducciones", "nomina", "recibos", "configuracion"],
    "Empleado": ["portal"],
}

# clave, nombre, tipo, clave SAT, gravable, tipo de cálculo, código interno, fracción art. 110
CONCEPTOS_BASE = [
    ("P001", "Sueldo", "percepcion", "001", True, "importe", "SUELDO", None),
    ("P002", "Vacaciones", "percepcion", "001", True, "importe", "VACACIONES", None),
    ("P003", "Prima vacacional", "percepcion", "021", True, "importe", "PRIMA_VAC", None),
    ("P004", "Aguinaldo", "percepcion", "002", True, "importe", "AGUINALDO", None),
    ("P005", "Horas extra", "percepcion", "019", True, "horas_extra", "HORAS_EXTRA", None),
    ("P006", "Bono de productividad", "percepcion", "038", True, "importe", None, None),
    ("P007", "Premio de puntualidad", "percepcion", "010", True, "importe", None, None),
    ("P008", "Premio de asistencia", "percepcion", "049", True, "importe", None, None),
    ("P009", "Vales de despensa", "percepcion", "029", False, "importe", None, None),
    ("D001", "ISR", "deduccion", "002", True, "importe", "ISR", None),
    ("D002", "Cuotas IMSS", "deduccion", "001", True, "importe", "IMSS", None),
    ("D003", "Crédito Infonavit", "deduccion", "010", True, "importe", "INFONAVIT", "III"),
    ("D004", "Préstamo de la empresa", "deduccion", "004", True, "importe", None, "I"),
    ("D005", "Anticipo de sueldo", "deduccion", "012", True, "importe", None, "I"),
    ("D006", "Pensión alimenticia", "deduccion", "007", True, "porcentaje", None, "V"),
    ("D007", "Crédito Fonacot", "deduccion", "011", True, "importe", None, "VII"),
    ("D008", "Cuota sindical", "deduccion", "019", True, "importe", None, "VI"),
    ("D009", "Caja de ahorro", "deduccion", "004", True, "importe", None, "IV"),
]


def _sin_acentos(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def sembrar(password_admin="admin12345"):
    """Inserta lo que falte de los datos iniciales (se puede ejecutar varias veces)."""
    existentes = {p.clave: p for p in Privilegio.query.all()}
    for orden, (clave, nombre, descripcion) in enumerate(PRIVILEGIOS):
        if clave not in existentes:
            existentes[clave] = Privilegio(clave=clave, nombre=nombre, descripcion=descripcion, orden=orden)
            db.session.add(existentes[clave])

    admin = Rol.query.filter_by(nombre=ROL_ADMIN).first()
    if admin is None:
        admin = Rol(nombre=ROL_ADMIN, descripcion="Acceso total a la aplicación.", es_sistema=True)
        db.session.add(admin)
    for nombre, claves in ROLES_BASE.items():
        if not Rol.query.filter_by(nombre=nombre).first():
            db.session.add(Rol(nombre=nombre, privilegios=[existentes[c] for c in claves]))
    db.session.flush()

    if not Usuario.query.filter_by(rol_id=admin.id).first():
        usuario = Usuario(nombre_usuario="admin", rol_id=admin.id, activo=True)
        usuario.set_password(password_admin)
        db.session.add(usuario)

    claves = {c.clave for c in Concepto.query.all()}
    for clave, nombre, tipo, sat, gravable, calculo, codigo, fraccion in CONCEPTOS_BASE:
        if clave not in claves:
            db.session.add(Concepto(clave=clave, nombre=nombre, tipo=tipo, clave_sat=sat, gravable=gravable,
                                    tipo_calculo=calculo, codigo=codigo, fraccion_art110=fraccion))

    anios = {p.ejercicio for p in ParametroAnual.query.all()}
    for ejercicio, valores in PARAMETROS_DEFECTO.items():
        if ejercicio not in anios:
            db.session.add(ParametroAnual(ejercicio=ejercicio, **valores))

    if not TarifaIsr.query.first():
        for limite, cuota, porcentaje in TARIFA_ISR_MENSUAL_2023:
            db.session.add(TarifaIsr(ejercicio=2023, limite_inferior=limite, cuota_fija=cuota,
                                     porcentaje=porcentaje))

    Configuracion.actual()
    hoy = date.today()
    cargar_festivos(hoy.year)
    cargar_festivos(hoy.year + 1)
    db.session.commit()


def cargar_demo():
    """Empresa de ejemplo para probar la app de punta a punta."""
    sembrar()
    if Empleado.query.first():
        return False
    deptos = {n: Departamento(nombre=n, activo=True) for n in ("Sistemas", "Producción", "Recursos Humanos")}
    matutino = Horario(nombre_turno="Matutino", hora_entrada=time(8), hora_salida=time(16),
                       horas_jornada=8, dias_laborales="1,2,3,4,5", activo=True)
    vespertino = Horario(nombre_turno="Vespertino", hora_entrada=time(14), hora_salida=time(22),
                         horas_jornada=8, dias_laborales="1,2,3,4,5,6", activo=True)
    db.session.add_all([*deptos.values(), matutino, vespertino])

    hoy = date.today()
    generar_periodos("quincenal", hoy.year)
    generar_periodos("semanal", hoy.year)

    rol_empleado = Rol.query.filter_by(nombre="Empleado").first()
    rol_rh = Rol.query.filter_by(nombre="Recursos Humanos").first()
    rh = Usuario(nombre_usuario="rh", rol=rol_rh, activo=True)
    rh.set_password("rh123456")
    db.session.add(rh)

    datos = [
        ("E001", "Laura", "Hernández", "Ruiz", "Sistemas", matutino, "quincenal", "650.00", date(2021, 3, 1)),
        ("E002", "Roberto", "Torres", "Díaz", "Producción", vespertino, "semanal", "420.00", date(2023, 8, 14)),
        ("E003", "Carlos", "Gómez", "Pérez", "Sistemas", matutino, "quincenal", "890.00", date(2019, 1, 7)),
        ("E004", "Ana", "Martínez", "López", "Recursos Humanos", matutino, "quincenal", "720.00", date(2022, 6, 1)),
    ]
    empleados = []
    for numero, nombre, paterno, materno, depto, horario, periodicidad, salario, ingreso in datos:
        empleado = Empleado(numero_empleado=numero, nombre=nombre, apellido_paterno=paterno,
                            apellido_materno=materno, departamento=deptos[depto], horario=horario,
                            periodicidad_pago=periodicidad, salario_diario=Decimal(salario),
                            fecha_ingreso=ingreso, puesto="Analista", activo=True)
        empleado.set_pin("1234")
        usuario = Usuario(nombre_usuario=_sin_acentos(f"{nombre[0]}{paterno}".lower()),
                          rol=rol_empleado, activo=True)
        usuario.set_password("empleado123")
        empleado.usuario = usuario
        db.session.add_all([empleado, usuario])
        empleados.append(empleado)
    db.session.flush()

    bono = Concepto.query.filter_by(clave="P008").first()
    despensa = Concepto.query.filter_by(clave="P009").first()
    db.session.add(Movimiento(empleado=empleados[0], concepto=bono, recurrente=True, cantidad=1,
                              monto=Decimal("450.00"), descripcion="Premio de asistencia", activo=True))
    for empleado in (empleados[0], empleados[2], empleados[3]):
        db.session.add(Movimiento(empleado=empleado, concepto=despensa, recurrente=True, cantidad=1,
                                  monto=Decimal("500.00"), descripcion="Vales de despensa", activo=True))
    db.session.commit()
    return True


def registrar_cli(app):
    @app.cli.command("seed")
    @click.option("--password", default="admin12345", show_default=True,
                  help="Contraseña del usuario admin si se crea.")
    def seed(password):
        """Carga los datos iniciales."""
        sembrar(password)
        click.echo("Datos iniciales cargados. Usuario: admin")

    @app.cli.command("demo")
    def demo():
        """Carga datos de demostración."""
        if cargar_demo():
            click.echo("Demo cargada. Usuarios: admin/admin12345, rh/rh123456, "
                       "lhernandez/empleado123 (PIN 1234)")
        else:
            click.echo("Ya existen empleados; no se cargó la demo.")

    @app.cli.command("crear-admin")
    @click.argument("nombre_usuario")
    @click.password_option()
    def crear_admin(nombre_usuario, password):
        """Crea un usuario administrador."""
        rol = Rol.query.filter_by(es_sistema=True).first()
        if rol is None:
            raise click.ClickException("Ejecute primero: flask seed")
        if Usuario.query.filter_by(nombre_usuario=nombre_usuario).first():
            raise click.ClickException("Ya existe ese usuario.")
        usuario = Usuario(nombre_usuario=nombre_usuario, rol=rol, activo=True)
        usuario.set_password(password)
        db.session.add(usuario)
        db.session.commit()
        click.echo(f"Administrador {nombre_usuario} creado.")

    @app.cli.command("periodos")
    @click.argument("tipo", type=click.Choice(["semanal", "catorcenal", "quincenal", "mensual"]))
    @click.argument("ejercicio", type=int)
    def periodos(tipo, ejercicio):
        """Genera los periodos de pago de un ejercicio."""
        creados = generar_periodos(tipo, ejercicio)
        db.session.commit()
        click.echo(f"Se generaron {creados} periodos.")

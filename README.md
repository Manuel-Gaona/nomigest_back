# NomiGest API (Flask)

API REST de la app móvil NomiGest: usuarios y roles, catálogos, percepciones,
deducciones (art. 110 LFT, Infonavit), vacaciones y permisos, faltas e incapacidades,
y nómina por periodo con ISR, subsidio al empleo e IMSS, publicación de recibos y
firma del empleado con PIN.

## Instalación

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # y cambie SECRET_KEY / JWT_SECRET_KEY

flask db upgrade            # crea las tablas con las migraciones
flask seed                  # privilegios, roles, usuario admin, conceptos, parámetros fiscales
flask demo                  # (opcional) departamentos, horarios, periodos y empleados de prueba
python wsgi.py              # escucha en 0.0.0.0:5000 (accesible desde emulador/teléfono)
```

Usuarios de la demo:

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin` | `admin12345` | Administrador |
| `rh` | `rh123456` | Recursos Humanos |
| `lhernandez`, `cgomez`, `amartinez`, `rtorres` | `empleado123` (PIN `1234`) | Empleado |

### Base de datos: SQLite o MySQL

Sin `DATABASE_URL` se usa SQLite en `instance/nomigest.db`. Para MySQL:

```sql
CREATE DATABASE nomigest CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

```ini
# .env
DATABASE_URL=mysql+pymysql://usuario:password@localhost:3306/nomigest
```

y después `flask db upgrade` y `flask seed`. Las mismas migraciones sirven para ambos motores.

### Migraciones (Flask-Migrate / Alembic)

```powershell
flask db migrate -m "descripción del cambio"   # después de modificar un modelo
flask db upgrade                               # aplica las migraciones pendientes
flask db downgrade                             # revierte la última
flask db upgrade --sql                         # muestra el SQL sin ejecutarlo
```

Revise siempre el archivo generado en `migrations/versions/` antes de aplicarlo y súbalo
al repositorio junto con el cambio del modelo.

### Pruebas

```powershell
python -m pytest
```

## Estructura

```
app/
  __init__.py      create_app(): configuración, extensiones y registro de blueprints
  config.py        Config / TestConfig (lee .env)
  extensions.py    db, migrate, jwt, cors
  cli.py           flask seed | demo | crear-admin | periodos
  models/          Modelos SQLAlchemy, un archivo por dominio
    seguridad.py   Usuario, Rol, Privilegio, TokenRevocado
    catalogos.py   Departamento, Horario, Periodo, Concepto, DiaFestivo,
                   ParametroAnual, TarifaIsr, Configuracion
    empleados.py   Empleado
    movimientos.py Movimiento (percepciones/deducciones), CreditoInfonavit
    solicitudes.py Solicitud (vacaciones/permisos), Incidencia (faltas/incapacidades)
    nomina.py      Nomina, Recibo, DetalleRecibo, Aclaracion
  api/             Un blueprint por módulo (rutas HTTP, validación de entrada)
  services/        Lógica de negocio, independiente de HTTP
    fiscal.py      ISR art. 96, subsidio al empleo, IMSS obrero, simulador
    nomina.py      Cálculo de recibos, edición, publicación, cierre y firma
    art110.py      Topes de descuentos del art. 110 LFT
    vacaciones.py  Días por antigüedad (LFT art. 76), SDI, días hábiles
    periodos.py    Generación de periodos y festivos LFT
    solicitudes.py Reglas de vacaciones y permisos
  utils/           auth (decorador @requiere), validacion, consultas, errores
migrations/        Migraciones Alembic
tests/             Pruebas pytest
```

### Cómo agregar un módulo

1. Modelo en `app/models/<dominio>.py` y expórtelo en `app/models/__init__.py`.
2. `flask db migrate -m "..."` y `flask db upgrade`.
3. Blueprint en `app/api/<modulo>.py` (`bp = Blueprint("<modulo>", __name__)`), con
   `@requiere("<privilegio>")` en cada ruta.
4. Regístrelo en `BLUEPRINTS` de `app/api/__init__.py`.
5. Si necesita un privilegio nuevo, agréguelo a `PRIVILEGIOS` en `models/seguridad.py`
   y ejecute `flask seed`.

## Convenciones de la API

- Autenticación: `POST /api/auth/login` → `access_token`; envíe `Authorization: Bearer <token>`.
- Listados: `{"items": [...], "total": n}`. Parámetros comunes: `q` (búsqueda en varios
  campos), `inactivos=1` (incluye bajas lógicas), `page`/`per_page` (paginación opcional).
- Errores: `{"error": "mensaje", "errores": {"campo": "detalle"}}` con código 401, 403,
  404, 409 (regla de negocio) o 422 (validación).
- `PUT` actualiza solo los campos enviados. `DELETE` en catálogos es baja lógica
  (estatus Inactivo); `POST /<id>/reactivar` la revierte.

## Privilegios y roles

| Privilegio | Habilita |
|---|---|
| `usuarios` | Usuarios y roles |
| `empleados` | Catálogo de empleados |
| `catalogos` | Departamentos, horarios, periodos, conceptos, festivos |
| `percepciones` / `deducciones` | Movimientos de cada tipo; Infonavit en deducciones |
| `nomina` | Calcular, editar, cerrar/reabrir nómina; calculadora de ISR |
| `recibos` | Publicar recibos y atender aclaraciones |
| `vacaciones` | Registrar y aprobar/rechazar solicitudes |
| `incidencias` | Faltas e incapacidades |
| `configuracion` | Datos de la empresa, parámetros fiscales, tarifa ISR |
| `portal` | Portal del empleado (requiere usuario vinculado a un empleado) |

El rol **Administrador** es de sistema y siempre tiene todos los privilegios.
`flask seed` crea además *Recursos Humanos*, *Contabilidad* y *Empleado*.

## Endpoints

| Módulo | Rutas |
|---|---|
| General | `GET /api/salud`, `GET /api/opciones` (listas para formularios) |
| Auth | `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`, `POST /api/auth/recuperar`, `POST /api/auth/cambiar-password` |
| Catálogos CRUD | `GET/POST /api/<recurso>`, `GET/PUT/DELETE /api/<recurso>/<id>`, `POST /api/<recurso>/<id>/reactivar` para `usuarios, roles, empleados, departamentos, horarios, periodos, conceptos` |
| Roles | `GET /api/roles/privilegios` |
| Empleados | `GET /api/empleados/<id>/saldo-vacaciones`, `GET /api/empleados/<id>/recibos` |
| Periodos | `POST /api/periodos/generar` `{tipo_periodo, ejercicio}`, `GET /api/periodos/sugerido?tipo_periodo=` |
| Festivos | `GET/POST /api/festivos`, `PUT/DELETE /api/festivos/<id>`, `POST /api/festivos/cargar-lft` |
| Movimientos | `GET /api/movimientos?tipo=percepcion\|deduccion&periodo_id=&empleado_id=`, `POST`, `GET/PUT/DELETE /<id>` |
| Infonavit | `GET/POST /api/infonavit`, `GET/PUT/DELETE /api/infonavit/<id>` |
| Solicitudes | `GET/POST /api/solicitudes`, `POST /<id>/aprobar`, `POST /<id>/rechazar`, `DELETE /<id>` |
| Incidencias | `GET/POST /api/incidencias`, `GET/PUT/DELETE /api/incidencias/<id>` |
| Nómina | `GET /api/nomina?tipo_periodo=` o `?periodo_id=&tipo=`, `POST /api/nomina/calcular`, `/publicar`, `/cerrar`, `/reabrir` (cuerpo `{periodo_id, tipo, empleado_ids?, sueldo_bruto?}`), `GET /api/nomina/historial`, `POST /api/nomina/simular` |
| Recibos | `GET /api/recibos`, `GET/DELETE /api/recibos/<id>`, `POST /<id>/detalles`, `PUT/DELETE /<id>/detalles/<detalle_id>`, `POST /<id>/recalcular-impuestos`, `/recalcular`, `/publicar`, `GET /<id>/verificar-firma` |
| Aclaraciones | `GET /api/aclaraciones?estado=`, `POST /api/aclaraciones/<id>/responder` |
| Portal | `GET /api/portal/perfil`, `POST /api/portal/pin`, `GET /api/portal/recibos`, `GET /api/portal/recibos/<id>`, `POST /<id>/firmar` `{pin}`, `POST /<id>/aclaraciones` `{mensaje}`, `GET/POST /api/portal/solicitudes`, `DELETE /api/portal/solicitudes/<id>` |
| Configuración | `GET/PUT /api/configuracion`, `GET/POST /api/configuracion/parametros`, `PUT /parametros/<id>`, `GET/PUT /api/configuracion/tarifa-isr` |
| Tablero | `GET /api/tablero` |

## Flujo de nómina

1. Elija el tipo de periodo (semanal, catorcenal, quincenal, mensual) y el periodo; por
   defecto se abre el vigente. Cada periodo tiene una nómina ordinaria y, si se requiere,
   una de aguinaldo.
2. **Calcular** genera o recalcula el recibo de los empleados seleccionados con su
   periodicidad. Opcionalmente se captura el sueldo bruto de un empleado (RDF0701).
3. Cada recibo se puede editar: agregar, modificar o eliminar líneas; *Recalcular
   ISR/IMSS* conservando cambios; *Recalcular desde cero*; o quitar al empleado.
4. **Publicar** deja el recibo visible al empleado. Si se edita después, regresa a
   *calculado* hasta publicarse otra vez.
5. El empleado lo consulta y elige **Tengo dudas** (aclaración a RH; no puede firmar
   mientras esté pendiente) o **De acuerdo** + PIN de 4 dígitos. El recibo firmado guarda
   fecha, hora y una huella SHA-256 de su contenido, y ya no se modifica.
6. **Cerrar** bloquea el recálculo y la edición (se puede reabrir).

## Reglas de cálculo

- **Días pagados** = días del periodo (proporcional si ingresa o causa baja dentro de él)
  − faltas injustificadas − días de incapacidad − permisos sin goce aprobados.
- **Vacaciones** (LFT art. 76, reforma 2023): 12 días el primer año, +2 por año hasta 20,
  luego +2 cada 5 años; se cuentan en días hábiles del horario sin festivos. **Prima
  vacacional** configurable (25% mínimo), exenta hasta 15 UMA.
- **SDI** = salario diario × (1 + días de aguinaldo/365 + días de vacaciones × prima/365).
- **Horas extra**: dobles; 50% exento hasta 5 UMA por semana (todo exento con salario mínimo).
- **ISR**: tarifa del art. 96 LISR proporcional a la periodicidad (7, 14, 15.2 o 30.4 días).
  **Subsidio al empleo** fijo (% de la UMA mensual) si el ingreso no rebasa el límite; se
  acredita contra el ISR sin saldo a favor.
- **IMSS obrero**: enfermedad y maternidad (excedente de 3 UMA), prestaciones en dinero,
  gastos médicos de pensionados, invalidez y vida, cesantía y vejez; SBC topado a 25 UMA.
- **Salario mínimo**: no se retiene ISR y la cuota obrera del IMSS la cubre el patrón.
- **Infonavit**: porcentaje del SBC, cuota fija mensual o factor de UMA, proporcional a
  los días cotizados.
- **Art. 110 LFT**: cada deducción capturada debe pertenecer a una fracción; se rechazan
  las que rebasan el tope por periodo (I y IV: 30% del excedente del salario mínimo;
  II: 10%; III y VII: 20% del salario).
- **Aguinaldo**: días configurables (15 por defecto), proporcional a lo laborado en el
  año, exento hasta 30 UMA; ISR marginal sobre el sueldo mensual.

> **Pendiente de confirmar con el cliente** (señalado en los requerimientos): la tarifa de
> ISR precargada es la vigente desde 2023, y los parámetros 2026 (UMA, salarios mínimos y
> subsidio) deben validarse contra el DOF; ambos se actualizan en *Configuración*. También
> los topes del art. 110 y los tipos de descuento Infonavit. El sistema no calcula cuotas
> patronales, ISN, PTU ni timbra CFDI.

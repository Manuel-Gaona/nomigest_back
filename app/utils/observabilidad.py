"""Telemetría pasiva para NomiGest API: logs JSONL, X-Request-ID y métricas Prometheus."""
import json
import logging
import os
import threading
import time
import traceback
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from flask import Response, current_app, g, has_app_context, has_request_context, request

CLAVES_SENSIBLES = ("password", "pin", "token", "authorization", "secret")
BUCKETS_LATENCIA = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def ahora_iso():
    """Timestamp UTC en formato ISO-8601."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sanitizar_datos(obj):
    """Enmascara recursivamente campos sensibles (passwords, PIN, tokens)."""
    if isinstance(obj, dict):
        limpio = {}
        for k, v in obj.items():
            clave = str(k).lower()
            if any(s in clave for s in CLAVES_SENSIBLES):
                limpio[k] = "***"
            else:
                limpio[k] = sanitizar_datos(v)
        return limpio
    if isinstance(obj, list):
        return [sanitizar_datos(item) for item in obj]
    if isinstance(obj, tuple):
        return [sanitizar_datos(item) for item in obj]
    return obj


class _JsonlFormatter(logging.Formatter):
    def format(self, record):
        payload = record.msg if isinstance(record.msg, dict) else {"mensaje": str(record.getMessage())}
        return json.dumps(payload, ensure_ascii=False, default=str)


class _MetricasPrometheus:
    """Almacén en memoria thread-safe de métricas Prometheus por instancia de app."""

    def __init__(self):
        self.lock = threading.Lock()
        self.inicio = time.monotonic()
        self.http_requests = defaultdict(int)  # (method, modulo, status) -> int
        self.http_errors_5xx = defaultdict(int)  # modulo -> int
        self.lat_buckets = defaultdict(lambda: [0] * (len(BUCKETS_LATENCIA) + 1))  # modulo -> counts
        self.lat_sum = defaultdict(float)  # modulo -> float
        self.lat_count = defaultdict(int)  # modulo -> int
        self.audit_events = defaultdict(int)  # (evento, resultado) -> int
        self.db_up = 1

    def registrar_http(self, method, modulo, status, duracion_seg):
        with self.lock:
            self.http_requests[(method, modulo, str(status))] += 1
            if int(status) >= 500:
                self.http_errors_5xx[modulo] += 1
            buckets = self.lat_buckets[modulo]
            for idx, limite in enumerate(BUCKETS_LATENCIA):
                if duracion_seg <= limite:
                    buckets[idx] += 1
            buckets[-1] += 1  # +Inf
            self.lat_sum[modulo] += duracion_seg
            self.lat_count[modulo] += 1

    def registrar_auditoria(self, evento, resultado):
        with self.lock:
            self.audit_events[(evento, resultado)] += 1

    def set_db_up(self, ok):
        with self.lock:
            self.db_up = 1 if ok else 0

    def render(self):
        with self.lock:
            lineas = [
                "# HELP nomigest_http_requests_total Total de peticiones HTTP atendidas por la API.",
                "# TYPE nomigest_http_requests_total counter",
            ]
            for (method, modulo, status), valor in sorted(self.http_requests.items()):
                lineas.append(
                    f'nomigest_http_requests_total{{method="{_esc(method)}",modulo="{_esc(modulo)}",status="{_esc(status)}"}} {valor}'
                )

            lineas.extend([
                "# HELP nomigest_http_errors_5xx_total Total de respuestas HTTP 5xx por módulo.",
                "# TYPE nomigest_http_errors_5xx_total counter",
            ])
            for modulo, valor in sorted(self.http_errors_5xx.items()):
                lineas.append(f'nomigest_http_errors_5xx_total{{modulo="{_esc(modulo)}"}} {valor}')

            lineas.extend([
                "# HELP nomigest_http_request_duration_seconds Duración de peticiones HTTP por módulo.",
                "# TYPE nomigest_http_request_duration_seconds histogram",
            ])
            for modulo in sorted(self.lat_count.keys()):
                counts = self.lat_buckets[modulo]
                mod_esc = _esc(modulo)
                for idx, limite in enumerate(BUCKETS_LATENCIA):
                    lineas.append(
                        f'nomigest_http_request_duration_seconds_bucket{{modulo="{mod_esc}",le="{limite}"}} {counts[idx]}'
                    )
                lineas.append(
                    f'nomigest_http_request_duration_seconds_bucket{{modulo="{mod_esc}",le="+Inf"}} {counts[-1]}'
                )
                lineas.append(
                    f'nomigest_http_request_duration_seconds_sum{{modulo="{mod_esc}"}} {self.lat_sum[modulo]:.6f}'
                )
                lineas.append(
                    f'nomigest_http_request_duration_seconds_count{{modulo="{mod_esc}"}} {self.lat_count[modulo]}'
                )

            lineas.extend([
                "# HELP nomigest_audit_events_total Eventos críticos de auditoría registrados.",
                "# TYPE nomigest_audit_events_total counter",
            ])
            for (evento, resultado), valor in sorted(self.audit_events.items()):
                lineas.append(
                    f'nomigest_audit_events_total{{evento="{_esc(evento)}",resultado="{_esc(resultado)}"}} {valor}'
                )

            uptime = time.monotonic() - self.inicio
            lineas.extend([
                "# HELP nomigest_db_up Estado de conectividad a la base de datos (1=arriba, 0=caída).",
                "# TYPE nomigest_db_up gauge",
                f"nomigest_db_up {self.db_up}",
                "# HELP nomigest_process_uptime_seconds Tiempo en ejecución del proceso API.",
                "# TYPE nomigest_process_uptime_seconds gauge",
                f"nomigest_process_uptime_seconds {uptime:.3f}",
            ])
            return "\n".join(lineas) + "\n"


def _esc(valor):
    return str(valor).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _crear_logger_jsonl(nombre, ruta_archivo):
    logger = logging.getLogger(nombre)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    handler = RotatingFileHandler(
        ruta_archivo,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(_JsonlFormatter())
    logger.addHandler(handler)
    return logger, handler


def cerrar_handlers_observabilidad(app):
    """Cierra los FileHandlers abiertos por una instancia de la aplicación."""
    for h in app.extensions.get("observabilidad_handlers", []):
        try:
            h.flush()
            h.close()
        except OSError:
            pass
    app.extensions["observabilidad_handlers"] = []


def _modulo_actual():
    if not has_request_context():
        return "sistema"
    if request.blueprint:
        return request.blueprint
    partes = [p for p in request.path.strip("/").split("/") if p]
    if len(partes) >= 2 and partes[0] == "api":
        return partes[1]
    return partes[0] if partes else "raiz"


def _usuario_actual_nombre(usuario_override=None):
    if usuario_override:
        return usuario_override
    if has_request_context() and g.get("usuario") is not None:
        return g.usuario.nombre_usuario
    return "anonimo"


def _ip_actual():
    if not has_request_context():
        return "-"
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or "-"


def _emitir_log(clave_logger, payload):
    if not has_app_context():
        return
    loggers = current_app.extensions.get("observabilidad_loggers", {})
    logger = loggers.get(clave_logger)
    if logger is not None:
        logger.info(payload)


def actualizar_estado_bd(ok):
    """Actualiza el gauge Prometheus `nomigest_db_up`."""
    if has_app_context() and "metricas" in current_app.extensions:
        current_app.extensions["metricas"].set_db_up(ok)


def registrar_auditoria(evento, resultado="ok", detalle=None, modulo=None, usuario_override=None):
    """Registra un evento de auditoría de negocio en `api_auditoria.jsonl` y en métricas."""
    if has_app_context() and "metricas" in current_app.extensions:
        current_app.extensions["metricas"].registrar_auditoria(evento, resultado)

    nivel = "INFO" if resultado == "ok" else "WARNING"
    payload = {
        "timestamp": ahora_iso(),
        "origen": "api_auditoria",
        "nivel": nivel,
        "request_id": g.get("request_id", "-") if has_request_context() else "-",
        "evento": evento,
        "modulo": modulo or _modulo_actual(),
        "usuario": _usuario_actual_nombre(usuario_override),
        "ip": _ip_actual(),
        "resultado": resultado,
        "detalle": sanitizar_datos(detalle or {}),
    }
    _emitir_log("auditoria", payload)


def registrar_error_interno(exc):
    """Registra excepciones no controladas (500) en `api_errores.jsonl`."""
    payload = {
        "timestamp": ahora_iso(),
        "origen": "api_errores",
        "nivel": "ERROR",
        "request_id": g.get("request_id", "-") if has_request_context() else "-",
        "metodo": request.method if has_request_context() else "-",
        "ruta": request.path if has_request_context() else "-",
        "modulo": _modulo_actual(),
        "usuario": _usuario_actual_nombre(),
        "tipo_error": type(exc).__name__,
        "mensaje": str(exc),
        "traceback": traceback.format_exc(),
    }
    _emitir_log("errores", payload)


def registrar_observabilidad(app):
    """Configura loggers JSONL, X-Request-ID, hooks HTTP y endpoint `/metrics`."""
    app.extensions["metricas"] = _MetricasPrometheus()
    app.extensions["observabilidad_loggers"] = {}
    app.extensions["observabilidad_handlers"] = []

    if app.config.get("LOG_HABILITADO", True):
        log_dir = app.config["LOG_DIR"]
        os.makedirs(log_dir, exist_ok=True)
        prefijo = f"nomigest.{id(app)}"
        archivos = {
            "acceso": os.path.join(log_dir, "api_acceso.jsonl"),
            "auditoria": os.path.join(log_dir, "api_auditoria.jsonl"),
            "errores": os.path.join(log_dir, "api_errores.jsonl"),
        }
        for clave, ruta in archivos.items():
            logger, handler = _crear_logger_jsonl(f"{prefijo}.{clave}", ruta)
            app.extensions["observabilidad_loggers"][clave] = logger
            app.extensions["observabilidad_handlers"].append(handler)

    @app.before_request
    def _iniciar_traza():
        g.inicio_perf = time.perf_counter()
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]

    @app.after_request
    def _registrar_respuesta(response):
        request_id = g.get("request_id") or uuid.uuid4().hex[:12]
        response.headers["X-Request-ID"] = request_id

        if request.path == "/metrics":
            return response

        inicio = g.get("inicio_perf")
        duracion_seg = max(0.0, time.perf_counter() - inicio) if inicio is not None else 0.0
        latencia_ms = round(duracion_seg * 1000.0, 2)
        modulo = _modulo_actual()
        status = response.status_code

        metricas = app.extensions.get("metricas")
        if metricas is not None:
            metricas.registrar_http(request.method, modulo, status, duracion_seg)

        nivel = "INFO" if status < 400 else ("WARNING" if status < 500 else "ERROR")
        resultado = "ok" if status < 400 else "error"
        payload = {
            "timestamp": ahora_iso(),
            "origen": "api_acceso",
            "nivel": nivel,
            "request_id": request_id,
            "metodo": request.method,
            "ruta": request.path,
            "modulo": modulo,
            "status_code": status,
            "latencia_ms": latencia_ms,
            "usuario": _usuario_actual_nombre(),
            "ip": _ip_actual(),
            "resultado": resultado,
        }
        _emitir_log("acceso", payload)
        return response

    @app.get("/metrics")
    def metricas_prometheus():
        return Response(
            app.extensions["metricas"].render(),
            status=200,
            mimetype="text/plain; version=0.0.4; charset=utf-8",
        )

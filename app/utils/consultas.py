"""Ayudas para listados: búsqueda, filtro de inactivos y paginación."""
from flask import request
from sqlalchemy import String, cast, or_

from ..extensions import db
from .errores import ErrorApi


def obtener_o_404(modelo, id_, mensaje="Registro no encontrado."):
    registro = db.session.get(modelo, id_)
    if registro is None:
        raise ErrorApi(mensaje, 404)
    return registro


def arg_bool(nombre, defecto=False):
    valor = request.args.get(nombre)
    if valor is None:
        return defecto
    return valor.lower() in ("1", "true", "si", "sí")


def filtrar_texto(consulta, columnas):
    """Aplica `?q=` como búsqueda parcial sobre varias columnas (RDF0204)."""
    q = (request.args.get("q") or "").strip()
    if not q:
        return consulta
    patron = f"%{q}%"
    return consulta.filter(or_(*[cast(c, String).ilike(patron) for c in columnas]))


def filtrar_activos(consulta, modelo):
    """Por defecto solo activos; `?inactivos=1` incluye también los inactivos."""
    if arg_bool("inactivos"):
        return consulta
    return consulta.filter(modelo.activo.is_(True))


def lista(consulta, serializar=None):
    """Respuesta estándar de listado: {"items": [...], "total": n}.

    Si se envía `?page=` se pagina (tamaño `per_page`, 20 por defecto).
    """
    serializar = serializar or (lambda r: r.to_dict())
    pagina = request.args.get("page", type=int)
    if pagina:
        por_pagina = min(request.args.get("per_page", 20, type=int), 100)
        resultado = db.paginate(consulta, page=pagina, per_page=por_pagina, error_out=False)
        return {
            "items": [serializar(r) for r in resultado.items],
            "total": resultado.total,
            "page": resultado.page,
            "pages": resultado.pages,
        }
    registros = consulta.all()
    return {"items": [serializar(r) for r in registros], "total": len(registros)}

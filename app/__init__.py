import os
import sqlite3

from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import Config
from .extensions import cors, db, jwt, migrate


@event.listens_for(Engine, "connect")
def _activar_fk_sqlite(dbapi_conn, _registro):
    # SQLite no valida llaves foráneas a menos que se active en cada conexión
    if isinstance(dbapi_conn, sqlite3.Connection):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    app.json.sort_keys = False
    app.json.ensure_ascii = False

    os.makedirs(app.instance_path, exist_ok=True)
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(
            app.instance_path, "nomigest.db"
        )

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    jwt.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    from . import models  # noqa: F401  registra los modelos para las migraciones

    from .api import registrar_blueprints
    registrar_blueprints(app)

    from .utils.errores import registrar_manejadores
    registrar_manejadores(app)

    from .cli import registrar_cli
    registrar_cli(app)

    from .utils.observabilidad import registrar_observabilidad
    registrar_observabilidad(app)

    return app

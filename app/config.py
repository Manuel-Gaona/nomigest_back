import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _default_log_dir():
    monitoreo = os.path.abspath(os.path.join(BASE_DIR, os.pardir, "nomigest_monitoreo"))
    if os.path.isdir(monitoreo):
        return os.path.join(monitoreo, "logs")
    return os.path.join(BASE_DIR, "logs")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "cambiar-esta-clave-en-produccion")
    # Sin DATABASE_URL se usa SQLite en instance/nomigest.db (ver create_app)
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Evita "MySQL server has gone away" con conexiones inactivas
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", SECRET_KEY)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.environ.get("JWT_HORAS", "8")))

    # Orígenes permitidos para CORS (Flutter web / pruebas desde navegador)
    CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "*")

    # Directorio centralizado de logs JSONL (configurable con NOMIGEST_LOG_DIR)
    LOG_DIR = os.environ.get("NOMIGEST_LOG_DIR") or _default_log_dir()
    LOG_HABILITADO = os.environ.get("NOMIGEST_LOG_HABILITADO", "1") == "1"


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    JWT_SECRET_KEY = "clave-de-pruebas-con-longitud-suficiente-32"
    LOG_HABILITADO = False

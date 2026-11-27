"""Punto de entrada Docker para NomiGest API: migraciones, seed, demo y arranque."""
import os
import subprocess
import sys


def _ejecutar(cmd):
    subprocess.run(cmd, check=True)


def main():
    _ejecutar([sys.executable, "-m", "flask", "db", "upgrade"])
    _ejecutar([sys.executable, "-m", "flask", "seed"])
    if os.environ.get("CARGAR_DEMO", "1") != "0":
        _ejecutar([sys.executable, "-m", "flask", "demo"])

    os.execvp(sys.executable, [sys.executable, "wsgi.py"])


if __name__ == "__main__":
    main()

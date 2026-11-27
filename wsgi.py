import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", "5005"))
    # host 0.0.0.0 para que el emulador o un teléfono en la misma red puedan conectarse
    app.run(host="0.0.0.0", port=puerto, threaded=True)

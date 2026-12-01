"""Arranca la aplicación.

Local (por defecto):  python run.py  ->  http://127.0.0.1:8000
Nube / contenedor:    APP_HOST=0.0.0.0 PORT=8080 APP_ACCESS_TOKEN=... python run.py   (ver app/settings.py)

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
import sys

import uvicorn

from app import settings

if __name__ == "__main__":
    try:
        cfg = settings.load()
    except settings.SettingsError as exc:
        sys.exit(f"Configuración inválida: {exc}")
    # uvicorn atiende SIGTERM y cierra con calma (lifespan de la app cierra las conexiones JDBC)
    uvicorn.run("app.web.server:app", host=cfg.host, port=cfg.port)

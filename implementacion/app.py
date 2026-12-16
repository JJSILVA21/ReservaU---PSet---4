"""Punto de entrada de la API HTTP de ReservaU (FastAPI + Uvicorn).

    uvicorn app:app --reload        # desarrollo
    python app.py                   # equivalente, sin recarga

Variables de entorno:
  RESERVAU_BACKEND   memoria (por defecto) o sqlite
  RESERVAU_SQLITE    archivo SQLite cuando el backend es sqlite (:memory:)
  RESERVAU_RELOJ     sistema (por defecto) o simulado (2026-12-01 08:00, para pruebas)
  RESERVAU_ZONA      zona horaria del reloj del sistema (America/Guayaquil)
  PORT               puerto de Uvicorn (8000)
"""
import os

import uvicorn

from adaptadores.entorno import crear_servicio
from adaptadores.externos import RelojSimulado, RelojSistema
from adaptadores.fastapi_app import crear_app


def construir_app():
    if os.getenv("RESERVAU_RELOJ", "sistema") == "simulado":
        reloj = RelojSimulado()
    else:
        reloj = RelojSistema(os.getenv("RESERVAU_ZONA", "America/Guayaquil"))
    servicio = crear_servicio(os.getenv("RESERVAU_BACKEND", "memoria"),
                              os.getenv("RESERVAU_SQLITE", ":memory:"), reloj)
    return crear_app(servicio)


app = construir_app()


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

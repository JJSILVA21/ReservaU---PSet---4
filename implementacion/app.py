"""Punto de entrada de la API HTTP de ReservaU (FastAPI + Uvicorn).

    uvicorn app:app --reload        # desarrollo
    python app.py                   # equivalente, sin recarga

Variables de entorno:
  RESERVAU_BACKEND   memoria (por defecto), sqlite o postgres
  RESERVAU_SQLITE    archivo SQLite cuando el backend es sqlite (:memory:)
  DATABASE_URL       URL de PostgreSQL cuando el backend es postgres, por ejemplo
                     postgresql://usuario:clave@host:5432/reservau
  RESERVAU_RELOJ     sistema (por defecto) o simulado (2026-12-01 08:00, para pruebas)
  RESERVAU_ZONA      zona horaria del reloj del sistema (America/Guayaquil)
  APP_ENV            entorno que informa GET /health (local)
  GIT_SHA            SHA del commit desplegado que informa GET /health (desconocido);
                     en Docker llega como argumento de construcción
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
    despliegue = dict(entorno=os.getenv("APP_ENV", "local"),
                      sha=os.getenv("GIT_SHA", "desconocido"))
    backend = os.getenv("RESERVAU_BACKEND", "memoria")
    if backend == "postgres":
        from adaptadores.postgres import AlmacenIdempotenciaPostgres
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            raise RuntimeError("RESERVAU_BACKEND=postgres necesita la variable DATABASE_URL.")
        # Reservas y claves de idempotencia en PostgreSQL: compartidas entre réplicas.
        return crear_app(crear_servicio(backend, dsn, reloj), AlmacenIdempotenciaPostgres(dsn),
                         **despliegue)
    servicio = crear_servicio(backend, os.getenv("RESERVAU_SQLITE", ":memory:"), reloj)
    return crear_app(servicio, **despliegue)


app = construir_app()


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

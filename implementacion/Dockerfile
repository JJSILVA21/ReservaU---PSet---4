# Imagen de la API de ReservaU (FastAPI + Uvicorn).
#
#   docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t reservau-api .
#   docker run -p 8000:8000 reservau-api                    # API en memoria
#   docker run --rm reservau-api python simulacion.py       # simulación
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencias en una capa aparte: si solo cambia el código, Docker reutiliza esta capa.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# SHA del commit desplegado y entorno, como argumentos de construcción.
# Pasan a variables de entorno para que GET /health los informe.
ARG GIT_SHA=desconocido
ARG APP_ENV=produccion
ENV GIT_SHA=${GIT_SHA} \
    APP_ENV=${APP_ENV} \
    PORT=8000

# La API no corre como root.
RUN useradd --create-home --uid 10001 reservau
USER reservau

EXPOSE 8000

# Docker marca el contenedor como unhealthy si /health no responde 200.
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ['PORT'], timeout=2)"

# Un solo proceso: listas de espera, caché y cola de avisos viven en memoria.
# Para escalar se agregan réplicas del contenedor detrás de un balanceador.
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]

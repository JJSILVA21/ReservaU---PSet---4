# ReservaU en producción · PSet 4

## Base y alcance

Elegimos el PSet 3 de Juan José Silva porque ya separaba las reglas del dominio, la coordinación de operaciones y los adaptadores. Los contratos de memoria y SQLite permiten contrastar PostgreSQL con dos implementaciones existentes. Los once escenarios de simulación ofrecen una referencia para comprobar que la migración conserva el comportamiento.

**Estado al 18 de diciembre de 2026.** En `dev` (a7c0e2f) se pueden ejecutar la API y la simulación. La web y los flujos de despliegue aún no están integrados. La interfaz Streamlit ([#25](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/25)) usa el cliente HTTP de la API v2 ([#23](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/23)) y dispone de un Dockerfile propio ([#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28)). La guía de configuración de GitHub Actions y Render está en [#30](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/30).

> **Pendiente antes de la entrega.** Al terminar la integración, completar este README con los PR fusionados y sus revisiones, la mediana de integración, las pruebas por nivel y sus tiempos, la cobertura y los dos ciclos TDD. Verificar los enlaces al pipeline verde, los servicios de Render, las imágenes de GHCR, la aprobación de producción y el rollback cronometrado con la restauración de main.

- [#15](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/15) · Requerimientos consolidados de ReservaU.
- [#17](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/17) · Despliegue, flujo de desarrollo y arquitectura hexagonal.
- [Simulación](implementacion/simulacion.py) · [Pruebas](#pruebas) · [Contribuciones](#contribuciones) · [Evidencias](#evidencias) · [Análisis de diseño](#análisis-de-diseño)

## Cómo ejecutar la API

La API está hecha con FastAPI y se sirve con Uvicorn. Desde la raíz del repositorio:

```bash
cd implementacion
python -m venv .venv
.venv\Scripts\activate          # Windows (en Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
uvicorn app:app --reload
```

La documentación interactiva queda en http://localhost:8000/docs, con todas las rutas de `/v1` y `/v2`.

| Variable | Valores | Por defecto |
|---|---|---|
| `RESERVAU_BACKEND` | `memoria`, `sqlite`, `postgres` | `memoria` |
| `RESERVAU_SQLITE` | ruta del archivo SQLite | `:memory:` |
| `DATABASE_URL` | URL de PostgreSQL, por ejemplo `postgresql://usuario:clave@host:5432/reservau` | obligatoria con `postgres` |
| `RESERVAU_RELOJ` | `sistema` (hora real) o `simulado` (fija en 2026-12-01 08:00) | `sistema` |
| `RESERVAU_ZONA` | zona horaria del reloj del sistema | `America/Guayaquil` |
| `APP_ENV` | entorno que informa `GET /health` | `local` (`produccion` en la imagen Docker) |
| `GIT_SHA` | SHA del commit desplegado que informa `GET /health`; en Docker llega como argumento de construcción | `desconocido` |
| `PORT` | puerto de Uvicorn con `python app.py` y en el contenedor | `8000` |

Con el reloj del sistema solo se pueden reservar fechas futuras. Para probar con las fechas de la simulación (2026-12-02), usa `RESERVAU_RELOJ=simulado`.

## Cómo ejecutar la simulación

La simulación levanta tres instancias de la API FastAPI detrás del balanceador y recorre 11 escenarios. Desde la raíz del repositorio:

```bash
cd implementacion
docker build -t reservau-api .
docker run --rm reservau-api python simulacion.py
```

La imagen arranca la API por defecto; por eso la simulación se pide con `python simulacion.py`. Sin Docker, con el entorno virtual activado: `python simulacion.py`.

## API HTTP con FastAPI

En el PSet 3, `ApiReservaU` simulaba el adaptador HTTP: recibía el método y la URL como texto y elegía la operación con un `match`. En el PSet 4 la reemplaza `adaptadores/fastapi_app.py`:

- Cada endpoint del contrato es una ruta FastAPI que llama directo al servicio `ReservaU`. `/pagos` existe solo en v2.
- Los errores del dominio se traducen a los mismos códigos de antes: `Conflicto` → 409, `PermissionError` → 403, `KeyError` → 404, datos inválidos o campo faltante → 422. Una ruta o un método fuera del contrato devuelve 404. Todos los errores mantienen el formato `{"error": "..."}`.
- `POST /v2/reservas` y `POST /v2/pagos` exigen `Idempotency-Key`. Usan el mismo `AlmacenIdempotencia`, que se puede inyectar con `crear_app(servicio, idempotencia)`.
- `franja` y `representar` (en `adaptadores/api.py`) siguen convirtiendo la franja entre v1 (`hora`) y v2 (`inicio`, `duracion_min`), así que el contrato no cambia.
- Las rutas son funciones síncronas: FastAPI las ejecuta en hilos, y los locks del servicio no bloquean el servidor.
- En la simulación, cada instancia del balanceador es una app FastAPI que recibe solicitudes HTTP reales mediante un cliente en proceso, sin abrir un puerto.

## Repositorio PostgreSQL `#pset4`

Con `RESERVAU_BACKEND=postgres`, la API guarda las reservas y las claves `Idempotency-Key` en PostgreSQL (`adaptadores/postgres.py`). Así varias réplicas de la API comparten los mismos datos y nada se pierde al reiniciar. La simulación sigue usando memoria y SQLite, y no necesita PostgreSQL.

### Cómo levantarlo en local

```bash
docker run -d --name reservau-pg -e POSTGRES_USER=reservau -e POSTGRES_PASSWORD=reservau \
  -e POSTGRES_DB=reservau -p 55432:5432 postgres:16-alpine

cd implementacion
# PowerShell
$env:RESERVAU_BACKEND="postgres"
$env:DATABASE_URL="postgresql://reservau:reservau@localhost:55432/reservau"
uvicorn app:app --reload
```

Las credenciales del ejemplo son solo para desarrollo. Al arrancar, la API crea las tablas si no existen. Si falta `DATABASE_URL`, no arranca y lo indica.

### Tablas

**`reservas`**: una fila por reserva, con una columna por campo.

| Columna | Tipo | Contenido |
|---|---|---|
| `id` | `TEXT` (llave primaria) | `R-n` para reservas, `B-n` para bloqueos |
| `estudiante`, `rol`, `recurso` | `TEXT` | Quién reserva, con qué rol y qué recurso |
| `fecha`, `inicio`, `duracion_min` | `DATE`, `TIME`, `INTEGER` | La franja |
| `calendarios` | `TEXT[]` | Unidades que ocupa; una cancha completa ocupa sus dos mitades |
| `estado`, `cambio`, `notas` | `TEXT` | Estado actual, momento del último cambio y notas |
| `actualizada` | `TIMESTAMPTZ` | Última escritura |

Tiene índices por `estudiante` (para "mis reservas") y por `fecha` (para la disponibilidad).

**`idempotencia`**: una fila por `(ruta, clave)`, con la firma del cuerpo, el código y la respuesta en JSONB. Las claves se conservan aunque la API se reinicie.

### Concurrencia entre réplicas

- **Cupo diario e identificadores:** cada transacción de reservas toma `LOCK TABLE reservas IN SHARE ROW EXCLUSIVE MODE`. Las escrituras de todas las réplicas pasan de una en una, así que dos solicitudes simultáneas no pueden superar el máximo de dos reservas por día ni repetir un `R-n`. Las lecturas no se bloquean.
- **Reintentos con la misma clave:** `AlmacenIdempotenciaPostgres` toma un `pg_advisory_xact_lock` por `(ruta, clave)`. Si un reintento llega a otra réplica mientras la primera solicitud se procesa, espera y recibe la misma respuesta. La operación se ejecuta una sola vez.
- **Pools separados:** el repositorio y el almacén de idempotencia usan pools de conexiones distintos. Una solicitud idempotente retiene una conexión mientras el servicio usa otra; con un pool compartido podrían agotarlo.

La conversión entre `Reserva` y fila (`a_fila`, `desde_fila` en `adaptadores/repositorios.py`) la comparten SQLite y PostgreSQL.

## Health y Docker `#pset4`

### `GET /health`

Informa el estado del despliegue. No lleva versión porque no es parte del contrato `/v1` y `/v2`.

```json
{"estado": "ok", "entorno": "produccion", "sha": "0f059cd"}
```

| Campo | De dónde sale |
|---|---|
| `estado` | `ok` si el repositorio responde. Con PostgreSQL ejecuta `SELECT 1`; memoria y SQLite siempre responden. |
| `entorno` | Variable `APP_ENV` |
| `sha` | Variable `GIT_SHA`, que en Docker llega como argumento de construcción |

Responde **200** con `"estado": "ok"` y **503** con `"estado": "degradado"` si PostgreSQL no responde. Cuando la base vuelve, `/health` vuelve a 200 sin reiniciar la API.

### Imagen de la API

El `Dockerfile` de `implementacion/` construye la imagen de la API. El SHA del commit se pasa al construir:

```bash
cd implementacion
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t reservau-api .

# API en memoria
docker run -p 8000:8000 reservau-api

# API con PostgreSQL (desde el contenedor, la base local se alcanza en host.docker.internal)
docker run -p 8000:8000 -e RESERVAU_BACKEND=postgres \
  -e DATABASE_URL=postgresql://reservau:reservau@host.docker.internal:55432/reservau reservau-api

curl localhost:8000/health
```

En PowerShell, el SHA se obtiene igual: `--build-arg GIT_SHA=$(git rev-parse --short HEAD)`.

| Detalle | Por qué |
|---|---|
| `ARG GIT_SHA` y `ARG APP_ENV` → `ENV` | Los argumentos de construcción solo existen al construir; al copiarlos a variables de entorno, la API los lee al arrancar. |
| `requirements.txt` se copia antes que el código | Si solo cambia el código, Docker reutiliza la capa de dependencias y el build es más rápido. |
| Usuario `reservau` | La API no corre como root. |
| `HEALTHCHECK` sobre `/health` | Docker marca el contenedor como `unhealthy` si la API o la base dejan de responder. |
| Un solo proceso de Uvicorn | Las listas de espera, la caché y la cola de avisos viven en memoria; para escalar se agregan contenedores, no workers. |
| `.dockerignore` | Deja fuera `.venv`, `__pycache__` y `.env`. |


## Contribuciones

Solo las fusiones en `dev` cuentan en la segunda columna. Los enlaces de revisión llevan al comentario o a la aprobación de cada integrante. Una raya indica que no se ha verificado evidencia en esta revisión del repositorio.

| Integrante | PR fusionados en dev | PR abiertos | Revisiones |
|---|---|---|---|
| Juan Espinosa Salazar (NotJD1) | [#1](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/1), [#2](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/2), [#3](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/3) | — | — |
| Adrián Vásquez Caicedo | — | [#23](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/23), [#25](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/25), [#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28) | — |
| Juan José Silva Campaña (JJSILVA21) | — | [#21](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/21), [#32](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/32), [#34](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/34) | — |
| Sergio Obando Mosquera (ser8743) | — | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8), [#10](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/10), [#30](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/30) | [#1](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/1#pullrequestreview-6363231913), [#2](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/2#pullrequestreview-6363291524), [#3](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/3#pullrequestreview-6363311438) |
| Martín Cevallos Salas (cevallosm5) | — | [#15](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/15), [#17](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/17), [#19](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/19) | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8#pullrequestreview-6382225278), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12#pullrequestreview-6382230375), [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13#pullrequestreview-6382234036) |
| Diana Echeverría Barzallo (Sorayaxoxo) | — | [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12), [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13) | — |

## Evidencias

| Control | Evidencia y alcance |
|---|---|
| Integración continua | [Ejecución 1](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/49690123988) y [ejecución 2](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/49693309033) del PR #8 fallaron. En la segunda, `calidad` falló a los 41 s y `punta_a_punta` se omitió. En la [ejecución 4](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50384137287), pytest no encontró pruebas y la cobertura quedó en 0 %. Falta validar la suite integrada. |
| Corrección TDD | [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13) reproduce la inscripción del titular en su propia lista de espera. El commit `1bb24e5` reporta dos pruebas fallidas y una exitosa. Tras la corrección pasaron las cuatro pruebas. Las capturas del PR documentan ambas fases. Queda por verificar el segundo ciclo en otro PR. |
| Despliegue | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8) propone desplegar automáticamente en dev y exigir aprobación independiente en prod. No se ha verificado una aprobación de producción. |
| Recuperación | [#10](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/10) propone `rollback.yml`. La ejecución en producción, su duración y la restauración del último SHA de main siguen sin evidencia. |

### Servicios y versiones

| Ambiente | API en Render | Web en Render | Imágenes previstas |
|---|---|---|---|
| dev | `reservau-api-dev` | `reservau-web-dev` | SHA de dev y tag `dev` |
| prod | `reservau-api-prod` | `reservau-web-prod` | SHA de main y tag `prod` |

Los nombres identifican los servicios de diseño. Las URL públicas y la publicación de los paquetes aún no están verificadas. El pipeline define `ghcr.io/jjsilva21/reservau-api` y `ghcr.io/jjsilva21/reservau-web`. Cada ambiente usa sus propias variables `API_URL` y `WEB_URL` y una base PostgreSQL independiente.

Para verificar una versión se consulta `GET /health` y se compara el campo `sha` con el commit esperado. La API y la web deben responder HTTP 200 en menos de cinco minutos. Para recuperar producción, se selecciona en Actions el flujo de rollback, se introduce el SHA de ambas imágenes existentes y otro integrante aprueba el despliegue. Se registra el tiempo hasta que termina `humo` y se repite la verificación al restaurar la versión de main.

## Pruebas

Los comandos siguientes corresponden a las ramas de pruebas. La revisión a7c0e2f aún no incluye esos archivos. Usar un entorno virtual con las dependencias de la API, `pytest` y `pytest-cov`. Ejecutar cada bloque desde la raíz del repositorio.

**Aislamiento.** El fixture del PR #12 vacía las tablas de reservas e idempotencia. Solo debe recibir una base de pruebas desechable. El comando limita la asignación de `DATABASE_URL` al proceso de pytest.

```bash
# Unitarias
(cd implementacion && python -m pytest tests/unitarias -v --durations=0)

# Integración con una base de pruebas dedicada
(cd implementacion && DATABASE_URL="${TEST_DATABASE_URL:?Falta la base de pruebas}" python -m pytest tests/integracion -v --durations=0)

# Cobertura conjunta de unitarias e integración
(cd implementacion && DATABASE_URL="${TEST_DATABASE_URL:?Falta la base de pruebas}" python -m pytest tests/unitarias tests/integracion --cov=dominio --cov=casos_de_uso --cov-fail-under=80)
```

Para las pruebas de punta a punta del PR #11, levantar la API y PostgreSQL con Compose. Esperar a que la API responda antes de iniciar la suite.

```bash
docker compose -p reservau up -d --build
curl -fsS http://localhost:8000/health
(cd implementacion && API_URL=http://localhost:8000 python -m pytest -m e2e -v --durations=0)
docker compose -p reservau down
```

| Nivel | Resultado reportado en la rama | Tiempo de la suite |
|---|---|---|
| Unitarias | [#21](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/21) · 4 pruebas exitosas | 0,02 s |
| Integración | [#32](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/32) · 15 pruebas exitosas con una advertencia. [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12) · 4 pruebas de pagos exitosas | 1,11 s para el #32 |
| Punta a punta | [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) · 13 pruebas exitosas y 7 excluidas por el marcador | Sin medición publicada |

Estos recuentos provienen de ejecuciones distintas. El [#34](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/34) reporta 18 pruebas exitosas con PostgreSQL temporal y una cobertura local del **90,51 %** al combinar los cambios de los PR #21, #32 y #34. La medición supera el mínimo del 80 % y queda pendiente de confirmación en CI.

### Escenarios del PSet 3

[E2E](https://github.com/JJSILVA21/ReservaU---PSet---4/blob/test/e2e-reservas/implementacion/tests/e2e/test_reservas_e2e.py) corresponde a `test_reservas_e2e.py`. [Pagos](https://github.com/JJSILVA21/ReservaU---PSet---4/blob/test/multi-instancia-pagos/implementacion/tests/integracion/test_dos_instancias_pagos.py) corresponde a `test_dos_instancias_pagos.py`. Las funciones de simulación identifican el comportamiento original. Una cobertura parcial exige comprobar aparte los casos indicados.

| Escenario | Nivel y justificación | Archivo o cobertura comprobada |
|---|---|---|
| 1. Búsqueda por nivel | E2E para comparar los recursos devueltos por HTTP en cada nivel | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) |
| 2. Cancha y mitades | E2E para comprobar que una reserva incompatible deja intacto el calendario | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) |
| 3. Límite diario | E2E para enfrentar dos solicitudes simultáneas por el último cupo | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) |
| 4. Oferta vencida y aceptada | Unitaria con reloj simulado para vencer la oferta a los 15 minutos | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) cubre aceptación. Falta vencimiento de `lista_de_espera()`. |
| 5. Caché | Unitaria con reloj simulado y contador de lecturas para detectar datos obsoletos | `cache()` sin prueba equivalente verificada |
| 6. Caída y recuperación de SMS | Unitaria con proveedor simulado para controlar reintentos y mensajes muertos | `notificaciones()` sin prueba equivalente verificada |
| 7. Respuestas de cobro perdidas | Integración con pasarela simulada para contar cargos tras dos pérdidas | E2E y Pagos cubren reenvíos. Falta verificar las dos pérdidas de `cobro(False)`. |
| 8. Reembolso y retención | Unitaria con reloj simulado y procesamiento de cola para comparar ambas ventanas | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) cubre cancelación. Falta verificar ambos resultados de `liquidaciones()`. |
| 9. Compatibilidad móvil | E2E para comparar las representaciones de la misma reserva en v1 y v2 | E2E · [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11) |
| 10. Caída durante el cobro | Integración con dos instancias FastAPI, una base compartida y una pasarela para detectar duplicados | Pagos · [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12) |
| 11. Contrato de persistencia | Integración con una fixture parametrizada para memoria, SQLite y PostgreSQL | `comparar_repositorios()` compara memoria y SQLite. Falta verificar el contrato en los tres motores. |

## Decisiones de operación

| Decisión objetivo | Requisito | Alternativa descartada | Qué se rompe sin ella | Ubicación prevista |
|---|---|---|---|---|
| Ramas cortas desde dev y promoción a main | RNF-16/17 | Integración al final | Los conflictos aparecen tarde | GitHub, rama por defecto y origen |
| Aprobación y checks sin excepciones | RNF-16 | Push directo | Se puede reducir la ventana de cancelación sin revisión | Reglas de dev y main |
| origen, calidad, punta_a_punta, publicar, desplegar y humo | RNF-16/17/22/25 | Publicación antes de pruebas | Se distribuye código sin validar | GitHub Actions |
| Desplegar por SHA y conservar imágenes | RNF-18/21/22 | Usar latest | No se puede reconstruir qué versión se ejecutó a partir del tag | GHCR y parámetro imgURL |
| Separar dev y prod | RNF-19/25 | Un entorno único | Las pruebas afectan a estudiantes | GitHub Environments y Render |
| Aprobación independiente en prod | RNF-25 | Aprobación propia | Una persona puede integrar y publicar sin control operativo | Entorno prod, Prevent self-review |
| Una base por ambiente | RNF-19 | Base compartida | Reservas ficticias visibles en producción | Render, DATABASE_URL por API |
| Secretos por ambiente | RNF-20 | Archivos con valores en Git | El historial conserva credenciales expuestas | GitHub Environments y Render |
| Rollback manual por SHA | RF-53, RNF-21 | Reconstruir una etiqueta antigua | Aumentan tiempo y variabilidad de recuperación | .github/workflows/rollback.yml |
| Streamlit usa HTTP v2 | RF-46 a RF-51, RNF-23/24 | Importar el dominio desde la interfaz | Se duplican reglas y se omite el control de reintentos | cliente.py y API_URL |

## Análisis de diseño

### 1. Integración continua

La mediana se calcula ordenando las horas entre created_at y merged_at de todos los PR fusionados en dev, sin incluir PR abiertos ni promociones a main. Para un número par se promedian las dos duraciones centrales. En la revisión inicial, los PR #1 a #3 ya estaban fusionados. Los tres se abrieron el 12 de diciembre y se fusionaron el 15. El #2 partió de la rama del #1 y el #3 de la del #2. GitHub cambió sus bases a dev al integrar sus dependencias. Las fechas relativas de GitHub no permiten atribuir el mayor retraso ni calcular horas exactas. Para un cambio de varios días, integraríamos partes compatibles y probadas detrás de una bandera desactivada en producción. La retiraríamos al completar la migración.

### 2. Entrega y despliegue continuos

El diseño de dev corresponde a despliegue continuo porque cada integración validada se publica automáticamente. Producción corresponde a entrega continua porque queda lista para desplegar y espera autorización. La revisión de código comprueba el cambio. La aprobación operativa considera el SHA, la salud de los servicios, el momento y la posibilidad de volver atrás.

### 3. Versionado

Los tags prod y latest pueden cambiar entre la aprobación y la descarga. El SHA identifica la revisión que debe ejecutar Render y permite contrastarla con /health. Para que la asociación sea estable, se conservan ambas imágenes sin sobrescribir el tag del SHA. Un PR puede cambiar o rechazarse, por lo que publicarlo antes del merge podría desplazar el tag del ambiente sin una integración válida.

### 4. Pruebas intermitentes

Investigaríamos la causa con logs del contenedor, estado inicial de los datos y tiempos. Si se trata de una dependencia externa, aislaríamos el comportamiento inestable con un doble en la prueba de negocio y mantendríamos una comprobación específica de la integración. Si es un problema de arranque, esperaríamos una señal de salud con límite. Reintentar para diagnosticar sirve, pero aceptar el primer verde oculta regresiones y reduce la confianza en el pipeline.

### 5. Disponibilidad

Tras 15 minutos sin tráfico, el primer acceso puede esperar el arranque de la web y luego el de la API. Humo debe consultar ambos con reintentos acotados y una fecha límite común de cinco minutos, manteniendo la comparación de SHA. RNF-11 exige soportar 430 solicitudes por segundo tras perder una instancia. Con una sola instancia gratuita por servicio no hay capacidad redundante. Bajo el supuesto del PSet 3 de 500 solicitudes por segundo por instancia, se necesitan como mínimo dos réplicas activas de API, balanceador con comprobación de salud y pruebas de carga. También habría que compartir la cola, la espera y los datos de caché que hoy residen en el proceso.

### 6. Actualización de disponibilidad

El otro estudiante se entera al volver a consultar la disponibilidad. Incluso con la pantalla abierta, la reserva debe revalidarse contra el calendario autoritativo. Para actualizar sin recargar toda la página, un fragmento de Streamlit podría consultar periódicamente la franja por HTTP. Si se requiere aviso inmediato, se podría emitir un evento SSE al confirmar la transacción y solicitar datos frescos. Con varias réplicas, distribuiríamos las invalidaciones mediante un canal compartido y resincronizaríamos al reconectar. Esta extensión es conceptual.

### 7. Actividad de equipos

El PSet 3 estima 20 lecturas y 1,5 escrituras por estudiante en la hora de inscripciones. La razón es 13,3 a 1, equivalente a 240 000 lecturas y 18 000 escrituras para 12 000 estudiantes. Como hipótesis inicial elegiríamos fan-out on write para equipos con una cantidad moderada de seguidores. Al confirmar una reserva, una tarea registraría su identificador en el feed de cada seguidor y evitaría duplicados por estudiante y evento. Así una consulta obtiene una lista ya ordenada. La proporción corresponde al sistema completo. Mediríamos consultas reales del feed y seguidores por equipo, porque un equipo masivo puede multiplicar las escrituras y justificar fan-out on read para ese caso.

## Verificación por incidente

Estos criterios describen cómo verificar cada control. Una ejecución solo acredita el resultado cuando existe un registro consultable del repositorio o del entorno correspondiente.

### 01 · Cancelación del capitán  /  RF-17 a RF-19 · RNF-16
Con reloj simulado, cancelar como capitán a 24 h exactas y a 23 h 59 min. Esperar cancelación a tiempo y no-show, respectivamente. A 3 h, un estudiante regular cancela a tiempo y el capitán no. Nivel unitario. Conservar el resultado de calidad y las reglas de ambas ramas. Si se publica la regresión, restaurar el SHA anterior mediante RNF-21.

### 02 · Límite diario  /  RF-40 · RNF-10 y RNF-17
Con una reserva activa, lanzar dos solicitudes simultáneas en franjas distintas para el mismo estudiante, recurso y día. Debe prosperar solo una. Conservar la ejecución de integración en calidad y el contrato de los tres repositorios. Ante una regresión, revertir y auditar las reservas excedentes.

### 03 · Python incompatible  /  RNF-02 y RNF-18
Levantar Compose en limpio y ejecutar punta_a_punta. Contrastar el SHA de la imagen publicada con el del servicio. Conservar logs de construcción y humo. Si no arranca, recuperar las imágenes anteriores.

### 04 · Datos de prueba  /  RNF-19
Comparar destinos de conexión sin mostrar credenciales y verificar el aislamiento de una reserva de dev. Conservar la configuración censurada y el resultado. Si existe contaminación, detener las pruebas, corregir el destino y reconciliar los registros afectados.

### 05 · Credenciales  /  RNF-20
Revisar historial y configuración por ambiente antes de publicar. Conservar el informe sin valores. Ante exposición, revocar y rotar las credenciales, actualizar los servicios y verificar el acceso. Un rollback de imagen no revoca secretos.

### 06 · Recuperación  /  RF-53 · RNF-21
Conservar el enlace a rollback.yml, SHA inicial y recuperado, aprobación, duración y resultado de humo. Volver al último SHA de main y verificar ambos servicios.

### 07 · Versión desplegada  /  RF-52 · RNF-22
Comparar /health con dev o main según ambiente. Conservar respuestas y registro de humo. Si divergen, revisar imgURL y desplegar el SHA correcto o recuperar el último válido.

## ¿Qué pasó con la Facade?

En el PSet 2, `ReservaFacade` era la entrada para reservar, cancelar y bloquear. Desde el PSet 3, `ReservaU` coordina esos casos de uso y el adaptador HTTP recibe las solicitudes (desde el PSet 4, FastAPI en `adaptadores/fastapi_app.py`). Las reglas quedan en el dominio; la base de datos y los servicios de correo y SMS quedan en adaptadores, así se pueden cambiar sin modificar las reglas de reserva.

## Escalabilidad

**Carga.** En la hora de inscripciones, 12 000 estudiantes generan `12 000 × (20 + 1,5) = 258 000` solicitudes. En el minuto pico llega el 10 %, es decir, `25 800 ÷ 60 = 430` solicitudes por segundo. Como cada servidor soporta 500, hacen falta **dos servidores como mínimo** para aguantar la caída de uno. La simulación usa tres.

**Balanceo.** Usamos RR porque las instancias tienen la misma capacidad. El balanceador reparte las solicitudes por turnos y salta las instancias caídas. Si cae el único balanceador, la aplicación queda inaccesible. En caso de producción, habría un segundo balanceador que pueda asumir su dirección.

**Partición.** Se usaría el hash del identificador del recurso para repartir los datos. Las dos mitades de una cancha usan la clave de la cancha principal para poder reservarlas juntas. Esto reparte los recursos entre particiones, aunque un recurso muy popular todavía puede concentrar carga. Las nuevas sedes agregan recursos al mismo esquema. Si se conserva el número de particiones, los datos existentes se quedan donde están.

| Consulta | Particiones | Dónde lee? Por qué? |
|---|---|---|
| Disponibilidad de un recurso en una fecha | Una | Caché. Si no hay resultado guardado, consulta la primaria del recurso. |
| Mis reservas | Varias, combinando resultados | Primarias, para que el estudiante vea su reserva recién guardada. |
| Ocupación semanal por sede | Varias, sumando resultados | Réplicas de lectura, porque el reporte tolera retraso. |
| Verificación antes de reservar | Una, incluida la cancha completa y sus mitades | Primaria, en la misma transacción que guarda la reserva. |

En producción, cada partición tendría una réplica sincronizada para asumir las escrituras si falla su primaria. La partición y la replicación son propuestas de producción. La simulación usa memoria o SQLite.

**Caché y CDN.** Se guarda la disponibilidad por espacio, fecha y franja durante 30 segundos. Si el dato no está en caché, se consulta el repositorio y se guarda el resultado. Al ocupar o liberar una franja, se borran las entradas afectadas para reflejar el cambio enseguida. en este caso, el plazo de 30 segundos limita el desfase si se retrasa la invalidación. Por otro lado, el CDN sive fotos y mapas desde ubicaciones cercanas a los usuarios; la caché de la aplicación guarda resultados de disponibilidad.

**Eventos y colas.** Dentro del proceso, el Observer avisa a la caché y a la lista de espera cuando se ocupa o se libera una franja. Si falla la actualización de la caché, la confirmación vuelve a consultar el calendario. En producción, se guardaría el evento con el cambio de reserva para poder reenviarlo si un receptor falla o corre en otro servidor. Las notificaciones van por cola. i falla el envío, se reintenta y al tercer fallo el mensaje queda en una cola de revisión. La reserva sigue confirmada. Los resultados de cancelación también van por cola a Pagos, que puede procesarlos cuando vuelva a estar disponible.

## Contrato REST

`/{v}` representa `/v1` y `/v2`. En v1, `hora` es un entero y representa un bloque de 60 minutos. Creamos v2 porque las salas también pueden empezar a la media hora y durar 30, 60 o 90 minutos. En v2, la franja se envía con `inicio` en formato `HH:MM` y `duracion_min`.

| Método | Ruta | Cuerpo o parámetros | Respuestas | ¿Idempotente? |
|---|---|---|---|---|
| GET | `/{v}/disponibilidad` | Consulta con `nodo`, `fecha` y franja | 200 recursos disponibles, 404 nodo desconocido, 422 franja inválida o campo faltante | Sí |
| GET | `/{v}/reservas` | Consulta con `estudiante` | 200 lista de reservas, 422 falta `estudiante` | Sí |
| GET | `/{v}/reservas/{id}` | Sin cuerpo | 200 reserva, 404 reserva inexistente | Sí |
| POST | `/v1/reservas` | `estudiante`, `recurso`, `fecha`, `hora` y `rol` opcional | 201 reserva confirmada, 404 recurso desconocido, 409 conflicto, 422 datos inválidos o campo faltante | No |
| POST | `/v2/reservas` | `estudiante`, `recurso`, `fecha`, `inicio`, `duracion_min` y `rol` opcional | 201 reserva confirmada, 404 recurso desconocido, 409 conflicto, 422 datos o clave inválidos o campo faltante | Sí, con `Idempotency-Key` |
| POST | `/{v}/reservas/{id}/cancelacion` | `estudiante` y `rol` opcional | 200 resultado de la cancelación, 403 sin permiso, 404 reserva inexistente, 409 estado incompatible, 422 falta `estudiante` | Sí en su efecto. Repetir devuelve 409. |
| POST | `/{v}/espera` | `estudiante`, `recurso`, `fecha`, franja y `rol` opcional | 201 inscrito, 404 recurso desconocido, 409 franja libre o inscripción duplicada, 422 datos inválidos o campo faltante | No |
| GET | `/{v}/ofertas` | Consulta con `estudiante` | 200 lista de ofertas, 422 falta `estudiante` | Sí |
| POST | `/{v}/ofertas/{id}/aceptacion` | `estudiante` | 201 reserva confirmada, 403 oferta de otra persona, 409 oferta no disponible, 422 falta `estudiante` | Sí en su efecto. Repetir devuelve 409. |
| POST | `/v2/pagos` | `reserva_id` y `monto` | 201 cobro confirmado, 404 sin orden de cobro, 422 monto o clave inválidos o campo faltante | Sí, con `Idempotency-Key` |
| POST | `/{v}/recurrentes` | `estudiante`, `recurso`, `fecha`, franja y `rol` con valor `capitan`. `semanas`, `equipo` y `notas` son opcionales. | 201 serie creada, 403 sin permiso, 404 recurso desconocido, 409 conflicto, 422 datos inválidos o campo faltante | No |
| POST | `/{v}/bloqueos` | `estudiante`, `motivo`, `destinos` con recurso y fecha, franja y `rol` con valor `administrador`. `equipo` es opcional. | 201 bloqueos creados, 403 sin permiso, 404 destino desconocido, 409 conflicto, 422 datos inválidos o campo faltante | No |

`POST /v2/reservas` y `POST /v2/pagos` requieren `Idempotency-Key`. Con la misma clave y los mismos datos, se devuelve el resultado anterior. Reutilizar la clave con otros datos devuelve 422. El balanceador devuelve 503 si todas las instancias están caídas y simula un 504 cuando se pierde una respuesta.

## Decisiones de diseño del dominio y la API

| Decisión | Requisito | Alternativa descartada | Qué se rompe sin ella | Clases y métodos |
|---|---|---|---|---|
| Arquitectura hexagonal | RNF-14 | Poner la base de datos y el SMS en el dominio | Cambiar de proveedor obliga a tocar las reglas. | `ReservaU`, `RepositorioReservas`, `Notificador` |
| Calendario | RF-39, RF-40 | Contar reservas antes de guardar | Dos solicitudes a la vez pueden superar el cupo. | `Calendario.agregar`, `RepositorioSQLite.transaccion` |
| Lista de espera | RF-41, RF-42 | Dejar que cualquiera reclame el turno | Se pierde el orden o se acepta una oferta vencida. | `ListaEspera.ofrecer`, `ListaEspera.cerrar` |
| Garantía | RF-43, RF-44 | Manejar los pagos dentro de Reservas | Reservas y Pagos pueden aplicar resultados distintos al mismo cobro. | `Garantia.liquidar`, `Pagos.procesar` |
| Composite | RF-37, RF-39 | Una búsqueda distinta por cada tipo de espacio | Agregar un nivel al campus obliga a cambiar la búsqueda. | `Grupo.buscar`, `Recurso.buscar` |
| Observer | RF-41, RF-42, RNF-12 | Avisar a cada receptor desde el calendario | Agregar una reacción obliga a cambiar la lógica de reserva. | `Eventos.suscribir`, `Eventos.publicar` |
| Caché | RNF-12, RNF-13 | Consultar siempre el repositorio | Las búsquedas repetidas agregan carga a la base de datos. | `CacheDisponibilidad.buscar`, `invalidar` |
| Cola | RF-44, RNF-09 | Enviar avisos y liquidar dentro de la solicitud | Una caída externa interrumpe la respuesta al usuario. | `ColaNotificaciones.procesar`, `Pagos.procesar` |
| Idempotencia | RNF-08 | Cobrar de nuevo en cada intento | Un reintento puede duplicar el cargo. | `AlmacenIdempotencia.ejecutar`, `Pagos.cobrar` |
| Versionado | RF-45 | Cambiar el formato en v1 | Las aplicaciones antiguas dejan de funcionar. | Routers `/v1` y `/v2` de `crear_app`, `franja`, `representar` |
| API con FastAPI | RF-45, RNF-14 | Mantener el enrutamiento manual de `ApiReservaU` | Cada ruta nueva obliga a tocar un `match` central, y no hay documentación ni validación de parámetros. | `crear_app`, `traducir`, `AlmacenIdempotencia.ejecutar` |
| Balanceo | RNF-11 | Una sola instancia | Su caída deja el sistema fuera de servicio. | `Balanceador.solicitar`, `Instancia.saludable` |
| Partición | RNF-15 | Partir solo por sede | La sede más usada concentra la carga. | Diseño de producción, PDF 04 |
| Repositorio PostgreSQL `#pset4` | RNF-08, RNF-11, RNF-15 | Seguir con SQLite o con memoria | Cada réplica tendría sus propios datos y un reinicio borraría reservas y claves de idempotencia. | `RepositorioPostgres.transaccion`, `AlmacenIdempotenciaPostgres.ejecutar` |
| Health con SHA `#pset4` | RNF-11 | Revisar a mano qué versión está desplegada | No se sabe qué commit corre en cada contenedor, y el balanceador no puede detectar una instancia sin base de datos. | `GET /health`, `base_disponible`, `HEALTHCHECK` del Dockerfile |
| Réplicas | RNF-11, RNF-13, RNF-15 | Usar la misma base para todos los reportes | Los reportes compiten con las reservas y una caída deja el sistema sin respaldo. | Diseño de producción, PDF 04 |

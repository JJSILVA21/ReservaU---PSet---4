# ReservaU a escala — PSet 4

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

## Qué pasó con la Facade?

En el PSet 2, `ReservaFacade` era la entrada para reservar, cancelar y bloquear. El cambi es que, ahora en el PSet 3, `ReservaU` coordina esos casos de uso y el adaptador HTTP recibe las solicitudes (desde el PSet 4, FastAPI en `adaptadores/fastapi_app.py`). Las reglas quedan en el dominio; la base de datos y los servicios de correo y SMS quedan en adaptadores, así se pueden cambiar sin modificar las reglas de reserva.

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

## Decisiones de diseño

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
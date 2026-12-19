# ReservaU en producción · PSet 4

## Base y alcance

Elegimos el PSet 3 de Juan José Silva porque ya separaba las reglas del dominio, la coordinación de operaciones y los adaptadores. Los contratos de memoria y SQLite permiten contrastar PostgreSQL con dos implementaciones existentes. Los once escenarios de simulación ofrecen una referencia para comprobar que la migración conserva el comportamiento.

La [web de producción](https://reservau-webprod.onrender.com) permite consultar disponibilidad, reservar y cancelar, gestionar garantías, inscribirse en espera y aceptar ofertas. Los capitanes pueden solicitar series y los administradores gestionar bloqueos. La barra lateral selecciona un usuario de demostración sin autenticación. Streamlit llama a FastAPI por HTTP v2. Los clientes v1 siguen usando las mismas reservas.

[Requerimientos](08-requerimientos-pset4.pdf) · [Despliegue](09-despliegue.pdf) · [Flujo de desarrollo](10-flujo-desarrollo.pdf) · [Arquitectura hexagonal](11-arquitectura-hexagonal.pdf) · [Configuración de CI/CD](docs/ci-cd.md)

[Pruebas](#pruebas) · [Contribuciones](#contribuciones) · [Evidencias](#evidencias) · [Decisiones](#decisiones-de-operación) · [Análisis](#análisis-de-diseño) · [Incidentes](#verificación-por-incidente)

## Inicio rápido con Docker Compose

Con Git, Docker y Compose v2, ejecutar en Bash:

```bash
git clone https://github.com/JJSILVA21/ReservaU---PSet---4.git
cd ReservaU---PSet---4
GIT_SHA=$(git rev-parse HEAD) docker compose up -d --build
docker compose ps
curl --retry 15 --retry-connrefused --retry-delay 2 -fsS http://localhost:8000/health
```

[Compose](docker-compose.yml) inicia PostgreSQL 16, la [API](http://localhost:8000/health) y la [web](http://localhost:8501). Esperar a que la base esté sana y la API responda con estado `ok`. Abrir la web, seleccionar un estudiante y consultar una fecha futura. En [Swagger UI](http://localhost:8000/docs) se pueden consultar las rutas de v1 y v2. Para detener el conjunto, ejecutar `docker compose down` desde la raíz.

Los valores locales predeterminados funcionan sin `.env`. Para personalizarlos, consultar [.env.example](.env.example). La web resuelve `http://api:8000` dentro de la red de Compose. Los hooks de Render solo se configuran en GitHub Environments.

Para reproducir los once escenarios del PSet 3, ejecutar `docker compose run --rm --no-deps api python simulacion.py` desde la raíz después de construir las imágenes.

## Contribuciones

La tabla recoge los 24 PR fusionados en `dev` hasta el [#49](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/49) y enlaza las revisiones comentadas de cada integrante.

| Integrante | PR fusionados en dev | Revisiones con comentarios |
|---|---|---|
| Juan Espinosa Salazar (NotJD1) | [#1](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/1), [#2](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/2), [#3](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/3) | [#41](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/41#pullrequestreview-6421467780), [#43](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/43#pullrequestreview-6421538855), [#46](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/46#pullrequestreview-6421544408) |
| Adrián Vásquez Caicedo (GuitarSamo17) | [#23](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/23), [#25](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/25), [#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28) | [#10](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/10#discussion_r4980173485), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12#discussion_r4980149736), [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13#discussion_r4980083019) |
| Juan José Silva Campaña (JJSILVA21) | [#21](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/21), [#32](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/32), [#34](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/34), [#36](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/36), [#40](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/40), [#43](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/43), [#46](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/46) | [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11#discussion_r4978472379), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12#discussion_r4978222577), [#15](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/15#pullrequestreview-6420205680), [#17](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/17#pullrequestreview-6420231801), [#23](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/23#pullrequestreview-6418473057), [#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28#pullrequestreview-6420291636), [#30](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/30#pullrequestreview-6421167345), [#38](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/38#pullrequestreview-6420453041), [#41](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/41#pullrequestreview-6421178052), [#44](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/44#pullrequestreview-6421164414) |
| Sergio Obando Mosquera (ser8743) | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8), [#10](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/10), [#30](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/30), [#38](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/38) | [#1](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/1#discussion_r4939403169), [#2](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/2#discussion_r4939455148), [#3](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/3#discussion_r4939473044), [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11#discussion_r4982325812), [#36](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/36#discussion_r4985148765), [#43](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/43#discussion_r4985885138), [#46](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/46#discussion_r4985806587) |
| Martín Cevallos Salas (cevallosm5) | [#15](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/15), [#17](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/17), [#19](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/19) | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8#pullrequestreview-6382225278), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12#pullrequestreview-6382230375), [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13#pullrequestreview-6382234036) |
| Diana Echeverría Barzallo (Sorayaxoxo) | [#11](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/11), [#12](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/12), [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13), [#41](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/41) | [#8](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/8#pullrequestreview-6416703905), [#10](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/10#pullrequestreview-6416703693), [#21](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/21#pullrequestreview-6416703115), [#25](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/25#pullrequestreview-6420149923), [#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28#pullrequestreview-6420533571), [#30](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/30#pullrequestreview-6416703376), [#32](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/32#pullrequestreview-6419630836), [#34](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/34#pullrequestreview-6419635009), [#40](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/40#pullrequestreview-6420759111), [#49](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/49#pullrequestreview-6421282118) |

## Evidencias

| Comprobación | Resultado |
|---|---|
| TDD [#43](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/43) · RF-05 | [Rojo](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/29dd588) con tres fallos y [verde](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/b51f3fe) con cuatro pruebas aprobadas. Antes de las 18:00 un estudiante puede reservar una cancha libre. La prioridad del capitán solo resuelve solicitudes coincidentes. |
| TDD [#46](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/46) · RNF-14 | [Rojo](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/bc330fe) con cinco fallos y [verde](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/2abdaa9) con cinco pruebas aprobadas. El servicio recibe los puertos de caché, notificaciones y pagos. |
| Lista de espera [#13](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/13) | La [prueba de regresión](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/1bb24e5) detectó que el titular podía entrar en su propia lista. La [corrección](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/156f9ad) rechaza esa inscripción. |
| CI | En la [ejecución roja](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/49693309033) falló `calidad` y se omitió `punta_a_punta`. En la [ejecución verde de dev](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437463571) se completó el despliegue automático. |
| Producción | El [PR #49](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/49) promovió `dev` a `main`. La [ejecución de producción](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387) registra la aprobación del entorno, el [despliegue](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387/job/155628367048) y la [verificación](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387/job/155628755543). |
| Recuperación · RNF-21 | [Rollback #1](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50438619543) de `92c6784` a `97a0efa` en 3 min 14 s, con aprobación incluida. [Humo](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50438619543/job/155630072641) detectó primero el SHA anterior y esperó al solicitado. |
| Restauración | [Rollback #2](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50439005946) devolvió producción a `92c6784`. La [comprobación final](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50439005946/job/155630815735) verificó el SHA de la API y HTTP 200 de la web. |

### Servicios y versiones

| Ambiente | Web | API | Versión de referencia del #49 |
|---|---|---|---|
| Desarrollo | [reservau-webdev](https://reservau-webdev.onrender.com) | [reservau-apidev/health](https://reservau-apidev.onrender.com/health) | [7a8cad2](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/7a8cad2) |
| Producción | [reservau-webprod](https://reservau-webprod.onrender.com) | [reservau-apiprod/health](https://reservau-apiprod.onrender.com/health) | [92c6784](https://github.com/JJSILVA21/ReservaU---PSet---4/commit/92c6784) |

Imágenes de [API](https://ghcr.io/jjsilva21/reservau-api) y [web](https://ghcr.io/jjsilva21/reservau-web). Para descargar la versión de producción del #49 con acceso de lectura a GHCR:

```bash
SHA=92c6784264587e60bc888cb19b454be0270cd017
docker pull ghcr.io/jjsilva21/reservau-api:$SHA
docker pull ghcr.io/jjsilva21/reservau-web:$SHA
```

Tras cada integración, comparar `sha` en `/health` con `git ls-remote origin refs/heads/dev refs/heads/main` según el ambiente. El job `humo` espera hasta cinco minutos. Solo comprueba el estado HTTP de la web, cuyo despliegue usa la misma etiqueta SHA que la API.

Para recuperar una versión, abrir [Rollback](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/workflows/rollback.yml), elegir **Run workflow** sobre `main` e introducir el SHA completo de las dos imágenes ya publicadas. Otro integrante aprueba `prod`. Verificar `humo` y repetir con el SHA actual de `main` para restaurar la última versión. El proceso reutiliza las imágenes y conserva los datos de PostgreSQL.

## Pruebas

Desde la raíz, usar Python 3.12, Docker y una terminal Bash. La base temporal de integración es independiente de Compose. **Las pruebas de dos instancias vacían tablas.** Usar únicamente una base desechable.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r implementacion/requirements.txt pytest pytest-cov ruff
docker run -d --rm --name reservau-test -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD=localtest postgres:16
until docker exec reservau-test pg_isready -U postgres; do sleep 1; done
export TEST_DATABASE_URL=postgresql://postgres:localtest@127.0.0.1:55432/postgres
cd implementacion
ruff check .
python -m pytest tests/unitarias
python -m pytest tests/integracion
python -m pytest -m "not e2e" --cov=dominio --cov=casos_de_uso --cov-report=term-missing --cov-fail-under=80
cd ..
docker stop reservau-test
unset TEST_DATABASE_URL
```

Para las pruebas de punta a punta, liberar primero los puertos 8000 y 8501 con `docker compose down` si sigue abierta la aplicación local. Desde la raíz y con el mismo entorno virtual activo, usar un proyecto de Compose separado. Las pruebas crean reservas a través de HTTP.

```bash
docker compose -p reservau-e2e up -d --build
API_URL=http://localhost:8000 python -m pytest -m e2e
docker compose -p reservau-e2e down
```

### Resultados del [CI de producción](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387)

| Nivel | Aprobadas | Tiempo | Evidencia |
|---|---:|---:|---|
| Unitarias | 24 | ≈ 0,12 s | [calidad](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387/job/155627084239) · siete archivos |
| Integración | 37 | ≈ 1,85 s | [calidad](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387/job/155627084239) · 15 de API, 18 de contrato y 4 de dos instancias |
| Punta a punta | 13 | 1,09 s | [punta_a_punta](https://github.com/JJSILVA21/ReservaU---PSet---4/actions/runs/50437959387/job/155627387003) · HTTP contra Compose |

**74 pruebas aprobadas y 91,31 % de cobertura** en `dominio` y `casos_de_uso`. El mínimo exigido es 80 %. Pytest reportó 3,01 s para las 61 pruebas de `calidad` juntas. Los tiempos por nivel dentro de ese job se estiman con las marcas del log UTC desde la selección (03:31:12.802) hasta el último archivo de integración (03:31:14.655) y el último de unitarias (03:31:14.775). El total de pytest incluye también preparación y cierre.

### Escenarios del PSet 3

| Escenario | Nivel y razón | Archivo |
|---|---|---|
| 1. Búsqueda por nivel | E2E compara las respuestas HTTP por nodo del campus. | [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 2. Cancha y mitades | E2E comprueba que un conflicto deja intacto el calendario. | [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 3. Límite diario | E2E enfrenta solicitudes simultáneas por el último cupo. | [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 4. Lista de espera | Una prueba unitaria controla el vencimiento y la reasignación. E2E acepta la oferta por HTTP. | [test_lista_espera.py](implementacion/tests/unitarias/test_lista_espera.py) y [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 5. Caché | Integración comprueba la invalidación al reservar y cancelar. | [test_api_reservau.py](implementacion/tests/integracion/test_api_reservau.py) |
| 6. Fallo de SMS | Integración simula la recuperación del proveedor y el tercer fallo que agota los reintentos. | [test_api_reservau.py](implementacion/tests/integracion/test_api_reservau.py) |
| 7. Pérdida de respuestas | Integración pierde dos respuestas y cuenta los cargos. E2E comprueba la reutilización de la clave. | [test_api_reservau.py](implementacion/tests/integracion/test_api_reservau.py) y [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 8. Reembolso y retención | Integración procesa la cola y compara cancelación a tiempo y ausencia. | [test_api_reservau.py](implementacion/tests/integracion/test_api_reservau.py) |
| 9. Compatibilidad móvil | E2E consulta la misma reserva desde v1 y v2. | [test_reservas_e2e.py](implementacion/tests/e2e/test_reservas_e2e.py) |
| 10. Caída durante el pago | Integración reintenta en otra instancia con la misma base y comprueba que hay un único cargo. | [test_dos_instancias_pagos.py](implementacion/tests/integracion/test_dos_instancias_pagos.py) |
| 11. Persistencia | Integración aplica el mismo contrato de transacción y concurrencia a memoria, SQLite y PostgreSQL. | [test_contrato_repositorios.py](implementacion/tests/integracion/test_contrato_repositorios.py) |

## Decisiones de operación

| Decisión | Requisito | Alternativa descartada | Qué se rompe sin ella | Configuración |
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

Hasta el [#49](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/49), la mediana de los 26 PR fusionados fue **9,23 h**. Ordenamos las diferencias entre `merged_at` y `created_at` de GitHub y promediamos los dos valores centrales ([#28](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/28) y [#25](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/25)). Si se excluyen las promociones #44 y #49, la mediana de los 24 PR hacia `dev` fue **9,36 h**.

El [#2](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/2) tardó **76 h 11 min 2 s**. El adaptador PostgreSQL partía del cambio de FastAPI del [#1](https://github.com/JJSILVA21/ReservaU---PSet---4/pull/1). Ambos estuvieron abiertos en paralelo y el #2 se fusionó 4 min 9 s después del #1. La dependencia explica el orden de integración. El historial no permite atribuir toda la espera a una sola causa.

Para un cambio de varios días, integraríamos primero el contrato compatible y luego la implementación en PR pequeños con pruebas. Mantendríamos la función desactivada en producción mediante una bandera hasta validar el flujo completo en desarrollo.

### 2. Entrega y despliegue continuos

El flujo de dev corresponde a despliegue continuo porque cada integración validada se publica automáticamente. Producción corresponde a entrega continua porque queda lista para desplegar y espera autorización. La revisión de código comprueba el cambio. La aprobación operativa considera el SHA, la salud de los servicios, el momento y la posibilidad de volver atrás.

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

Las reglas de [protección de ramas](docs/ci-cd.md#6-protección-de-ramas) exigen revisión y los checks `calidad` y `punta_a_punta`. En `main`, `origen` comprueba además que el PR venga de `dev`. El [pipeline](.github/workflows/ci.yml) y las [ejecuciones enlazadas](#evidencias) permiten seguir cada control. Ante una regresión de código se aplica el [rollback](.github/workflows/rollback.yml) del SHA anterior. El ejercicio medido tomó 3 min 14 s frente al límite de 10 min.

| Incidente | Prevención y evidencia | Acción adicional |
|---|---|---|
| Cancelación del capitán · RF-17 a RF-19, RNF-16 | [Prueba unitaria](implementacion/tests/unitarias/test_cancelacion.py) en `calidad`. A 24 h se cancela, a 23 h 59 min y a 12 h se registra ausencia. Cambiar a 2 h rompe los dos últimos casos e impide la fusión. | Revisar garantías afectadas. |
| Cupo diario · RF-40, RNF-17 | [Contrato concurrente](implementacion/tests/integracion/test_contrato_repositorios.py) en `calidad` y [escenario 3](implementacion/tests/e2e/test_reservas_e2e.py) en `punta_a_punta`. | Auditar los cupos excedidos. |
| Python incompatible · RNF-18 | `punta_a_punta` levanta [Compose](docker-compose.yml). Antes de subir las imágenes, `publicar` arranca la API y prueba su salud. | Recuperar las imágenes validadas. |
| Datos de prueba · RNF-19 | PostgreSQL temporal en CI y [bases separadas](docs/ci-cd.md) en Render. Verificar que un identificador creado en desarrollo no exista en producción. | Aislar la conexión errónea y reconciliar datos. |
| Credenciales · RNF-20 | [.env.example](.env.example) identifica las variables. Revisar el diff y el historial sin reproducir valores. Los checks de pruebas no detectan todos los secretos. | Revocar y rotar la credencial. Cambiar de imagen no la invalida. |
| Recuperación · RF-53, RNF-21 | [Rollback y restauración](#evidencias) con verificación de imágenes, aprobación de producción y humo. | Comprobar ambos servicios antes de cerrar el incidente. |
| Versión incorrecta · RF-52, RNF-22 | El job `humo` contrasta el SHA de la API y el HTTP 200 de la web en cinco minutos. | Revisar `imgURL` y recuperar el último SHA válido. |

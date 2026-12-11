# ReservaU a escala — PSet 3

## Cómo ejecutar la simulación

Desde la raíz del repositorio:

```bash
cd psets/pset-03/implementacion
docker build -t reservau-v3 .
docker run --rm reservau-v3
```

## Qué pasó con la Facade?

En el PSet 2, `ReservaFacade` era la entrada para reservar, cancelar y bloquear. El cambi es que, ahora en el PSet 3, `ReservaU` coordina esos casos de uso y `ApiReservaU` recibe las solicitudes HTTP. Las reglas quedan en el dominio; la base de datos y los servicios de correo y SMS quedan en adaptadores, así se pueden cambiar sin modificar las reglas de reserva.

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
| Versionado | RF-45 | Cambiar el formato en v1 | Las aplicaciones antiguas dejan de funcionar. | `ApiReservaU.recibir`, `franja`, `representar` |
| Balanceo | RNF-11 | Una sola instancia | Su caída deja el sistema fuera de servicio. | `Balanceador.solicitar`, `Instancia.saludable` |
| Partición | RNF-15 | Partir solo por sede | La sede más usada concentra la carga. | Diseño de producción, PDF 04 |
| Réplicas | RNF-11, RNF-13, RNF-15 | Usar la misma base para todos los reportes | Los reportes compiten con las reservas y una caída deja el sistema sin respaldo. | Diseño de producción, PDF 04 |
"""Adaptador HTTP de entrada construido con FastAPI.

Reemplaza al adaptador HTTP simulado (ApiReservaU): cada endpoint del contrato
/v1 y /v2 es una ruta FastAPI que llama directo al servicio ReservaU.
Los helpers del contrato (franja, representar, Parametros) se reutilizan
para que los formatos y las validaciones de cada versión no cambien.

POST /v2/reservas y POST /v2/pagos exigen Idempotency-Key: con la misma clave
y el mismo cuerpo se devuelve la respuesta anterior; con otro cuerpo, 422.
"""
import json

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from adaptadores.api import AlmacenIdempotencia, Parametros, franja, representar
from dominio.modelo import Conflicto


async def cuerpo_json(request: Request) -> Parametros:
    """Lee el cuerpo como objeto JSON. Un campo faltante produce 422 al usarlo."""
    crudo = await request.body()
    try:
        datos = json.loads(crudo) if crudo else {}
    except ValueError:
        datos = None
    if not isinstance(datos, dict):
        raise ValueError("El cuerpo debe ser un objeto JSON.")
    return Parametros(datos)


def traducir(error):
    """Código y cuerpo HTTP de un error del dominio; None si no es del contrato."""
    if isinstance(error, Conflicto):
        return 409, {"error": str(error)}
    if isinstance(error, PermissionError):
        return 403, {"error": str(error)}
    if isinstance(error, KeyError):
        return 404, {"error": f"No se encontró {error.args[0]}."}
    if isinstance(error, (TypeError, ValueError)):
        return 422, {"error": str(error)}
    return None


def _router(version, servicio, idempotencia):
    router = APIRouter(prefix=f"/{version}", tags=[version])

    def salida(resultado):
        return representar(version, resultado)

    def idempotente(request, cuerpo, operacion):
        """Ejecuta una sola vez por (ruta, Idempotency-Key) y repite la respuesta guardada.

        Los errores también se guardan, igual que en el adaptador anterior: un
        reintento con la misma clave recibe la misma respuesta.
        """
        clave = request.headers.get("Idempotency-Key")
        if not isinstance(clave, str) or not clave.strip():
            return _error(422, "Falta Idempotency-Key.")

        def atender():
            try:
                return 201, salida(operacion(clave))
            except Exception as error:
                respuesta = traducir(error)
                if respuesta is None:
                    raise
                return respuesta

        codigo, respuesta = idempotencia.ejecutar(request.url.path, clave, cuerpo, atender)
        return JSONResponse(respuesta, status_code=codigo)

    # Disponibilidad: la franja se expresa distinto en cada versión.
    if version == "v1":
        @router.get("/disponibilidad")
        def disponibilidad(nodo: str, fecha: str, hora: str):
            inicio, duracion = franja(version, {"hora": hora})
            return salida(servicio.buscar(nodo, fecha, inicio, duracion))
    else:
        @router.get("/disponibilidad")
        def disponibilidad(nodo: str, fecha: str, inicio: str, duracion_min: str):
            inicio, duracion = franja(version, {"inicio": inicio, "duracion_min": duracion_min})
            return salida(servicio.buscar(nodo, fecha, inicio, duracion))

    @router.get("/reservas")
    def mis_reservas(estudiante: str):
        return salida(servicio.mis_reservas(estudiante))

    @router.get("/reservas/{reserva_id}")
    def obtener_reserva(reserva_id: str):
        return salida(servicio.obtener(reserva_id))

    def crear_reserva(cuerpo):
        inicio, duracion = franja(version, cuerpo)
        return servicio.reservar(cuerpo["estudiante"], cuerpo["recurso"], cuerpo["fecha"],
                                 inicio, duracion, cuerpo.get("rol", "estudiante"))

    if version == "v1":
        @router.post("/reservas", status_code=201)
        def reservar(cuerpo: Parametros = Depends(cuerpo_json)):
            return salida(crear_reserva(cuerpo))
    else:
        @router.post("/reservas", status_code=201)
        def reservar(request: Request, cuerpo: Parametros = Depends(cuerpo_json)):
            return idempotente(request, cuerpo, lambda clave: crear_reserva(cuerpo))

    @router.post("/reservas/{reserva_id}/cancelacion")
    def cancelar(reserva_id: str, cuerpo: Parametros = Depends(cuerpo_json)):
        return salida(servicio.cancelar(reserva_id, cuerpo["estudiante"],
                                        cuerpo.get("rol", "estudiante")))

    @router.post("/espera", status_code=201)
    def esperar(cuerpo: Parametros = Depends(cuerpo_json)):
        inicio, duracion = franja(version, cuerpo)
        return salida(servicio.esperar(cuerpo["estudiante"], cuerpo["recurso"], cuerpo["fecha"],
                                       inicio, duracion, cuerpo.get("rol", "estudiante")))

    @router.get("/ofertas")
    def ofertas(estudiante: str):
        return salida(servicio.ofertas(estudiante))

    @router.post("/ofertas/{oferta_id}/aceptacion", status_code=201)
    def aceptar(oferta_id: str, cuerpo: Parametros = Depends(cuerpo_json)):
        return salida(servicio.aceptar(oferta_id, cuerpo["estudiante"]))

    @router.post("/recurrentes", status_code=201)
    def recurrente(cuerpo: Parametros = Depends(cuerpo_json)):
        inicio, duracion = franja(version, cuerpo)
        return salida(servicio.recurrente(cuerpo["estudiante"], cuerpo["recurso"], cuerpo["fecha"],
                                          inicio, duracion, cuerpo.get("semanas", 2),
                                          cuerpo.get("equipo", []), cuerpo.get("notas", ""),
                                          cuerpo.get("rol", "estudiante")))

    @router.post("/bloqueos", status_code=201)
    def bloquear(cuerpo: Parametros = Depends(cuerpo_json)):
        inicio, duracion = franja(version, cuerpo)
        return salida(servicio.bloquear(cuerpo["estudiante"], cuerpo["motivo"], inicio, duracion,
                                        cuerpo["destinos"], cuerpo.get("equipo", []),
                                        cuerpo.get("rol", "estudiante")))

    # Pagos solo existe en v2.
    if version == "v2":
        @router.post("/pagos", status_code=201)
        def pagar(request: Request, cuerpo: Parametros = Depends(cuerpo_json)):
            return idempotente(request, cuerpo, lambda clave: servicio.pagar(
                cuerpo["reserva_id"], cuerpo["monto"], clave))

    return router


def _error(codigo, mensaje):
    return JSONResponse({"error": mensaje}, status_code=codigo)


def _registrar_errores(app):
    """Traduce los errores del dominio a los mismos códigos que el contrato REST."""

    async def error_del_dominio(request, error):
        codigo, cuerpo = traducir(error)
        return JSONResponse(cuerpo, status_code=codigo)

    for tipo in (Conflicto, PermissionError, KeyError, ValueError, TypeError):
        app.add_exception_handler(tipo, error_del_dominio)

    @app.exception_handler(RequestValidationError)
    async def validacion(request, error):
        faltantes = [e["loc"][-1] for e in error.errors() if e["type"] == "missing"]
        if faltantes:
            return _error(422, f"Falta el campo {faltantes[0]}.")
        return _error(422, "Datos inválidos.")

    @app.exception_handler(StarletteHTTPException)
    async def ruta_desconocida(request, error):
        # Igual que el adaptador anterior: método o ruta fuera del contrato es 404.
        if error.status_code in (404, 405):
            return _error(404, "Ruta desconocida.")
        return _error(error.status_code, str(error.detail))


def base_disponible(repositorio):
    """True si el repositorio responde. Memoria y SQLite no tienen saludable()."""
    verificar = getattr(repositorio, "saludable", None)
    if verificar is None:
        return True
    try:
        return bool(verificar())
    except Exception:
        return False


def _router_operacion(servicio, entorno, sha):
    """Rutas de operación: fuera de /v1 y /v2 porque no son parte del contrato."""
    router = APIRouter(tags=["operación"])

    @router.get("/health")
    def health():
        # Síncrona: consultar la base bloquea, FastAPI la ejecuta en un hilo aparte.
        ok = base_disponible(servicio.repo)
        return JSONResponse({"estado": "ok" if ok else "degradado", "entorno": entorno, "sha": sha},
                            status_code=200 if ok else 503)

    return router


def crear_app(servicio, idempotencia=None, entorno="local", sha="desconocido"):
    """idempotencia: almacén de claves compartido; por defecto uno en memoria.
    entorno y sha: lo que informa GET /health sobre el despliegue."""
    app = FastAPI(title="ReservaU API", version="4.0.0")
    idempotencia = idempotencia or AlmacenIdempotencia()
    app.include_router(_router_operacion(servicio, entorno, sha))
    for version in ("v1", "v2"):
        app.include_router(_router(version, servicio, idempotencia))
    _registrar_errores(app)
    return app

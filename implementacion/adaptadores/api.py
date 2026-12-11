from copy import deepcopy
from json import dumps
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from dominio.modelo import Conflicto


class AlmacenIdempotencia:
    def __init__(self):
        self.respuestas = {}
        self.candados = {}
        self.lock = Lock()

    def ejecutar(self, ruta, clave, cuerpo, operacion):
        identificador = (ruta, clave)
        firma = dumps(cuerpo, sort_keys=True, separators=(",", ":"))
        with self.lock:
            candado = self.candados.setdefault(identificador, Lock())
        with candado:
            if identificador in self.respuestas:
                anterior, respuesta = self.respuestas[identificador]
                if anterior != firma:
                    return 422, {"error": "La clave ya se usó con otro cuerpo."}
                return deepcopy(respuesta)
            respuesta = operacion()
            self.respuestas[identificador] = firma, deepcopy(respuesta)
            return respuesta


class Parametros(dict):
    def __missing__(self, campo):
        raise ValueError(f"Falta el campo {campo}.")


def franja(version, datos):
    if version == "v1":
        hora = int(datos["hora"])
        if not 0 <= hora < 24 or str(hora) != str(datos["hora"]):
            raise ValueError("hora debe ser un entero entre 0 y 23.")
        return f"{hora:02}:00", 60
    duracion = datos["duracion_min"]
    if isinstance(duracion, bool) or str(int(duracion)) != str(duracion):
        raise ValueError("duracion_min debe ser un entero.")
    return datos["inicio"], int(duracion)


def representar(version, respuesta):
    if version == "v2":
        return respuesta
    if isinstance(respuesta, list):
        return [representar(version, elemento) for elemento in respuesta]
    if isinstance(respuesta, dict) and "inicio" in respuesta:
        datos = dict(respuesta)
        hora, minuto = datos.pop("inicio").split(":")
        datos.update(hora=int(hora), minuto=int(minuto))
        return datos
    return respuesta


class ApiReservaU:
    def __init__(self, servicio, idempotencia):
        self.servicio = servicio
        self.idempotencia = idempotencia

    def recibir(self, metodo, url, cuerpo, cabeceras):
        partes = urlsplit(url)
        elementos = partes.path.strip("/").split("/")
        if len(elementos) < 2 or elementos[0] not in ("v1", "v2"):
            return 404, {"error": "Ruta desconocida."}
        version, *ruta = elementos
        consulta = Parametros((k, v[-1]) for k, v in parse_qs(partes.query).items())
        if not isinstance(cuerpo, dict):
            return 422, {"error": "El cuerpo debe ser un objeto JSON."}
        cuerpo = Parametros(cuerpo)
        clave = cabeceras.get("Idempotency-Key")

        def atender():
            try:
                codigo, resultado = self.operar(version, metodo, ruta, consulta, cuerpo, clave)
                return codigo, representar(version, resultado)
            except Conflicto as error:
                return 409, {"error": str(error)}
            except PermissionError as error:
                return 403, {"error": str(error)}
            except KeyError as error:
                return 404, {"error": f"No se encontró {error.args[0]}."}
            except (TypeError, ValueError) as error:
                return 422, {"error": str(error)}

        if version == "v2" and metodo == "POST" and ruta in (["reservas"], ["pagos"]):
            if not isinstance(clave, str) or not clave.strip():
                return 422, {"error": "Falta Idempotency-Key."}
            return self.idempotencia.ejecutar(partes.path, clave, cuerpo, atender)
        return atender()

    def operar(self, version, metodo, ruta, consulta, cuerpo, clave):
        servicio = self.servicio
        rol = cuerpo.get("rol", "estudiante")
        match metodo, ruta:
            case "GET", ["disponibilidad"]:
                inicio, duracion = franja(version, consulta)
                return 200, servicio.buscar(consulta["nodo"], consulta["fecha"], inicio, duracion)
            case "POST", ["reservas"]:
                inicio, duracion = franja(version, cuerpo)
                return 201, servicio.reservar(cuerpo["estudiante"], cuerpo["recurso"],
                                              cuerpo["fecha"], inicio, duracion, rol)
            case "GET", ["reservas"]:
                return 200, servicio.mis_reservas(consulta["estudiante"])
            case "GET", ["reservas", identificador]:
                return 200, servicio.obtener(identificador)
            case "POST", ["reservas", identificador, "cancelacion"]:
                return 200, servicio.cancelar(identificador, cuerpo["estudiante"], rol)
            case "POST", ["espera"]:
                inicio, duracion = franja(version, cuerpo)
                return 201, servicio.esperar(cuerpo["estudiante"], cuerpo["recurso"],
                                             cuerpo["fecha"], inicio, duracion, rol)
            case "GET", ["ofertas"]:
                return 200, servicio.ofertas(consulta["estudiante"])
            case "POST", ["ofertas", identificador, "aceptacion"]:
                return 201, servicio.aceptar(identificador, cuerpo["estudiante"])
            case "POST", ["pagos"] if version == "v2":
                return 201, servicio.pagar(cuerpo["reserva_id"], cuerpo["monto"], clave)
            case "POST", ["recurrentes"]:
                inicio, duracion = franja(version, cuerpo)
                return 201, servicio.recurrente(cuerpo["estudiante"], cuerpo["recurso"],
                                                cuerpo["fecha"], inicio, duracion,
                                                cuerpo.get("semanas", 2), cuerpo.get("equipo", []),
                                                cuerpo.get("notas", ""), rol)
            case "POST", ["bloqueos"]:
                inicio, duracion = franja(version, cuerpo)
                return 201, servicio.bloquear(cuerpo["estudiante"], cuerpo["motivo"], inicio,
                                              duracion, cuerpo["destinos"], cuerpo.get("equipo", []), rol)
            case _:
                return 404, {"error": "Ruta desconocida."}

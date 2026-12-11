from itertools import cycle
from threading import Lock

from adaptadores.api import AlmacenIdempotencia, ApiReservaU
from adaptadores.entorno import crear_servicio


class Instancia:
    def __init__(self, nombre, api):
        self.nombre = nombre
        self.api = api
        self.disponible = True

    def saludable(self):
        return self.disponible


class Balanceador:
    def __init__(self, servicio):
        self.servicio = servicio
        compartido = AlmacenIdempotencia()
        self.instancias = [Instancia(f"API-{i}", ApiReservaU(servicio, compartido))
                           for i in range(1, 4)]
        self.turnos = cycle(self.instancias)
        self.lock = Lock()
        self.fallo = {}

    def solicitar(self, metodo, ruta, cuerpo=None, cabeceras=None):
        cuerpo = {} if cuerpo is None else cuerpo
        if ruta.startswith("/sim/"):
            return self.control(metodo, ruta, cuerpo)
        with self.lock:
            for _ in self.instancias:
                instancia = next(self.turnos)
                if instancia.saludable():
                    break
            else:
                return 503, {"error": "Todas las instancias están caídas."}
        codigo, respuesta = instancia.api.recibir(metodo, ruta, cuerpo, cabeceras or {})
        with self.lock:
            if self.fallo.get("ruta") == ruta and self.fallo.get("restantes", 0) and codigo < 300:
                self.fallo["restantes"] -= 1
                if self.fallo.get("apagar"):
                    instancia.disponible = False
                    print(f"  {instancia.nombre} cayó antes de entregar la respuesta.")
                else:
                    print(f"  Se perdió la respuesta de {instancia.nombre}.")
                return 504, {"error": "La respuesta no llegó."}
        if ruta == "/v2/pagos":
            print(f"  {instancia.nombre} · {metodo} {ruta} → {codigo}")
        return codigo, respuesta

    def control(self, metodo, ruta, datos):
        match metodo, ruta:
            case "POST", "/sim/reloj":
                self.servicio.avanzar(datos["minutos"])
            case "POST", "/sim/proveedor":
                self.servicio.proveedor(datos["sede"], datos["disponible"])
            case "POST", "/sim/trabajar":
                self.servicio.procesar()
            case "POST", "/sim/red":
                self.fallo = dict(datos)
            case "GET", "/sim/estado":
                return 200, self.servicio.estado()
            case _:
                return 404, {"error": "Control de simulación desconocido."}
        return 200, {"resultado": "ok"}


def construir(backend="memoria", archivo=":memory:"):
    servicio = crear_servicio(backend, archivo)
    balanceador = Balanceador(servicio)

    def cobrar_garantia(reserva_id, monto, clave):
        cuerpo = {"reserva_id": reserva_id, "monto": monto}
        for _ in range(3):
            codigo, respuesta = balanceador.solicitar(
                "POST", "/v2/pagos", cuerpo, {"Idempotency-Key": clave}
            )
            if codigo == 201:
                return respuesta
            if codigo != 504:
                raise ValueError(respuesta["error"])
        raise TimeoutError("No llegó la confirmación de Pagos.")

    servicio.cobrar_garantia = cobrar_garantia
    return balanceador

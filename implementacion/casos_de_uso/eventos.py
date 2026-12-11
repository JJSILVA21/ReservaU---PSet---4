from collections import deque
from datetime import timedelta

from dominio.modelo import Dinero, Garantia
from casos_de_uso.puertos import PasarelaPagos


class Eventos:
    def __init__(self):
        self._suscriptores = {}

    def suscribir(self, nombre, funcion):
        self._suscriptores.setdefault(nombre, []).append(funcion)

    def publicar(self, nombre, reserva):
        for suscriptor in self._suscriptores.get(nombre, ()):
            suscriptor(reserva)


class CacheDisponibilidad:
    def __init__(self, reloj):
        self._reloj = reloj
        self._datos = {}

    def buscar(self, clave, cargar):
        entrada = self._datos.get(clave)
        ahora = self._reloj.ahora()
        if entrada is None or ahora >= entrada[0]:
            entrada = ahora + timedelta(seconds=30), tuple(cargar())
            self._datos[clave] = entrada
        return list(entrada[1])

    def invalidar(self, reserva):
        self._datos = {k: v for k, v in self._datos.items() if not k[1].solapa(reserva.franja)}


class ColaNotificaciones:
    def __init__(self, proveedores):
        self.proveedores = proveedores
        self.pendientes = deque()
        self.entregados = []
        self.muertos = []

    def publicar(self, estudiante, sede, texto):
        self.pendientes.append(dict(estudiante=estudiante, sede=sede, texto=texto, intentos=0))

    def procesar(self):
        for _ in range(len(self.pendientes)):
            mensaje = self.pendientes[0]
            mensaje["intentos"] += 1
            try:
                enviado = self.proveedores[mensaje["sede"]].enviar(mensaje)
                self.entregados.append(enviado)
            except ConnectionError:
                if mensaje["intentos"] < 3:
                    self.pendientes.rotate(-1)
                    continue
                self.muertos.append(mensaje)
            self.pendientes.popleft()


class Pagos:
    def __init__(self, pasarela: PasarelaPagos):
        self.pasarela = pasarela
        self.garantias = {}
        self._ordenes = set()
        self._claves = {}
        self.pendientes = deque()

    def abrir_orden(self, reserva_id):
        self._ordenes.add(reserva_id)

    def verificar_cobro(self, reserva_id):
        if reserva_id in self.garantias:
            return True
        self._ordenes.discard(reserva_id)
        return False

    def cobrar(self, reserva_id, monto, clave):
        if reserva_id not in self._ordenes:
            raise KeyError(f"una orden de garantía para {reserva_id}")
        dinero = Dinero.dolares(monto)
        if dinero != Dinero(500):
            raise ValueError("La garantía es de 5 dólares.")
        previo = self._claves.get(clave)
        if previo and previo != (reserva_id, dinero):
            raise ValueError("Clave reutilizada con un cuerpo diferente.")
        if reserva_id not in self.garantias:
            self.pasarela.cobrar(reserva_id, dinero)
            self.garantias[reserva_id] = Garantia(reserva_id, dinero)
        self._claves[clave] = (reserva_id, dinero)
        return dict(reserva_id=reserva_id, monto=5, estado="COBRADA")

    def procesar(self):
        while self.pendientes:
            reserva_id, resultado = self.pendientes[0]
            garantia = self.garantias.get(reserva_id)
            if garantia:
                nueva = garantia.liquidar(resultado)
                if nueva != garantia and nueva.estado == "REEMBOLSADA":
                    self.pasarela.reembolsar(reserva_id)
                self.garantias[reserva_id] = nueva
            self.pendientes.popleft()

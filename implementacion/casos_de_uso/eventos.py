class Eventos:
    def __init__(self):
        self._suscriptores = {}

    def suscribir(self, nombre, funcion):
        self._suscriptores.setdefault(nombre, []).append(funcion)

    def publicar(self, nombre, reserva):
        for suscriptor in self._suscriptores.get(nombre, ()):
            suscriptor(reserva)

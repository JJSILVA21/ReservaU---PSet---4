from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dominio.modelo import HorarioSede


class RelojSimulado:
    def __init__(self):
        self._momento = datetime(2026, 12, 1, 8)

    def ahora(self):
        return self._momento

    def avanzar(self, minutos):
        if type(minutos) is not int or minutos < 0:
            raise ValueError("Los minutos deben ser un entero no negativo.")
        self._momento += timedelta(minutes=minutos)


class RelojSistema:
    """Hora real de la sede, sin zona horaria, como la usa el dominio."""

    def __init__(self, zona="America/Guayaquil"):
        self._zona = ZoneInfo(zona)

    def ahora(self):
        return datetime.now(self._zona).replace(tzinfo=None, microsecond=0)


class NotificadorCorreo:
    canal = "correo"

    def __init__(self):
        self.disponible = True

    def enviar(self, mensaje):
        if not self.disponible:
            raise ConnectionError("Proveedor fuera de servicio.")
        return dict(mensaje, canal=self.canal)


class NotificadorSMS(NotificadorCorreo):
    canal = "SMS"


class FabricaSedeNorte:
    def crear_validador_horario(self):
        return HorarioSede(6, 22)

    def crear_notificador(self):
        return NotificadorCorreo()


class FabricaSedeSur:
    def crear_validador_horario(self):
        return HorarioSede(7, 23)

    def crear_notificador(self):
        return NotificadorSMS()


class PasarelaSimulada:
    def __init__(self):
        self.cargos = {}
        self.reembolsos = set()

    def cobrar(self, reserva_id, dinero):
        anterior = self.cargos.get(reserva_id)
        if anterior is not None and anterior != dinero:
            raise ValueError("La orden ya tiene un cargo de otro monto.")
        self.cargos[reserva_id] = dinero

    def reembolsar(self, reserva_id):
        if reserva_id in self.cargos:
            self.reembolsos.add(reserva_id)

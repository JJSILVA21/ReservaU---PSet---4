from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation


class Conflicto(ValueError):
    pass


@dataclass(frozen=True)
class ConfiguracionReservaU:
    hora_prioridad: int = 18
    horas_estudiante: int = 2
    horas_capitan: int = 24
    limite_no_shows: int = 3
    dias_suspension: int = 7
    minutos_oferta: int = 15
    maximo_diario: int = 2


REGLAS = ConfiguracionReservaU()


@dataclass(frozen=True)
class Franja:
    fecha: str
    inicio: str
    duracion_min: int

    def __post_init__(self):
        if not isinstance(self.fecha, str) or not isinstance(self.inicio, str):
            raise ValueError("Se requieren fecha ISO e inicio HH:MM.")
        dia = date.fromisoformat(self.fecha)
        hora = time.fromisoformat(self.inicio)
        if dia.isoformat() != self.fecha or hora.strftime("%H:%M") != self.inicio:
            raise ValueError("Usa AAAA-MM-DD y HH:MM.")
        if type(self.duracion_min) is not int or self.duracion_min <= 0:
            raise ValueError("La duración debe ser un entero positivo.")
        if self.minuto + self.duracion_min > 1440:
            raise ValueError("La franja no puede cruzar la medianoche.")

    @property
    def minuto(self):
        return int(self.inicio[:2]) * 60 + int(self.inicio[3:])

    def comienzo(self):
        return datetime.fromisoformat(f"{self.fecha}T{self.inicio}")

    def solapa(self, otra):
        return (self.fecha == otra.fecha
                and self.minuto < otra.minuto + otra.duracion_min
                and otra.minuto < self.minuto + self.duracion_min)


@dataclass(frozen=True)
class Dinero:
    centavos: int

    def __post_init__(self):
        if type(self.centavos) is not int or self.centavos < 0:
            raise ValueError("Importe inválido.")

    @classmethod
    def dolares(cls, valor):
        try:
            decimal = Decimal(str(valor)) * 100
            if not decimal.is_finite() or decimal != decimal.to_integral_value():
                raise ValueError("Importe inválido.")
            return cls(int(decimal))
        except InvalidOperation as error:
            raise ValueError("Importe inválido.") from error


class SinPrioridad:
    def permite_reservar(self, franja):
        return franja.minuto >= REGLAS.hora_prioridad * 60


class PrioridadAntesDeLas18:
    def permite_reservar(self, franja):
        return True


class PoliticaCancelacion:
    def resolver(self, franja, momento):
        if franja.comienzo() - momento >= timedelta(hours=self.horas):
            return "CANCELADA"
        return "NO_SHOW"


class PoliticaCancelacionEstudiante(PoliticaCancelacion):
    horas = REGLAS.horas_estudiante


class PoliticaCancelacionCapitan(PoliticaCancelacion):
    horas = REGLAS.horas_capitan


class PoliticaAnulacionAdministrativa:
    def resolver(self, franja, momento):
        return "ANULADA_ADMINISTRATIVAMENTE"


@dataclass(frozen=True)
class HorarioSede:
    apertura: int
    cierre: int

    def permite(self, franja):
        return self.apertura * 60 <= franja.minuto and franja.minuto + franja.duracion_min <= self.cierre * 60


@dataclass(frozen=True)
class Reserva:
    id: str
    estudiante: str
    rol: str
    recurso: str
    franja: Franja
    calendarios: tuple
    estado: str = "CONFIRMADA"
    cambio: str = ""
    notas: str = ""

    def cancelar(self, momento, administrativa=False):
        if self.estado != "CONFIRMADA" or self.rol == "bloqueo":
            raise Conflicto("La reserva ya no puede cancelarse.")
        politica = PoliticaAnulacionAdministrativa() if administrativa else self.politica_cancelacion
        return replace(self, estado=politica.resolver(self.franja, momento),
                       cambio=momento.isoformat())

    def datos(self):
        return dict(id=self.id, estudiante=self.estudiante, rol=self.rol, recurso=self.recurso,
                    fecha=self.franja.fecha, inicio=self.franja.inicio,
                    duracion_min=self.franja.duracion_min, estado=self.estado, notas=self.notas)


@dataclass(frozen=True)
class ReservaRegular(Reserva):
    prioridad = SinPrioridad()
    politica_cancelacion = PoliticaCancelacionEstudiante()


@dataclass(frozen=True)
class ReservaEquipoOficial(Reserva):
    prioridad = PrioridadAntesDeLas18()
    politica_cancelacion = PoliticaCancelacionCapitan()


class FabricaReservas:
    tipos = {"estudiante": ReservaRegular, "capitan": ReservaEquipoOficial}

    @classmethod
    def tipo(cls, rol):
        if rol not in cls.tipos:
            raise ValueError("Tipo de solicitante inválido.")
        return cls.tipos[rol]

    @classmethod
    def crear(cls, identificador, estudiante, rol, recurso, franja, calendarios, notas=""):
        tipo = cls.tipo(rol)
        return tipo(identificador, estudiante, rol, recurso, franja, tuple(calendarios), notas=notas)


@dataclass(frozen=True)
class ReservaRecurrente:
    franjas: tuple
    equipo: tuple
    notas: str


class ReservaRecurrenteBuilder:
    def __init__(self, primera_franja):
        self.primera = primera_franja
        self.semanas = 2
        self.equipo = ()
        self.notas = ""

    def con_numero_semanas(self, semanas):
        if type(semanas) is not int or not 2 <= semanas <= 8:
            raise ValueError("La serie debe tener entre 2 y 8 semanas.")
        self.semanas = semanas
        return self

    def con_equipo_prestado(self, equipo):
        self.equipo = tuple(equipo)
        return self

    def con_notas(self, notas):
        self.notas = notas
        return self

    def build(self):
        inicio = date.fromisoformat(self.primera.fecha)
        franjas = tuple(replace(self.primera, fecha=(inicio + timedelta(weeks=n)).isoformat())
                        for n in range(self.semanas))
        return ReservaRecurrente(franjas, self.equipo, self.notas)


@dataclass(frozen=True)
class EventoCalendario:
    nombre: str
    reserva: Reserva


class Calendario:
    def __init__(self, recurso, reservas):
        self.recurso = recurso
        self._reservas = tuple(r for r in reservas if recurso in r.calendarios)

    def disponible(self, franja):
        return not any(r.estado == "CONFIRMADA" and r.franja.solapa(franja)
                       for r in self._reservas)

    def reservada_por(self, estudiante, franja):
        return any(r.estado == "CONFIRMADA" and r.estudiante == estudiante and r.franja.solapa(franja)
                   for r in self._reservas)

    def agregar(self, reserva):
        if self.recurso not in reserva.calendarios or reserva.estado != "CONFIRMADA":
            raise Conflicto("La reserva no corresponde a este calendario.")
        if not self.disponible(reserva.franja):
            raise Conflicto(f"{self.recurso}: franja ocupada.")
        activas = sum(r.estado == "CONFIRMADA" and r.estudiante == reserva.estudiante
                      and r.franja.fecha == reserva.franja.fecha for r in self._reservas)
        if reserva.rol != "bloqueo" and activas >= REGLAS.maximo_diario:
            raise Conflicto(f"{self.recurso}: máximo de dos reservas por estudiante y día.")
        self._reservas += (reserva,)
        return EventoCalendario("ocupada", reserva)

    def cancelar(self, reserva, momento, administrativa=False):
        actual = next((r for r in self._reservas if r.id == reserva.id), None)
        if actual is None:
            raise Conflicto("La reserva no pertenece a este calendario.")
        nueva = actual.cancelar(momento, administrativa)
        self._reservas = tuple(nueva if r.id == nueva.id else r for r in self._reservas)
        return EventoCalendario("liberada", nueva)


def suspension_vigente(reservas, estudiante, ahora):
    por_mes = {}
    for reserva in reservas:
        if reserva.estudiante == estudiante and reserva.estado == "NO_SHOW":
            momento = datetime.fromisoformat(reserva.cambio)
            por_mes.setdefault((momento.year, momento.month), []).append(momento)
    for fechas in por_mes.values():
        if len(fechas) >= REGLAS.limite_no_shows:
            inicio = sorted(fechas)[REGLAS.limite_no_shows - 1]
            fin = inicio + timedelta(days=REGLAS.dias_suspension)
            if inicio <= ahora < fin:
                return fin
    return None


class Grupo:
    def __init__(self, id_nodo, hijos=()):
        self.id = id_nodo
        self.hijos = tuple(hijos)

    def recorrer(self):
        yield self
        for hijo in self.hijos:
            yield from hijo.recorrer()

    def buscar(self, franja, libre):
        return [id_recurso for hijo in self.hijos for id_recurso in hijo.buscar(franja, libre)]


class Recurso(Grupo):
    def __init__(self, id_nodo, tipo, sede, hijos=(), unidades=None):
        super().__init__(id_nodo, hijos)
        self.tipo = tipo
        self.sede = sede
        self.unidades = tuple(unidades or (id_nodo,))

    def admite(self, franja):
        if self.tipo == "sala":
            return franja.minuto % 30 == 0 and franja.duracion_min in (30, 60, 90)
        if self.tipo == "cancha":
            return franja.minuto % 60 == 0 and franja.duracion_min % 60 == 0
        return True

    def buscar(self, franja, libre):
        disponibles = [self.id] if self.admite(franja) and libre(self, franja) else []
        return disponibles + super().buscar(franja, libre)


class CanchaDivisible(Recurso):
    def __init__(self, id_nodo, sede, mitades):
        super().__init__(id_nodo, "cancha", sede, mitades, [m.id for m in mitades])


@dataclass(frozen=True)
class Oferta:
    id: str
    estudiante: str
    rol: str
    recurso: str
    franja: Franja
    vence: datetime
    estado: str = "PENDIENTE"

    def datos(self):
        return dict(id=self.id, estudiante=self.estudiante, rol=self.rol, recurso=self.recurso,
                    fecha=self.franja.fecha, inicio=self.franja.inicio,
                    duracion_min=self.franja.duracion_min, vence=self.vence.isoformat(), estado=self.estado)


class ListaEspera:
    def __init__(self, recurso, franja):
        self.recurso = recurso
        self.franja = franja
        self._fila = []
        self._ofertas = []

    @property
    def ofertas(self):
        return tuple(self._ofertas)

    def actual(self):
        if self._ofertas and self._ofertas[-1].estado == "PENDIENTE":
            return self._ofertas[-1]
        return None

    def unir(self, estudiante, rol):
        if any(persona == estudiante for persona, _ in self._fila) or (
                self.actual() and self.actual().estudiante == estudiante):
            raise Conflicto("El solicitante ya está en la lista.")
        self._fila.append((estudiante, rol))

    def ofrecer(self, id_oferta, ahora):
        if self.actual() or not self._fila:
            return None
        estudiante, rol = self._fila.pop(0)
        oferta = Oferta(id_oferta, estudiante, rol, self.recurso, self.franja,
                        ahora + timedelta(minutes=REGLAS.minutos_oferta))
        self._ofertas.append(oferta)
        return oferta

    def cerrar(self, estado):
        if not self.actual() or estado not in ("ACEPTADA", "VENCIDA", "CERRADA"):
            raise Conflicto("La oferta no admite ese cambio.")
        self._ofertas[-1] = replace(self.actual(), estado=estado)


@dataclass(frozen=True)
class Garantia:
    reserva_id: str
    dinero: Dinero
    estado: str = "COBRADA"

    def liquidar(self, resultado):
        destinos = {"NO_SHOW": "RETENIDA", "CANCELADA": "REEMBOLSADA",
                    "ANULADA_ADMINISTRATIVAMENTE": "REEMBOLSADA"}
        if resultado not in destinos:
            raise ValueError("Resultado de cancelación inválido.")
        destino = destinos[resultado]
        if self.estado == destino:
            return self
        if self.estado != "COBRADA":
            raise Conflicto("La garantía ya tiene una liquidación definitiva.")
        return replace(self, estado=destino)


@dataclass
class Bloqueo:
    motivo: str
    inicio: str
    duracion_min: int
    equipo: list

    def clonar(self):
        return deepcopy(self)

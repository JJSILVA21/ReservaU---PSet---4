import json
import sqlite3
from contextlib import contextmanager
from threading import RLock

from dominio.modelo import FabricaReservas, Franja, Reserva


# Campos de una reserva tal como se guardan: uno por columna, sin objetos anidados.
COLUMNAS = ("id", "estudiante", "rol", "recurso", "fecha", "inicio", "duracion_min",
            "calendarios", "estado", "cambio", "notas")


def a_fila(reserva):
    """Convierte una Reserva del dominio en un dict plano listo para guardar."""
    return dict(id=reserva.id, estudiante=reserva.estudiante, rol=reserva.rol,
                recurso=reserva.recurso, fecha=reserva.franja.fecha,
                inicio=reserva.franja.inicio, duracion_min=reserva.franja.duracion_min,
                calendarios=list(reserva.calendarios), estado=reserva.estado,
                cambio=reserva.cambio, notas=reserva.notas)


def desde_fila(fila):
    """Reconstruye la Reserva del tipo correcto a partir de un dict plano."""
    tipo = Reserva if fila["rol"] == "bloqueo" else FabricaReservas.tipo(fila["rol"])
    return tipo(fila["id"], fila["estudiante"], fila["rol"], fila["recurso"],
                Franja(fila["fecha"], fila["inicio"], fila["duracion_min"]),
                tuple(fila["calendarios"]), fila["estado"], fila["cambio"], fila["notas"])


class LecturasDisponibilidad:
    lecturas_disponibilidad = 0

    def leer_disponibilidad(self):
        with self._lock:
            reservas = self.leer()
            self.lecturas_disponibilidad += 1
            return reservas


class RepositorioMemoria(LecturasDisponibilidad):
    def __init__(self):
        self._reservas = {}
        self._lock = RLock()

    def leer(self):
        with self._lock:
            return dict(self._reservas)

    @contextmanager
    def transaccion(self):
        with self._lock:
            cambios = dict(self._reservas)
            yield cambios
            self._reservas = cambios


class RepositorioSQLite(LecturasDisponibilidad):
    def __init__(self, archivo):
        self._db = sqlite3.connect(archivo, check_same_thread=False, isolation_level=None)
        self._lock = RLock()
        self._db.execute("CREATE TABLE IF NOT EXISTS reservas (id TEXT PRIMARY KEY, datos TEXT NOT NULL)")

    def leer(self):
        with self._lock:
            reservas = {}
            for identificador, datos in self._db.execute("SELECT id, datos FROM reservas"):
                reservas[identificador] = desde_fila(json.loads(datos))
            return reservas

    @contextmanager
    def transaccion(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                originales = self.leer()
                cambios = dict(originales)
                yield cambios
                for identificador, reserva in cambios.items():
                    if reserva != originales.get(identificador):
                        self._db.execute("INSERT OR REPLACE INTO reservas VALUES (?, ?)",
                                         (identificador, json.dumps(a_fila(reserva))))
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

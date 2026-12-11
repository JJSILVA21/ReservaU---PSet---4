import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from threading import RLock

from dominio.modelo import FabricaReservas, Franja, Reserva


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
                campos = json.loads(datos)
                campos["franja"] = Franja(**campos["franja"])
                campos["calendarios"] = tuple(campos["calendarios"])
                tipo = Reserva if campos["rol"] == "bloqueo" else FabricaReservas.tipo(campos["rol"])
                reservas[identificador] = tipo(**campos)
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
                                         (identificador, json.dumps(asdict(reserva))))
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

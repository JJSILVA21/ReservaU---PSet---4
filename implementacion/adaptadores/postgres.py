"""Adaptadores de salida para PostgreSQL.

RepositorioPostgres cumple el puerto RepositorioReservas, igual que
RepositorioMemoria y RepositorioSQLite: el servicio ReservaU no sabe qué base usa.
Cada reserva ocupa una fila, con una columna por campo.
"""
from contextlib import contextmanager
from threading import RLock

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from adaptadores.repositorios import COLUMNAS, LecturasDisponibilidad, a_fila, desde_fila

ESQUEMA = """
CREATE TABLE IF NOT EXISTS reservas (
    id            TEXT PRIMARY KEY,
    estudiante    TEXT NOT NULL,
    rol           TEXT NOT NULL,
    recurso       TEXT NOT NULL,
    fecha         DATE NOT NULL,
    inicio        TIME NOT NULL,
    duracion_min  INTEGER NOT NULL CHECK (duracion_min > 0),
    calendarios   TEXT[] NOT NULL,
    estado        TEXT NOT NULL,
    cambio        TEXT NOT NULL DEFAULT '',
    notas         TEXT NOT NULL DEFAULT '',
    actualizada   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reservas_estudiante ON reservas (estudiante);
CREATE INDEX IF NOT EXISTS reservas_fecha ON reservas (fecha);
"""

# Número fijo del bloqueo que evita que dos instancias creen el esquema a la vez.
_LLAVE_ESQUEMA = 4_051_983

_SELECCIONAR = f"SELECT {', '.join(COLUMNAS)} FROM reservas"

_GUARDAR = (
    f"INSERT INTO reservas ({', '.join(COLUMNAS)}) "
    f"VALUES ({', '.join('%(' + c + ')s' for c in COLUMNAS)}) "
    "ON CONFLICT (id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNAS if c != "id")
    + ", actualizada = now()"
)


def conectar(dsn, maximo=10):
    """Abre un pool de conexiones y crea las tablas si no existen."""
    pool = ConnectionPool(dsn, min_size=1, max_size=maximo, open=True,
                          kwargs={"autocommit": True})
    pool.wait()
    with pool.connection() as conexion, conexion.transaction():
        conexion.execute("SELECT pg_advisory_xact_lock(%s)", (_LLAVE_ESQUEMA,))
        conexion.execute(ESQUEMA)
    return pool


def _fila_a_reserva(fila):
    # PostgreSQL devuelve date y time; el dominio usa texto AAAA-MM-DD y HH:MM.
    fila = dict(fila, fecha=fila["fecha"].isoformat(), inicio=fila["inicio"].strftime("%H:%M"))
    return desde_fila(fila)


class RepositorioPostgres(LecturasDisponibilidad):
    def __init__(self, dsn=None, pool=None):
        self._pool = pool or conectar(dsn)
        self._lock = RLock()

    @staticmethod
    def _leer(conexion):
        with conexion.cursor(row_factory=dict_row) as cursor:
            filas = cursor.execute(_SELECCIONAR).fetchall()
        return {fila["id"]: _fila_a_reserva(fila) for fila in filas}

    def leer(self):
        with self._pool.connection() as conexion:
            return self._leer(conexion)

    @contextmanager
    def transaccion(self):
        with self._pool.connection() as conexion, conexion.transaction():
            # Serializa a los escritores de todas las instancias de la API sin
            # bloquear las lecturas. Así el cupo diario y los identificadores R-n
            # se calculan sobre datos que nadie más está cambiando.
            conexion.execute("LOCK TABLE reservas IN SHARE ROW EXCLUSIVE MODE")
            originales = self._leer(conexion)
            cambios = dict(originales)
            yield cambios
            for identificador, reserva in cambios.items():
                if reserva != originales.get(identificador):
                    conexion.execute(_GUARDAR, a_fila(reserva))

    def saludable(self):
        with self._pool.connection() as conexion:
            conexion.execute("SELECT 1")
        return True

    def cerrar(self):
        self._pool.close()

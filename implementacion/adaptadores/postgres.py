"""Adaptadores de salida para PostgreSQL.

RepositorioPostgres cumple el puerto RepositorioReservas, igual que
RepositorioMemoria y RepositorioSQLite: el servicio ReservaU no sabe qué base usa.
Cada reserva ocupa una fila, con una columna por campo.

AlmacenIdempotenciaPostgres tiene la misma interfaz que AlmacenIdempotencia, pero
las claves Idempotency-Key se comparten entre instancias y sobreviven a reinicios.
"""
from contextlib import contextmanager
from json import dumps
from threading import RLock

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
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

CREATE TABLE IF NOT EXISTS idempotencia (
    ruta       TEXT NOT NULL,
    clave      TEXT NOT NULL,
    firma      TEXT NOT NULL,
    codigo     INTEGER NOT NULL,
    respuesta  JSONB NOT NULL,
    creada     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (ruta, clave)
);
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


class AlmacenIdempotenciaPostgres:
    def __init__(self, dsn=None, pool=None):
        # Pool propio: una solicitud retiene esta conexión mientras el repositorio
        # usa otra; si compartieran el pool, podrían agotarlo entre las dos.
        self._pool = pool or conectar(dsn)

    def ejecutar(self, ruta, clave, cuerpo, operacion):
        """Ejecuta operacion una sola vez por (ruta, clave) y repite la respuesta guardada."""
        firma = dumps(cuerpo, sort_keys=True, separators=(",", ":"))
        with self._pool.connection() as conexion, conexion.transaction():
            # Un reintento simultáneo con la misma clave espera aquí, en cualquier instancia.
            conexion.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                             (f"{ruta}\n{clave}",))
            fila = conexion.execute(
                "SELECT firma, codigo, respuesta FROM idempotencia WHERE ruta = %s AND clave = %s",
                (ruta, clave)).fetchone()
            if fila:
                anterior, codigo, respuesta = fila
                if anterior != firma:
                    return 422, {"error": "La clave ya se usó con otro cuerpo."}
                return codigo, respuesta
            codigo, respuesta = operacion()
            conexion.execute(
                "INSERT INTO idempotencia (ruta, clave, firma, codigo, respuesta) "
                "VALUES (%s, %s, %s, %s, %s)", (ruta, clave, firma, codigo, Jsonb(respuesta)))
            return codigo, respuesta

    def cerrar(self):
        self._pool.close()

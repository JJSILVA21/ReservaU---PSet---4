"""Un mismo contrato para memoria, SQLite y PostgreSQL (TEST_DATABASE_URL)."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import pytest

from adaptadores.entorno import crear_servicio
from adaptadores.repositorios import RepositorioMemoria, RepositorioSQLite
from dominio.modelo import Conflicto, FabricaReservas, Franja


@contextmanager
def postgres_aislado():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        if os.getenv("GITHUB_ACTIONS") == "true":
            pytest.fail("El job de calidad debe configurar TEST_DATABASE_URL.")
        pytest.skip("PostgreSQL requiere TEST_DATABASE_URL de pruebas.")

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from adaptadores.postgres import RepositorioPostgres

    parametros = conninfo_to_dict(url)
    host = parametros.get("host", "")
    if host not in {"localhost", "127.0.0.1", "::1", "db", "postgres"} and not (
        host.startswith("/") and "," not in host
    ):
        pytest.fail("Usa una base de pruebas local, no una base remota.")
    if parametros.get("hostaddr") or parametros.get("service"):
        pytest.fail("Indica el host local directamente en TEST_DATABASE_URL.")

    # Cada prueba crea sus propias tablas. No se vacían las tablas del equipo.
    nombre = "contrato_" + uuid4().hex
    esquema = sql.Identifier(nombre)
    dsn = make_conninfo(url, options=f"-csearch_path={nombre}")
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(esquema))
        try:
            repo = RepositorioPostgres(dsn)
            try:
                yield repo
            finally:
                repo.cerrar()
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(esquema))


@pytest.fixture(params=["memoria", "sqlite", "postgres"])
def repositorio(request, tmp_path):
    if request.param == "memoria":
        yield RepositorioMemoria()
    elif request.param == "sqlite":
        repo = RepositorioSQLite(tmp_path / "reservas.db")
        try:
            yield repo
        finally:
            repo._db.close()  # El adaptador SQLite todavía no expone cerrar().
    else:
        with postgres_aislado() as repo:
            yield repo


@pytest.fixture
def reserva():
    return FabricaReservas.crear(
        "R-1", "Ana", "capitan", "cancha", Franja("2026-12-02", "18:00", 60),
        ("mitad-a", "mitad-b", "balon"), "Práctica del miércoles",
    )


def test_inicia_vacio_y_conserva_la_reserva_completa(repositorio, reserva):
    assert repositorio.leer() == {}
    with repositorio.transaccion() as cambios:
        cambios[reserva.id] = reserva
    assert repositorio.leer() == {reserva.id: reserva}


def test_lectura_independiente_del_almacen(repositorio, reserva):
    with repositorio.transaccion() as cambios:
        cambios[reserva.id] = reserva
    copia = repositorio.leer()
    copia.clear()
    assert repositorio.leer() == {reserva.id: reserva}


def test_actualiza_una_reserva_sin_duplicarla_ni_alterar_otra(repositorio, reserva):
    otra = replace(reserva, id="R-2", franja=Franja("2026-12-09", "18:00", 60))
    with repositorio.transaccion() as cambios:
        cambios.update({reserva.id: reserva, otra.id: otra})
    with repositorio.transaccion() as cambios:
        cancelada = cambios[reserva.id].cancelar(datetime(2026, 12, 1, 8))
        cambios[reserva.id] = cancelada
    assert cancelada.estado == "CANCELADA"
    assert repositorio.leer() == {reserva.id: cancelada, otra.id: otra}


def test_fallo_revierte_insercion_y_actualizacion(repositorio, reserva):
    with repositorio.transaccion() as cambios:
        cambios[reserva.id] = reserva
    with pytest.raises(RuntimeError, match="fallo simulado"):
        with repositorio.transaccion() as cambios:
            cambios[reserva.id] = replace(reserva, notas="cambio sin confirmar")
            cambios["R-2"] = replace(reserva, id="R-2")
            raise RuntimeError("fallo simulado")
    assert repositorio.leer() == {reserva.id: reserva}


def test_disponibilidad_refleja_los_cambios_confirmados(repositorio, reserva):
    assert repositorio.leer_disponibilidad() == {}
    with repositorio.transaccion() as cambios:
        cambios[reserva.id] = reserva
    assert repositorio.leer_disponibilidad() == {reserva.id: reserva}


def test_escenario_11_limite_diario_ante_tres_solicitudes_simultaneas(repositorio):
    servicio = crear_servicio()
    servicio.repo = repositorio
    salida = Barrier(3, timeout=10)

    def intentar(inicio):
        salida.wait()
        try:
            creada = servicio.reservar("Juan", "sala-2", "2026-12-02", inicio, 30)
        except Conflicto:
            return None
        return creada["id"]

    with ThreadPoolExecutor(max_workers=3) as hilos:
        resultados = list(hilos.map(intentar, ("18:00", "19:00", "20:00")))
    assert resultados.count(None) == 1
    aceptadas = {identificador for identificador in resultados if identificador is not None}
    assert len(aceptadas) == 2
    assert set(repositorio.leer()) == aceptadas

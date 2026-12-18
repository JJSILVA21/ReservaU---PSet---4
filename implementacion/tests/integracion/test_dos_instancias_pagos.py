"""Escenario 10 del PSet 3: una instancia se cae durante un cobro.

Dos aplicaciones FastAPI independientes comparten la misma base PostgreSQL y la
misma pasarela de pagos (un servicio externo único). El reintento que llega a la
segunda instancia no debe cobrar dos veces ni crear una segunda reserva.

Requiere TEST_DATABASE_URL apuntando a una base exclusiva de pruebas en un host
local: las tablas se vacían antes de cada prueba.
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from adaptadores.entorno import crear_servicio
from adaptadores.externos import PasarelaSimulada, RelojSimulado
from adaptadores.fastapi_app import crear_app
from adaptadores.postgres import AlmacenIdempotenciaPostgres, conectar

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
HOSTS_LOCALES = {"localhost", "127.0.0.1", "::1", "db", "postgres", "host.docker.internal"}
FECHA = "2026-12-02"

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL,
                                reason="Requiere TEST_DATABASE_URL de una base PostgreSQL de pruebas.")


class PasarelaContadora(PasarelaSimulada):
    """Pasarela externa compartida que cuenta cada llamada de cobro."""

    def __init__(self):
        super().__init__()
        self.llamadas = 0

    def cobrar(self, reserva_id, dinero):
        self.llamadas += 1
        super().cobrar(reserva_id, dinero)


class InstanciaCaida(RuntimeError):
    pass


class PasarelaQueCaeTrasCobrar:
    """La pasarela cobra y la instancia muere antes de confirmar la transacción."""

    def __init__(self, externa):
        self.externa = externa

    def cobrar(self, reserva_id, dinero):
        self.externa.cobrar(reserva_id, dinero)
        raise InstanciaCaida("La instancia A se cayó durante el cobro.")

    def reembolsar(self, reserva_id):
        self.externa.reembolsar(reserva_id)


class CaidaAntesDeResponder:
    """Middleware ASGI: la instancia procesa la solicitud y muere sin entregar la respuesta."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def descartar(mensaje):
            pass

        await self.app(scope, receive, descartar)
        raise ConnectionResetError("La instancia A se cayó antes de responder.")


def validar_base_de_pruebas(url):
    """Evita vaciar una base remota, como las de Render en dev o prod."""
    host = conninfo_to_dict(url).get("host") or "localhost"
    if host not in HOSTS_LOCALES:
        pytest.fail(f"TEST_DATABASE_URL apunta a {host}; solo se permite una base local de pruebas.")


@pytest.fixture
def base():
    validar_base_de_pruebas(TEST_DATABASE_URL)
    conectar(TEST_DATABASE_URL).close()
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conexion:
        conexion.execute("TRUNCATE reservas, idempotencia RESTART IDENTITY")
    return TEST_DATABASE_URL


@pytest.fixture
def pasarela():
    return PasarelaContadora()


@pytest.fixture
def instancia():
    """Crea apps FastAPI independientes sobre la misma base y cierra sus pools al final."""
    abiertos = []

    def crear(url, pasarela):
        servicio = crear_servicio("postgres", url, RelojSimulado())
        # La pasarela es un servicio externo: todas las instancias hablan con la misma.
        servicio.pagos.pasarela = pasarela
        idempotencia = AlmacenIdempotenciaPostgres(url)
        abiertos.extend([servicio.repo, idempotencia])
        return crear_app(servicio, idempotencia)

    yield crear
    for recurso in abiertos:
        recurso.cerrar()


def reserva_de_cancha(estudiante):
    return dict(estudiante=estudiante, recurso="cancha-sur", fecha=FECHA, inicio="18:00", duracion_min=60)


def clave():
    return str(uuid.uuid4())


def test_cobro_cuya_respuesta_se_pierde_se_reintenta_en_otra_instancia_sin_segundo_cargo(base, pasarela, instancia):
    app_a = instancia(base, pasarela)
    instancia_b = TestClient(instancia(base, pasarela))
    reserva = TestClient(app_a).post("/v2/reservas", json=reserva_de_cancha("luz"),
                                     headers={"Idempotency-Key": clave()}).json()
    cobro = {"reserva_id": reserva["id"], "monto": 5}
    cabeceras = {"Idempotency-Key": f"garantia-{reserva['id']}"}

    with pytest.raises(ConnectionResetError):
        TestClient(CaidaAntesDeResponder(app_a)).post("/v2/pagos", json=cobro, headers=cabeceras)
    reintento = instancia_b.post("/v2/pagos", json=cobro, headers=cabeceras)

    assert reintento.status_code == 201
    assert reintento.json() == {"reserva_id": reserva["id"], "monto": 5, "estado": "COBRADA"}
    assert pasarela.llamadas == 1
    assert list(pasarela.cargos) == [reserva["id"]]


def test_reserva_cuya_respuesta_se_pierde_no_se_duplica_al_reintentar_en_otra_instancia(base, pasarela, instancia):
    instancia_a = TestClient(CaidaAntesDeResponder(instancia(base, pasarela)))
    instancia_b = TestClient(instancia(base, pasarela))
    cabeceras = {"Idempotency-Key": clave()}

    with pytest.raises(ConnectionResetError):
        instancia_a.post("/v2/reservas", json=reserva_de_cancha("luz"), headers=cabeceras)
    reintento = instancia_b.post("/v2/reservas", json=reserva_de_cancha("luz"), headers=cabeceras)
    guardadas = instancia_b.get("/v2/reservas", params={"estudiante": "luz"}).json()

    assert reintento.status_code == 201
    assert guardadas == [reintento.json()]
    assert pasarela.llamadas == 1
    assert len(pasarela.cargos) == 1


def test_caida_durante_el_cobro_no_deja_reserva_y_el_reintento_cobra_una_sola_vez(base, pasarela, instancia):
    instancia_a = TestClient(instancia(base, PasarelaQueCaeTrasCobrar(pasarela)))
    instancia_b = TestClient(instancia(base, pasarela))
    cabeceras = {"Idempotency-Key": clave()}

    with pytest.raises(InstanciaCaida):
        instancia_a.post("/v2/reservas", json=reserva_de_cancha("luz"), headers=cabeceras)
    sin_confirmar = instancia_b.get("/v2/reservas", params={"estudiante": "luz"}).json()
    reintento = instancia_b.post("/v2/reservas", json=reserva_de_cancha("luz"), headers=cabeceras)
    guardadas = instancia_b.get("/v2/reservas", params={"estudiante": "luz"}).json()

    assert sin_confirmar == []
    assert reintento.status_code == 201
    assert guardadas == [reintento.json()]
    assert list(pasarela.cargos) == [reintento.json()["id"]]


def test_reintentos_simultaneos_en_dos_instancias_crean_una_reserva_y_un_cargo(base, pasarela, instancia):
    instancias = [TestClient(instancia(base, pasarela)) for _ in range(2)]
    cabeceras = {"Idempotency-Key": clave()}
    salida = Barrier(2)

    def enviar(cliente):
        salida.wait()
        return cliente.post("/v2/reservas", json=reserva_de_cancha("luz"), headers=cabeceras)

    with ThreadPoolExecutor(max_workers=2) as hilos:
        primera, segunda = hilos.map(enviar, instancias)
    guardadas = instancias[0].get("/v2/reservas", params={"estudiante": "luz"}).json()

    assert primera.status_code == segunda.status_code == 201
    assert primera.json() == segunda.json()
    assert guardadas == [primera.json()]
    assert pasarela.llamadas == 1

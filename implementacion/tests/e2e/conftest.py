"""Fixtures de las pruebas de punta a punta.

Las pruebas solo hablan HTTP con la API levantada por Docker Compose. La URL se
toma de API_URL (por defecto http://localhost:8000).
"""
import os
import random
import time
import uuid
from datetime import date, timedelta

import httpx
import pytest

API_URL = os.environ.get("API_URL", "http://localhost:8000")
ESPERA_MAXIMA_SEGUNDOS = 60
ENTORNOS_PROTEGIDOS = {"prod", "produccion", "production"}


class ClienteE2E:
    def __init__(self, http, fecha):
        self.http = http
        self.fecha = fecha

    def pedir(self, metodo, ruta, cuerpo=None, clave=None, esperado=200):
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        respuesta = self.http.request(metodo, ruta, json=cuerpo, headers=cabeceras)
        assert respuesta.status_code == esperado, (
            f"{metodo} {ruta}: se esperaba {esperado}, llegó {respuesta.status_code}: {respuesta.text}"
        )
        return respuesta.json()

    def reservar(self, estudiante, recurso, inicio="18:00", duracion=60, clave=None, esperado=201):
        cuerpo = dict(estudiante=estudiante, recurso=recurso, fecha=self.fecha,
                      inicio=inicio, duracion_min=duracion)
        return self.pedir("POST", "/v2/reservas", cuerpo, clave or nueva_clave(), esperado)

    def buscar(self, nodo, inicio="18:00", duracion=60):
        consulta = dict(nodo=nodo, fecha=self.fecha, inicio=inicio, duracion_min=duracion)
        respuesta = self.http.get("/v2/disponibilidad", params=consulta)
        assert respuesta.status_code == 200, respuesta.text
        return sorted(respuesta.json())

    def mis_reservas(self, estudiante):
        respuesta = self.http.get("/v2/reservas", params={"estudiante": estudiante})
        assert respuesta.status_code == 200, respuesta.text
        return respuesta.json()

    def cancelar(self, reserva, esperado=200):
        return self.pedir("POST", f"/v2/reservas/{reserva['id']}/cancelacion",
                          {"estudiante": reserva["estudiante"]}, esperado=esperado)


def nueva_clave():
    return str(uuid.uuid4())


def _esperar_api(http):
    limite = time.monotonic() + ESPERA_MAXIMA_SEGUNDOS
    while True:
        try:
            respuesta = http.get("/health")
            if respuesta.status_code == 200:
                return respuesta.json()
        except httpx.TransportError:
            pass
        if time.monotonic() > limite:
            pytest.fail(f"La API en {API_URL} no respondió /health en {ESPERA_MAXIMA_SEGUNDOS} s. "
                        "Levántela con: docker compose up -d --build")
        time.sleep(1)


@pytest.fixture(scope="session")
def http():
    with httpx.Client(base_url=API_URL, timeout=10) as cliente:
        salud = _esperar_api(cliente)
        if salud.get("entorno") in ENTORNOS_PROTEGIDOS:
            pytest.fail("Las pruebas de punta a punta nunca se ejecutan contra producción.")
        yield cliente


@pytest.fixture
def fecha():
    """Una fecha futura distinta por prueba, para que las pruebas no compartan franjas."""
    return (date.today() + timedelta(days=random.randrange(30, 3650))).isoformat()


@pytest.fixture
def cliente(http, fecha):
    return ClienteE2E(http, fecha)


@pytest.fixture
def persona():
    """Genera identificadores únicos de estudiante para cada prueba."""
    sufijo = uuid.uuid4().hex[:8]
    return lambda nombre: f"{nombre}-{sufijo}"

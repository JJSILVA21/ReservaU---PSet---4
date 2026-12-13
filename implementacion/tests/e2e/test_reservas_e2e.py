"""Escenarios del PSet 3 ejecutados de punta a punta contra Docker Compose.

Los escenarios que dependen del reloj (oferta que vence a los 15 minutos,
no-show por cancelación tardía) no están aquí: usan el reloj simulado en las
pruebas unitarias y de integración.
"""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest

pytestmark = pytest.mark.e2e


def nueva_clave():
    return str(uuid.uuid4())


def test_health_informa_estado_entorno_y_sha(http):
    salud = http.get("/health").json()

    assert salud["estado"] == "ok"
    assert salud["entorno"]
    assert salud["sha"]


def test_escenario_1_busqueda_por_nivel_da_un_resultado_distinto_en_cada_nivel(cliente):
    niveles = ("campus-norte", "biblioteca", "piso-1", "sala-1")

    resultados = [tuple(cliente.buscar(nodo)) for nodo in niveles]

    assert len(set(resultados)) == len(niveles)
    assert resultados[-1] == ("proyector-1", "sala-1")


def test_escenario_2_cancha_completa_se_rechaza_sin_cambiar_nada(cliente, persona):
    juan, ana = persona("juan"), persona("ana")
    cliente.reservar(juan, "mitad-a")
    antes = cliente.buscar("cancha")

    rechazo = cliente.reservar(ana, "cancha", esperado=409)

    assert "error" in rechazo
    assert cliente.buscar("cancha") == antes
    assert "mitad-b" in antes
    assert cliente.mis_reservas(ana) == []


def test_escenario_3_limite_diario_con_solicitudes_simultaneas(cliente, persona):
    juan = persona("juan")
    salida = Barrier(3)

    def intentar(inicio):
        cuerpo = dict(estudiante=juan, recurso="sala-2", fecha=cliente.fecha,
                      inicio=inicio, duracion_min=30)
        with httpx.Client(base_url=cliente.http.base_url, timeout=10) as propio:
            salida.wait()
            return propio.post("/v2/reservas", json=cuerpo,
                               headers={"Idempotency-Key": nueva_clave()}).status_code

    with ThreadPoolExecutor(max_workers=3) as hilos:
        codigos = sorted(hilos.map(intentar, ("18:00", "19:00", "20:00")))

    assert codigos == [201, 201, 409]
    assert len(cliente.mis_reservas(juan)) == 2


def test_escenario_4_cancelacion_ofrece_la_franja_y_la_oferta_se_acepta(cliente, persona):
    juan, ana = persona("juan"), persona("ana")
    reserva = cliente.reservar(juan, "sala-1")
    espera = dict(estudiante=ana, recurso="sala-1", fecha=cliente.fecha, inicio="18:00", duracion_min=60)
    cliente.pedir("POST", "/v2/espera", espera, esperado=201)

    cliente.cancelar(reserva)
    oferta = cliente.pedir("GET", f"/v2/ofertas?estudiante={ana}")[-1]
    aceptada = cliente.pedir("POST", f"/v2/ofertas/{oferta['id']}/aceptacion",
                             {"estudiante": ana}, esperado=201)

    assert oferta["estado"] == "PENDIENTE"
    assert aceptada["estado"] == "CONFIRMADA"
    assert cliente.pedir("GET", f"/v2/ofertas?estudiante={ana}")[-1]["estado"] == "ACEPTADA"
    assert "sala-1" not in cliente.buscar("sala-1")


def test_escenario_7_reenviar_la_misma_solicitud_no_duplica_reserva_ni_cobro(cliente, persona):
    luz = persona("luz")
    clave = nueva_clave()

    primera = cliente.reservar(luz, "cancha-sur", clave=clave)
    reenvio = cliente.reservar(luz, "cancha-sur", clave=clave)

    assert reenvio == primera
    assert len(cliente.mis_reservas(luz)) == 1


def test_escenario_7_misma_clave_con_otro_cuerpo_devuelve_422(cliente, persona):
    luz = persona("luz")
    clave = nueva_clave()
    cliente.reservar(luz, "cancha-sur", clave=clave)

    respuesta = cliente.reservar(luz, "cancha-sur", inicio="19:00", clave=clave, esperado=422)

    assert "error" in respuesta
    assert len(cliente.mis_reservas(luz)) == 1


def test_escenario_8_cancelacion_a_tiempo_y_repetirla_devuelve_409(cliente, persona):
    ana = persona("ana")
    reserva = cliente.reservar(ana, "cancha")

    cancelada = cliente.cancelar(reserva)
    repetida = cliente.cancelar(reserva, esperado=409)

    assert cancelada["estado"] == "CANCELADA"
    assert "error" in repetida
    assert "cancha" in cliente.buscar("cancha")


def test_escenario_9_cada_version_lee_la_reserva_de_la_otra_en_su_formato(cliente, persona):
    ana, luz = persona("ana"), persona("luz")
    vieja = cliente.pedir("POST", "/v1/reservas", dict(estudiante=ana, recurso="sala-1",
                          fecha=cliente.fecha, hora=18), esperado=201)
    nueva = cliente.reservar(luz, "sala-2", inicio="18:30", duracion=90)

    como_v2 = cliente.pedir("GET", f"/v2/reservas/{vieja['id']}")
    como_v1 = cliente.pedir("GET", f"/v1/reservas/{nueva['id']}")

    assert (como_v2["inicio"], como_v2["duracion_min"]) == ("18:00", 60)
    assert (como_v1["hora"], como_v1["minuto"], como_v1["duracion_min"]) == (18, 30, 90)


@pytest.mark.parametrize("cuerpo, esperado", [
    (dict(recurso="sala-1", inicio="18:00", duracion_min=60), 422),
    (dict(estudiante="x", recurso="sala-1", inicio="18:10", duracion_min=60), 422),
    (dict(estudiante="x", recurso="no-existe", inicio="18:00", duracion_min=60), 404),
])
def test_rechazos_de_negocio_devuelven_codigo_y_mensaje(cliente, cuerpo, esperado):
    respuesta = cliente.pedir("POST", "/v2/reservas", dict(cuerpo, fecha=cliente.fecha),
                              nueva_clave(), esperado)

    assert isinstance(respuesta.get("error"), str)


def test_reserva_v2_sin_idempotency_key_devuelve_422(cliente, persona):
    cuerpo = dict(estudiante=persona("ana"), recurso="sala-1", fecha=cliente.fecha,
                  inicio="18:00", duracion_min=60)

    respuesta = cliente.pedir("POST", "/v2/reservas", cuerpo, esperado=422)

    assert "Idempotency-Key" in respuesta["error"]

"""Pruebas de integración de la API de ReservaU con reloj y pasarela simulados."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from adaptadores.balanceador import construir
from adaptadores.entorno import crear_servicio
from adaptadores.externos import RelojSimulado
from adaptadores.fastapi_app import crear_app


@pytest.fixture
def servicio():
    return crear_servicio(backend="memoria", reloj=RelojSimulado())


@pytest.fixture
def cliente(servicio):
    app = crear_app(servicio, entorno="pruebas", sha="abc1234")
    with TestClient(app) as http:
        yield http


@pytest.fixture
def solicitud():
    # El reloj simulado comienza el 1 de diciembre de 2026 a las 08:00.
    return {
        "estudiante": "Ana",
        "recurso": "sala-1",
        "fecha": "2026-12-02",
        "inicio": "18:00",
        "duracion_min": 60,
    }


def reservar(cliente, datos, clave="reserva-1"):
    respuesta = cliente.post("/v2/reservas", json=datos, headers={"Idempotency-Key": clave})
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def test_health_identifica_el_despliegue(cliente):
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "entorno": "pruebas", "sha": "abc1234"}


def test_v1_y_v2_comparten_reservas_sin_perder_minutos(cliente, solicitud):
    vieja = cliente.post(
        "/v1/reservas",
        json={
            "estudiante": "Luz",
            "recurso": "sala-2",
            "fecha": solicitud["fecha"],
            "hora": 18,
        },
    )
    assert vieja.status_code == 201
    como_v2 = cliente.get(f"/v2/reservas/{vieja.json()['id']}")
    assert como_v2.status_code == 200
    assert como_v2.json()["inicio"] == "18:00"
    assert como_v2.json()["duracion_min"] == 60

    nueva = reservar(cliente, dict(solicitud, inicio="18:30", duracion_min=90))
    como_v1 = cliente.get(f"/v1/reservas/{nueva['id']}")
    assert como_v1.status_code == 200
    datos = como_v1.json()
    assert (datos["hora"], datos["minuto"], datos["duracion_min"]) == (18, 30, 90)


def test_reintento_repite_la_respuesta_y_rechaza_cambios(cliente, solicitud):
    primera = reservar(cliente, solicitud)
    assert reservar(cliente, solicitud) == primera
    cambio = cliente.post(
        "/v2/reservas",
        json=dict(solicitud, inicio="19:00"),
        headers={"Idempotency-Key": "reserva-1"},
    )
    assert cambio.status_code == 422
    assert cambio.json()["error"]
    guardadas = cliente.get("/v2/reservas", params={"estudiante": "Ana"})
    assert guardadas.status_code == 200
    assert guardadas.json() == [primera]


@pytest.mark.parametrize("ruta", ["/v2/reservas", "/v2/pagos"])
def test_v2_exige_clave_antes_de_operar(cliente, solicitud, ruta):
    datos = solicitud if ruta == "/v2/reservas" else {"reserva_id": "R-1", "monto": 5}
    respuesta = cliente.post(ruta, json=datos)
    assert respuesta.status_code == 422
    assert "Idempotency-Key" in respuesta.json()["error"]


def test_reserva_inexistente_devuelve_404(cliente):
    respuesta = cliente.get("/v2/reservas/inexistente")
    assert respuesta.status_code == 404
    assert respuesta.json()["error"]


def test_otra_persona_no_puede_cancelar_ni_ocupar_la_franja(cliente, solicitud):
    reserva = reservar(cliente, solicitud)
    ruta = f"/v2/reservas/{reserva['id']}"
    cancelacion = cliente.post(ruta + "/cancelacion", json={"estudiante": "Luz"})
    assert cancelacion.status_code == 403
    conflicto = cliente.post(
        "/v2/reservas",
        json=dict(solicitud, estudiante="Luz"),
        headers={"Idempotency-Key": "reserva-2"},
    )
    assert conflicto.status_code == 409
    assert cliente.get(ruta).json() == reserva


def test_serie_del_capitan_reserva_la_cancha_y_el_equipo_cada_semana(cliente, solicitud):
    serie = dict(solicitud, rol="capitan", recurso="cancha", semanas=2, equipo=["balon"])
    respuesta = cliente.post("/v2/recurrentes", json=serie)
    assert respuesta.status_code == 201
    fechas = [reserva["fecha"] for reserva in respuesta.json()]
    assert fechas == ["2026-12-02", "2026-12-09"]
    for fecha in fechas:
        consulta = {"nodo": "complejo", "fecha": fecha, "inicio": "18:00", "duracion_min": 60}
        libres = cliente.get("/v2/disponibilidad", params=consulta)
        assert libres.status_code == 200
        assert "red" in libres.json()
        assert "cancha" not in libres.json()
        assert "balon" not in libres.json()


def test_conflicto_en_segunda_semana_no_deja_reservas_parciales(cliente, solicitud):
    ocupada = dict(solicitud, estudiante="Luz", recurso="cancha", fecha="2026-12-09")
    reservar(cliente, ocupada)
    serie = dict(solicitud, rol="capitan", recurso="cancha", semanas=2)
    respuesta = cliente.post("/v2/recurrentes", json=serie)
    assert respuesta.status_code == 409
    assert "semana 2" in respuesta.json()["error"]
    guardadas = cliente.get("/v2/reservas", params={"estudiante": "Ana"})
    assert guardadas.status_code == 200
    assert guardadas.json() == []


def test_solo_el_administrador_puede_bloquear_y_anular(cliente, solicitud):
    reserva = reservar(cliente, solicitud)
    bloqueo = {
        "estudiante": "Juan",
        "motivo": "Mantenimiento",
        "inicio": "18:00",
        "duracion_min": 60,
        "destinos": [{"recurso": "sala-1", "fecha": solicitud["fecha"]}],
    }
    assert cliente.post("/v2/bloqueos", json=bloqueo).status_code == 403
    respuesta = cliente.post("/v2/bloqueos", json=dict(bloqueo, rol="administrador"))
    assert respuesta.status_code == 201
    assert respuesta.json()["anuladas"] == [reserva["id"]]
    actual = cliente.get(f"/v2/reservas/{reserva['id']}")
    assert actual.status_code == 200
    assert actual.json()["estado"] == "ANULADA_ADMINISTRATIVAMENTE"
    intento = cliente.post("/v2/reservas", json=solicitud, headers={"Idempotency-Key": "otra"})
    assert intento.status_code == 409


def test_cache_se_invalida_al_reservar_y_al_cancelar(cliente, servicio, solicitud):
    consulta = {
        "nodo": "sala-1",
        "fecha": solicitud["fecha"],
        "inicio": "18:00",
        "duracion_min": 60,
    }

    def disponibles():
        respuesta = cliente.get("/v2/disponibilidad", params=consulta)
        assert respuesta.status_code == 200
        return respuesta.json()

    for _ in range(50):
        assert "sala-1" in disponibles()
    assert servicio.estado()["lecturas"] == 1
    reserva = reservar(cliente, solicitud)
    assert "sala-1" not in disponibles()
    assert servicio.estado()["lecturas"] == 2
    respuesta = cliente.post(
        f"/v2/reservas/{reserva['id']}/cancelacion", json={"estudiante": "Ana"}
    )
    assert respuesta.status_code == 200
    assert "sala-1" in disponibles()
    assert servicio.estado()["lecturas"] == 3


def test_sms_se_reintenta_y_se_entrega_al_recuperarse(cliente, servicio, solicitud):
    servicio.proveedor("SUR", False)
    reserva = reservar(cliente, dict(solicitud, recurso="cancha-sur"))
    assert reserva["estado"] == "CONFIRMADA"
    assert servicio.procesar()["pendientes"] == 1
    servicio.proveedor("SUR", True)
    estado = servicio.procesar()
    assert estado["pendientes"] == 0
    assert estado["muertos"] == []
    (aviso,) = estado["entregados"]
    assert (aviso["estudiante"], aviso["canal"], aviso["intentos"]) == ("Ana", "SMS", 2)


def test_sms_pasa_a_mensajes_muertos_al_tercer_fallo(cliente, servicio, solicitud):
    servicio.proveedor("SUR", False)
    reservar(cliente, dict(solicitud, recurso="cancha-sur"))
    for _ in range(2):
        assert servicio.procesar()["muertos"] == []
    estado = servicio.procesar()
    assert estado["pendientes"] == 0
    assert estado["entregados"] == []
    (aviso,) = estado["muertos"]
    assert (aviso["estudiante"], aviso["intentos"]) == ("Ana", 3)


def test_dos_respuestas_de_pago_perdidas_no_duplican_el_cobro(solicitud):
    # El balanceador del PSet 3 reintenta el pago por HTTP tras dos respuestas 504.
    balanceador = construir()
    balanceador.solicitar("POST", "/sim/red", {"ruta": "/v2/pagos", "restantes": 2})
    pasarela = balanceador.servicio.pagos.pasarela
    with patch.object(pasarela, "cobrar", wraps=pasarela.cobrar) as cobrar:
        codigo, reserva = balanceador.solicitar(
            "POST",
            "/v2/reservas",
            dict(solicitud, recurso="cancha-sur"),
            {"Idempotency-Key": "reserva-sur"},
        )
        assert codigo == 201
        assert reserva["estado"] == "CONFIRMADA"
        assert balanceador.fallo["restantes"] == 0
        referencia = reserva["id"]
        assert balanceador.servicio.estado()["garantias"] == {referencia: "COBRADA"}
        codigo, error = balanceador.solicitar(
            "POST",
            "/v2/pagos",
            {"reserva_id": referencia, "monto": 7},
            {"Idempotency-Key": f"garantia-{referencia}"},
        )
        assert codigo == 422
        assert error["error"]
        cobrar.assert_called_once()


def test_cola_de_pagos_reembolsa_a_tiempo_y_retiene_por_no_show(cliente, servicio, solicitud):
    temprana = reservar(cliente, dict(solicitud, recurso="cancha"))
    tardia = reservar(cliente, dict(solicitud, estudiante="Luz", recurso="cancha-sur"), "reserva-2")

    def cancelar(reserva):
        respuesta = cliente.post(
            f"/v2/reservas/{reserva['id']}/cancelacion", json={"estudiante": reserva["estudiante"]}
        )
        assert respuesta.status_code == 200
        return respuesta.json()["estado"]

    assert cancelar(temprana) == "CANCELADA"
    servicio.avanzar(33 * 60)  # Falta una hora para la segunda reserva.
    assert cancelar(tardia) == "NO_SHOW"
    assert servicio.estado()["pagos_pendientes"] == 2
    estado = servicio.procesar()
    assert estado["pagos_pendientes"] == 0
    assert estado["garantias"] == {temprana["id"]: "REEMBOLSADA", tardia["id"]: "RETENIDA"}
    assert servicio.pagos.pasarela.reembolsos == {temprana["id"]}

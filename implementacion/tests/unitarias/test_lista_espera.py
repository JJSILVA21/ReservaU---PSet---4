import pytest

from adaptadores.entorno import crear_servicio
from adaptadores.externos import RelojSimulado


@pytest.fixture
def lista_con_oferta():
    reloj = RelojSimulado()
    servicio = crear_servicio(reloj=reloj)
    franja = ("sala-1", "2026-12-02", "18:00", 60)

    reserva = servicio.reservar("Juan", *franja)
    servicio.esperar("Ana", *franja)
    servicio.esperar("Luz", *franja)
    servicio.cancelar(reserva["id"], "Juan")
    return servicio, reloj


def test_oferta_vencida_da_paso_a_la_segunda_persona(lista_con_oferta):
    servicio, reloj = lista_con_oferta
    reloj.avanzar(14)
    assert servicio.ofertas("Ana")[0]["estado"] == "PENDIENTE"
    assert servicio.ofertas("Luz") == []

    reloj.avanzar(1)
    assert servicio.ofertas("Ana")[0]["estado"] == "VENCIDA"
    assert servicio.ofertas("Luz")[0]["estado"] == "PENDIENTE"


@pytest.fixture
def oferta_reasignada(lista_con_oferta):
    servicio, reloj = lista_con_oferta
    reloj.avanzar(15)
    return servicio, servicio.ofertas("Luz")[0]["id"]


def test_aceptar_oferta_reasignada_confirma_la_reserva(oferta_reasignada):
    servicio, oferta_id = oferta_reasignada
    reserva = servicio.aceptar(oferta_id, "Luz")

    assert reserva["estado"] == "CONFIRMADA"
    assert servicio.ofertas("Luz")[0]["estado"] == "ACEPTADA"


def test_aceptar_oferta_notifica_confirmacion_sin_aviso_de_cierre(oferta_reasignada):
    servicio, oferta_id = oferta_reasignada
    servicio.aceptar(oferta_id, "Luz")
    servicio.avisos.procesar()

    avisos_luz = [
        aviso["texto"].lower()
        for aviso in servicio.avisos.entregados
        if aviso["estudiante"] == "Luz"
    ]
    assert any("confirmada" in texto for texto in avisos_luz)
    assert all("no está disponible" not in texto for texto in avisos_luz)

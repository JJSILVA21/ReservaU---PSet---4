"""Regresión del PSet 3: un estudiante podía unirse a la lista de espera de su propia reserva.

Al cancelar, el sistema le ofrecía la misma franja que acababa de liberar y la
siguiente persona de la fila esperaba 15 minutos de más.
"""
import pytest

from adaptadores.entorno import crear_servicio
from dominio.modelo import Conflicto

FECHA = "2026-12-02"


@pytest.fixture
def servicio():
    return crear_servicio()


def test_quien_ya_tiene_la_franja_no_puede_unirse_a_su_lista_de_espera(servicio):
    servicio.reservar("juan", "sala-1", FECHA, "18:00", 60)

    with pytest.raises(Conflicto, match="Ya tienes una reserva"):
        servicio.esperar("juan", "sala-1", FECHA, "18:00", 60)


def test_al_cancelar_la_oferta_va_a_la_siguiente_persona_y_no_al_titular(servicio):
    reserva = servicio.reservar("juan", "sala-1", FECHA, "18:00", 60)
    with pytest.raises(Conflicto):
        servicio.esperar("juan", "sala-1", FECHA, "18:00", 60)
    servicio.esperar("ana", "sala-1", FECHA, "18:00", 60)

    servicio.cancelar(reserva["id"], "juan")

    assert servicio.ofertas("juan") == []
    assert [o["estado"] for o in servicio.ofertas("ana")] == ["PENDIENTE"]


def test_otra_persona_si_puede_unirse_a_la_lista_de_una_franja_ocupada(servicio):
    servicio.reservar("juan", "sala-1", FECHA, "18:00", 60)

    inscripcion = servicio.esperar("ana", "sala-1", FECHA, "18:00", 60)

    assert inscripcion["estado"] == "EN_ESPERA"


def test_con_dos_personas_en_espera_solo_la_primera_recibe_la_oferta(servicio):
    reserva = servicio.reservar("juan", "sala-1", FECHA, "18:00", 60)
    servicio.esperar("ana", "sala-1", FECHA, "18:00", 60)
    servicio.esperar("luz", "sala-1", FECHA, "18:00", 60)

    servicio.cancelar(reserva["id"], "juan")

    assert [o["estado"] for o in servicio.ofertas("ana")] == ["PENDIENTE"]
    assert servicio.ofertas("luz") == []

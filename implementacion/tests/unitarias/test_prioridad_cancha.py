from concurrent.futures import Future
from unittest.mock import patch

import pytest

from adaptadores.entorno import crear_servicio
from dominio.modelo import Conflicto

FECHA = "2026-12-02"


def test_estudiante_reserva_cancha_libre_antes_de_las_18_y_conserva_su_reserva():
    servicio = crear_servicio()
    servicio.ventana_coincidencia_segundos = 0
    reserva = servicio.reservar("ana", "cancha", FECHA, "17:00", 60)

    with pytest.raises(Conflicto):
        servicio.reservar("luis", "cancha", FECHA, "17:00", 60, "capitan")

    assert servicio.mis_reservas("ana") == [reserva]
    assert servicio.estado()["garantias"][reserva["id"]] == "COBRADA"


@pytest.mark.parametrize("inicio, ganador", [("17:00", "luis"), ("18:00", "ana"), ("19:00", "ana")])
def test_capitan_solo_tiene_prioridad_antes_de_las_18_en_solicitudes_simultaneas(inicio, ganador):
    servicio = crear_servicio()
    respuestas = {"ana": Future(), "luis": Future()}

    def llega_capitan(_):
        servicio.reservar("luis", "cancha", FECHA, inicio, 60, "capitan")

    with patch("casos_de_uso.servicio.Event") as ventana, patch(
        "casos_de_uso.servicio.Future", side_effect=respuestas.values()
    ), patch.object(Future, "result"):
        ventana.return_value.wait.side_effect = llega_capitan
        servicio.reservar("ana", "cancha", FECHA, inicio, 60)

    perdedor = "luis" if ganador == "ana" else "ana"
    assert respuestas[ganador].result(timeout=0)["estudiante"] == ganador
    with pytest.raises(Conflicto):
        respuestas[perdedor].result(timeout=0)
    assert servicio.mis_reservas(perdedor) == []

import pytest

from adaptadores.entorno import crear_servicio
from dominio.modelo import Conflicto


def test_tercera_reserva_del_dia_se_rechaza_sin_guardarla():
    servicio = crear_servicio()
    fecha = "2026-12-02"

    primera = servicio.reservar("Ana", "sala-2", fecha, "18:00", 30)
    segunda = servicio.reservar("Ana", "sala-2", fecha, "19:00", 30)

    with pytest.raises(Conflicto):
        servicio.reservar("Ana", "sala-2", fecha, "20:00", 30)

    guardadas = servicio.mis_reservas("Ana")
    assert sorted(reserva["id"] for reserva in guardadas) == sorted(
        [primera["id"], segunda["id"]]
    )
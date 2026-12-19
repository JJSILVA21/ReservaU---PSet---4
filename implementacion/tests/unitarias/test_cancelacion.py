from datetime import datetime, timedelta

import pytest

from dominio.modelo import Franja, PoliticaCancelacionCapitan


@pytest.mark.parametrize(
    ("anticipacion", "estado_esperado"),
    [
        (timedelta(hours=24), "CANCELADA"),
        (timedelta(hours=23, minutes=59), "NO_SHOW"),
        (timedelta(hours=12), "NO_SHOW"),
    ],
)
def test_cancelacion_del_capitan_respeta_la_ventana_de_24_horas(
    anticipacion, estado_esperado
):
    franja = Franja("2026-12-20", "18:00", 60)
    momento = datetime(2026, 12, 20, 18) - anticipacion

    assert PoliticaCancelacionCapitan().resolver(franja, momento) == estado_esperado

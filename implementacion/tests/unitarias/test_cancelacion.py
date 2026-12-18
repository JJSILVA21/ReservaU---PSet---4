from datetime import datetime, timedelta

import pytest

from dominio.modelo import Franja, PoliticaCancelacionCapitan


@pytest.mark.parametrize(
    ("horas_antes", "estado_esperado"),
    [(24, "CANCELADA"), (12, "NO_SHOW")],
)
def test_cancelacion_del_capitan_respeta_la_ventana_de_24_horas(
    horas_antes, estado_esperado
):
    franja = Franja("2026-12-20", "18:00", 60)
    momento = datetime(2026, 12, 20, 18) - timedelta(hours=horas_antes)

    assert PoliticaCancelacionCapitan().resolver(franja, momento) == estado_esperado
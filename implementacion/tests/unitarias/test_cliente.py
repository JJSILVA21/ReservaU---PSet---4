from unittest.mock import MagicMock, patch
import pytest

from web.cliente import ClienteReservaU, ErrorAPI


def test_respuesta_200_no_json_lanza_error_api():
    respuesta_falsa = MagicMock()
    respuesta_falsa.status_code = 200
    respuesta_falsa.content = b"<html>Error</html>"
    respuesta_falsa.text = "<html>Error</html>"
    respuesta_falsa.json.side_effect = ValueError("No JSON")

    cliente = ClienteReservaU(base_url="http://api.test")
    with patch("web.cliente.requests.request", return_value=respuesta_falsa):
        with pytest.raises(ErrorAPI) as exc_info:
            cliente.mis_reservas("ana")

    assert exc_info.value.codigo == 502


@pytest.mark.parametrize("codigo", [409, 422])
def test_rechazo_conserva_codigo_y_mensaje_para_la_web(codigo):
    with patch("web.cliente.requests.request") as enviar:
        enviar.return_value.status_code = codigo
        enviar.return_value.json.return_value = {"error": "Franja no disponible"}
        with pytest.raises(ErrorAPI) as error:
            ClienteReservaU().reservar("ana", "sala-1", "2027-01-20", "10:00", 60,
                                      "estudiante", "reserva-1")
    assert error.value.codigo == codigo
    assert error.value.mensaje == "Franja no disponible"


def test_reserva_y_pago_usan_v2_y_envian_la_clave_recibida(monkeypatch):
    monkeypatch.setenv("API_URL", "http://api.test/")
    cliente = ClienteReservaU()
    with patch("web.cliente.requests.request") as enviar:
        enviar.return_value.status_code = 201
        cliente.reservar("ana", "sala-1", "2027-01-20", "10:00", 60, "estudiante", "res-1")
        cliente.pagar("R-1", 5, "pago-1")

    reserva, pago = enviar.call_args_list
    assert reserva.kwargs["url"] == "http://api.test/v2/reservas"
    assert reserva.kwargs["headers"]["Idempotency-Key"] == "res-1"
    assert pago.kwargs["url"] == "http://api.test/v2/pagos"
    assert pago.kwargs["headers"]["Idempotency-Key"] == "pago-1"
    assert pago.kwargs["json"] == {"reserva_id": "R-1", "monto": 5}

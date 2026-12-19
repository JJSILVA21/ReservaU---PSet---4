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

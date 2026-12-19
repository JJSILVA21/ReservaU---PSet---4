import os

import requests


class ErrorAPI(Exception):
    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


class ClienteReservaU:
    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        url = base_url or os.environ.get("API_URL", "http://localhost:8000")
        self.base_url = url.rstrip("/")
        self.timeout = timeout

    def _solicitar(
        self,
        metodo: str,
        ruta: str,
        params: dict | None = None,
        json_body: dict | None = None,
        idempotency_key: str | None = None,
    ):
        url = f"{self.base_url}/v2{ruta}"
        headers = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        try:
            respuesta = requests.request(
                method=metodo,
                url=url,
                params=params,
                json=json_body,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ErrorAPI(503, f"No se pudo conectar con la API: {exc}") from exc

        try:
            datos = respuesta.json() if respuesta.content else {}
        except ValueError as exc:
            if respuesta.status_code >= 400:
                mensaje = respuesta.text or "Respuesta no válida del servidor."
                raise ErrorAPI(respuesta.status_code, mensaje) from exc
            raise ErrorAPI(502, "La API devolvió una respuesta que no es JSON válido.") from exc

        if respuesta.status_code >= 400:
            mensaje = datos.get("error") if isinstance(datos, dict) else str(datos)
            raise ErrorAPI(respuesta.status_code, mensaje or "Error en la solicitud.")

        return datos


    def buscar_disponibilidad(self, nodo: str, fecha: str, inicio: str, duracion_min: int):
        return self._solicitar(
            "GET",
            "/disponibilidad",
            params={
                "nodo": nodo,
                "fecha": fecha,
                "inicio": inicio,
                "duracion_min": str(duracion_min),
            },
        )

    def mis_reservas(self, estudiante: str):
        return self._solicitar("GET", "/reservas", params={"estudiante": estudiante})

    def obtener_reserva(self, reserva_id: str):
        return self._solicitar("GET", f"/reservas/{reserva_id}")

    def reservar(
        self,
        estudiante: str,
        recurso: str,
        fecha: str,
        inicio: str,
        duracion_min: int,
        rol: str,
        idempotency_key: str,
    ):
        cuerpo = {
            "estudiante": estudiante,
            "recurso": recurso,
            "fecha": fecha,
            "inicio": inicio,
            "duracion_min": duracion_min,
            "rol": rol,
        }
        return self._solicitar(
            "POST",
            "/reservas",
            json_body=cuerpo,
            idempotency_key=idempotency_key,
        )

    def cancelar(self, reserva_id: str, estudiante: str, rol: str = "estudiante"):
        return self._solicitar(
            "POST",
            f"/reservas/{reserva_id}/cancelacion",
            json_body={"estudiante": estudiante, "rol": rol},
        )

    def pagar(self, reserva_id: str, monto: float, idempotency_key: str):
        return self._solicitar(
            "POST",
            "/pagos",
            json_body={"reserva_id": reserva_id, "monto": monto},
            idempotency_key=idempotency_key,
        )

    def esperar(
        self,
        estudiante: str,
        recurso: str,
        fecha: str,
        inicio: str,
        duracion_min: int,
        rol: str = "estudiante",
    ):
        cuerpo = {
            "estudiante": estudiante,
            "recurso": recurso,
            "fecha": fecha,
            "inicio": inicio,
            "duracion_min": duracion_min,
            "rol": rol,
        }
        return self._solicitar("POST", "/espera", json_body=cuerpo)

    def ofertas(self, estudiante: str):
        return self._solicitar("GET", "/ofertas", params={"estudiante": estudiante})

    def aceptar_oferta(self, oferta_id: str, estudiante: str):
        return self._solicitar(
            "POST",
            f"/ofertas/{oferta_id}/aceptacion",
            json_body={"estudiante": estudiante},
        )

    def recurrente(
        self,
        estudiante: str,
        recurso: str,
        fecha: str,
        inicio: str,
        duracion_min: int,
        semanas: int,
        equipo: list[str],
        notas: str,
        rol: str = "capitan",
    ):
        cuerpo = {
            "estudiante": estudiante,
            "recurso": recurso,
            "fecha": fecha,
            "inicio": inicio,
            "duracion_min": duracion_min,
            "semanas": semanas,
            "equipo": equipo,
            "notas": notas,
            "rol": rol,
        }
        return self._solicitar("POST", "/recurrentes", json_body=cuerpo)

    def bloquear(
        self,
        estudiante: str,
        motivo: str,
        inicio: str,
        duracion_min: int,
        destinos: list[dict],
        equipo: list[str],
        rol: str = "administrador",
    ):
        cuerpo = {
            "estudiante": estudiante,
            "motivo": motivo,
            "inicio": inicio,
            "duracion_min": duracion_min,
            "destinos": destinos,
            "equipo": equipo,
            "rol": rol,
        }
        return self._solicitar("POST", "/bloqueos", json_body=cuerpo)

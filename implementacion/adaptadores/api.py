"""Piezas del contrato REST que comparte el adaptador FastAPI.

El enrutamiento HTTP vive en adaptadores/fastapi_app.py; aquí quedan la
idempotencia y las conversiones de franja entre /v1 y /v2.
"""
from copy import deepcopy
from json import dumps
from threading import Lock


class AlmacenIdempotencia:
    def __init__(self):
        self.respuestas = {}
        self.candados = {}
        self.lock = Lock()

    def ejecutar(self, ruta, clave, cuerpo, operacion):
        identificador = (ruta, clave)
        firma = dumps(cuerpo, sort_keys=True, separators=(",", ":"))
        with self.lock:
            candado = self.candados.setdefault(identificador, Lock())
        with candado:
            if identificador in self.respuestas:
                anterior, respuesta = self.respuestas[identificador]
                if anterior != firma:
                    return 422, {"error": "La clave ya se usó con otro cuerpo."}
                return deepcopy(respuesta)
            respuesta = operacion()
            self.respuestas[identificador] = firma, deepcopy(respuesta)
            return respuesta


class Parametros(dict):
    def __missing__(self, campo):
        raise ValueError(f"Falta el campo {campo}.")


def franja(version, datos):
    if version == "v1":
        hora = int(datos["hora"])
        if not 0 <= hora < 24 or str(hora) != str(datos["hora"]):
            raise ValueError("hora debe ser un entero entre 0 y 23.")
        return f"{hora:02}:00", 60
    duracion = datos["duracion_min"]
    if isinstance(duracion, bool) or str(int(duracion)) != str(duracion):
        raise ValueError("duracion_min debe ser un entero.")
    return datos["inicio"], int(duracion)


def representar(version, respuesta):
    if version == "v2":
        return respuesta
    if isinstance(respuesta, list):
        return [representar(version, elemento) for elemento in respuesta]
    if isinstance(respuesta, dict) and "inicio" in respuesta:
        datos = dict(respuesta)
        hora, minuto = datos.pop("inicio").split(":")
        datos.update(hora=int(hora), minuto=int(minuto))
        return datos
    return respuesta

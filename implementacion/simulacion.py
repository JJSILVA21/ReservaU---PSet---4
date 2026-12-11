from concurrent.futures import ThreadPoolExecutor
from itertools import count
from threading import Barrier
from urllib.parse import urlencode

from adaptadores.balanceador import construir


FECHA = "2026-12-02"


class Cliente:
    def __init__(self, backend="memoria"):
        self.balanceador = construir(backend)
        self.claves = count(1)

    def pedir(self, metodo, ruta, datos=None, clave=None, esperado=200):
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        codigo, respuesta = self.balanceador.solicitar(metodo, ruta, datos, cabeceras)
        if codigo != esperado:
            raise AssertionError(f"{ruta}: se esperaba {esperado}, se recibió {codigo}: {respuesta}")
        return respuesta

    def reservar(self, persona, recurso, hora="18:00", duracion=60, esperado=201):
        cuerpo = dict(estudiante=persona, recurso=recurso, fecha=FECHA,
                      inicio=hora, duracion_min=duracion)
        return self.pedir("POST", "/v2/reservas", cuerpo, f"res-{next(self.claves)}", esperado)

    def buscar(self, nodo):
        consulta = urlencode(dict(nodo=nodo, fecha=FECHA, inicio="18:00", duracion_min=60))
        return self.pedir("GET", "/v2/disponibilidad?" + consulta)

    def cancelar(self, reserva):
        return self.pedir("POST", f"/v2/reservas/{reserva['id']}/cancelacion",
                          {"estudiante": reserva["estudiante"]})

    def estado(self):
        return self.pedir("GET", "/sim/estado")


def busqueda():
    c = Cliente()
    resultados = []
    for nodo in ("campus-norte", "biblioteca", "piso-1", "sala-1"):
        libres = c.buscar(nodo)
        print(f"  {nodo}: {', '.join(libres)}")
        resultados.append(tuple(sorted(libres)))
    assert len(set(resultados)) == 4


def mitades():
    c = Cliente()
    mitad = c.reservar("Juan", "mitad-a")
    print("  Juan reservó la mitad A:", mitad["estado"])
    antes = c.buscar("cancha")
    rechazo = c.reservar("Ana", "cancha", esperado=409)
    despues = c.buscar("cancha")
    print(" ", rechazo["error"], "Disponibles antes y después:", antes, despues)
    assert antes == despues and "mitad-b" in despues


def limite(backend):
    c = Cliente(backend)
    inicio = Barrier(3)

    def intentar(hora):
        inicio.wait()
        datos = dict(estudiante="Juan", recurso="sala-2", fecha=FECHA,
                     inicio=hora, duracion_min=30)
        codigo, _ = c.balanceador.solicitar("POST", "/v2/reservas", datos,
                                            {"Idempotency-Key": f"cupo-{hora}"})
        return codigo

    print(f"  Se envían tres solicitudes simultáneas al repositorio en {backend}.")
    with ThreadPoolExecutor(max_workers=3) as hilos:
        codigos = sorted(hilos.map(intentar, ("18:00", "19:00", "20:00")))
    cantidad = len(c.pedir("GET", "/v2/reservas?estudiante=Juan"))
    print(f"  {backend}: {codigos}; reservas guardadas: {cantidad}.")
    assert codigos == [201, 201, 409] and cantidad == 2
    return codigos, cantidad


def lista_de_espera():
    c = Cliente()
    reserva = c.reservar("Juan", "sala-1")
    print("  Juan ocupa sala-1.")
    for persona in ("Ana", "Luz"):
        c.pedir("POST", "/v2/espera", dict(estudiante=persona, recurso="sala-1",
                fecha=FECHA, inicio="18:00", duracion_min=60), esperado=201)
        print(f"  {persona} se une a la lista de espera.")
    print("  Cancelación:", c.cancelar(reserva)["estado"])
    primera = c.pedir("GET", "/v2/ofertas?estudiante=Ana")[-1]
    print("  Oferta de Ana:", primera["estado"], "hasta", primera["vence"])
    c.pedir("POST", "/sim/reloj", {"minutos": 15})
    estado_ana = c.pedir("GET", "/v2/ofertas?estudiante=Ana")[-1]["estado"]
    print("  Después de 15 minutos, la oferta de Ana está", estado_ana)
    assert estado_ana == "VENCIDA"
    segunda = c.pedir("GET", "/v2/ofertas?estudiante=Luz")[-1]
    print("  Luz recibe la siguiente oferta:", segunda["estado"])
    c.pedir("POST", f"/v2/ofertas/{segunda['id']}/aceptacion", {"estudiante": "Luz"}, esperado=201)
    assert c.pedir("GET", "/v2/ofertas?estudiante=Luz")[-1]["estado"] == "ACEPTADA"
    c.pedir("POST", "/sim/trabajar")
    textos = [n["texto"] for n in c.estado()["entregados"] if n["estudiante"] == "Luz"]
    print("  Ana: VENCIDA. Luz: ACEPTADA. Avisos entregados a Luz:", textos)
    assert textos and all("no disponible" not in t.lower() and "no está disponible" not in t.lower()
                          for t in textos)


def cache():
    c = Cliente()
    for _ in range(50):
        libres = c.buscar("sala-1")
    lecturas = c.estado()["lecturas"]
    print(f"  50 consultas, {lecturas} lectura al repositorio. Disponibles: {libres}")
    c.reservar("Ana", "sala-1")
    actualizados = c.buscar("sala-1")
    nuevas = c.estado()["lecturas"] - lecturas
    print(f"  Tras reservar, la siguiente consulta hace {nuevas} lectura. Disponibles: {actualizados}")
    assert lecturas == nuevas == 1 and "sala-1" in libres and "sala-1" not in actualizados


def notificaciones():
    c = Cliente()
    c.pedir("POST", "/sim/proveedor", {"sede": "SUR", "disponible": False})
    reserva = c.reservar("Ana", "cancha-sur")
    c.pedir("POST", "/sim/trabajar")
    print(" ", reserva["estado"], "con SMS caído. Pendientes:", c.estado()["pendientes"])
    assert reserva["estado"] == "CONFIRMADA" and c.estado()["pendientes"] >= 1
    c.pedir("POST", "/sim/proveedor", {"sede": "SUR", "disponible": True})
    c.pedir("POST", "/sim/trabajar")
    assert any(m["estudiante"] == "Ana" for m in c.estado()["entregados"])
    print("  El SMS de Ana se entregó al recuperarse el proveedor.")
    c.pedir("POST", "/sim/proveedor", {"sede": "SUR", "disponible": False})
    c.reservar("Luz", "cancha-sur", "19:00")
    for intento in range(1, 4):
        c.pedir("POST", "/sim/trabajar")
        print("  Intento", intento, "avisos muertos:", len(c.estado()["muertos"]))
    assert any(m["estudiante"] == "Luz" for m in c.estado()["muertos"])


def cobro(reiniciar):
    c = Cliente()
    perdidas = 1 if reiniciar else 2
    c.pedir("POST", "/sim/red", {"ruta": "/v2/pagos", "restantes": perdidas, "apagar": reiniciar})
    reserva = c.reservar("Luz", "cancha-sur")
    referencia = reserva["id"]
    clave = f"garantia-{referencia}"
    print("  Reserva", referencia, reserva["estado"], "Cargos en la pasarela:", c.estado()["cargos"])
    assert c.estado()["cargos"] == 1 and c.estado()["garantias"][referencia] == "COBRADA"
    if not reiniciar:
        error = c.pedir("POST", "/v2/pagos", {"reserva_id": referencia, "monto": 7}, clave, 422)
        print(" ", error["error"])
        assert c.estado()["cargos"] == 1


def liquidaciones():
    c = Cliente()
    temprana = c.reservar("Ana", "cancha")
    tardia = c.reservar("Luz", "cancha-sur")
    print("  Cancelación a tiempo:", c.cancelar(temprana)["estado"])
    c.pedir("POST", "/sim/reloj", {"minutos": 33 * 60})
    print("  Cancelación una hora antes:", c.cancelar(tardia)["estado"])
    assert c.estado()["pagos_pendientes"] == 2
    print("  Resultados en la cola de Pagos:", c.estado()["pagos_pendientes"])
    c.pedir("POST", "/sim/trabajar")
    estados = c.estado()["garantias"]
    assert estados[temprana["id"]] == "REEMBOLSADA" and estados[tardia["id"]] == "RETENIDA"
    print("  Garantías:", estados)


def versiones():
    c = Cliente()
    vieja = c.pedir("POST", "/v1/reservas", dict(estudiante="Ana", recurso="sala-1",
                   fecha=FECHA, hora=18), esperado=201)
    nueva = c.reservar("Luz", "sala-2", "18:30", 90)
    como_v2 = c.pedir("GET", f"/v2/reservas/{vieja['id']}")
    como_v1 = c.pedir("GET", f"/v1/reservas/{nueva['id']}")
    print("  La app v2 lee", como_v2["inicio"], "duración", como_v2["duracion_min"])
    print("  La app v1 lee hora", como_v1["hora"], "minuto", como_v1["minuto"],
          "duración", como_v1["duracion_min"])
    assert (como_v2["inicio"], como_v2["duracion_min"]) == ("18:00", 60)
    assert (como_v1["hora"], como_v1["minuto"], como_v1["duracion_min"]) == (18, 30, 90)


def comparar_repositorios():
    memoria = limite("memoria")
    sqlite = limite("sqlite")
    assert memoria == sqlite


def main():
    escenarios = [
        ("Búsqueda por nivel", busqueda),
        ("Cancha principal y mitades", mitades),
        ("Límite diario con solicitudes simultáneas", lambda: limite("memoria")),
        ("Oferta vencida y oferta aceptada", lista_de_espera),
        ("Caché de disponibilidad", cache),
        ("SMS caído, recuperación y mensajes muertos", notificaciones),
        ("Dos respuestas de cobro perdidas", lambda: cobro(False)),
        ("Reembolso y retención por cola", liquidaciones),
        ("Compatibilidad móvil", versiones),
        ("Caída de una instancia al cobrar", lambda: cobro(True)),
        ("El mismo límite diario con memoria y SQLite", comparar_repositorios),
    ]
    for numero, (titulo, ejecutar) in enumerate(escenarios, start=1):
        print(f"\n{numero}. {titulo}")
        ejecutar()
    print("\n11 escenarios completados.")


if __name__ == "__main__":
    main()

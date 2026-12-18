from adaptadores.entorno import crear_servicio
from adaptadores.externos import RelojSimulado


def test_oferta_vencida_da_paso_a_la_segunda_persona():
    reloj = RelojSimulado()
    servicio = crear_servicio(reloj=reloj)
    franja = ("sala-1", "2026-12-02", "18:00", 60)

    reserva = servicio.reservar("Juan", *franja)
    servicio.esperar("Ana", *franja)
    servicio.esperar("Luz", *franja)
    servicio.cancelar(reserva["id"], "Juan")

    assert servicio.ofertas("Ana")[0]["estado"] == "PENDIENTE"
    assert servicio.ofertas("Luz") == []

    reloj.avanzar(15)

    assert servicio.ofertas("Ana")[0]["estado"] == "VENCIDA"
    oferta = servicio.ofertas("Luz")[0]
    assert oferta["estado"] == "PENDIENTE"

    reserva_luz = servicio.aceptar(oferta["id"], "Luz")

    assert reserva_luz["estado"] == "CONFIRMADA"
    assert servicio.ofertas("Luz")[0]["estado"] == "ACEPTADA"

    servicio.avisos.procesar()
    avisos_luz = [
        aviso["texto"].lower()
        for aviso in servicio.avisos.entregados
        if aviso["estudiante"] == "Luz"
    ]
    assert any("confirmada" in texto for texto in avisos_luz)
    assert all("no disponible" not in texto for texto in avisos_luz)
    assert all("no está disponible" not in texto for texto in avisos_luz)
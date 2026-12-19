from unittest.mock import Mock, call

from adaptadores.entorno import catalogo
from adaptadores.externos import RelojSimulado
from adaptadores.repositorios import RepositorioMemoria
from casos_de_uso.servicio import ReservaU
from dominio.modelo import HorarioSede


FRANJA = ("cancha", "2026-12-02", "18:00", 60)


def crear():
    cache = Mock(spec_set=["buscar", "invalidar"])
    avisos = Mock(spec_set=["publicar"])
    pagos = Mock(spec_set=["abrir_orden", "cobrar", "verificar_cobro", "solicitar_liquidacion"])
    servicio = ReservaU(RepositorioMemoria(), RelojSimulado(), catalogo(), {"NORTE": HorarioSede(6, 22)},
                        cache=cache, avisos=avisos, pagos=pagos)
    servicio.ventana_coincidencia_segundos = 0
    return servicio, cache, avisos, pagos


def test_busqueda_usa_la_cache_inyectada():
    servicio, cache, _, _ = crear()
    cache.buscar.return_value = ["cancha"]
    assert servicio.buscar(*FRANJA) == ["cancha"]
    cache.buscar.assert_called_once()


def test_ocupar_y_liberar_invalidan_la_cache():
    servicio, cache, _, _ = crear()
    reserva = servicio.reservar("Ana", *FRANJA)
    assert cache.invalidar.call_count == 1
    servicio.cancelar(reserva["id"], "Ana")
    assert [c.args[0].id for c in cache.invalidar.call_args_list] == [reserva["id"]] * 2


def test_confirmacion_y_cancelacion_publican_avisos():
    servicio, _, avisos, _ = crear()
    identificador = servicio.reservar("Ana", *FRANJA)["id"]
    estado = servicio.cancelar(identificador, "Ana")["estado"]
    assert avisos.publicar.call_args_list == [
        call("Ana", "NORTE", f"Reserva {identificador} confirmada."),
        call("Ana", "NORTE", f"Reserva {identificador}: {estado}."),
    ]


def test_reserva_abre_orden_y_cobra_garantia():
    servicio, _, _, pagos = crear()
    identificador = servicio.reservar("Ana", *FRANJA)["id"]
    assert pagos.method_calls == [
        call.abrir_orden(identificador),
        call.cobrar(identificador, 5, f"garantia-{identificador}"),
    ]


def test_cancelacion_solicita_liquidacion_sin_conocer_la_cola():
    servicio, _, _, pagos = crear()
    identificador = servicio.reservar("Ana", *FRANJA)["id"]
    estado = servicio.cancelar(identificador, "Ana")["estado"]
    pagos.solicitar_liquidacion.assert_called_once_with(identificador, estado)

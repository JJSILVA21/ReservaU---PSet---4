from concurrent.futures import Future
from threading import Event, Lock, RLock

from dominio.modelo import (
    Bloqueo, Calendario, Conflicto, FabricaReservas, Franja, ListaEspera,
    Recurso, Reserva, ReservaRecurrenteBuilder, suspension_vigente,
)
from casos_de_uso.eventos import CacheDisponibilidad, ColaNotificaciones, Eventos, Pagos
from casos_de_uso.puertos import RepositorioReservas, Reloj


class ReservaU:
    ventana_coincidencia_segundos = 0.05

    def __init__(self, repositorio: RepositorioReservas, reloj: Reloj, campus, horarios, proveedores, pasarela):
        self.repo = repositorio
        self.reloj = reloj
        self.nodos = {n.id: n for raiz in campus for n in raiz.recorrer()}
        self.horarios = horarios
        self.cache = CacheDisponibilidad(reloj)
        self.avisos = ColaNotificaciones(proveedores)
        self.pagos = Pagos(pasarela)
        self.cobrar_garantia = self.pagar
        self.listas = {}
        self.siguiente_oferta = 1
        self.lock = RLock()
        self._lock_solicitudes = Lock()
        self._solicitudes_cancha = []
        self.lock_pagos = RLock()
        self.eventos = Eventos()
        self.eventos.suscribir("ocupada", self.cache.invalidar)
        self.eventos.suscribir("liberada", self.cache.invalidar)
        self.eventos.suscribir("ocupada", self._al_ocupar)
        self.eventos.suscribir("liberada", self._al_liberar)

    def _recurso(self, identificador):
        nodo = self.nodos[identificador]
        if not isinstance(nodo, Recurso):
            raise ValueError("Selecciona un recurso reservable.")
        return nodo

    def _abierto(self, recurso, franja):
        return self.horarios[recurso.sede].permite(franja)

    def _libre(self, recurso, franja, reservas):
        return self._abierto(recurso, franja) and all(
            Calendario(unidad, reservas.values()).disponible(franja) for unidad in recurso.unidades)

    def buscar(self, nodo, fecha, inicio, duracion_min):
        espacio = self.nodos[nodo]
        franja = Franja(fecha, inicio, duracion_min)
        if franja.comienzo() < self.reloj.ahora():
            raise ValueError("La fecha de consulta ya pasó.")

        def consultar():
            reservas = self.repo.leer_disponibilidad()
            return espacio.buscar(franja, lambda r, f: self._libre(r, f, reservas))

        with self.lock:
            return self.cache.buscar((nodo, franja), consultar)

    def _validar(self, estudiante, rol, recurso, franja, reservas):
        if not isinstance(estudiante, str) or not estudiante.strip():
            raise ValueError("Falta el identificador del solicitante.")
        tipo_reserva = FabricaReservas.tipo(rol)
        if franja.comienzo() < self.reloj.ahora():
            raise ValueError("La fecha o la franja ya pasó.")
        if not self._abierto(recurso, franja) or not recurso.admite(franja):
            raise ValueError("La duración o el horario no están permitidos.")
        if recurso.tipo == "cancha" and not tipo_reserva.prioridad.permite_reservar(franja):
            raise Conflicto("La franja está reservada para equipos oficiales.")
        fin = suspension_vigente(reservas.values(), estudiante, self.reloj.ahora())
        if fin:
            raise Conflicto(f"Solicitante suspendido hasta {fin.isoformat()}.")

    def _agregar(self, reservas, estudiante, rol, recurso, franja, equipo=(), notas=""):
        unidades = list(recurso.unidades)
        self._validar(estudiante, rol, recurso, franja, reservas)
        for identificador in equipo:
            extra = self._recurso(identificador)
            if extra.tipo != "equipo" or extra.sede != recurso.sede:
                raise ValueError("El equipo debe corresponder a la sede.")
            unidades.extend(extra.unidades)
        reserva = FabricaReservas.crear(f"R-{len(reservas)+1}", estudiante, rol, recurso.id,
                                        franja, dict.fromkeys(unidades), notas)
        return self._registrar_en_calendarios(reservas, reserva)

    def _registrar_en_calendarios(self, reservas, reserva):
        eventos = [Calendario(unidad, reservas.values()).agregar(reserva)
                   for unidad in reserva.calendarios]
        reservas[reserva.id] = reserva
        return eventos[0]

    def _aviso(self, reserva, texto):
        self.avisos.publicar(reserva.estudiante, self._recurso(reserva.recurso).sede, texto)

    def _cobrar_si_aplica(self, reserva):
        if self._recurso(reserva.recurso).tipo == "cancha" and reserva.rol == "estudiante":
            with self.lock_pagos:
                self.pagos.abrir_orden(reserva.id)
            try:
                self.cobrar_garantia(reserva.id, 5, f"garantia-{reserva.id}")
            except (TimeoutError, ConnectionError, ValueError):
                with self.lock_pagos:
                    if not self.pagos.verificar_cobro(reserva.id):
                        raise

    def _confirmada(self, evento):
        reserva = evento.reserva
        self.eventos.publicar(evento.nombre, reserva)
        self._aviso(reserva, f"Reserva {reserva.id} confirmada.")

    def reservar(self, estudiante, recurso, fecha, inicio, duracion_min, rol="estudiante"):
        espacio = self._recurso(recurso)
        franja = Franja(fecha, inicio, duracion_min)
        if espacio.tipo != "cancha":
            return self._reservar(estudiante, espacio, franja, rol)

        respuesta = Future()
        with self._lock_solicitudes:
            primera = not self._solicitudes_cancha
            self._solicitudes_cancha.append((estudiante, espacio, franja, rol, respuesta))

        if primera:
            Event().wait(self.ventana_coincidencia_segundos)
            with self.lock:
                with self._lock_solicitudes:
                    solicitudes = self._solicitudes_cancha
                    self._solicitudes_cancha = []
                solicitudes.sort(key=lambda solicitud: solicitud[3] != "capitan")
                for titular, cancha, horario, tipo, resultado in solicitudes:
                    try:
                        reserva = self._reservar(titular, cancha, horario, tipo)
                    except Exception as error:
                        resultado.set_exception(error)
                    else:
                        resultado.set_result(reserva)

        return respuesta.result()

    def _reservar(self, estudiante, recurso, franja, rol):
        with self.lock:
            with self.repo.transaccion() as reservas:
                evento = self._agregar(reservas, estudiante, rol, recurso, franja)
                self._cobrar_si_aplica(evento.reserva)
            self._confirmada(evento)
            return evento.reserva.datos()

    def obtener(self, reserva_id):
        return self.repo.leer()[reserva_id].datos()

    def mis_reservas(self, estudiante):
        return [r.datos() for r in self.repo.leer().values()
                if r.estudiante == estudiante and r.rol != "bloqueo"]

    def _cambiar_estado(self, reservas, reserva, administrativa=False):
        calendario = Calendario(reserva.calendarios[0], reservas.values())
        evento = calendario.cancelar(reserva, self.reloj.ahora(), administrativa)
        reservas[reserva.id] = evento.reserva
        return evento

    def _cancelada(self, evento):
        reserva = evento.reserva
        self.eventos.publicar(evento.nombre, reserva)
        with self.lock_pagos:
            self.pagos.pendientes.append((reserva.id, reserva.estado))
        self._aviso(reserva, f"Reserva {reserva.id}: {reserva.estado}.")

    def cancelar(self, reserva_id, estudiante, rol="estudiante"):
        with self.lock:
            with self.repo.transaccion() as reservas:
                reserva = reservas[reserva_id]
                administrativa = rol == "administrador"
                if not administrativa and reserva.estudiante != estudiante:
                    raise PermissionError("La reserva pertenece a otro solicitante.")
                evento = self._cambiar_estado(reservas, reserva, administrativa)
            self._cancelada(evento)
            return evento.reserva.datos()

    def pagar(self, reserva_id, monto, clave):
        with self.lock_pagos:
            return self.pagos.cobrar(reserva_id, monto, clave)

    def recurrente(self, estudiante, recurso, fecha, inicio, duracion_min, semanas=2,
                   equipo=(), notas="", rol="capitan"):
        if rol != "capitan":
            raise PermissionError("Solo un capitán puede crear una serie.")
        solicitud = (ReservaRecurrenteBuilder(Franja(fecha, inicio, duracion_min))
                     .con_numero_semanas(semanas)
                     .con_equipo_prestado(equipo)
                     .con_notas(notas)
                     .build())
        recurso = self._recurso(recurso)
        if recurso.tipo != "cancha":
            raise ValueError("La serie deportiva requiere una cancha.")
        serie = []
        with self.lock:
            with self.repo.transaccion() as reservas:
                for semana, franja in enumerate(solicitud.franjas, start=1):
                    try:
                        reserva = self._agregar(reservas, estudiante, rol, recurso, franja,
                                                solicitud.equipo, solicitud.notas)
                    except Conflicto as error:
                        raise Conflicto(f"Conflicto en la semana {semana}: {error}") from error
                    serie.append(reserva)
            for evento in serie:
                self._confirmada(evento)
            return [e.reserva.datos() for e in serie]

    def bloquear(self, estudiante, motivo, inicio, duracion_min, destinos, equipo=(), rol="administrador"):
        if rol != "administrador":
            raise PermissionError("Se requiere un administrador.")
        plantilla = Bloqueo(motivo, inicio, duracion_min, list(equipo))
        anuladas, creados = [], []
        with self.lock:
            with self.repo.transaccion() as reservas:
                for destino in destinos:
                    clon = plantilla.clonar()
                    recurso = self._recurso(destino["recurso"])
                    franja = Franja(destino["fecha"], clon.inicio, clon.duracion_min)
                    if not self._abierto(recurso, franja) or franja.comienzo() < self.reloj.ahora():
                        raise ValueError("Franja de bloqueo inválida.")
                    for r in list(reservas.values()):
                        if (r.estado == "CONFIRMADA" and r.franja.solapa(franja) and
                                set(r.calendarios).intersection(recurso.unidades)):
                            if r.rol == "bloqueo":
                                raise Conflicto("Ya hay un bloqueo en esa franja.")
                            anuladas.append(self._cambiar_estado(reservas, r, True))
                    bloqueo = Reserva(f"B-{len(reservas)+1}", estudiante, "bloqueo", recurso.id,
                                      franja, recurso.unidades, notas=clon.motivo)
                    evento = self._registrar_en_calendarios(reservas, bloqueo)
                    creados.append((evento, clon.equipo))
            for evento in anuladas:
                self._cancelada(evento)
            for evento, _ in creados:
                self.eventos.publicar(evento.nombre, evento.reserva)
        return dict(bloqueos=[dict(e.reserva.datos(), equipo=equipo) for e, equipo in creados],
                    anuladas=[e.reserva.id for e in anuladas])

    def esperar(self, estudiante, recurso, fecha, inicio, duracion_min, rol="estudiante"):
        with self.lock:
            franja = Franja(fecha, inicio, duracion_min)
            espacio = self._recurso(recurso)
            reservas = self.repo.leer()
            self._validar(estudiante, rol, espacio, franja, reservas)
            if self._libre(espacio, franja, reservas):
                raise Conflicto("La franja está libre.")
            if any(Calendario(unidad, reservas.values()).reservada_por(estudiante, franja)
                   for unidad in espacio.unidades):
                raise Conflicto("Ya tienes una reserva en esa franja.")
            lista = self.listas.setdefault((recurso, franja), ListaEspera(recurso, franja))
            lista.unir(estudiante, rol)
            return dict(estudiante=estudiante, recurso=recurso, estado="EN_ESPERA")

    def _ofrecer(self, lista):
        recurso = self._recurso(lista.recurso)
        if not self._libre(recurso, lista.franja, self.repo.leer()):
            return
        oferta = lista.ofrecer(f"O-{self.siguiente_oferta}", self.reloj.ahora())
        if oferta:
            self.siguiente_oferta += 1
            self.avisos.publicar(oferta.estudiante, recurso.sede, f"Oferta {oferta.id} disponible.")

    def _afectadas(self, reserva):
        for lista in self.listas.values():
            unidades = self._recurso(lista.recurso).unidades
            if set(unidades).intersection(reserva.calendarios) and reserva.franja.solapa(lista.franja):
                yield lista

    def _al_liberar(self, reserva):
        for lista in self._afectadas(reserva):
            self._ofrecer(lista)

    def _al_ocupar(self, reserva):
        for lista in self._afectadas(reserva):
            oferta = lista.actual()
            if oferta:
                lista.cerrar("CERRADA")
                self.avisos.publicar(oferta.estudiante, self._recurso(lista.recurso).sede,
                                    f"Oferta {oferta.id}: ya no está disponible.")

    def vencer_ofertas(self):
        for lista in self.listas.values():
            oferta = lista.actual()
            if oferta and self.reloj.ahora() >= oferta.vence:
                lista.cerrar("VENCIDA")
                self._ofrecer(lista)

    def ofertas(self, estudiante):
        with self.lock:
            self.vencer_ofertas()
            return [o.datos() for lista in self.listas.values() for o in lista.ofertas
                    if o.estudiante == estudiante]

    def aceptar(self, oferta_id, estudiante):
        with self.lock:
            self.vencer_ofertas()
            for lista in self.listas.values():
                oferta = lista.actual()
                if not oferta or oferta.id != oferta_id:
                    continue
                if oferta.estudiante != estudiante:
                    raise PermissionError("La oferta pertenece a otra persona.")
                with self.repo.transaccion() as reservas:
                    evento = self._agregar(reservas, estudiante, oferta.rol, self._recurso(oferta.recurso),
                                            oferta.franja)
                    self._cobrar_si_aplica(evento.reserva)
                lista.cerrar("ACEPTADA")
                self._confirmada(evento)
                return evento.reserva.datos()
            raise Conflicto("La oferta no está pendiente.")

from copy import deepcopy

from adaptadores.externos import FabricaSedeNorte, FabricaSedeSur, PasarelaSimulada, RelojSimulado
from adaptadores.repositorios import RepositorioMemoria, RepositorioSQLite
from adaptadores.servicios import CacheDisponibilidad, ColaNotificaciones, Pagos
from casos_de_uso.servicio import ReservaU
from dominio.modelo import CanchaDivisible, Grupo, Recurso


def catalogo():
    norte = "NORTE"
    sala = Recurso("sala-1", "sala", norte, [Recurso("proyector-1", "equipo", norte)])
    biblioteca = Grupo("biblioteca", [
        Grupo("piso-1", [sala, Recurso("sala-2", "sala", norte)]),
        Grupo("piso-2", [Recurso("sala-3", "sala", norte)]),
    ])
    cancha = CanchaDivisible("cancha", norte, [
        Recurso("mitad-a", "cancha", norte), Recurso("mitad-b", "cancha", norte),
    ])
    complejo = Grupo("complejo", [cancha] + [Recurso(e, "equipo", norte)
                                            for e in ("balon", "red", "chalecos")])
    return [Grupo("universidad", [
        Grupo("campus-norte", [biblioteca, complejo]),
        Grupo("campus-sur", [Recurso("cancha-sur", "cancha", "SUR")])
    ])]


class EntornoSimulado(ReservaU):
    def avanzar(self, minutos):
        with self.lock:
            self.reloj.avanzar(minutos)
            self.vencer_ofertas()
            return {"ahora": self.reloj.ahora().isoformat()}

    def proveedor(self, sede, disponible):
        with self.lock:
            self.avisos.proveedores[sede.upper()].disponible = disponible
            return {"sede": sede, "disponible": disponible}

    def procesar(self):
        with self.lock:
            self.avisos.procesar()
            with self.lock_pagos:
                self.pagos.procesar()
            return self.estado()

    def estado(self):
        with self.lock, self.lock_pagos:
            return dict(lecturas=self.repo.lecturas_disponibilidad, cargos=len(self.pagos.pasarela.cargos),
                        garantias={k: g.estado for k, g in self.pagos.garantias.items()},
                        pendientes=len(self.avisos.pendientes), muertos=deepcopy(self.avisos.muertos),
                        entregados=deepcopy(self.avisos.entregados), pagos_pendientes=len(self.pagos.pendientes))


def crear_servicio(backend="memoria", archivo=":memory:", reloj=None):
    """archivo es la ruta SQLite o, con backend postgres, la URL de conexión."""
    if backend == "memoria":
        repositorio = RepositorioMemoria()
    elif backend == "sqlite":
        repositorio = RepositorioSQLite(archivo)
    elif backend == "postgres":
        # Importación tardía: la simulación y los otros backends no necesitan psycopg.
        from adaptadores.postgres import RepositorioPostgres
        repositorio = RepositorioPostgres(archivo)
    else:
        raise ValueError("Elige memoria, sqlite o postgres.")
    sedes = {"NORTE": FabricaSedeNorte(), "SUR": FabricaSedeSur()}
    horarios = {sede: fabrica.crear_validador_horario() for sede, fabrica in sedes.items()}
    proveedores = {sede: fabrica.crear_notificador() for sede, fabrica in sedes.items()}
    reloj = reloj or RelojSimulado()
    return EntornoSimulado(repositorio, reloj, catalogo(), horarios,
                           cache=CacheDisponibilidad(reloj),
                           avisos=ColaNotificaciones(proveedores),
                           pagos=Pagos(PasarelaSimulada()))

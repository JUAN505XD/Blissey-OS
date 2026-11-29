"""Sincronización, semáforos, mutexes y detección de interbloqueos de Blissey OS (Prototipo 3: RS1, RS2)."""

from __future__ import annotations

from typing import Optional

from .errores import lanzar_error_sincronizacion, lanzar_error_ya_existe

_semaforos: dict[str, dict] = {}
_mutexes: dict[str, dict] = {}
_interbloqueos_detectados: int = 0
_interbloqueos_resueltos: int = 0
_historial_interbloqueos: list[dict] = []


def _reiniciar_modulo() -> None:
    """Reinicia todos los semáforos, mutexes y contadores de interbloqueo."""
    global _semaforos, _mutexes, _interbloqueos_detectados
    global _interbloqueos_resueltos, _historial_interbloqueos

    _semaforos = {}
    _mutexes = {}
    _interbloqueos_detectados = 0
    _interbloqueos_resueltos = 0
    _historial_interbloqueos = []


def crear_semaforo(nombre: str, valor_inicial: int = 1) -> None:
    """Crea un semáforo contador con nombre único y valor inicial >= 0."""
    if not nombre:
        lanzar_error_sincronizacion("<sin_nombre>", "El nombre del semáforo no puede estar vacío.")
    if nombre in _semaforos:
        lanzar_error_ya_existe("semáforo", nombre, modulo="sincronizacion")
    valor = int(valor_inicial)
    if valor < 0:
        lanzar_error_sincronizacion(nombre, "El valor inicial del semáforo no puede ser negativo.")

    _semaforos[nombre] = {
        "valor": valor,
        "cola_espera": [],
        "poseedores": [],
    }


def wait_semaforo(nombre: str, pid: int) -> bool:
    """Operación P (wait): adquiere el semáforo o bloquea el proceso si el contador es 0."""
    from . import procesos

    if nombre not in _semaforos:
        lanzar_error_sincronizacion(nombre, "El semáforo no existe.", pid=pid)

    procesos._obtener_pcb(pid)
    sem = _semaforos[nombre]

    if sem["valor"] > 0:
        sem["valor"] -= 1
        sem["poseedores"].append(pid)
        return True

    if pid not in sem["cola_espera"]:
        sem["cola_espera"].append(pid)
    procesos.bloquear_proceso(pid, ticks_bloqueo=0, motivo=f"SEM:{nombre}")
    return False


def signal_semaforo(nombre: str, pid: Optional[int] = None) -> Optional[int]:
    """Operación V (signal): libera el semáforo y despierta al siguiente proceso en espera si existe."""
    from . import procesos

    if nombre not in _semaforos:
        lanzar_error_sincronizacion(nombre, "El semáforo no existe.", pid=pid)

    sem = _semaforos[nombre]
    if pid is not None and pid in sem["poseedores"]:
        sem["poseedores"].remove(pid)

    while sem["cola_espera"]:
        siguiente_pid = sem["cola_espera"].pop(0)
        pcb = procesos._procesos.get(siguiente_pid)
        if pcb is not None and pcb["estado"] != "TERMINADO":
            sem["poseedores"].append(siguiente_pid)
            procesos.despertar_proceso(siguiente_pid)
            return siguiente_pid

    sem["valor"] += 1
    return None


def crear_mutex(nombre: str) -> None:
    """Crea un mutex binario con control estricto de propiedad."""
    if not nombre:
        lanzar_error_sincronizacion("<sin_nombre>", "El nombre del mutex no puede estar vacío.")
    if nombre in _mutexes:
        lanzar_error_ya_existe("mutex", nombre, modulo="sincronizacion")

    _mutexes[nombre] = {
        "propietario": None,
        "cola_espera": [],
    }


def bloquear_mutex(nombre: str, pid: int) -> bool:
    """Adquiere el mutex si está libre o bloquea al proceso solicitante."""
    from . import procesos

    if nombre not in _mutexes:
        lanzar_error_sincronizacion(nombre, "El mutex no existe.", pid=pid)

    procesos._obtener_pcb(pid)
    mtx = _mutexes[nombre]

    if mtx["propietario"] == pid:
        lanzar_error_sincronizacion(
            nombre, f"El proceso PID {pid} ya posee este mutex (bloqueo duplicado).", pid=pid
        )

    if mtx["propietario"] is None:
        mtx["propietario"] = pid
        return True

    if pid not in mtx["cola_espera"]:
        mtx["cola_espera"].append(pid)
    procesos.bloquear_proceso(pid, ticks_bloqueo=0, motivo=f"MTX:{nombre}")
    return False


def liberar_mutex(nombre: str, pid: int) -> Optional[int]:
    """Libera el mutex verificando que el proceso invocador sea su propietario actual (RS1)."""
    from . import procesos

    if nombre not in _mutexes:
        lanzar_error_sincronizacion(nombre, "El mutex no existe.", pid=pid)

    mtx = _mutexes[nombre]
    if mtx["propietario"] is None:
        lanzar_error_sincronizacion(nombre, "El mutex ya se encuentra desbloqueado.", pid=pid)

    if mtx["propietario"] != pid:
        lanzar_error_sincronizacion(
            nombre,
            f"Violación de propiedad: pertenece al PID {mtx['propietario']}, no al PID {pid}.",
            pid=pid,
        )

    mtx["propietario"] = None
    while mtx["cola_espera"]:
        siguiente_pid = mtx["cola_espera"].pop(0)
        pcb = procesos._procesos.get(siguiente_pid)
        if pcb is not None and pcb["estado"] != "TERMINADO":
            mtx["propietario"] = siguiente_pid
            procesos.despertar_proceso(siguiente_pid)
            return siguiente_pid

    return None


adquirir_mutex = bloquear_mutex
soltar_mutex = liberar_mutex


def _liberar_recursos_pid(pid: int) -> None:
    """Libera todos los semáforos y mutexes retenidos o esperados por un proceso terminado."""
    for nombre, sem in list(_semaforos.items()):
        while pid in sem["cola_espera"]:
            sem["cola_espera"].remove(pid)
        while pid in sem["poseedores"]:
            signal_semaforo(nombre, pid=pid)

    for nombre, mtx in list(_mutexes.items()):
        while pid in mtx["cola_espera"]:
            mtx["cola_espera"].remove(pid)
        if mtx["propietario"] == pid:
            liberar_mutex(nombre, pid=pid)


def _construir_grafo_espera() -> dict[int, set[int]]:
    """Construye el grafo dirigido de espera (pid_bloqueado -> set[pid_poseedor])."""
    grafo: dict[int, set[int]] = {}

    for sem in _semaforos.values():
        for esperando in sem["cola_espera"]:
            for poseedor in sem["poseedores"]:
                if esperando != poseedor:
                    grafo.setdefault(esperando, set()).add(poseedor)

    for mtx in _mutexes.values():
        prop = mtx["propietario"]
        if prop is not None:
            for esperando in mtx["cola_espera"]:
                if esperando != prop:
                    grafo.setdefault(esperando, set()).add(prop)

    return grafo


def detectar_interbloqueo() -> list[list[int]]:
    """Detecta y devuelve todos los ciclos activos en el grafo de espera (RS2)."""
    global _interbloqueos_detectados

    grafo = _construir_grafo_espera()
    visitados: set[int] = set()
    ciclos_encontrados: list[list[int]] = []

    def dfs(nodo: int, camino: list[int]) -> None:
        visitados.add(nodo)
        camino.append(nodo)
        for vecino in sorted(grafo.get(nodo, set())):
            if vecino in camino:
                ciclo = camino[camino.index(vecino) :]
                if ciclo not in ciclos_encontrados:
                    ciclos_encontrados.append(ciclo)
            elif vecino not in visitados:
                dfs(vecino, camino)
        camino.pop()

    for nodo in sorted(grafo.keys()):
        if nodo not in visitados:
            dfs(nodo, [])

    if ciclos_encontrados:
        _interbloqueos_detectados += len(ciclos_encontrados)

    return ciclos_encontrados


def resolver_interbloqueo() -> list[int]:
    """Resuelve los interbloqueos activos abortando la víctima de menor prioridad en cada ciclo (RS2)."""
    global _interbloqueos_resueltos
    from . import procesos

    victimas_abortadas: list[int] = []

    while True:
        grafo = _construir_grafo_espera()
        visitados: set[int] = set()
        ciclo_actual: Optional[list[int]] = None

        def dfs_unico(nodo: int, camino: list[int]) -> Optional[list[int]]:
            visitados.add(nodo)
            camino.append(nodo)
            for vecino in sorted(grafo.get(nodo, set())):
                if vecino in camino:
                    return camino[camino.index(vecino) :]
                if vecino not in visitados:
                    res = dfs_unico(vecino, camino)
                    if res is not None:
                        return res
            camino.pop()
            return None

        for nodo in sorted(grafo.keys()):
            if nodo not in visitados:
                ciclo_actual = dfs_unico(nodo, [])
                if ciclo_actual is not None:
                    break

        if ciclo_actual is None:
            break

        victima = min(
            ciclo_actual,
            key=lambda p: (
                procesos._procesos[p]["prioridad"] if p in procesos._procesos else 0,
                -p,
            ),
        )
        _historial_interbloqueos.append(
            {
                "ciclo": list(ciclo_actual),
                "victima_abortada": victima,
            }
        )
        _interbloqueos_resueltos += 1
        victimas_abortadas.append(victima)
        procesos.terminar_proceso(victima)

    return victimas_abortadas


def estado_sincronizacion() -> dict:
    """Devuelve una instantánea del estado actual de semáforos y mutexes."""
    return {
        "semaforos": {
            nombre: {
                "valor": info["valor"],
                "cola_espera": list(info["cola_espera"]),
                "poseedores": list(info["poseedores"]),
            }
            for nombre, info in _semaforos.items()
        },
        "mutexes": {
            nombre: {
                "propietario": info["propietario"],
                "cola_espera": list(info["cola_espera"]),
            }
            for nombre, info in _mutexes.items()
        },
    }


def metricas_sincronizacion() -> dict:
    """Devuelve estadísticas acumuladas de detección y recuperación de interbloqueos."""
    return {
        "total_semaforos": len(_semaforos),
        "total_mutexes": len(_mutexes),
        "interbloqueos_detectados": _interbloqueos_detectados,
        "interbloqueos_resueltos": _interbloqueos_resueltos,
        "historial_interbloqueos": list(_historial_interbloqueos),
    }
"""Núcleo y reloj discreto de Blissey OS (Orquestador modular)."""

from __future__ import annotations

import json
from pathlib import Path

from . import archivos, consola, disco, errores, memoria, procesos, sincronizacion
from .errores import ErrorYaExiste, lanzar_error_no_existe, lanzar_error_sistema

_CONFIG_DEFECTO = {
    "num_cpus": 1,
    "marcos_fisicos": 16,
    "tam_pagina": 256,
    "bloques_disco": 200,
    "tam_bloque": 512,
    "cache_bloques": 8,
}

_reloj: int = 0
_config_actual: dict = dict(_CONFIG_DEFECTO)
_catalogo_escenario: dict[str, dict] = {}
_llegadas_programadas: dict[int, list[dict]] = {}
_sistema_iniciado: bool = False
_ultimo_resumen_metricas: dict = {}


def iniciar_sistema(config: dict) -> None:
    """Inicializa o reinicia por completo todos los módulos del sistema."""
    global _reloj, _config_actual, _catalogo_escenario, _llegadas_programadas
    global _sistema_iniciado, _ultimo_resumen_metricas

    cfg = dict(_CONFIG_DEFECTO)
    if config:
        cfg.update(config)

    _reloj = 0
    _config_actual = cfg
    _catalogo_escenario = {}
    _llegadas_programadas = {}
    _sistema_iniciado = True
    _ultimo_resumen_metricas = {}

    errores.limpiar_historial_errores()
    procesos._reiniciar_modulo(num_cpus=int(cfg["num_cpus"]))
    memoria._reiniciar_modulo(
        marcos_fisicos=int(cfg["marcos_fisicos"]),
        tam_pagina=int(cfg["tam_pagina"]),
    )
    disco._reiniciar_modulo(
        bloques_disco=int(cfg["bloques_disco"]),
        tam_bloque=int(cfg["tam_bloque"]),
        cache_bloques=int(cfg["cache_bloques"]),
    )
    archivos._reiniciar_modulo(
        bloques_disco=int(cfg["bloques_disco"]),
        tam_bloque=int(cfg["tam_bloque"]),
    )
    sincronizacion._reiniciar_modulo()
    consola._reiniciar_modulo()


def _procesar_llegadas_hasta(tick_objetivo: int) -> None:
    """Admite los procesos programados cuya llegada sea <= tick_objetivo."""
    tickets_pendientes = [t for t in sorted(_llegadas_programadas.keys()) if t <= tick_objetivo]
    for t in tickets_pendientes:
        eventos = _llegadas_programadas.pop(t)
        for ev in eventos:
            nombre_prog = ev["programa"]
            usuario = ev.get("usuario", "admin")
            ejecutar_desde_catalogo(nombre_prog, usuario=usuario)


def ejecutar_desde_catalogo(nombre_programa: str, usuario: str = "admin") -> int:
    """Admite un nuevo proceso tomando su definición del catálogo del escenario."""
    if nombre_programa not in _catalogo_escenario:
        lanzar_error_no_existe("programa en el catálogo", nombre_programa, modulo="kernel")

    spec = _catalogo_escenario[nombre_programa]
    memoria_bytes = int(spec.get("memoria_bytes", spec.get("memoria bytes", 4096)))
    cuota_marcos = int(spec.get("cuota_marcos", spec.get("cuota marcos", 4)))
    prioridad = int(spec.get("prioridad", 0))
    programa = spec.get("programa", [])

    return procesos.crear_proceso(
        nombre=nombre_programa,
        usuario=usuario,
        programa=programa,
        memoria_bytes=memoria_bytes,
        cuota_marcos=cuota_marcos,
        prioridad=prioridad,
    )


def cargar_escenario(ruta_json: str) -> None:
    """Carga un escenario desde JSON, inicia el sistema y programa las llegadas."""
    global _catalogo_escenario, _llegadas_programadas

    ruta = Path(ruta_json)
    if not ruta.exists():
        lanzar_error_no_existe("archivo de escenario", ruta_json, modulo="kernel")

    with ruta.open("r", encoding="utf-8") as archivo:
        datos = json.load(archivo)

    iniciar_sistema(datos.get("config", {}))

    usuarios = datos.get("usuarios", [])
    if usuarios:
        try:
            archivos.fs_mkdir("/home", "admin")
        except ErrorYaExiste:
            pass

    for usuario in usuarios:
        if usuario != "admin":
            try:
                archivos.crear_usuario(usuario)
            except ErrorYaExiste:
                pass
            home_usuario = f"/home/{usuario}"
            try:
                archivos.fs_mkdir(home_usuario, "admin")
                nodo_home, _, _ = archivos._buscar_nodo(home_usuario, seguir_ultimo_enlace=False)
                nodo_home["propietario"] = usuario
                nodo_home["grupo"] = archivos._usuarios[usuario]
            except ErrorYaExiste:
                pass
            consola._registrar_directorio_usuario(usuario)

    for nombre_sem, valor in datos.get("semaforos", {}).items():
        sincronizacion.crear_semaforo(nombre_sem, int(valor))

    _catalogo_escenario = dict(datos.get("catalogo", {}))
    _llegadas_programadas = {}
    for llegada in datos.get("llegadas", []):
        t = int(llegada["tick"])
        _llegadas_programadas.setdefault(t, []).append(dict(llegada))

    _procesar_llegadas_hasta(0)


def tick() -> None:
    """Ejecuta el ciclo determinista de 7 pasos delegando cada fase a su módulo."""
    global _reloj, _ultimo_resumen_metricas

    if not _sistema_iniciado:
        iniciar_sistema({})

    # Paso 1. Reloj
    _reloj += 1
    procesos._sincronizar_reloj(_reloj)
    disco._sincronizar_reloj(_reloj)

    # Paso 2. Llegadas
    _procesar_llegadas_hasta(_reloj)

    # Paso 3. E/S terminada
    disco.avanzar_tick_disco(_reloj)
    procesos.procesar_interrupciones_bloqueo()

    # Paso 4. Planificador
    procesos.planificar_cpus(_reloj)

    # Paso 5. Ejecución
    procesos.ejecutar_instrucciones_cpus(_reloj)

    # Paso 6. Vigilancia (Deadlocks RS2 + Hiperpaginación RM2 + Envejecimiento RP2)
    if sincronizacion.detectar_interbloqueo():
        sincronizacion.resolver_interbloqueo()
    memoria.reaccionar_hiperpaginacion()
    procesos.aplicar_vigilancia()

    # Paso 7. Métricas
    _ultimo_resumen_metricas = procesos.metricas_planificacion()


def ejecutar_ticks(n: int) -> None:
    """Ejecuta n ciclos consecutivos de tick()."""
    if n < 0:
        lanzar_error_sistema(
            "La cantidad de ticks a ejecutar no puede ser negativa.", modulo="kernel"
        )
    for _ in range(n):
        tick()


def reloj_actual() -> int:
    """Devuelve el valor actual del reloj discreto."""
    return _reloj


def resumen_sistema() -> dict:
    """Consolida los datos instantáneos de procesos, memoria y archivos."""
    estado_mem = memoria.estado_memoria()
    estado_fs = archivos.fs_estado_disco()
    return {
        "reloj": _reloj,
        "procesos_activos": procesos._contar_activos(),
        "marcos_libres": estado_mem["marcos_libres"],
        "bloques_libres": estado_fs["bloques_libres"],
    }


def apagar_sistema() -> dict:
    """Genera el resumen final de ejecución y detiene la simulación activa."""
    global _sistema_iniciado
    resumen = resumen_sistema()
    resumen["metricas_planificacion"] = procesos.metricas_planificacion()
    resumen["metricas_memoria"] = memoria.metricas_memoria()
    resumen["metricas_disco"] = disco.metricas_disco()
    resumen["resumen_errores"] = errores.resumen_errores()
    _sistema_iniciado = False
    return resumen
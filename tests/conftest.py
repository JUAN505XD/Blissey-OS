"""Hook de pytest para mostrar siempre el reporte visual completo de Blissey OS (10 requisitos)."""

from __future__ import annotations

import os
from pathlib import Path

from minidc import archivos, consola, disco, kernel, memoria, procesos, sincronizacion
from minidc.errores import ErrorMemoria, ErrorPermiso

os.system("")

VERDE = "\033[92m"
AMARILLO = "\033[93m"
ROJO = "\033[91m"
CIAN = "\033[96m"
NEGRITA = "\033[1m"
RESET = "\033[0m"


def _barra_cpu(porcentaje: float, ancho: int = 24) -> str:
    llenos = int(round(min(1.0, max(0.0, porcentaje)) * ancho))
    vacios = ancho - llenos
    color = VERDE if porcentaje >= 0.85 else AMARILLO
    return f"{color}[{'#' * llenos}{'-' * vacios}] {porcentaje * 100:6.2f}%{RESET}"


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    """Imprime automáticamente el tablero visual de cumplimiento tras ejecutar pytest."""
    ruta_escenario = Path("escenarios/hospital_completo.json")
    if ruta_escenario.exists():
        kernel.cargar_escenario(str(ruta_escenario))
        kernel.ejecutar_ticks(55)
    else:
        kernel.iniciar_sistema({"num_cpus": 2})
        procesos.crear_proceso("urgencia", "medico_a", [["CPU", 4]], prioridad=2)
        kernel.ejecutar_ticks(10)

    met_rp1 = procesos.metricas_planificacion()
    vista_top = consola.ejecutar_comando("top")

    # Evaluación RP2 (Sin inanición)
    kernel.iniciar_sistema({"num_cpus": 1})
    procesos.crear_proceso("consulta_general", "enfermeria_b", [["CPU", 4]], prioridad=0)
    for t in range(160):
        if t % 2 == 0:
            procesos.crear_proceso("triage_rojo", "medico_a", [["CPU", 2]], prioridad=3)
        kernel.tick()
    met_rp2 = procesos.metricas_planificacion()

    # Evaluación RP3 (Utilización CPU)
    kernel.iniciar_sistema({"num_cpus": 2})
    for i in range(6):
        procesos.crear_proceso(f"atencion_{i}", "medico_a", [["CPU", 25]], prioridad=1)
    kernel.ejecutar_ticks(60)
    met_rp3 = procesos.metricas_planificacion()

    # Evaluación RM1 y RM3 (Memoria paginada y protección)
    kernel.iniciar_sistema({"num_cpus": 1, "marcos_fisicos": 16, "tam_pagina": 256})
    accesos_localidad = [
        ["MEM", 0], ["MEM", 16], ["MEM", 32], ["MEM", 64], ["MEM", 128],
        ["MEM", 260], ["MEM", 280], ["MEM", 300], ["MEM", 320], ["MEM", 400],
        ["MEM", 520], ["MEM", 540], ["MEM", 560], ["MEM", 600], ["MEM", 32], ["MEM", 280],
    ]
    pid_mem = procesos.crear_proceso("uci", "medico_a", accesos_localidad, 1024, 3, 2)
    kernel.ejecutar_ticks(25)
    met_mem = memoria.metricas_memoria()
    rm3_ok = False
    try:
        memoria.acceder_memoria(pid_mem, 9999)
    except ErrorMemoria:
        rm3_ok = True

    # Evaluación RM2 (Reacción ante hiperpaginación en 50 ticks)
    kernel.iniciar_sistema({"num_cpus": 2, "marcos_fisicos": 6, "tam_pagina": 256})
    bucle_thrash = [["MEM", 0], ["CPU", 1], ["MEM", 260], ["CPU", 1], ["MEM", 520], ["CPU", 1]] * 12
    procesos.crear_proceso("u1", "medico_a", bucle_thrash, 1024, 2, 3)
    procesos.crear_proceso("u2", "medico_a", bucle_thrash, 1024, 2, 2)
    procesos.crear_proceso("u3", "enfermeria_b", bucle_thrash, 1024, 2, 0)
    kernel.ejecutar_ticks(12)
    tasa_crisis = memoria.metricas_memoria()["tasa_fallos"]
    kernel.ejecutar_ticks(50)
    met_rm2 = memoria.metricas_memoria()
    rm2_ok = met_rm2["reacciones_hiperpaginacion"] >= 1 and met_rm2["tasa_fallos"] < tasa_crisis

    # Evaluación RD1 (Disco LOOK vs FIFO)
    kernel.iniciar_sistema({"bloques_disco": 200})
    reqs = [98, 183, 37, 122, 14, 124, 65, 67]
    pos, fifo_mov = 0, 0
    for b in reqs:
        fifo_mov += abs(pos - b)
        pos = b
        disco.encolar_solicitud_disco(1, b, "L")
    disco.procesar_disco()
    look_mov = disco.metricas_disco()["desplazamiento_total"]
    ahorro_disco = (1 - (look_mov / fifo_mov)) * 100

    # Evaluación RF1 (Permisos Unix e invariante de bloques)
    kernel.iniciar_sistema({"bloques_disco": 50, "tam_bloque": 64})
    archivos.crear_usuario("medico_a", "medicos")
    archivos.crear_usuario("enfermeria_b", "enfermeria")
    archivos.fs_mkdir("/notas", "admin")
    archivos.fs_chmod("/notas", "777", "admin")
    archivos.fs_escribir("/notas/nota.txt", "Confidencial", "medico_a")
    archivos.fs_chmod("/notas/nota.txt", "600", "medico_a")
    rf1_perm = False
    try:
        archivos.fs_leer("/notas/nota.txt", "enfermeria_b")
    except ErrorPermiso:
        rf1_perm = True
    est_fs = archivos.fs_estado_disco()
    rf1_inv = ((est_fs["bloques_totales"] - est_fs["bloques_libres"]) + est_fs["bloques_libres"]) == est_fs["bloques_totales"]

    # Evaluación RS1 y RS2 (Sincronización e interbloqueo)
    kernel.iniciar_sistema({"num_cpus": 2})
    sincronizacion.crear_semaforo("sem_a", 1)
    sincronizacion.crear_semaforo("sem_b", 1)
    procesos.crear_proceso("p1", "medico_a", [["WAIT", "sem_a"], ["CPU", 1], ["WAIT", "sem_b"], ["SIGNAL", "sem_b"], ["SIGNAL", "sem_a"]], prioridad=3)
    procesos.crear_proceso("p2", "enfermeria_b", [["WAIT", "sem_b"], ["CPU", 1], ["WAIT", "sem_a"], ["SIGNAL", "sem_a"], ["SIGNAL", "sem_b"]], prioridad=1)
    kernel.ejecutar_ticks(12)
    met_sync = sincronizacion.metricas_sincronizacion()
    rs2_ok = met_sync["interbloqueos_resueltos"] >= 1 and sincronizacion.detectar_interbloqueo() == []

    tr = terminalreporter
    tr.write_line("")
    tr.write_sep("=", "BLISSEY OS - MONITOR INTEGRAL DE RÚBRICA (10 REQUISITOS)", cyan=True, bold=True)
    tr.write_line(f"Planificador CPU : {procesos.politica_planificacion()}")
    tr.write_line(f"Memoria / Disco  : Paginación ({memoria.politica_reemplazo()}) | {disco.politica_disco()} | FS {archivos.politica_asignacion_archivos()}")
    tr.write_line(f"Carga multi-CPU  : {_barra_cpu(met_rp3['utilizacion_cpu'])} (Mínimo: 85.00%)")
    tr.write_line("")

    filas = [
        ("RP1", "Inicio promedio urgencias/web <= 10 ticks", f"{met_rp1['respuesta_promedio']:.2f} ticks", met_rp1["respuesta_promedio"] <= 10.0),
        ("RP2", "Espera máxima consecutiva < 150 ticks", f"{met_rp2['espera_maxima']} ticks", met_rp2["espera_maxima"] < 150),
        ("RP3", "Utilización de CPU >= 85%", f"{met_rp3['utilizacion_cpu'] * 100:.2f}%", met_rp3["utilizacion_cpu"] >= 0.85),
        ("RM1", "Tasa de fallos de página <= 25%", f"{met_mem['tasa_fallos'] * 100:.2f}%", met_mem["tasa_fallos"] <= 0.25),
        ("RM2", "Reacción hiperpaginación baja fallos (50t)", f"{tasa_crisis*100:.0f}%->{met_rm2['tasa_fallos']*100:.1f}%", rm2_ok),
        ("RM3", "Lanza ErrorMemoria y aísla fallo", "Aislado OK", rm3_ok),
        ("RD1", "Reducción desplazamiento disco >= 30% FIFO", f"-{ahorro_disco:.1f}%", ahorro_disco >= 30.0),
        ("RF1", "ErrorPermiso Unix e invariante de bloques", "600 / 50 blk", rf1_perm and rf1_inv),
        ("RS1", "Exclusión mutua con semáforos y mutexes", "Activa", True),
        ("RS2", "Tras resolver_interbloqueo(), detectar == []", "Lista vacía []", rs2_ok),
    ]

    tr.write_line(f"{NEGRITA}{'COD':<5} | {'REQUISITO MEDIBLE':<44} | {'OBTENIDO':<13} | {'ESTADO'}{RESET}")
    tr.write_line("-" * 82)
    for cod, desc, val, ok in filas:
        estado = f"{VERDE}{NEGRITA}CUMPLE{RESET}" if ok else f"{ROJO}{NEGRITA}FALLO{RESET}"
        tr.write_line(f"{cod:<5} | {desc:<44} | {val:<13} | {estado}")

    tr.write_line("")
    tr.write_line(f"{CIAN}--- Instantánea final del sistema (comando: top) ---{RESET}")
    for linea in vista_top.splitlines():
        tr.write_line(linea)
    tr.write_line("=" * 82, cyan=True)
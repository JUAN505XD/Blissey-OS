"""Pruebas unitarias, de sincronización (RS1, RS2) e integración total para Blissey OS - Prototipo 3."""

from pathlib import Path

import pytest

from minidc import consola, kernel, procesos, sincronizacion
from minidc.errores import ErrorNoExiste, ErrorSincronizacion


def test_rs1_exclusion_mutua_semaforos_y_propiedad_mutex():
    """RS1: Semáforos garantizan exclusión mutua y mutex valida propiedad estricta al liberar."""
    kernel.iniciar_sistema({"num_cpus": 1})
    sincronizacion.crear_semaforo("historia_clinica", valor_inicial=1)
    sincronizacion.crear_mutex("recetario_controlado")

    p1 = procesos.crear_proceso("medico_1", "medico_a", [["CPU", 5]], prioridad=2)
    p2 = procesos.crear_proceso("medico_2", "medico_a", [["CPU", 5]], prioridad=2)

    assert sincronizacion.wait_semaforo("historia_clinica", p1) is True
    assert sincronizacion.wait_semaforo("historia_clinica", p2) is False
    assert procesos.estado_proceso(p2) == "BLOQUEADO"

    despertado = sincronizacion.signal_semaforo("historia_clinica", p1)
    assert despertado == p2
    assert procesos.estado_proceso(p2) == "LISTO"

    assert sincronizacion.bloquear_mutex("recetario_controlado", p1) is True
    with pytest.raises(ErrorSincronizacion):
        sincronizacion.liberar_mutex("recetario_controlado", p2)

    sincronizacion.liberar_mutex("recetario_controlado", p1)
    assert sincronizacion.estado_sincronizacion()["mutexes"]["recetario_controlado"]["propietario"] is None
    print("\n[RS1] Exclusión mutua con semáforos y control de propiedad de mutex verificados.")


def test_rs2_deteccion_y_recuperacion_automatica_interbloqueo():
    """RS2: El kernel detecta ciclos de espera (deadlock), aborta una víctima y recupera el sistema."""
    kernel.iniciar_sistema({"num_cpus": 2})
    sincronizacion.crear_semaforo("quirofano_a", valor_inicial=1)
    sincronizacion.crear_semaforo("banco_sangre_b", valor_inicial=1)

    p1 = procesos.crear_proceso(
        nombre="cirugia_urgente",
        usuario="medico_a",
        programa=[
            ["WAIT", "quirofano_a"],
            ["CPU", 1],
            ["WAIT", "banco_sangre_b"],
            ["CPU", 2],
            ["SIGNAL", "banco_sangre_b"],
            ["SIGNAL", "quirofano_a"],
        ],
        prioridad=3,
    )
    p2 = procesos.crear_proceso(
        nombre="transfusion_rutina",
        usuario="enfermeria_b",
        programa=[
            ["WAIT", "banco_sangre_b"],
            ["CPU", 1],
            ["WAIT", "quirofano_a"],
            ["CPU", 2],
            ["SIGNAL", "quirofano_a"],
            ["SIGNAL", "banco_sangre_b"],
        ],
        prioridad=1,
    )

    kernel.ejecutar_ticks(12)

    met_sync = sincronizacion.metricas_sincronizacion()
    print(
        f"\n[RS2] Interbloqueos detectados: {met_sync['interbloqueos_detectados']} | "
        f"Resueltos: {met_sync['interbloqueos_resueltos']} | "
        f"Historial: {met_sync['historial_interbloqueos']}"
    )

    assert met_sync["interbloqueos_detectados"] >= 1
    assert met_sync["interbloqueos_resueltos"] >= 1
    assert procesos.estado_proceso(p1) == "TERMINADO"
    assert procesos.estado_proceso(p2) == "TERMINADO"
    assert sincronizacion.estado_sincronizacion()["semaforos"]["quirofano_a"]["valor"] == 1
    assert sincronizacion.estado_sincronizacion()["semaforos"]["banco_sangre_b"]["valor"] == 1


def test_integracion_total_escenario_hospitalario_prototipo3():
    """Valida el ciclo completo de 7 pasos integrando CPU, memoria, disco, archivos y semáforos."""
    ruta = Path("escenarios/hospital_completo.json")
    assert ruta.exists(), "Debe existir escenarios/hospital_completo.json"

    kernel.cargar_escenario(str(ruta))
    kernel.ejecutar_ticks(60)

    resumen = kernel.apagar_sistema()
    met_plan = resumen["metricas_planificacion"]
    met_mem = resumen["metricas_memoria"]
    met_disco = resumen["metricas_disco"]

    print(
        f"\n[Integración P3] Reloj: {resumen['reloj']} | Terminados: {met_plan['procesos_terminados']}/4 | "
        f"Resp. prom: {met_plan['respuesta_promedio']}t | Fallos pág: {met_mem['tasa_fallos']*100:.1f}% | "
        f"Desp. disco: {met_disco['desplazamiento_total']}"
    )

    assert resumen["procesos_activos"] == 0
    assert met_plan["procesos_terminados"] == 4
    assert met_plan["respuesta_promedio"] <= 10.0
    assert met_mem["accesos"] >= 3
    assert met_disco["solicitudes_atendidas"] >= 2
    assert resumen["marcos_libres"] == 16
    assert resumen["bloques_libres"] == 200


def test_consola_ipc_metricas_y_validacion_usuarios():
    """Verifica comandos ipc, metricas, users, useradd y rechazo de sesiones inexistentes."""
    salida_load = consola.ejecutar_comando("load escenarios/hospital_completo.json", usuario="admin")
    assert "Escenario cargado" in salida_load

    consola.ejecutar_comando("tick 5", usuario="admin")
    salida_ipc = consola.ejecutar_comando("ipc", usuario="admin")
    salida_met = consola.ejecutar_comando("metricas", usuario="admin")
    salida_users = consola.ejecutar_comando("users", usuario="admin")

    assert "historia_clinica" in salida_ipc
    assert "Deadlocks resueltos:" in salida_met
    assert "medico_a" in salida_users

    # Rechazo de usuario no registrado tanto en cambiar_usuario como en ejecutar_comando
    with pytest.raises(ErrorNoExiste):
        consola.cambiar_usuario("intruso")
    assert consola.ejecutar_comando("pwd", usuario="intruso").startswith("Error:")

    # Creación y cambio válido a un nuevo usuario
    creado = consola.ejecutar_comando("useradd laboratorio lab", usuario="admin")
    assert "Usuario 'laboratorio' creado" in creado
    assert consola.cambiar_usuario("laboratorio") == "laboratorio"
    assert consola.directorio_actual("laboratorio") == "/home/laboratorio"
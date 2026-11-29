"""Pruebas específicas de RM2 (reacción a hiperpaginación) y RS2 (resolver_interbloqueo)."""

from minidc import kernel, memoria, procesos, sincronizacion


def test_rm2_reaccion_hiperpaginacion_reduce_tasa_fallos_en_50_ticks():
    """RM2: Al detectarse hiperpaginación, el sistema reacciona y baja la tasa de fallos en 50 ticks."""
    kernel.iniciar_sistema({"num_cpus": 2, "marcos_fisicos": 6, "tam_pagina": 256})

    bucle_trabajo = [["MEM", 0], ["CPU", 1], ["MEM", 260], ["CPU", 1], ["MEM", 520], ["CPU", 1]] * 12
    procesos.crear_proceso("urgencia_1", "medico_a", bucle_trabajo, memoria_bytes=1024, cuota_marcos=2, prioridad=3)
    procesos.crear_proceso("urgencia_2", "medico_a", bucle_trabajo, memoria_bytes=1024, cuota_marcos=2, prioridad=2)
    procesos.crear_proceso("rutina_3", "enfermeria_b", bucle_trabajo, memoria_bytes=1024, cuota_marcos=2, prioridad=0)

    # Fase inicial de contención: provoca hiperpaginación y activa la reacción del kernel
    kernel.ejecutar_ticks(12)
    met_antes = memoria.metricas_memoria()
    assert met_antes["reacciones_hiperpaginacion"] >= 1
    tasa_en_crisis = met_antes["tasa_fallos"]

    # En los 50 ticks siguientes la tasa de fallos debe disminuir significativamente
    kernel.ejecutar_ticks(50)
    met_despues = memoria.metricas_memoria()
    print(
        f"\n[RM2] Tasa en crisis: {tasa_en_crisis * 100:.1f}% -> "
        f"Acumulada tras 50t: {met_despues['tasa_fallos'] * 100:.1f}% | "
        f"Ventana reciente: {met_despues['tasa_fallos_reciente'] * 100:.1f}%"
    )
    assert met_despues["tasa_fallos"] < tasa_en_crisis
    assert met_despues["tasa_fallos"] <= 0.25
    assert met_despues["tasa_fallos_reciente"] <= 0.25


def test_rs2_resolver_interbloqueo_deja_detectar_vacio():
    """RS2: Tras resolver_interbloqueo(), detectar_interbloqueo() devuelve una lista vacía."""
    kernel.iniciar_sistema({"num_cpus": 2})
    sincronizacion.crear_semaforo("recurso_1", valor_inicial=1)
    sincronizacion.crear_semaforo("recurso_2", valor_inicial=1)

    p1 = procesos.crear_proceso("proc_1", "medico_a", [["CPU", 5]], prioridad=3)
    p2 = procesos.crear_proceso("proc_2", "enfermeria_b", [["CPU", 5]], prioridad=1)

    # P1 toma recurso_1, P2 toma recurso_2, luego ambos piden el recurso del otro
    assert sincronizacion.wait_semaforo("recurso_1", p1) is True
    assert sincronizacion.wait_semaforo("recurso_2", p2) is True
    assert sincronizacion.wait_semaforo("recurso_2", p1) is False
    assert sincronizacion.wait_semaforo("recurso_1", p2) is False

    ciclos = sincronizacion.detectar_interbloqueo()
    assert len(ciclos) == 1

    victimas = sincronizacion.resolver_interbloqueo()
    assert victimas == [p2]
    assert sincronizacion.detectar_interbloqueo() == []
    print(f"\n[RS2] Ciclo detectado: {ciclos} -> Víctima resuelta: {victimas} -> Ciclos tras resolver: []")
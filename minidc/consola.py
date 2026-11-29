"""Intérprete de comandos modular para Blissey OS."""

from __future__ import annotations

import shlex

from . import archivos, disco, errores, kernel, memoria, procesos, sincronizacion
from .errores import (
    ErrorSistema,
    lanzar_error_no_existe,
    lanzar_error_permiso,
    lanzar_error_sistema,
)

_directorios_usuario: dict[str, str] = {"admin": "/"}
_historiales_usuario: dict[str, list[str]] = {"admin": []}


def _reiniciar_modulo() -> None:
    """Reinicia directorios independientes por usuario e historiales de comandos."""
    global _directorios_usuario, _historiales_usuario
    _directorios_usuario = {"admin": "/"}
    _historiales_usuario = {"admin": []}


def _registrar_directorio_usuario(usuario: str) -> str:
    """Asigna una ubicación independiente para cada usuario registrado."""
    if usuario not in _directorios_usuario:
        if usuario == "admin":
            _directorios_usuario[usuario] = "/"
        else:
            try:
                archivos._buscar_nodo(f"/home/{usuario}", seguir_ultimo_enlace=True)
                _directorios_usuario[usuario] = f"/home/{usuario}"
            except ErrorSistema:
                _directorios_usuario[usuario] = "/"
    return _directorios_usuario[usuario]


def cambiar_usuario(usuario: str) -> str:
    """Valida que el usuario exista en archivos y prepara su sesión y directorio."""
    archivos.validar_usuario(usuario)
    _registrar_directorio_usuario(usuario)
    return usuario


def directorio_actual(usuario: str = "admin") -> str:
    """Devuelve el directorio de trabajo actual del usuario."""
    return _registrar_directorio_usuario(usuario)


def historial(usuario: str = "admin") -> list:
    """Devuelve una copia del historial de comandos ejecutados por el usuario."""
    return list(_historiales_usuario.setdefault(usuario, []))


def _resolver_ruta(ruta: str, usuario: str) -> str:
    """Convierte una ruta relativa o absoluta en una ruta normalizada absoluta."""
    base = directorio_actual(usuario)
    if ruta.startswith("/"):
        cruda = ruta
    else:
        cruda = f"{base.rstrip('/')}/{ruta}"

    partes: list[str] = []
    for p in cruda.split("/"):
        if not p or p == ".":
            continue
        if p == "..":
            if partes:
                partes.pop()
        else:
            partes.append(p)
    return "/" + "/".join(partes)


def _formatear_ps() -> str:
    """Formatea la tabla de procesos comenzando con la cabecera obligatoria."""
    lineas = ["PID NOMBRE USUARIO ESTADO PRIORIDAD CPU_USADA ESPERA"]
    for p in procesos.listar_procesos():
        lineas.append(
            f"{p['pid']} {p['nombre']} {p['usuario']} {p['estado']} "
            f"{p['prioridad']} {p['cpu_usada']} {p['tiempo_espera']}"
        )
    return "\n".join(lineas)


def _formatear_top() -> str:
    """Construye una instantánea del monitor de urgencias y recursos."""
    res = kernel.resumen_sistema()
    met = procesos.metricas_planificacion()
    encabezado = (
        f"Blissey OS Urgencias | Reloj: {res['reloj']} | "
        f"Activos: {res['procesos_activos']} | "
        f"Terminados: {met['procesos_terminados']} | "
        f"Utilización CPU: {met['utilizacion_cpu'] * 100:.1f}% | "
        f"Marcos libres: {res['marcos_libres']} | "
        f"Bloques libres: {res['bloques_libres']}"
    )
    return f"{encabezado}\n{_formatear_ps()}"


def _formatear_ipc() -> str:
    """Muestra el estado de semáforos, mutexes y detección de interbloqueos."""
    est = sincronizacion.estado_sincronizacion()
    met = sincronizacion.metricas_sincronizacion()
    lineas = [
        f"=== Sincronización IPC (Interbloqueos detectados: {met['interbloqueos_detectados']} | "
        f"Resueltos: {met['interbloqueos_resueltos']}) ==="
    ]
    if not est["semaforos"] and not est["mutexes"]:
        lineas.append("Sin semáforos ni mutexes activos.")
        return "\n".join(lineas)

    for nombre, info in est["semaforos"].items():
        lineas.append(
            f"[Semáforo] {nombre}: valor={info['valor']} | "
            f"poseedores={info['poseedores']} | cola_espera={info['cola_espera']}"
        )
    for nombre, info in est["mutexes"].items():
        lineas.append(
            f"[Mutex]    {nombre}: propietario={info['propietario']} | "
            f"cola_espera={info['cola_espera']}"
        )
    return "\n".join(lineas)


def _formatear_metricas_globales() -> str:
    """Consolida los indicadores de CPU, Memoria, Disco, Archivos y Sincronización."""
    mp = procesos.metricas_planificacion()
    mm = memoria.metricas_memoria()
    md = disco.metricas_disco()
    ms = sincronizacion.metricas_sincronizacion()
    return (
        f"Reloj: {kernel.reloj_actual()} | CPU: {mp['utilizacion_cpu'] * 100:.1f}% "
        f"(resp. prom: {mp['respuesta_promedio']:.2f}t, espera máx: {mp['espera_maxima']}t) | "
        f"Mem fallos: {mm['tasa_fallos'] * 100:.1f}% ({mm['fallos_pagina']}/{mm['accesos']}) | "
        f"Disco desp.: {md['desplazamiento_total']} | "
        f"Deadlocks resueltos: {ms['interbloqueos_resueltos']}"
    )


def _formatear_bitacora_errores() -> str:
    """Consulta directamente la bitácora centralizada en errores.py."""
    eventos = errores.obtener_historial_errores()
    if not eventos:
        return "Sin errores registrados en la bitácora del sistema."
    lineas = [f"=== Bitácora de Fallos ({len(eventos)} eventos) ==="]
    for ev in eventos[-10:]:
        pid_txt = f" | PID {ev['pid']}" if ev["pid"] is not None else ""
        lineas.append(f"#{ev['id']} [{ev['tipo']} - {ev['modulo']}{pid_txt}] {ev['detalle']}")
    return "\n".join(lineas)


def _construir_arbol(ruta: str, usuario: str, prefijo: str = "") -> list[str]:
    """Construye las líneas del comando tree recursivamente."""
    entradas = archivos.fs_listar(ruta, usuario)
    lineas: list[str] = []
    for idx, nombre in enumerate(entradas):
        es_ultimo = idx == len(entradas) - 1
        conector = "└── " if es_ultimo else "├── "
        ruta_hijo = f"{ruta.rstrip('/')}/{nombre}"
        info = archivos.fs_info(ruta_hijo)
        etiqueta = f"{nombre}/" if info["tipo"] == "directorio" else nombre
        lineas.append(f"{prefijo}{conector}{etiqueta}")
        if info["tipo"] == "directorio":
            ext = "    " if es_ultimo else "│   "
            lineas.extend(_construir_arbol(ruta_hijo, usuario, prefijo + ext))
    return lineas


def _manejar_echo(tokens: list[str], usuario: str) -> str:
    """Procesa 'echo texto > archivo' y 'echo texto >> archivo'."""
    if ">>" in tokens:
        idx = tokens.index(">>")
        agregar = True
    elif ">" in tokens:
        idx = tokens.index(">")
        agregar = False
    else:
        return " ".join(tokens[1:])

    if idx + 1 >= len(tokens):
        lanzar_error_sistema("Falta la ruta de archivo destino en redirección echo.", modulo="consola")

    texto = " ".join(tokens[1:idx])
    destino = _resolver_ruta(tokens[idx + 1], usuario)
    escritos = archivos.fs_escribir(destino, texto, usuario, agregar=agregar)
    return f"{escritos} bytes escritos en {destino}."


def ejecutar_comando(linea: str, usuario: str = "admin") -> str:
    """Ejecuta un comando delegando a su módulo y captura ErrorSistema con prefijo Error:."""
    texto = linea.strip()

    try:
        archivos.validar_usuario(usuario)
        _registrar_directorio_usuario(usuario)
        _historiales_usuario.setdefault(usuario, []).append(texto)

        if not texto:
            return ""

        try:
            tokens = shlex.split(texto.replace("\\", "/"))
        except ValueError as exc:
            lanzar_error_sistema(f"Sintaxis de comando inválida: {exc}", modulo="consola")

        cmd = tokens[0].lower()
        args = tokens[1:]

        # --- Comandos de Archivos (delega a archivos.py) ---
        if cmd == "pwd":
            return directorio_actual(usuario)

        if cmd == "cd":
            destino_raw = args[0] if args else ("/" if usuario == "admin" else f"/home/{usuario}")
            ruta_obj = _resolver_ruta(destino_raw, usuario)
            ruta_validada = archivos._validar_acceso_directorio(ruta_obj, usuario)
            _directorios_usuario[usuario] = ruta_validada
            return ruta_validada

        if cmd in ("ls", "dir"):
            detallado = "-l" in args
            rutas_args = [a for a in args if a != "-l"]
            ruta_obj = _resolver_ruta(rutas_args[0], usuario) if rutas_args else directorio_actual(usuario)
            entradas = archivos.fs_listar(ruta_obj, usuario)
            if not detallado:
                return "\n".join(entradas)
            lineas = []
            for nombre in entradas:
                ruta_item = f"{ruta_obj.rstrip('/')}/{nombre}"
                info = archivos.fs_info(ruta_item)
                lineas.append(
                    f"{info['tipo'][0]} {info['modo']} {info['propietario']} "
                    f"{info['grupo']} {info['tamano']} {nombre}"
                )
            return "\n".join(lineas)

        if cmd in ("mkdir", "md"):
            if len(args) != 1:
                lanzar_error_sistema(f"Uso: {cmd} RUTA", modulo="consola")
            archivos.fs_mkdir(_resolver_ruta(args[0], usuario), usuario)
            return f"Directorio creado: {args[0]}"

        if cmd == "touch":
            if len(args) != 1:
                lanzar_error_sistema("Uso: touch ARCHIVO", modulo="consola")
            archivos.fs_escribir(_resolver_ruta(args[0], usuario), "", usuario, agregar=True)
            return f"Archivo actualizado: {args[0]}"

        if cmd in ("cat", "type"):
            if len(args) != 1:
                lanzar_error_sistema(f"Uso: {cmd} ARCHIVO", modulo="consola")
            return archivos.fs_leer(_resolver_ruta(args[0], usuario), usuario)

        if cmd == "echo":
            return _manejar_echo(tokens, usuario)

        if cmd in ("rm", "del"):
            recursivo = any(a in ("-r", "-rf", "-fr") for a in args)
            objetivos = [a for a in args if not a.startswith("-")]
            if len(objetivos) != 1:
                lanzar_error_sistema(f"Uso: {cmd} [-r] RUTA", modulo="consola")
            archivos.fs_eliminar(_resolver_ruta(objetivos[0], usuario), usuario, recursivo=recursivo)
            return f"Eliminado: {objetivos[0]}"

        if cmd == "chmod":
            if len(args) != 2:
                lanzar_error_sistema("Uso: chmod MODO RUTA", modulo="consola")
            archivos.fs_chmod(_resolver_ruta(args[1], usuario), args[0], usuario)
            return f"Permisos de {args[1]} actualizados a {args[0]}."

        if cmd in ("ln", "mklink"):
            if cmd == "ln":
                if len(args) != 3 or args[0] != "-s":
                    lanzar_error_sistema("Uso: ln -s DESTINO ENLACE", modulo="consola")
                destino, ruta_enlace = args[1], _resolver_ruta(args[2], usuario)
            else:
                if len(args) != 2:
                    lanzar_error_sistema("Uso: mklink ENLACE DESTINO", modulo="consola")
                ruta_enlace, destino = _resolver_ruta(args[0], usuario), args[1]
            archivos.fs_enlace_simbolico(destino, ruta_enlace, usuario)
            return f"Enlace creado: {ruta_enlace} -> {destino}"

        if cmd == "tree":
            ruta_obj = _resolver_ruta(args[0], usuario) if args else directorio_actual(usuario)
            cabecera = ruta_obj
            cuerpo = _construir_arbol(ruta_obj, usuario)
            return "\n".join([cabecera] + cuerpo)

        # --- Comandos de Procesos (delega a procesos.py y kernel.py) ---
        if cmd in ("ps", "tasklist"):
            return _formatear_ps()

        if cmd in ("run", "admitir"):
            if len(args) != 1:
                lanzar_error_sistema(f"Uso: {cmd} NOMBRE", modulo="consola")
            pid = kernel.ejecutar_desde_catalogo(args[0], usuario=usuario)
            return f"Proceso '{args[0]}' iniciado con PID {pid}."

        if cmd in ("kill", "taskkill"):
            if len(args) != 1:
                lanzar_error_sistema("Uso: kill PID", modulo="consola")
            try:
                pid = int(args[0])
            except ValueError:
                lanzar_error_sistema(f"PID inválido: {args[0]}", modulo="consola")
            procesos.terminar_proceso(pid)
            return f"Proceso {pid} terminado."

        if cmd == "tick":
            if len(args) == 0:
                n = 1
            elif len(args) == 1:
                try:
                    n = int(args[0])
                except ValueError:
                    lanzar_error_sistema(
                        f"Cantidad de ticks inválida: {args[0]}", modulo="consola"
                    )
            else:
                lanzar_error_sistema("Uso: tick [N]", modulo="consola")
            kernel.ejecutar_ticks(n)
            return f"Reloj avanzado a tick {kernel.reloj_actual()}."

        if cmd == "top":
            return _formatear_top()

        # --- Comandos de Recursos, Sincronización y Errores ---
        if cmd == "free":
            est = memoria.estado_memoria()
            met = memoria.metricas_memoria()
            return (
                f"Marcos totales: {est['marcos_totales']} | "
                f"Libres: {est['marcos_libres']} | "
                f"Frag. interna: {est['fragmentacion_interna_bytes']} B | "
                f"Tasa fallos: {met['tasa_fallos'] * 100:.1f}%"
            )

        if cmd == "df":
            est = archivos.fs_estado_disco()
            met_d = disco.metricas_disco()
            return (
                f"Bloques totales: {est['bloques_totales']} | "
                f"Libres: {est['bloques_libres']} | "
                f"Huecos: {est['huecos_libres']} | "
                f"Política FS: {archivos.politica_asignacion_archivos()} | "
                f"Cabezal disco: {met_d['posicion_cabezal']}"
            )

        if cmd in ("ipc", "sem", "sync"):
            return _formatear_ipc()

        if cmd in ("metricas", "metrics"):
            return _formatear_metricas_globales()

        if cmd in ("errores", "logs"):
            return _formatear_bitacora_errores()

        if cmd in ("load", "cargar"):
            if len(args) != 1:
                lanzar_error_sistema(f"Uso: {cmd} RUTA_JSON", modulo="consola")
            kernel.cargar_escenario(args[0])
            return f"Escenario cargado desde {args[0]}."

        # --- Comandos de Sesión y Usuarios ---
        if cmd == "whoami":
            return usuario

        if cmd in ("users", "usuarios"):
            usuarios_reg = archivos.listar_usuarios()
            return "\n".join(f"{u} (grupo: {g})" for u, g in usuarios_reg.items())

        if cmd in ("useradd", "crear_usuario"):
            if usuario != "admin":
                lanzar_error_permiso(
                    usuario=usuario, recurso="/etc/usuarios", accion="w", modo="600"
                )
            if len(args) not in (1, 2):
                lanzar_error_sistema("Uso: useradd <usuario> [grupo]", modulo="consola")
            nuevo_u = args[0]
            grupo_u = args[1] if len(args) == 2 else "usuarios"
            archivos.crear_usuario(nuevo_u, grupo_u)
            try:
                archivos.fs_mkdir("/home", "admin")
            except ErrorSistema:
                pass
            try:
                archivos.fs_mkdir(f"/home/{nuevo_u}", "admin")
                nodo_h, _, _ = archivos._buscar_nodo(
                    f"/home/{nuevo_u}", seguir_ultimo_enlace=False
                )
                nodo_h["propietario"] = nuevo_u
                nodo_h["grupo"] = grupo_u
            except ErrorSistema:
                pass
            return f"Usuario '{nuevo_u}' creado en grupo '{grupo_u}'."

        if cmd in ("help", "ayuda"):
            return (
                "Procesos : ps, run/admitir <prog>, kill <pid>, tick [N], top\n"
                "Recursos : free, df, ipc, metricas, errores, load <escenario.json>\n"
                "Archivos : pwd, cd, ls [-l], mkdir, touch, cat, echo > / >>, rm [-r], chmod, ln -s, tree\n"
                "Sesión   : whoami, users, useradd <usuario> [grupo], su <usuario>, exit"
            )

        lanzar_error_no_existe("comando", cmd, modulo="consola")

    except ErrorSistema as exc:
        return f"Error: {exc}"
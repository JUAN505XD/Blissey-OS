"""Jerarquía funcional de excepciones, diagnósticos y disparadores de fallos de Blissey OS."""

from __future__ import annotations

from typing import NoReturn

_historial_errores: list[dict] = []


def _registrar_evento(
    tipo: str,
    detalle: str,
    *,
    modulo: str | None = None,
    pid: int | None = None,
    usuario: str | None = None,
) -> None:
    """Registra cada fallo disparado en la bitácora interna del subsistema de errores."""
    _historial_errores.append(
        {
            "id": len(_historial_errores) + 1,
            "tipo": tipo,
            "modulo": modulo or "sistema",
            "pid": pid,
            "usuario": usuario,
            "detalle": detalle,
        }
    )


def obtener_historial_errores() -> list[dict]:
    """Devuelve una copia cronológica de todos los errores disparados en el sistema."""
    return list(_historial_errores)


def limpiar_historial_errores() -> None:
    """Reinicia la bitácora interna de errores."""
    _historial_errores.clear()


def resumen_errores() -> dict:
    """Consolida el conteo de fallos por tipo de excepción."""
    conteo: dict[str, int] = {}
    for ev in _historial_errores:
        tipo = ev["tipo"]
        conteo[tipo] = conteo.get(tipo, 0) + 1
    return {
        "total": len(_historial_errores),
        "por_tipo": conteo,
    }


class ErrorSistema(Exception):
    """Excepción base para todos los errores controlados de Blissey OS."""

    def __init__(
        self,
        mensaje: str = "Error interno del sistema Blissey OS.",
        *,
        modulo: str | None = None,
        pid: int | None = None,
        registrar: bool = True,
    ) -> None:
        self.modulo = modulo
        self.pid = pid
        if registrar:
            _registrar_evento(self.__class__.__name__, mensaje, modulo=modulo, pid=pid)
        super().__init__(mensaje)


class ErrorPermiso(ErrorSistema):
    """Fallo de control de acceso Unix sobre archivos o directorios (RF1)."""

    def __init__(
        self,
        mensaje: str | None = None,
        *,
        usuario: str | None = None,
        recurso: str | None = None,
        accion: str | None = None,
        modo: str | None = None,
    ) -> None:
        self.usuario = usuario
        self.recurso = recurso
        self.accion = accion
        self.modo = modo

        if mensaje is None and usuario and recurso and accion:
            info_modo = f" (modo {modo})" if modo else ""
            mensaje = (
                f"Permiso denegado ({accion}) para el usuario '{usuario}' "
                f"sobre '{recurso}'{info_modo}."
            )
        elif mensaje is None:
            mensaje = "Permiso denegado para realizar esta operación."

        _registrar_evento("ErrorPermiso", mensaje, modulo="archivos", usuario=usuario)
        super().__init__(mensaje, modulo="archivos", registrar=False)


class ErrorNoExiste(ErrorSistema):
    """Fallo cuando un proceso, ruta, usuario o recurso solicitado no existe."""

    def __init__(
        self,
        mensaje: str | None = None,
        *,
        tipo_recurso: str | None = None,
        identificador: str | int | None = None,
        modulo: str | None = None,
    ) -> None:
        self.tipo_recurso = tipo_recurso
        self.identificador = identificador

        if mensaje is None and tipo_recurso and identificador is not None:
            mensaje = f"El {tipo_recurso} '{identificador}' no existe."
        elif mensaje is None:
            mensaje = "El recurso solicitado no existe."

        _registrar_evento("ErrorNoExiste", mensaje, modulo=modulo)
        super().__init__(mensaje, modulo=modulo, registrar=False)


class ErrorYaExiste(ErrorSistema):
    """Fallo al intentar crear un recurso o identificador duplicado."""

    def __init__(
        self,
        mensaje: str | None = None,
        *,
        tipo_recurso: str | None = None,
        identificador: str | int | None = None,
        modulo: str | None = None,
    ) -> None:
        self.tipo_recurso = tipo_recurso
        self.identificador = identificador

        if mensaje is None and tipo_recurso and identificador is not None:
            mensaje = f"El {tipo_recurso} '{identificador}' ya existe."
        elif mensaje is None:
            mensaje = "El recurso ya existe."

        _registrar_evento("ErrorYaExiste", mensaje, modulo=modulo)
        super().__init__(mensaje, modulo=modulo, registrar=False)


class ErrorMemoria(ErrorSistema):
    """Fallo de segmentación o falta de marcos en memoria virtual (RM3)."""

    def __init__(
        self,
        mensaje: str | None = None,
        *,
        pid: int | None = None,
        direccion: int | None = None,
        limite: int | None = None,
    ) -> None:
        self.pid = pid
        self.direccion = direccion
        self.limite = limite

        if mensaje is None and pid is not None and direccion is not None and limite is not None:
            rango = f"[0, {limite - 1}]" if limite > 0 else "[sin memoria asignada]"
            mensaje = (
                f"[FALLO DE MEMORIA - RM3] PID {pid}: dirección virtual {direccion} "
                f"fuera de límites (espacio permitido: {rango}, asignado: {limite} B)."
            )
        elif mensaje is None:
            mensaje = "[FALLO DE MEMORIA - RM3] Acceso fuera del espacio de memoria virtual del proceso."

        _registrar_evento("ErrorMemoria", mensaje, modulo="memoria", pid=pid)
        super().__init__(mensaje, modulo="memoria", pid=pid, registrar=False)


class ErrorSincronizacion(ErrorSistema):
    """Fallo en operaciones sobre semáforos o mutexes (RS1)."""

    def __init__(
        self,
        mensaje: str | None = None,
        *,
        recurso: str | None = None,
        motivo: str | None = None,
        pid: int | None = None,
    ) -> None:
        self.recurso = recurso
        self.motivo = motivo

        if mensaje is None and recurso and motivo:
            prefijo_pid = f"PID {pid} en " if pid is not None else ""
            mensaje = f"[FALLO IPC - RS1] {prefijo_pid}'{recurso}': {motivo}"
        elif mensaje is None:
            mensaje = "[FALLO IPC - RS1] Error en operación de sincronización."

        _registrar_evento("ErrorSincronizacion", mensaje, modulo="sincronizacion", pid=pid)
        super().__init__(mensaje, modulo="sincronizacion", pid=pid, registrar=False)


# --- Disparadores centralizados invocables desde cualquier módulo del kernel ---


def lanzar_error_sistema(
    mensaje: str, *, modulo: str | None = None, pid: int | None = None
) -> NoReturn:
    """Construye, registra y dispara ErrorSistema."""
    raise ErrorSistema(mensaje, modulo=modulo, pid=pid)


def lanzar_error_permiso(
    usuario: str, recurso: str, accion: str, modo: str | None = None
) -> NoReturn:
    """Construye, registra y dispara ErrorPermiso (RF1)."""
    raise ErrorPermiso(usuario=usuario, recurso=recurso, accion=accion, modo=modo)


def lanzar_error_no_existe(
    tipo_recurso: str, identificador: str | int, *, modulo: str | None = None
) -> NoReturn:
    """Construye, registra y dispara ErrorNoExiste."""
    raise ErrorNoExiste(tipo_recurso=tipo_recurso, identificador=identificador, modulo=modulo)


def lanzar_error_ya_existe(
    tipo_recurso: str, identificador: str | int, *, modulo: str | None = None
) -> NoReturn:
    """Construye, registra y dispara ErrorYaExiste."""
    raise ErrorYaExiste(tipo_recurso=tipo_recurso, identificador=identificador, modulo=modulo)


def lanzar_error_memoria(pid: int, direccion: int, limite: int) -> NoReturn:
    """Construye, registra y dispara ErrorMemoria ante acceso fuera de límites (RM3)."""
    raise ErrorMemoria(pid=pid, direccion=direccion, limite=limite)


def lanzar_error_sin_marcos(pid: int | None = None) -> NoReturn:
    """Registra y dispara ErrorMemoria cuando no hay marcos físicos disponibles."""
    detalle = (
        f"[FALLO DE MEMORIA - RM3] PID {pid}: no hay marcos físicos disponibles para asignar."
        if pid is not None
        else "[FALLO DE MEMORIA - RM3] No hay marcos físicos disponibles para asignar."
    )
    raise ErrorMemoria(detalle, pid=pid)


def lanzar_error_sincronizacion(
    recurso: str, motivo: str, *, pid: int | None = None
) -> NoReturn:
    """Construye, registra y dispara ErrorSincronizacion (RS1)."""
    raise ErrorSincronizacion(recurso=recurso, motivo=motivo, pid=pid)
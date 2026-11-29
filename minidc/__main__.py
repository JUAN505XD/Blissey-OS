"""Punto de entrada de la consola interactiva de Blissey OS."""

from __future__ import annotations

import sys
from pathlib import Path

from . import consola, kernel
from .errores import ErrorSistema


def main() -> None:
    usuario = "admin"
    raiz_proyecto = Path(__file__).resolve().parent.parent
    escenario_defecto = raiz_proyecto / "escenarios" / "hospital_completo.json"

    if len(sys.argv) > 1:
        ruta_arg = Path(sys.argv[1]).as_posix()
        print(consola.ejecutar_comando(f'load "{ruta_arg}"', usuario=usuario))
    elif escenario_defecto.exists():
        print(consola.ejecutar_comando(f'load "{escenario_defecto.as_posix()}"', usuario=usuario))
    else:
        kernel.iniciar_sistema({})

    print("Blissey OS listo. Escribe 'help' para ver comandos, 'su <usuario>' para cambiar de usuario o 'exit' para salir.")
    while True:
        try:
            linea = input(f"BlisseyOS [{usuario}]> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaliendo de Blissey OS...")
            break

        if not linea:
            continue
        if linea.lower() in ("exit", "salir", "quit"):
            break
        if linea.startswith("su ") or linea == "su":
            partes = linea.split(maxsplit=1)
            if len(partes) == 2 and partes[1].strip():
                candidato = partes[1].strip()
                try:
                    usuario = consola.cambiar_usuario(candidato)
                    print(f"Sesión cambiada a '{usuario}' ({consola.directorio_actual(usuario)}).")
                except ErrorSistema as exc:
                    print(f"Error: {exc}")
            else:
                print("Error: Uso: su <usuario>")
            continue

        salida = consola.ejecutar_comando(linea, usuario=usuario)
        if salida:
            print(salida)


if __name__ == "__main__":
    main()
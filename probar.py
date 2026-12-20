"""
Chatea con el bot desde la terminal, sin WhatsApp ni servidor.
Sirve para probar el catalogo y el alcance antes de conectarlo a Meta.

    python probar.py

Comandos: /salir  /reiniciar  /pedidos  /revisar
"""

import sys

from dotenv import load_dotenv

load_dotenv()

from core import cerebro, memoria                      # noqa: E402
from core.marca import cargar_marca, pendientes_por_revisar  # noqa: E402

TELEFONO_PRUEBA = "prueba-local"


def main() -> None:
    memoria.iniciar_bd()
    marca = cargar_marca()
    pendientes = pendientes_por_revisar(marca)

    print(f"\n=== {marca['identidad']['nombre_negocio']} ===")
    if pendientes:
        print(f"[!] {len(pendientes)} datos sin confirmar en config/marca.json.")
        print("    El bot va a pasar esos casos a una persona. Escribe /revisar para verlos.\n")

    print(f"Vale: {cerebro.saludo()}\n")

    while True:
        try:
            texto = input("Tu: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nHasta luego.")
            return

        if not texto:
            continue
        if texto == "/salir":
            return
        if texto == "/reiniciar":
            memoria.devolver_al_bot(TELEFONO_PRUEBA)
            with memoria._conectar() as con:
                con.execute("DELETE FROM mensajes WHERE telefono = ?", (TELEFONO_PRUEBA,))
            print("[conversacion borrada]\n")
            continue
        if texto == "/pedidos":
            for p in memoria.listar_pedidos():
                print(f"  #{p['id']} {p['datos']}")
            print()
            continue
        if texto == "/revisar":
            for p in pendientes:
                print(f"  - {p}")
            print()
            continue

        respuestas = cerebro.responder(TELEFONO_PRUEBA, texto)
        if not respuestas:
            print("Vale: [conversacion en manos de una persona, el bot ya no contesta]")
            print("      (escribe /reiniciar para seguir probando)\n")
            continue
        for r in respuestas:
            print(f"Vale: {r}\n")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print(f"\nError: {e}\n")
        sys.exit(1)

"""
El cerebro: arma el mensaje, llama a Claude, ejecuta las herramientas que pida
y devuelve lo que hay que contestarle al cliente.
"""

import os

from anthropic import Anthropic

from core import herramientas, memoria
from core.marca import cargar_marca, construir_instrucciones

# Sonnet responde mejor cuando hay que seguir reglas estrictas y usar
# herramientas. Si el volumen de mensajes crece y quieres bajar costo, cambia a
# claude-haiku-5-5 en el .env y prueba que siga respetando el alcance.
MODELO = os.getenv("MODELO_CLAUDE", "claude-sonnet-5-5")
MAX_TOKENS = 600          # respuestas de WhatsApp, no ensayos
MAX_VUELTAS = 5           # tope de herramientas seguidas, para no gastar de mas

_cliente = None
_marca = None
_instrucciones = None


def _inicializar():
    global _cliente, _marca, _instrucciones
    if _cliente is None:
        clave = os.getenv("ANTHROPIC_API_KEY")
        if not clave:
            raise RuntimeError(
                "Falta ANTHROPIC_API_KEY. Copia .env.example a .env y pon tu llave."
            )
        _cliente = Anthropic(api_key=clave)
        _marca = cargar_marca()
        _instrucciones = construir_instrucciones(_marca)
    return _cliente, _marca, _instrucciones


def responder(telefono: str, mensaje_cliente: str) -> list[str]:
    """
    Procesa un mensaje y devuelve la lista de respuestas a enviar.
    Lista vacia = el bot no debe contestar (la conversacion la lleva una persona).
    """
    cliente, marca, instrucciones = _inicializar()

    if memoria.esta_en_manos_humano(telefono):
        memoria.guardar_mensaje(telefono, "user", mensaje_cliente)
        return []

    memoria.guardar_mensaje(telefono, "user", mensaje_cliente)
    mensajes = memoria.historial(telefono)

    respuestas: list[str] = []

    for _ in range(MAX_VUELTAS):
        try:
            salida = cliente.messages.create(
                model=MODELO,
                max_tokens=MAX_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": instrucciones,
                        # El catalogo y las reglas no cambian entre mensajes:
                        # guardarlos en cache baja bastante el costo por chat.
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=herramientas.definir_herramientas(),
                messages=mensajes,
            )
        except Exception as e:
            print(f"[error] fallo la llamada a Claude: {e}")
            return [
                "Perdon, se me trabo el sistema un momento 😊 "
                f"Escribenos al {marca['identidad']['telefono']} y te atendemos de volada."
            ]

        texto = "".join(b.text for b in salida.content if b.type == "text").strip()
        if texto:
            respuestas.append(texto)

        peticiones = [b for b in salida.content if b.type == "tool_use"]
        if not peticiones:
            break

        mensajes.append({"role": "assistant", "content": salida.content})

        resultados = []
        for p in peticiones:
            print(f"[herramienta] {p.name} -> {p.input}")
            resultado = herramientas.ejecutar(p.name, p.input, marca, telefono)
            resultados.append(
                {"type": "tool_result", "tool_use_id": p.id, "content": resultado}
            )
        mensajes.append({"role": "user", "content": resultados})

    final = "\n\n".join(respuestas).strip()
    if not final:
        final = marca["personalidad"]["saludo_inicial"]

    memoria.guardar_mensaje(telefono, "assistant", final)
    return [final]


def saludo() -> str:
    _, marca, _ = _inicializar()
    return marca["personalidad"]["saludo_inicial"]

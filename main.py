"""
Servidor del bot: recibe los webhooks de WhatsApp y contesta.

Arrancar en local:
    uvicorn main:app --reload --port 8000
"""

import hashlib
import hmac
import os

from dotenv import load_dotenv
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
)

load_dotenv()

from canales import whatsapp          # noqa: E402
from core import cerebro, memoria     # noqa: E402
from core.marca import cargar_marca, pendientes_por_revisar  # noqa: E402

app = FastAPI(title="Bot Sorpresas con Amor")


def _verificar_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """
    Puerta de las rutas administrativas. /pedidos devuelve direcciones y
    telefonos de clientes: son datos personales de terceros, no pueden quedar
    abiertos a quien adivine la URL.

    Sin ADMIN_TOKEN configurado la ruta no abre: es preferible que falle a que
    quede expuesta por un despliegue a medio configurar.
    """
    esperado = os.getenv("ADMIN_TOKEN")
    if not esperado:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_TOKEN no esta configurado: ruta administrativa cerrada.",
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, esperado):
        raise HTTPException(status_code=401, detail="No autorizado")


@app.on_event("startup")
def arrancar():
    memoria.iniciar_bd()
    marca = cargar_marca()
    pendientes = pendientes_por_revisar(marca)
    print(f"\n  Bot de {marca['identidad']['nombre_negocio']} listo.")

    if not os.getenv("WHATSAPP_APP_SECRET"):
        if os.getenv("PERMITIR_WEBHOOK_SIN_FIRMA") == "si":
            print("  AVISO: PERMITIR_WEBHOOK_SIN_FIRMA=si. El webhook NO verifica firma.")
            print("         Solo para pruebas locales. Quitalo antes de produccion.")
        else:
            print("  AVISO: falta WHATSAPP_APP_SECRET. Se van a rechazar los webhooks.")
    if not os.getenv("ADMIN_TOKEN"):
        print("  AVISO: falta ADMIN_TOKEN. /pedidos y /devolver-al-bot quedan cerradas.")

    if pendientes:
        print(f"  ATENCION: {len(pendientes)} datos sin confirmar en config/marca.json:")
        for p in pendientes[:10]:
            print(f"    - {p}")
        if len(pendientes) > 10:
            print(f"    ... y {len(pendientes) - 10} mas")
        print("  El bot va a pasar esos casos a una persona en vez de inventar.\n")
    else:
        print("  Catalogo completo, sin datos pendientes.\n")


@app.get("/")
def salud():
    return {"estado": "ok", "bot": "Sorpresas con Amor"}


@app.get("/webhook")
def verificar(request: Request):
    """Meta llama aqui una sola vez para validar la URL del webhook."""
    params = request.query_params
    esperado = os.getenv("WHATSAPP_VERIFY_TOKEN")
    recibido = params.get("hub.verify_token")
    if esperado and recibido and hmac.compare_digest(recibido, esperado):
        return Response(content=params.get("hub.challenge", ""), media_type="text/plain")
    return Response(content="Token invalido", status_code=403)


def _firma_valida(cuerpo: bytes, firma: str | None) -> bool:
    """
    Comprueba que el webhook venga de verdad de Meta y no de cualquiera que
    descubra tu URL. Sin esto, alguien podria hacerte gastar la API key.

    Si falta el secreto, se RECHAZA. Antes se dejaba pasar, y eso significaba
    que un despliegue mal configurado se quedaba sin verificacion sin que nadie
    se enterara. Para desarrollo local se abre a proposito con
    PERMITIR_WEBHOOK_SIN_FIRMA=si, que es visible en el .env y en el arranque.
    """
    secreto = os.getenv("WHATSAPP_APP_SECRET")
    if not secreto:
        if os.getenv("PERMITIR_WEBHOOK_SIN_FIRMA") == "si":
            print("[aviso] webhook aceptado sin verificar firma (modo pruebas)")
            return True
        print("[error] falta WHATSAPP_APP_SECRET: webhook rechazado")
        return False
    if not firma or not firma.startswith("sha256="):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma.removeprefix("sha256="))


@app.post("/webhook")
async def recibir(request: Request, tareas: BackgroundTasks):
    cuerpo_bytes = await request.body()

    if not _firma_valida(cuerpo_bytes, request.headers.get("x-hub-signature-256")):
        return Response(content="Firma invalida", status_code=403)

    cuerpo = await request.json()

    # Meta espera un 200 en menos de 20 segundos o reintenta el envio. Por eso
    # contestamos ya y procesamos el mensaje en segundo plano.
    for m in whatsapp.extraer_mensajes(cuerpo):
        if not m["telefono"] or memoria.ya_procesado(m["id"]):
            continue
        tareas.add_task(_atender, m)

    return {"recibido": True}


def _atender(m: dict) -> None:
    telefono = m["telefono"]

    if m["id"]:
        whatsapp.marcar_leido(m["id"])

    # Audios, fotos y stickers: el bot no los procesa, pero no deja al cliente
    # hablando solo.
    if m["tipo"] != "text" or not m["texto"]:
        whatsapp.enviar_texto(
            telefono,
            "Por aqui solo puedo leer mensajes escritos 😊 "
            "¿Me cuentas en texto que sorpresa buscas?",
        )
        return

    print(f"[mensaje] {telefono}: {m['texto']}")

    for respuesta in cerebro.responder(telefono, m["texto"]):
        whatsapp.enviar_texto(telefono, respuesta)
        print(f"[respuesta] {respuesta[:120]}")


@app.get("/pedidos", dependencies=[Depends(_verificar_admin)])
def pedidos():
    """
    Pedidos que junto el bot. Trae datos personales de clientes, asi que pide
    la cabecera X-Admin-Token:

        curl -H "X-Admin-Token: $ADMIN_TOKEN" http://localhost:8000/pedidos
    """
    return {"pedidos": memoria.listar_pedidos()}


@app.post("/devolver-al-bot/{telefono}", dependencies=[Depends(_verificar_admin)])
def devolver(telefono: str):
    """Cuando la persona del negocio termina de atender a alguien, el bot retoma."""
    memoria.devolver_al_bot(telefono)
    return {"telefono": telefono, "atendido_por": "bot"}

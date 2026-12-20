"""
Envio de mensajes por la WhatsApp Cloud API (Meta).
"""

import os

import requests

VERSION_API = "v21.0"


def _config() -> tuple[str, str]:
    token = os.getenv("WHATSAPP_TOKEN")
    id_numero = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    if not token or not id_numero:
        raise RuntimeError(
            "Faltan WHATSAPP_TOKEN o WHATSAPP_PHONE_NUMBER_ID en el .env"
        )
    return token, id_numero


def enviar_texto(telefono: str, texto: str) -> bool:
    """Manda un mensaje de texto. Devuelve True si Meta lo acepto."""
    token, id_numero = _config()
    url = f"https://graph.facebook.com/{VERSION_API}/{id_numero}/messages"

    try:
        r = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={
                "messaging_product": "whatsapp",
                "to": telefono,
                "type": "text",
                # preview_url en false para que no genere tarjetas de enlaces
                "text": {"body": texto[:4096], "preview_url": False},
            },
            timeout=15,
        )
        if r.status_code >= 400:
            print(f"[whatsapp] error {r.status_code}: {r.text}")
            return False
        return True
    except requests.RequestException as e:
        print(f"[whatsapp] no se pudo enviar: {e}")
        return False


def marcar_leido(id_mensaje: str) -> None:
    """Pone la doble palomita azul. Detalle chico que hace ver atento al negocio."""
    try:
        token, id_numero = _config()
        requests.post(
            f"https://graph.facebook.com/{VERSION_API}/{id_numero}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": id_mensaje,
            },
            timeout=10,
        )
    except Exception:
        pass  # si falla no importa, es cosmetico


def extraer_mensajes(cuerpo: dict) -> list[dict]:
    """
    Saca los mensajes de texto del webhook de Meta, que viene bastante anidado.
    Ignora estados de entrega, reacciones, audios e imagenes.
    """
    encontrados = []
    for entrada in cuerpo.get("entry", []):
        for cambio in entrada.get("changes", []):
            valor = cambio.get("value", {})
            for m in valor.get("messages", []):
                if m.get("type") != "text":
                    encontrados.append(
                        {
                            "id": m.get("id", ""),
                            "telefono": m.get("from", ""),
                            "texto": None,
                            "tipo": m.get("type"),
                        }
                    )
                    continue
                encontrados.append(
                    {
                        "id": m.get("id", ""),
                        "telefono": m.get("from", ""),
                        "texto": m.get("text", {}).get("body", "").strip(),
                        "tipo": "text",
                    }
                )
    return encontrados

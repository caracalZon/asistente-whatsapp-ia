"""
Pruebas de las rutas: que /pedidos no quede abierta y que el webhook rechace
lo que no venga firmado por Meta. No gastan API.

    pip install httpx
    python test_seguridad.py
"""

import hashlib
import hmac
import json
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-no-se-usa-en-estas-pruebas")
os.environ["ADMIN_TOKEN"] = "token-solo-para-la-prueba"
os.environ["WHATSAPP_APP_SECRET"] = "secreto-solo-para-la-prueba"
os.environ.pop("PERMITIR_WEBHOOK_SIN_FIRMA", None)

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from core import memoria  # noqa: E402

memoria.iniciar_bd()
cliente = TestClient(main.app)

TOKEN = "token-solo-para-la-prueba"
fallos = []


def check(nombre: str, condicion: bool) -> None:
    print(f"  {'OK  ' if condicion else 'FALLA'} {nombre}")
    if not condicion:
        fallos.append(nombre)


def _firmar(cuerpo: bytes) -> str:
    return "sha256=" + hmac.new(
        b"secreto-solo-para-la-prueba", cuerpo, hashlib.sha256
    ).hexdigest()


print("\n1. /pedidos trae datos de clientes: no puede estar abierta")
r = cliente.get("/pedidos")
check("sin token no responde y no filtra nada", r.status_code == 401 and "pedidos" not in r.text)
check("con token equivocado tampoco", cliente.get("/pedidos", headers={"X-Admin-Token": "adivinado"}).status_code == 401)
r = cliente.get("/pedidos", headers={"X-Admin-Token": TOKEN})
check("con el token correcto si abre", r.status_code == 200 and "pedidos" in r.json())

print("\n2. Devolver una conversacion al bot tambien pide token")
check("sin token no deja", cliente.post("/devolver-al-bot/5219511111111").status_code == 401)
check("con token si deja", cliente.post("/devolver-al-bot/5219511111111", headers={"X-Admin-Token": TOKEN}).status_code == 200)

print("\n3. El webhook solo acepta lo que firmo Meta")
cuerpo = json.dumps({"entry": []}).encode()
cab = {"Content-Type": "application/json"}
check("firma correcta pasa", cliente.post("/webhook", content=cuerpo, headers={**cab, "x-hub-signature-256": _firmar(cuerpo)}).status_code == 200)
check("firma falsa no pasa", cliente.post("/webhook", content=cuerpo, headers={**cab, "x-hub-signature-256": "sha256=00ff"}).status_code == 403)
check("sin firma no pasa", cliente.post("/webhook", content=cuerpo, headers=cab).status_code == 403)
check("cuerpo alterado invalida la firma", cliente.post("/webhook", content=b'{"entry":[1]}', headers={**cab, "x-hub-signature-256": _firmar(cuerpo)}).status_code == 403)

print("\n4. Mal configurado, cierra en vez de abrir")
del os.environ["WHATSAPP_APP_SECRET"]
check("sin WHATSAPP_APP_SECRET rechaza el webhook", cliente.post("/webhook", content=cuerpo, headers={**cab, "x-hub-signature-256": _firmar(cuerpo)}).status_code == 403)
os.environ["PERMITIR_WEBHOOK_SIN_FIRMA"] = "si"
check("solo con el permiso explicito de pruebas pasa", cliente.post("/webhook", content=cuerpo, headers=cab).status_code == 200)
os.environ.pop("PERMITIR_WEBHOOK_SIN_FIRMA")
os.environ["WHATSAPP_APP_SECRET"] = "secreto-solo-para-la-prueba"

del os.environ["ADMIN_TOKEN"]
check("sin ADMIN_TOKEN la ruta queda cerrada (503), nunca abierta", cliente.get("/pedidos", headers={"X-Admin-Token": TOKEN}).status_code == 503)
os.environ["ADMIN_TOKEN"] = TOKEN

print("\n" + "=" * 50)
if fallos:
    print(f"{len(fallos)} PRUEBAS FALLARON:")
    for f in fallos:
        print(f"  - {f}")
    raise SystemExit(1)
print("Todas las pruebas de seguridad pasaron.")
print("=" * 50 + "\n")

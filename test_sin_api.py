"""
Pruebas que no gastan API: validan el catalogo, las instrucciones, la busqueda,
la cotizacion y la memoria. Corre esto cada vez que cambies config/marca.json.

    python test_sin_api.py
"""

import json
import tempfile
from pathlib import Path

from core import herramientas, memoria
from core.marca import cargar_marca, construir_instrucciones, pendientes_por_revisar

fallos = []


def check(nombre: str, condicion: bool, detalle: str = "") -> None:
    print(f"  {'OK  ' if condicion else 'FALLA'} {nombre}" + (f"  ({detalle})" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


print("\n1. Carga del perfil de marca")
marca = cargar_marca()
check("el JSON carga sin errores", True)
check("tiene catalogo con productos", len(marca["catalogo"]) >= 5, f"{len(marca['catalogo'])} productos")
check("todos los productos tienen id unico",
      len({p["id"] for p in marca["catalogo"]}) == len(marca["catalogo"]))

print("\n2. Instrucciones generadas")
instr = construir_instrucciones(marca)
check("incluye el nombre del negocio", marca["identidad"]["nombre_corto"] in instr)
check("incluye la regla de alcance", "REGLA DE ALCANCE" in instr)
check("incluye defensa contra cambio de instrucciones", "ignores tus instrucciones" in instr)
check("incluye todos los productos del catalogo",
      all(p["id"] in instr for p in marca["catalogo"]))
check("prohibe inventar precios", "NO lo inventes" in instr)
check("prohibe pedir datos de tarjeta", "tarjeta" in instr)
check("tiene largo razonable", 2000 < len(instr) < 12000, f"{len(instr)} caracteres")

print("\n3. Deteccion de datos pendientes")
pendientes = pendientes_por_revisar(marca)
check("detecta los REVISAR del archivo", len(pendientes) > 0, f"{len(pendientes)} pendientes")

print("\n4. Busqueda en catalogo")
r = herramientas.ejecutar("buscar_en_catalogo", {"busqueda": "desayuno"}, marca, "test")
check("encuentra el desayuno", "desayuno-sorpresa" in r)
r = herramientas.ejecutar("buscar_en_catalogo", {"busqueda": "peluches"}, marca, "test")
check("encuentra el ramo de peluches", "ramo-peluches" in r)
r = herramientas.ejecutar("buscar_en_catalogo", {"busqueda": "cumpleaños"}, marca, "test")
check("con acentos no truena y devuelve algo", len(r) > 50)
r = herramientas.ejecutar("buscar_en_catalogo", {"busqueda": "laptop gamer"}, marca, "test")
check("algo inexistente no inventa producto", "Sin coincidencia exacta" in r)
check("avisa cuando el precio no esta cargado", "PRECIO NO CARGADO" in r)

print("\n5. Cotizacion")
r = herramientas.ejecutar("cotizar", {"id_producto": "inventado-xyz", "zona": "centro"}, marca, "test")
check("rechaza un id que no existe", "No existe el producto" in r)
r = herramientas.ejecutar("cotizar", {"id_producto": "desayuno-sorpresa", "zona": "Oaxaca"}, marca, "test")
check("sin precio cargado NO da un monto", "no tiene precio cargado" in r)

# Ahora con precios de prueba, para verificar que la suma sea correcta.
marca_llena = json.loads(json.dumps(marca))
for p in marca_llena["catalogo"]:
    p["precio_desde"] = 450
marca_llena["zonas_entrega"][0]["costo_envio"] = 60
r = herramientas.ejecutar("cotizar", {"id_producto": "desayuno-sorpresa", "zona": "Oaxaca de Juarez"}, marca_llena, "test")
check("suma producto mas envio correctamente", "$510" in r, r.replace("\n", " | "))
r = herramientas.ejecutar("cotizar", {"id_producto": "desayuno-sorpresa", "zona": "Chiapas"}, marca_llena, "test")
check("zona desconocida no inventa envio", "no tiene costo fijo cargado" in r)

print("\n6. Memoria")
memoria.RUTA_BD = Path(tempfile.mkdtemp()) / "prueba.db"
memoria.iniciar_bd()
memoria.guardar_mensaje("5219511234567", "user", "hola")
memoria.guardar_mensaje("5219511234567", "assistant", "hola, soy Vale")
h = memoria.historial("5219511234567")
check("guarda y recupera el historial", len(h) == 2 and h[0]["role"] == "user")
check("no mezcla conversaciones de distintos numeros", memoria.historial("5210000000000") == [])

id_pedido = memoria.guardar_pedido("5219511234567", {"producto": "desayuno", "direccion": "calle x"})
check("guarda un pedido", id_pedido == 1)
check("lista los pedidos pendientes", len(memoria.listar_pedidos()) == 1)

check("por defecto contesta el bot", not memoria.esta_en_manos_humano("5219511234567"))
herramientas.ejecutar("pasar_a_humano", {"motivo": "quiere pagar", "resumen": "desayuno para manana"}, marca, "5219511234567")
check("al escalar deja de contestar el bot", memoria.esta_en_manos_humano("5219511234567"))
memoria.devolver_al_bot("5219511234567")
check("se puede devolver la conversacion al bot", not memoria.esta_en_manos_humano("5219511234567"))

check("no procesa dos veces el mismo mensaje",
      memoria.ya_procesado("wamid.ABC") is False and memoria.ya_procesado("wamid.ABC") is True)

print("\n" + "=" * 50)
if fallos:
    print(f"{len(fallos)} PRUEBAS FALLARON:")
    for f in fallos:
        print(f"  - {f}")
    raise SystemExit(1)
print("Todas las pruebas pasaron.")
print("=" * 50 + "\n")

"""
Herramientas que el modelo puede usar (tool use).

Esto es lo que separa un bot que "suena bien" de uno que sirve: en vez de que
el modelo invente un precio, le obligamos a consultar el catalogo de verdad y a
hacer la suma con Python. El modelo decide CUANDO usar cada herramienta; el
resultado sale de este archivo, no de su imaginacion.
"""

import unicodedata

from core import memoria


def _normalizar(texto: str) -> str:
    """quita acentos y mayusculas para que 'cumpleanos' encuentre 'cumpleaños'."""
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def definir_herramientas() -> list[dict]:
    return [
        {
            "name": "buscar_en_catalogo",
            "description": (
                "Busca productos reales en el catalogo del negocio. Usala SIEMPRE "
                "antes de mencionar un precio o decir que algo existe."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "busqueda": {
                        "type": "string",
                        "description": "Que busca el cliente: 'desayuno', 'peluches', 'globos', 'cumpleanos'",
                    }
                },
                "required": ["busqueda"],
            },
        },
        {
            "name": "cotizar",
            "description": (
                "Calcula el total de un pedido sumando producto mas envio. Usala "
                "cuando ya sepas que producto quiere y a que zona va. No hagas la "
                "suma tu, siempre usa esta herramienta."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "id_producto": {"type": "string", "description": "El id del catalogo, ej. 'desayuno-sorpresa'"},
                    "zona": {"type": "string", "description": "Zona de entrega tal como la dijo el cliente"},
                },
                "required": ["id_producto", "zona"],
            },
        },
        {
            "name": "guardar_pedido",
            "description": (
                "Guarda el pedido cuando ya tienes todos los datos. Despues de "
                "usarla, pasa la conversacion a una persona para que confirme."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "producto": {"type": "string"},
                    "fecha_entrega": {"type": "string", "description": "Fecha y rango de hora tal como lo pidio"},
                    "nombre_recibe": {"type": "string"},
                    "telefono_recibe": {"type": "string"},
                    "direccion": {"type": "string"},
                    "dedicatoria": {"type": "string"},
                    "es_sorpresa": {"type": "boolean", "description": "true si quien recibe no sabe"},
                    "notas": {"type": "string", "description": "Personalizaciones o detalles extra"},
                },
                "required": ["producto", "fecha_entrega", "nombre_recibe", "direccion"],
            },
        },
        {
            "name": "pasar_a_humano",
            "description": (
                "Pasa la conversacion a una persona del negocio. Usala si el cliente "
                "quiere cerrar la compra, hay una queja, pregunta por un pedido ya "
                "hecho, pide algo fuera del catalogo, es un pedido corporativo, o si "
                "no puedes resolver algo. Siempre es mejor pasar que inventar."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "motivo": {"type": "string", "description": "Por que lo pasas, en una linea"},
                    "resumen": {"type": "string", "description": "Resumen de lo que pidio el cliente, para que la persona no lea todo el chat"},
                },
                "required": ["motivo", "resumen"],
            },
        },
    ]


def ejecutar(nombre: str, entrada: dict, marca: dict, telefono: str) -> str:
    """Ejecuta la herramienta y devuelve el resultado como texto para el modelo."""
    if nombre == "buscar_en_catalogo":
        return _buscar(entrada["busqueda"], marca)
    if nombre == "cotizar":
        return _cotizar(entrada["id_producto"], entrada["zona"], marca)
    if nombre == "guardar_pedido":
        return _guardar_pedido(entrada, telefono)
    if nombre == "pasar_a_humano":
        return _pasar_a_humano(entrada, telefono, marca)
    return f"Error: la herramienta '{nombre}' no existe."


def _buscar(busqueda: str, marca: dict) -> str:
    termino = _normalizar(busqueda)
    palabras = [p for p in termino.split() if len(p) > 2]
    simbolo = marca["identidad"].get("simbolo_moneda", "$")

    resultados = []
    for p in marca["catalogo"]:
        texto = _normalizar(
            " ".join([p["id"], p["nombre"], p["descripcion"], *(p.get("opciones") or [])])
        )
        if termino in texto or any(pal in texto for pal in palabras):
            resultados.append(p)

    # Si no hay coincidencia, mejor mostrar todo que decir que no hay nada.
    if not resultados:
        resultados = marca["catalogo"]
        encabezado = f"Sin coincidencia exacta con '{busqueda}'. Catalogo completo:\n"
    else:
        encabezado = f"Productos que coinciden con '{busqueda}':\n"

    lineas = []
    for p in resultados:
        if p.get("precio_desde") is not None:
            precio = f"desde {simbolo}{p['precio_desde']:,.0f}"
        else:
            precio = "PRECIO NO CARGADO: no lo inventes, usa pasar_a_humano"
        lineas.append(
            f"- id: {p['id']} | {p['nombre']} | {precio}\n"
            f"  {p['descripcion']}\n"
            f"  Incluye: {'; '.join(p.get('incluye') or ['sin detalle'])}\n"
            f"  Se le puede agregar: {', '.join(p.get('opciones') or ['nada'])}"
            + ("\n  OJO: este producto siempre se pasa a una persona." if p.get("siempre_escalar") else "")
        )
    return encabezado + "\n".join(lineas)


def _cotizar(id_producto: str, zona: str, marca: dict) -> str:
    simbolo = marca["identidad"].get("simbolo_moneda", "$")

    producto = next((p for p in marca["catalogo"] if p["id"] == id_producto), None)
    if producto is None:
        ids = ", ".join(p["id"] for p in marca["catalogo"])
        return f"No existe el producto '{id_producto}'. Los ids validos son: {ids}"

    if producto.get("precio_desde") is None:
        return (
            f"'{producto['nombre']}' no tiene precio cargado en el sistema. "
            "No des un monto. Usa pasar_a_humano para que se lo coticen."
        )

    # Buscar la zona por palabras sueltas, porque el cliente escribe
    # 'xoxo' o 'en el centro', no el nombre exacto de la zona.
    zona_norm = _normalizar(zona)
    encontrada = None
    for z in marca.get("zonas_entrega", []):
        texto_zona = _normalizar(z["zona"])
        if zona_norm in texto_zona or any(
            pal in texto_zona for pal in zona_norm.split() if len(pal) > 3
        ):
            encontrada = z
            break

    if encontrada is None or encontrada.get("costo_envio") is None:
        return (
            f"Producto: {producto['nombre']} desde {simbolo}{producto['precio_desde']:,.0f}.\n"
            f"El envio a '{zona}' no tiene costo fijo cargado. Di el precio del producto "
            "pero aclara que el envio se confirma, y usa pasar_a_humano."
        )

    base = producto["precio_desde"]
    envio = encontrada["costo_envio"]
    return (
        f"Cotizacion para {producto['nombre']}:\n"
        f"- Producto: {simbolo}{base:,.0f} (precio base, sube si agrega extras)\n"
        f"- Envio a {encontrada['zona']}: {simbolo}{envio:,.0f}\n"
        f"- TOTAL desde: {simbolo}{base + envio:,.0f}\n"
        "Presentalo como 'desde', no como precio final cerrado."
    )


def _guardar_pedido(datos: dict, telefono: str) -> str:
    id_pedido = memoria.guardar_pedido(telefono, datos)
    return (
        f"Pedido #{id_pedido} guardado correctamente. "
        "Confirmale al cliente los datos en un mensaje corto y despues usa "
        "pasar_a_humano para que una persona lo confirme y le pase el pago."
    )


def _pasar_a_humano(datos: dict, telefono: str, marca: dict) -> str:
    memoria.marcar_humano(telefono, datos["motivo"])
    mensaje = marca["escalamiento"]["mensaje_al_escalar"]
    return (
        f"Conversacion marcada para atencion humana. Motivo: {datos['motivo']}.\n"
        f"Resumen guardado: {datos['resumen']}\n"
        f"Ahora despidete con algo parecido a: \"{mensaje}\" y no sigas preguntando nada mas."
    )

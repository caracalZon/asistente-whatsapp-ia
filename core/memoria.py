"""
Memoria de conversaciones y pedidos en SQLite.

Sin esto el bot vuelve a preguntar lo mismo cada mensaje, porque la API de
Claude no recuerda nada por si sola: hay que mandarle el historial cada vez.
"""

import json
import sqlite3
import time
from pathlib import Path

RUTA_BD = Path(__file__).resolve().parent.parent / "datos" / "conversaciones.db"

# Cuantos mensajes previos se le mandan al modelo. Mas historial = mas contexto
# pero mas costo por mensaje. 20 cubre bien una conversacion de venta.
LIMITE_HISTORIAL = 20


def _conectar() -> sqlite3.Connection:
    RUTA_BD.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(RUTA_BD)
    con.row_factory = sqlite3.Row
    return con


def iniciar_bd() -> None:
    with _conectar() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS mensajes (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                telefono  TEXT    NOT NULL,
                rol       TEXT    NOT NULL,
                contenido TEXT    NOT NULL,
                creado_en REAL    NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_mensajes_telefono
                ON mensajes (telefono, id);

            CREATE TABLE IF NOT EXISTS pedidos (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                telefono    TEXT    NOT NULL,
                datos       TEXT    NOT NULL,
                estado      TEXT    NOT NULL DEFAULT 'por_confirmar',
                creado_en   REAL    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversaciones (
                telefono        TEXT PRIMARY KEY,
                en_manos_humano INTEGER NOT NULL DEFAULT 0,
                motivo          TEXT,
                actualizado_en  REAL
            );

            CREATE TABLE IF NOT EXISTS procesados (
                id_mensaje TEXT PRIMARY KEY,
                creado_en  REAL NOT NULL
            );
            """
        )


def guardar_mensaje(telefono: str, rol: str, contenido: str) -> None:
    with _conectar() as con:
        con.execute(
            "INSERT INTO mensajes (telefono, rol, contenido, creado_en) VALUES (?, ?, ?, ?)",
            (telefono, rol, contenido, time.time()),
        )


def historial(telefono: str, limite: int = LIMITE_HISTORIAL) -> list[dict]:
    """Devuelve el historial en el formato que espera la API de Claude."""
    with _conectar() as con:
        filas = con.execute(
            "SELECT rol, contenido FROM mensajes WHERE telefono = ? "
            "ORDER BY id DESC LIMIT ?",
            (telefono, limite),
        ).fetchall()
    return [{"role": f["rol"], "content": f["contenido"]} for f in reversed(filas)]


def guardar_pedido(telefono: str, datos: dict) -> int:
    with _conectar() as con:
        cur = con.execute(
            "INSERT INTO pedidos (telefono, datos, creado_en) VALUES (?, ?, ?)",
            (telefono, json.dumps(datos, ensure_ascii=False), time.time()),
        )
        return cur.lastrowid


def listar_pedidos(solo_pendientes: bool = True) -> list[dict]:
    consulta = "SELECT * FROM pedidos"
    if solo_pendientes:
        consulta += " WHERE estado = 'por_confirmar'"
    consulta += " ORDER BY id DESC"
    with _conectar() as con:
        filas = con.execute(consulta).fetchall()
    return [{**dict(f), "datos": json.loads(f["datos"])} for f in filas]


def marcar_humano(telefono: str, motivo: str) -> None:
    """
    Deja la conversacion en manos de una persona. Mientras este asi, el bot
    guarda los mensajes pero no responde: evita que interrumpa a la persona que esta atendiendo
    mientras ella esta cerrando la venta.
    """
    with _conectar() as con:
        con.execute(
            "INSERT INTO conversaciones (telefono, en_manos_humano, motivo, actualizado_en) "
            "VALUES (?, 1, ?, ?) "
            "ON CONFLICT(telefono) DO UPDATE SET "
            "en_manos_humano = 1, motivo = excluded.motivo, actualizado_en = excluded.actualizado_en",
            (telefono, motivo, time.time()),
        )


def devolver_al_bot(telefono: str) -> None:
    with _conectar() as con:
        con.execute(
            "UPDATE conversaciones SET en_manos_humano = 0, actualizado_en = ? WHERE telefono = ?",
            (time.time(), telefono),
        )


def esta_en_manos_humano(telefono: str) -> bool:
    with _conectar() as con:
        fila = con.execute(
            "SELECT en_manos_humano FROM conversaciones WHERE telefono = ?", (telefono,)
        ).fetchone()
    return bool(fila and fila["en_manos_humano"])


def ya_procesado(id_mensaje: str) -> bool:
    """
    WhatsApp reenvia el mismo webhook si no le contestas rapido. Sin esto, el
    cliente recibe la misma respuesta dos o tres veces.
    """
    with _conectar() as con:
        try:
            con.execute(
                "INSERT INTO procesados (id_mensaje, creado_en) VALUES (?, ?)",
                (id_mensaje, time.time()),
            )
            return False
        except sqlite3.IntegrityError:
            return True

"""Лента сообщений бота для приложения на ПК (Windows): GET /api/v1/events?after=ID.

Push Firebase на Windows не работает, поэтому приложение в трее само спрашивает бота раз в 30 с, что нового.
Каждое сообщение, которое бот рассылает в Telegram (tgcore.broadcast), попадает и сюда — с теми же полями, что в push
(push.extras): head, text, cat, key, server, srv, open, links. Номер (id) только растёт и переживает перезапуск бота
и очистку старых: AUTOINCREMENT в SQLite (events.db рядом с metrics.db). Хранятся последние KEEP сообщений.

Первый запрос приложения — без after: только текущий номер, без старых сообщений. Номер в after больше последнего —
базу завели заново: reset=true, приложение начинает с нового номера. Без секции api: в config.yaml лента не ведётся."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from pathlib import Path

import push
from tgcore import CFG, S, log

KEEP = 300          # сколько сообщений хранить
LIMIT = 100         # сколько отдавать за один запрос
TEXT_MAX = 6000     # знаков текста (в Telegram сообщение — до 4096)
FIELDS = ("head", "text", "server", "srv", "cat", "open", "key")

_LOCK = threading.Lock()
_TASKS: set = set()


def _path() -> Path:
    return S.dir / "events.db"


def _open() -> sqlite3.Connection:
    con = sqlite3.connect(_path(), timeout=10)
    con.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, "
                "silent INTEGER NOT NULL, data TEXT NOT NULL)")
    return con


def add(text: str, silent: bool = False, kind: str = "alert", key: str | None = None, markup=None,
        now: float | None = None) -> int:
    """Записать сообщение, вернуть его номер (0 — пустое). Блокирующая."""
    title, body = push.plain(text, TEXT_MAX)
    if not title:
        return 0
    x = push.extras(title, body, kind, key, markup)
    data = {k: x[k] for k in FIELDS if x.get(k)}
    data["links"] = push.links(markup)
    with _LOCK:
        con = _open()
        try:
            with con:
                cur = con.execute("INSERT INTO events (ts, silent, data) VALUES (?, ?, ?)",
                                  (now or time.time(), int(bool(silent)), json.dumps(data, ensure_ascii=False)))
                con.execute("DELETE FROM events WHERE id <= ?", (cur.lastrowid - KEEP,))
                return cur.lastrowid
        finally:
            con.close()


def since(after: int | None) -> dict:
    """Сообщения с номером больше after, по порядку. last — последний номер в базе; more — есть ещё. Блокирующая."""
    with _LOCK:
        con = _open()
        try:
            row = con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()
            last = int(row[0]) if row else 0
            if after is None or after > last:
                return {"events": [], "last": last, "more": False, "reset": after is not None}
            rows = con.execute("SELECT id, ts, silent, data FROM events WHERE id > ? ORDER BY id LIMIT ?",
                               (after, LIMIT + 1)).fetchall()
        finally:
            con.close()
    out = [{**json.loads(d), "id": i, "ts": ts, "silent": bool(s)} for i, ts, s, d in rows[:LIMIT]]
    return {"events": out, "last": last, "more": len(rows) > LIMIT, "reset": False}


def _enabled() -> bool:
    c = CFG.get("api")
    return isinstance(c, dict) and bool(c.get("listen"))


_QUEUE: list[tuple] = []


def _flush() -> None:
    """Записать всё из очереди по порядку: номера идут так же, как сообщения в Telegram."""
    with _FLUSH:
        while _QUEUE:
            text, silent, kind, key, markup, now = _QUEUE.pop(0)
            try:
                add(text, silent, kind, key, markup, now)
            except Exception:
                log.exception("Лента для ПК: сообщение не записано")


_FLUSH = threading.Lock()


def notify(text: str, silent: bool = False, kind: str = "alert", key: str | None = None, markup=None) -> None:
    """Из tgcore.broadcast: записать в фоне, Telegram не ждёт."""
    if not _enabled():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _QUEUE.append((text, silent, kind, key, markup, time.time()))
    task = loop.create_task(asyncio.to_thread(_flush))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)

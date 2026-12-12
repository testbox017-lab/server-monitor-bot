"""Сторож systemd: бот раз в минуту говорит systemd «жив» (WATCHDOG=1). Если сигнала нет WatchdogSec
(в юните 300 с), systemd сам перезапускает службу — например, когда завис цикл событий или поток проверки.

Сигнал уходит, только пока минутная проверка (monitor_job) заканчивается вовремя: зависла проверка дольше
stale_after(cfg) — сигнала нет, и systemd перезапустит бот. Без NOTIFY_SOCKET (запуск не из systemd, Windows,
тесты, старый юнит без WatchdogSec/NotifyAccess) всё молча ничего не делает. Только стандартная библиотека.
"""
from __future__ import annotations

import os
import socket
import time

LAST_CHECK = [time.time()]  # когда последний раз закончилась минутная проверка (monitor_job)


def notify(msg: str, env: dict | None = None) -> bool:
    """Сообщение systemd по протоколу sd_notify. False — сокета нет или отправить не удалось."""
    addr = (env if env is not None else os.environ).get("NOTIFY_SOCKET") or ""
    if not addr or not hasattr(socket, "AF_UNIX"):
        return False
    if addr.startswith("@"):  # абстрактный сокет Linux
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
        return True
    except OSError:
        return False


def check_done(now: float | None = None) -> None:
    LAST_CHECK[0] = now or time.time()


def stale_after(cfg: dict) -> float:
    """Сколько можно ждать окончания проверки: три интервала и ещё 2 минуты (проверка через агентов бывает долгой)."""
    try:
        interval = int(cfg.get("check_interval_sec", 60))
    except (TypeError, ValueError):
        interval = 60
    return 3 * max(interval, 30) + 120


def ping(cfg: dict, now: float | None = None, env: dict | None = None) -> bool:
    """WATCHDOG=1, если проверка не зависла. True — сигнал отправлен."""
    now = now or time.time()
    if now - LAST_CHECK[0] > stale_after(cfg):
        return False
    return notify("WATCHDOG=1", env)

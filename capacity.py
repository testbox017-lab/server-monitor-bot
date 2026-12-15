"""Совет по запасу мощности: раз в месяц (вместе с отчётом за прошлый месяц) по каждому серверу —
CPU и RAM за 30 дней (95-й перцентиль и пик) против тарифа и вывод: апгрейд, запаса хватает или тариф с запасом.

Перцентиль, а не пик: короткий всплеск (обновление пакетов, сборка образа) не повод менять тариф. Пороги в config.yaml:
    capacity_advice: true      # false — не присылать
    capacity_high: 80          # p95 CPU или RAM выше — «⬆️ стоит подумать об апгрейде»
    capacity_low: 25           # p95 CPU и RAM ниже — «⬇️ запаса много»
Данные — история метрик (32 дня), меньше 3 суток наблюдений — сервер пропускается.
"""
from __future__ import annotations

import html
import time

from i18n import _

DAYS = 30
MIN_SPAN = 3 * 86400


def enabled(cfg: dict) -> bool:
    return cfg.get("capacity_advice", True) is not False


def _num(cfg: dict, key: str, default: float) -> float:
    try:
        return float(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


def pct(values: list[float], q: float) -> float:
    """q-й перцентиль (0..100), ближайший ранг."""
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(q / 100 * (len(s) - 1)))))
    return s[k]


def stats(rows: list[tuple]) -> dict | None:
    """rows — History.rows: (ts, cpu, ram, disk, rx, tx, load). None — данных мало."""
    cpu = [r[1] for r in rows if r[1] is not None]
    ram = [r[2] for r in rows if r[2] is not None]
    if len(cpu) < 10 or len(ram) < 10 or rows[-1][0] - rows[0][0] < MIN_SPAN:
        return None
    hot = sum(1 for v in cpu if v >= 90)
    return {"cpu_p95": pct(cpu, 95), "cpu_max": max(cpu), "cpu_avg": sum(cpu) / len(cpu),
            "ram_p95": pct(ram, 95), "ram_max": max(ram), "ram_avg": sum(ram) / len(ram),
            "cpu_hot_share": hot / len(cpu), "days": (rows[-1][0] - rows[0][0]) / 86400}


def verdict(cfg: dict, st: dict) -> str:
    """up / ok / low."""
    high, low = _num(cfg, "capacity_high", 80), _num(cfg, "capacity_low", 25)
    if st["cpu_p95"] >= high or st["ram_p95"] >= high:
        return "up"
    if st["cpu_p95"] < low and st["ram_p95"] < low:
        return "low"
    return "ok"


def server_lines(cfg: dict, label: str, st: dict) -> list[str]:
    v = verdict(cfg, st)
    name = html.escape(label)
    if v == "up":
        head = _('⬆️ <b>{name}</b>: стоит подумать об апгрейде', name=name)
    elif v == "low":
        head = _('⬇️ <b>{name}</b>: запаса много, тариф можно не повышать ещё долго', name=name)
    else:
        head = _('✅ <b>{name}</b>: запаса хватает', name=name)
    lines = [head]
    lines.append("  " + _('CPU: обычно до {p:.0f}%, пик {m:.0f}%, в среднем {a:.0f}%',
                          p=st["cpu_p95"], m=st["cpu_max"], a=st["cpu_avg"]))
    lines.append("  " + _('RAM: обычно до {p:.0f}%, пик {m:.0f}%, в среднем {a:.0f}%',
                          p=st["ram_p95"], m=st["ram_max"], a=st["ram_avg"]))
    if v == "up":
        why = []
        if st["cpu_p95"] >= _num(cfg, "capacity_high", 80):
            why.append(_('процессор'))
        if st["ram_p95"] >= _num(cfg, "capacity_high", 80):
            why.append(_('память'))
        lines.append("  " + _('Упирается: {what}. Наличие тарифов побольше — «📦 Тарифы» → «⬆️ Апгрейд текущего».',
                              what=", ".join(why)))
    return lines


def advice(cfg: dict, servers: list[tuple[str, object]], now: float | None = None) -> list[str]:
    """servers — [(подпись, History или None)]. Пусто — нечего сказать."""
    now = now or time.time()
    body: list[str] = []
    for label, hist in servers:
        if hist is None:
            continue
        try:
            st = stats(hist.rows(now - DAYS * 86400, now))
        except Exception:  # noqa: BLE001 — битая история одного сервера не мешает остальным
            st = None
        if st:
            body += server_lines(cfg, label, st)
    if not body:
        return []
    return [_('📐 <b>Запас мощности за {n} дней</b>', n=DAYS)] + body + [
        _('<i>«Обычно до» — 95% времени нагрузка не выше этого значения.</i>')]

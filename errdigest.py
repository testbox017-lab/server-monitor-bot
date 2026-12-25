"""Сводка ошибок ботов за сутки: по каждому контейнеру и службе — самые частые ошибки и сколько раз.

Строки берутся там же, где алерт «⚠️ Ошибки в логах»: свои контейнеры и службы (`checks._scan_logs`) и строки,
которые присылает агент другого сервера (`remote._log_alerts`, `ctr_logs`/`svc_logs`). Считаются все строки с
ошибкой, даже если алерт не ушёл (ночь, /mute, не чаще раза в 15 минут). Агент и помощник не меняются.

Похожие строки сводятся в одну: время, числа, адреса, id заменяются на «…» (`template`). STATE.err_digest:
    {"since": время начала, "items": {«сервер|цель»: {шаблон: [сколько, пример, последний раз]}}}
Каждый день в `error_digest` (по умолчанию 09:00, None — выкл) приходит сводка за прошедшие сутки, потом счётчики
обнуляются. Ошибок не было — сообщения нет.
"""
from __future__ import annotations

import html
import re

from i18n import _

TOP = 5
MAX_TEMPLATES = 60      # на одну цель: дальше новые шаблоны не заводим (счётчик «прочих» растёт)
OTHER = "\x00other"

_SUBS = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), ""),
    (re.compile(r"\b\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b"), ""),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "…"),
    (re.compile(r"\b0x[0-9a-f]+\b|\b[0-9a-f]{12,}\b", re.I), "…"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "…"),
    (re.compile(r"\d+(?:\.\d+)?"), "…"),
    (re.compile(r"\s+"), " "),
]


def template(line: str) -> str:
    """Строка без того, что меняется от раза к разу: «ERROR chat 123 timeout 5.2s» → «ERROR chat … timeout …s»."""
    s = line.strip()
    for rx, rep in _SUBS:
        s = rx.sub(rep, s)
    s = re.sub(r"(…[\s,.;:]*){2,}", "… ", s).strip(" -|:[]")
    return s[:160] or "…"


def add(state, server: str, target: str, lines: list[str], now: float) -> None:
    """Учесть строки с ошибками одной цели (контейнер или служба). server — «» для своего сервера."""
    if not lines:
        return
    dig = state.err_digest if isinstance(state.err_digest, dict) else {}
    dig.setdefault("since", now)
    items = dig.setdefault("items", {})
    per = items.setdefault(f"{server}|{target}", {})
    for ln in lines:
        key = template(ln)
        if key not in per and len(per) >= MAX_TEMPLATES:
            key = OTHER
        rec = per.get(key)
        if rec is None:
            per[key] = [1, ln.strip()[:300], now]
        else:
            rec[0] += 1
            rec[2] = now
    state.err_digest = dig


def text(dig, labels: dict[str, str], now: float, fmt=None) -> str | None:
    """Сводка (HTML) или None, если ошибок не было. labels: имя сервера → подпись («» — свой)."""
    dig = dig if isinstance(dig, dict) else {}
    items = dig.get("items") or {}
    if not items:
        return None
    hours = max(1, round((now - float(dig.get("since") or now)) / 3600))
    blocks = []
    order = sorted(items.items(), key=lambda kv: -sum(r[0] for r in kv[1].values()))
    for key, per in order:
        server, _sep, target = key.partition("|")
        total = sum(r[0] for r in per.values())
        where = html.escape(target) + (f" [{html.escape(labels.get(server, server))}]" if server else "")
        lines = [_('<b>{where}</b> — {n} строк с ошибками', where=where, n=total)]
        top = sorted(((k, r) for k, r in per.items() if k != OTHER), key=lambda kr: -kr[1][0])[:TOP]
        for _k, (cnt, example, last) in top:
            when = _(' (последний раз {t})', t=fmt(last)) if fmt else ""
            lines.append(f"  {cnt}× <code>{html.escape(example[:200])}</code>{when}")
        rest = total - sum(r[0] for _k, r in top)
        if rest > 0:
            lines.append("  " + _('и ещё {n} строк других видов', n=rest))
        blocks.append("\n".join(lines))
    return _('🧾 <b>Ошибки ботов за {h} ч</b>', h=hours) + "\n\n" + "\n\n".join(blocks)


def take(state, now: float) -> dict:
    """Забрать накопленное и начать новые сутки. Строки, которые проверка найдёт, пока сводка составляется и
    отправляется, попадут уже в следующую."""
    dig, state.err_digest = state.err_digest, {"since": now, "items": {}}
    return dig

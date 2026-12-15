"""Файлы статуса чужих скриптов: итог проверки восстановления BankInfo, его ночной копии и т. п.

Список — на сервере в /etc/monitor-bot/status-watch (root), строкой «ПУТЬ ЧАСОВ [подпись]»:
    /root/BankInfo_bot/run/backup-status   26  BankInfo: копия
    /root/BankInfo_bot/run/restore-status 192  BankInfo: проверка восстановления
Помощник `status-files` отдаёт первую строку каждого файла и время изменения. Со старым помощником — пропуск.

Проблемы (STATE.status_files: {путь: {ключ: текст}}), каждая — одно сообщение:
    fail:ХЕШ — в строке «НЕ УДАЛ…», FAIL, ERROR или «ошибк…» (новый текст ошибки — новое сообщение)
    stale    — файл не обновлялся дольше ЧАСОВ (скрипт перестал запускаться)
Ушла ошибка — «✅ … снова в порядке». Файла ещё нет (скрипт ни разу не запускался) — молчим.
В config.yaml: status_files_alerts: false — не следить.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re

from i18n import _

# «НЕ УДАЛ…», «НЕ ВДАЛ…», FAIL, ERROR, «ошибк…», «помилк…» (кириллица кодами: это не строка интерфейса)
FAIL_RE = re.compile(r"\u041d\u0415\s+\u0423\u0414\u0410\u041b|\u041d\u0415\s+\u0412\u0414\u0410\u041b|\bFAIL|\bERROR|\u041e\u0428\u0418\u0411\u041a|\u041f\u041e\u041c\u0418\u041b\u041a", re.I)


def enabled(cfg: dict) -> bool:
    return cfg.get("status_files_alerts", True) is not False


def parse(out: str) -> list[dict] | None:
    """Ответ помощника. Не JSON-список (старый помощник, ошибка) — None."""
    try:
        data = json.loads(out)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    return [d for d in data if isinstance(d, dict) and isinstance(d.get("path"), str)]


def label(item: dict) -> str:
    return item.get("label") or item["path"].rsplit("/", 1)[-1]


def _date(ts: float, tzinfo) -> str:
    return dt.datetime.fromtimestamp(ts, tzinfo).strftime("%d.%m %H:%M")


def problems(item: dict, now: float, tzinfo=None) -> dict[str, str]:
    """{ключ: текст} для одного файла."""
    if not item.get("exists") or not item.get("mtime"):
        return {}
    out: dict[str, str] = {}
    text = str(item.get("text") or "")
    name = html.escape(label(item))
    if FAIL_RE.search(text):
        key = "fail:" + hashlib.sha1(text.encode()).hexdigest()[:8]
        out[key] = _('🗂 {name}: ❌ {line}', name=name, line=html.escape(text[:400]))
    try:
        hours = float(item.get("max_age_h") or 0)
    except (TypeError, ValueError):
        hours = 0
    age = now - float(item["mtime"])
    if hours > 0 and age > hours * 3600:
        out["stale"] = _('🗂 {name}: ⏰ файл статуса не обновлялся {h} ч (с {d}) — скрипт, похоже, перестал '
                         'запускаться', name=name, h=int(age // 3600), d=_date(float(item["mtime"]), tzinfo))
    return out


def step(prev: dict | None, items: list[dict] | None, now: float, tzinfo=None) -> tuple[dict, list[str]]:
    """Новое состояние и тексты для отправки (HTML)."""
    prev = dict(prev or {})
    if items is None:  # старый помощник или сбой — ничего не меняем
        return prev, []
    msgs: list[str] = []
    seen = set()
    for item in items:
        path = item["path"]
        seen.add(path)
        old = prev.get(path) or {}
        cur = problems(item, now, tzinfo)
        msgs += [t for k, t in cur.items() if k not in old]
        if old and not cur:
            msgs.append(_('✅ {name}: снова в порядке — {line}', name=html.escape(label(item)),
                          line=html.escape(str(item.get("text") or "")[:300])))
        if cur:
            prev[path] = cur
        else:
            prev.pop(path, None)
    for path in [p for p in prev if p not in seen]:  # файл убрали из status-watch
        prev.pop(path)
    return prev, msgs


def week_lines(items: list[dict] | None) -> list[str]:
    """Строки недельного отчёта: «BankInfo: проверка восстановления — 01.01.2027 06:00 OK: …»."""
    out = []
    for item in items or []:
        name = html.escape(label(item))
        if not item.get("exists"):
            out.append(_('{name}: файла ещё нет (скрипт не запускался)', name=name))
            continue
        text = str(item.get("text") or "")
        mark = "❌ " if FAIL_RE.search(text) else ""
        out.append(f"{mark}{name} — {html.escape(text[:200])}")
    return out

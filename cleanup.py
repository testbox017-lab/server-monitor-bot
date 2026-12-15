"""«🧹 Очистка»: мусор на каждом сервере — что можно убрать, сколько освободится, выбор и подтверждение.

Свой сервер — помощник (`clean-scan`, `clean CATS`; сама очистка идёт в отдельной службе systemd), другой —
агент v14 (те же команды, код очистки у них одинаковый). Резервные копии ботов не трогаются: старые копии ищутся
только как «ИМЯ.bak-метка» в системных папках (у каждого имени две новые остаются), логи — только ротированные.
Со старым помощником или агентом — прежняя «Очистить место» (образы Docker, журнал, кэш apt).
"""
from __future__ import annotations

import html
import json
import time

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup

import checks
import remote
from i18n import N_, _

CATS = ("docker", "journal", "apt", "logs", "baks", "pkgs")
DEFAULT_OFF = {"pkgs"}       # удаление пакетов — только если отметить самому
SCAN_TTL = 15 * 60           # выбор живёт 15 минут, потом — пересчитать
LOCAL = "."                  # свой сервер в данных кнопок: cl:.:…

TITLES = {
    "docker": N_('🐳 Docker: образы без тега и кэш сборки'),
    "journal": N_('📜 Журнал systemd сверх 200 МБ'),
    "apt": N_('📦 Кэш пакетов apt'),
    "logs": N_('🗒 Старые логи и отчёты о сбоях (старше 7 дней)'),
    "baks": N_('🗂 Старые копии .bak-* (две новые остаются)'),
    "pkgs": N_('🧩 Ненужные пакеты и старые ядра (apt autoremove)'),
}
SHORT = {
    "docker": N_('Docker'), "journal": N_('журнал'), "apt": N_('кэш apt'), "logs": N_('старые логи'),
    "baks": N_('старые копии'), "pkgs": N_('ненужные пакеты'),
}

# (chat_id, сервер) → {"scan": {...}, "sel": set, "ts": время}; сервер "" — свой
SEL: dict[tuple[int, str], dict] = {}


def key(name: str) -> str:
    return name or LOCAL


def unkey(k: str) -> str:
    return "" if k == LOCAL else k


def parse(out: str) -> dict | None:
    """Ответ clean-scan → {категория: {"bytes", "count", "items"}}; None — непонятный ответ."""
    try:
        data = json.loads(out)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    res = {}
    for c in CATS:
        v = data.get(c)
        if isinstance(v, dict):
            res[c] = {"bytes": max(0, int(v.get("bytes") or 0)), "count": int(v.get("count") or 0),
                      "items": [str(x)[:120] for x in (v.get("items") or [])][:8]}
    return res


def scan(name: str, helper) -> tuple[dict | None, str, bool]:
    """Блокирующая (sudo или ssh): (категории, ошибка, старая версия помощника/агента)."""
    import actions
    if name:
        srv = remote.server(name)
        if srv is None:
            return None, _('Сервера {name} нет в remote_servers', name=name), False
        ok, out = remote.run_agent(srv, ["clean-scan"], timeout=180)
        if not ok and out == "command not allowed":
            return None, "", True
    else:
        ok, out = helper("clean-scan", timeout=180)
        if not ok and out in (_(actions.HELPER_ERRORS["unknown command"]), "unknown command"):
            return None, "", True
    data = parse(out) if ok else None
    if data is None:
        return None, out or _('ошибка без вывода'), False
    return data, "", False


def remember(chat_id: int, name: str, data: dict) -> None:
    now = time.time()
    for k in [k for k, v in SEL.items() if now - v["ts"] > SCAN_TTL]:
        del SEL[k]
    SEL[(chat_id, name)] = {"scan": data, "ts": now,
                            "sel": {c for c, v in data.items() if c not in DEFAULT_OFF and has(v)}}


def has(v: dict) -> bool:
    return v["bytes"] > 0 or v["count"] > 0


def selection(chat_id: int, name: str) -> dict | None:
    s = SEL.get((chat_id, name))
    return s if s and time.time() - s["ts"] <= SCAN_TTL else None


def toggle(chat_id: int, name: str, cat: str) -> bool:
    s = selection(chat_id, name)
    if s is None or cat not in s["scan"] or not has(s["scan"][cat]):
        return False
    s["sel"] ^= {cat}
    return True


def chosen(s: dict) -> list[str]:
    return [c for c in CATS if c in s["sel"]]


def total(s: dict) -> int:
    return sum(s["scan"][c]["bytes"] for c in chosen(s))


def count_text(cat: str, v: dict) -> str:
    n = v["count"]
    if cat == "journal" and v["items"]:
        return _('сейчас {size}', size=v["items"][0])
    if not n:
        return ""
    if cat == "docker":
        return _('образов: {n}', n=n)
    if cat == "apt":
        return _('файлов: {n}', n=n)
    if cat == "pkgs":
        return _('пакетов: {n}', n=n)
    return _('файлов и папок: {n}', n=n)


def view(chat_id: int, name: str, label: str) -> tuple[str, InlineKeyboardMarkup]:
    s = selection(chat_id, name)
    if s is None:
        return _('⌛ Список устарел, пересчитайте'), InlineKeyboardMarkup(
            [[Btn(_('🔄 Пересчитать'), callback_data=f"cl:{key(name)}:s")]])
    lines = [_('🧹 <b>Очистка · {name}</b>', name=html.escape(label)),
             _('Отмеченное ✅ уберётся после подтверждения:'), ""]
    btns = []
    for c in CATS:
        v = s["scan"].get(c)
        if v is None:
            continue
        title = _(TITLES[c])
        if not has(v):
            lines.append(f"▫️ {title} — " + _('нечего убирать'))
            continue
        mark = "✅" if c in s["sel"] else "⬜"
        extra = count_text(c, v)
        lines.append(f"{mark} {title} — <b>{checks.fmt_bytes(v['bytes'])}</b>" + (f", {extra}" if extra else ""))
        if c in ("logs", "baks", "pkgs"):
            shown = v["items"][:5]
            lines += [f"   • <code>{html.escape(x)}</code>" for x in shown]
            if v["count"] > len(shown):
                lines.append("   " + _('…и ещё {n}', n=v["count"] - len(shown)))
        btns.append(Btn(f"{mark} {_(SHORT[c])} · {checks.fmt_bytes(v['bytes'])}", callback_data=f"cl:{key(name)}:t:{c}"))
    lines += ["", _('Не трогаются: резервные копии ботов и баз (/var/backups, папки копий, '
                    'копии монитора), контейнеры, тома и их данные, текущие логи.'),
              _('Выбрано: ≈ {size}', size=checks.fmt_bytes(total(s)))]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    if chosen(s):
        rows.append([Btn(_('🧹 Очистить выбранное'), callback_data=f"cl:{key(name)}:go")])
    rows.append([Btn(_('🔄 Пересчитать'), callback_data=f"cl:{key(name)}:s:e")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def confirm_text(s: dict, label: str) -> str:
    what = "\n".join(f"  • {_(TITLES[c])} — {checks.fmt_bytes(s['scan'][c]['bytes'])}" for c in chosen(s))
    return _('🧹 <b>Очистить на {name}?</b>\n'
             '{what}\n'
             'Освободится ≈ {size}. Удаляется то, что найдётся заново в момент очистки; резервные копии ботов '
             'не трогаются.', name=html.escape(label), what=what, size=checks.fmt_bytes(total(s)))


def describe(arg: str) -> str:
    cats = [c for c in arg.split(",") if c in CATS]
    if not cats:
        return _('очистка места')
    return _('очистка: {what}', what=", ".join(_(SHORT[c]) for c in cats))


def valid(arg: str) -> bool:
    cats = arg.split(",")
    return bool(arg) and len(set(cats)) == len(cats) and all(c in CATS for c in cats)


def result_text(ok: bool, out: str) -> str:
    """JSON-итог clean → «Освобождено: …» и строка на категорию; не JSON — как есть."""
    try:
        data = json.loads(out)
    except ValueError:
        return out
    if not isinstance(data, dict):
        return out
    lines = [_('Освобождено: {size}', size=checks.fmt_bytes(int(data.get("freed") or 0)))]
    for ln in data.get("lines") or []:
        cat, _sep, rest = str(ln).partition(": ")
        state, _sep, tail = rest.partition(" ")
        title = _(SHORT[cat]) if cat in SHORT else cat
        if state == "ok":
            lines.append(f"✅ {title}")
        else:
            lines.append(f"❌ {title}: {tail or state}"[:300])
    return "\n".join(lines)

"""«Бот замолчал»: контейнер или служба работает, но давно ничего не пишет в лог — похоже, что завис.

Включается для каждого бота отдельно, потому что многие боты молчат, когда ими никто не пользуется. В config.yaml:
    silence_alerts:
      bankinfo_bot-bot-1: 6        # свой сервер: имя контейнера или службы → часов тишины
      ovh:weather-bot: 12          # другой сервер: «имя сервера:имя»
    silence_check_min: 15          # как часто проверять

Контейнер это или служба, бот понимает сам: имя есть среди контейнеров сервера — контейнер, иначе служба systemd.
Время последней строки: свой контейнер — помощник `last-log`, своя служба — journalctl (группа systemd-journal),
другой сервер — агент v13 `lastlog`. Со старым помощником или агентом проверка молча пропускается.

Состояние STATE.silence: {«сервер:имя»: время последней строки, о которой уже написали}. Пишем один раз, а когда
в логе снова появились строки — «🔊 снова пишет в лог».
"""
from __future__ import annotations

import datetime as dt
import html
import re
import subprocess

from i18n import _

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@_.:-]{0,127}$")


def entries(cfg: dict) -> list[tuple[str, str, float]]:
    """[(сервер или «», имя, часов)] из silence_alerts. Неверные записи пропускаются."""
    raw = cfg.get("silence_alerts") or {}
    if not isinstance(raw, dict):
        return []
    out = []
    for key, hours in raw.items():
        server, _sep, name = str(key).rpartition(":") if ":" in str(key) else ("", "", str(key))
        try:
            h = float(hours)
        except (TypeError, ValueError):
            continue
        if h > 0 and NAME_RE.match(name):
            out.append((server, name, h))
    return out


def check_min(cfg: dict) -> int:
    try:
        return max(5, int(cfg.get("silence_check_min", 15)))
    except (TypeError, ValueError):
        return 15


def journal_last(name: str) -> float | None:
    """Время последней строки журнала службы на своём сервере."""
    try:
        r = subprocess.run(["journalctl", "-u", name, "-n", "1", "-o", "short-unix", "--no-pager", "-q"],
                           capture_output=True, text=True, timeout=30, errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    tok = (r.stdout.strip().split() or [""])[0]
    try:
        return float(tok) if r.returncode == 0 and re.fullmatch(r"\d+(\.\d+)?", tok) else None
    except ValueError:
        return None


def parse_ts(out: str) -> float | None:
    out = (out or "").strip()
    return float(out) if re.fullmatch(r"\d{9,11}(\.\d+)?", out) else None


def _ago(sec: float) -> str:
    h = sec / 3600
    return _('{n} ч', n=f"{h:.0f}") if h >= 2 else _('{n} мин', n=int(sec // 60))


def step(prev: dict | None, server_label: str, key: str, name: str, hours: float, last: float | None,
         now: float, tzinfo=None) -> tuple[dict, str | None]:
    """Новое состояние и текст сообщения (HTML) или None. last None — не узнали: ничего не меняем."""
    prev = dict(prev or {})
    if last is None:
        return prev, None
    told = prev.get(key)
    if now - last >= hours * 3600:
        if told is not None and told >= last:
            return prev, None  # уже писали про эту тишину
        prev[key] = last
        when = dt.datetime.fromtimestamp(last, tzinfo).strftime("%d.%m %H:%M")
        return prev, (f"<b>{html.escape(server_label)}</b>\n" +
                      _('🔇 {name} молчит уже {ago}: последняя строка лога {when}. Процесс работает, но, похоже, '
                        'ничего не делает — проверьте бота', name=html.escape(name), ago=_ago(now - last), when=when))
    if told is not None and last > told:
        prev.pop(key, None)
        return prev, f"<b>{html.escape(server_label)}</b>\n" + _('🔊 {name} снова пишет в лог', name=html.escape(name))
    return prev, None

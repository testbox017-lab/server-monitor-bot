"""Автообновления Ubuntu (unattended-upgrades) на всех серверах: включены ли, запускаются ли и без ошибок ли.

Свой сервер — помощник `uu-status` (лог /var/log/unattended-upgrades читает только root), другой — поле `uu`
в ответе агента v13. Со старым помощником или агентом сервер молча пропускается.

Пишем один раз на проблему (STATE.autoupd: {сервер: {ключ: текст}}), когда проблема ушла — ключ забываем:
    off        — выключены (APT::Periodic::Unattended-Upgrade "0" или таймер apt-daily-upgrade выключен)
    stale      — служба apt-daily-upgrade не отрабатывала дольше autoupd_max_days (3) дней
    err:ВРЕМЯ  — последний запуск закончился ошибкой (новый неудачный запуск — новое сообщение)

В config.yaml (необязательно):
    autoupd_alerts: true     # false — не следить
    autoupd_max_days: 3
"""
from __future__ import annotations

import datetime as dt
import html
import json

from i18n import _

DAY = 86400


def enabled(cfg: dict) -> bool:
    return cfg.get("autoupd_alerts", True) is not False


def max_days(cfg: dict) -> int:
    try:
        return max(1, int(cfg.get("autoupd_max_days", 3)))
    except (TypeError, ValueError):
        return 3


def parse(out: str) -> dict | None:
    """Ответ помощника uu-status. Не JSON (старый помощник, ошибка) — None."""
    try:
        data = json.loads(out)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _date(ts: float, tzinfo) -> str:
    return dt.datetime.fromtimestamp(ts, tzinfo).strftime("%d.%m %H:%M")


def problems(cfg: dict, st: dict | None, now: float, tzinfo=None) -> dict[str, str]:
    """{ключ: текст без имени сервера}."""
    if not st:
        return {}
    out: dict[str, str] = {}
    if st.get("enabled") is False or st.get("timer") is False:
        out["off"] = _('⚠️ Автообновления выключены: обновления безопасности сами не ставятся. Включить: '
                       '<code>sudo dpkg-reconfigure -plow unattended-upgrades</code>')
        return out
    last = st.get("last_run")
    days = max_days(cfg)
    if last and now - float(last) > days * DAY:
        out["stale"] = _('🩹 Автообновления не запускались {n} дн. (последний раз {d}). Проверьте таймер '
                         'apt-daily-upgrade.timer', n=int((now - float(last)) // DAY), d=_date(float(last), tzinfo))
    errors = [str(e) for e in st.get("errors") or []]
    result = st.get("result")
    if last and (errors or (result and result != "success")):
        why = errors[-1] if errors else _('итог службы: {r}', r=result)
        out[f"err:{int(float(last))}"] = _('❌ Автообновления {d} закончились с ошибкой: {why}',
                                           d=_date(float(last), tzinfo), why=why[:300])
    return out


def step(cfg: dict, prev: dict | None, server: str, st: dict | None, now: float,
         tzinfo=None) -> tuple[dict, list[str]]:
    """Новое состояние всех серверов и тексты для нового (уже с именем сервера, HTML)."""
    prev = dict(prev or {})
    if st is None:  # не знаем (старый помощник или агент, нет связи) — ничего не меняем
        return prev, []
    old = prev.get(server) or {}
    cur = problems(cfg, st, now, tzinfo)
    prev[server] = cur
    return prev, [f"<b>{html.escape(server)}</b>\n{t}" for k, t in cur.items() if k not in old]


def week_line(server: str, st: dict | None, now: float, tzinfo=None) -> str | None:
    """«ubuntu-cx33: 15.12 06:12, поставлено 3 пакета» для недельного отчёта."""
    if not st:
        return None
    if st.get("enabled") is False or st.get("timer") is False:
        return _('{s}: выключены', s=html.escape(server))
    last = st.get("last_run")
    if not last:
        return _('{s}: запусков ещё не было', s=html.escape(server))
    n = len(st.get("upgraded") or [])
    tail = _(', поставлено пакетов: {n}', n=n) if n else ""
    bad = " ❌" if st.get("errors") or (st.get("result") and st.get("result") != "success") else ""
    return _('{s}: последний запуск {d}', s=html.escape(server), d=_date(float(last), tzinfo)) + tail + bad

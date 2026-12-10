"""Тревоги по Hetzner Cloud API: сервер проекта не работает (статус не running) и израсходован трафик тарифа.

Работает с тем же токеном только на чтение, что и «💰 Оплата» (billing.hetzner_token). Бот видит серверы
проекта со стороны Hetzner: выключенный или зависший в rescue сервер заметен, даже если агента на нём нет.
Свой сервер бот так не увидит выключенным (бот на нём же) — для этого heartbeat_url.

В config.yaml (всё необязательно):
    hetzner_alerts: true              # false — выключить
    hetzner_alerts_interval_min: 5    # как часто спрашивать API
    hetzner_traffic_pct: [80, 100]    # пороги исходящего трафика за месяц, % от включённого в тариф; [] — не следить
    hetzner_alerts_ignore: [имя]      # серверы, которые выключены нарочно (запасные)

Состояние (STATE.hetzner_watch): {"active": {ключ: текст}, "pending": {ключ: опросов подряд}}.
Ключи: «status:ID» и «traffic:ID:порог».
"""
from __future__ import annotations

import billing
from i18n import _

DEFAULT_TRAFFIC = (80, 100)
STATUS_CONFIRM = 2  # столько опросов подряд не running — тревога: перезагрузка или смена тарифа не шумят


def enabled(cfg: dict) -> bool:
    return bool(billing.configured(cfg)["hetzner"]) and cfg.get("hetzner_alerts", True) is not False


def interval_min(cfg: dict) -> int:
    try:
        return max(1, int(cfg.get("hetzner_alerts_interval_min", 5)))
    except (TypeError, ValueError):
        return 5


def traffic_levels(cfg: dict) -> list[int]:
    raw = cfg.get("hetzner_traffic_pct", DEFAULT_TRAFFIC)
    if raw is None or raw is False:
        return []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]
    out = set()
    for v in raw:
        try:
            p = int(v)
        except (TypeError, ValueError):
            continue
        if 0 < p <= 1000:
            out.add(p)
    return sorted(out)


def ignored(cfg: dict) -> set[str]:
    return {str(x) for x in cfg.get("hetzner_alerts_ignore") or []}


def fetch(token: str, get=None) -> list[dict]:
    """Серверы проекта. get(path) -> dict подменяется в тестах."""
    if get is None:
        def get(path):
            return billing.http_json("GET", f"{billing.HETZNER_API}/{path}", {"Authorization": f"Bearer {token}"})
    return get("servers?per_page=50").get("servers") or []


def _name(s: dict) -> str:
    return str(s.get("name") or s.get("id"))


def problems(cfg: dict, servers: list[dict]) -> dict[str, str]:
    """Что сейчас не так: {ключ: текст}. По трафику — только самый высокий пройденный порог."""
    skip = ignored(cfg)
    levels = traffic_levels(cfg)
    out: dict[str, str] = {}
    for s in servers:
        name = _name(s)
        if name in skip:
            continue
        sid = s.get("id")
        status = s.get("status") or "unknown"
        if status != "running":
            out[f"status:{sid}"] = _('🔴 Hetzner: сервер {name} не работает, статус {status}',
                                     name=name, status=status)
        incl, used = billing.num(s.get("included_traffic")), billing.num(s.get("outgoing_traffic"))
        if incl > 0 and levels:
            pct = used / incl * 100
            hit = [p for p in levels if pct >= p]
            if hit:
                p = hit[-1]
                text = _('📶 Hetzner: сервер {name} израсходовал {pct}% трафика тарифа за месяц ({used} из {incl})',
                         name=name, pct=f"{pct:.0f}", used=billing.gb(used), incl=billing.gb(incl))
                if p >= 100:
                    text += _('. Дальше исходящий трафик платный')
                out[f"traffic:{sid}:{p}"] = text
    return out


def step(cfg: dict, prev: dict | None, servers: list[dict]) -> tuple[dict, list[tuple[str, str, bool]]]:
    """Новое состояние и сообщения [(ключ, текст, критично)]. Критично — сервер не работает."""
    prev = prev or {}
    active: dict[str, str] = dict(prev.get("active") or {})
    pending: dict[str, int] = dict(prev.get("pending") or {})
    cur = problems(cfg, servers)
    by_id = {str(s.get("id")): s for s in servers}
    msgs: list[tuple[str, str, bool]] = []

    new_pending: dict[str, int] = {}
    for key, text in cur.items():
        if key in active:
            active[key] = text
            continue
        if key.startswith("status:"):
            n = pending.get(key, 0) + 1
            if n < STATUS_CONFIRM:
                new_pending[key] = n
                continue
        active[key] = text
        msgs.append((key, text, key.startswith("status:")))

    for key in [k for k in active if k not in cur]:
        active.pop(key)
        if not key.startswith("status:"):
            continue  # трафик: порог сменился или месяц начался заново — писать не о чем
        s = by_id.get(key.split(":", 1)[1])
        if s and s.get("status") == "running" and _name(s) not in ignored(cfg):
            msgs.append((key, _('✅ Hetzner: сервер {name} снова работает', name=_name(s)), False))
    return {"active": active, "pending": new_pending}, msgs


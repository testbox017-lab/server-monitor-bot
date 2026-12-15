"""Тревоги по Hetzner Cloud API: сервер проекта не работает (статус не running) и израсходован трафик тарифа.

Работает с тем же токеном только на чтение, что и «💰 Оплата» (billing.hetzner_token). Бот видит серверы
проекта со стороны Hetzner: выключенный или зависший в rescue сервер заметен, даже если агента на нём нет.
Свой сервер бот так не увидит выключенным (бот на нём же) — для этого heartbeat_url.

В config.yaml (всё необязательно):
    hetzner_alerts: true              # false — выключить
    hetzner_alerts_interval_min: 5    # как часто спрашивать API
    hetzner_traffic_pct: [80, 100]    # пороги исходящего трафика за месяц, % от включённого в тариф; [] — не следить
    hetzner_alerts_ignore: [имя]      # серверы, которые выключены нарочно (запасные)
    hetzner_protection_alert: true    # у сервера выключена защита от удаления — сказать один раз
    hetzner_actions_alert: true       # с сервером что-то сделали через панель или API (перезагрузка, rebuild…)
    hetzner_snapshot_days: 30         # снимок старше — напомнить один раз (платный); 0 — не следить

Состояние (STATE.hetzner_watch): {"active": {ключ: текст}, "pending": {ключ: опросов подряд},
"notes": {ключ: текст}, "last_action": id}. Ключи active: «status:ID» и «traffic:ID:порог»; notes: «protect:ID»,
«snap:ID» — пишем один раз, пока не исправят; last_action — последнее уже показанное действие Hetzner.
"""
from __future__ import annotations

import datetime as dt

import billing
from i18n import N_, _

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
    return {**prev, "active": active, "pending": new_pending}, msgs


# ---------- Защита, снимки, действия ----------

# Действия Hetzner, о которых стоит знать. Критичные (громко и ночью) — то, чем пользуются при взломе аккаунта.
ACTION_NAMES = {
    "reboot": N_('перезагрузка'), "reset": N_('жёсткий сброс (reset)'), "shutdown": N_('выключение'),
    "poweroff": N_('выключение питания'), "poweron": N_('включение'), "rebuild": N_('переустановка системы (rebuild)'),
    "change_type": N_('смена тарифа'), "reset_password": N_('сброс пароля root'),
    "enable_rescue": N_('включён режим rescue'), "disable_rescue": N_('выключен режим rescue'),
    "create_image": N_('снимок сервера'), "attach_iso": N_('подключён ISO-образ'), "detach_iso": N_('отключён ISO-образ'),
    "change_protection": N_('изменена защита от удаления'), "enable_backup": N_('включены бэкапы Hetzner'),
    "disable_backup": N_('выключены бэкапы Hetzner'), "change_dns_ptr": N_('изменена обратная DNS-запись'),
    "request_console": N_('открыта консоль в браузере'),
}
CRITICAL_ACTIONS = {"rebuild", "reset_password", "enable_rescue", "attach_iso", "change_protection", "request_console"}


def snapshot_days(cfg: dict) -> int:
    try:
        return max(0, int(cfg.get("hetzner_snapshot_days", 30)))
    except (TypeError, ValueError):
        return 30


def actions_on(cfg: dict) -> bool:
    return cfg.get("hetzner_actions_alert", True) is not False


def fetch_extra(token: str, cfg: dict, servers: list[dict], get=None) -> dict:
    """Снимки проекта и последние действия по каждому серверу (по запросу на сервер)."""
    if get is None:
        def get(path):
            return billing.http_json("GET", f"{billing.HETZNER_API}/{path}", {"Authorization": f"Bearer {token}"})
    out: dict = {"images": [], "actions": {}}
    if snapshot_days(cfg):
        out["images"] = get("images?type=snapshot&per_page=50").get("images") or []
    if actions_on(cfg):
        skip = ignored(cfg)
        for s in servers:
            if _name(s) not in skip and s.get("id") is not None:
                out["actions"][str(s["id"])] = get(f"servers/{s['id']}/actions?sort=id:desc&per_page=25").get("actions") or []
    return out


def _ts(iso) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def notes(cfg: dict, servers: list[dict], images: list[dict], now: float) -> dict[str, str]:
    """Что сказать один раз: выключенная защита от удаления, старые (платные) снимки."""
    out: dict[str, str] = {}
    skip = ignored(cfg)
    if cfg.get("hetzner_protection_alert", True) is not False:
        for s in servers:
            if _name(s) in skip:
                continue
            if not (s.get("protection") or {}).get("delete", True):
                out[f"protect:{s.get('id')}"] = _('🔓 Hetzner: у сервера {name} выключена защита от удаления и '
                                                  'переустановки. Включить: Cloud Console → сервер → Protection',
                                                  name=_name(s))
    days = snapshot_days(cfg)
    for im in images if days else []:
        created = _ts(im.get("created"))
        if created is None:
            continue
        age = int((now - created) // 86400)
        if age >= days:
            src = (im.get("created_from") or {}).get("name")
            out[f"snap:{im.get('id')}"] = _('📸 Hetzner: снимку «{desc}» уже {n} дн. ({size}). Снимки платные: если он '
                                            'не нужен, удалите в Cloud Console → Snapshots',
                                            desc=str(im.get("description") or src or im.get("id")), n=age,
                                            size=_('{v:.1f} ГБ', v=billing.num(im.get("image_size"))))
    return out


def action_text(server: str, a: dict, tzinfo) -> str:
    cmd = str(a.get("command") or "?")
    what = _(ACTION_NAMES[cmd]) if cmd in ACTION_NAMES else cmd
    ts = _ts(a.get("started"))
    when = dt.datetime.fromtimestamp(ts, tzinfo).strftime("%d.%m %H:%M") if ts else "?"
    text = _('☁️ Hetzner: {name} — {what} ({when}). Если это были не вы — смените пароль и токены Hetzner',
             name=server, what=what, when=when)
    if a.get("status") == "error":
        text += _(' · завершилось ошибкой')
    return text


def extra_step(cfg: dict, prev: dict | None, servers: list[dict], extra: dict, now: float,
               tzinfo=None) -> tuple[dict, list[tuple[str, str, bool]]]:
    """Защита, снимки, действия. Сообщения [(ключ, текст, критично)]; при первом опросе старые действия молча."""
    prev = dict(prev or {})
    old = dict(prev.get("notes") or {})
    cur = notes(cfg, servers, extra.get("images") or [], now)
    msgs = [(k, t, False) for k, t in cur.items() if k not in old]
    prev["notes"] = cur
    names = {str(s.get("id")): _name(s) for s in servers}
    acts = [(int(a["id"]), sid, a) for sid, lst in (extra.get("actions") or {}).items() for a in lst
            if isinstance(a, dict) and str(a.get("id", "")).isdigit()]
    last = prev.get("last_action")
    if acts:
        top = max(i for i, _s, _a in acts)
        if last is not None:
            for i, sid, a in sorted(acts, key=lambda x: x[0]):
                if i > int(last):
                    msgs.append((f"action:{i}", action_text(names.get(sid, sid), a, tzinfo),
                                 a.get("command") in CRITICAL_ACTIONS))
            top = max(top, int(last))
        prev["last_action"] = top
    elif last is None and actions_on(cfg):
        prev["last_action"] = 0
    return prev, msgs


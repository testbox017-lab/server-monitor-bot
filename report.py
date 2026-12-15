"""Отчёт о состоянии серверов за сутки, неделю, месяц или конкретную дату — для своего сервера и для всех
из remote_servers. То же, что проверка «вручную»: аптайм и перезагрузки, нагрузка, память, диск, упавшие
службы, контейнеры и их перезапуски, ошибки в логах, входы и баны, часы, обновления, бэкапы, деплои
и на что обратить внимание.

Откуда данные:
- нагрузка, память, диск, трафик — история метрик (history.History, 32 дня поминутно) и дневные итоги
  (таблица daily, 400 дней), чтобы отчёт за старую дату был и после того, как поминутные точки удалены;
- инциденты и события — журнал инцидентов (incidents.Incidents, 180 дней);
- состояние, которого нет в истории (службы, контейнеры, обновления, бэкапы, баны, часы, время загрузки,
  счётчик неудачных входов) — снимки раз в час (таблица snap): все за 14 дней, дальше последний за день.
Обе таблицы лежат в metrics.db, поэтому попадают в копию бота.
"""
from __future__ import annotations

import html
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from i18n import N_, _

DAY = 86400
PERIODS = {"d": DAY, "w": 7 * DAY, "m": 30 * DAY}
PERIOD_TITLES = {"d": N_('📋 <b>Отчёт за сутки</b>'), "w": N_('📋 <b>Отчёт за неделю</b>'),
                 "m": N_('📋 <b>Отчёт за месяц</b>')}
SNAP_EVERY = 3600
SNAP_FULL_DAYS = 14      # столько дней храним все снимки, дальше — последний за день
KEEP_DAYS = 400          # снимки и дневные итоги
MAX_BACK_DAYS = 400      # дальше в календаре не листаем
LIVE_SLACK = 120         # период кончается «сейчас» — берём живое состояние, а не снимок
REMOTE_FRESH = 600       # ответ агента старше — снимок другого сервера не пишем
MSG_MAX = 4000           # Telegram режет сообщения длиннее 4096
WEEKDAYS = (N_('Пн'), N_('Вт'), N_('Ср'), N_('Чт'), N_('Пт'), N_('Сб'), N_('Вс'))

_lock = threading.Lock()


# ---------- хранение ----------

class Store:
    def __init__(self, path: Path):
        self.path = path
        self._last_cleanup = 0.0
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS snap (server TEXT NOT NULL, ts INTEGER NOT NULL, "
                      "day TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, ts))")
            c.execute("CREATE TABLE IF NOT EXISTS daily (server TEXT NOT NULL, day TEXT NOT NULL, "
                      "data TEXT NOT NULL, PRIMARY KEY (server, day))")

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.path, timeout=10)
        try:
            with c:
                yield c
        finally:
            c.close()

    def add_snapshot(self, server: str, snap: dict, now: float, tzinfo) -> None:
        day = datetime.fromtimestamp(now, tzinfo).strftime("%Y-%m-%d")
        with _lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO snap VALUES (?,?,?,?)",
                      (server, int(now), day, json.dumps(snap, ensure_ascii=False)))

    def snapshots(self, server: str, since: float, until: float) -> list[tuple[int, dict]]:
        with _lock, self._conn() as c:
            rows = c.execute("SELECT ts, data FROM snap WHERE server = ? AND ts >= ? AND ts <= ? ORDER BY ts",
                             (server, int(since), int(until))).fetchall()
        return [(ts, _load(d)) for ts, d in rows]

    def snapshot_before(self, server: str, ts: float) -> tuple[int, dict] | None:
        with _lock, self._conn() as c:
            row = c.execute("SELECT ts, data FROM snap WHERE server = ? AND ts <= ? ORDER BY ts DESC LIMIT 1",
                            (server, int(ts))).fetchone()
        return (row[0], _load(row[1])) if row else None

    def first_snapshot(self) -> int | None:
        with _lock, self._conn() as c:
            row = c.execute("SELECT MIN(ts) FROM snap").fetchone()
        return row[0] if row and row[0] is not None else None

    def set_daily(self, server: str, day: str, stats: dict) -> None:
        with _lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO daily VALUES (?,?,?)", (server, day, json.dumps(stats)))

    def daily(self, server: str, day: str) -> dict | None:
        with _lock, self._conn() as c:
            row = c.execute("SELECT data FROM daily WHERE server = ? AND day = ?", (server, day)).fetchone()
        return _load(row[0]) if row else None

    def daily_days(self, server: str) -> set[str]:
        with _lock, self._conn() as c:
            return {r[0] for r in c.execute("SELECT day FROM daily WHERE server = ?", (server,))}

    def cleanup(self, now: float, tzinfo, force: bool = False) -> None:
        if not force and now - self._last_cleanup < DAY:
            return
        self._last_cleanup = now
        old = datetime.fromtimestamp(now - KEEP_DAYS * DAY, tzinfo).strftime("%Y-%m-%d")
        with _lock, self._conn() as c:
            c.execute("DELETE FROM snap WHERE ts < ?", (int(now - KEEP_DAYS * DAY),))
            c.execute("DELETE FROM daily WHERE day < ?", (old,))
            # старше 14 дней — только последний снимок дня
            c.execute("DELETE FROM snap WHERE ts < ? AND ts NOT IN "
                      "(SELECT MAX(ts) FROM snap GROUP BY server, day)", (int(now - SNAP_FULL_DAYS * DAY),))


def _load(text: str) -> dict:
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


# ---------- снимки состояния ----------

def _bak(st: dict, now: float) -> dict:
    newest = st.get("newest")
    age = (now - newest[2]) / 3600 if newest else None
    limit = st.get("max_age_h")
    bad = (not st.get("exists")) or (limit and (age is None or age > limit))
    return {"path": str(st.get("path")), "age_h": age, "max_age_h": limit, "bad": bool(bad)}


def local_snapshot(cfg: dict, state, data_dir: Path | None, now: float | None = None, banned_fn=None,
                   watched_fn=None, offsite_fn=None) -> dict:
    """Состояние своего сервера сейчас. Каждая часть — по возможности: что не узнать, то None."""
    import backups
    import checks
    import pkgupdates
    now = now or time.time()
    snap: dict = {}
    s = checks.LAST_SAMPLE
    if s:
        snap["boot"] = now - float(s.get("uptime") or 0) if s.get("uptime") else None
        snap["load"] = list(s["load"]) if s.get("load") else None
        snap["ram"] = s["ram"].percent if s.get("ram") is not None else None
        snap["disks"] = {p: [d.percent, d.free] for p, d in (s.get("disks") or {}).items()}
    try:
        units = checks.failed_units()
        snap["failed"] = None if units is None else [u for u in units if not checks.failed_ignored(
            u, cfg, [str(x) for x in cfg.get("services") or []])]
    except Exception:
        snap["failed"] = None
    try:
        snap["services"] = {svc: checks.service_state(svc) for svc in cfg.get("services") or []}
    except Exception:
        pass
    names = checks.watched_containers(cfg, state)
    if names:
        states = checks.container_states()
        if states is not None:
            info = checks.container_info(names)
            snap["ctrs"] = {n: {"state": states.get(n, "not found"), "health": (info.get(n) or {}).get("health") or "",
                                "restarts": (info.get(n) or {}).get("restarts")} for n in names}
    snap["ntp"] = checks.time_synced()
    if cfg.get("update_alerts", True):
        pkgs = pkgupdates.cached(6 * 3600)
        if pkgs is not None:
            snap["upd"] = {"n": len(pkgs), "sec": sum(bool(p.security) for p in pkgs),
                           "held": sum(bool(p.held) for p in pkgs)}
    snap["reboot"] = pkgupdates.reboot_info() is not None
    if banned_fn is not None:
        ips = banned_fn()
        snap["banned"] = len(ips) if ips is not None else None
    statuses = []
    if data_dir is not None and cfg.get("backup_time"):
        statuses.append(backups.own_status(cfg, Path(data_dir)))
    statuses += (watched_fn or backups.watched_status)(now) or []
    snap["baks"] = [_bak(st, now) for st in statuses if st.get("max_age_h")]
    off = (offsite_fn or backups.offsite_status)()
    snap["pc_age_h"] = (now - off["ts"]) / 3600 if off else None
    snap["ssh_fail"] = int((getattr(state, "ssh_fail_total", None) or {}).get("", 0))
    return snap


def remote_snapshot(name: str, cfg: dict, state, now: float | None = None) -> dict | None:
    """Состояние другого сервера по последнему ответу агента. None — свежего ответа нет."""
    import checks
    import remote
    now = now or time.time()
    with remote._lock:
        last = remote.LAST.get(name)
    if not last or now - last.get("ts", 0) > REMOTE_FRESH:
        return None
    d = last.get("data") or {}
    srv = remote.server(name, cfg) or {}
    snap: dict = {"boot": (d.get("time") or now) - float(d.get("uptime") or 0) if d.get("uptime") else None,
                  "load": d.get("load"), "ram": (d.get("ram") or {}).get("percent"),
                  "disks": {p: [x.get("percent"), x.get("free")] for p, x in (d.get("disks") or {}).items()},
                  "services": d.get("services") or {}, "ntp": d.get("ntp_synced"),
                  "reboot": bool(d.get("reboot_required"))}
    if isinstance(d.get("failed_units"), list):
        ign = srv.get("failed_units_ignore")
        ign_cfg = {"failed_units_ignore": ign} if ign is not None else cfg
        snap["failed"] = [str(u) for u in d["failed_units"] if not checks.failed_ignored(
            str(u), ign_cfg, [str(x) for x in srv.get("services") or []])]
    if d.get("containers") is not None:
        ctrs = d["containers"]
        snap["ctrs"] = {c: {"state": (ctrs.get(c) or {}).get("state") or "not-found",
                            "health": (ctrs.get(c) or {}).get("health") or "",
                            "restarts": (ctrs.get(c) or {}).get("restarts")}
                        for c in remote.watched_containers(srv, d)}
    pkgs = (remote.UPDATES.get(name) or {}).get("pkgs")
    if pkgs is not None:
        snap["upd"] = {"n": len(pkgs), "sec": sum(bool(p.get("security")) for p in pkgs),
                       "held": sum(bool(p.get("held")) for p in pkgs)}
    f2b = d.get("fail2ban")
    if isinstance(f2b, dict):
        snap["banned"] = sum(int(j.get("banned", 0)) for j in f2b.values())
        snap["f2b_total"] = sum(int(j.get("total", 0)) for j in f2b.values())
    snap["baks"] = [_bak(st, now) for st in d.get("backups") or [] if isinstance(st, dict) and st.get("max_age_h")]
    off = d.get("offsite")
    snap["pc_age_h"] = (now - off["ts"]) / 3600 if isinstance(off, dict) and off.get("ts") else None
    snap["ssh_fail"] = int((getattr(state, "ssh_fail_total", None) or {}).get(name, 0))
    return snap


# ---------- метрики ----------

def metric_stats(rows: list[tuple]) -> dict | None:
    """Итоги по точкам истории (ts, cpu, ram, disk, rx, tx, load)."""
    from history import _traffic
    if not rows:
        return None
    cpu = [r for r in rows if r[1] is not None]
    ram = [r for r in rows if r[2] is not None]
    load = [r for r in rows if r[6] is not None]
    disk = [r[3] for r in rows if r[3] is not None]
    rx, tx = _traffic(rows)
    out = {"points": len(rows), "first": rows[0][0], "last": rows[-1][0], "rx": rx, "tx": tx}
    if cpu:
        top = max(cpu, key=lambda r: r[1])
        out.update(cpu_avg=sum(r[1] for r in cpu) / len(cpu), cpu_max=top[1], cpu_max_ts=top[0])
    if ram:
        top = max(ram, key=lambda r: r[2])
        out.update(ram_avg=sum(r[2] for r in ram) / len(ram), ram_max=top[2], ram_max_ts=top[0])
    if load:
        top = max(load, key=lambda r: r[6])
        out.update(load_max=top[6], load_max_ts=top[0])
    if disk:
        out.update(disk_from=disk[0], disk_to=disk[-1], disk_max=max(disk))
    return out


def day_bounds(day: date, tzinfo) -> tuple[float, float]:
    start = datetime(day.year, day.month, day.day, tzinfo=tzinfo)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def aggregate_days(store: Store, server: str, hist, tzinfo, now: float, days: int = 31) -> None:
    """Дневные итоги метрик: сегодня и вчера пересчитываем всегда, более ранние — если их ещё нет."""
    if hist is None:
        return
    have = store.daily_days(server)
    today = datetime.fromtimestamp(now, tzinfo).date()
    for i in range(days):
        d = today - timedelta(days=i)
        key = d.isoformat()
        if i > 1 and key in have:
            continue
        since, until = day_bounds(d, tzinfo)
        st = metric_stats(hist.rows(since, until - 1))
        if st:
            store.set_daily(server, key, st)


def record(store: Store, cfg: dict, state, hist, data_dir: Path | None, now: float | None = None,
           banned_fn=None) -> None:
    """Раз в час: снимки всех серверов и дневные итоги метрик."""
    import checks
    import remote
    now = now or time.time()
    tzinfo = checks.tz(cfg)
    store.add_snapshot("", local_snapshot(cfg, state, data_dir, now, banned_fn), now, tzinfo)
    aggregate_days(store, "", hist, tzinfo, now)
    for srv in remote.servers(cfg):
        name = srv["name"]
        snap = remote_snapshot(name, cfg, state, now)
        if snap is not None:
            store.add_snapshot(name, snap, now, tzinfo)
        aggregate_days(store, name, remote.history(name, data_dir), tzinfo, now)
    store.cleanup(now, tzinfo)


# ---------- период ----------

def parse_date(text: str, today: date) -> date | None:
    """«2026-11-25», «25.11.2026», «25.11» (этот год; если такая дата ещё не наступила — прошлый)."""
    t = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y%m%d", "%d.%m.%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    try:
        d = datetime.strptime(f"{t}.{today.year}", "%d.%m.%Y").date()
    except ValueError:
        return None
    return d.replace(year=d.year - 1) if d > today else d


def month_bounds(today: date, tzinfo) -> tuple[float, float]:
    """(начало этого месяца, начало прошлого) в часовом поясе бота."""
    first = date(today.year, today.month, 1)
    prev = date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1)
    return day_bounds(first, tzinfo)[0], day_bounds(prev, tzinfo)[0]


def bounds(kind: str, cfg: dict, now: float, day: date | None = None) -> tuple[float, float, str]:
    """(начало, конец, заголовок). kind: d, w, m или date (тогда day)."""
    import checks
    tzinfo = checks.tz(cfg)
    if kind == "date" and day is not None:
        since, until = day_bounds(day, tzinfo)
        return since, min(until, now), _('📋 <b>Отчёт за {d}</b>', d=day.strftime("%d.%m.%Y"))
    if kind == "pm":  # прошлый календарный месяц — для отчёта 1-го числа
        first, prev = month_bounds(datetime.fromtimestamp(now, tzinfo).date(), tzinfo)
        return prev, min(first, now), _('📋 <b>Отчёт за месяц {m}</b>', m=datetime.fromtimestamp(prev, tzinfo).strftime("%m.%Y"))
    return now - PERIODS[kind], now, _(PERIOD_TITLES[kind])


# ---------- текст ----------

def _local(cfg: dict, ts: float, fmt: str = "%d.%m %H:%M") -> str:
    import checks
    return datetime.fromtimestamp(ts, checks.tz(cfg)).strftime(fmt)


def _own(key: str, server: str) -> str | None:
    """Ключ инцидента/события этого сервера без префикса; None — чужой."""
    if server:
        return key[len(server) + 1:] if key.startswith(server + "|") else None
    return None if "|" in key else key


def _name_of(key: str) -> str:
    return key.split(":", 1)[1] if ":" in key else key


def _counts(items: list[str]) -> str:
    c: dict[str, int] = {}
    for x in items:
        c[x] = c.get(x, 0) + 1
    return ", ".join(f"{html.escape(k)} — {n}" for k, n in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:8])


def _boots(snaps: list[dict], since: float, until: float) -> list[float]:
    out: list[float] = []
    for s in snaps:
        b = s.get("boot")
        if isinstance(b, (int, float)) and since <= b <= until and not any(abs(b - x) < 300 for x in out):
            out.append(b)
    return sorted(out)


def _diff(start: dict | None, end: dict | None, key: str) -> int | None:
    if not start or not end or start.get(key) is None or end.get(key) is None:
        return None
    d = int(end[key]) - int(start[key])
    return d if d >= 0 else int(end[key])  # счётчик сбросился (перезапуск fail2ban) — хотя бы то, что после


def server_section(cfg: dict, label: str, server: str, since: float, until: float, now: float, *,
                   inc, hist=None, store: Store | None = None, live: dict | None = None,
                   ssh_daily: dict | None = None) -> str:
    """Раздел отчёта одного сервера. server — «» для своего или имя из remote_servers.
    live — состояние сейчас (если период кончается сейчас), иначе берём снимок на конец периода."""
    import checks
    import incidents
    fd = checks.fmt_duration
    lines = [f"🖥 <b>{html.escape(label)}</b>"]
    attention: list[str] = []
    is_live = live is not None

    # состояние на конец периода и в начале (для счётчиков)
    end_snap, end_ts = live, now
    if end_snap is None and store is not None:
        got = store.snapshot_before(server, until)
        if got and got[0] >= since - DAY:
            end_ts, end_snap = got
    period_snaps = [s for __, s in store.snapshots(server, since, until)] if store is not None else []
    start_snap = None
    if store is not None:
        got = store.snapshot_before(server, since)
        start_snap = got[1] if got else (period_snaps[0] if period_snaps else None)

    # аптайм и перезагрузки
    if end_snap and end_snap.get("boot"):
        ref = now if is_live else end_ts
        lines.append(_('⏱ Аптайм: {up} (загружен {t})', up=fd(max(0, ref - end_snap["boot"])),
                       t=_local(cfg, end_snap["boot"])))
    boots = _boots(period_snaps + ([end_snap] if end_snap else []), since, until)
    if boots:
        lines.append(_('🔄 Перезагрузки: {n} ({t})', n=len(boots), t=", ".join(_local(cfg, b) for b in boots)))

    # нагрузка
    st = metric_stats(hist.rows(since, until)) if hist is not None else None
    if (not st or st["points"] < 2) and store is not None and until - since <= DAY + 3600:
        st = store.daily(server, datetime.fromtimestamp(since + 1, checks.tz(cfg)).date().isoformat()) or st
    if st:
        if st.get("cpu_avg") is not None:
            lines.append(_('🧠 CPU: в среднем {avg:.0f}%, пик {mx:.0f}% ({t})',
                           avg=st["cpu_avg"], mx=st["cpu_max"], t=_local(cfg, st["cpu_max_ts"])))
        if st.get("load_max") is not None:
            now_load = ""
            if is_live and end_snap and end_snap.get("load"):
                now_load = _(', сейчас {v}', v=" / ".join(f"{x:.2f}" for x in end_snap["load"]))
            lines.append(_('📈 Load avg: пик {mx:.2f} ({t}){now}',
                           mx=st["load_max"], t=_local(cfg, st["load_max_ts"]), now=now_load))
        if st.get("ram_avg") is not None:
            lines.append(_('💾 RAM: в среднем {avg:.0f}%, пик {mx:.0f}% ({t})',
                           avg=st["ram_avg"], mx=st["ram_max"], t=_local(cfg, st["ram_max_ts"])))
            ram_th = (cfg.get("thresholds") or {}).get("ram")
            if ram_th and st["ram_max"] >= ram_th:
                attention.append(_('память доходила до {v:.0f}% (порог {th}%)', v=st["ram_max"], th=ram_th))
        if st.get("disk_from") is not None:
            lines.append(_('🗄 Диск /: {a:.1f}% → {b:.1f}%', a=st["disk_from"], b=st["disk_to"]))
        lines.append(_('🌐 Трафик ↓ {rx} ↑ {tx}', rx=checks.fmt_bytes(st["rx"]), tx=checks.fmt_bytes(st["tx"])))
        if st["first"] > since + 3600:
            lines.append(_('ℹ️ Метрики есть только с {t}', t=_local(cfg, st["first"])))
    else:
        lines.append(_('📊 Метрик за этот период нет'))
    disk_th = (cfg.get("thresholds") or {}).get("disk") or 90
    for path, v in ((end_snap or {}).get("disks") or {}).items():
        if isinstance(v, list) and v and v[0] is not None:
            if v[0] >= disk_th - 10:
                attention.append(_('диск {p} заполнен на {v:.0f}%', p=html.escape(path), v=v[0]))
            if path != "/" or not st or st.get("disk_from") is None:
                lines.append(_('🗄 Диск {p}: {v:.0f}% (свободно {free})', p=html.escape(path), v=v[0],
                               free=checks.fmt_bytes(v[1] or 0)))
    if is_live and hist is not None and hasattr(hist, "disk_trend"):
        t = hist.disk_trend(now)
        if t is None:
            lines.append(_('🔮 Прогноз: место на диске / не убывает'))
        else:
            lines.append(_('🔮 Прогноз: диск / заполнится примерно через {d:.0f} дн. (+{v:.1f}% в сутки)',
                           d=max(t[0], 1), v=t[1]))
            if t[0] < 60:
                attention.append(_('диск заполнится примерно через {d:.0f} дн.', d=t[0]))

    # инциденты
    allrows = [(k, t, s, e) for k, t, s, e in inc.between(since, until) if _own(k, server) is not None]
    rows = [r for r in allrows if not incidents.planned(r[1])]
    by_key = incidents.downtime_by_key([(_own(k, server), t, s, e) for k, t, s, e in rows], since, until)
    if rows:
        total = sum(v[1] for v in by_key.values())
        lines.append(_('🚨 Инцидентов: {n}, в сумме {d}', n=len(rows), d=fd(max(total, 60))))
        for k, (n, dur) in sorted(by_key.items(), key=lambda x: -x[1][1])[:6]:
            lines.append(_('  • {k}: {n} раз, {d}', k=html.escape(checks.key_label(k)), n=n, d=fd(max(dur, 60))))
        if "down" in by_key:
            attention.append(_('сервер был недоступен: {d}', d=fd(max(by_key["down"][1], 60))))
    else:
        lines.append(_('✅ Инцидентов не было'))
    if is_live:
        still = [_own(k, server) for k, *__, e in allrows if e is None]
        if still:
            attention.append(_('не решено сейчас: {v}', v=", ".join(html.escape(checks.key_label(k)) for k in still)))

    # службы
    failed_keys = sorted({_own(k, server)[7:] for k, *__ in rows if _own(k, server).startswith("failed:")})
    failed_now = (end_snap or {}).get("failed")
    svcs = (end_snap or {}).get("services") or {}
    bad_svcs = [s for s, v in svcs.items() if v != "running"]
    if failed_now is None and not svcs:
        if failed_keys:
            lines.append(_('⚙️ Падали службы: {v}', v=html.escape(", ".join(failed_keys))))
    else:
        if failed_now or bad_svcs:
            lines.append(_('⚙️ ❌ Службы не работают: {v}', v=html.escape(", ".join((failed_now or []) + bad_svcs))))
            attention.append(_('службы не работают: {v}', v=html.escape(", ".join((failed_now or []) + bad_svcs))))
        else:
            lines.append(_('⚙️ Службы: все работают, упавших (failed) нет'))
        if failed_keys:
            lines.append(_('  За период падали: {v}', v=html.escape(", ".join(failed_keys))))

    # события
    events = [(_own(k, server), t or "", s) for k, t, s, __ in inc.between(since, until, "event")
              if _own(k, server) is not None]
    restarts = [_name_of(k) for k, t, __ in events if t.startswith("🔁")]
    deploys = [_name_of(k) for k, t, __ in events if t.startswith("🚀")]
    logerr = [_name_of(k) for k, t, __ in events if t.startswith("⚠️") and k.startswith(("log:", "slog:"))]
    neterr = [_name_of(k) for k, t, __ in events if t.startswith("🌐") and k.startswith(("log:", "slog:"))]
    logins = [t for k, t, __ in events if t.startswith("🔐")]
    brute = [t for k, t, __ in events if t.startswith("🛡")]
    autoban = sum(t.count(";") + 1 for k, t, __ in events if t.startswith("🚫"))
    ports = [t for k, t, __ in events if t.startswith("🚪")]
    access = [t for k, t, __ in events if t.startswith("🔑")]

    # контейнеры
    ctrs = (end_snap or {}).get("ctrs")
    if ctrs:
        bad = [f"{c} ({v.get('state')}{', ' + v['health'] if v.get('health') == 'unhealthy' else ''})"
               for c, v in ctrs.items() if v.get("state") != "running" or v.get("health") == "unhealthy"]
        if bad:
            lines.append(_('🐳 Контейнеры: {n}, не в порядке: {v}', n=len(ctrs), v=html.escape(", ".join(bad))))
            attention.append(_('контейнеры не в порядке: {v}', v=html.escape(", ".join(bad))))
        else:
            lines.append(_('🐳 Контейнеры: {n}, все работают ({v})', n=len(ctrs), v=html.escape(", ".join(ctrs))))
    if (restarts or deploys) and not ctrs:
        lines.append(_('🐳 Перезапуски и деплои:'))
    if restarts:
        lines.append(_('  🔁 Перезапуски (сбои): {v}', v=_counts(restarts)))
        many = sorted({x for x in restarts if restarts.count(x) >= 3})
        if many:
            attention.append(_('часто перезапускается: {v}', v=html.escape(", ".join(many))))
    if deploys:
        lines.append(_('  🚀 Деплои и ручные перезапуски: {v}', v=_counts(deploys)))
    if logerr:
        lines.append(_('📜 Ошибки в логах: {v}', v=_counts(logerr)))
        attention.append(_('ошибки в логах: {v} — посмотрите /logs', v=html.escape(", ".join(sorted(set(logerr))))))
    if neterr:
        lines.append(_('📜 Сетевые ошибки в логах (сбои связи): {v}', v=_counts(neterr)))
    if not logerr and not neterr and (ctrs or restarts):
        lines.append(_('📜 Ошибок в логах не было'))

    # безопасность
    fails = _diff(start_snap, end_snap, "ssh_fail")
    if fails is None and ssh_daily and until - since <= 8 * DAY:
        lo, hi = time.strftime("%Y-%m-%d", time.gmtime(since)), time.strftime("%Y-%m-%d", time.gmtime(until))
        fails = sum(n for d, ips in ssh_daily.items() if lo <= d <= hi for n in ips.values()) or None
    sec = [_('🔐 Входов по SSH (о которых сообщал бот): {n}', n=len(logins))] if logins else []
    if fails is not None:
        sec.append(_('🛡 Неудачных попыток входа: {n}', n=fails))
    if brute:
        sec.append(_('🛡 Подбор пароля (алертов): {n}', n=len(brute)))
    bans = []
    if autoban:
        bans.append(_('автобан {n} IP', n=autoban))
    f2b = _diff(start_snap, end_snap, "f2b_total")
    if f2b:
        bans.append(_('fail2ban {n} IP', n=f2b))
    banned_now = (end_snap or {}).get("banned")
    parts = [", ".join(bans)] if bans else []
    if banned_now is not None:
        parts.append(_('заблокировано сейчас: {n}', n=banned_now))
    if parts:
        sec.append(_('🚫 Блокировки: ') + "; ".join(parts))
    if ports:
        sec.append(_('🚪 Новые открытые порты: {n}', n=len(ports)))
        attention.append(_('новые открытые наружу порты: {n}', n=len(ports)))
    if access:
        sec.append(_('🔑 Изменения доступа: {n}', n=len(access)))
        attention.append(_('менялся доступ к серверу (ключи, пользователи, sudo): {n}', n=len(access)))
    lines += sec

    # часы
    clock = [k for k in by_key if k in ("time", "clock")]
    ntp = (end_snap or {}).get("ntp")
    if ntp is True:
        lines.append(_('🕒 Часы: NTP синхронизирован') + (_(', но за период были сбои') if clock else ""))
    elif ntp is False:
        lines.append(_('🕒 ❌ Часы не синхронизируются (NTP)'))
        attention.append(_('часы не синхронизируются (NTP)'))
    elif clock:
        lines.append(_('🕒 За период были проблемы с часами'))

    # обновления
    upd = (end_snap or {}).get("upd")
    if upd is not None:
        if not upd.get("n"):
            lines.append(_('📦 Обновления: нет'))
        else:
            extra = [x for x in (_('🛡 безопасности: {n}', n=upd["sec"]) if upd.get("sec") else "",
                                 _('⏸ отложено: {n}', n=upd["held"]) if upd.get("held") else "") if x]
            lines.append(_('📦 Обновления: {len}', len=upd["n"]) + (f" ({', '.join(extra)})" if extra else ""))
            if upd.get("sec"):
                attention.append(_('обновления безопасности: {n} — /updates', n=upd["sec"]))
    if (end_snap or {}).get("reboot"):
        lines.append(_('♻️ Серверу нужна перезагрузка после обновлений'))
        attention.append(_('нужна перезагрузка после обновлений'))

    # бэкапы
    baks = (end_snap or {}).get("baks")
    bak_inc = sorted({k[4:] for k in by_key if k.startswith("bak:")})
    if baks or (end_snap or {}).get("pc_age_h") is not None:
        lines.append(_('💾 Бэкапы:'))
        for b in baks or []:
            age = _('{h:.0f} ч назад', h=b["age_h"]) if b.get("age_h") is not None else _('копий нет')
            lines.append(f"  {'❌' if b.get('bad') else '✅'} {html.escape(b['path'])}: {age}")
            if b.get("bad"):
                attention.append(_('бэкап {p}: {age}', p=html.escape(b["path"]), age=age))
        pc = (end_snap or {}).get("pc_age_h")
        if pc is not None:
            limit = cfg.get("offsite_max_age_h")
            bad = bool(limit and pc > limit)
            lines.append(_('  {v} На ПК забраны {h:.0f} ч назад', v="❌" if bad else "✅", h=pc))
            if bad:
                attention.append(_('ПК давно не забирал копии: {h:.0f} ч', h=pc))
    if bak_inc:
        lines.append(_('  За период были проблемы: {v}', v=html.escape(", ".join(bak_inc))))

    if end_snap is None:
        lines.append(_('ℹ️ Снимка состояния на этот момент нет: службы, контейнеры, обновления и бэкапы '
                       'не показаны (снимки пишутся раз в час с этой версии бота)'))
    elif not is_live:
        lines.append(_('ℹ️ Состояние — на {t}', t=_local(cfg, end_ts)))

    lines.append(_('\n👀 <b>На что обратить внимание:</b>'))
    if attention:
        lines += [f"  • {a}" for a in dict.fromkeys(attention)]
    else:
        lines.append(_('  ✅ Ничего, всё в порядке'))
    return "\n".join(lines)


def build(cfg: dict, state, inc, hist, store: Store | None, kind: str, now: float | None = None,
          day: date | None = None, data_dir: Path | None = None, live_fn=None) -> list[str]:
    """Отчёт: список сообщений (первое — заголовок и свой сервер, дальше — по одному на другой сервер).
    live_fn(server) → снимок «сейчас» для периода, который кончается сейчас."""
    import checks
    import remote
    now = now or time.time()
    since, until, title = bounds(kind, cfg, now, day)
    if since >= now:
        return [title + "\n" + _('Эта дата ещё не наступила')]
    head = f"{title}\n{_local(cfg, since)} – {_local(cfg, until)}"
    live = until >= now - LIVE_SLACK
    servers = [("", checks.host_name(cfg), hist)] + [(s["name"], remote.label(s["name"], cfg), remote.history(s["name"], data_dir))
                                                     for s in remote.servers(cfg)]
    out = []
    for server, label, h in servers:
        snap = None
        if live and live_fn is not None:
            try:
                snap = live_fn(server)
            except Exception:
                import logging
                logging.getLogger("monitor_bot").exception("Отчёт: не удалось узнать состояние %s", label)
        text = server_section(cfg, label, server, since, until, now, inc=inc, hist=h, store=store,
                              live=snap if live else None, ssh_daily=getattr(state, "ssh_daily", None) if not server else None)
        out.append(text)
    out[0] = head + "\n\n" + out[0]
    return [_fit(t) for t in out]


def _fit(text: str) -> str:
    if len(text) <= MSG_MAX:
        return text
    lines, size, keep = text.splitlines(), 0, []
    for ln in lines:
        if size + len(ln) + 1 > MSG_MAX - 20:
            keep.append("…")
            break
        keep.append(ln)
        size += len(ln) + 1
    return "\n".join(keep)


# ---------- меню и календарь ----------

def menu_text() -> str:
    return _('📋 <b>Отчёт о состоянии серверов</b>\n'
             'Аптайм, нагрузка, память, диск, службы, контейнеры, ошибки в логах, входы и баны, часы, обновления, '
             'бэкапы, деплои и на что обратить внимание.\n'
             'Выберите период или дату. Дату можно и командой: <code>/report 25.11</code>')


def month_grid(year: int, month: int, today: date, oldest: date) -> list[list[tuple[str, str]]]:
    """Кнопки календаря: [(текст, callback_data)]. Дни вне [oldest, today] — пустые (noop)."""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    rows: list[list[tuple[str, str]]] = []
    prev_m = first - timedelta(days=1)
    nav = [("‹", f"rep:cal:{prev_m:%Y%m}") if prev_m >= oldest.replace(day=1) else (" ", "noop"),
           (first.strftime("%m.%Y"), "noop"),
           ("›", f"rep:cal:{nxt:%Y%m}") if nxt <= today else (" ", "noop")]
    rows.append(nav)
    rows.append([(_(w), "noop") for w in WEEKDAYS])
    week: list[tuple[str, str]] = [(" ", "noop")] * first.weekday()
    d = first
    while d < nxt:
        week.append((str(d.day), f"rep:day:{d:%Y%m%d}") if oldest <= d <= today else ("·", "noop"))
        if len(week) == 7:
            rows.append(week)
            week = []
        d += timedelta(days=1)
    if week:
        rows.append(week + [(" ", "noop")] * (7 - len(week)))
    return rows

"""«⬆️ Обновления»: пакеты Ubuntu на всех серверах сразу — отчёт по каждому, установка на всех одной кнопкой
или на одном сервере; только безопасность или всё.

Свой сервер — через помощник (apt-upgrade), другие — через агентов (apt-upgrade): те же команды, что у кнопок в
карточке сервера, помощник и агент не меняются. Кнопки: fu:view[:new], fu:r (проверить заново), fu:go:security|all
(подтверждение для всех); на одном сервере — прежние кнопки: установка pkg:go:… и rs:ИМЯ:do:apt:…, перезагрузка
(если система её просит) act:reboot и rs:ИМЯ:do:reboot:-.
Итог установки: свой сервер — settings_menu.report_apt (файл помощника), другие — report_remote здесь: агент
отдельного отчёта не пишет, поэтому сравниваем список обновлений до и после (STATE.remote_apt переживает перезапуск).
"""
from __future__ import annotations

import asyncio
import html
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update

import actions
import pkgupdates
import remote
from i18n import N_, _
from tgcore import ACT, CFG, STATE, broadcast, edit, host, local_dt, rows_of, send
from views import act_btn, actions_on, confirm_kb

LOCAL = "local"        # свой сервер (как в API приложения)
ALL = "*"              # «все серверы» в API приложения
NAMES_MAX = 10         # имён пакетов на сервер в отчёте
START_GRACE = 15       # с: отчёт агента не раньше чем через столько после запуска установки
WAIT_MAX = 2 * 3600    # дольше итога другого сервера не ждём


_lock = threading.Lock()   # STATE.remote_apt меняют сразу несколько потоков (установка на всех)


# ---------- Состояние ----------

def _row(sid: str, title: str, pkgs: list[pkgupdates.Pkg] | None, busy: bool, reboot: bool,
         lists_at: float | None, error: str | None) -> dict:
    ok = pkgs is not None and error is None
    pkgs = pkgs if ok else []
    every = pkgupdates.installable(pkgs, "all")
    return {"id": sid, "title": title, "pkgs": pkgs, "error": None if ok else (error or "?"), "busy": busy,
            "reboot": reboot, "lists_at": lists_at, "security": sum(p.security for p in pkgs), "all": len(every),
            "held": sum(bool(p.held) and not p.security for p in pkgs), "manual": len(kept(pkgs))}


def kept(pkgs: list[pkgupdates.Pkg]) -> list[pkgupdates.Pkg]:
    """Что apt держит (пришлось бы удалить другие пакеты, а со старым помощником или агентом — и ядро):
    кнопками не ставится, только apt full-upgrade."""
    return [p for p in pkgs if p.held == "kept" and not p.security]


def held_lines(pkgs: list[pkgupdates.Pkg]) -> list[str]:
    """Отложенные пакеты по именам и причинам (без HTML): ядро, остальное вручную, поэтапный выпуск Ubuntu."""
    def names(items):
        return pkgupdates.names_short([p.name + (f" {p.old} → {p.new}" if p.old and p.new else "") for p in items],
                                      NAMES_MAX)
    manual = kept(pkgs)
    kernel, other = [p for p in manual if p.kernel], [p for p in manual if not p.kernel]
    phased = [p for p in pkgs if p.held and p.held != "kept" and not p.security]
    out = []
    if kernel:
        out.append(_('🐧 Новое ядро: {names}', names=names(kernel)))
    if other:
        out.append(_('⏸ apt держит: {names}', names=names(other)))
    if manual:
        out.append(_('Кнопками это не ставится, нужно вручную: apt full-upgrade'))
    if phased:
        out.append(_('⏸ Ubuntu пока отложила: {names}', names=names(phased)))
    return out


def local_row(refresh: bool = False) -> dict:
    busy = pkgupdates.running()
    note = None
    if refresh and not busy:
        ok, out = ACT._helper("apt-refresh", timeout=600)
        note = None if ok else out[-300:]
    pkgs = pkgupdates.upgradable()
    row = _row(LOCAL, host(), pkgs, busy, pkgupdates.reboot_info() is not None, pkgupdates.lists_age(),
               None if pkgs is not None else _('apt недоступен или не ответил'))
    row["note"] = note
    return row


def remote_row(name: str, refresh: bool = False) -> dict:
    # нет связи — не ждём ssh впустую, спрашиваем только по «Проверить заново»
    down = remote.ERRORS.get(name)
    items = None if down and not refresh else remote.check_updates(name, refresh)
    data = remote.last_data(name)
    return _row(name, remote.label(name), None if items is None else pkgupdates.from_agent(items),
                bool(data.get("apt_running")) or name in STATE.remote_apt, bool(data.get("reboot_required")),
                data.get("apt_lists_at"), (down or _('агент не ответил')) if items is None else None)


def rows(refresh: bool = False) -> list[dict]:
    """Все серверы: свой первым. Блокирующая (apt и ssh), серверы опрашиваются одновременно."""
    names = [s["name"] for s in remote.servers(CFG)]
    with ThreadPoolExecutor(max_workers=min(8, len(names) + 1)) as ex:
        jobs = [ex.submit(local_row, refresh)] + [ex.submit(remote_row, n, refresh) for n in names]
        return [j.result() for j in jobs]


def count(row: dict, mode: str) -> int:
    """Сколько пакетов поставит установка сейчас: 0 — нечего, нет связи или она уже идёт."""
    return 0 if row["busy"] or row["error"] else row["security"] if mode == "security" else row["all"]


# ---------- Отчёт ----------

def row_lines(row: dict) -> list[str]:
    """Строки отчёта по одному серверу (HTML)."""
    lines = [f"🖥 <b>{html.escape(row['title'])}</b>"]
    if row["error"]:
        return lines + [_('📡 Нет связи: {err}', err=html.escape(row["error"]))]
    if row["busy"]:
        lines.append(_('⏳ Сейчас идёт установка обновлений.'))
    if not row["all"] and not row["security"]:
        lines.append(_('⚠️ Осталось поставить вручную: {n}', n=row["manual"]) if row["manual"]
                     else _('✅ Все пакеты обновлены'))
    else:
        lines.append(_('Доступно обновлений: {len}, из них безопасности: {sec}',
                       len=max(row["all"], row["security"]), sec=row["security"]))
        for icon, names in (("🛡", [p.name for p in row["pkgs"] if p.security]),
                            ("🐧", [p.name for p in row["pkgs"] if p.kernel and not p.security and not p.held]),
                            ("•", [p.name for p in row["pkgs"] if not (p.kernel or p.security or p.held)])):
            if names:
                lines.append(f"{icon} <code>{html.escape(pkgupdates.names_short(names, NAMES_MAX))}</code>")
    lines += [html.escape(x) for x in held_lines(row["pkgs"])]
    if row["reboot"]:
        lines.append(_('♻️ Серверу нужна перезагрузка'))
    if row["lists_at"]:
        lines.append(_('Списки пакетов обновлены: {local_dt}', local_dt=local_dt(row["lists_at"])))
    if row.get("note"):
        lines.append(_('Не удалось обновить списки пакетов: {escape}', escape=html.escape(row["note"])))
    return lines


def all_labels(data: list[dict]) -> list[tuple[str, str]]:
    """[(режим, подпись)] кнопок «на всех серверах» — если есть что ставить."""
    out = []
    for mode, label in (("security", N_('🛡 Безопасность на всех ({n})')), ("all", N_('⬆️ Всё на всех ({n})'))):
        n = sum(count(r, mode) for r in data)
        if n and actions_on():
            out.append((mode, _(label, n=n)))
    return out


def row_labels(row: dict) -> list[tuple[str, str]]:
    """[(режим, подпись)] кнопок установки на одном сервере (без имени)."""
    if not actions_on():
        return []
    return [(mode, _(label, n=count(row, mode)))
            for mode, label in (("security", N_('🛡 Безопасность ({n})')), ("all", N_('⬆️ Все ({n})'))) if count(row, mode)]


def can_reboot(row: dict) -> bool:
    """Нужна ли кнопка перезагрузки: система её просит, сервер на связи и установка не идёт (её нельзя обрывать)."""
    return bool(row["reboot"] and not row["busy"] and not row["error"] and actions_on())


def view(refresh: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    """Отчёт по всем серверам и кнопки. Блокирующая."""
    data = rows(refresh)
    text = _('⬆️ <b>Обновления серверов</b>') + "\n\n" + "\n\n".join("\n".join(row_lines(r)) for r in data)
    if any(count(r, "all") or count(r, "security") for r in data):
        text += "\n\n" + _('🛡 — обновления безопасности. Установка — после подтверждения; сервер сам не '
                           'перезагружается.')
    btns = [[Btn(label, callback_data=f"fu:go:{mode}")] for mode, label in all_labels(data)]
    for r in data:
        go = "pkg:go" if r["id"] == LOCAL else f"rs:{r['id']}:do:apt"
        icons = {"security": "🛡", "all": "⬆️"}
        line = [act_btn(f"{icons[mode]} {r['title']} ({count(r, mode)})", f"{go}:{mode}") for mode, _l in row_labels(r)]
        if any(line):
            btns.append([b for b in line if b])
        if can_reboot(r):   # дальше — обычное двойное подтверждение
            reboot = act_btn(_('🔄 Перезагрузить {name}', name=r["title"]),
                             "act:reboot" if r["id"] == LOCAL else f"rs:{r['id']}:do:reboot:-")
            if reboot:
                btns.append([reboot])
    details = [Btn(f"📋 {r['title']}", callback_data="pkg:view:all" if r["id"] == LOCAL else f"rs:{r['id']}:upd:all")
               for r in data]
    btns += rows_of(details, 2)
    btns.append([Btn(_('🔍 Проверить заново'), callback_data="fu:r")])
    return text, InlineKeyboardMarkup(btns)


def api_data(refresh: bool = False) -> dict:
    """То же для приложения (GET /updates)."""
    data = rows(refresh)
    return {"servers": [{
        "id": r["id"], "title": r["title"], "error": r["error"], "busy": r["busy"], "reboot": r["reboot"],
        "can_reboot": can_reboot(r), "lists_at": r["lists_at"], "note": r.get("note"), "security": r["security"], "all": r["all"],
        "held": r["held"], "manual": r["manual"], "held_lines": held_lines(r["pkgs"]), "packages": [{"name": p.name, "old": p.old, "new": p.new, "security": p.security,
                                         "held": bool(p.held)} for p in r["pkgs"]],
        "install": [{"mode": m, "label": lab} for m, lab in row_labels(r)]} for r in data],
        "install": [{"mode": m, "label": lab} for m, lab in all_labels(data)]}


# ---------- Установка на всех ----------

def ask_all(mode: str, chat_id) -> tuple[str | None, str]:
    """(токен подтверждения, текст) или (None, почему нельзя). Список серверов закрепляется здесь: на какие
    согласились, на те и поставим. Блокирующая."""
    if mode not in pkgupdates.MODES:
        return None, _('неизвестное действие')
    data = rows()
    todo = [r for r in data if count(r, mode)]
    if not todo:
        return None, _('установка обновлений уже идёт') if any(r["busy"] for r in data) else _('Нечего устанавливать')
    lines = [_('📦 <b>Установить {what} на всех серверах?</b>', what=pkgupdates.mode_text(mode))]
    for r in todo:
        names = [p.name for p in pkgupdates.installable(r["pkgs"], mode)]
        lines.append(f"🖥 <b>{html.escape(r['title'])}</b>: {len(names)}\n"
                     f"<code>{html.escape(pkgupdates.names_short(names, NAMES_MAX))}</code>")
    for r in data:
        if r not in todo and (r["error"] or r["busy"]):
            why = _('нет связи') if r["error"] else _('установка обновлений уже идёт')
            lines.append(_('⏭ {name}: пропущу, {why}', name=html.escape(r["title"]), why=why))
    lines.append("\n" + _('Установка пойдёт одновременно, обычно 1–5 минут; итог по каждому серверу придёт отдельным '
                          'сообщением. Службы на обновлённых библиотеках (Docker с контейнерами, сам бот) могут '
                          'перезапуститься. Серверы сами не перезагружаются.'))
    token = ACT.ask("aptall", mode, chat_id, targets=[r["id"] for r in todo], titles=[r["title"] for r in todo])
    return token, "\n".join(lines)


def install(p: actions.Pending) -> tuple[bool, str]:
    """Запустить установку на серверах из подтверждения. Свой — последним: обновление может перезапустить бота."""
    names = [t for t in p.extra.get("targets") or [] if t != LOCAL]

    def one(name: str) -> tuple[bool, str]:
        res = ACT.execute(actions.Pending("rapt", f"{name}{remote.SEP}{p.arg}", p.chat_id))
        if res[0]:
            started(name, p.arg)
        return res

    results = []
    if names:
        with ThreadPoolExecutor(max_workers=min(8, len(names))) as ex:
            results = list(zip(names, ex.map(one, names)))
    if LOCAL in (p.extra.get("targets") or []):
        results.append((LOCAL, ACT.execute(actions.Pending("apt", p.arg, p.chat_id))))
    lines = []
    for name, (ok, out) in results:
        title = host() if name == LOCAL else remote.label(name)
        lines.append(_('✅ {name}: установка запущена', name=title) if ok
                     else f"❌ {title}: {out.strip()[-300:] or _('ошибка без вывода')}")
    if any(ok for _n, (ok, _o) in results):
        lines.append(_('Итог по каждому серверу придёт отдельным сообщением.'))
    return bool(results) and all(ok for _n, (ok, _o) in results), "\n".join(lines)


# ---------- Итог на других серверах ----------

def started(name: str, mode: str) -> None:
    """Установка на другом сервере запущена: запомнить, что ставим, — по этому списку report_remote напишет итог."""
    pkgs = (remote.UPDATES.get(name) or {}).get("pkgs")
    names = None if pkgs is None else [x["name"] for x in remote.installable(pkgs, mode)]
    with _lock:
        STATE.remote_apt = {**STATE.remote_apt, name: {"mode": mode, "ts": time.time(), "names": names}}
    remote.updates_started(name)
    STATE.save()


def result(name: str, job: dict, pkgs: list[dict]) -> str:
    """Итог по списку до и после — тем же текстом, что у своего сервера."""
    if job.get("names") is None:   # список до установки неизвестен (бот перезапускали)
        return _('✅ Установка ({what}) завершена', what=pkgupdates.mode_text(job["mode"]))
    now = {x["name"]: x for x in pkgs}
    left = [n for n in job["names"] if n in now]
    done = [n for n in job["names"] if n not in now]
    res = {"mode": job["mode"], "ok": bool(done) or not left, "upgraded": done, "left": left,
           "phased": [n for n in left if now[n].get("held") == "phased"],
           "reboot_required": bool(remote.last_data(name).get("reboot_required"))}
    if not res["ok"]:
        res["error"] = _('ни один пакет не обновился, подробности на сервере: {path}',
                         path="/var/log/monitor-agent-apt.log")
    return pkgupdates.result_text(res)


def finished(now: float) -> list[tuple[str, str]]:
    """[(сервер, итог)] по закончившимся установкам. Блокирующая (ssh)."""
    out = []
    for name, job in list(STATE.remote_apt.items()):
        text = None
        if remote.server(name, CFG) is not None:
            last = remote.LAST.get(name) or {}
            fresh = float(last.get("ts") or 0) > job["ts"] + START_GRACE
            if fresh and not (last.get("data") or {}).get("apt_running"):
                pkgs = remote.check_updates(name, force=True)
                text = result(name, job, pkgs) if pkgs is not None else None
            if text is None:
                if now - job["ts"] < WAIT_MAX:
                    continue
                text = _('⚠️ Не дождался итога установки обновлений ({what}): проверьте сервер',
                         what=pkgupdates.mode_text(job["mode"]))
        with _lock:
            STATE.remote_apt = {k: v for k, v in STATE.remote_apt.items() if k != name}
        STATE.save()
        if text:
            out.append((name, text))
    return out


async def report_remote(bot) -> None:
    """Сообщить итог установки на других серверах, каждый один раз (из monitor_job)."""
    if not STATE.remote_apt:
        return
    for name, text in await asyncio.to_thread(finished, time.time()):
        btns = [[Btn(_('⬆️ Обновления'), callback_data="fu:view:new")]]
        reboot = act_btn(_('🔄 Перезагрузить сервер'), f"rs:{name}:do:reboot:-")
        if remote.last_data(name).get("reboot_required") and reboot:
            btns.append([reboot])
        await broadcast(bot, f"<b>{html.escape(remote.label(name))}</b>\n{html.escape(text)}",
                        InlineKeyboardMarkup(btns), kind="packages")


# ---------- Кнопки ----------

async def handle_fleet(update: Update, parts: list[str]) -> str | None:
    sub = parts[1] if len(parts) > 1 else "view"
    if sub in ("view", "r"):
        show = send if parts[-1] == "new" else edit
        await show(update, *(await asyncio.to_thread(view, sub == "r")))
    elif sub == "go":
        if not actions_on():
            return _('Действия выключены в config.yaml')
        token, text = await asyncio.to_thread(ask_all, parts[2] if len(parts) > 2 else "", update.effective_chat.id)
        if token is None:
            return text
        await send(update, text, confirm_kb(token, N_('✅ Да, установить')))
    return None

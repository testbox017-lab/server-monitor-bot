"""Другие серверы: карточка, процессы, службы, логи, обновления, действия — как у своего."""
from __future__ import annotations

import asyncio
import html

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, InputMediaPhoto, Update)
from telegram.constants import ParseMode

import history
import pkgupdates
import remote
import security
import speedtest
import cleanup
from i18n import _
from tgcore import ACT, CFG, STATE, edit, host, kb, local_dt, rows_of, send
from views import act_btn, actions_on, all_servers_btn, confirm_kb, make_chart, rbtn, rchart_kb

def rcard_kb(name: str) -> InlineKeyboardMarkup:
    p = f"rs:{name}"
    return kb([Btn(_('🔄 Обновить'), callback_data=f"{p}:card"), Btn(_('📈 График'), callback_data=f"{p}:chart:24h")],
              [Btn(_('🔝 Процессы'), callback_data=f"{p}:procs:cpu:10"),
               Btn(_('⚙️ Службы и логи'), callback_data=f"{p}:svcs")],
              [Btn(_('🌐 Сеть и диск'), callback_data=f"{p}:net"), Btn(_('📦 Обновления'), callback_data=f"{p}:upd")],
              [b for b in [Btn(_('🚀 Тест скорости'), callback_data=f"{p}:speed"),
                           act_btn(_('🧹 Очистка'), f"cl:{name}:s")] if b],
              [b for b in [act_btn(_('🧰 Действия'), f"{p}:menu"), act_btn(_('🚫 Заблокированные IP'), f"{p}:banned")]
               if b],
              [b for b in [all_servers_btn()] if b])

def speed_choice(name: str = "") -> tuple[str, InlineKeyboardMarkup]:
    """Выбор цели теста скорости: Cloudflare и тестовые файлы из speed_targets."""
    p = f"rs:{name}:speed" if name else "speed"
    btns = [rbtn(("☁️ " if t["url"] is None else "📦 ") + t["name"], f"{p}:{i}")
            for i, t in enumerate(speedtest.targets(CFG))]
    text = (_('🚀 <b>Тест скорости · {name}</b>', name=html.escape(remote.label(name) if name else host())) + "\n"
            + _('До чего мерить? Cloudflare меряет пинг, загрузку и отдачу, остальные — пинг и загрузку '
                'тестового файла. Около 30 секунд и до 140 МБ трафика.\n'
                'Свой список — <code>speed_targets</code> в config.yaml.'))
    return text, InlineKeyboardMarkup(rows_of(btns, 2))


async def send_speed(update: Update, name: str = "", idx: int | None = None) -> None:
    """Тест скорости на своём ("") или другом сервере. Без idx — выбор цели; с idx — сообщение «⏳ меряю»,
    через ~30 с результат в нём же."""
    if idx is None:
        await send(update, *speed_choice(name))
        return
    lst = speedtest.targets(CFG)
    if not 0 <= idx < len(lst):
        await send(update, *speed_choice(name))
        return
    t = lst[idx]
    title = remote.label(name) if name else host()
    data = f"rs:{name}:speed:{idx}" if name else f"speed:{idx}"
    msg = await update.effective_message.reply_text(
        _('🚀 Меряю скорость на {name} до {target}… Около 30 секунд.', name=html.escape(title),
          target=html.escape(t["name"])), parse_mode=ParseMode.HTML)
    res, err = await asyncio.to_thread(speedtest.run, name, t["url"])
    await msg.edit_text(speedtest.result_text(title, res, err, t["name"]), parse_mode=ParseMode.HTML,
                        reply_markup=kb([rbtn(_('🔄 Ещё раз'), data),
                                         rbtn(_('🎯 Другая цель'), f"rs:{name}:speed" if name else "speed")]))


def rback(name: str) -> Btn:
    return Btn(_('⬅️ Назад'), callback_data=f"rs:{name}:card")

def rprocs_kb(name: str, by: str, n: int) -> InlineKeyboardMarkup:
    other = "mem" if by == "cpu" else "cpu"
    p = f"rs:{name}:procs"
    return kb([Btn(_('🔄 Обновить'), callback_data=f"{p}:{by}:{n}"),
               Btn(_('По RAM') if other == "mem" else _('По CPU'), callback_data=f"{p}:{other}:{n}")],
              [Btn(_('Показать 20') if n == 10 else _('Показать 10'), callback_data=f"{p}:{by}:{20 if n == 10 else 10}"),
               rback(name)])


def rlogs_btns(name: str) -> list:
    """Кнопки «📜 имя» для логов служб и контейнеров другого сервера."""
    s = remote.last_data(name)
    srv = remote.server(name, CFG) or {}
    p = f"rs:{name}"
    logs = [rbtn(f"📜 {x}", f"{p}:logs:svc:{x}") for x in (s.get("services") or {})]
    return logs + [rbtn(f"📜 {c}", f"{p}:logs:ctr:{c}") for c in remote.watched_containers(srv, s)]


def rsvcs_kb(name: str) -> InlineKeyboardMarkup:
    p = f"rs:{name}"
    return InlineKeyboardMarkup(rows_of(rlogs_btns(name), 3)
                                + [[Btn(_('🔄 Обновить'), callback_data=f"{p}:svcs"), rback(name)]])


async def send_rlogs(update: Update, name: str, kind: str, target: str, tail: int = 30) -> None:
    out = await asyncio.to_thread(remote.logs, name, kind, target, tail)
    await send(update, f"📜 <b>{html.escape(target)}</b> · {html.escape(remote.label(name))}\n<pre>{html.escape(out[-3500:])}</pre>",
               kb([rbtn(_('🔄 Обновить'), f"rs:{name}:logs:{kind}:{target}")]))


async def rlogs_command(update: Update, name: str, args: list[str]) -> None:
    """/logs ovh [имя [строк]]: без имени — кнопки; служба, если она есть в списке служб сервера, иначе контейнер."""
    if not args:
        btns = rows_of(rlogs_btns(name), 2)
        await send(update, _('Чьи логи показать на {name}? Или /logs {name} имя', name=html.escape(name)),
                   InlineKeyboardMarkup(btns) if btns else None)
        return
    target = args[0]
    kind = "svc" if target in (remote.last_data(name).get("services") or {}) else "ctr"
    tail = int(args[1]) if len(args) > 1 and args[1].isdigit() else 30
    await send_rlogs(update, name, kind, target, tail)


def rmenu(name: str) -> tuple[str, InlineKeyboardMarkup]:
    s = remote.last_data(name)
    srv = remote.server(name, CFG) or {}
    p = f"rs:{name}:do"
    rows = rows_of([act_btn(f"♻️ {c}", f"{p}:ctr:{c}") for c in remote.watched_containers(srv, s)], 2)
    rows += rows_of([act_btn(f"♻️ {x}", f"{p}:svc:{x}") for x in s.get("allowed_services") or []], 3)
    rows.append([Btn(_('🧹 Очистка'), callback_data=f"cl:{name}:s"),
                 Btn(_('⛔ Остановить процесс'), callback_data=f"rs:{name}:killmenu")])
    rows.append([Btn(_('🚫 Заблокированные IP'), callback_data=f"rs:{name}:banned"),
                 Btn(_('📦 Обновления пакетов'), callback_data=f"rs:{name}:upd")])
    rows.append([b for b in [act_btn(_('🔄 Перезагрузить сервер'), f"{p}:reboot:-")] if b] + [rback(name)])
    text = (f"🖥 <b>{html.escape(remote.label(name))}</b>\n"
            + _('🧰 <b>Действия</b>\nКаждое действие нужно подтвердить. Службы перезапускаются только из списка '
                '/etc/monitor-agent/allowed-services на том сервере.'))
    return text, InlineKeyboardMarkup(rows)


def rupd_kb(name: str, from_all: bool = False) -> InlineKeyboardMarkup:
    pkgs = (remote.UPDATES.get(name) or {}).get("pkgs") or []
    sec = sum(bool(x.get("security")) for x in pkgs)
    p = f"rs:{name}"
    rows = [[Btn(_('🔍 Проверить заново'), callback_data=f"{p}:upd:refresh" + (":all" if from_all else "")),
             Btn(_('⬅️ Назад'), callback_data="fu:view") if from_all else rback(name)]]
    busy = remote.last_data(name).get("apt_running")
    if sec and not busy:
        rows.append([b for b in [act_btn(_('🛡 Установить обновления безопасности ({n})', n=sec),
                                         f"{p}:do:apt:security")] if b])
    n_all = len(remote.installable(pkgs, "all"))
    if n_all and not busy:
        rows.append([b for b in [act_btn(_('⬆️ Установить все ({n})', n=n_all), f"{p}:do:apt:all")] if b])
    if remote.last_data(name).get("reboot_required"):
        rows.append([b for b in [act_btn(_('🔄 Перезагрузить сервер'), f"{p}:do:reboot:-")] if b])
    return InlineKeyboardMarkup([r for r in rows if r])


def rupd_view(name: str, force: bool = False, from_all: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    """Окно обновлений другого сервера — в том же виде, что у своего (pkg_view). Блокирующая (ssh)."""
    items = remote.check_updates(name, force)
    s = remote.last_data(name)
    extra = []
    if s.get("reboot_required"):
        extra.append(_('♻️ Серверу нужна перезагрузка'))
    if s.get("apt_running"):
        extra.append(_('⏳ Сейчас идёт установка обновлений.'))
    lists_at = s.get("apt_lists_at")
    err = remote.ERRORS.get(name, "?") if items is None else None
    pkgs = None if items is None else pkgupdates.from_agent(items)
    text = pkgupdates.view_text(remote.label(name), pkgs, local_dt(lists_at) if lists_at else None, extra, err)
    return text, rupd_kb(name, from_all)


def rbanned_view(name: str) -> tuple[str, InlineKeyboardMarkup]:
    ips = remote.banned_ips(name)
    p = f"rs:{name}:do:unban"
    text = f"🖥 <b>{html.escape(remote.label(name))}</b>\n" + (
        _('🚫 <b>Заблокированные ботом IP ({len})</b>\n', len=len(ips)) + "\n".join(html.escape(i) for i in ips[:50])
        if ips else _('🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP {name}</code>',
                     name=html.escape(name)))
    rows = rows_of([act_btn(_('✅ Разблокировать {ip}', ip=ip), f"{p}:{ip}") for ip in ips[:20]], 1)
    return text, InlineKeyboardMarkup(rows + [[rback(name)]])


async def rask(update: Update, name: str, kind: str, target: str) -> None:
    """Подтверждение действия на другом сервере: те же тексты, что у своего, плюс имя сервера."""
    chat_id = update.effective_chat.id
    who = f"{target} · {name}"
    if kind == "ban" and not security.public_ip(target):
        await send(update, _('Локальные адреса не блокирую'))
        return
    if kind not in ("svc", "ctr", "ban", "unban", "reboot", "apt", "kill", "clean"):
        return
    extra = {}
    if kind == "kill":
        pname = remote.KILL_NAMES.get((name, target))
        if pname is None or not remote.KILL_RE.match(target):
            await send(update, _('Список процессов устарел, откройте его заново'))
            return
        extra["name"] = pname
    if kind == "clean" and target != "old":
        await send_clean(update, name)
        return
    est = await asyncio.to_thread(remote.cleanup_estimate, name) if kind == "clean" else ""
    if kind == "clean":
        target = "-"
    token = ACT.ask("r" + kind, f"{name}{remote.SEP}{target}", chat_id, **extra)
    if kind == "svc":
        await send(update, _('♻️ Перезапустить службу <b>{escape}</b>?', escape=html.escape(who)), confirm_kb(token))
    elif kind == "ctr":
        await send(update, _('♻️ Перезапустить контейнер <b>{escape}</b>?\n'
                             'Бот внутри будет недоступен несколько секунд.', escape=html.escape(who)), confirm_kb(token))
    elif kind == "ban":
        await send(update, _('🚫 Заблокировать <b>{ip}</b> на сервере {name} (fail2ban)?',
                             ip=html.escape(target), name=html.escape(remote.label(name))), confirm_kb(token))
    elif kind == "unban":
        await send(update, _('Снять блокировку с <b>{escape}</b>?', escape=html.escape(who)), confirm_kb(token))
    elif kind == "reboot":
        await send(update, f"🖥 <b>{html.escape(remote.label(name))}</b>\n"
                   + _('🔄 <b>Перезагрузить сервер?</b>\nСервер и все контейнеры будут недоступны 1–2 минуты.'),
                   confirm_kb(token, _('Да, перезагрузить')))
    elif kind == "apt":
        await send(update, _('📦 Установить на {name}: {what}?', name=html.escape(remote.label(name)),
                             what=pkgupdates.mode_text(target)), confirm_kb(token))
    elif kind == "kill":
        await send(update, f"🖥 <b>{html.escape(remote.label(name))}</b>\n"
                   + _('⛔ Остановить процесс <b>{escape}</b> (PID {pid})?', escape=html.escape(extra["name"]),
                       pid=target.split("-")[0]), confirm_kb(token))
    elif kind == "clean":
        await send(update, f"🖥 <b>{html.escape(remote.label(name))}</b>\n"
                   + _('🧹 <b>Очистить место?</b>\n'
                       'Удалятся неиспользуемые Docker-образы и кэш сборки, журнал systemd сократится до 200 '
                       'МБ, очистится кэш apt. Контейнеры и их данные не трогаются.\n'
                       '\n'
                       'Сколько можно освободить:\n'
                       '<pre>{escape}</pre>',
                       escape=html.escape(est)), confirm_kb(token))


async def old_clean_local(update: Update) -> None:
    """Прежняя «Очистить место» своего сервера (помощник без clean-scan)."""
    est = await asyncio.to_thread(ACT.cleanup_estimate)
    token = ACT.ask("clean", "", update.effective_chat.id)
    await send(update, _('🧹 <b>Очистить место?</b>\n'
                         'Удалятся неиспользуемые Docker-образы и кэш сборки, журнал systemd сократится до 200 '
                         'МБ, очистится кэш apt. Контейнеры и их данные не трогаются.\n'
                         '\n'
                         'Сколько можно освободить:\n'
                         '<pre>{escape}</pre>',
                         escape=html.escape(est)),
               confirm_kb(token))


def clean_label(name: str) -> str:
    return remote.label(name) if name else host()


async def send_clean(update: Update, name: str, show=None) -> None:
    """«🧹 Очистка» сервера name ("" — свой): посчитать мусор и показать выбор. Со старым помощником или агентом —
    прежняя «Очистить место»."""
    show = show or send
    chat_id = update.effective_chat.id
    data, err, old = await asyncio.to_thread(cleanup.scan, name, ACT._helper)
    if old:
        if name:
            await rask(update, name, "clean", "old")
        else:
            await old_clean_local(update)
        return
    if data is None:
        await show(update, f"🖥 <b>{html.escape(clean_label(name))}</b>\n"
                   + _('🧹 Не удалось посчитать мусор: {err}', err=html.escape(err)),
                   kb([Btn(_('🔄 Пересчитать'), callback_data=f"cl:{cleanup.key(name)}:s")]))
        return
    cleanup.remember(chat_id, name, data)
    await show(update, *cleanup.view(chat_id, name, clean_label(name)))


def clean_choice() -> tuple[str, InlineKeyboardMarkup]:
    """/clean без имени сервера, когда серверов несколько: на каком чистить."""
    rows = [[Btn(f"🖥 {host()}", callback_data=f"cl:{cleanup.LOCAL}:s")]]
    rows += [[Btn(f"🖥 {remote.label(s['name'])}", callback_data=f"cl:{s['name']}:s")] for s in remote.servers(CFG)]
    return _('🧹 <b>Очистка от мусора</b>\nНа каком сервере? Сначала покажу, что и сколько можно убрать.'), \
        InlineKeyboardMarkup(rows)


async def handle_clean(update: Update, parts: list[str]) -> str | None:
    """cl:СЕРВЕР:s[:e] — посчитать, cl:СЕРВЕР:t:КАТЕГОРИЯ — отметить, cl:СЕРВЕР:go — подтверждение."""
    if not actions_on():
        return _('Действия выключены в config.yaml')
    name = cleanup.unkey(parts[1]) if len(parts) > 1 else ""
    if name and remote.server(name, CFG) is None:
        return _('Сервера {name} нет в remote_servers', name=name)
    op = parts[2] if len(parts) > 2 else "s"
    chat_id = update.effective_chat.id
    if op == "s":
        await send_clean(update, name, edit if parts[-1] == "e" else send)
        return None
    if op == "t" and len(parts) > 3:
        if not cleanup.toggle(chat_id, name, parts[3]):
            await edit(update, *cleanup.view(chat_id, name, clean_label(name)))
            return _('Список устарел, пересчитайте')
        await edit(update, *cleanup.view(chat_id, name, clean_label(name)))
        return None
    if op == "go":
        s = cleanup.selection(chat_id, name)
        if s is None:
            await edit(update, *cleanup.view(chat_id, name, clean_label(name)))
            return _('Список устарел, пересчитайте')
        cats = ",".join(cleanup.chosen(s))
        if not cats:
            return _('Ничего не выбрано')
        token = ACT.ask("rclean" if name else "clean", f"{name}{remote.SEP}{cats}" if name else cats, chat_id)
        cleanup.SEL.pop((chat_id, name), None)
        await edit(update, cleanup.confirm_text(s, clean_label(name)), confirm_kb(token))
    return None


async def handle_remote(update: Update, parts: list[str]) -> str | None:
    """rs:ИМЯ:раздел:… — карточка другого сервера и её кнопки."""
    q = update.callback_query
    name = parts[1] if len(parts) > 1 else ""
    srv = remote.server(name, CFG)
    if srv is None:
        return _('Сервера {name} нет в remote_servers', name=name)
    sub = parts[2] if len(parts) > 2 else "card"
    new = parts[-1] == "new"
    show = send if new else edit
    if sub == "card":
        await show(update, remote.server_text(srv, CFG, None, STATE), rcard_kb(name))
    elif sub == "chart":
        period = parts[3] if len(parts) > 3 and parts[3] in history.PERIODS else "24h"
        png, caption = await make_chart(period, name)
        if png is None:
            return _('Данных за этот период пока нет')
        markup = rchart_kb(name, period)
        if len(parts) > 4 and parts[4] == "e":
            await q.edit_message_media(InputMediaPhoto(png, caption=caption), reply_markup=markup)
        else:
            await update.effective_message.reply_photo(png, caption=caption, reply_markup=markup)
    elif sub == "procs":
        by = parts[3] if len(parts) > 3 and parts[3] in ("cpu", "mem") else "cpu"
        n = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 10
        await show(update, await asyncio.to_thread(remote.procs_text, name, by, n), rprocs_kb(name, by, n))
    elif sub == "svcs":
        await show(update, remote.services_text(name), rsvcs_kb(name))
    elif sub == "net":
        await show(update, remote.net_text(name, STATE), kb([Btn(_('🔄 Обновить'), callback_data=f"rs:{name}:net"),
                                                            rback(name)]))
    elif sub == "upd":
        force = len(parts) > 3 and parts[3] == "refresh"
        await show(update, *(await asyncio.to_thread(rupd_view, name, force, parts[-1] == "all")))
    elif sub == "logs" and len(parts) > 4:
        await send_rlogs(update, name, parts[3], ":".join(parts[4:]))
    elif sub == "menu":
        if not actions_on():
            return _('Действия выключены в config.yaml')
        await show(update, *rmenu(name))
    elif sub == "banned":
        await show(update, *rbanned_view(name))
    elif sub == "killmenu":
        if not actions_on():
            return _('Действия выключены в config.yaml')
        rows, err = await asyncio.to_thread(remote.kill_candidates, name)
        if rows is None:
            await send(update, f"🖥 <b>{html.escape(remote.label(name))}</b>\n❌ {html.escape(err)}")
            return None
        btns = [[Btn(f"⛔ {str(r['name'])[:20]} (PID {int(r['pid'])}, CPU {float(r.get('cpu') or 0):.0f}%)",
                     callback_data=f"rs:{name}:do:kill:{int(r['pid'])}-{int(r['start'])}")] for r in rows]
        await send(update, f"🖥 <b>{html.escape(remote.label(name))}</b>\n"
                   + _('⛔ <b>Какой процесс остановить?</b> (SIGTERM, процесс может завершиться не сразу)'),
                   InlineKeyboardMarkup(btns) if btns else None)
    elif sub == "do" and len(parts) > 4:
        if not actions_on():
            return _('Действия выключены в config.yaml')
        await rask(update, name, parts[3], ":".join(parts[4:]))
    return None

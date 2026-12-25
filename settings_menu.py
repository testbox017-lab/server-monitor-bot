"""Меню «Настройки»: язык, имя сервера, пороги, наблюдение, тихие часы, Docker, безопасность,
обновления бота и пакетов, бэкапы, умные алерты, внешние проверки."""
from __future__ import annotations

import asyncio
import html
import time
from pathlib import Path

from telegram import (BotCommand, InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update)
from telegram.ext import ContextTypes

import backups
import checks
import pkgupdates
import probes
import remote
import security
import updater
import i18n
from i18n import N_, _
from tgcore import CFG, S, STATE, allowed, back, broadcast, host, kb, local_dt, log, onoff, send, short_id
from views import B_SERVERS, act_btn, actions_on, main_kb


# На всех языках сразу: кнопку языка должно быть легко найти, даже если случайно выбран непонятный язык
LANG_BTN = "🌐 Язык · Мова · Language"


def lang_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = i18n.lang()
    btns = [[Btn(("• " if code == cur else "") + name, callback_data=f"lang:{code}")]
            for code, name in i18n.LANGS.items()]
    return (_('🌐 <b>Язык интерфейса</b>\nНа этом языке будут кнопки, ответы, алерты и отчёты. '
              'Уже отправленные сообщения не меняются.'), InlineKeyboardMarkup(btns + [[back()]]))


LANG_ALIASES = {"ua": "uk", "ukr": "uk", "rus": "ru", "eng": "en"}


async def set_language(update: Update, ctx: ContextTypes.DEFAULT_TYPE, code: str) -> None:
    """Сохранить язык, прислать клавиатуру и меню команд на нём."""
    S.set("lang", code)  # Settings сам переключает i18n
    await send(update, _('✅ Язык интерфейса: {name}', name=i18n.LANGS[i18n.lang()]), main_kb())
    await register_commands(ctx.bot)


async def cmd_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    code = (ctx.args[0].lower() if ctx.args else "")
    code = LANG_ALIASES.get(code, code)
    if code in i18n.LANGS:
        await set_language(update, ctx, code)
    else:
        await send(update, *lang_view())


def settings_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('📏 Пороги'), callback_data="set:th"), Btn(_('⏱ Интервал'), callback_data="set:int")],
              [Btn(_('👁 Что отслеживать'), callback_data="set:watch")],
              [Btn(_('🌙 Тихие часы'), callback_data="set:quiet"), Btn(_('⏰ Напоминания'), callback_data="set:remind")],
              [Btn(_('📋 Сводки и отчёт'), callback_data="set:summary"), Btn("🐳 Docker", callback_data="set:docker")],
              [Btn(_('🛡 Безопасность'), callback_data="set:sec"), Btn(_('🌐 Сайты и порты'), callback_data="set:probes")],
              [Btn(_('🧠 Умные алерты'), callback_data="set:smart"), Btn(_('💾 Бэкапы'), callback_data="set:backup")],
              [Btn(_('⬆️ Обновление бота'), callback_data="set:update"), Btn(LANG_BTN, callback_data="set:lang")],
              [Btn(_('🏷 Имя сервера'), callback_data="set:name")],
              [Btn(_('↩️ Сбросить к config.yaml'), callback_data="set:reset")])


def reset_view() -> tuple[str, InlineKeyboardMarkup]:
    return (_('↩️ <b>Сбросить настройки к config.yaml?</b>\n'
              'Пороги, тихие часы, список отслеживаемого, проверки, отчёты и остальное, что меняли кнопками, '
              'вернётся к значениям из файла. Отменить это нельзя.\n'
              'Останутся: подключённые телефоны и ПК, список «📦 Тарифов», имена серверов и белый список автобана.'),
            kb([Btn(_('↩️ Да, сбросить'), callback_data="set:reset:yes")], [back()]))


SERVER_NAME_MAX = 64


WAIT_NAME_SEC = 300
WAIT_NAME: dict[int, tuple[str, float]] = {}  # чат → (сервер: «» — свой, до какого времени ждём имя сообщением)


def name_view() -> tuple[str, InlineKeyboardMarkup]:
    srvs = remote.servers(CFG)
    text = _('🏷 <b>Имя сервера</b>: {name}\n'
             'Оно стоит в начале каждого сообщения бота.\n'
             '\n'
             'Чтобы сменить, нажмите ✏️ и пришлите новое имя сообщением (или <code>/name новое-имя</code>).',
             name=html.escape(host()))
    if srvs:
        text += "\n\n" + _('🖥 <b>Другие серверы</b>') + "\n" + "\n".join(
            f"• {html.escape(s['name'])} → {html.escape(remote.label(s['name'], CFG))}" for s in srvs)
        text += "\n" + _('Сменить: ✏️ или <code>/name {name} новое-имя</code>. Команды по-прежнему принимают и старое имя, '
                         'история и настройки сервера сохраняются.', name=html.escape(srvs[0]["name"]))
    rows = [[Btn(f"✏️ {host()}", callback_data="name:edit")]]
    rows += [[Btn(f"✏️ {remote.label(s['name'], CFG)}", callback_data=f"name:edit:{s['name']}")] for s in srvs]
    if "server_name" in S.overrides:
        rows.append([Btn(_('↩️ Как в config.yaml'), callback_data="name:reset")])
    titles = S.overrides.get("server_titles") or {}
    rows += [[Btn(_('↩️ {name}: как в config.yaml', name=s["name"]), callback_data=f"name:reset:{s['name']}")]
             for s in srvs if s["name"] in titles]
    return text, InlineKeyboardMarkup(rows + [[back()]])


def set_server_title(name: str, title: str | None) -> None:
    """Имя другого сервера в сообщениях (settings.json → server_titles); None — как в config.yaml."""
    titles = dict(S.overrides.get("server_titles") or {})
    if title is None:
        titles.pop(name, None)
    else:
        titles[name] = title
    if titles:
        S.set("server_titles", titles)
    else:
        S.unset("server_titles")


def apply_name(target: str | None, name: str) -> tuple[bool, str]:
    """Сменить имя своего (target пустой) или другого сервера: (получилось, ответ)."""
    if not checks.valid_server_name(name, SERVER_NAME_MAX):
        return False, _('Имя может содержать буквы, цифры, пробел и знаки . _ - ( ), не длиннее {n} символов.',
                        n=SERVER_NAME_MAX)
    other = remote.find(name, CFG)
    taken = (other is not None and other != (target or None)) or (target and name.lower() == host().lower())
    if taken:
        return False, _('Имя {name} уже занято другим сервером.', name=html.escape(name))
    if target:
        set_server_title(target, name)
        return True, _('✅ Имя сервера {old}: {name}', old=html.escape(target),
                       name=html.escape(remote.label(target, CFG)))
    S.set("server_name", name)
    return True, _('✅ Имя сервера: {name}', name=html.escape(host()))


def ask_name(chat: int, target: str) -> str:
    """Кнопка ✏️: следующее сообщение в течение 5 мин — новое имя сервера target («» — свой)."""
    WAIT_NAME[chat] = (target, time.time() + WAIT_NAME_SEC)
    old = remote.label(target, CFG) if target else host()
    return _('✏️ Пришлите новое имя для {name} (буквы, цифры, пробел, . _ - ( )).', name=html.escape(old))


async def take_name_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Ответ на ✏️ в «🏷 Имя сервера». True — сообщение было именем, дальше не разбираем."""
    chat = update.effective_chat.id
    wait = WAIT_NAME.get(chat)
    if wait is None:
        return False
    target, until = wait
    if time.time() > until or (target and remote.server(target, CFG) is None):
        WAIT_NAME.pop(chat, None)
        return False
    ok, answer = apply_name(target, text.strip())
    if not ok:
        await send(update, answer + "\n" + _('Пришлите другое имя.'))
        return True
    WAIT_NAME.pop(chat, None)
    await send(update, answer, None)
    await send(update, *name_view())
    return True


async def cmd_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = list(ctx.args or [])
    target = remote.find(args[0], CFG) if len(args) > 1 else None  # /name ovh новое-имя — другой сервер
    if target:
        args = args[1:]
    name = " ".join(args).strip()
    if not name:
        await send(update, *name_view())
        return
    ok, answer = apply_name(target, name)
    if ok:
        await send(update, answer, None)
    else:
        await send(update, answer)


def thresholds_view() -> tuple[str, InlineKeyboardMarkup]:
    th = CFG["thresholds"]
    rows = []
    for key, name in (("cpu", "CPU"), ("ram", "RAM"), ("disk", _('Диск'))):
        rows.append([Btn(f"{name}: {th.get(key)}%", callback_data="noop"),
                     Btn("−5", callback_data=f"th:{key}:-5"), Btn("+5", callback_data=f"th:{key}:5")])
    d = th.get("duration_sec", 300)
    rows.append([Btn(("• " if d == s else "") + _('{v} мин',
                                                  v=s // 60), callback_data=f"thd:{s}") for s in (60, 300, 900)])
    rows.append([back()])
    return (_('📏 <b>Пороги</b>\nАлерт, если значение выше порога дольше выбранного времени.'),
            InlineKeyboardMarkup(rows))


def interval_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = CFG.get("check_interval_sec", 60)
    opts = ((30, _('30 с')), (60, _('1 мин')), (300, _('5 мин')))
    return (_('⏱ <b>Как часто проверять сервер</b>'),
            kb([Btn(("• " if cur == s else "") + t, callback_data=f"int:{s}") for s, t in opts], [back()]))


def toggle_btn(label: str, kind: str, name: str) -> Btn:
    """Кнопка «перестать отслеживать». Telegram ограничивает callback_data 64 байтами: обрезать имя нельзя
    (обрезанное имя добавилось бы в список как новое), поэтому для длинного имени кнопка ничего не делает."""
    data = f"tg:{kind}:{name}"
    if len(data.encode()) <= 64:
        return Btn(label, callback_data=data)
    return Btn(label + _(' (длинное имя, убрать можно в config.yaml)'), callback_data="noop")


def watch_view() -> tuple[str, InlineKeyboardMarkup]:
    rows = []
    for svc in CFG.get("services") or []:
        rows.append([toggle_btn(_('✅ служба {svc}', svc=svc), "services", svc)])
    for c in CFG.get("containers") or []:
        rows.append([toggle_btn(_('✅ контейнер {c}', c=c), "containers", c)])
    for p in CFG.get("processes") or []:
        rows.append([toggle_btn(_('✅ процесс {p}', p=p), "processes", p)])
    rows.append([Btn(_('➕ Служба'), callback_data="add:services"), Btn(_('➕ Контейнер'), callback_data="add:containers")])
    rows.append([back()])
    return (_('👁 <b>Что отслеживать</b>\nНажмите на элемент, чтобы перестать его отслеживать.'),
            InlineKeyboardMarkup(rows))


async def add_view(kind: str) -> tuple[str, InlineKeyboardMarkup]:
    if kind == "services":
        found = await asyncio.to_thread(checks.running_services)
        title = _('службы')
    else:
        states = await asyncio.to_thread(checks.container_states)
        found = sorted(states or {})
        title = _('контейнеры')
    current = set(CFG.get(kind) or [])
    btns = [Btn(f"{onoff(n in current)} {n}", callback_data=f"tg:{kind}:{n}:add")
            for n in found if len(f"tg:{kind}:{n}:add".encode()) <= 64]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([Btn(_('⬅️ Назад'), callback_data="set:watch")])
    text = _('➕ <b>Работающие {title} на сервере</b>\nНажмите, чтобы включить или выключить отслеживание.', title=title)
    if not found:
        text += _('\n\nНичего не найдено (нет доступа или список пуст).')
    return text, InlineKeyboardMarkup(rows)


QUIET_OPTS = (None, ("23:00", "06:00"), ("23:00", "08:00"), ("00:00", "07:00"), ("22:00", "09:00"))


def quiet_view() -> tuple[str, InlineKeyboardMarkup]:
    q = CFG.get("quiet_hours")
    cur = (q["start"], q["end"]) if q else None
    btns = [Btn(("• " if cur == o else "") + (f"{o[0]}–{o[1]}" if o else _('Выкл')),
                callback_data=f"quiet:{o[0]}-{o[1]}" if o else "quiet:off") for o in QUIET_OPTS]
    return (_('🌙 <b>Тихие часы</b>\n'
              'В это время приходят только критичные алерты: упала служба, контейнер или процесс. Остальные придут '
              'утром, если проблема не исчезнет.'),
            kb(btns[:3], btns[3:], [back()]))


def remind_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = CFG.get("remind_min") or 0
    btns = [Btn(("• " if cur == m else "") + (_('{m} мин', m=m) if m else _('Выкл')), callback_data=f"remind:{m}")
            for m in (0, 30, 60, 180)]
    return (_('⏰ <b>Напоминания</b>\nПовторять алерт, пока проблема не решена.'), kb(btns, [back()]))


def summary_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = CFG.get("daily_summary")
    btns = [Btn(("• " if cur == t else "") + (t or _('Выкл')), callback_data=f"summary:{t or 'off'}")
            for t in (None, "09:00", "20:00")]
    wk = CFG.get("weekly_report")
    wbtns = [Btn(("• " if wk == t else "") + (t or _('Выкл')), callback_data=f"wk:time:{t or 'off'}")
             for t in (None, "09:00", "20:00")]
    mo = CFG.get("monthly_report")
    mbtns = [Btn(("• " if mo == t else "") + (t or _('Выкл')), callback_data=f"mo:time:{t or 'off'}")
             for t in (None, "09:00", "20:00")]
    return (_('📋 <b>Сводки</b>\n'
              'Ежедневная: состояние сервера и алерты за сутки.\n'
              'Недельная (по понедельникам): инциденты и простой, доступность сайтов, нагрузка, события, бэкапы и '
              'график за 7 дней.') + "\n" + _('Месячная (1-го числа): отчёт о серверах за прошлый месяц и оплата '
                                              'всех серверов в месяц с итогом в одной валюте.'),
            kb([Btn(_('Каждый день:'), callback_data="noop")], btns, [Btn(_('По понедельникам:'), callback_data="noop")],
               wbtns, [Btn(_('📅 Прислать недельный отчёт сейчас'), callback_data="wk:now")],
               [Btn(_('1-го числа:'), callback_data="noop")], mbtns,
               [Btn(report_sched_btn(), callback_data="rep:sched")], [back()]))


def docker_view() -> tuple[str, InlineKeyboardMarkup]:
    auto = bool(CFG.get("containers_auto"))
    logs_on = CFG.get("log_alerts", True)
    every = CFG.get("log_alert_min") or 15
    rows = [[Btn(_('{onoff} Отслеживать все контейнеры', onoff=onoff(auto)), callback_data="dk:auto")],
            [Btn(_('{onoff} Алерты на ошибки в логах', onoff=onoff(logs_on)), callback_data="dk:logs")]]
    if logs_on:
        rows.append([Btn(("• " if every == m else "") + _('не чаще 1 раза в {m} мин',
                                                          m=m), callback_data=f"dk:every:{m}")
                     for m in (15, 60)])
    rows.append([Btn(_('{onoff} Новые версии образов', onoff=onoff(CFG.get("image_alerts", True))),
                     callback_data="dk:img")])
    rows.append([Btn(_('🔎 Проверить образы сейчас'), callback_data="dk:imgnow")])
    rows.append([back()])
    return (_('🐳 <b>Docker</b>\n'
              'Все контейнеры: бот сам добавляет каждый контейнер, который видел работающим, и пишет, если он '
              'остановился или перезапустился.\n'
              'Ошибки в логах: строки с Traceback, ERROR, CRITICAL, Exception, FATAL.\n'
              'Новые версии образов: раз в день в 10:30 бот сверяет образы контейнеров на всех серверах с реестром '
              '(Docker Hub, ghcr.io и др.) и пишет, если вышла новая версия того же тега.'),
            InlineKeyboardMarkup(rows))


def security_view() -> tuple[str, InlineKeyboardMarkup]:
    thr = CFG.get("ssh_fail_threshold", 30)
    ab_thr = int(CFG.get("autoban_threshold") or 10)
    ab_h = int(CFG.get("autoban_hours") if CFG.get("autoban_hours") is not None else 24)
    rows = [[Btn(_('{onoff} Входы по SSH и подбор пароля',
                   onoff=onoff(CFG.get('ssh_alerts', True))), callback_data="sec:ssh_alerts")],
            [Btn(_('{onoff} Сообщать о каждом входе',
                   onoff=onoff(CFG.get('ssh_alert_all_logins'))), callback_data="sec:ssh_alert_all_logins")],
            [Btn(("• " if thr == n else "") + _('≥{n} попыток',
                                                n=n), callback_data=f"secthr:{n}") for n in (30, 100, 300)],
            [Btn(_('{onoff} Автобан при подборе пароля',
                   onoff=onoff(CFG.get('autoban', True))), callback_data="sec:autoban")],
            [Btn(("• " if ab_thr == n else "") + _('≥{n} с IP', n=n), callback_data=f"abthr:{n}") for n in (5, 10, 20)],
            [Btn(("• " if ab_h == h else "") + security.ban_duration_text(h, bare=True),
                 callback_data=f"abh:{h}") for h in (1, 24, 168, 0)],
            [Btn(_('{onoff} Новые открытые порты',
                   onoff=onoff(CFG.get('port_alerts', True))), callback_data="sec:port_alerts")],
            [Btn(_('{onoff} Обновления безопасности',
                   onoff=onoff(CFG.get('update_alerts', True))), callback_data="sec:update_alerts")],
            [Btn(_('{onoff} И обычные обновления пакетов',
                   onoff=onoff(CFG.get('update_alerts_all'))), callback_data="sec:update_alerts_all"),
             Btn(_('📦 Список'), callback_data="pkg:view:new")],
            [Btn(_('🧽 Забыть известные IP ({len})', len=len(STATE.known_ips)), callback_data="secforget")],
            [b for b in [act_btn(_('🚫 Заблокированные IP'), "act:banned")] if b],
            [back()]]
    hb = CFG.get("heartbeat_url")
    hb_text = (_('не настроен') if not hb else
               _('работает') if STATE.heartbeat_ok else _('не доходит') if STATE.heartbeat_ok is False else _('ждёт первой проверки'))
    text = (_('🛡 <b>Безопасность</b>\n'
              'Известные IP для входа по SSH: {escape}\n'
              '{ports}\n'
              'Порт «из интернета» может быть закрыт файрволом: бот смотрит, кто слушает, а не правила.\n'
              'Внешний контроль (heartbeat_url в config.yaml): {hb_text}\n'
              'Подбор пароля: алерт, если неудачных попыток за 10 минут больше порога, не чаще раза в час.\n',
              escape=html.escape(', '.join(STATE.known_ips) or _('пока нет')), ports='\n'.join(checks.port_lines(security.listening_ports())) or _('🚪 Порты: не удалось проверить'), hb_text=hb_text)
            + (_('Автобан: IP с {ab_thr} и больше неудачными попытками за 10 минут блокируется {ban_duration_text}. '
                 'IP, с которых входили по SSH за 30 дней, и открытые сейчас SSH-сессии не блокируются.',
                 ab_thr=ab_thr, ban_duration_text=security.ban_duration_text(ab_h)) if CFG.get("autoban", True) else _('Автобан: выкл')))
    return text, InlineKeyboardMarkup(rows)


probe_id = short_id

LATEST: dict = {}  # последняя проверка GitHub: {"sha", "message", "date", "changes", "checked", "error"}


def update_repo() -> str:
    """Репозиторий, из которого ставит обновления помощник (/etc/monitor-bot/update-repo или по умолчанию).
    Берём его же, иначе бот показал бы изменения одного репозитория, а помощник поставил бы код из другого."""
    return updater.helper_repo() or updater.DEFAULT_REPO


def check_updates() -> None:
    cur = updater.current().get("sha")
    try:
        info = updater.latest(update_repo())
        info["changes"] = updater.changes(update_repo(), cur, info["sha"]) if cur and cur != info["sha"] else []
        info["error"] = None
    except Exception as e:  # noqa: BLE001
        info = {"error": str(e)[:200]}
    info["checked"] = time.time()
    LATEST.clear()
    LATEST.update(info)


def update_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = updater.current()
    lines = [_('⬆️ <b>Обновление бота</b>'),
             _('Сейчас: {short}', short=updater.short(cur.get('sha')))
             + (_(', установлена {age_text}',
                  age_text=updater.age_text(cur.get('installed'))) if cur.get("installed") else "")]
    rows = [[Btn(_('🔍 Проверить обновления'), callback_data="up:check")]]
    if LATEST.get("error"):
        lines.append(_('Не удалось проверить GitHub: {escape}', escape=html.escape(LATEST['error'])))
    elif LATEST.get("sha"):
        if LATEST["sha"] == cur.get("sha"):
            lines.append(_('✅ Установлена последняя версия'))
        else:
            lines.append(_('Доступна версия {sha}: {escape}',
                           sha=LATEST['sha'][:7], escape=html.escape(LATEST['message'])))
            for c in LATEST.get("changes") or []:
                lines.append(f"  • {html.escape(c)}")
            if actions_on():
                rows.append([Btn(_('⬆️ Обновить до {sha}',
                                   sha=LATEST['sha'][:7]), callback_data=f"up:go:{LATEST['sha']}")])
    lines.append(_('\n'
                   'Перед обновлением бот прогоняет тесты новой версии и сохраняет копию текущей. Если новая версия '
                   'не запустится, бот сам вернёт прежнюю. Помощник с правами root, sudoers и файл службы так не '
                   'обновляются, это делается вручную.'))
    if actions_on():
        rows.append([Btn(_('🧽 Удалить старые копии кода'), callback_data="up:prune")])
    rows.append([back()])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def report_update(bot) -> None:
    """Сообщить результат обновления один раз (файл пишет помощник)."""
    res = await asyncio.to_thread(updater.last_result)
    if not res or res.get("finished") == STATE.update_reported:
        return
    STATE.update_reported = res.get("finished")
    STATE.save()
    await broadcast(bot, f"<b>{html.escape(host())}</b>\n{html.escape(updater.result_text(res))}", kind="update")


def pkg_view(from_all: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    """Доступные обновления пакетов Ubuntu и кнопки установки. Блокирующая (apt), вызывать в потоке.
    Окно такое же, как у серверов с агентом (rupd_view). from_all — открыто из отчёта по всем серверам (fleet):
    «Назад» ведёт туда."""
    pkgs = pkgupdates.upgradable()
    busy = pkgupdates.running()
    reboot = pkgupdates.reboot_info()
    extra = []
    if reboot is not None:
        extra.append(_('♻️ Серверу нужна перезагрузка')
                     + (f" ({html.escape(pkgupdates.names_short(reboot))})" if reboot else ""))
    if busy:
        extra.append(_('⏳ Сейчас идёт установка обновлений, результат придёт отдельным сообщением.'))
    age = pkgupdates.lists_age()
    text = pkgupdates.view_text(host(), pkgs, local_dt(age) if age else None, extra)
    rows = [[Btn(_('🔍 Проверить заново'), callback_data="pkg:refresh:all" if from_all else "pkg:refresh"),
             Btn(_('⬅️ Назад'), callback_data="fu:view" if from_all else "status")]]
    if actions_on() and pkgs and not busy:
        sec = sum(p.security for p in pkgs)
        if sec:
            rows.append([Btn(_('🛡 Установить обновления безопасности ({n})', n=sec), callback_data="pkg:go:security")])
        n_all = len(pkgupdates.installable(pkgs, "all"))
        if n_all:
            rows.append([Btn(_('⬆️ Установить все ({n})', n=n_all), callback_data="pkg:go:all")])
    if actions_on() and reboot is not None:
        rows.append([Btn(_('🔄 Перезагрузить сервер'), callback_data="act:reboot")])
    return text, InlineKeyboardMarkup(rows)


async def report_apt(bot) -> None:
    """Сообщить результат установки обновлений один раз (файл пишет помощник)."""
    res = await asyncio.to_thread(pkgupdates.last_result)
    if not res or res.get("finished") == STATE.apt_reported:
        return
    first = STATE.apt_reported is None and time.time() - (res.get("finished") or 0) > 3600
    STATE.apt_reported = res.get("finished")
    STATE.save()
    pkgupdates.invalidate()  # после установки список в карточке статуса устарел
    if first:
        return  # старый результат (например, после обновления бота) не присылаем
    if res.get("left") and "phased" not in res:
        # какие из оставшихся Ubuntu выпускает поэтапно: они не ошибка, придут позже
        h = await asyncio.to_thread(pkgupdates.held)
        res["phased"] = [n for n in res["left"] if h.get(n) == "phased"]
    rows = [[Btn(_('📦 Обновления пакетов'), callback_data="pkg:view:new")]]
    if res.get("reboot_required") and actions_on():
        rows.append([Btn(_('🔄 Перезагрузить сервер'), callback_data="act:reboot")])
    await broadcast(bot, f"<b>{html.escape(host())}</b>\n{html.escape(pkgupdates.result_text(res))}",
                    InlineKeyboardMarkup(rows), kind="packages")


BACKUP_TIMES = (None, "03:45", "05:00")
OFFSITE_OPTS = (None, 48, 72, 168)


def backup_kb() -> InlineKeyboardMarkup:
    t = CFG.get("backup_time")
    rows = [[Btn(_('💾 Сделать копию бота сейчас'), callback_data="bk:make")],
            [Btn(_('📤 Прислать копию бота'), callback_data="bk:send:own")]]
    for i, st in enumerate(backups.watched_status() or []):
        name = Path(st["path"]).name or st["path"]
        rows.append([Btn(_('📤 Прислать {name}', name=name[:30]), callback_data=f"bk:send:{i}")])
    rows.append([Btn(("• " if t == o else "") + (o or _('Не делать')), callback_data=f"bk:time:{o or 'off'}")
                 for o in BACKUP_TIMES])
    rows.append([Btn(_('{onoff} Каждый день присылать копии сюда', onoff=onoff(CFG.get('backup_send_daily'))),
                     callback_data="bk:daily")])
    rows.append([Btn(_('{onoff} Алерт, если бэкап устарел',
                       onoff=onoff(CFG.get('backup_alerts', True))), callback_data="bk:alerts")])
    lim = CFG.get("offsite_max_age_h")
    rows.append([Btn(_('💻 ПК:'), callback_data="noop")] +
                [Btn(("• " if lim == o else "") + (_('{v} дн.', v=o // 24) if o else _('выкл')),
                     callback_data=f"bk:pc:{o or 'off'}")
                 for o in OFFSITE_OPTS])
    rows.append([Btn(_('🧪 Проверить копии сейчас'), callback_data="bk:verify")])
    rows.append([Btn(_('{onoff} Проверять копии по воскресеньям', onoff=onoff(CFG.get('verify_backups', True))),
                     callback_data="bk:vauto")])
    rows.append([Btn(_('🔄 Обновить'), callback_data="bk:refresh"), back()])
    return InlineKeyboardMarkup(rows)


def verify_line() -> str:
    v = STATE.verify_last
    if not v:
        return _('🧪 Копии ещё не проверялись')
    bad = [r for r in v.get("results") or [] if not r.get("ok")]
    when = local_dt(v["ts"])
    return (_('🧪 Проверка {when}: ', when=when) + (_('все копии читаются целиком') if not bad else
            _('есть проблемы: ') + ", ".join(html.escape(str(r.get("path"))) for r in bad)))


def backup_view() -> tuple[str, InlineKeyboardMarkup]:
    text = backups.status_text(CFG, S.dir) + "\n" + verify_line() + (
        _('\n'
          '\n'
          'Копия бота: config.yaml (с токеном), настройки, состояние алертов, история метрик. Лежит на этом же '
          'сервере, поэтому полезно присылать её сюда или забирать на ПК. Не пересылайте её никому.'))
    return text, backup_kb()


async def send_file(bot, chat_id: int, path: Path, caption: str) -> None:
    with open(path, "rb") as f:
        await bot.send_document(chat_id, document=f, filename=path.name, caption=caption)


async def send_backups(bot, chat_ids: list[int], own: Path | None = None, watched: bool = True) -> list[str]:
    """Отправить копию бота и последние чужие копии. Возвращает список ошибок."""
    errors = []
    if own is None:
        files = backups.own_files(S.dir)
        own = backups.own_dir(S.dir) / files[0][0] if files else None
    if own is not None:
        for c in chat_ids:
            await send_file(bot, c, own, _('💾 Копия бота {HOST}. Внутри токен, не пересылайте.', HOST=host()))
    if watched:
        for i, st in enumerate(await asyncio.to_thread(backups.watched_status) or []):
            path, err = await asyncio.to_thread(backups.fetch, i)
            if path is None:
                errors.append(f"{st['path']}: {err}")
                continue
            for c in chat_ids:
                await send_file(bot, c, path, _('💾 {path} на {HOST}', path=st['path'], HOST=host()))
    return errors


def smart_view() -> tuple[str, InlineKeyboardMarkup]:
    rows = [[Btn(_('{onoff} Необычная нагрузка для этого часа', onoff=onoff(CFG.get('anomaly_alerts', True))),
                 callback_data="sm:anomaly_alerts")],
            [Btn(_('{onoff} Память растёт и скоро закончится', onoff=onoff(CFG.get('ram_trend_alerts', True))),
                 callback_data="sm:ram_trend_alerts")],
            [Btn(_('{onoff} Много алертов сразу — одним сообщением', onoff=onoff(CFG.get('group_alerts', True))),
                 callback_data="sm:group_alerts")],
            [Btn(("• " if (CFG.get("disk_forecast_days", 14) or 0) == d else "")
                 + (_('💽 выкл') if d == 0 else _('💽 {d} дн.', d=d)), callback_data=f"smd:{d}")
             for d in (0, 7, 14, 30)],
            [back()]]
    text = (_('🧠 <b>Умные алерты</b>\n'
              'Необычная нагрузка: бот знает, сколько CPU и RAM обычно бывает в этот час (по истории за 14 дней), и '
              'пишет, если 15 минут подряд намного больше обычного, даже когда до порога далеко. Начинает работать, '
              'когда накопится 3 дня истории.\n'
              'Память растёт: если RAM ровно растёт 6 часов и при таком темпе закончится меньше чем через 12 часов '
              '(похоже на утечку). Не чаще раза в 6 часов.\n'
              'Прогноз диска (💽): если по темпу за 7 дней диск / заполнится раньше выбранного срока — на любом из '
              'серверов. Не чаще раза в сутки на сервер.\n'
              'Под каждым алертом: «✔️ Принял» — без напоминаний, пока проблема не исчезнет; «💤 Этот на 1 ч» — '
              'молчать только об этой проблеме.'))
    return text, InlineKeyboardMarkup(rows)


PROBES_HELP = (N_('Добавить: <code>/probe https://site.ru</code>\n'
                  'Текст на странице: <code>/probe https://site.ru/health | OK</code>\n'
                  'Порт: <code>/probe tcp://host:5432</code>, ping: <code>/probe ping://1.1.1.1</code>, DNS: '
                  '<code>/probe dns://site.ru</code>'))


def probes_view() -> tuple[str, InlineKeyboardMarkup]:
    raws = list(CFG.get("probes") or [])
    fails = int(CFG.get("probe_fail_count") or 2)
    ssl_on = CFG.get("ssl_alerts", True)
    rows = [[Btn(f"🗑 {r[:40]}", callback_data=f"pr:del:{probe_id(r)}")] for r in raws]
    if raws:
        rows.append([Btn(_('▶️ Проверить сейчас'), callback_data="pr:run")])
    rows.append([Btn(("• " if fails == n else "") + _('алерт после {n} неудач', n=n), callback_data=f"pr:fails:{n}")
                 for n in (1, 2, 3)])
    rows.append([Btn(_('{onoff} Предупреждать об окончании SSL', onoff=onoff(ssl_on)), callback_data="pr:ssl")])
    rows.append([back()])
    body = probes.probes_text(CFG, STATE) if raws else _('🌐 <b>Проверки снаружи</b>\nПока ничего не проверяется.')
    text = (_('{body}\n'
              '\n'
              'Бот проверяет цели каждые {check_interval_sec} с. Падение сайта приходит и в тихие часы. SSL: '
              'предупреждения за 14, 7, 3 и 1 день до окончания.\n'
              'Нажмите на цель, чтобы удалить её.\n'
              '\n'
              '{PROBES_HELP}',
              body=body, check_interval_sec=CFG.get('check_interval_sec', 60), PROBES_HELP=_(PROBES_HELP)))
    return text, InlineKeyboardMarkup(rows)


def run_probes_now() -> None:
    raws = list(CFG.get("probes") or [])
    now = time.time()
    for raw, (ok, detail, ms) in probes.run_all(raws, float(CFG.get("probe_timeout") or 10)).items():
        STATE.probe_last[raw] = [ok, detail, ms, now]
    for host, port in probes.https_hosts(raws):
        days = probes.ssl_days_left(host, port)
        if days is not None:
            k = probes.host_key(host, port)
            STATE.ssl_days[k] = days
            STATE.ssl_checked[k] = now
    STATE.save()


def report_sched_btn() -> str:
    t = CFG.get("daily_report")
    return _('⏰ Каждый день в {t}', t=t) if t else _('⏰ Присылать каждый день…')


COMMANDS = [("status", N_('📊 Состояние сервера')), ("procs", N_('🔝 Процессы по CPU')), ("mem", N_('💾 Процессы по памяти')),
            ("services", N_('⚙️ Службы и контейнеры')), ("servers", B_SERVERS),("net", N_('🌐 Сеть и диск')), ("speed", N_('🚀 Тест скорости')), ("alerts", N_('🚨 Активные алерты')), ("incidents", N_('📒 Журнал инцидентов')), ("report", N_('📋 Отчёт о серверах: сутки, неделя, месяц, дата')), ("billing", N_('💰 Оплата серверов')), ("stock", N_('📦 Наличие тарифов')), ("hosting", N_('📣 Новости хостингов')), ("chart", N_('📈 График за сутки')),
            ("logs", N_('📜 Логи контейнера')), ("probe", N_('🌐 Сайты и порты')), ("backup", N_('🗄 Резервные копии')),
            ("actions", N_('🧰 Действия с сервером')), ("clean", N_('🧹 Очистка от мусора (/clean сервер)')), ("updates", N_('⬆️ Обновления серверов')), ("settings", N_('🛠 Настройки')), ("name", N_('🏷 Имя сервера')), ("mute", N_('🔕 Выключить уведомления на 1 ч')),
            ("unmute", N_('🔔 Включить уведомления')),
            ("maint", N_('🔧 Обслуживание 30 мин (/maint 2h, /maint off)',
                         )), ("lang", LANG_BTN), ("start", N_('👋 Клавиатура и помощь'))]


async def register_commands(bot) -> None:
    """Кнопка «Меню» в Telegram: список команд на текущем языке."""
    try:
        await bot.set_my_commands([BotCommand(c, _(d)) for c, d in COMMANDS])
    except Exception:
        log.exception("Не удалось зарегистрировать команды")

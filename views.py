"""Клавиатуры и тексты: карточка сервера, список серверов, алерты, процессы, службы, графики, логи."""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
import time

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, KeyboardButton,
                      ReplyKeyboardMarkup, Update)

import actions
import checks
import history
import remote
import updater
import i18n
from i18n import N_, _
from tgcore import ACT, CFG, HIST, S, STATE, host, kb, log, send, short_id

# ---------- Клавиатуры ----------

B_STATUS, B_PROCS, B_SERVICES, B_ALERTS, B_SETTINGS = N_('📊 Статус'), N_('🔝 Процессы'), N_('⚙️ Службы'), N_('🚨 Алерты'), N_('🛠 Настройки')
B_REPORT = N_('📋 Отчёт')
B_BILLING = N_('💰 Оплата')
B_SERVERS = N_('🖥 Серверы')
B_NEWS = N_('📣 Хостинги')
B_STOCK = N_('📦 Тарифы')
B_UPDATES = N_('⬆️ Обновления')

def main_kb() -> ReplyKeyboardMarkup:
    """Клавиатура внизу чата на текущем языке. После смены языка её присылают заново."""
    return ReplyKeyboardMarkup(
        [[KeyboardButton(_(B_SERVERS)), KeyboardButton(_(B_ALERTS)), KeyboardButton(_(B_NEWS))],
         [KeyboardButton(_(B_REPORT)), KeyboardButton(_(B_BILLING)), KeyboardButton(_(B_STOCK))],
         [KeyboardButton(_(B_UPDATES)), KeyboardButton(_(B_SETTINGS))]],
        resize_keyboard=True, is_persistent=True)

def all_servers_btn() -> Btn | None:
    """«⬅️ Все серверы» под карточкой сервера — если серверов больше одного."""
    return Btn(_('⬅️ Все серверы'), callback_data="servers") if remote.servers(CFG) else None

def status_kb() -> InlineKeyboardMarkup:
    """Карточка своего сервера: те же кнопки и в том же порядке, что у другого сервера (rcard_kb)."""
    return kb([Btn(_('🔄 Обновить'), callback_data="status"), Btn(_('📈 График'), callback_data="chart:24h")],
              [Btn(_('🔝 Процессы'), callback_data="procs:cpu:10"),
               Btn(_('⚙️ Службы и логи'), callback_data="services")],
              [Btn(_('🌐 Сеть и диск'), callback_data="net"), Btn(_('📦 Обновления'), callback_data="pkg:view:new")],
              [b for b in [Btn(_('🚀 Тест скорости'), callback_data="speed"), act_btn(_('🧹 Очистка'), "cl:.:s")] if b],
              [b for b in [act_btn(_('🧰 Действия'), "act:local"),
                           act_btn(_('🚫 Заблокированные IP'), "act:banned")] if b],
              [b for b in [all_servers_btn()] if b])


def traffic_numbers(hist, now: float) -> tuple[int, int, int, int] | None:
    """Принято и передано за сутки и с начала месяца (по истории): (сутки ↓, сутки ↑, месяц ↓, месяц ↑)."""
    if hist is None:
        return None
    month = dt.datetime.fromtimestamp(now, checks.tz(CFG)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        rows = hist.rows(month.timestamp(), now)
        day = [r for r in rows if r[0] >= now - 86400] if month.timestamp() <= now - 86400 \
            else hist.rows(now - 86400, now)
    except Exception:
        log.exception("Не удалось прочитать историю трафика для сводки серверов")
        return None
    if len(day) < 2:
        return None
    return history._traffic(day) + history._traffic(rows)


def traffic_line(hist, now: float) -> str | None:
    """Вторая строка сводки «🖥 Серверы»: принято ↓ и передано ↑ за сутки и с начала месяца (по истории)."""
    t = traffic_numbers(hist, now)
    if t is None:
        return None
    d_rx, d_tx, m_rx, m_tx = t
    return "    " + _('🌐 сутки ↓ {drx} ↑ {dtx} · месяц ↓ {mrx} ↑ {mtx}',
                      drx=checks.fmt_bytes(d_rx), dtx=checks.fmt_bytes(d_tx),
                      mrx=checks.fmt_bytes(m_rx), mtx=checks.fmt_bytes(m_tx))


def server_line(name: str, row: tuple | None, alerts: int, no_link: bool = False) -> str:
    """Строка сводки «🖥 Серверы»: значок, имя, CPU/RAM/диск из последней точки истории, число алертов."""
    icon = "📡" if no_link else "🔴" if alerts else "🟢"
    text = f"{icon} <b>{html.escape(name)}</b>"
    if row:
        __, cpu, ram, disk = row[:4]
        parts = [f"CPU {cpu:.0f}%" if cpu is not None else None, f"RAM {ram:.0f}%" if ram is not None else None,
                 _('диск {n:.0f}%', n=disk) if disk is not None else None]
        text += " · " + " · ".join(p for p in parts if p)
    if no_link:
        text += " · " + _('нет связи')
    elif alerts:
        text += " · " + _('алертов: {n}', n=alerts)
    return text


def last_row(hist, now: float) -> tuple | None:
    """Последняя точка истории за 10 минут (история пишется раз в минуту)."""
    try:
        rows = hist.rows(now - 600, now) if hist is not None else []
    except Exception:
        log.exception("Не удалось прочитать историю для сводки серверов")
        rows = []
    return rows[-1] if rows else None


def servers_view() -> tuple[str, InlineKeyboardMarkup]:
    """«🖥 Серверы»: по строке на сервер и кнопка каждого. Блокирующая (читает историю из SQLite)."""
    now = time.time()
    srvs = remote.servers(CFG)
    local_alerts = sum(1 for k in STATE.active if not remote.is_remote(k))
    lines = [server_line(host(), last_row(HIST, now), local_alerts), traffic_line(HIST, now)]
    for srv in srvs:
        name = srv["name"]
        n = sum(1 for k in STATE.active if remote.split_key(k)[0] == name)
        hist = remote.history(name, S.dir)
        lines += [server_line(remote.label(name), last_row(hist, now), n, no_link=bool(remote.ERRORS.get(name))),
                  traffic_line(hist, now)]
    lines = [x for x in lines if x]
    rows = [[Btn(f"🖥 {host()}", callback_data="status")]]
    rows += [[Btn(f"🖥 {remote.label(x['name'])}", callback_data=f"rs:{x['name']}:card")] for x in srvs]
    rows.append([Btn(_('🔄 Обновить'), callback_data="servers")])
    return _('🖥 <b>Серверы</b>') + "\n" + "\n".join(lines), InlineKeyboardMarkup(rows)


def procs_kb(by: str, n: int) -> InlineKeyboardMarkup:
    other = "mem" if by == "cpu" else "cpu"
    return kb([Btn(_('🔄 Обновить'), callback_data=f"procs:{by}:{n}"),
               Btn(_('По RAM') if other == "mem" else _('По CPU'), callback_data=f"procs:{other}:{n}")],
              [Btn(_('Показать 20') if n == 10 else _('Показать 10'), callback_data=f"procs:{by}:{20 if n == 10 else 10}")]
              + ([Btn(_('⛔ Остановить…'), callback_data="act:killmenu")] if actions_on() else []))


def actions_on() -> bool:
    return bool(CFG.get("actions_enabled", True))


def action_services() -> list[str]:
    return list(CFG.get("action_services") or [])


def act_btn(label: str, data: str) -> Btn | None:
    return Btn(label, callback_data=data) if actions_on() and len(data.encode()) <= 64 else None


def log_names() -> list[str]:
    """Чьи логи можно смотреть: контейнеры и службы из log_services."""
    names = checks.watched_containers(CFG, STATE)
    return names + [s for s in checks.log_services(CFG) if s not in names]


def is_service_log(name: str) -> bool:
    return name in checks.log_services(CFG) and name not in checks.watched_containers(CFG, STATE)


def logs_btn(name: str, label: str | None = None) -> Btn | None:
    data = f"logs:{name}"
    return Btn(label or f"📜 {name}", callback_data=data) if len(data.encode()) <= 60 else None


def services_kb() -> InlineKeyboardMarkup:
    logs = [b for b in (logs_btn(c) for c in log_names()) if b]
    return kb([Btn(_('🔄 Обновить'), callback_data="services"),
               Btn(_('✏️ Что отслеживать'), callback_data="set:watch")],
              *[logs[i:i + 2] for i in range(0, len(logs), 2)],
              [b for b in [act_btn(_('🧰 Действия'), "act:local"), Btn(_('⬅️ Назад'), callback_data="status")] if b])


def active_key(kid: str) -> str | None:
    return next((k for k in STATE.active if short_id(k) == kid), None)


def alert_kb(key: str | None = None, ackable: bool = False) -> InlineKeyboardMarkup:
    extra = []
    fix = None
    status_btn = Btn(_('📊 Статус сейчас'), callback_data="status:new")
    if remote.is_remote(key):  # другой сервер: кнопки ведут к его агенту, не к своему серверу
        srv, k = remote.split_key(key)
        status_btn = Btn(_('📊 Статус сейчас'), callback_data=f"rs:{srv}:card:new")
        target = k.split(":", 1)[-1]
        if k.startswith(("svc:", "slog:")):
            if k.startswith("slog:"):
                b = rbtn(_('📜 Логи'), f"rs:{srv}:logs:svc:{target}")
                if b:
                    extra.append(b)
            if target in (remote.last_data(srv).get("allowed_services") or []):
                fix = act_btn(_('♻️ Перезапустить'), f"rs:{srv}:do:svc:{target}")
        elif k.startswith("ctr:"):
            b = rbtn(_('📜 Логи'), f"rs:{srv}:logs:ctr:{target}")
            if b:
                extra.append(b)
            fix = act_btn(_('♻️ Перезапустить'), f"rs:{srv}:do:ctr:{target}")
        elif k.startswith("brute:"):
            fix = act_btn(_('🚫 Заблокировать {key}', key=target), f"rs:{srv}:do:ban:{target}")
        elif k == "apt:updates":
            extra.append(Btn(_('📦 Показать и установить'), callback_data=f"rs:{srv}:upd:new"))
            extra.append(Btn(_('⬆️ Все серверы'), callback_data="fu:view:new"))
        elif k.startswith("disk"):
            fix = act_btn(_('🧹 Очистка'), f"cl:{srv}:s")
    elif key and key.startswith("slog:"):  # служба из log_services: журнал и перезапуск через systemctl
        b = logs_btn(checks.key_label(key), _('📜 Логи'))
        if b:
            extra.append(b)
        if checks.key_label(key) in action_services():
            fix = act_btn(_('♻️ Перезапустить'), f"act:svc:{checks.key_label(key)}")
    elif key and key.startswith(("ctr:", "log:")):
        b = logs_btn(checks.key_label(key), _('📜 Логи'))
        if b:
            extra.append(b)
        fix = act_btn(_('♻️ Перезапустить'), f"act:ctr:{checks.key_label(key)}")
    elif key and key.startswith("svc:") and checks.key_label(key) in action_services():
        fix = act_btn(_('♻️ Перезапустить'), f"act:svc:{checks.key_label(key)}")
    elif key and key.startswith("disk:"):
        fix = act_btn(_('🧹 Очистка'), "act:clean")
    elif key and key.startswith("brute:"):
        fix = act_btn(_('🚫 Заблокировать {key}', key=key[6:]), f"act:ban:{key[6:]}")
    ack = None
    if ackable and key:
        ack = [Btn(_('✔️ Принял'), callback_data=f"ack:{short_id(key)}"),
               Btn(_('💤 Этот на 1 ч'), callback_data=f"snz:{short_id(key)}")]
    return kb(ack,
              [Btn(_('🔕 Все на 1 ч'), callback_data="mute:3600:a"), Btn(_('🌙 До утра'), callback_data="mute:morning:a")],
              [status_btn] + extra,
              [fix] if fix else None)


def alert_text(a) -> str:
    title = remote.label(a.server) if a.server else host()
    body = a.text.replace(f"[{title}] ", "", 1) if a.server else a.text  # имя сервера и так в заголовке
    return f"<b>{html.escape(title)}</b>\n{html.escape(body)}"


def group_text(alerts: list) -> str:
    lines = [f"<b>{html.escape(host())}</b>", _('Сразу {len} событий:', len=len(alerts))]
    for a in alerts:
        # у событий другого сервера (вход по SSH, перезапуск контейнера) имени сервера в тексте нет — добавляем
        srv = getattr(a, "server", None)
        srv = remote.label(srv) if srv else srv
        prefix = f"[{srv}] " if srv and not a.text.startswith(f"[{srv}] ") else ""
        lines.append("• " + html.escape((prefix + a.text)[:300]))
    return "\n".join(lines)   # длинный текст на части делит deliver


def group_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('✔️ Принять все'), callback_data="ackall"), Btn(_('🔕 Все на 1 ч'), callback_data="mute:3600:a")],
              [Btn(_('🚨 Активные алерты'), callback_data="alerts:new"), Btn(_('📊 Статус'), callback_data="status:new")])


def actions_menu() -> tuple[str, InlineKeyboardMarkup]:
    rows = []
    ctrs = [b for b in (act_btn(f"♻️ {c}", f"act:ctr:{c}") for c in checks.watched_containers(CFG, STATE)) if b]
    svcs = [b for b in (act_btn(f"♻️ {s}", f"act:svc:{s}") for s in action_services()) if b]
    rows += [ctrs[i:i + 2] for i in range(0, len(ctrs), 2)]
    rows += [svcs[i:i + 3] for i in range(0, len(svcs), 3)]
    rows.append([Btn(_('🧹 Очистка'), callback_data="act:clean"),
                 Btn(_('⛔ Остановить процесс'), callback_data="act:killmenu")])
    rows.append([Btn(_('📦 Обновления пакетов'), callback_data="pkg:view")])
    rows.append([Btn(_('📜 Журнал действий'), callback_data="act:log"),
                 Btn(_('🔄 Перезагрузить сервер'), callback_data="act:reboot")])
    rows.append([Btn(_('⬅️ Назад'), callback_data="status")])
    text = (f"🖥 <b>{html.escape(host())}</b>\n" + _('🧰 <b>Действия</b>\n'
              'Каждое действие нужно подтвердить. Контейнеры перезапускаются через помощник, службы — только из '
              'списка action_services в config.yaml.'))
    return text, InlineKeyboardMarkup(rows)


def actions_entry() -> tuple[str, InlineKeyboardMarkup]:
    """«🧰 Действия» и /actions: если есть другие серверы — сначала выбор сервера, потом его меню."""
    srvs = remote.servers(CFG)
    if not srvs:
        return actions_menu()
    rows = [[Btn(f"🖥 {host()}", callback_data="act:local")]]
    rows += [[Btn(f"🖥 {remote.label(s['name'])}", callback_data=f"rs:{s['name']}:menu")] for s in srvs]
    return _('🧰 <b>Действия</b>\nНа каком сервере?'), InlineKeyboardMarkup(rows)


def split_server(args: list[str] | None) -> tuple[str | None, list[str]]:
    """Имя сервера среди аргументов команды (/procs ovh, /ban 1.2.3.4 ovh): (имя, остальные аргументы).
    Имя другого сервера — оно само; имя своего — ""; не указано — None (свой сервер, как раньше).
    Берётся первое совпадение, без учёта регистра."""
    name, rest = None, []
    for a in args or []:
        low = a.lower()
        if name is None and remote.find(a, CFG):
            name = remote.find(a, CFG)
        elif name is None and low == host().lower():
            name = ""
        else:
            rest.append(a)
    return name, rest


def confirm_kb(token: str, yes: str = N_('✅ Да, выполнить'), step: str = "") -> InlineKeyboardMarkup:
    """step — шаг подтверждения в данных кнопки: у второго шага перезагрузки «do:токен:2», чтобы быстрое двойное
    нажатие кнопки первого шага не прошло как второе подтверждение."""
    suffix = f":{step}" if step else ""
    return kb([Btn(_(yes), callback_data=f"do:{token}{suffix}"), Btn(_('✖️ Отмена'), callback_data=f"no:{token}")])


def actions_log_text() -> str:
    rows = ACT.last(10)
    if not rows:
        return _('📜 Журнал действий пуст')
    lines = [_('📜 <b>Последние действия</b>')]
    for r in rows:
        if len(r) >= 4:
            lines.append(f"{'✅' if r[3] == 'ok' else '❌'} {html.escape(r[0][5:16])} {html.escape(r[2])}")
    return "\n".join(lines)


def actions_week_text(now: float | None = None, show: int = 30) -> str:
    """«📜 Журнал действий за неделю»: что делали кнопками (кто нажал — chat_id не 0) и сколько сделал сам бот
    (автобан, снятие истёкших банов — chat_id 0)."""
    now = now or time.time()
    rows = ACT.since(now - 7 * 86400)
    lines = [_('📜 <b>Журнал действий за неделю</b>')]
    if not rows:
        lines.append(_('За неделю действий не было.'))
        return "\n".join(lines)
    auto = [r for r in rows if r[1] == "0"]
    manual = [r for r in rows if r[1] != "0"]
    ban = actions.describe(actions.Pending("ban", "")).strip()  # «блокировка IP» на текущем языке
    bans = sum(1 for r in auto if r[3] == "ok" and r[2].startswith(ban))
    errors = sum(1 for r in rows if r[3] != "ok")
    lines.append(_('Всего {n}: из Telegram — {m}, сам бот — {a} (из них блокировок IP — {b}). С ошибкой — {e}.',
                   n=len(rows), m=len(manual), a=len(auto), b=bans, e=errors))
    if manual:
        lines.append("")
        if len(manual) > show:
            lines.append(_('Последние {n} из Telegram:', n=show))
        for r in manual[-show:]:
            lines.append(f"{'✅' if r[3] == 'ok' else '❌'} {html.escape(r[0][5:16])} {html.escape(r[2])}")
    errs = [r for r in auto if r[3] != "ok"][-5:]
    if errs:
        lines += ["", _('Ошибки автоматических действий:')]
        for r in errs:
            lines.append(f"❌ {html.escape(r[0][5:16])} {html.escape(r[2])}: {html.escape((r[4] if len(r) > 4 else '')[:100])}")
    return "\n".join(lines)


def chart_kb(period: str) -> InlineKeyboardMarkup:
    return kb([Btn(("• " if p == period else "") + _(history.PERIOD_NAMES[p]), callback_data=f"chart:{p}:e")
               for p in history.PERIODS])


async def make_chart(period: str, server: str | None = None) -> tuple[bytes | None, str]:
    hist = remote.history(server, S.dir) if server else HIST
    png = await asyncio.to_thread(history.chart_png, hist, period, checks.tz(CFG), server or host())
    caption = await asyncio.to_thread(history.chart_caption, hist, period)
    return png, caption


async def send_chart(update: Update, period: str, server: str | None = None) -> None:
    png, caption = await make_chart(period, server)
    if png is None:
        await send(update, _('📈 Данных для графика пока нет: история копится раз в минуту, загляните чуть позже.'))
        return
    markup = rchart_kb(server, period) if server else chart_kb(period)
    await update.effective_message.reply_photo(png, caption=caption, reply_markup=markup)


def logs_kb(name: str, tail: int) -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data=f"logs:{name}:{tail}"),
               Btn(_('100 строк') if tail == 30 else _('30 строк'), callback_data=f"logs:{name}:{100 if tail == 30 else 30}")])


def alerts_kb() -> InlineKeyboardMarkup:
    rows = [[Btn(_('🔄 Обновить'), callback_data="alerts"), Btn(_('📒 Журнал'), callback_data="inc")]]
    now = time.time()
    if STATE.muted(now):
        rows.append([Btn(_('🔔 Включить уведомления'), callback_data="mute:off")])
    else:
        rows.append([Btn(_('🔕 1 ч'), callback_data="mute:3600"), Btn(_('🔕 3 ч'), callback_data="mute:10800"),
                     Btn(_('🌙 До утра'), callback_data="mute:morning")])
    if STATE.in_maintenance(now):
        rows.append([Btn(_('✅ Закончить обслуживание'), callback_data="mt:off")])
    else:
        rows.append([Btn(_('🔧 Обслуживание:'), callback_data="noop")] +
                    [Btn(t, callback_data=f"mt:{s}") for t, s in ((_('30 мин'), 1800), (_('1 ч'), 3600), (_('2 ч'), 7200))])
    return kb(*rows)


# ---------- Тексты ----------

def alerts_text() -> str:
    now = time.time()
    lines = []
    if STATE.muted(now):
        lines.append(_('🔕 Уведомления выключены до {fmt_local}', fmt_local=checks.fmt_local(CFG, STATE.mute_until)))
    if STATE.in_maintenance(now):
        lines.append(_('🔧 Идёт обслуживание до {fmt_local}: алерты не приходят, проблемы пишутся в журнал как '
                       'плановые',
                       fmt_local=checks.fmt_local(CFG, STATE.maint_until)))
    if checks.in_quiet_hours(CFG, now):
        lines.append(_('🌙 Сейчас тихие часы: приходят только критичные алерты'))
    if STATE.active:
        lines.append(_('🚨 <b>Активные алерты</b>'))
        for k in STATE.active:
            since = STATE.since.get(k)
            mins = _(' ({int} мин)', int=int((now - since) // 60)) if since else ""
            mark = ""
            if k in STATE.acked:
                mark = _(' ✔️ принято')
            elif STATE.snoozed.get(k, 0) > now:
                mark = _(' 💤 до {fmt_local}', fmt_local=checks.fmt_local(CFG, STATE.snoozed[k]))
            lines.append(html.escape(STATE.problems.get(k, checks.key_label(k))) + mins + mark)
    else:
        lines.append(_('✅ Активных алертов нет'))
    return "\n".join(lines)


def settings_text() -> str:
    th = CFG["thresholds"]
    q = CFG.get("quiet_hours")
    remind = CFG.get("remind_min") or 0
    summary = CFG.get("daily_summary")
    return "\n".join([
        _('🛠 <b>Настройки</b>'),
        _('CPU ≥ {cpu}%, RAM ≥ {ram}%, диск ≥ {disk}%', cpu=th.get('cpu'), ram=th.get('ram'), disk=th.get('disk')),
        _('Сколько должно держаться превышение: {v} мин', v=th.get('duration_sec', 300) // 60),
        _('Проверка каждые {check_interval_sec} с', check_interval_sec=CFG.get('check_interval_sec', 60)),
        _('Тихие часы: {start}–{end}', start=q['start'], end=q['end']) if q else _('Тихие часы: выкл'),
        _('Напоминать о нерешённой проблеме: каждые {remind} мин', remind=remind) if remind else _('Напоминания: выкл'),
        _('Ежедневная сводка: в {summary}', summary=summary) if summary else _('Ежедневная сводка: выкл'),
        _('Недельный отчёт: по понедельникам в {weekly_report}',
          weekly_report=CFG['weekly_report']) if CFG.get("weekly_report") else _('Недельный отчёт: выкл'),
        _('Отчёт о серверах за сутки: каждый день в {t}', t=CFG['daily_report']) if CFG.get("daily_report")
        else _('Отчёт о серверах за сутки: выкл'),
        _('Служб: {len}, контейнеров: {len2}, процессов: {len3}',
          len=len(CFG.get('services') or []), len2=len(CFG.get('containers') or []), len3=len(CFG.get('processes') or [])),
        "Docker: " + (_('все контейнеры') if CFG.get("containers_auto") else _('только из списка'))
        + (_(', ошибки в логах не чаще раза в {v} мин', v=CFG.get('log_alert_min') or 15) if CFG.get("log_alerts", True)
           else _(', ошибки в логах: выкл')),
        _('Проверок снаружи: {len}', len=len(CFG.get('probes') or []))
        + (_(', SSL предупреждать за {v} дн.',
             v=CFG.get('ssl_warn_days') or 14) if CFG.get("ssl_alerts", True) else ""),
        _('Имя сервера: {name}', name=html.escape(host())),
        _('Часовой пояс: {tz}', tz=CFG.get('tz')),
        _('Версия бота: {short}', short=updater.short(updater.current().get('sha'))),
        _('Язык: {name}', name=i18n.LANGS[i18n.lang()]),
    ])


def banned_ips() -> list[str] | None:
    """IP, заблокированные ботом (через помощник). None, если помощник не ответил."""
    ok, out = ACT._helper("banned-list", timeout=20)
    try:
        ips = json.loads(out) if ok else None
    except ValueError:
        return None
    return ips if isinstance(ips, list) else None




# ---------- Другие серверы: карточка как у своего ----------

def rbtn(label: str, data: str) -> Btn | None:
    return Btn(label, callback_data=data) if len(data.encode()) <= 64 else None


def rchart_kb(name: str, period: str) -> InlineKeyboardMarkup:
    return kb([Btn(("• " if p == period else "") + _(history.PERIOD_NAMES[p]), callback_data=f"rs:{name}:chart:{p}:e")
               for p in history.PERIODS])

"""Отчёт о состоянии серверов (/report, календарь, расписание), «💰 Оплата» и «📣 Хостинги»."""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import re
import time

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, InputMediaPhoto, Update)
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import billing
import capacity
import checks
import history
import remote
import report
import statusfeed
import stock
import i18n
from i18n import N_, _
from tgcore import (BILL, CFG, STOCK, HIST, INC, REP, S, STATE, allowed, broadcast, edit, host, kb, local_dt, log, onoff,
                    rows_of, send, short_id)
from views import actions_week_text, banned_ips, settings_text
from settings_menu import WAIT_NAME, backup_view, report_sched_btn, settings_kb

# ---------- Отчёт о состоянии серверов ----------

REPORT_ARGS = {"d": "d", "day": "d", "24h": "d", "w": "w", "week": "w", "7d": "w", "m": "m", "month": "m", "30d": "m"}

def report_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('За сутки'), callback_data="rep:d"), Btn(_('За неделю'), callback_data="rep:w"),
               Btn(_('За месяц'), callback_data="rep:m")],
              [Btn(_('📅 На дату…'), callback_data="rep:cal"), Btn(_('Вчера'), callback_data="rep:yday"),
               Btn(_('Прошлый месяц'), callback_data="rep:pm")],
              [Btn(report_sched_btn(), callback_data="rep:sched")],
              [Btn(_('{onoff} Графики в отчёте', onoff=onoff(CFG.get("report_charts", True))),
                   callback_data="rep:charts")],
              [Btn(_('📜 Журнал действий за неделю'), callback_data="rep:acts")])


# Расписание: отчёт за сутки каждый день в daily_report. Время выбирают кнопкой или присылают сообщением.
REPORT_TIMES = (None, "08:00", "09:00", "20:00")
WAIT_TIME_SEC = 300
WAIT_TIME: dict[int, float] = {}  # чат → до какого времени ждём от него время сообщением


def parse_hm(text: str) -> str | None:
    """«8:30», «08.30», «0830» → «08:30»; иначе None."""
    m = re.fullmatch(r"([01]?\d|2[0-3])[:.\s]?([0-5]\d)", (text or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def is_off(text: str) -> bool:
    t = (text or "").strip().lower().rstrip(".")
    return t in {"off", "0", "-"} | {v.lower().rstrip(".") for v in i18n.variants(N_('Выкл'))}


def quiet_at(hm: str) -> bool:
    """Попадает ли время HH:MM (сегодня, в часовом поясе бота) в тихие часы."""
    h, m = map(int, hm.split(":"))
    t = dt.datetime.now(checks.tz(CFG)).replace(hour=h, minute=m, second=0, microsecond=0)
    return checks.in_quiet_hours(CFG, t.timestamp())


def report_sched_view() -> tuple[str, InlineKeyboardMarkup]:
    cur = CFG.get("daily_report")
    text = _('⏰ <b>Отчёт за сутки по расписанию</b>\n'
             'Сейчас: {v}\n'
             'Выберите время или нажмите «✏️ Своё время» и пришлите его сообщением, например <code>07:45</code>. '
             'Можно и командой: <code>/report time 07:45</code>, <code>/report time off</code>.\n'
             'Время — по часовому поясу {tz}.',
             v=_('каждый день в {t}', t=cur) if cur else _('выкл'), tz=html.escape(str(CFG.get("tz") or "Europe/Kyiv")))
    if cur and quiet_at(cur):
        text += "\n" + _('🌙 Это время попадает в тихие часы: отчёт придёт без звука.')
    btns = [Btn(("• " if cur == t else "") + (t or _('Выкл')), callback_data=f"rep:time:{t or 'off'}")
            for t in REPORT_TIMES]
    if cur and cur not in REPORT_TIMES:
        btns.append(Btn(f"• {cur}", callback_data="noop"))
    return text, kb(btns, [Btn(_('✏️ Своё время'), callback_data="rep:time:ask")],
                    [Btn(_('⬅️ Назад'), callback_data="rep:menu")])


def set_report_time(value: str | None, app) -> str:
    S.set("daily_report", value)
    if app is not None:
        from jobs import reschedule  # jobs импортирует этот модуль, поэтому здесь
        reschedule(app)
    if not value:
        return _('⏰ Ежедневный отчёт выключен')
    out = _('⏰ Отчёт за сутки будет приходить каждый день в {t}', t=value)
    if quiet_at(value):
        out += "\n" + _('🌙 Это время попадает в тихие часы: отчёт придёт без звука.')
    return out


async def report_daily_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    silent = checks.in_quiet_hours(CFG, time.time())
    for chat_id in CFG["allowed_chats"]:
        try:
            await send_report(ctx.bot, chat_id, "d", silent=silent)
        except Exception:
            log.exception("Не удалось отправить ежедневный отчёт в %s", chat_id)


async def send_monthly(bot, chat_ids: list[int], silent: bool = False) -> None:
    """Отчёт за прошлый календарный месяц по всем серверам и оплата в месяц с итогом в одной валюте."""
    try:
        money_lines = await asyncio.to_thread(BILL.month_lines, CFG, today_local())
    except Exception:  # оплата не главное: отчёт уходит и без неё
        log.exception("Отчёт за месяц: оплата")
        money_lines = []
    cap_lines = []
    if capacity.enabled(CFG):
        servers = [(host(), HIST)] + [(remote.label(s["name"]), remote.history(s["name"], S.dir)) for s in remote.servers(CFG)]
        try:
            cap_lines = await asyncio.to_thread(capacity.advice, CFG, servers)
        except Exception:
            log.exception("Отчёт за месяц: запас мощности")
    for chat_id in chat_ids:
        try:
            await send_report(bot, chat_id, "pm", silent=silent)
            if money_lines:
                await bot.send_message(chat_id, "\n".join(money_lines), parse_mode=ParseMode.HTML,
                                       disable_notification=silent, reply_markup=billing_kb())
            if cap_lines:
                await bot.send_message(chat_id, "\n".join(cap_lines), parse_mode=ParseMode.HTML,
                                       disable_notification=silent)
        except Exception:
            log.exception("Не удалось отправить отчёт за месяц в %s", chat_id)


async def monthly_report_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Каждый день в monthly_report, но работает только 1-го числа."""
    if today_local().day != 1:
        return
    await send_monthly(ctx.bot, CFG["allowed_chats"], silent=checks.in_quiet_hours(CFG, time.time()))


async def take_time_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Ответ на «✏️ Своё время». True — сообщение было временем (или отказом), дальше не разбираем."""
    chat = update.effective_chat.id
    until = WAIT_TIME.get(chat)
    if until is None:
        return False
    if time.time() > until:
        WAIT_TIME.pop(chat, None)
        return False
    if is_off(text):
        value = None
    else:
        value = parse_hm(text)
        if value is None:
            await send(update, _('Не понял время. Пришлите в формате ЧЧ:ММ, например <code>07:45</code>, '
                                 'или «выкл».'))
            return True
    WAIT_TIME.pop(chat, None)
    await send(update, set_report_time(value, getattr(ctx, "application", None)), report_kb())
    return True


def today_local(now: float | None = None) -> dt.date:
    return dt.datetime.fromtimestamp(now or time.time(), checks.tz(CFG)).date()


def oldest_report_day(now: float | None = None) -> dt.date:
    """С какой даты есть хоть какие-то данные: метрики, снимки или журнал (не дальше MAX_BACK_DAYS)."""
    today = today_local(now)
    starts = [x for x in (HIST.first_ts(), REP.first_snapshot()) if x]
    first = dt.datetime.fromtimestamp(min(starts), checks.tz(CFG)).date() if starts else today
    return max(first, today - dt.timedelta(days=report.MAX_BACK_DAYS))


def calendar_view(ym: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    today, oldest = today_local(), oldest_report_day()
    try:
        year, month = (int(ym[:4]), int(ym[4:6])) if ym else (today.year, today.month)
        dt.date(year, month, 1)
    except (ValueError, TypeError):
        year, month = today.year, today.month
    grid = report.month_grid(year, month, today, oldest)
    rows = [[Btn(t, callback_data=d) for t, d in row] for row in grid]
    rows.append([Btn(_('⬅️ Назад'), callback_data="rep:menu")])
    return (_('📅 Выберите дату отчёта. Данные есть с {d}.', d=oldest.strftime("%d.%m.%Y")),
            InlineKeyboardMarkup(rows))


def report_live(server: str) -> dict | None:
    if server:
        return report.remote_snapshot(server, CFG, STATE)
    return report.local_snapshot(CFG, STATE, S.dir, banned_fn=banned_ips)


def report_charts(kind: str, day: dt.date | None = None, now: float | None = None) -> list[tuple[bytes, str]]:
    """Графики CPU/RAM, диска и сети за период отчёта: [(png, сервер)] — свой и другие, у кого есть история."""
    now = now or time.time()
    since, until, label = report.bounds(kind, CFG, now, day)
    label = re.sub(r"<[^>]+>", "", label).replace("📋", "").strip()
    out = []
    for name, hist in [(host(), HIST)] + [(remote.label(s["name"]), remote.history(s["name"], S.dir)) for s in remote.servers(CFG)]:
        try:
            png = history.chart_png(hist, "24h", checks.tz(CFG), name, until, since, f"{name}: {label}")
        except Exception:
            log.exception("График для отчёта (%s)", name)
            png = None
        if png:
            out.append((png, name))
    return out


async def send_report(bot, chat_id: int, kind: str, day: dt.date | None = None, silent: bool = False) -> None:
    texts = await asyncio.to_thread(report.build, CFG, STATE, INC, HIST, REP, kind, None, day, S.dir, report_live)
    for i, t in enumerate(texts):
        await bot.send_message(chat_id, t, parse_mode=ParseMode.HTML, disable_notification=silent,
                               reply_markup=report_kb() if i == len(texts) - 1 else None)
    if not CFG.get("report_charts", True):
        return
    charts = await asyncio.to_thread(report_charts, kind, day)
    if len(charts) == 1:
        await bot.send_photo(chat_id, charts[0][0], caption=charts[0][1], disable_notification=silent)
    for i in range(0, len(charts) if len(charts) > 1 else 0, 10):  # в альбоме Telegram до 10 картинок
        await bot.send_media_group(chat_id, [InputMediaPhoto(png, caption=name) for png, name in charts[i:i + 10]],
                                   disable_notification=silent)


async def cmd_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/report — меню; /report day|week|month; /report 25.11 или 2026-11-25 — за дату."""
    if not allowed(update):
        return
    args = ctx.args if isinstance(getattr(ctx, "args", None), list) else []  # с кнопки клавиатуры args нет
    arg = str(args[0]).lower() if args else ""
    if not arg:
        await send(update, report.menu_text(), report_kb())
        return
    if arg == "time":
        val = str(args[1]) if len(args) > 1 else ""
        if not val:
            await send(update, *report_sched_view())
            return
        value = None if is_off(val) else parse_hm(val)
        if value is None and not is_off(val):
            await send(update, _('Не понял время. Пришлите в формате ЧЧ:ММ, например <code>07:45</code>, '
                                 'или «выкл».'))
            return
        await send(update, set_report_time(value, getattr(ctx, "application", None)), report_kb())
        return
    if arg in ("pm", "lastmonth", "prev"):  # прошлый календарный месяц с оплатой
        await send_monthly(ctx.bot, [update.effective_chat.id])
        return
    if arg in REPORT_ARGS:
        await send_report(ctx.bot, update.effective_chat.id, REPORT_ARGS[arg])
        return
    day = report.parse_date(arg, today_local())
    if day is None:
        await send(update, _('Не понял дату. Примеры: <code>/report 25.11</code>, <code>/report 2026-11-25</code>, '
                             '<code>/report week</code>'), report_kb())
        return
    if day > today_local():
        await send(update, _('Эта дата ещё не наступила'), report_kb())
        return
    await send_report(ctx.bot, update.effective_chat.id, "date", day)


async def handle_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE, parts: list[str]) -> str | None:
    """Кнопки rep:… Возвращает текст всплывающей подсказки (или None, если уже ответили)."""
    q = update.callback_query
    sub = parts[1] if len(parts) > 1 else "menu"
    if sub == "menu":
        await edit(update, report.menu_text(), report_kb())
        return ""
    if sub == "cal":
        await edit(update, *calendar_view(parts[2] if len(parts) > 2 else None))
        return ""
    if sub == "sched":
        await edit(update, *report_sched_view())
        return ""
    if sub == "acts":  # журнал действий за неделю — новым сообщением, меню отчёта остаётся
        await send(update, await asyncio.to_thread(actions_week_text),
                   kb([Btn(_('⬅️ Отчёт'), callback_data="rep:menu")]))
        return ""
    if sub == "charts":
        S.set("report_charts", not CFG.get("report_charts", True))
        await edit(update, report.menu_text(), report_kb())
        return _('Сохранено')
    if sub == "time":
        val = ":".join(parts[2:])
        if val == "ask":
            WAIT_TIME[update.effective_chat.id] = time.time() + WAIT_TIME_SEC
            WAIT_NAME.pop(update.effective_chat.id, None)
            await send(update, _('✏️ Пришлите время отчёта в формате ЧЧ:ММ, например <code>07:45</code> '
                                 '(или «выкл», чтобы выключить).'))
            return ""
        value = None if val == "off" else parse_hm(val)
        if value is None and val != "off":
            return _('Не понял время')
        set_report_time(value, ctx.application)
        await edit(update, *report_sched_view())
        return _('Сохранено')
    if sub == "pm":  # прошлый календарный месяц с оплатой — как 1-го числа
        await q.answer(_('Собираю отчёт…'))
        await send_monthly(ctx.bot, [update.effective_chat.id])
        return None
    if sub in ("d", "w", "m", "yday", "day"):
        day = None
        if sub == "yday":
            day = today_local() - dt.timedelta(days=1)
        elif sub == "day":
            try:
                day = dt.datetime.strptime(parts[2], "%Y%m%d").date()
            except (IndexError, ValueError):
                return _('Не понял дату')
        await q.answer(_('Собираю отчёт…'))
        await send_report(ctx.bot, update.effective_chat.id, "date" if day else sub, day)
        return None
    return ""


async def report_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await asyncio.to_thread(report.record, REP, CFG, STATE, HIST, S.dir, None, banned_ips)
    except Exception:
        log.exception("Не удалось записать снимок состояния для отчёта")


async def cmd_backup(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await send(update, *(await asyncio.to_thread(backup_view)))


async def cmd_settings(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await send(update, settings_text(), settings_kb())


# ---------- Оплата серверов ----------

def billing_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data="bill:r"), Btn(_('🔑 Как подключить'), callback_data="bill:setup")],
              [Btn(_('💱 Итог в {cur}', cur=billing.target_currency(CFG)), callback_data="bill:cur")])


async def billing_text(force: bool = False) -> str:
    return await asyncio.to_thread(BILL.text, CFG, today_local(), force, None, checks.tz(CFG))


async def cmd_billing(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/billing — тариф, цена и дата списания; /billing setup — как получить ключи только на чтение."""
    if not allowed(update):
        return
    if ctx.args and ctx.args[0].lower() in ("setup", "help", "keys"):
        await send(update, billing.setup_text(CFG), billing_kb())
        return
    await send(update, await billing_text(), billing_kb())


async def billing_remind_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в день в 10:00: за 7 и за 1 день до списания OVH и записей billing.manual (billing_remind_days)."""
    try:
        days = tuple(int(d) for d in CFG.get("billing_remind_days") or ())
        texts = await asyncio.to_thread(BILL.reminders, CFG, today_local(), days)
    except Exception:  # API недоступен — напомним завтра (за 1 день), алерт не нужен
        log.exception("Не удалось проверить даты оплаты")
        return
    for text in texts:
        await broadcast(ctx.bot, text, billing_kb())


async def handle_billing(update: Update, parts: list[str]) -> None:
    sub = parts[1] if len(parts) > 1 else ""
    if sub == "setup":
        await send(update, billing.setup_text(CFG), billing_kb())
    elif sub == "new":
        await send(update, await billing_text(), billing_kb())
    elif sub == "cur":  # валюта итога по кругу EUR → USD → GBP
        S.set("billing_currency", billing.next_currency(CFG))
        await edit(update, await billing_text(force=True), billing_kb())
    else:
        await edit(update, await billing_text(force=sub == "r"), billing_kb())


# ---------- Наличие тарифов ----------

STOCK_MAX = 20  # записей в списке наблюдения


def stock_kb() -> InlineKeyboardMarkup:
    has = bool(stock.watch_list(CFG))
    links = [[Btn(t, url=u)] for t, u in stock.available_links(CFG, STATE.stock)[:5]]
    return kb(*links, [Btn(_('🆕 Новый сервер'), callback_data="stk:add"),
               Btn(_('⬆️ Апгрейд текущего'), callback_data="stk:up")],
              [Btn(_('🔄 Проверить сейчас'), callback_data="stk:r") if has else None,
               Btn(_('✏️ Изменить'), callback_data="stk:ed") if has else None],
              [Btn(_('{onoff} Ночью со звуком', onoff=onoff(CFG.get("stock_loud_night"))), callback_data="stk:loud")
               if has else None])


def stock_view(errors: list[str] | None = None, note: str = "") -> str:
    at = local_dt(STATE.stock_at) if STATE.stock_at else None
    text = stock.view_text(CFG, STATE.stock, errors or [], at)
    return (note + "\n\n" + text) if note else text


def stock_apply(res: dict, count_miss: bool = True) -> tuple[list[str], list[tuple[str, str]]]:
    """Записать результат проверки в STATE.stock и вернуть (тексты уведомлений, кнопки заказа).
    count_miss — двигать счётчики «проверок без локации» (только задача по расписанию: иначе два нажатия
    «Проверить сейчас» подряд снимали бы защиту от дребезга)."""
    old = STATE.stock
    res, miss = stock.settle(old, res, STATE.stock_miss)  # короткий провал в ответе API не стирает локацию
    got = stock.gained(CFG, old, res)
    notes = STOCK.upgrade_notes(CFG, got) if got else {}
    msgs = stock.changes(CFG, old, res, notes)
    links = stock.order_links(CFG, old, res)[:5] if msgs else []
    keep = {stock.key(w) for w in stock.watch_list(CFG)}
    STATE.stock = {k: v for k, v in {**old, **res}.items() if k in keep}
    STATE.stock_miss = {k: v for k, v in (miss if count_miss else STATE.stock_miss).items() if k in keep}
    STATE.stock_at = time.time()
    STATE.save()
    return msgs, links


def stock_silent(now: float | None = None) -> bool:
    """Уведомление о тарифах без звука? При /mute и обслуживании — да; в тихие часы — если не включено
    «громко и ночью» (stock_loud_night: ресурсы могут появиться ночью и закончиться к утру)."""
    now = now or time.time()
    if STATE.muted(now) or STATE.in_maintenance(now):
        return True
    return checks.in_quiet_hours(CFG, now) and not CFG.get("stock_loud_night")


async def stock_notify(bot, msgs: list[str], links: list[tuple[str, str]]) -> None:
    """🟢/🔴 о тарифах — одним сообщением, с кнопками заказа и «📦 Наличие тарифов»."""
    if not msgs:
        return
    btns = [[Btn(text, url=url)] for text, url in links]
    await broadcast(bot, "\n".join(msgs), kb(*btns, [Btn(_('📦 Наличие тарифов'), callback_data="stk:new")]),
                    silent=stock_silent())


def stock_check(force: bool = True) -> tuple[list[str], list[str], list[tuple[str, str]]]:
    """Проверить список сейчас (кнопка «🔄 Проверить сейчас», после добавления и правки записи) и запомнить
    результат: (ошибки, уведомления, кнопки заказа). Уведомления отправляет вызывающий — иначе 🟢, замеченное
    вручную, задача по расписанию уже не прислала бы."""
    res, errors = STOCK.check(CFG, force)
    msgs, links = stock_apply(res, count_miss=False)
    return errors, msgs, links


async def stock_check_notify(update: Update, force: bool = True) -> list[str]:
    errors, msgs, links = await asyncio.to_thread(stock_check, force)
    await stock_notify(update.get_bot(), msgs, links)
    return errors


async def cmd_stock(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/stock — список наблюдения за наличием тарифов Hetzner и OVH по локациям."""
    if not allowed(update):
        return
    await send(update, stock_view(), stock_kb())


def stock_reschedule(app) -> None:
    if app is not None:
        from jobs import reschedule  # jobs импортирует этот модуль, поэтому здесь
        reschedule(app)


def _back() -> Btn:
    return Btn(_('⬅️ Назад'), callback_data="stk")


MARK = {"ok": "✅ ", "win": "⏳ ", "none": "❌ "}


async def stock_add_locations(update: Update, prov: str, plan: str, show_all: bool = False) -> None:
    """Локации тарифа с отметкой наличия; кнопка — добавить в список. У OVH датацентры, где нет ничего (тариф там
    распродан или не продаётся вовсе — API это не различает), спрятаны под кнопкой, как на сайте OVH."""
    p = "h" if prov == "hetzner" else "o"
    try:
        if prov == "ovh":
            states = await asyncio.to_thread(STOCK.ovh_states, CFG, plan)
        else:
            locs = await asyncio.to_thread(STOCK.locations, CFG, prov, plan)
            states = {k: "ok" if v else "none" for k, v in (locs or {}).items()}
    except billing.ApiError as e:
        await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
        return
    if not states:
        await edit(update, _('Тариф {plan} не найден', plan=html.escape(stock.plan_name(prov, plan))), kb([_back()]))
        return
    hidden = sorted(k for k, v in states.items() if v == "none") if prov == "ovh" and not show_all else []
    if len(hidden) == len(states):  # нигде ничего — прятать нечего
        hidden = []
    shown = sorted((k, v) for k, v in states.items() if k not in hidden)
    btns = [Btn(MARK[st] + stock.loc_name(prov, loc), callback_data=f"stk:aw:{p}:{plan}:{loc}") for loc, st in shown]
    lines = [_('🆕 <b>{p} {plan}</b> для нового сервера: в какой локации ждать?', p=stock.PROVIDERS[prov],
               plan=html.escape(stock.plan_name(prov, plan))), ""]
    lines += [MARK[st] + html.escape(stock.loc_name(prov, loc)) for loc, st in shown]
    lines += ["", _('✅ — можно заказать сейчас, ❌ — нет в наличии.')]
    if prov == "ovh":
        if any(st == "win" for _l, st in shown):
            lines.append(_('⏳ — тариф здесь продаётся, но с Linux сейчас закончился (есть только с Windows).'))
        if hidden:
            lines.append(_('Скрыто {n}: там нет ничего — тариф распродан или здесь не продаётся (API OVH это не '
                           'различает). Сайт OVH такие локации тоже не показывает.', n=len(hidden)))
        elif show_all or any(st == "none" for _l, st in shown):
            lines.append(_('❌ у OVH — нет ничего: тариф распродан или здесь не продаётся (API это не различает).'))
    rows = [*rows_of(btns, 2), [Btn(_('🌍 Любая локация'), callback_data=f"stk:aw:{p}:{plan}:*"),
                                 Btn(_('☑️ Несколько локаций'), callback_data=f"stk:am:{p}:{plan}")]]
    if any(st == "ok" for _l, st in shown):  # есть где заказать — сразу на страницу заказа (сам бот не заказывает)
        rows.append([Btn(_('🛒 Заказать {plan}', plan=stock.plan_name(prov, plan)),
                         url=stock.order_url(CFG, {"p": prov, "plan": plan}))])
    if hidden:
        rows.append([Btn(_('👁 Показать все локации ({n})', n=len(states)), callback_data=f"stk:ao:{plan}:all")])
    await edit(update, "\n".join(lines), kb(*rows, [_back()]))


STOCK_SEL: dict[tuple, set[str]] = {}  # галочки: (хостинг, тариф) → локации; ("up", хостинг, сервер) → тарифы
# правка записи: те же ключи, что у STOCK_SEL → ключ записи (stock.key), которую заменит «💾 Сохранить»
STOCK_EDIT: dict[tuple, str] = {}


def _record_label(i: int, w: dict) -> str:
    return f"{i}. " + (f"⬆️ {w['for']} → " if w.get("for") else "") + \
        f"{stock.plan_name(w['p'], w['plan'])} · {w['loc'].upper()}"


def _same_kind(items: list[dict], i: int) -> list[int]:
    """Номера записей того же раздела, что и i (новый сервер или апгрейд): двигаем только внутри раздела."""
    up = bool(items[i].get("for"))
    return [j for j, x in enumerate(items) if bool(x.get("for")) == up]


def _rid(w: dict) -> str:
    """Короткая метка записи в кнопках правки: номер в списке мог смениться, пока сообщение висело в чате."""
    return short_id(stock.key(w))[:6]


def _record_at(n: str, rid: str = "") -> int | None:
    """Индекс записи по номеру из кнопки и метке. Без метки (кнопки старых сообщений) — по номеру;
    с меткой — запись с этой меткой (если её передвинули) или None, если её уже нет."""
    items = stock.watch_list(CFG)
    if not n.isdigit():
        return None
    i = int(n) - 1
    if not rid:
        return i if 0 <= i < len(items) else None
    if 0 <= i < len(items) and _rid(items[i]) == rid:
        return i
    return next((j for j, w in enumerate(items) if _rid(w) == rid), None)


def stock_edit_list(note: str = "") -> tuple[str, InlineKeyboardMarkup]:
    items = stock.watch_list(CFG)
    btns = [Btn("✏️ " + _record_label(i, w), callback_data=f"stk:e:{i}:{_rid(w)}") for i, w in enumerate(items, 1)]
    text = _('✏️ Какую запись изменить?')
    return ((note + "\n\n" + text) if note else text), kb(*rows_of(btns, 1), [_back()])


def _changed() -> tuple[str, InlineKeyboardMarkup]:
    return stock_edit_list(_('Список изменился — выберите запись заново.'))


def stock_edit_view(n: int, note: str = "") -> tuple[str, InlineKeyboardMarkup]:
    """Одна запись: поменять локации (новый сервер) или тарифы (апгрейд), порядок, убрать."""
    items = stock.watch_list(CFG)
    i = n - 1
    if not 0 <= i < len(items):
        return stock_edit_list()
    w = items[i]
    lines = ([note, ""] if note else []) + [
        _('✏️ <b>Запись {n}</b>', n=n),
        (f"⬆️ {html.escape(w['for'])} → " if w.get("for") else "")
        + stock.status_line(w, STATE.stock.get(stock.key(w), "?"))]
    r = _rid(w)
    if w.get("for"):
        change = Btn(_('📋 Изменить тарифы'), callback_data=f"stk:ep:{n}:{r}")
    else:
        change = Btn(_('📍 Изменить локации'), callback_data=f"stk:el:{n}:{r}")
    kind = _same_kind(items, i)
    pos = kind.index(i)
    move = [Btn(_('🔼 Выше'), callback_data=f"stk:mv:{n}:u:{r}") if pos > 0 else None,
            Btn(_('🔽 Ниже'), callback_data=f"stk:mv:{n}:d:{r}") if pos < len(kind) - 1 else None]
    return "\n".join(lines), kb([change], move, [Btn(_('🗑 Убрать'), callback_data=f"stk:d:{n}:{r}")],
                                [Btn(_('⬅️ Назад'), callback_data="stk:ed")])


async def stock_multi(update: Update, prov: str, plan: str) -> None:
    """Несколько локаций одной записью: галочки, затем «Следить». 🟢 придёт, когда тариф появится хоть в одной."""
    p = "h" if prov == "hetzner" else "o"
    try:
        if prov == "ovh":
            states = await asyncio.to_thread(STOCK.ovh_states, CFG, plan)
        else:
            locs = await asyncio.to_thread(STOCK.locations, CFG, prov, plan)
            states = {k: "ok" if v else "none" for k, v in (locs or {}).items()}
    except billing.ApiError as e:
        await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
        return
    sel = STOCK_SEL.setdefault((prov, plan), set()) & set(states)
    STOCK_SEL[(prov, plan)] = sel
    btns = [Btn(("☑️ " if loc in sel else "⬜ ") + MARK[st].strip() + " " + stock.loc_name(prov, loc),
                callback_data=f"stk:at:{p}:{plan}:{loc}") for loc, st in sorted(states.items())]
    text = "\n".join([_('☑️ <b>{p} {plan}</b>: отметьте локации, бот напишет, когда тариф появится хоть в одной '
                        'из них.', p=stock.PROVIDERS[prov], plan=html.escape(stock.plan_name(prov, plan))), "",
                      _('Выбрано: {locs}', locs=html.escape(", ".join(stock.loc_name(prov, x) for x in sorted(sel)) or "—"))])
    rows = [*rows_of(btns, 2)]
    editing = (prov, plan) in STOCK_EDIT
    if sel:
        rows.append([Btn(_('💾 Сохранить ({n})', n=len(sel)) if editing else
                         _('👁 Следить за выбранными ({n})', n=len(sel)), callback_data=f"stk:aw:{p}:{plan}:+")])
    back = "stk:ed" if editing else (f"stk:ah:{plan}" if prov == "hetzner" else f"stk:ao:{plan}")
    await edit(update, text, kb(*rows, [Btn(_('⬅️ Назад'), callback_data=back)]))


async def handle_stock(update: Update, parts: list[str], app=None) -> None:
    sub = parts[1] if len(parts) > 1 else ""
    if sub == "new":
        await send(update, stock_view(), stock_kb())
    elif sub == "loud":  # 🟢/🔴 о тарифах в тихие часы со звуком
        S.set("stock_loud_night", not CFG.get("stock_loud_night"))
        note = (_('🔔 Уведомления о тарифах будут приходить со звуком и в тихие часы')
                if CFG.get("stock_loud_night") else _('🔕 В тихие часы уведомления о тарифах — без звука'))
        await edit(update, stock_view(note=note), stock_kb())
    elif sub == "r":
        errors = await stock_check_notify(update)
        await edit(update, stock_view(errors), stock_kb())
    elif sub == "add":
        STOCK_EDIT.clear()
        await edit(update, _('🆕 <b>Новый сервер</b>: какой хостинг? У Contabo API наличия нет.'),
                   kb([Btn("Hetzner", callback_data="stk:ah"), Btn("OVH", callback_data="stk:ao")], [_back()]))
    elif sub == "ah" and len(parts) > 2:
        await stock_add_locations(update, "hetzner", parts[2])
    elif sub == "ah":
        try:
            types = await asyncio.to_thread(STOCK.hetzner_types, CFG)
        except billing.ApiError as e:
            await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
            return
        names = sorted({t["name"] for t in types if t.get("name") and any(
            not loc.get("deprecation") for loc in t.get("locations") or [])})
        await edit(update, _('🆕 <b>Hetzner</b>: какой тариф для нового сервера?'),
                   kb(*rows_of([Btn(n.upper(), callback_data=f"stk:ah:{n}") for n in names], 4), [_back()]))
    elif sub == "ao" and len(parts) > 2:
        await stock_add_locations(update, "ovh", parts[2], show_all=len(parts) > 3 and parts[3] == "all")
    elif sub == "ao":
        try:
            plans = await asyncio.to_thread(STOCK.ovh_plans, CFG)
        except billing.ApiError as e:
            await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
            return
        if not plans:
            await edit(update, _('В каталоге OVH не нашлось тарифов VPS'), kb([_back()]))
            return
        await edit(update, _('🆕 <b>OVH</b>: какой тариф для нового сервера?') + "\n"
                   + _('Каталог OVH: {c}. Набор датацентров может зависеть от страны каталога.',
                       c=stock.ovh_endpoint(CFG)[1]),
                   kb(*rows_of([Btn(x["name"], callback_data=f"stk:ao:{x['plan']}") for x in plans], 3),
                      [Btn(_('🌍 Каталог OVH: {c}', c=stock.ovh_endpoint(CFG)[1]), callback_data="stk:sub")],
                      [_back()]))
    elif sub == "sub" and len(parts) > 2:
        S.set("stock_ovh_subsidiary", None if parts[2] == "auto" else parts[2])
        await handle_stock(update, ["stk", "ao"], app)
    elif sub == "sub":
        cur = stock.ovh_endpoint(CFG)[1]
        btns = [Btn(("✅ " if c == cur else "") + c, callback_data=f"stk:sub:{c}")
                for c in ("CA", "GB", "FR", "DE", "PL", "US")]
        await edit(update, _('🌍 Каталог какой страны OVH смотреть? Сейчас: {c}. «Авто» — по региону аккаунта.', c=cur),
                   kb(*rows_of(btns, 3), [Btn(_('Авто'), callback_data="stk:sub:auto")],
                      [Btn(_('⬅️ Назад'), callback_data="stk:ao")]))
    elif sub == "am" and len(parts) > 3:
        await stock_multi(update, "hetzner" if parts[2] == "h" else "ovh", parts[3])
    elif sub == "at" and len(parts) > 4:
        prov = "hetzner" if parts[2] == "h" else "ovh"
        sel = STOCK_SEL.setdefault((prov, parts[3]), set())
        sel.symmetric_difference_update({":".join(parts[4:])})
        await stock_multi(update, prov, parts[3])
    elif sub == "aw" and len(parts) > 4:
        prov = "hetzner" if parts[2] == "h" else "ovh"
        loc = ":".join(parts[4:])
        replace = None
        if loc == "+":  # выбранные галочками
            sel = sorted(STOCK_SEL.get((prov, parts[3]), set()))
            if not sel:
                await stock_multi(update, prov, parts[3])
                return
            STOCK_SEL.pop((prov, parts[3]), None)
            replace = STOCK_EDIT.pop((prov, parts[3]), None)
            loc = ",".join(sel)
        await stock_add(update, {"p": prov, "plan": parts[3], "loc": loc}, app, replace)
    elif sub == "aum" and len(parts) > 3:  # апгрейд, несколько тарифов: stk:aum:h|o:сервер
        await stock_upgrade(update, [parts[2], ":".join(parts[3:])], multi=True)
    elif sub == "aut" and len(parts) > 4:  # галочка тарифа: stk:aut:h|o:сервер:тариф
        prov = "hetzner" if parts[2] == "h" else "ovh"
        STOCK_SEL.setdefault(("up", prov, parts[3]), set()).symmetric_difference_update({parts[4]})
        await stock_upgrade(update, [parts[2], parts[3]], multi=True)
    elif sub == "au" and len(parts) > 3:  # апгрейд: stk:au:ID сервера:тариф
        try:
            servers = await asyncio.to_thread(STOCK.hetzner_servers, CFG)
        except billing.ApiError as e:
            await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
            return
        srv = next((x for x in servers if str(x.get("id")) == parts[2]), None)
        if srv is None:
            await edit(update, stock_view(note=_('Сервер не найден в проекте Hetzner')), stock_kb())
            return
        plan, replace = parts[3], None
        if plan == "+":  # выбранные галочками
            plan = ",".join(sorted(STOCK_SEL.pop(("up", "hetzner", parts[2]), set())))
            if not plan:
                await stock_upgrade(update, ["h", parts[2]], multi=True)
                return
            replace = STOCK_EDIT.pop(("up", "hetzner", parts[2]), None)
        await stock_add(update, {"p": "hetzner", "plan": plan, "loc": billing._location(srv) or "*",
                                 "for": str(srv.get("name") or srv.get("id"))}, app, replace)
    elif sub in ("ed", "del"):  # «del» — кнопка старых сообщений
        STOCK_EDIT.clear()
        await edit(update, *stock_edit_list())
    elif sub == "e" and len(parts) > 2:
        i = _record_at(parts[2], parts[3] if len(parts) > 3 else "")
        await edit(update, *(stock_edit_view(i + 1) if i is not None else _changed()))
    elif sub == "mv" and len(parts) > 3:
        items = stock.watch_list(CFG)
        i = _record_at(parts[2], parts[4] if len(parts) > 4 else "")
        if i is None:
            await edit(update, *_changed())
            return
        if 0 <= i < len(items):
            kind = _same_kind(items, i)
            pos = kind.index(i) + (-1 if parts[3] == "u" else 1)
            if 0 <= pos < len(kind):
                j = kind[pos]
                items[i], items[j] = items[j], items[i]
                S.set("stock_watch", items)
                await edit(update, *stock_edit_view(j + 1))
                return
        await edit(update, *stock_edit_view(i + 1))
    elif sub == "el" and len(parts) > 2:  # локации записи нового сервера
        items = stock.watch_list(CFG)
        i = _record_at(parts[2], parts[3] if len(parts) > 3 else "")
        if i is None:
            await edit(update, *_changed())
            return
        if items[i].get("for"):
            await edit(update, *stock_edit_list())
            return
        w = items[i]
        STOCK_EDIT.clear()
        STOCK_SEL[(w["p"], w["plan"])] = set() if w["loc"] == "*" else set(stock.loc_list(w["loc"]))
        STOCK_EDIT[(w["p"], w["plan"])] = stock.key(w)
        await stock_multi(update, w["p"], w["plan"])
    elif sub == "ep" and len(parts) > 2:  # тарифы записи апгрейда
        i = _record_at(parts[2], parts[3] if len(parts) > 3 else "")
        if i is None:
            await edit(update, *_changed())
            return
        await stock_edit_plans(update, i + 1)
    elif sub == "d" and len(parts) > 2:
        items = stock.watch_list(CFG)
        i = _record_at(parts[2], parts[3] if len(parts) > 3 else "")
        if i is None:
            await edit(update, *_changed())
            return
        note = ""
        if 0 <= i < len(items):
            gone = items.pop(i)
            S.set("stock_watch", items)
            STATE.stock.pop(stock.key(gone), None)
            STATE.save()
            stock_reschedule(app)
            note = _('🗑 Убрано: {p} {plan} · {where}', p=stock.PROVIDERS[gone["p"]],
                     plan=html.escape(stock.plan_name(gone["p"], gone["plan"])),
                     where=html.escape(stock.loc_name(gone["p"], gone["loc"])))
        await edit(update, stock_view(note=note), stock_kb())
    elif sub == "up":
        if len(parts) == 2:
            STOCK_EDIT.clear()
        await stock_upgrade(update, parts[2:])
    elif sub == "auo" and len(parts) > 3:  # апгрейд VPS OVH: stk:auo:имя:тариф
        try:
            vps = next((x for x in await asyncio.to_thread(STOCK.ovh_vps, CFG) if x["name"] == parts[2]), None)
        except billing.ApiError as e:
            await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
            return
        if vps is None or not vps.get("dc"):
            await edit(update, stock_view(note=_('Сервер не найден в аккаунте OVH')), stock_kb())
            return
        plan, replace = parts[3], None
        if plan == "+":  # выбранные галочками
            plan = ",".join(sorted(STOCK_SEL.pop(("up", "ovh", parts[2]), set())))
            if not plan:
                await stock_upgrade_ovh(update, parts[2], multi=True)
                return
            replace = STOCK_EDIT.pop(("up", "ovh", parts[2]), None)
        await stock_add(update, {"p": "ovh", "plan": plan, "loc": vps["dc"], "for": vps["display"]}, app, replace)
    else:
        await edit(update, stock_view(), stock_kb())


async def stock_edit_plans(update: Update, n: int) -> None:
    """Тарифы записи апгрейда: экран апгрейда её сервера с галочками на нынешних тарифах и «💾 Сохранить»."""
    items = stock.watch_list(CFG)
    i = n - 1
    if not 0 <= i < len(items) or not items[i].get("for"):
        await edit(update, *stock_edit_list())
        return
    w = items[i]
    try:
        if w["p"] == "hetzner":
            servers = await asyncio.to_thread(STOCK.hetzner_servers, CFG)
            srv = next((x for x in servers if w["for"] in (str(x.get("name")), str(x.get("id")))), None)
            server = str(srv.get("id")) if srv else None
        else:
            vps = await asyncio.to_thread(STOCK.ovh_vps, CFG)
            srv = next((x for x in vps if w["for"] in (x.get("display"), x.get("name"))), None)
            server = srv["name"] if srv else None
    except billing.ApiError as e:
        await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([Btn(_('⬅️ Назад'), callback_data="stk:ed")]))
        return
    if server is None:
        await edit(update, *stock_edit_view(n, _('Сервер {srv} не найден — запись можно только убрать',
                                                 srv=html.escape(w["for"]))))
        return
    STOCK_EDIT.clear()
    STOCK_SEL[("up", w["p"], server)] = set(stock.plan_list(w["plan"]))
    STOCK_EDIT[("up", w["p"], server)] = stock.key(w)
    if w["p"] == "hetzner":
        await stock_upgrade(update, ["h", server], multi=True)
    else:
        await stock_upgrade_ovh(update, server, multi=True)


async def stock_add(update: Update, w: dict, app, replace: str | None = None) -> None:
    """Добавить запись; replace — ключ записи, которую заменить на её месте (правка)."""
    items = stock.watch_list(CFG)
    prov = w["p"]
    idx = next((i for i, x in enumerate(items) if stock.key(x) == replace), None) if replace else None
    if any(stock.key(x) == stock.key(w) for i, x in enumerate(items) if i != idx):
        note = _('Этот тариф уже в списке')
    elif idx is not None:
        old = items[idx]
        items[idx] = w
        S.set("stock_watch", items)
        if stock.key(old) != stock.key(w):
            STATE.stock.pop(stock.key(old), None)
            STATE.save()
        stock_reschedule(app)
        note = _('✏️ Запись {n} изменена', n=idx + 1)
    elif len(items) >= STOCK_MAX:
        note = _('В списке уже {n} тарифов — сначала уберите лишние', n=STOCK_MAX)
    else:
        S.set("stock_watch", items + [w])
        stock_reschedule(app)
        if w.get("for"):
            note = _('👁 Слежу за апгрейдом: {srv} → {plan}', srv=html.escape(w["for"]),
                     plan=html.escape(stock.plan_name(prov, w["plan"])))
        else:
            note = _('👁 Добавлено: {p} {plan} · {where}', p=stock.PROVIDERS[prov],
                     plan=html.escape(stock.plan_name(prov, w["plan"])),
                     where=html.escape(stock.loc_name(prov, w["loc"])))
    errors = await stock_check_notify(update, False)
    await edit(update, stock_view(errors, note), stock_kb())


def _upgrade_kb(prov: str, server: str, plans: list[str], label, multi: bool, back: str) -> InlineKeyboardMarkup:
    """Кнопки тарифов апгрейда: обычные — «👁 тариф» (одна запись на тариф), с multi — галочки и
    «Следить за выбранными» (одна запись на несколько тарифов, 🟢 когда доступен хоть один)."""
    p = "h" if prov == "hetzner" else "o"
    add = "au" if prov == "hetzner" else "auo"
    if not multi:
        btns = [Btn(f"👁 {label(x)}", callback_data=f"stk:{add}:{server}:{x}") for x in plans]
        extra = [[Btn(_('☑️ Несколько тарифов'), callback_data=f"stk:aum:{p}:{server}")]] if len(plans) > 1 else []
        return kb(*rows_of(btns, 4), *extra, [_back()])
    sel = STOCK_SEL.setdefault(("up", prov, server), set()) & set(plans)
    STOCK_SEL[("up", prov, server)] = sel
    btns = [Btn(("☑️ " if x in sel else "⬜ ") + label(x), callback_data=f"stk:aut:{p}:{server}:{x}") for x in plans]
    rows = [*rows_of(btns, 3)]
    editing = ("up", prov, server) in STOCK_EDIT
    if sel:
        rows.append([Btn(_('💾 Сохранить ({n})', n=len(sel)) if editing else
                         _('👁 Следить за выбранными ({n})', n=len(sel)), callback_data=f"stk:{add}:{server}:+")])
    return kb(*rows, [Btn(_('⬅️ Назад'), callback_data="stk:ed" if editing else back)])


def _multi_note(prov: str, server: str, plan_label) -> str:
    sel = sorted(STOCK_SEL.get(("up", prov, server), set()))
    return "\n\n" + _('☑️ Отметьте тарифы — бот напишет, когда станет доступен хоть один. Выбрано: {plans}',
                       plans=html.escape(", ".join(plan_label(x) for x in sel) or "—"))


async def stock_upgrade(update: Update, which: list[str], multi: bool = False) -> None:
    """Апгрейд текущего сервера: выбор сервера (Hetzner и OVH), затем тарифы побольше и их наличие."""
    which = which or []
    if which[:1] == ["o"] and len(which) > 1:
        return await stock_upgrade_ovh(update, ":".join(which[1:]), multi)
    hid = which[1] if which[:1] == ["h"] and len(which) > 1 else (which[0] if which and which[0] not in "ho" else "")
    c = billing.configured(CFG)
    servers, vps, errors = [], [], []
    if c["hetzner"]:
        try:
            servers = await asyncio.to_thread(STOCK.hetzner_servers, CFG)
        except billing.ApiError as e:
            errors.append(f"Hetzner: {e}")
    if c["ovh"] and not hid:
        try:
            vps = await asyncio.to_thread(STOCK.ovh_vps, CFG)
        except billing.ApiError as e:
            errors.append(f"OVH: {e}")
    srv = next((x for x in servers if str(x.get("id")) == hid), None)
    if srv is None and len(servers) + len(vps) == 1:
        if vps:
            return await stock_upgrade_ovh(update, vps[0]["name"])
        srv = servers[0]
    if srv is None:
        if not servers and not vps:
            text = "\n".join([_('⚠️ {e}', e=html.escape(e)) for e in errors]
                             or [_('Нужны ключи API из «💰 Оплаты»: токен Hetzner или ключи OVH — /billing setup')])
            await edit(update, text, kb([_back()]))
            return
        btns = ([Btn(f"Hetzner · {x.get('name') or x.get('id')}", callback_data=f"stk:up:h:{x.get('id')}") for x in servers]
                + [Btn(f"OVH · {x['display']}", callback_data=f"stk:up:o:{x['name']}") for x in vps])
        text = "\n".join([_('⬆️ Апгрейд какого сервера?')] + [_('⚠️ {e}', e=html.escape(e)) for e in errors])
        await edit(update, text, kb(*rows_of(btns, 1), [_back()]))
        return
    try:
        types = await asyncio.to_thread(STOCK.hetzner_types, CFG)
    except billing.ApiError as e:
        await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
        return
    opts = stock.upgrade_options(srv, types)
    sid = str(srv.get("id"))
    markup = _upgrade_kb("hetzner", sid, [o["name"] for o in opts[:12]], str.upper, multi, f"stk:up:h:{sid}")
    text = stock.upgrade_text(srv, opts) + (_multi_note("hetzner", sid, str.upper) if multi else "")
    await edit(update, text, markup)


def _ovh_upgrade_data(name: str):
    vps = next((x for x in STOCK.ovh_vps(CFG) if x["name"] == name), None)
    if vps is None:
        return None, [], False
    from_catalog = vps.get("upgrades") is None
    plans = stock.ovh_upgrade_plans(vps, STOCK.ovh_plans(CFG) if from_catalog else [])
    opts = []
    for plan in plans[:10]:
        try:
            dcs = STOCK.ovh_datacenters(CFG, plan)
            opts.append((plan, dcs.get(vps["dc"]) if vps.get("dc") else None))
        except billing.ApiError:
            opts.append((plan, None))
    return vps, opts, from_catalog


async def stock_upgrade_ovh(update: Update, name: str, multi: bool = False) -> None:
    try:
        vps, opts, from_catalog = await asyncio.to_thread(_ovh_upgrade_data, name)
    except billing.ApiError as e:
        await edit(update, _('⚠️ {e}', e=html.escape(str(e))), kb([_back()]))
        return
    if vps is None:
        await edit(update, stock_view(note=_('Сервер не найден в аккаунте OVH')), stock_kb())
        return
    def label(p):
        return stock.plan_name("ovh", p).split(" ")[0]
    if not vps.get("dc"):
        await edit(update, stock.ovh_upgrade_text(vps, opts, from_catalog), kb([_back()]))
        return
    markup = _upgrade_kb("ovh", name, [p for p, _ok in opts], label, multi, f"stk:up:o:{name}")
    text = stock.ovh_upgrade_text(vps, opts, from_catalog) + (_multi_note("ovh", name, label) if multi else "")
    await edit(update, text, markup)


def news_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data="news:r")])


async def news_text(force: bool = False) -> str:
    return await asyncio.to_thread(statusfeed.view_text, CFG, statusfeed.fetch, checks.tz(CFG), force)


async def cmd_news(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/hosting — последние записи со страниц статуса хостингов (status_feeds)."""
    if not allowed(update):
        return
    await send(update, await news_text(), news_kb())

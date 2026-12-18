"""Отчёт о состоянии серверов (/report, календарь, расписание), «💰 Оплата» и «📣 Хостинги». «📦 Тарифы» — в stock_menu."""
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
import i18n
from i18n import N_, _
from tgcore import BILL, CFG, HIST, INC, REP, S, STATE, allowed, broadcast, edit, host, kb, log, onoff, send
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
        await broadcast(ctx.bot, text, billing_kb(), kind="billing")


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


def news_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data="news:r")])


async def news_text(force: bool = False) -> str:
    return await asyncio.to_thread(statusfeed.view_text, CFG, statusfeed.fetch, checks.tz(CFG), force)


async def cmd_news(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/hosting — последние записи со страниц статуса хостингов (status_feeds)."""
    if not allowed(update):
        return
    await send(update, await news_text(), news_kb())

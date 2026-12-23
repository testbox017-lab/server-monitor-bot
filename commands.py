"""Команды (/status, /procs, /logs, /probe, /mute, /maint …) и кнопки постоянной клавиатуры."""
from __future__ import annotations

import asyncio
import html
import time

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update)
from telegram.ext import ContextTypes

import checks
import fleet
import history
import incidents
import probes
import remote
from i18n import _
from tgcore import CFG, INC, S, STATE, allowed, host, kb, send
from views import (
    actions_entry, actions_menu, actions_on, alerts_kb, alerts_text, banned_ips, is_service_log, log_names,
    logs_btn, logs_kb, main_kb, procs_kb, send_chart, servers_view, services_kb, split_server, status_kb)
from settings_menu import PROBES_HELP, pkg_view, probes_view, run_probes_now
from remote_menu import clean_choice, rcard_kb, rlogs_command, rmenu, rprocs_kb, rsvcs_kb, rupd_view, send_clean, send_speed

# ---------- Команды и кнопки клавиатуры ----------

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        # Подсказка для первичной настройки: показываем chat_id, больше ничего
        await send(update, _('Доступ закрыт. Ваш chat_id: <code>{id}</code>\n'
                             'Добавьте его в allowed_chats в config.yaml и перезапустите бота.',
                             id=update.effective_chat.id))
        return
    await update.effective_message.reply_text(
        _('👋 Бот мониторинга сервера. Управляйте кнопками внизу или командами:\n'


          '/status /procs /mem /services /alerts /report /billing /settings /logs /chart /actions /probe /backup\n'
          '/mute 2h — выключить уведомления, /unmute — включить\n'
          '/lang — язык / мова / language')
        + "".join("\n" + _('🖥 Сервер {name}: добавьте его имя к команде — /status {name}, /procs {name}, '
                           '/logs {name}, /actions {name}, /ban IP {name}', name=s["name"])
                  for s in remote.servers(CFG)), reply_markup=main_kb())


def status_text() -> str:
    return checks.status_text(CFG, STATE, banned_ips)


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, remote.server_text(remote.server(name, CFG), CFG, None, STATE), rcard_kb(name))
        return
    await send(update, await asyncio.to_thread(status_text), status_kb())


async def cmd_servers(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """«🖥 Серверы»: сводка по всем серверам; если другого сервера нет — сразу карточка своего."""
    if not allowed(update):
        return
    if not remote.servers(CFG):
        await cmd_status(update, ctx)
        return
    await send(update, *(await asyncio.to_thread(servers_view)))


async def send_procs(update: Update, ctx: ContextTypes.DEFAULT_TYPE, by: str) -> None:
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, await asyncio.to_thread(remote.procs_text, name, by, 10), rprocs_kb(name, by, 10))
    else:
        await send(update, await asyncio.to_thread(checks.top_processes, 10, by), procs_kb(by, 10))


async def cmd_procs(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await send_procs(update, ctx, "cpu")


async def cmd_mem(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await send_procs(update, ctx, "mem")


async def cmd_services(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, remote.services_text(name), rsvcs_kb(name))
        return
    await send(update, await asyncio.to_thread(checks.services_text, CFG, STATE), services_kb())


async def cmd_alerts(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await send(update, alerts_text(), alerts_kb())


async def cmd_logs(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    srv, args = split_server(ctx.args)
    if srv:
        await rlogs_command(update, srv, args)
        return
    names = log_names()
    if not args:
        btns = [b for b in (logs_btn(c) for c in names) if b]
        await send(update, _('Чьи логи показать? Или /logs имя_контейнера'),
                   kb(*[btns[i:i + 2] for i in range(0, len(btns), 2)]) if btns else None)
        return
    name = args[0]
    if not (checks.valid_container(name) or (is_service_log(name) and checks.valid_service(name))):
        await send(update, _('Неверное имя контейнера: {escape}', escape=html.escape(name[:64])))
        return
    tail = int(args[1]) if len(args) > 1 and args[1].isdigit() else 30
    tail = max(1, min(tail, 300))
    await send(update, await asyncio.to_thread(checks.logs_text, name, tail, is_service_log(name)),
               logs_kb(name, 30 if tail == 30 else 100))


async def cmd_chart(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        name, args = split_server(ctx.args)
        period = args[0] if args and args[0] in history.PERIODS else "24h"
        await send_chart(update, period, name or None)


async def cmd_actions(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    if not actions_on():
        await send(update, _('Действия выключены (actions_enabled: false в config.yaml)'))
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, *rmenu(name))
    elif name == "":  # /actions с именем своего сервера — сразу его меню
        await send(update, *actions_menu())
    else:
        await send(update, *actions_entry())


async def cmd_updates(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, *(await asyncio.to_thread(rupd_view, name)))
    elif name is None and remote.servers(CFG):  # без имени — отчёт по всем серверам
        await send(update, *(await asyncio.to_thread(fleet.view)))
    else:
        await send(update, *(await asyncio.to_thread(pkg_view)))


async def cmd_clean(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/clean [сервер] — очистка от мусора: что и сколько можно убрать, выбор и подтверждение."""
    if not allowed(update):
        return
    if not actions_on():
        await send(update, _('Действия выключены в config.yaml'))
        return
    name, _rest = split_server(ctx.args)
    if name is None and remote.servers(CFG):
        await send(update, *clean_choice())
    else:
        await send_clean(update, name or "")


async def cmd_speed(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/speed [сервер] — тест скорости: выбор цели (Cloudflare или тестовый файл), затем пинг и скорость."""
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    await send_speed(update, name or "")


async def cmd_probe(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    arg = " ".join(ctx.args or []).strip()
    if not arg:
        await send(update, *probes_view())
        return
    norm = probes.normalize(arg)
    if not norm:
        await send(update, _('Не понял цель «{escape}».\n'
                             '\n'
                             '{PROBES_HELP}',
                             escape=html.escape(arg), PROBES_HELP=_(PROBES_HELP)))
        return
    raws = list(CFG.get("probes") or [])
    if norm in raws:
        await send(update, _('Уже проверяю: {escape}', escape=html.escape(norm)), None)
        return
    if len(raws) >= 30:
        await send(update, _('Максимум 30 целей. Удалите лишние в /probe'))
        return
    S.set("probes", raws + [norm])
    await asyncio.to_thread(run_probes_now)
    await send(update, _('➕ Добавлено: {escape}', escape=html.escape(norm)), None)
    await send(update, *probes_view())


async def cmd_incidents(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await send(update, await asyncio.to_thread(incidents.incidents_text, INC, CFG), inc_kb())


def inc_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data="inc:r"), Btn(_('📅 Отчёт за неделю'), callback_data="wk:now")],
              [Btn(_('📋 Отчёт о серверах'), callback_data="rep:menu")])


MAX_MUTE_SEC = 30 * 86400


def parse_duration(s: str) -> int | None:
    s = s.strip().lower()
    mult = {"m": 60, "м": 60, "h": 3600, "ч": 3600, "г": 3600, "d": 86400, "д": 86400}  # г — година (укр.)
    try:
        if s[-1] in mult:
            return int(float(s[:-1]) * mult[s[-1]])
        return int(float(s) * 60)
    except (ValueError, IndexError, OverflowError):  # «1e400d» даёт бесконечность
        return None


async def cmd_mute(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    sec = parse_duration(ctx.args[0]) if ctx.args else 3600
    if not sec or sec <= 0 or sec > MAX_MUTE_SEC:
        await send(update, _('Формат: /mute 30m, /mute 2h, /mute 1d (до 30 дней)'))
        return
    await send(update, set_mute(time.time() + sec))


async def cmd_unmute(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await send(update, set_mute(0))


def set_maint(until: float) -> str:
    STATE.maint_until = until
    STATE.save()
    if until <= time.time():
        return _('✅ Обслуживание закончено, алерты снова приходят')
    return _('🔧 Обслуживание до {fmt_local}: алерты не приходят', fmt_local=checks.fmt_local(CFG, until))


def maint_end_text() -> str:
    lines = [f"<b>{html.escape(host())}</b>", _('✅ Обслуживание закончилось, алерты снова приходят.')]
    probs = [k for k, s in STATE.since.items()]
    if probs:
        lines.append(_('Сейчас есть проблемы, алерты по ним придут в ближайшие минуты: ')
                     + ", ".join(html.escape(checks.key_label(k)) for k in probs[:8]))
    else:
        lines.append(_('Проблем сейчас нет.'))
    return "\n".join(lines)


async def cmd_maint(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    if ctx.args and ctx.args[0] in ("off", "stop", "0"):
        await send(update, set_maint(0))
        return
    sec = parse_duration(ctx.args[0]) if ctx.args else 1800
    if not sec or sec <= 0 or sec > 86400:
        await send(update, _('Формат: /maint 30m, /maint 2h (до суток), /maint off'))
        return
    await send(update, set_maint(time.time() + sec))


def set_mute(until: float) -> str:
    STATE.mute_until = until
    STATE.save()
    if until <= time.time():
        return _('🔔 Уведомления включены')
    return _('🔕 Уведомления выключены до {fmt_local}', fmt_local=checks.fmt_local(CFG, until))

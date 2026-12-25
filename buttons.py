"""Inline-кнопки (on_button), текст с клавиатуры (on_text), действия с подтверждением, бан, /net."""
from __future__ import annotations

import asyncio
import html
import json
import time
from pathlib import Path

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, InputMediaPhoto, Update)
from telegram.error import BadRequest
from telegram.ext import ContextTypes

import actions
import backups
import checks
import history
import images
import incidents
import fleet
import network
import pkgupdates
import remote
import updater
import i18n
from i18n import N_, _
from settings import KEEP_ON_RESET
from tgcore import ACT, CFG, CONFIG_PATH, HIST, INC, S, STATE, allowed, answer, edit, host, kb, local_dt, log, send
from views import (
    B_ALERTS, B_BILLING, B_NEWS, B_PROCS, B_REPORT, B_SERVERS, B_SERVICES, B_SETTINGS, B_STATUS, B_STOCK, B_UPDATES, act_btn,
    action_services, actions_entry, actions_log_text, actions_menu, actions_on, active_key, alert_kb, alerts_kb,
    alerts_text, chart_kb, confirm_kb, is_service_log, logs_kb, make_chart, procs_kb, send_chart, servers_view,
    services_kb, settings_text, split_server, status_kb)
from settings_menu import (
    LATEST, add_view, backup_view, check_updates, docker_view, interval_view, lang_view, name_view, pkg_view,
    probe_id, probes_view, quiet_view, remind_view, reset_view, run_probes_now, security_view, send_backups, send_file,
    set_language, set_server_title, settings_kb, WAIT_NAME, ask_name, take_name_input, smart_view, summary_view, thresholds_view, update_view, watch_view)
from remote_menu import handle_clean, handle_remote, rask, rback, send_clean, send_speed
from report_menu import (
    WAIT_TIME, cmd_billing, cmd_news, cmd_report, cmd_settings, handle_billing, handle_report, news_kb, news_text, take_time_input)
from stock_menu import cmd_stock, handle_stock
from commands import (
    cmd_alerts, cmd_procs, cmd_servers, cmd_services, cmd_status, cmd_updates, inc_kb, set_maint, set_mute, status_text)
from jobs import reschedule, run_verify, send_weekly

TEXT_BUTTONS = {B_STATUS: cmd_status, B_PROCS: cmd_procs, B_SERVICES: cmd_services,
                B_ALERTS: cmd_alerts, B_SETTINGS: cmd_settings, B_REPORT: cmd_report, B_BILLING: cmd_billing,
                B_SERVERS: cmd_servers, B_NEWS: cmd_news, B_STOCK: cmd_stock,
                B_UPDATES: cmd_updates}  # 📊 🔝 ⚙️ — со старой клавиатуры, пока её не сменили


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    # кнопка могла остаться от клавиатуры на другом языке, поэтому узнаём её на любом
    text = (update.effective_message.text or "").strip()
    fn = next((f for b, f in TEXT_BUTTONS.items() if text in i18n.variants(b)), None)
    if fn:
        WAIT_TIME.pop(update.effective_chat.id, None)  # нажал кнопку клавиатуры — время уже не ждём
        WAIT_NAME.pop(update.effective_chat.id, None)  # и имя сервера тоже
        await fn(update, ctx)
        return
    if allowed(update):
        if not await take_name_input(update, ctx, text):
            await take_time_input(update, ctx, text)


# ---------- Inline-кнопки ----------

ANSWER_AFTER = 5   # с: дольше Telegram ждать не любит — кнопку отпускаем, а действие идёт дальше


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not allowed(update):
        await q.answer(_('Доступ закрыт'), show_alert=True)
        return
    data = q.data or ""
    parts = data.split(":")
    cmd = parts[0]
    note = None
    answered = releasing = failed = False

    async def release() -> None:
        nonlocal answered, releasing
        await asyncio.sleep(ANSWER_AFTER)
        answered = releasing = True
        await answer(q)
    slow = asyncio.create_task(release())
    try:
        if cmd == "noop":
            pass
        elif cmd == "status":
            text = await asyncio.to_thread(status_text)
            if len(parts) > 1:  # из алерта: новое сообщение, алерт не трогаем
                await send(update, text, status_kb())
            else:
                await edit(update, text, status_kb())
        elif cmd == "speed" or (cmd == "rs" and len(parts) > 2 and parts[2] == "speed"):
            name = parts[1] if cmd == "rs" else ""
            rest = parts[3:] if cmd == "rs" else parts[1:]
            idx = int(rest[0]) if rest and rest[0].isdigit() else None
            if name and remote.server(name, CFG) is None:
                note = _('Сервера {name} нет в remote_servers', name=name)
            else:
                if idx is not None:
                    await answer(q, _('Меряю скорость…'))  # тест идёт ~30 с, кнопку отпускаем сразу
                    answered = True
                await send_speed(update, name, idx)
        elif cmd == "rs":
            note = await handle_remote(update, parts)
        elif cmd == "cl":
            note = await handle_clean(update, parts)
        elif cmd == "iu":
            note = await ask_image_update(update, parts)
        elif cmd == "bill":
            await handle_billing(update, parts)
        elif cmd == "stk":
            await handle_stock(update, parts, ctx.application)
        elif cmd == "news":
            await edit(update, await news_text(force=len(parts) > 1 and parts[1] == "r"), news_kb())
        elif cmd == "servers":
            view = await asyncio.to_thread(servers_view)
            if len(parts) > 1:
                await send(update, *view)
            else:
                await edit(update, *view)
        elif cmd == "procs":
            by, n = parts[1], int(parts[2])
            await edit(update, await asyncio.to_thread(checks.top_processes, n, by), procs_kb(by, n))
        elif cmd == "services":
            await edit(update, await asyncio.to_thread(checks.services_text, CFG, STATE), services_kb())
        elif cmd == "alerts":
            if len(parts) > 1:
                await send(update, alerts_text(), alerts_kb())
            else:
                await edit(update, alerts_text(), alerts_kb())
        elif cmd == "ack":
            key = active_key(parts[1])
            if key is None:
                note = _('Эта проблема уже решена')
            else:
                if key not in STATE.acked:
                    STATE.acked.append(key)
                    STATE.save()
                note = _('Принято: напоминаний не будет, пока проблема не исчезнет')
                try:
                    await q.edit_message_reply_markup(alert_kb(key))
                except BadRequest:
                    pass
        elif cmd == "ackall":
            STATE.acked.extend(k for k in list(STATE.active) if k not in STATE.acked)
            STATE.save()
            note = _('Принято: {len}', len=len(STATE.acked)) if STATE.acked else _('Активных алертов нет')
        elif cmd == "snz":
            key = active_key(parts[1])
            if key is None:
                note = _('Эта проблема уже решена')
            else:
                STATE.snoozed[key] = time.time() + 3600
                STATE.save()
                note = _('Об этой проблеме молчу до {fmt_local}', fmt_local=checks.fmt_local(CFG, STATE.snoozed[key]))
        elif cmd == "sm":
            S.set(parts[1], not CFG.get(parts[1], True))
            await edit(update, *smart_view())
        elif cmd == "smd":
            S.set("disk_forecast_days", int(parts[1]) if parts[1] in ("0", "7", "14", "30") else 14)
            await edit(update, *smart_view())
        elif cmd == "mute":
            arg = parts[1]
            if arg == "off":
                note = set_mute(0)
            elif arg == "morning":
                note = set_mute(checks.next_morning(CFG, time.time()))
            else:
                note = set_mute(time.time() + int(arg))
            if len(parts) > 2:
                await send(update, note)  # под алертом: подтверждение отдельным сообщением
            else:
                await edit(update, alerts_text(), alerts_kb())
        elif cmd == "mt":
            note = set_maint(0 if parts[1] == "off" else time.time() + int(parts[1]))
            await edit(update, alerts_text(), alerts_kb())
        elif cmd == "set":
            sub = parts[1] if len(parts) > 1 else ""
            if sub == "reset" and parts[2:] != ["yes"]:
                await edit(update, *reset_view())
            elif sub == "reset":
                S.reset(KEEP_ON_RESET)
                reschedule(ctx.application)
                note = _('Настройки сброшены к config.yaml')
                await edit(update, settings_text(), settings_kb())
            elif sub == "":
                await edit(update, settings_text(), settings_kb())
            else:
                view = {"th": thresholds_view, "int": interval_view, "watch": watch_view,
                        "quiet": quiet_view, "remind": remind_view, "summary": summary_view,
                        "docker": docker_view, "sec": security_view, "probes": probes_view,
                        "smart": smart_view, "backup": backup_view,
                        "update": update_view, "lang": lang_view, "name": name_view}[sub]
                await edit(update, *view())
        elif cmd == "th":
            key, delta = parts[1], int(parts[2])
            val = max(5, min(100, int(CFG["thresholds"].get(key) or 90) + delta))
            S.set(f"thresholds.{key}", val)
            await edit(update, *thresholds_view())
        elif cmd == "thd":
            S.set("thresholds.duration_sec", int(parts[1]))
            await edit(update, *thresholds_view())
        elif cmd == "int":
            S.set("check_interval_sec", int(parts[1]))
            reschedule(ctx.application)
            await edit(update, *interval_view())
        elif cmd == "add":
            await edit(update, *(await add_view(parts[1])))
        elif cmd == "tg":
            kind, name = parts[1], parts[2]
            on = S.toggle_item(kind, name)
            note = (_('Отслеживаю: ') if on else _('Не отслеживаю: ')) + name
            if len(parts) > 3:
                await edit(update, *(await add_view(kind)))
            else:
                await edit(update, *watch_view())
        elif cmd == "quiet":
            if parts[1] == "off":
                S.set("quiet_hours", None)
            else:
                start, end = ":".join(parts[1:]).split("-")
                S.set("quiet_hours", {"start": start, "end": end})
            await edit(update, *quiet_view())
        elif cmd == "dk":
            if parts[1] == "auto":
                S.set("containers_auto", not CFG.get("containers_auto"))
            elif parts[1] == "logs":
                S.set("log_alerts", not CFG.get("log_alerts", True))
            elif parts[1] == "every":
                S.set("log_alert_min", int(parts[2]))
            elif parts[1] == "img":
                S.set("image_alerts", not CFG.get("image_alerts", True))
                reschedule(ctx.application)
            elif parts[1] == "imgnow":
                await q.answer(_('Проверяю образы, это до минуты…'))
                answered = True
                servers, _fresh = await asyncio.to_thread(images.check, CFG, STATE, host())
                await asyncio.to_thread(STATE.save)
                up = images.update_kb(images.new_items(servers)) if actions_on() else None
                rows = list(up.inline_keyboard) if up else []
                rows.append([Btn(_('⬅️ Назад'), callback_data="set:docker")])
                await send(update, images.status_text(servers), InlineKeyboardMarkup(rows))
            if parts[1] != "imgnow":
                await edit(update, *docker_view())
        elif cmd == "chart":
            period = parts[1] if parts[1] in history.PERIODS else "24h"
            if len(parts) > 2:  # переключение периода под уже отправленным графиком
                png, caption = await make_chart(period)
                if png is None:
                    note = _('Данных за этот период пока нет')
                else:
                    await q.edit_message_media(InputMediaPhoto(png, caption=caption), reply_markup=chart_kb(period))
            else:
                await send_chart(update, period)
        elif cmd == "logs":
            name = parts[1]
            tail = int(parts[2]) if len(parts) > 2 else 30
            text = await asyncio.to_thread(checks.logs_text, name, tail, is_service_log(name))
            if len(parts) > 2:
                await edit(update, text, logs_kb(name, tail))
            else:
                await send(update, text, logs_kb(name, tail))
        elif cmd == "sec":
            key = parts[1]
            default = key not in ("ssh_alert_all_logins", "update_alerts_all")
            S.set(key, not CFG.get(key, default))
            await edit(update, *security_view())
        elif cmd == "abthr":
            S.set("autoban_threshold", int(parts[1]))
            await edit(update, *security_view())
        elif cmd == "abh":
            S.set("autoban_hours", int(parts[1]))
            await edit(update, *security_view())
        elif cmd == "secthr":
            S.set("ssh_fail_threshold", int(parts[1]))
            await edit(update, *security_view())
        elif cmd == "secforget":
            STATE.known_ips = []
            STATE.known_ip_at = {}
            STATE.save()
            note = _('Следующий вход с любого IP придёт как новый')
            await edit(update, *security_view())
        elif cmd == "pr":
            sub = parts[1]
            if sub == "del":
                raws = list(CFG.get("probes") or [])
                gone = [r for r in raws if probe_id(r) == parts[2]]
                if gone:
                    S.set("probes", [r for r in raws if r not in gone])
                    note = _('Удалено: ') + gone[0][:150]
                else:
                    note = _('Уже удалено')
            elif sub == "run":
                await asyncio.to_thread(run_probes_now)
                note = _('Проверено')
            elif sub == "fails":
                S.set("probe_fail_count", int(parts[2]))
                note = _('Сохранено')
            elif sub == "ssl":
                S.set("ssl_alerts", not CFG.get("ssl_alerts", True))
                note = _('Сохранено')
            await edit(update, *probes_view())
        elif cmd == "bk":
            sub = parts[1]
            if sub == "make":
                await q.answer(_('Делаю копию…'))
                answered = True
                path, size, removed = await asyncio.to_thread(
                    backups.make_backup, CONFIG_PATH, S.dir, int(CFG.get("backup_keep") or 14))
                await send(update, _('💾 Готово: {escape}, {fmt_bytes}',
                                     escape=html.escape(path.name), fmt_bytes=checks.fmt_bytes(size))
                                   + (_(', удалено старых: {removed}', removed=removed) if removed else ""))
                await edit(update, *backup_view())
            elif sub == "send":
                await q.answer(_('Отправляю…'))
                answered = True
                chat = [update.effective_chat.id]
                if parts[2] == "own":
                    files = backups.own_files(S.dir)
                    if not files:
                        await send(update, _('Копий бота ещё нет. Нажмите «Сделать копию бота сейчас».'))
                    else:
                        await send_backups(ctx.bot, chat, watched=False)
                else:
                    i = int(parts[2])
                    path, err = await asyncio.to_thread(backups.fetch, i)
                    if path is None:
                        await send(update, _('Не удалось: {escape}', escape=html.escape(err)))
                    else:
                        await send_file(ctx.bot, chat[0], path, _('💾 {name} с {HOST}', name=path.name, HOST=host()))
            elif sub == "verify":
                await q.answer(_('Проверяю копии, это может занять пару минут…'))
                answered = True
                text = await run_verify()
                await send(update, text)
            else:
                if sub == "time":
                    S.set("backup_time", None if parts[2] == "off" else ":".join(parts[2:]))
                    reschedule(ctx.application)
                elif sub == "pc":
                    S.set("offsite_max_age_h", None if parts[2] == "off" else int(parts[2]))
                elif sub == "vauto":
                    S.set("verify_backups", not CFG.get("verify_backups", True))
                    reschedule(ctx.application)
                elif sub == "daily":
                    S.set("backup_send_daily", not CFG.get("backup_send_daily"))
                elif sub == "alerts":
                    S.set("backup_alerts", not CFG.get("backup_alerts", True))
                elif sub == "refresh":
                    await asyncio.to_thread(backups.watched_status, None, True)
                note = _('Обновлено') if sub == "refresh" else _('Сохранено')
                await edit(update, *backup_view())
        elif cmd == "net":
            text = await asyncio.to_thread(network.net_text, CFG, HIST, ACT._helper)
            if len(parts) > 1:
                await edit(update, text, net_kb())
            else:
                await send(update, text, net_kb())
        elif cmd == "pkg":
            if parts[1] == "refresh":  # apt-get update бывает долгим, кнопку отпускаем сразу
                await q.answer(_('Обновляю списки пакетов, это может занять минуту…'))
                answered = True
            note = await handle_pkg(update, parts)
        elif cmd == "fu":
            if parts[1:2] == ["r"]:  # apt-get update и опрос серверов — до минуты, кнопку отпускаем сразу
                await q.answer(_('Обновляю списки пакетов, это может занять минуту…'))
                answered = True
            note = await fleet.handle_fleet(update, parts)
        elif cmd == "up":
            sub = parts[1]
            if sub == "check":
                await asyncio.to_thread(check_updates)
                await edit(update, *update_view())
                note = _('Не удалось проверить') if LATEST.get("error") else _('Проверено')
            elif not actions_on():
                note = _('Действия выключены в config.yaml')
            elif sub == "go":
                sha = parts[2]
                if not updater.SHA_RE.match(sha):
                    note = _('Неверная версия')
                else:
                    token = ACT.ask("update", sha, update.effective_chat.id)
                    changes = "".join(f"\n  • {html.escape(c)}" for c in LATEST.get("changes") or [])
                    await send(update, _('⬆️ Обновить бота до <b>{sha}</b>?{changes}\n'
                                         '\n'
                                         'Сначала тесты, потом перезапуск бота (около минуты без ответа). Если '
                                         'что-то пойдёт не так, вернётся прежняя версия.',
                                         sha=sha[:7], changes=changes), confirm_kb(token))
            elif sub == "prune":
                ok, out = await asyncio.to_thread(ACT._helper, "bak-list")
                try:
                    baks = json.loads(out) if ok else None
                except ValueError:
                    baks = None
                if baks is None:
                    await send(update, _('Не удалось получить список: {escape}', escape=html.escape(out)))
                elif len(baks) <= 2:
                    note = _('Старых копий: {len}, удалять нечего', len=len(baks))
                else:
                    extra = baks[2:]
                    size = sum(b["size"] for b in extra)
                    token = ACT.ask("prunebak", "2", update.effective_chat.id)
                    names = "\n".join(f"  • {html.escape(Path(b['path']).name)} ({checks.fmt_bytes(b['size'])})"
                                      for b in extra)
                    await send(update, _('🧽 Удалить {len} старых копий кода и освободить {fmt_bytes}? Две самые '
                                         'новые останутся.\n'
                                         '{names}',
                                         len=len(extra), fmt_bytes=checks.fmt_bytes(size), names=names),
                               confirm_kb(token))
        elif cmd == "act":
            if not actions_on():
                note = _('Действия выключены в config.yaml')
            else:
                await handle_act(update, parts)
        elif cmd in ("do", "no"):
            note = await handle_confirm(update, cmd, parts[1], parts[2] if len(parts) > 2 else "")
        elif cmd == "name" and parts[1] == "edit":
            target = parts[2] if len(parts) > 2 else ""
            if target and remote.server(target, CFG) is None:
                note = _('Сервера {name} нет в remote_servers', name=target)
            else:
                WAIT_TIME.pop(update.effective_chat.id, None)
                await send(update, ask_name(update.effective_chat.id, target))
        elif cmd == "name":
            if parts[1] == "reset" and len(parts) > 2:
                set_server_title(parts[2], None)
                note = _('Имя как в config.yaml: {name}', name=remote.label(parts[2]))
            elif parts[1] == "reset":
                S.unset("server_name")
                note = _('Имя как в config.yaml: {name}', name=host())
            await edit(update, *name_view())
        elif cmd == "lang":
            if parts[1] in i18n.LANGS:
                await set_language(update, ctx, parts[1])
                note = _('Сохранено')
            await edit(update, settings_text(), settings_kb())
        elif cmd == "remind":
            S.set("remind_min", int(parts[1]))
            await edit(update, *remind_view())
        elif cmd == "summary":
            S.set("daily_summary", None if parts[1] == "off" else ":".join(parts[1:]))
            reschedule(ctx.application)
            await edit(update, *summary_view())
        elif cmd == "inc":
            text = await asyncio.to_thread(incidents.incidents_text, INC, CFG)
            if len(parts) > 1:
                await edit(update, text, inc_kb())
            else:
                await send(update, text, inc_kb())
        elif cmd == "rep":
            res = await handle_report(update, ctx, parts)
            if res is None:
                answered = True
            else:
                note = res or None
        elif cmd == "wk":
            if parts[1] == "now":
                await answer(q, _('Собираю отчёт…'))
                answered = True
                await send_weekly(ctx.bot, [update.effective_chat.id])
            else:
                S.set("weekly_report", None if parts[2] == "off" else ":".join(parts[2:]))
                reschedule(ctx.application)
                note = _('Сохранено')
                await edit(update, *summary_view())
        elif cmd == "mo":
            S.set("monthly_report", None if parts[2] == "off" else ":".join(parts[2:]))
            reschedule(ctx.application)
            note = _('Сохранено')
            await edit(update, *summary_view())
        if cmd in ("th", "thd", "int", "tg", "quiet", "remind", "summary", "dk", "sec", "secthr", "abthr", "abh", "sm", "smd",
                   "bk") and note is None:
            note = _('Сохранено')
    except Exception:
        log.exception("Ошибка кнопки %s", data)
        note = _('Ошибка, подробности в журнале бота')
        failed = True
    finally:
        if not releasing:   # иначе ответ как раз уходит — не обрываем
            slow.cancel()
    if not answered:
        await answer(q, note or None)
    elif failed or (note and releasing and note != _('Сохранено')):   # кнопку уже отпустили — подсказка сообщением
        await send(update, ("❌ " if failed else "") + html.escape(note))


# ---------- Действия ----------

async def handle_act(update: Update, parts: list[str]) -> None:
    chat_id = update.effective_chat.id
    sub = parts[1]
    if sub == "menu":
        await edit(update, *actions_entry())
    elif sub == "local":
        await edit(update, *actions_menu())
    elif sub == "log":
        await send(update, actions_log_text())
    elif sub == "killmenu":
        rows = await asyncio.to_thread(actions.top_for_kill)
        btns = []
        for pid, name, cpu, __ in rows:
            btns.append([Btn(f"⛔ {name[:20]} (PID {pid}, CPU {cpu:.0f}%)", callback_data=f"act:kill:{pid}")])
        await send(update, _('⛔ <b>Какой процесс остановить?</b> (SIGTERM, процесс может завершиться не сразу)'),
                   InlineKeyboardMarkup(btns) if btns else None)
    elif sub == "ctr":
        name = parts[2]
        token = ACT.ask("ctr", name, chat_id)
        await send(update, _('♻️ Перезапустить контейнер <b>{escape}</b>?\n'
                             'Бот внутри будет недоступен несколько секунд.',
                             escape=html.escape(name)), confirm_kb(token))
    elif sub == "svc":
        name = parts[2]
        if name not in action_services():
            await send(update, _('Служба {escape} не входит в action_services в config.yaml', escape=html.escape(name)))
            return
        token = ACT.ask("svc", name, chat_id)
        await send(update, _('♻️ Перезапустить службу <b>{escape}</b>?', escape=html.escape(name)), confirm_kb(token))
    elif sub == "kill":
        pid = int(parts[2])
        try:
            p = await asyncio.to_thread(lambda: actions.psutil.Process(pid))
            name, created = p.name(), p.create_time()
            cmdline = " ".join(p.cmdline())[:150]
        except Exception:
            await send(update, _('Процесс уже завершился'))
            return
        token = ACT.ask("kill", str(pid), chat_id, name=name, created=created)
        await send(update, _('⛔ Остановить процесс <b>{escape}</b> (PID {pid})?\n'
                             '<code>{escape2}</code>',
                             escape=html.escape(name), pid=pid, escape2=html.escape(cmdline)), confirm_kb(token))
    elif sub == "clean":
        await send_clean(update, "")
    elif sub == "ban":
        await ask_ban(update, ":".join(parts[2:]))
    elif sub == "unban":
        ip = ":".join(parts[2:])
        token = ACT.ask("unban", ip, chat_id)
        await send(update, _('Снять блокировку с <b>{escape}</b>?', escape=html.escape(ip)), confirm_kb(token))
    elif sub == "banned":
        ok, out = await asyncio.to_thread(ACT._helper, "banned-list")
        try:
            ips = json.loads(out) if ok else None
        except ValueError:
            ips = None
        if ips is None:
            await send(update, _('Не удалось получить список: {escape}', escape=html.escape(out)))
        elif not ips:
            await send(update, _('🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP</code>'))
        else:
            def note(ip: str) -> str:
                if ip not in STATE.autobans:
                    return ""
                until = STATE.autobans[ip]
                return _(' (автобан навсегда)') if not until else _(' (автобан до {local_dt})',
                                                                    local_dt=local_dt(until))
            btns = [[b] for b in (act_btn(_('✅ Разблокировать {ip}',
                                            ip=ip), f"act:unban:{ip}") for ip in ips[:20]) if b]
            await send(update, _('🚫 <b>Заблокированные ботом IP ({len})</b>\n', len=len(ips))
                       + "\n".join(html.escape(i + note(i)) for i in ips[:50]),
                       InlineKeyboardMarkup(btns) if btns else None)
    elif sub == "reboot":
        token = ACT.ask("reboot", "", chat_id)
        await send(update, f"🖥 <b>{html.escape(host())}</b>\n"
                   + _('🔄 <b>Перезагрузить сервер?</b>\nСервер и все контейнеры будут недоступны 1–2 минуты.'),
                   confirm_kb(token, _('Да, перезагрузить')))


async def handle_pkg(update: Update, parts: list[str]) -> str | None:
    sub = parts[1]
    from_all = parts[-1] == "all" and sub in ("view", "refresh")   # из отчёта по всем серверам (pkg:go:all — другое)
    if sub == "view":
        view = await asyncio.to_thread(pkg_view, from_all)
        await (send if parts[-1] == "new" else edit)(update, *view)
    elif sub == "refresh":
        ok, out = await asyncio.to_thread(ACT._helper, "apt-refresh", timeout=600)
        await edit(update, *(await asyncio.to_thread(pkg_view, from_all)))
        if not ok:
            await send(update, _('Не удалось обновить списки пакетов: {escape}', escape=html.escape(out[-500:])))
    elif sub == "go":
        mode = parts[2] if len(parts) > 2 else ""
        if not actions_on():
            return _('Действия выключены в config.yaml')
        if mode not in pkgupdates.MODES:
            return _('неизвестное действие')
        if pkgupdates.running():
            return _('установка обновлений уже идёт')
        pkgs = await asyncio.to_thread(pkgupdates.upgradable) or []
        chosen = pkgupdates.installable(pkgs, mode)
        if not chosen:
            return _('Нечего устанавливать')
        token = ACT.ask("apt", mode, update.effective_chat.id)
        await send(update, _('📦 Установить {what}: {len} пак.?\n'
                             '<code>{names}</code>\n'
                             '\n'
                             'Установка идёт в фоне, обычно 1–5 минут. Службы, которые используют обновлённые '
                             'библиотеки, перезапустятся автоматически (это может быть Docker с контейнерами и сам '
                             'бот), поэтому бот может ненадолго замолчать. Настройки пакетов не меняются, пакеты не '
                             'удаляются. Сервер сам не перезагружается: если перезагрузка нужна, бот напишет.',
                             what=pkgupdates.mode_text(mode), len=len(chosen),
                             names=html.escape(pkgupdates.names_short([p.name for p in chosen], 20))),
                   confirm_kb(token, N_('✅ Да, установить')))
    return None


async def ask_image_update(update: Update, parts: list[str]) -> str | None:
    """iu:СЕРВЕР:КОНТЕЙНЕР — подтверждение «⬆️ Обновить» образ (свой сервер — «.»)."""
    if not actions_on():
        return _('Действия выключены в config.yaml')
    if len(parts) != 3 or not checks.valid_container(parts[2]):
        return _('неверная цель: {target}', target=":".join(parts[1:]))
    sid, name = parts[1], parts[2]
    if sid != images.LOCAL and remote.server(sid, CFG) is None:
        return _('Сервера {name} нет в remote_servers', name=sid)
    image = await asyncio.to_thread(images.image_of, sid, name)
    local = sid == images.LOCAL
    token = ACT.ask("img" if local else "rimg", name if local else f"{sid}{remote.SEP}{name}", update.effective_chat.id)
    title = host() if local else remote.label(sid, CFG)
    await send(update, images.confirm_text(title, name, image), confirm_kb(token, N_('⬆️ Обновить')))
    return None


async def ask_ban(update: Update, ip: str) -> None:
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        await send(update, _('Это не IP-адрес: {escape}', escape=html.escape(ip)))
        return
    if a.is_private or a.is_loopback:
        await send(update, _('Локальные адреса не блокирую'))
        return
    note = ""
    if ip in STATE.known_ips:
        note = _('\n⚠️ С этого IP раньше был успешный вход по SSH. Если это вы, не блокируйте.')
    token = ACT.ask("ban", ip, update.effective_chat.id)
    await send(update, _('🚫 Заблокировать все входящие соединения с <b>{escape}</b> (ufw)?{note}\n'
                         'IP с открытой сейчас SSH-сессией помощник не заблокирует, чтобы не отрезать вас.',
                         escape=html.escape(ip), note=note),
               confirm_kb(token))


async def cmd_ban(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    if not actions_on():
        await send(update, _('Действия выключены (actions_enabled: false в config.yaml)'))
        return
    name, args = split_server(ctx.args)
    if not args:
        await send(update, _('Формат: /ban 203.0.113.5. Список заблокированных — «Настройки → 🛡 Безопасность».')
                   + "".join("\n" + _('На сервере {name}: <code>/ban 203.0.113.5 {name}</code>', name=html.escape(s["name"]))
                             for s in remote.servers(CFG)))
        return
    if name:
        import ipaddress
        try:
            ipaddress.ip_address(args[0])
        except ValueError:
            await send(update, _('Это не IP-адрес: {escape}', escape=html.escape(args[0])))
            return
        await rask(update, name, "ban", args[0])
        return
    await ask_ban(update, args[0])


async def cmd_net(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    name, _rest = split_server(ctx.args)
    if name:
        await send(update, remote.net_text(name, STATE),
                   kb([Btn(_('🔄 Обновить'), callback_data=f"rs:{name}:net"), rback(name)]))
        return
    await send(update, await asyncio.to_thread(network.net_text, CFG, HIST, ACT._helper), net_kb())


def net_kb() -> InlineKeyboardMarkup:
    return kb([Btn(_('🔄 Обновить'), callback_data="net:r"), Btn(_('📈 График'), callback_data="chart:24h")])


LONG_ACTIONS = ("img", "rimg", "clean", "rclean")  # итог приходит новым сообщением (с уведомлением)


async def handle_confirm(update: Update, cmd: str, token: str, step: str = "") -> str | None:
    chat_id = update.effective_chat.id
    p = ACT.take(token, chat_id)
    if p is None:
        await edit(update, _('⌛ Подтверждение устарело, начните заново'))
        return None
    if cmd == "no":
        ACT.drop(token)
        await edit(update, _('✖️ Отменено: {describe}', describe=html.escape(actions.describe(p))))
        return _('Отменено')
    if p.kind in ("reboot", "rreboot"):
        if p.stage == 1:
            if step:
                return None  # кнопки второго шага ещё не было: чужие данные не выполняем
            p.stage = 2
            p.expires = time.time() + 60
            await edit(update, _('⚠️ <b>Точно перезагрузить сервер?</b> Это второе и последнее подтверждение.'),
                       confirm_kb(token, _('🔄 Перезагрузить сейчас'), "2"))
            return None
        if step != "2":
            # повторное (двойное) нажатие кнопки первого шага — не второе подтверждение
            return _('Подтвердите кнопкой «🔄 Перезагрузить сейчас»')
    ACT.drop(token)
    await edit(update, _('⏳ Выполняю: {describe}…', describe=html.escape(actions.describe(p))))
    ok, out = await asyncio.to_thread(ACT.execute, p)
    if p.kind == "rapt" and ok:
        srv, mode = p.arg.split(remote.SEP, 1)
        fleet.started(srv, mode)
        await edit(update, _("⏳ Установка обновлений на {name} запущена ({what}). Результат пришлю, когда закончится, обычно через 1–5 минут.",
                             name=html.escape(remote.label(srv)), what=pkgupdates.mode_text(mode)))
        return None
    if p.kind == "apt" and ok:
        await edit(update, _('⏳ Установка обновлений запущена ({what}). Результат пришлю, когда закончится, '
                             'обычно через 1–5 минут.', what=pkgupdates.mode_text(p.arg)))
        return None
    if p.kind == "update" and ok:
        await edit(update, _('⏳ Обновление до {arg} запущено. Сначала тесты новой версии, потом перезапуск. '
                             'Результат пришлю через 1–3 минуты.',
                             arg=p.arg[:7]))
        return None
    out = out.strip()[-1500:] or (_('готово') if ok else _('ошибка без вывода'))
    icon = "✅" if ok else "❌"
    text = f"{icon} {html.escape(actions.describe(p))}\n<pre>{html.escape(out)}</pre>"
    if p.kind in LONG_ACTIONS:
        # долгое действие: правка сообщения приходит без уведомления — итог отдельным сообщением
        await edit(update, _('{icon} {describe}: итог — следующим сообщением.',
                             icon=icon, describe=html.escape(actions.describe(p))))
        await send(update, text)
    else:
        await edit(update, text)
    return None

"""Фоновые задачи: проверка и алерты, автобан, бэкапы, проверка копий, недельный отчёт, ленты статуса,
расписание задач."""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import time

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup)
from telegram.ext import (Application, ContextTypes)

import actions
import autoupd
import backups
import billing
import checks
import errdigest
import fleet
import history
import hzwatch
import images
import incidents
import remote
import report
import security
import silence
import statusfeed
import statusfiles
import stock
import watchdog
from i18n import _
from tgcore import (ACT, BILL, CFG, CONFIG_PATH, HIST, INC, S, STATE, STOCK, broadcast, deliver, flush_outbox, host,
                    kb, local_dt, log, to_apps)
from views import act_btn, actions_on, alert_kb, alert_text, banned_ips, group_kb, group_text, status_kb
from settings_menu import report_apt, report_update, send_backups, verify_line
from report_menu import billing_remind_job, monthly_report_job, report_daily_job, report_job
from stock_menu import stock_apply, stock_notify
from commands import maint_end_text


async def monitor_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await _monitor(ctx)
    finally:
        watchdog.check_done()  # для сторожа systemd: проверка не зависла


async def watchdog_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в 30 с — «жив» для systemd (WatchdogSec в юните), пока минутная проверка заканчивается вовремя."""
    watchdog.ping(CFG)


async def _monitor(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:  # сначала то, что не ушло при прошлом сбое связи с Telegram
        await flush_outbox(ctx.bot)
    except Exception:
        log.exception("Не удалось дослать отложенные сообщения")
    try:
        alerts = await asyncio.to_thread(checks.step, CFG, STATE, None, None, HIST, INC)
    except Exception:
        log.exception("Ошибка проверки")
        return
    try:
        await asyncio.to_thread(HIST.record, checks.LAST_SAMPLE)
    except Exception:
        log.exception("Не удалось записать историю")
    try:  # заранее, чтобы карточка своего сервера открывалась сразу, а не ждала docker stats ~2 с
        await asyncio.to_thread(checks.refresh_container_stats)
    except Exception:
        log.exception("Не удалось обновить docker stats")
    if CFG.get("heartbeat_url"):
        ok = await asyncio.to_thread(security.heartbeat, CFG["heartbeat_url"])
        if ok != STATE.heartbeat_ok:
            log.info("Сигнал во внешний сервис: %s", "ok" if ok else "не доходит")
            STATE.heartbeat_ok = ok
        if not ok:
            STATE.net_fail_at = time.time()
    if STATE.maint_until and not STATE.in_maintenance(time.time()):
        STATE.maint_until = 0.0  # обслуживание кончилось по времени
        STATE.save()
        await broadcast(ctx.bot, maint_end_text(), kind="action")
    try:
        await run_autoban(ctx.bot)
    except Exception:
        log.exception("Ошибка автобана")
    try:
        await report_update(ctx.bot)
    except Exception:
        log.exception("Не удалось сообщить результат обновления")
    try:
        await report_apt(ctx.bot)
    except Exception:
        log.exception("Не удалось сообщить результат установки пакетов")
    try:
        await fleet.report_remote(ctx.bot)
    except Exception:
        log.exception("Не удалось сообщить результат установки пакетов на другом сервере")
    alerts = [a for a in alerts if a.send != "journal"]  # деплой и т.п.: только в журнале инцидентов
    if CFG.get("group_alerts", True) and len(alerts) > 3:
        await send_group(ctx.bot, alerts)
        return
    for a in alerts:
        if a.key and a.kind in ("alert", "remind"):
            APP_KEYS.add(a.key)
        elif a.kind == "recovered":
            APP_KEYS.discard(a.key)
        markup = alert_kb(a.key, a.kind in ("alert", "remind")) if a.kind in ("alert", "remind") or checks.local_key(a.key or "").startswith(("log:", "slog:", "brute:", "apt:updates")) else None
        if a.key == "apt:updates":
            markup = kb([Btn(_('📦 Показать и установить'), callback_data="pkg:view:new")],
                        [Btn(_('⬆️ Все серверы'), callback_data="fu:view:new")] if remote.servers(CFG) else [])
        await broadcast(ctx.bot, alert_text(a), markup, silent=a.send == "quiet", kind=push_kind(a), key=a.key)


APP_KEYS: set[str] = set()   # ключи тревог, о которых в приложении висит отдельное уведомление


async def send_group(bot, alerts: list) -> None:
    """Больше трёх событий разом — одним сообщением. Тихое, если тихие все; «✅» — если всё восстановилось.
    В приложении восстановление, у которого там висит своя тревога, приходит отдельно, чтобы её заменить."""
    solo = [a for a in alerts if a.kind == "recovered" and a.key in APP_KEYS]
    for a in solo:
        APP_KEYS.discard(a.key)
        to_apps(alert_text(a), None, a.send == "quiet", "ok", a.key)
    rest = [a for a in alerts if a not in solo]
    if len(rest) <= 3:   # осталось немного — обычными уведомлениями
        for a in rest:
            if a.key and a.kind in ("alert", "remind"):
                APP_KEYS.add(a.key)
            to_apps(alert_text(a), None, a.send == "quiet", push_kind(a), a.key)
    else:
        to_apps(group_text(rest), group_kb(), all(a.send == "quiet" for a in rest), group_kind(rest))
    await broadcast(bot, group_text(alerts), group_kb(), silent=all(a.send == "quiet" for a in alerts),
                    kind=group_kind(alerts), apps=False)


def group_kind(alerts: list) -> str:
    return "ok" if all(a.kind == "recovered" for a in alerts) else "alert"


def push_kind(a) -> str:
    """Вид уведомления в приложении (push.CATS) для алерта из checks.step: восстановление, бэкапы, безопасность;
    остальное push определит по значку текста."""
    k = checks.local_key(a.key or "")
    if a.kind == "recovered":
        return "ok"
    if k.startswith("bak"):
        return "backup"
    if k.startswith(("brute", "ssh", "access", "port", "login")):
        return "security"
    return "alert"


def ban_log(ip: str, kind: str, ok: bool, out: str) -> None:
    ACT.log(actions.Pending(kind, ip), ok, out)


def autoban_step(now: float) -> tuple[list[tuple[str, int]], list[str]]:
    """Снять истёкшие автобаны и заблокировать новых подборщиков. ([(ip, попыток)], [снятые ip])."""
    lifted = []
    changed_unban = False
    if not actions_on():
        return [], lifted
    for ip in security.expired_autobans(STATE, now):
        ok, out = ACT._helper("unban-ip", ip, timeout=30)
        ban_log(ip, "unban", ok, _('автобан истёк: ') + out)
        if ok or out == _(actions.HELPER_ERRORS["not banned by monitor-bot"]):  # сняли или правила уже нет
            STATE.autobans.pop(ip, None)
            if ok:
                lifted.append(ip)
        else:  # не забываем бан, иначе он стал бы вечным: повторим через час
            STATE.autobans[ip] = now + security.AUTOBAN_RETRY
            changed_unban = True
            log.warning("Не удалось снять автобан %s: %s", ip, out)
    banned = []

    def ban(target: str, n: int, why: str) -> None:
        ok, out = ACT._helper("ban-ip", target, timeout=30)
        ban_log(target, "ban", ok, _('автобан ({why}): {out}', why=why, out=out))
        if ok and not out.startswith("already banned"):  # ручной бан не превращаем во временный
            hours = security.ban_hours(CFG, STATE, target, now)  # повторно за 30 дней — навсегда
            STATE.autobans[target] = now + hours * 3600 if hours else 0
            security.remember_ban(STATE, target, now)
            banned.append((target, n))
        else:  # уже заблокирован вручную или помощник отказал — час не трогаем
            STATE.autoban_skip[target] = now
            if not ok:
                log.warning("Автобан %s не удался: %s", target, out)
    for ip, n in security.autoban_candidates(CFG, STATE, now):
        ban(ip, n, _('{n} попыток', n=n))
    for net, ips in security.net_candidates(CFG, STATE, now):  # после IP: свежезабаненные IP тоже считаются
        ban(net, len(ips), _('подборщики из одной подсети: ') + ", ".join(ips[:5]))
    STATE.autoban_skip = {ip: ts for ip, ts in STATE.autoban_skip.items() if now - ts < security.AUTOBAN_RETRY}
    if banned or lifted or changed_unban:
        STATE.save()
    return banned, lifted


def autoban_line(target: str, n: int) -> str:
    until = STATE.autobans.get(target)
    if until == 0:
        repeat = (STATE.ban_history.get(target) or [0])[0] > 1
        dur = _('навсегда') + (_(' (уже банили)') if repeat else "")
    else:
        hours = round(((until or 0) - time.time()) / 3600)
        dur = security.ban_duration_text(max(hours, 1))
    if "/" in target:
        return _('подсеть {target} {dur} ({n} IP подбирали пароль)', target=target, dur=dur, n=n)
    return _('{target} {dur} ({n} попыток за час)', target=target, dur=dur, n=n)


async def run_autoban(bot) -> None:
    now = time.time()
    banned, __ = await asyncio.to_thread(autoban_step, now)
    if not banned:
        return
    text = _('🚫 Автобан: ') + "; ".join(autoban_line(t, n) for t, n in banned)
    try:
        await asyncio.to_thread(INC.event, "autoban", text, now)
    except Exception:
        log.exception("Журнал инцидентов: автобан")
    if STATE.muted(now) or checks.in_quiet_hours(CFG, now):
        return  # не критично: видно в журнале, в «Заблокированных IP» и в недельном отчёте
    btns = [[b] for b in (act_btn(_('✅ Разблокировать {ip}', ip=ip), f"act:unban:{ip}") for ip, __ in banned[:5]) if b]
    await broadcast(bot, f"<b>{html.escape(host())}</b>\n{html.escape(text)}", InlineKeyboardMarkup(btns) if btns else None,
                    kind="security")


async def backup_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        path, size, __ = await asyncio.to_thread(backups.make_backup, CONFIG_PATH, S.dir,
                                                int(CFG.get("backup_keep") or 14))
        log.info("Копия бота: %s (%s байт)", path.name, size)
    except Exception as e:
        log.exception("Не удалось сделать копию бота")
        await broadcast(ctx.bot, _('<b>{escape}</b>\n'
                                   '❌ Не удалось сделать копию бота: {escape2}',
                                   escape=html.escape(host()), escape2=html.escape(str(e))), kind="backup")
        return
    if CFG.get("backup_send_daily"):
        try:
            errors = await send_backups(ctx.bot, CFG["allowed_chats"], own=path)
        except Exception as e:
            log.exception("Не удалось отправить копии")
            errors = [str(e)]
        if errors:
            await broadcast(ctx.bot, _('❌ Не все копии удалось отправить:\n') + html.escape("\n".join(errors)), kind="backup")


async def run_verify() -> str:
    results, err = await asyncio.to_thread(backups.verify_all, S.dir)
    STATE.verify_last = {"ts": time.time(), "results": results, "err": err}
    await asyncio.to_thread(STATE.save)
    return backups.verify_text(results, err, local_dt(STATE.verify_last["ts"]))


async def verify_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в неделю: копии читаются целиком? Пишем, только если что-то не так."""
    try:
        text = await run_verify()
    except Exception as e:
        log.exception("Ошибка проверки копий")
        await broadcast(ctx.bot, _('<b>{escape}</b>\n'
                                   '❌ Не удалось проверить копии: {escape2}',
                                   escape=html.escape(host()), escape2=html.escape(str(e))), kind="backup")
        return
    v = STATE.verify_last
    log.info("Проверка копий: %s", "есть ошибки" if backups.verify_failed(v["results"]) else "ok")
    if backups.verify_failed(v["results"]) or v.get("err"):
        await broadcast(ctx.bot, f"<b>{html.escape(host())}</b>\n{text}", kind="backup")


def weekly_extra() -> list[str]:
    lines = [_('💾 Бэкапы:'), "  " + verify_line(), "  " + backups.offsite_text(CFG, time.time())]
    ips = banned_ips()
    if ips is not None:
        lines.append(_('🚫 Заблокировано IP ботом: {n}', n=len(ips)))
    lines += security.ssh_week_lines(STATE, time.time())
    try:  # оплата и тарифы — в отчёте коротко; API не ответил — строка об этом, отчёт уходит
        lines += BILL.week_lines(CFG, dt.datetime.now(checks.tz(CFG)).date())
    except Exception:
        log.exception("Недельный отчёт: оплата")
    lines += stock.week_lines(CFG, STATE.stock)
    uu = [autoupd.week_line(s, st, time.time(), checks.tz(CFG)) for s, st in STATE.autoupd_last.items()]
    if any(uu):
        lines += [_('🩹 Автообновления:')] + ["  " + x for x in uu if x]
    sf = statusfiles.week_lines(STATE.status_files_last)
    if sf:
        lines += [_('🗂 Скрипты копий:')] + ["  " + x for x in sf]
    return lines


async def send_weekly(bot, chat_ids: list[int]) -> None:
    def build():
        now = time.time()
        text = incidents.weekly_text(CFG, INC, HIST, now, weekly_extra())
        try:
            png = history.chart_png(HIST, "7d", checks.tz(CFG), host(), now)
        except Exception:
            log.exception("Не удалось построить график для отчёта")
            png = None
        return text, png
    text, png = await asyncio.to_thread(build)
    text = f"<b>{html.escape(host())}</b>\n{text}"
    for c in chat_ids:
        try:
            if await deliver(bot, c, text) and png:
                await bot.send_photo(c, photo=png, caption=_('📈 За 7 дней'))
        except Exception:
            log.exception("Не удалось отправить недельный отчёт в %s", c)


async def weekly_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await send_weekly(ctx.bot, CFG["allowed_chats"])


async def status_feed_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Новости со страниц статуса хостингов (status_feeds): сбои и плановые работы."""
    try:
        msgs, errors = await asyncio.to_thread(statusfeed.check, CFG, STATE.status_feeds)
    except Exception:
        log.exception("Не удалось проверить страницы статуса")
        return
    for e in errors:  # страница статуса недоступна — не авария, проверим в следующий раз
        log.warning("Страница статуса: %s", e)
    await asyncio.to_thread(STATE.save)
    now = time.time()
    silent = STATE.muted(now) or STATE.in_maintenance(now) or checks.in_quiet_hours(CFG, now)
    for text in msgs:
        await broadcast(ctx.bot, text, silent=silent, kind="feed")


async def images_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в день: у образа контейнера на каком-то сервере в реестре вышла новая версия того же тега."""
    try:
        _servers, fresh = await asyncio.to_thread(images.check, CFG, STATE, host())
    except Exception:
        log.exception("Не удалось проверить образы Docker")
        return
    await asyncio.to_thread(STATE.save)
    if fresh:
        now = time.time()
        silent = STATE.muted(now) or STATE.in_maintenance(now) or checks.in_quiet_hours(CFG, now)
        markup = images.update_kb(fresh) if CFG.get("actions_enabled", True) else None
        await broadcast(ctx.bot, images.new_text(fresh), markup, silent=silent, kind="update")


async def stock_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Наличие тарифов из списка stock_watch: пишем, когда тариф появился в локации или закончился."""
    try:
        res, errors = await asyncio.to_thread(STOCK.check, CFG, True)
    except Exception:
        log.exception("Не удалось проверить наличие тарифов")
        return
    for e in errors:  # API хостинга не ответил — не авария, проверим в следующий раз
        log.warning("Наличие тарифов: %s", e)
    msgs, links = await asyncio.to_thread(stock_apply, res)
    await stock_notify(ctx.bot, msgs, links)


async def hetzner_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Hetzner Cloud API: сервер проекта не running, израсходован трафик тарифа (пороги hetzner_traffic_pct)."""
    token = billing.configured(CFG)["hetzner"]
    if not token:
        return
    try:
        servers = await asyncio.to_thread(hzwatch.fetch, token)
    except billing.ApiError as e:  # API не ответил — не авария, спросим в следующий раз
        log.warning("Hetzner API: %s", e)
        return
    except Exception:
        log.exception("Не удалось опросить Hetzner API")
        return
    STATE.hetzner_watch, msgs = hzwatch.step(CFG, STATE.hetzner_watch, servers)
    now = time.time()
    try:  # защита от удаления, старые снимки, действия в панели — сбой не мешает тревогам выше
        extra = await asyncio.to_thread(hzwatch.fetch_extra, token, CFG, servers)
        STATE.hetzner_watch, more = hzwatch.extra_step(CFG, STATE.hetzner_watch, servers, extra, now, checks.tz(CFG))
        msgs += more
    except billing.ApiError as e:
        log.warning("Hetzner API (снимки, действия): %s", e)
    except Exception:
        log.exception("Не удалось узнать снимки и действия Hetzner")
    await asyncio.to_thread(STATE.save)
    for key, text, critical in msgs:
        recovered = key.startswith("status:") and not critical  # «✅ снова работает» — не новый инцидент
        try:
            if not recovered:
                await asyncio.to_thread(INC.event, key, text, now)
        except Exception:
            log.exception("Журнал инцидентов: Hetzner")
        quiet = STATE.muted(now) or STATE.in_maintenance(now) or (not critical and checks.in_quiet_hours(CFG, now))
        await broadcast(ctx.bot, html.escape(text), silent=quiet)


def autoupd_collect() -> list[tuple[str, dict | None]]:
    """[(сервер, uu-status или None)]: свой — помощник, другие — последний ответ агента v13."""
    out = []
    ok, text = ACT._helper("uu-status", timeout=60)
    out.append((host(), autoupd.parse(text) if ok else None))
    for srv in remote.servers(CFG):
        uu = remote.last_data(srv["name"]).get("uu")
        out.append((srv["name"], uu if isinstance(uu, dict) else None))
    return out


async def autoupd_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в час: автообновления на всех серверах выключены, давно не запускались или упали."""
    try:
        results = await asyncio.to_thread(autoupd_collect)
    except Exception:
        log.exception("Не удалось узнать состояние автообновлений")
        return
    now = time.time()
    msgs = []
    for server, st in results:
        STATE.autoupd, new = autoupd.step(CFG, STATE.autoupd, server, st, now, checks.tz(CFG))
        if st is not None:
            STATE.autoupd_last[server] = st
        msgs += new
    await asyncio.to_thread(STATE.save)
    silent = STATE.muted(now) or STATE.in_maintenance(now) or checks.in_quiet_hours(CFG, now)
    for text in msgs:
        try:
            await asyncio.to_thread(INC.event, "autoupd", text.split("\n", 1)[-1], now)
        except Exception:
            log.exception("Журнал инцидентов: автообновления")
        await broadcast(ctx.bot, text, silent=silent)


async def statusfiles_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в час: файлы статуса чужих скриптов (копия и проверка восстановления BankInfo) — ошибка или давно не обновлялись."""
    try:
        ok, out = await asyncio.to_thread(ACT._helper, "status-files", timeout=60)
    except Exception:
        log.exception("Не удалось прочитать файлы статуса")
        return
    items = statusfiles.parse(out) if ok else None
    now = time.time()
    STATE.status_files, msgs = statusfiles.step(STATE.status_files, items, now, checks.tz(CFG))
    if items is not None:
        STATE.status_files_last = items
    await asyncio.to_thread(STATE.save)
    silent = STATE.muted(now) or STATE.in_maintenance(now) or checks.in_quiet_hours(CFG, now)
    for text in msgs:
        if not text.startswith("✅"):
            try:
                await asyncio.to_thread(INC.event, "statusfiles", text, now)
            except Exception:
                log.exception("Журнал инцидентов: файлы статуса")
        await broadcast(ctx.bot, f"<b>{html.escape(host())}</b>\n{text}", silent=silent, kind="backup")


def silence_collect() -> list[tuple[str, str, str, float, float | None]]:
    """[(подпись сервера, ключ, имя, часов, время последней строки или None)] по silence_alerts."""
    out = []
    own_states = None
    for server, name, hours in silence.entries(CFG):
        key = f"{server}:{name}"
        last = None
        if not server:
            if own_states is None:
                own_states = checks.container_states() or {}
            if name in own_states:
                if own_states[name] == "running":
                    ok, text = ACT._helper("last-log", name, timeout=60)
                    last = silence.parse_ts(text) if ok else None
            elif checks.service_state(name) == "running":
                last = silence.journal_last(name)
            out.append((host(), key, name, hours, last))
            continue
        srv = remote.server(server, CFG)
        if not srv:
            continue
        data = remote.last_data(server)
        ctrs = data.get("containers") or {}
        if name in ctrs:
            kind = "ctr"
            running = (ctrs[name] or {}).get("state") == "running"
        else:
            kind = "svc"
            running = (data.get("services") or {}).get(name, "running") == "running"
        if running and int(data.get("v") or 0) >= 13:
            ok, text = remote.run_agent(srv, ["lastlog", kind, name], timeout=60, cfg=CFG)
            last = silence.parse_ts(text) if ok else None
        out.append((server, key, name, hours, last))
    return out


async def silence_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """«Бот замолчал»: работающий контейнер или служба из silence_alerts давно ничего не пишут в лог."""
    try:
        rows = await asyncio.to_thread(silence_collect)
    except Exception:
        log.exception("Не удалось проверить, пишут ли боты в лог")
        return
    now = time.time()
    msgs = []
    for label, key, name, hours, last in rows:
        STATE.silence, text = silence.step(STATE.silence, label, key, name, hours, last, now, checks.tz(CFG))
        if text:
            msgs.append(text)
    if msgs:
        await asyncio.to_thread(STATE.save)
    silent = STATE.muted(now) or STATE.in_maintenance(now) or checks.in_quiet_hours(CFG, now)
    for text in msgs:
        if "🔇" in text:
            try:
                await asyncio.to_thread(INC.event, "silence", text.split("\n", 1)[-1], now)
            except Exception:
                log.exception("Журнал инцидентов: бот замолчал")
        await broadcast(ctx.bot, text, silent=silent)


async def error_digest_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Раз в сутки: самые частые ошибки в логах ботов (контейнеры и службы всех серверов) за прошедшие сутки."""
    now = time.time()
    labels = {"": host()} | {s["name"]: remote.label(s["name"]) for s in remote.servers(CFG)}
    dig = errdigest.take(STATE, now)
    text = errdigest.text(dig, labels, now, lambda ts: checks.fmt_local(CFG, ts))
    await asyncio.to_thread(STATE.save)
    if text:
        await broadcast(ctx.bot, text, silent=checks.in_quiet_hours(CFG, now), kind="report")


async def summary_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    text = await asyncio.to_thread(checks.summary_text, CFG, STATE, None, HIST)
    await broadcast(ctx.bot, text, status_kb(), kind="report")


def reschedule(app: Application) -> None:
    jq = app.job_queue
    for name in ("monitor", "watchdog", "summary", "backup", "verify", "weekly", "report", "report_daily", "monthly", "billing", "status_feeds",
                 "images", "stock", "hetzner", "autoupd", "silence", "statusfiles", "error_digest"):
        for job in jq.get_jobs_by_name(name):
            job.schedule_removal()
    interval = int(CFG.get("check_interval_sec", 60))
    jq.run_repeating(monitor_job, interval=interval, first=10, name="monitor")
    jq.run_repeating(watchdog_job, interval=30, first=5, name="watchdog")  # сторож systemd
    jq.run_repeating(report_job, interval=report.SNAP_EVERY, first=300, name="report")  # снимки для отчёта
    bc = billing.configured(CFG)
    if (bc["ovh"] or bc["manual"]) and CFG.get("billing_remind_days"):  # напоминание о списании OVH и ручных записей
        jq.run_daily(billing_remind_job, time=dt.time(10, 0, tzinfo=checks.tz(CFG)), name="billing")
    if CFG.get("image_alerts", True):  # новые версии образов Docker на всех серверах
        jq.run_daily(images_job, time=dt.time(10, 30, tzinfo=checks.tz(CFG)), name="images")
    if statusfeed.feeds(CFG):  # новости со страниц статуса хостингов
        every = max(5, int(CFG.get("status_feed_interval_min", 15))) * 60
        jq.run_repeating(status_feed_job, interval=every, first=60, name="status_feeds")
    if hzwatch.enabled(CFG):  # сервер Hetzner выключен, трафик тарифа на исходе
        jq.run_repeating(hetzner_job, interval=hzwatch.interval_min(CFG) * 60, first=120, name="hetzner")
    if autoupd.enabled(CFG):  # автообновления Ubuntu на всех серверах
        jq.run_repeating(autoupd_job, interval=3600, first=600, name="autoupd")
    if statusfiles.enabled(CFG):  # итог чужих скриптов копий (BankInfo)
        jq.run_repeating(statusfiles_job, interval=3600, first=660, name="statusfiles")
    if silence.entries(CFG):  # «бот замолчал»
        jq.run_repeating(silence_job, interval=silence.check_min(CFG) * 60, first=300, name="silence")
    if stock.watch_list(CFG):  # наличие тарифов у хостингов
        jq.run_repeating(stock_job, interval=stock.interval_min(CFG) * 60, first=90, name="stock")
    if CFG.get("daily_summary"):
        h, m = map(int, CFG["daily_summary"].split(":"))
        jq.run_daily(summary_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), name="summary")
    if CFG.get("backup_time"):
        h, m = map(int, CFG["backup_time"].split(":"))
        jq.run_daily(backup_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), name="backup")
    if CFG.get("error_digest"):  # сводка ошибок ботов за сутки
        h, m = map(int, CFG["error_digest"].split(":"))
        jq.run_daily(error_digest_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), name="error_digest")
    if CFG.get("daily_report"):
        h, m = map(int, CFG["daily_report"].split(":"))
        jq.run_daily(report_daily_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), name="report_daily")
    if CFG.get("weekly_report"):  # понедельник (в PTB 1 = понедельник)
        h, m = map(int, CFG["weekly_report"].split(":"))
        jq.run_daily(weekly_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), days=(1,), name="weekly")
    if CFG.get("monthly_report"):  # проверяется каждый день, отчёт уходит только 1-го числа
        h, m = map(int, CFG["monthly_report"].split(":"))
        jq.run_daily(monthly_report_job, time=dt.time(h, m, tzinfo=checks.tz(CFG)), name="monthly")
    if CFG.get("verify_backups", True):  # воскресенье (в PTB 0 = воскресенье), после ночных бэкапов
        jq.run_daily(verify_job, time=dt.time(4, 30, tzinfo=checks.tz(CFG)), days=(0,), name="verify")
    log.info("Проверка каждые %s с, сводка: %s", interval, CFG.get("daily_summary") or "выкл")

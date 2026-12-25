"""Telegram-бот мониторинга сервера.

Запуск:  python bot.py [путь_к_config.yaml]
Управление командами (/status, /procs, ...) или кнопками.

Здесь только запуск: регистрация обработчиков, on_startup, build_app(). Остальное по модулям:
  tgcore.py        — настройки, состояние, история, отправка сообщений, доступ
  views.py         — клавиатуры и тексты: карточка, серверы, алерты, процессы, службы, графики, логи
  settings_menu.py — меню «Настройки» и список команд бота
  remote_menu.py   — другие серверы: карточка, процессы, службы, логи, обновления, действия
  report_menu.py   — отчёт о состоянии, «💰 Оплата», «📣 Хостинги»
  commands.py      — команды /status, /procs, /logs, /probe, /mute, /maint …
  buttons.py       — inline-кнопки (on_button), действия с подтверждением, бан, /net
  jobs.py          — фоновые задачи и их расписание (reschedule)
Имена из модулей доступны и как bot.ИМЯ (тесты и старые ссылки).
"""
from __future__ import annotations

import html

from telegram import InlineKeyboardButton as Btn, Update  # noqa: F401 — Btn для bot.Btn в тестах
from telegram.error import BadRequest, NetworkError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import checks
import backups, history, remote, report, statusfeed  # noqa: F401 — для bot.history и т.п. в тестах
import api, buttons, events, push, tgcore, commands, jobs, report_menu, settings_menu, stock_menu, views  # noqa: F401 — для mock.patch.object(bot.jobs, …)
from i18n import _
from tgcore import (  # noqa: F401
    ACT, BILL, CFG, CONFIG_PATH, HIST, INC, REP, S, STATE, STOCK, allowed, back, broadcast, edit, host, kb, local_dt,
    log, onoff, rows_of, send, short_id)
from views import (  # noqa: F401
    B_ALERTS, B_BILLING, B_NEWS, B_PROCS, B_REPORT, B_SERVERS, B_SERVICES, B_SETTINGS, B_STATUS, B_STOCK, act_btn,
    action_services, actions_entry, actions_log_text, actions_menu, actions_on, active_key, alert_kb, alerts_kb,
    alerts_text, all_servers_btn, banned_ips, chart_kb, confirm_kb, group_kb, group_text, is_service_log,
    last_row, log_names, logs_btn, logs_kb, main_kb, make_chart, procs_kb, rbtn, rchart_kb, send_chart,
    server_line, servers_view, services_kb, settings_text, split_server, status_kb, traffic_line)
from settings_menu import (  # noqa: F401
    BACKUP_TIMES, COMMANDS, LANG_ALIASES, LANG_BTN, LATEST, OFFSITE_OPTS, PROBES_HELP, QUIET_OPTS,
    SERVER_NAME_MAX, add_view, backup_kb, backup_view, check_updates, cmd_lang, cmd_name, docker_view,
    interval_view, lang_view, name_view, pkg_view, probe_id, probes_view, quiet_view, register_commands,
    remind_view, report_apt, report_sched_btn, report_update, run_probes_now, security_view, send_backups,
    send_file, set_language, settings_kb, smart_view, summary_view, thresholds_view, toggle_btn, update_repo,
    update_view, verify_line, watch_view)
from remote_menu import (  # noqa: F401
    handle_remote, rask, rback, rbanned_view, rcard_kb, rlogs_btns, rlogs_command, rmenu, rprocs_kb, rsvcs_kb,
    rupd_kb, rupd_view, send_rlogs)
from report_menu import (  # noqa: F401
    REPORT_ARGS, REPORT_TIMES, WAIT_TIME, WAIT_TIME_SEC, billing_kb, billing_remind_job, billing_text,
    calendar_view, cmd_backup, cmd_billing, cmd_news, cmd_report, cmd_settings, handle_billing, handle_report,
    is_off, news_kb, news_text, oldest_report_day, parse_hm, quiet_at, report_daily_job, report_job, report_kb,
    report_live, report_sched_view, send_report, set_report_time, take_time_input, today_local)
from stock_menu import cmd_stock, handle_stock, stock_kb, stock_view  # noqa: F401
from commands import (  # noqa: F401
    MAX_MUTE_SEC, cmd_actions, cmd_alerts, cmd_chart, cmd_incidents, cmd_logs, cmd_maint, cmd_mem, cmd_mute,
    cmd_probe, cmd_procs, cmd_servers, cmd_services, cmd_speed, cmd_clean, cmd_start, cmd_status, cmd_unmute, cmd_updates, inc_kb,
    maint_end_text, parse_duration, send_procs, set_maint, set_mute, status_text)
from jobs import (  # noqa: F401
    autoban_line, autoban_step, backup_job, ban_log, monitor_job, reschedule, run_autoban, run_verify,
    send_weekly, status_feed_job, stock_job, summary_job, verify_job, weekly_extra, weekly_job)
from buttons import (  # noqa: F401


    TEXT_BUTTONS, ask_ban, cmd_ban, cmd_net, handle_act, handle_confirm, handle_pkg, net_kb, on_button, on_text)


async def on_startup(app: Application) -> None:
    await register_commands(app.bot)
    tgcore.PUSH = push.notify  # копия рассылок push-ом в приложение; без секции push: в config.yaml — ничего
    tgcore.EVENTS = events.notify  # и в ленту для приложения на ПК (GET /api/v1/events)
    await api.start(app)  # API для приложения на телефоне; без секции api: в config.yaml не запускается
    reboot_msg = checks.check_reboot(STATE)
    parts = []
    if CFG.get("notify_on_start", True):
        parts.append(_('▶️ Мониторинг запущен на {escape}', escape=html.escape(host())))
    if reboot_msg:
        parts.append(reboot_msg)
    if S.load_error:
        if S.load_restored:
            parts.append(_('⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки '
                           'восстановлены из settings.json.bak, последнее изменение из Telegram могло потеряться.',
                           err=S.load_error))
        else:
            parts.append(_('⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки из '
                           'Telegram сброшены к config.yaml.', err=S.load_error))
    if STATE.load_error:
        parts.append(_('⚠️ {load_error}. Состояние начато заново: алерты, известные IP и сроки автобанов сброшены. '
                       'Заблокированные IP видны в «Безопасность → Заблокированные IP».',
                       load_error=STATE.load_error))
    if parts:
        # Перезагрузка сервера и повреждённые файлы — тревога и в приложении, обычный запуск — только в чат
        important = bool(reboot_msg or S.load_error or STATE.load_error)
        await tgcore.broadcast(app.bot, "\n".join(parts), main_kb(), apps=important)


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Необработанные ошибки PTB. Сбой связи с Telegram (Bad Gateway, таймаут) — одной строкой: библиотека сама
    повторит запрос, а полный traceback только засоряет журнал. Остальное — с traceback, как раньше."""
    err = ctx.error
    if isinstance(err, NetworkError) and not isinstance(err, BadRequest):
        log.warning("Сбой связи с Telegram: %s", err)
        return
    log.error("Необработанная ошибка", exc_info=err)


def build_app() -> Application:
    # concurrent_updates: долгое действие (очистка места, проверка копий) не задерживает ответы на другие кнопки
    app = Application.builder().token(CFG["token"]).post_init(on_startup).post_shutdown(api.stop).concurrent_updates(8).build()
    for name, fn in [("start", cmd_start), ("help", cmd_start), ("menu", cmd_start), ("status", cmd_status),
                     ("procs", cmd_procs), ("mem", cmd_mem), ("services", cmd_services), ("servers", cmd_servers),
                     ("alerts", cmd_alerts), ("settings", cmd_settings), ("mute", cmd_mute), ("logs", cmd_logs), ("chart", cmd_chart), ("actions", cmd_actions),
                     ("probe", cmd_probe), ("backup", cmd_backup), ("updates", cmd_updates), ("incidents", cmd_incidents), ("report", cmd_report), ("billing", cmd_billing), ("stock", cmd_stock), ("hosting", cmd_news), ("net", cmd_net), ("speed", cmd_speed), ("clean", cmd_clean), ("ban", cmd_ban),
                     ("unmute", cmd_unmute), ("maint", cmd_maint), ("lang", cmd_lang), ("name", cmd_name), ("app", api.cmd_app)]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    reschedule(app)
    return app


def main() -> None:
    build_app().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

"""Общее для частей бота: настройки, состояние, история, отправка сообщений, проверка доступа."""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import sys
import time
from pathlib import Path

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update)
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, TimedOut

import actions
import billing
import checks
import history
import incidents
import remote
import report
import stock
from settings import Settings
from i18n import _


logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)  # иначе две строки в журнал на каждую проверку
log = logging.getLogger("monitor_bot")

CONFIG_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("config.yaml")
S = Settings(CONFIG_PATH)
CFG = S.cfg  # общий словарь, обновляется на месте при изменении настроек
STATE = checks.AlertState.load(S.dir / "state.json")
HIST = history.History(S.dir / "metrics.db")
ACT = actions.Actions(S.dir / "actions.log")
INC = incidents.Incidents(S.dir / "metrics.db")
REP = report.Store(S.dir / "metrics.db")  # снимки состояния и дневные итоги для отчёта за прошлые даты
BILL = billing.Billing()  # «💰 Оплата»: Hetzner Cloud API и OVH API (только чтение) + ручные записи billing.manual
STOCK = stock.Stock()  # «📦 Наличие тарифов»: Hetzner Cloud API и публичный API заказа OVH
remote.setup(CFG, S.dir)  # действия и история других серверов


def host() -> str:
    """Имя сервера в сообщениях: из «Настройки → Имя сервера» или config.yaml, иначе hostname."""
    return checks.host_name(CFG)


def kb(*rows) -> InlineKeyboardMarkup:
    """Ряды кнопок; None (кнопка не поместилась в 64 байта callback_data) и пустые ряды пропускаются."""
    rows = [[b for b in r if b] for r in rows if r]
    return InlineKeyboardMarkup([r for r in rows if r])


def short_id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def onoff(v: bool) -> str:
    return "✅" if v else "▫️"


def back() -> Btn:
    return Btn(_('⬅️ Назад'), callback_data="set")


def local_dt(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, checks.tz(CFG)).strftime("%d.%m %H:%M")


# ---------- Доступ и отправка ----------

def allowed(update: Update) -> bool:
    """Личный чат из allowed_chats. В группе (если её chat_id добавлен в allowed_chats) команды принимаются
    только от людей из allowed_users или чьи личные chat_id есть в allowed_chats: иначе сервером управлял бы
    любой участник группы."""
    chat = update.effective_chat
    if not chat or chat.id not in CFG["allowed_chats"]:
        return False
    if chat.type == "private":
        return True
    user = update.effective_user
    trusted = set(CFG["allowed_chats"]) | {int(x) for x in (CFG.get("allowed_users") or [])}
    return bool(user) and user.id in trusted


async def send(update: Update, text: str, markup=None) -> None:
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def edit(update: Update, text: str, markup=None) -> None:
    try:
        await update.callback_query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


def rows_of(btns: list, n: int) -> list[list]:
    btns = [b for b in btns if b]
    return [btns[i:i + n] for i in range(0, len(btns), n)]


# ---------- Фоновые задачи ----------

OUTBOX_MAX = 50          # сколько неотправленных сообщений держим
OUTBOX_MAX_AGE = 86400   # и сколько: старше суток уже не досылаем


def _queue(chat_id: int, text: str, markup, silent: bool, now: float) -> None:
    """Сообщение не ушло из-за сбоя связи с Telegram — дошлём, когда связь вернётся (flush_outbox)."""
    item = {"chat": chat_id, "text": text, "ts": now, "silent": bool(silent)}
    if isinstance(markup, InlineKeyboardMarkup):
        item["markup"] = markup.to_dict()
    STATE.outbox = (list(STATE.outbox) + [item])[-OUTBOX_MAX:]
    try:
        STATE.save()
    except Exception:
        log.exception("Не удалось сохранить очередь сообщений")


PUSH = None  # push.notify, если включены push-уведомления в приложение (ставит bot.py)
EVENTS = None  # events.notify: лента для приложения на ПК (ставит bot.py)


async def broadcast(bot, text: str, markup=None, silent: bool = False, kind: str = "alert",
                    key: str | None = None) -> None:
    """Сообщение во все разрешённые чаты и push. kind — вид для приложения (push.CATS): тревоги — alert, ok,
    security, backup; не тревоги — info, update, report, news, action (в режиме «только тревоги» push не придёт).
    key — ключ алерта: в приложении «✅ Восстановлено» заменяет уведомление о той же проблеме."""
    if PUSH is not None:
        try:
            PUSH(text, silent, kind, key=key, markup=markup)
        except Exception:
            log.exception("Push: не удалось поставить в очередь")
    if EVENTS is not None:
        try:
            EVENTS(text, silent, kind, key=key, markup=markup)
        except Exception:
            log.exception("Лента для ПК: не удалось поставить в очередь")
    for chat_id in CFG["allowed_chats"]:
        try:
            await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup,
                                   disable_notification=silent)
        except (NetworkError, TimedOut) as e:
            if isinstance(e, BadRequest):  # BadRequest — подкласс NetworkError, но связь тут ни при чём
                log.exception("Не удалось отправить сообщение в %s", chat_id)
                continue
            STATE.net_fail_at = time.time()  # ошибки в логах контейнеров рядом по времени — тот же сбой связи
            log.warning("Нет связи с Telegram, сообщение в %s дошлю позже: %s", chat_id, e)
            _queue(chat_id, text, markup, silent, time.time())
        except Exception:
            log.exception("Не удалось отправить сообщение в %s", chat_id)


async def flush_outbox(bot, now: float | None = None) -> int:
    """Дослать сообщения, которые не ушли из-за сбоя связи. Снова нет связи — остальные ждут следующей
    проверки. Возвращает, сколько отправлено."""
    if not STATE.outbox:
        return 0
    now = now or time.time()
    left = [m for m in STATE.outbox if isinstance(m, dict) and now - float(m.get("ts") or 0) < OUTBOX_MAX_AGE]
    sent = 0
    while left:
        m = left[0]
        mins = max(1, round((now - float(m["ts"])) / 60))
        head = _('⏳ Задержано на {n} мин: не было связи с Telegram', n=mins)
        markup = InlineKeyboardMarkup.de_json(m["markup"], bot) if m.get("markup") else None
        try:
            await bot.send_message(m["chat"], head + "\n" + m["text"], parse_mode=ParseMode.HTML,
                                   reply_markup=markup, disable_notification=bool(m.get("silent")))
            sent += 1
        except (NetworkError, TimedOut) as e:
            if not isinstance(e, BadRequest):
                break  # связи всё ещё нет — попробуем в следующий раз
            log.exception("Отложенное сообщение в %s не принято", m.get("chat"))
        except Exception:
            log.exception("Не удалось дослать сообщение в %s", m.get("chat"))
        left.pop(0)
    if left != STATE.outbox:
        STATE.outbox = left
        STATE.save()
    if sent:
        log.info("Дослано отложенных сообщений: %s", sent)
    return sent

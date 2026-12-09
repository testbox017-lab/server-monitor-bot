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

async def broadcast(bot, text: str, markup=None, silent: bool = False) -> None:
    for chat_id in CFG["allowed_chats"]:
        try:
            await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup,
                                   disable_notification=silent)
        except (NetworkError, TimedOut):
            STATE.net_fail_at = time.time()  # ошибки в логах контейнеров рядом по времени — тот же сбой связи
            log.exception("Нет связи с Telegram, сообщение в %s не отправлено", chat_id)
        except Exception:
            log.exception("Не удалось отправить сообщение в %s", chat_id)

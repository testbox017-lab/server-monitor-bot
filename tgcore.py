"""Общее для частей бота: настройки, состояние, история, отправка сообщений, проверка доступа."""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import logging
import re
import sys
import time
from pathlib import Path

from telegram import (InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update)
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, RetryAfter

import actions
import billing
import checks
import history
import incidents
import remote
import report
import security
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


def _after_action(p: actions.Pending) -> None:
    """Ручной бан и разбан главнее автобана: снятый адрес бот больше не числит в автобане, а забаненный руками
    остаётся навсегда, даже если автобан успел раньше."""
    if p.kind == "unban":
        security.forgive(STATE, p.arg, time.time())
    elif p.kind == "ban":
        STATE.autobans.pop(p.arg, None)
    else:
        return
    STATE.save()


ACT.after = _after_action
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


async def answer(q, text: str | None = None, **kw) -> None:
    """Ответить на нажатие. Опоздавший ответ Telegram не принимает — это не ошибка действия."""
    try:
        await q.answer(text, **kw)
    except BadRequest as e:
        log.info("Ответ на кнопку опоздал: %s", e)


def rows_of(btns: list, n: int) -> list[list]:
    btns = [b for b in btns if b]
    return [btns[i:i + n] for i in range(0, len(btns), n)]


# ---------- Фоновые задачи ----------

OUTBOX_MAX = 50          # сколько неотправленных сообщений держим
OUTBOX_MAX_AGE = 86400   # и сколько: старше суток уже не досылаем
TEXT_MAX = 3900          # предел Telegram — 4096; запас на пометку «⏳ Задержано…»
TAG_RE = re.compile(r"<(/?)([a-zA-Z][\w-]*)[^<>]*>")
FLOOD: dict[int, float] = {}   # чат → до какого времени Telegram просил не писать (RetryAfter)


def _size(text: str) -> int:
    """Длина так, как её считает Telegram: в единицах UTF-16 (значок вроде 🚨 — две)."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _open_tags(text: str, tags: list[str]) -> list[str]:
    """Какие теги остались открытыми после text, если до него были открыты tags."""
    out = list(tags)
    for m in TAG_RE.finditer(text):
        if not m.group(1):
            out.append(m.group(0))
        elif out:
            out.pop()
    return out


def _closing(tags: list[str]) -> str:
    return "".join(f"</{TAG_RE.match(t).group(2)}>" for t in reversed(tags))


def split_html(text: str, limit: int = TEXT_MAX) -> list[str]:
    """Длинное сообщение — на части по строкам. Теги, открытые на границе (<pre>, <b>), закрываются и открываются
    снова. Строка, которая и одна не помещается, идёт без разметки и режется по длине."""
    if _size(text) <= limit:
        return [text]
    parts, cur, tags = [], "", []
    for line in text.split("\n"):
        pieces = [line]
        if _size(line) > limit - 200:
            plain, step = html.unescape(TAG_RE.sub("", line)), limit // 8   # < → &lt;, & → &amp;: до 5 знаков
            pieces = [html.escape(plain[i:i + step], quote=False) for i in range(0, len(plain), step)]
        for piece in pieces:
            new = f"{cur}\n{piece}" if cur else piece
            after = _open_tags(piece, tags)
            if cur and _size(new + _closing(after)) > limit:
                parts.append(cur + _closing(tags))
                new = "".join(tags) + piece
            cur, tags = new, after
    parts.append(cur + _closing(tags))
    return [p for p in parts if TAG_RE.sub("", p).strip()]


def _save_state() -> None:
    try:
        STATE.save()
    except Exception:
        log.exception("Не удалось сохранить очередь сообщений")


def _queue(chat_id: int, text: str, markup, silent: bool, now: float, flood: bool = False) -> None:
    """Сообщение не ушло (сбой связи или Telegram просит подождать) — дошлём позже (flush_outbox)."""
    item = {"chat": chat_id, "text": text, "ts": now, "silent": bool(silent)}
    if flood:
        item["flood"] = True
    if isinstance(markup, InlineKeyboardMarkup):
        item["markup"] = markup.to_dict()
    STATE.outbox = (list(STATE.outbox) + [item])[-OUTBOX_MAX:]
    _save_state()


def _flood(chat_id: int, e: RetryAfter) -> None:
    """Telegram ограничил частоту: до указанного срока в этот чат не пишем, иначе срок продлевается."""
    wait = e.retry_after
    wait = wait.total_seconds() if isinstance(wait, dt.timedelta) else float(wait)
    FLOOD[chat_id] = time.time() + wait + 1
    log.warning("Telegram просит подождать %s с, сообщения в %s дошлю позже", int(wait), chat_id)


PUSH = None  # push.notify, если включены push-уведомления в приложение (ставит bot.py)
EVENTS = None  # events.notify: лента для приложения на ПК (ставит bot.py)


async def deliver(bot, chat_id: int, text: str, markup=None, silent: bool = False) -> bool:
    """Сообщение в один чат: длинное делится на части (кнопки — под последней), а не ушедшее из-за сбоя связи
    или ограничения частоты встаёт в очередь. True — ушло целиком. Push и лента — только у broadcast."""
    parts, ok = split_html(text), True
    for i, part in enumerate(parts):
        mk = markup if i == len(parts) - 1 else None
        flood = True
        try:
            if FLOOD.get(chat_id, 0) <= time.time():
                await bot.send_message(chat_id, part, parse_mode=ParseMode.HTML, reply_markup=mk,
                                       disable_notification=silent)
                continue
        except RetryAfter as e:
            _flood(chat_id, e)
        except NetworkError as e:
            if isinstance(e, BadRequest):  # BadRequest — подкласс NetworkError, но связь тут ни при чём
                log.exception("Не удалось отправить сообщение в %s", chat_id)
                ok = False
                continue
            flood = False
            STATE.net_fail_at = time.time()  # ошибки в логах контейнеров рядом по времени — тот же сбой связи
            log.warning("Нет связи с Telegram, сообщение в %s дошлю позже: %s", chat_id, e)
        except Exception:
            log.exception("Не удалось отправить сообщение в %s", chat_id)
            ok = False
            continue
        for j, rest in enumerate(parts[i:], i):   # и всё, что после неё: порядок частей сохраняется
            _queue(chat_id, rest, markup if j == len(parts) - 1 else None, silent, time.time(), flood)
        return False
    return ok


async def broadcast(bot, text: str, markup=None, silent: bool = False, kind: str = "alert",
                    key: str | None = None, apps: bool = True) -> None:
    """Сообщение во все разрешённые чаты и push (apps=False — только в чаты). kind — вид для приложения (push.CATS): тревоги — alert, ok,
    security, backup; не тревоги — info, update, report, news, action (в режиме «только тревоги» push не придёт).
    key — ключ алерта: в приложении «✅ Восстановлено» заменяет уведомление о той же проблеме."""
    if apps:
        to_apps(text, markup, silent, kind, key)
    for chat_id in CFG["allowed_chats"]:
        await deliver(bot, chat_id, text, markup, silent)


def to_apps(text: str, markup=None, silent: bool = False, kind: str = "alert", key: str | None = None) -> None:
    """Только в приложения: push на телефон и лента для ПК."""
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


async def flush_outbox(bot, now: float | None = None) -> int:
    """Дослать сообщения, которые не ушли из-за сбоя связи. Снова нет связи — остальные ждут следующей
    проверки. Возвращает, сколько отправлено. Из очереди убираем по одному обработанному: пока идёт отправка,
    другие задачи могли добавить в неё новые сообщения."""
    if not STATE.outbox:
        return 0
    now = now or time.time()

    def drop(item) -> None:
        STATE.outbox = [x for x in STATE.outbox if x is not item]

    before, sent = len(STATE.outbox), 0
    wait: set = set()   # чаты, куда сейчас нельзя: остальным это не мешает
    for m in list(STATE.outbox):
        if not isinstance(m, dict) or now - float(m.get("ts") or 0) >= OUTBOX_MAX_AGE:
            drop(m)
            continue
        chat = m.get("chat")
        if chat in wait or FLOOD.get(chat, 0) > time.time():
            continue
        mins = max(1, round((now - float(m["ts"])) / 60))
        head = (_('⏳ Задержано на {n} мин: Telegram ограничил частоту сообщений', n=mins) if m.get("flood")
                else _('⏳ Задержано на {n} мин: не было связи с Telegram', n=mins))
        markup = InlineKeyboardMarkup.de_json(m["markup"], bot) if m.get("markup") else None
        try:
            await bot.send_message(chat, head + "\n" + m["text"], parse_mode=ParseMode.HTML,
                                   reply_markup=markup, disable_notification=bool(m.get("silent")))
            sent += 1
        except RetryAfter as e:
            _flood(chat, e)
            wait.add(chat)
            continue
        except NetworkError as e:
            if not isinstance(e, BadRequest):
                break  # связи всё ещё нет — попробуем в следующий раз
            log.exception("Отложенное сообщение в %s не принято", chat)
        except Exception:
            log.exception("Не удалось дослать сообщение в %s", chat)
        drop(m)
    if sent or len(STATE.outbox) != before:
        _save_state()
    if sent:
        log.info("Дослано отложенных сообщений: %s", sent)
    return sent

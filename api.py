"""API для приложения на телефоне: только чтение, JSON по HTTP внутри приватной сети (Tailscale).

Включается секцией api: в config.yaml (без неё сервер не запускается):
    api:
      listen: 100.101.102.103   # адрес, на котором слушать: Tailscale-адрес сервера (tailscale ip -4)
      port: 8787
      url: http://100.101.102.103:8787   # как к нему обращается телефон (по умолчанию http://listen:port)

Доступ — по токену устройства: /app add Телефон в Telegram выдаёт QR-код с адресом и токеном, в settings.json
хранится только SHA-256 токена (api_devices). /app — список, /app revoke Телефон — отозвать.

Запросы (заголовок Authorization: Bearer ТОКЕН):
  GET /api/v1/ping                      версия бота и имя сервера
  GET /api/v1/servers                   сводка «🖥 Серверы»: CPU/RAM/диск, алерты, трафик
  GET /api/v1/servers/ID                карточка сервера (HTML как в Telegram); ID — local или имя другого сервера
  GET /api/v1/servers/ID/chart?period=24h   PNG-график (1h, 24h, 7d)
  GET /api/v1/alerts                    активные алерты, /mute, обслуживание, тихие часы
  GET /api/v1/incidents?n=30            журнал инцидентов
  GET /api/v1/report?period=d           отчёт (d, w, m, pm) — список HTML-сообщений

HTTP разбирается вручную (asyncio, без новых зависимостей): только GET, заголовки до 16 КБ, 10 с на запрос,
соединение закрывается после ответа. 10 неверных токенов с одного IP за 10 мин — IP получает 429 на 10 мин."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import io
import json
import re
import secrets
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import checks
import history
import remote
import report
import updater
from i18n import _
from tgcore import CFG, HIST, INC, REP, S, STATE, allowed, broadcast, host, log, send
from views import last_row, make_chart, traffic_numbers

API_VERSION = 1
LOCAL = "local"                 # ID своего сервера в адресах API
DEFAULT_PORT = 8787
HEAD_LIMIT = 16384              # заголовки запроса, байт
READ_TIMEOUT = 10               # секунд на весь заголовок запроса
FAIL_WINDOW = 600               # неверные токены считаем за 10 мин
FAIL_LIMIT = 10                 # после стольких — бан IP
FAIL_BAN = 600                  # на 10 мин
RETRY_SEC = 60                  # не удалось занять адрес — повтор через минуту
QR_TTL = 300                    # сообщение с QR-кодом удаляется через 5 мин
DEVICE_RE = re.compile(r"^[\w.\- ]{1,32}$")
REPORT_KINDS = ("d", "w", "m", "pm")
SERVER: asyncio.base_events.Server | None = None
FAILS: dict[str, list[float]] = {}   # IP → время неверных попыток
BANNED: dict[str, float] = {}        # IP → до какого времени 429
SEEN: dict[str, str] = {}            # устройство → IP последнего запроса (в памяти)
APP = None                           # telegram Application — чтобы написать о новом IP устройства


# ---------- настройки и токены ----------

def conf() -> dict | None:
    """Секция api из config.yaml или None, если API выключено."""
    c = CFG.get("api")
    return c if isinstance(c, dict) and c.get("listen") else None


def base_url(c: dict) -> str:
    url = str(c.get("url") or "").strip().rstrip("/")
    if url:
        return url
    listen = str(c["listen"])
    if ":" in listen:  # IPv6
        listen = f"[{listen}]"
    return f"http://{listen}:{int(c.get('port') or DEFAULT_PORT)}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def devices() -> list[dict]:
    return [d for d in (CFG.get("api_devices") or []) if isinstance(d, dict) and d.get("hash") and d.get("name")]


def find_device(name: str) -> dict | None:
    low = name.strip().lower()
    return next((d for d in devices() if d["name"].lower() == low), None)


def add_device(name: str, now: float | None = None) -> str:
    """Новое устройство (старое с тем же именем заменяется). Возвращает токен — он больше нигде не хранится."""
    token = "mb_" + secrets.token_urlsafe(32)
    rest = [d for d in devices() if d["name"].lower() != name.lower()]
    S.set("api_devices", rest + [{"name": name, "hash": token_hash(token), "scope": "read",
                                  "created": int(now or time.time())}])
    return token


def revoke_device(name: str) -> bool:
    rest = [d for d in devices() if d["name"].lower() != name.strip().lower()]
    if len(rest) == len(devices()):
        return False
    S.set("api_devices", rest)
    SEEN.pop(name, None)
    return True


def check_token(token: str) -> dict | None:
    if not token:
        return None
    h = token_hash(token)
    found = None
    for d in devices():  # без досрочного выхода: время ответа не выдаёт, какой по счёту токен совпал
        if hmac.compare_digest(h, str(d["hash"])):
            found = d
    return found


def banned(ip: str, now: float) -> bool:
    until = BANNED.get(ip)
    if until and until > now:
        return True
    BANNED.pop(ip, None)
    return False


def note_fail(ip: str, now: float) -> None:
    fails = [t for t in FAILS.get(ip, []) if now - t < FAIL_WINDOW] + [now]
    FAILS[ip] = fails
    if len(fails) >= FAIL_LIMIT:
        BANNED[ip] = now + FAIL_BAN
        FAILS.pop(ip, None)
        log.warning("API: %s неверных токенов с %s, блокирую на %s с", FAIL_LIMIT, ip, FAIL_BAN)
    if len(FAILS) > 1000:  # память не растёт от перебора с разных адресов
        for k in list(FAILS)[:500]:
            FAILS.pop(k, None)


# ---------- данные ----------

def server_ids() -> list[str]:
    return [LOCAL] + [s["name"] for s in remote.servers(CFG)]


def _entry(sid: str, title: str, hist, alerts: int, error: str | None, now: float) -> dict:
    row = last_row(hist, now)
    t = traffic_numbers(hist, now)
    return {"id": sid, "title": title, "local": sid == LOCAL,
            "ts": row[0] if row else None,
            "cpu": row[1] if row else None, "ram": row[2] if row else None, "disk": row[3] if row else None,
            "alerts": alerts, "no_link": bool(error), "error": error,
            "traffic": dict(zip(("day_rx", "day_tx", "month_rx", "month_tx"), t)) if t else None}


def servers_data(now: float | None = None) -> dict:
    """Сводка «🖥 Серверы». Блокирующая: читает историю из SQLite."""
    now = now or time.time()
    out = [_entry(LOCAL, host(), HIST, sum(1 for k in STATE.active if not remote.is_remote(k)), None, now)]
    for srv in remote.servers(CFG):
        name = srv["name"]
        n = sum(1 for k in STATE.active if remote.split_key(k)[0] == name)
        out.append(_entry(name, remote.label(name), remote.history(name, S.dir), n, remote.ERRORS.get(name), now))
    return {"servers": out, "ts": now}


def card_data(sid: str) -> dict:
    """Карточка сервера — тот же HTML, что в Telegram. Блокирующая (свой сервер опрашивается)."""
    if sid == LOCAL:
        from commands import status_text
        return {"id": LOCAL, "title": host(), "html": status_text()}
    return {"id": sid, "title": remote.label(sid), "html": remote.server_text(remote.server(sid, CFG), CFG, None, STATE)}


def alerts_data(now: float | None = None) -> dict:
    now = now or time.time()
    items = []
    for k in STATE.active:
        srv, _key = remote.split_key(k)
        snooze = STATE.snoozed.get(k, 0)
        items.append({"key": k, "server": srv or LOCAL, "text": STATE.problems.get(k, checks.key_label(k)),
                      "since": STATE.since.get(k), "acked": k in STATE.acked,
                      "snoozed_until": snooze if snooze > now else None})
    return {"alerts": items,
            "muted_until": STATE.mute_until if STATE.muted(now) else None,
            "maint_until": STATE.maint_until if STATE.in_maintenance(now) else None,
            "quiet_hours": checks.in_quiet_hours(CFG, now), "ts": now}


def incidents_data(n: int) -> dict:
    rows = INC.recent(n)
    return {"incidents": [{"key": k, "server": (remote.split_key(k)[0] if k else None) or LOCAL, "text": t,
                           "start": s, "end": e} for k, t, s, e in rows]}


def report_data(kind: str) -> dict:
    from report_menu import report_live
    return {"period": kind, "html": report.build(CFG, STATE, INC, HIST, REP, kind, None, None, S.dir, report_live)}


# ---------- HTTP ----------

def _json(status: int, data: dict) -> tuple[int, str, bytes]:
    return status, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode()


def _err(status: int, msg: str) -> tuple[int, str, bytes]:
    return _json(status, {"error": msg})


async def route(method: str, target: str, headers: dict[str, str], ip: str,
                now: float | None = None) -> tuple[int, str, bytes]:
    """Ответ на запрос: (код, Content-Type, тело). Отдельно от сокета — для тестов."""
    now = now or time.time()
    if banned(ip, now):
        return _err(429, "too many attempts")
    if method != "GET":
        return _err(405, "only GET")
    parts = urlsplit(target)
    path = [unquote(p) for p in parts.path.split("/") if p]
    query = {k: v[-1] for k, v in parse_qs(parts.query).items()}
    if path[:2] != ["api", f"v{API_VERSION}"]:
        return _err(404, "not found")
    auth = headers.get("authorization", "")
    token = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
    dev = check_token(token)
    if not dev:
        note_fail(ip, now)
        return _err(401, "bad token")
    FAILS.pop(ip, None)
    await _seen(dev["name"], ip)
    path = path[2:]
    try:
        if path == ["ping"]:
            return _json(200, {"ok": True, "api": API_VERSION, "server": host(), "device": dev["name"],
                               "version": updater.current().get("sha")})
        if path == ["servers"]:
            return _json(200, await asyncio.to_thread(servers_data, now))
        if len(path) in (2, 3) and path[0] == "servers":
            sid = path[1]
            if sid not in server_ids():
                return _err(404, "no such server")
            if len(path) == 2:
                return _json(200, await asyncio.to_thread(card_data, sid))
            if path[2] != "chart":
                return _err(404, "not found")
            period = query.get("period", "24h")
            if period not in history.PERIODS:
                return _err(400, "period: " + ", ".join(history.PERIODS))
            png, _caption = await make_chart(period, None if sid == LOCAL else sid)
            if png is None:
                return _err(404, "no history yet")
            return 200, "image/png", png
        if path == ["alerts"]:
            return _json(200, alerts_data(now))
        if path == ["incidents"]:
            try:
                n = max(1, min(int(query.get("n", "30")), 200))
            except ValueError:
                return _err(400, "n: number")
            return _json(200, await asyncio.to_thread(incidents_data, n))
        if path == ["report"]:
            kind = query.get("period", "d")
            if kind not in REPORT_KINDS:
                return _err(400, "period: " + ", ".join(REPORT_KINDS))
            return _json(200, await asyncio.to_thread(report_data, kind))
    except Exception:
        log.exception("API: ошибка на %s", parts.path)
        return _err(500, "internal error")
    return _err(404, "not found")


async def _seen(name: str, ip: str) -> None:
    """Устройство пришло с нового IP (или впервые после запуска бота с другого) — пишем в Telegram."""
    if SEEN.get(name) == ip:
        return
    first = name not in SEEN
    SEEN[name] = ip
    dev = find_device(name) or {}
    if first and dev.get("ip") == ip:
        return  # тот же адрес, что и до перезапуска бота
    log.info("API: устройство %s с %s", name, ip)
    if dev and dev.get("ip") != ip:
        S.set("api_devices", [dict(d, ip=ip) if d["name"] == name else d for d in devices()])
    if APP is not None:
        await broadcast(APP.bot, _('📱 Приложение «{name}» подключилось с {ip}', name=html.escape(name),
                                   ip=html.escape(ip)), silent=True)


STATUS_TEXT = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found", 405: "Method Not Allowed",
               429: "Too Many Requests", 500: "Internal Server Error"}


def parse_head(raw: bytes) -> tuple[str, str, dict[str, str]] | None:
    """Строка запроса и заголовки; None — не HTTP."""
    lines = raw.decode("latin-1").split("\r\n")
    m = re.match(r"^([A-Z]{1,10}) (/\S{0,2000}) HTTP/1\.[01]$", lines[0])
    if not m:
        return None
    headers = {}
    for ln in lines[1:]:
        if not ln:
            continue
        k, sep, v = ln.partition(":")
        if not sep:
            return None
        headers[k.strip().lower()] = v.strip()
    return m.group(1), m.group(2), headers


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    ip = str(peer[0]) if peer else "?"
    try:
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), READ_TIMEOUT)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            return
        req = parse_head(raw[:-4])
        if req is None:
            status, ctype, body = _err(400, "bad request")
        else:
            status, ctype, body = await route(*req, ip)
        head = (f"HTTP/1.1 {status} {STATUS_TEXT.get(status, '')}\r\n"
                f"Content-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
                "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n")
        writer.write(head.encode("latin-1") + body)
        await writer.drain()
    except ConnectionError:
        pass
    except Exception:
        log.exception("API: сбой соединения с %s", ip)
    finally:
        writer.close()


async def start(app) -> None:
    """Запуск из on_startup. Без секции api: ничего не делает. Адрес ещё не поднят (tailscaled стартует позже
    бота) — повторяем раз в минуту, пока не получится."""
    global APP
    c = conf()
    if c is None or SERVER is not None:
        return
    APP = app
    if not await _bind(c) and getattr(app, "job_queue", None) is not None:
        app.job_queue.run_repeating(_retry, RETRY_SEC, first=RETRY_SEC, name="api-bind")


async def _retry(ctx) -> None:
    c = conf()
    if c is None or SERVER is not None or await _bind(c):
        ctx.job.schedule_removal()


async def _bind(c: dict) -> bool:
    global SERVER
    listen, port = str(c["listen"]), int(c.get("port") or DEFAULT_PORT)
    if listen in ("0.0.0.0", "::"):
        log.warning("API слушает все адреса (%s): закройте порт %s фаерволом или укажите адрес Tailscale", listen, port)
    try:
        SERVER = await asyncio.start_server(handle, listen, port, limit=HEAD_LIMIT)
    except OSError as e:
        log.error("API пока не запущено: %s:%s — %s (повтор через %s с)", listen, port, e, RETRY_SEC)
        return False
    log.info("API для приложения: %s:%s", listen, port)
    return True


async def stop(app=None) -> None:
    global SERVER
    if SERVER is not None:
        SERVER.close()
        await SERVER.wait_closed()
        SERVER = None


# ---------- /app в Telegram ----------

def connect_uri(url: str, token: str) -> str:
    """Что зашито в QR-код: приложение берёт отсюда адрес и токен."""
    return f"monitorbot://connect?url={quote(url, safe='')}&token={quote(token, safe='')}"


def qr_png(text: str) -> bytes | None:
    try:
        import qrcode
    except ImportError:
        return None
    img = qrcode.make(text, border=2, box_size=8)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def devices_text() -> str:
    c = conf()
    lines = [_('📱 <b>Приложение для телефона</b>')]
    if c is None:
        lines.append(_('API выключено: добавьте в config.yaml секцию api (адрес Tailscale и порт, см. README) '
                       'и перезапустите бота.'))
    else:
        lines.append(_('Адрес API: <code>{url}</code>', url=html.escape(base_url(c))))
    devs = devices()
    if devs:
        lines.append(_('Устройства:'))
        for d in devs:
            ip = SEEN.get(d["name"]) or d.get("ip")
            lines.append(f"• {html.escape(d['name'])}" + (f" · {html.escape(ip)}" if ip else ""))
    else:
        lines.append(_('Устройств пока нет.'))
    lines.append(_('/app add Имя — подключить телефон (QR-код), /app revoke Имя — отозвать доступ.'))
    return "\n".join(lines)


async def _delete_later(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id, msg_id = ctx.job.data
    try:
        await ctx.bot.delete_message(chat_id, msg_id)
    except Exception:
        log.warning("Не удалось удалить сообщение с QR-кодом %s", msg_id)


async def cmd_app(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = list(ctx.args or [])
    sub = args[0].lower() if args else ""
    name = " ".join(args[1:]).strip()
    if sub == "add":
        c = conf()
        if c is None:
            await send(update, devices_text())
            return
        if update.effective_chat.type != "private":
            await send(update, _('Токен выдаю только в личном чате с ботом.'))
            return
        if not DEVICE_RE.match(name or ""):
            await send(update, _('Имя устройства: буквы, цифры, пробел, . _ - (до 32 знаков). Пример: /app add Телефон'))
            return
        token = add_device(name)
        uri = connect_uri(base_url(c), token)
        caption = _('📱 Отсканируйте QR-код в приложении. Или введите вручную:\nадрес <code>{url}</code>\n'
                    'токен <tg-spoiler><code>{token}</code></tg-spoiler>\nСообщение удалится через 5 мин.',
                    url=html.escape(base_url(c)), token=token)
        png = qr_png(uri)
        if png:
            msg = await update.effective_message.reply_photo(png, caption=caption, parse_mode=ParseMode.HTML)
        else:
            msg = await update.effective_message.reply_text(caption, parse_mode=ParseMode.HTML)
        if ctx.job_queue is not None:
            ctx.job_queue.run_once(_delete_later, QR_TTL, data=(msg.chat_id, msg.message_id))
        return
    if sub == "revoke":
        if revoke_device(name):
            await send(update, _('🗑 Доступ устройства «{name}» отозван.', name=html.escape(name)))
        else:
            await send(update, _('Устройства «{name}» нет.', name=html.escape(name)))
        return
    await send(update, devices_text())

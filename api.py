"""API для приложения на телефоне: только чтение, JSON по HTTP внутри приватной сети (Tailscale).

Включается секцией api: в config.yaml (без неё сервер не запускается):
    api:
      listen: 100.101.102.103   # адрес, на котором слушать: Tailscale-адрес сервера (tailscale ip -4)
      port: 8787
      url: http://100.101.102.103:8787   # как к нему обращается телефон (по умолчанию http://listen:port)
      funnel_url: https://сервер.tailnet.ts.net   # публичный адрес Tailscale Funnel для приложения «Монитор · Funnel»
      funnel_actions: false     # через Funnel только смотреть (по умолчанию действия можно, с токеном /app full)

Tailscale Funnel (приложение без Tailscale на телефоне): tailscaled принимает HTTPS из интернета и передаёт запрос
сюда с заголовком Tailscale-Funnel-Request (подделку снаружи он стирает) и настоящим IP в X-Forwarded-For. Такие
запросы без funnel_url в config.yaml — 403 (выключатель), лимит — FUNNEL_RATE запросов в минуту на IP, неверные токены
считаются по настоящему IP. Устройство, которое ходит прямо по адресу Tailscale (основное приложение), через Funnel не
пускаем (поле way, note_way): его токен из интернета бесполезен. api.funnel_actions: false — через Funnel только
просмотр, без действий. Токен из QR-кода через Funnel годится только для обмена на постоянный (POST /link) и
QR_LINK_TTL секунд; через Tailscale он работает как раньше (старые версии приложения).

Доступ — по токену устройства: /app add Телефон в Telegram выдаёт QR-код с адресом и токеном, в settings.json
хранится только SHA-256 токена (api_devices). /app — список, /app revoke Телефон — отозвать.

Запросы (заголовок Authorization: Bearer ТОКЕН):
  GET /api/v1/ping                      версия бота и имя сервера
  GET /api/v1/servers                   сводка «🖥 Серверы»: CPU/RAM/диск, алерты, трафик
  GET /api/v1/servers/ID                карточка сервера (HTML как в Telegram); ID — local или имя другого сервера
  GET /api/v1/servers/ID/chart?period=24h   PNG-график (1h, 24h, 7d)
  GET /api/v1/servers/ID/updates[?refresh=1]  обновления пакетов (HTML) и какие установки можно запустить
  GET /api/v1/updates[?refresh=1]       обновления пакетов на всех серверах (fleet.py); установка на всех —
                                        prepare?server=*&kind=apt&arg=security|all
  GET /api/v1/servers/ID/procs?by=cpu    топ процессов (cpu или mem), HTML как в Telegram
  GET /api/v1/servers/ID/logs           чьи логи можно смотреть; ?name=…&tail=50 — сами строки (текст)
  GET /api/v1/alerts                    активные алерты, /mute, обслуживание, тихие часы
  GET /api/v1/events[?after=ID]         лента сообщений бота для приложения на ПК (events.py): новее номера ID;
                                        без after — только текущий номер
  GET /api/v1/incidents?n=30            журнал инцидентов
  GET /api/v1/report?period=d           отчёт (d, w, m, pm) — список HTML-сообщений
  GET /api/v1/servers/ID/actions        что можно сделать на сервере (контейнеры, службы)
  GET /api/v1/hosting?what=billing|stock|news[&refresh=1]  «💰 Оплата», «📦 Тарифы», «📣 Хостинги»: HTML и ссылки
  POST /api/v1/link                     обменять токен из QR-кода на постоянный: {"token", "device"}; сообщение
                                        с QR-кодом сразу удаляется. Постоянный токен возвращается как есть.
Тест скорости (POST) и updates?refresh=1 (apt update) — тоже только с токеном «с действиями»: они нагружают сервер.
Действия — только с токеном «с действиями» (/app full Имя), всегда в два шага, как кнопки бота:
  POST /api/v1/logout — «Выйти» в приложении: токен этого устройства отзывается (как /app revoke)
  POST /api/v1/actions/prepare?server=ID&kind=ctr|svc|ban|unban|reboot|clean|img&arg=…  → token и текст подтверждения
  POST /api/v1/actions/confirm?token=…[&step=2]   выполнить (перезагрузка — второе подтверждение с step=2)
  POST /api/v1/actions/cancel?token=…
  GET  /api/v1/actions/job?id=…                    ход и итог (действие идёт в фоне, итог приходит и в Telegram)
Алерты (токен «с действиями»), как кнопки бота:
  POST /api/v1/alerts/ack?key=K | snooze?key=K&sec=3600 | ackall | mute?sec=N|off|morning | maint?sec=N|off
Push-уведомления (push.py, секция push: в config.yaml):
  GET  /api/v1/push[?pkg=ПАКЕТ]      включены ли и настройки Firebase для приложения (pkg — сборка: основная или .funnel)
  POST /api/v1/push?mode=alerts|all  какие push получать: только тревоги или все сообщения
  POST /api/v1/push?token=FCM         токен устройства для push (пустой — выключить)
  POST /api/v1/push/test?id=МЕТКА[&delay=30]  пробный push только на это устройство («Проверить push»)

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

import actions
import checks
import cleanup
import events
import history
import fleet
import images
import pkgupdates
import push
import remote
import report
import security
import speedtest
import updater
from i18n import _
from tgcore import ACT, CFG, HIST, INC, REP, S, STATE, allowed, broadcast, host, log, send
from views import action_services, actions_on, banned_ips, is_service_log, last_row, log_names, make_chart, traffic_numbers

API_VERSION = 1
LOCAL = "local"                 # ID своего сервера в адресах API
DEFAULT_PORT = 8787
HEAD_LIMIT = 16384              # заголовки запроса, байт
READ_TIMEOUT = 10               # секунд на весь заголовок запроса
FAIL_WINDOW = 600               # неверные токены считаем за 10 мин
FAIL_LIMIT = 10                 # после стольких — бан IP
FAIL_BAN = 600                  # на 10 мин
RETRY_SEC = 60                  # не удалось занять адрес — повтор через минуту
TEST_KEY = "app:test"            # пробный push (/app test): приложение показывает его всегда, даже с выключенными видами
QR_TTL = 300                    # сообщение с QR-кодом удаляется через 5 мин
QR_LINK_TTL = 600               # через Funnel токен из QR-кода годится для обмена (POST /link) 10 мин
LINK_REPEAT = 60                # с: повтор POST /link с того же IP получает тот же токен (ответ потерялся в сети)
FUNNEL_RATE = 120               # запросов в минуту с одного IP через Funnel
FUNNEL_HEADER = "tailscale-funnel-request"
DEVICE_RE = re.compile(r"^[\w.\- ]{1,32}$")
REPORT_KINDS = ("d", "w", "m", "pm")
SCOPE_ACTIONS = "actions"       # токен, которому можно действия (/app full); обычный — только чтение
ACTION_KINDS = ("ctr", "svc", "ban", "unban", "reboot", "clean", "img", "apt", "kill")
JOB_TTL = 3600                  # итог действия хранится час
JOBS: dict[str, dict] = {}      # token → {"state": running|done, "ok", "html", "desc", "ts", "device"}
PROCS: dict[tuple[str, str], tuple[str, float]] = {}   # (другой сервер, «PID-время запуска») → (имя, когда показали)
TASKS: set = set()              # фоновые задачи действий (ссылка, чтобы их не собрал сборщик мусора)
PROBE_EVERY = 5                 # с: проверка push из приложения — не чаще на одно устройство
PROBE_DELAY_MAX = 60            # с: отложенная проверка (успеть заблокировать телефон)
PROBES: dict[str, float] = {}   # устройство → время последней проверки push
SERVER: asyncio.base_events.Server | None = None
FAILS: dict[str, list[float]] = {}   # IP → время неверных попыток
BANNED: dict[str, float] = {}        # IP → до какого времени 429
SEEN: dict[str, str] = {}            # устройство → IP последнего запроса (в памяти)
RATE: dict[str, list[float]] = {}    # IP → время запросов через Funnel за последнюю минуту
LINKED: dict[str, dict] = {}         # хеш токена из QR → {"token", "ip", "until"} только что сделанного обмена (в памяти)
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


def funnel_url(c: dict | None = None) -> str:
    """Публичный адрес Funnel из api.funnel_url (https://…ts.net[:порт]) или "" — Funnel выключен."""
    c = c if c is not None else conf()
    url = str((c or {}).get("funnel_url") or "").strip().rstrip("/")
    return url if url.startswith("https://") else ""


def funnel_actions() -> bool:
    """Можно ли действия через Funnel: api.funnel_actions (по умолчанию да)."""
    return (conf() or {}).get("funnel_actions", True) is not False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def devices() -> list[dict]:
    return [d for d in (CFG.get("api_devices") or []) if isinstance(d, dict) and d.get("hash") and d.get("name")]


def find_device(name: str) -> dict | None:
    low = name.strip().lower()
    return next((d for d in devices() if d["name"].lower() == low), None)


def add_device(name: str, now: float | None = None, scope: str = "read") -> str:
    """Новое устройство (старое с тем же именем заменяется). Возвращает токен — он больше нигде не хранится.
    scope: read — только смотреть, actions — ещё и действия с подтверждением."""
    token = "mb_" + secrets.token_urlsafe(32)
    now = now or time.time()
    # Режим push («только тревоги») остаётся. FCM-токен — нет: имя мог получить другой телефон, а прежний
    # (потерянный) не должен получать уведомления; приложение после подключения пришлёт свой токен само.
    # Токен из QR-кода: qr_until — до какого времени его можно обменять через Funnel (POST /link)
    def put(cur):
        cur = push.devices(cur or [])
        old = next((d for d in cur if d["name"].lower() == name.lower()), {})
        keep = {"push_mode": old["push_mode"]} if old.get("push_mode") else {}
        return [d for d in cur if d["name"].lower() != name.lower()] + [
            {"name": name, "hash": token_hash(token), "scope": scope, "created": int(now),
             "qr_until": int(now + QR_LINK_TTL), **keep}]
    S.update("api_devices", put)
    return token


def set_qr_msg(name: str, chat_id: int, msg_id: int) -> None:
    """Запомнить сообщение с QR-кодом: после обмена токена (POST /link) бот сразу его удалит."""
    push.change_devices(lambda d: dict(d, qr_msg=[int(chat_id), int(msg_id)]) if d["name"] == name else d)


def link_device(dev: dict, now: float | None = None) -> tuple[str, list | None]:
    """Обмен токена из QR-кода на постоянный: запись переносится под хеш нового токена, поля qr_* убираются.
    Возвращает (новый токен, [chat_id, msg_id] сообщения с QR или None)."""
    token = "mb_" + secrets.token_urlsafe(32)
    dev = find_device(dev["name"]) or dev
    msg = dev.get("qr_msg")

    def one(d: dict) -> dict:   # от свежей записи: _seen только что дописал в неё IP
        if d["name"] != dev["name"]:
            return d
        return {k: v for k, v in d.items() if not k.startswith("qr_")} | {
            "hash": token_hash(token), "linked": int(now or time.time())}
    push.change_devices(one)
    return token, (list(msg) if isinstance(msg, list) and len(msg) == 2 else None)


def linked_again(old_hash: str, ip: str, now: float) -> str | None:
    """Повтор обмена: ответ на POST /link не дошёл, телефон прислал его ещё раз. Тот же постоянный токен — только
    LINK_REPEAT секунд, с того же IP и пока устройство не отозвано."""
    for h in [h for h, x in LINKED.items() if x["until"] <= now]:
        LINKED.pop(h, None)
    x = LINKED.get(old_hash)
    return x["token"] if x and x["ip"] == ip and check_token(x["token"]) else None


def note_way(dev: dict, web: bool) -> None:
    """Каким путём устройство пришло впервые: web — через HTTPS-прокси Tailscale (сборка Funnel, и с включённым
    Tailscale на телефоне тоже), net — прямо на адрес API (основное приложение). Записывается один раз; net
    через Funnel больше не пускаем."""
    if dev.get("way"):
        return
    way = "web" if web else "net"
    push.change_devices(lambda d: dict(d, way=way) if d["name"] == dev["name"] else d)


def revoke_device(name: str) -> bool:
    if find_device(name) is None:
        return False
    push.change_devices(lambda d: None if d["name"].lower() == name.strip().lower() else d)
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


def rate_ok(ip: str, now: float) -> bool:
    """Не больше FUNNEL_RATE запросов в минуту с одного IP через Funnel."""
    hits = [t for t in RATE.get(ip, []) if now - t < 60]
    if len(hits) >= FUNNEL_RATE:
        RATE[ip] = hits
        return False
    RATE[ip] = hits + [now]
    if len(RATE) > 2000:
        for k in list(RATE)[:1000]:
            RATE.pop(k, None)
    return True


def funnel_ip(headers: dict[str, str]) -> str:
    """Настоящий IP запроса через Funnel: tailscaled перезаписывает X-Forwarded-For."""
    xff = headers.get("x-forwarded-for", "").split(",")[0].strip()
    return "funnel:" + (xff if re.fullmatch(r"[0-9A-Fa-f:.]{2,45}", xff) else "?")


# ---------- данные ----------

PROCS_N = 15      # строк в списке процессов
LOGS_MAX = 20000  # символов лога в ответе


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


def procs_data(sid: str, by: str) -> dict:
    """Топ процессов по CPU или RAM: тот же текст, что «🔝 Процессы» в Telegram, и те же строки в items.
    kill — цель для действия kill («PID-время запуска»), None — остановить нельзя. Блокирующая."""
    if sid == LOCAL:
        rows = checks.top_rows(PROCS_N, by)
        items = [{"pid": pid, "name": name, "cpu": round(cpu, 1), "mem": round(mem, 1), "kill": _local_kill(pid, name)}
                 for cpu, mem, pid, name in rows]
        return {"id": LOCAL, "by": by, "html": checks.top_processes(PROCS_N, by, rows), "items": items}
    found = remote.proc_rows(sid, by, PROCS_N)
    now = time.time()
    for k in [k for k, (_name, ts) in PROCS.items() if now - ts > JOB_TTL]:
        PROCS.pop(k, None)
    items = []
    for r in found[0] or []:
        pid, name = int(r.get("pid") or 0), str(r.get("name") or "?")
        kill = None
        # rss 0 — поток ядра; без start (агент до v8) нельзя проверить, что PID не достался другому процессу
        if pid > 2 and r.get("rss") and "start" in r and not actions.is_protected(name) and name not in remote.AGENT_PROTECTED:
            kill = f"{pid}-{int(r['start'])}"
            PROCS[(sid, kill)] = (name, now)
        items.append({"pid": pid, "name": name, "cpu": r.get("cpu", 0), "mem": round(remote.mem_percent(sid, r), 1), "kill": kill})
    return {"id": sid, "by": by, "html": remote.procs_text(sid, by, PROCS_N, found), "items": items}


def _local_kill(pid: int, name: str) -> str | None:
    if pid <= 2 or actions.is_protected(name):
        return None
    try:
        p = actions.psutil.Process(pid)
        return f"{pid}-{int(p.create_time())}" if p.cmdline() else None   # без командной строки — поток ядра
    except actions.psutil.Error:
        return None


def ask_kill(sid: str, arg: str) -> tuple[dict | None, str]:
    """Тот ли это процесс, что был в списке, и можно ли его остановить: (данные для подтверждения, вопрос или ошибка)."""
    if not remote.KILL_RE.match(arg):
        return None, _('неверная цель: {target}', target=arg)
    pid, start = (int(x) for x in arg.split("-"))
    if sid != LOCAL:   # агент сам сверит время запуска и список системных процессов
        name = PROCS.get((sid, arg), ("", 0))[0]
        if not name:
            return None, _('Список процессов устарел, откройте его заново')
        return {"name": name}, _('⛔ Остановить процесс <b>{escape}</b> (PID {pid})?', escape=html.escape(name), pid=pid)
    try:
        p = actions.psutil.Process(pid)
        name, created, cmd = p.name(), p.create_time(), " ".join(p.cmdline())
    except actions.psutil.Error:
        return None, _('Процесс уже завершился')
    if int(created) != start:
        return None, _('Процесс уже завершился')
    if pid <= 2 or not cmd or actions.is_protected(name):
        return None, _('Это системный процесс, его останавливать нельзя')
    return {"name": name, "created": created}, _('⛔ Остановить процесс <b>{escape}</b> (PID {pid})?\n'
                                                 '<code>{escape2}</code>', escape=html.escape(name), pid=pid,
                                                 escape2=html.escape(cmd[:150]))


def log_targets(sid: str) -> list[dict]:
    """Чьи логи можно смотреть: те же контейнеры и службы, что у кнопок «📜» в Telegram."""
    if sid == LOCAL:
        return [{"name": n, "kind": "svc" if is_service_log(n) else "ctr"} for n in log_names()]
    data = remote.last_data(sid)
    srv = remote.server(sid, CFG) or {}
    out = [{"name": x, "kind": "svc"} for x in (data.get("services") or {})]
    return out + [{"name": c, "kind": "ctr"} for c in remote.watched_containers(srv, data) if c not in
                  (data.get("services") or {})]


def logs_data(sid: str, name: str, tail: int) -> tuple[int, dict]:
    """Последние строки лога контейнера или службы (простым текстом). Блокирующая."""
    if not name:
        return 200, {"id": sid, "targets": log_targets(sid)}
    target = next((t for t in log_targets(sid) if t["name"] == name), None)
    if target is None:
        return 404, {"error": "no such log target"}
    if sid == LOCAL:
        out = (checks.service_logs(name, tail) if target["kind"] == "svc" else checks.container_logs(name, tail))
        if out is None:
            return 502, {"error": "cannot read logs (no container or no access)"}
    else:
        out = remote.logs(sid, target["kind"], name, tail)
    out = out.strip()
    if len(out) > LOGS_MAX:
        out = "…" + out[-LOGS_MAX:]
    return 200, {"id": sid, "name": name, "kind": target["kind"], "tail": tail, "text": out}


APT_RE = re.compile(r"(?:^pkg:go:|:do:apt:)(security|all)$")


def updates_data(sid: str, refresh: bool) -> dict:
    """Окно «📦 Обновления пакетов» — тот же текст, что в Telegram, и какие установки сейчас можно запустить
    (по кнопкам того же окна: нет кнопки — идёт установка, нечего ставить или действия выключены). Блокирующая."""
    if sid == LOCAL:
        from settings_menu import pkg_view
        if refresh:
            ACT._helper("apt-refresh", timeout=600)
        text, markup = pkg_view()
    else:
        from remote_menu import rupd_view
        text, markup = rupd_view(sid, refresh)
    install = []
    for row in markup.inline_keyboard:
        for b in row:
            m = APT_RE.search(b.callback_data or "")
            if m:
                install.append({"mode": m.group(1), "label": b.text})
    return {"id": sid, "html": text, "install": install}


def banned_data(sid: str) -> dict:
    """«🚫 Заблокированные IP»: у своего сервера — правила ufw бота (помощник), у другого — fail2ban агента.
    error — помощник не ответил. Блокирующая."""
    if sid == LOCAL:
        ips = banned_ips()
        if ips is None:
            return {"id": sid, "ips": [], "source": "ufw", "error": _('Не удалось получить список')}
        return {"id": sid, "ips": [str(i) for i in ips], "source": "ufw"}
    return {"id": sid, "ips": remote.banned_ips(sid), "source": "fail2ban"}


def speed_targets() -> dict:
    return {"targets": [{"index": i, "name": t["name"]} for i, t in enumerate(speedtest.targets(CFG))]}


def speed_run(sid: str, idx: int) -> tuple[int, dict]:
    """Тест скорости, как «🚀 Тест скорости»: ~30 с, текст итога. Один тест на сервер за раз."""
    lst = speedtest.targets(CFG)
    if not 0 <= idx < len(lst):
        return 400, {"error": f"target: 0..{len(lst) - 1}"}
    t = lst[idx]
    res, err = speedtest.run("" if sid == LOCAL else sid, t["url"])
    return 200, {"ok": res is not None, "html": speedtest.result_text(server_title(sid), res, err, t["name"])}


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


ALERT_OPS = ("ack", "snooze", "ackall", "mute", "maint")
SNOOZE_MAX = 86400
MUTE_MAX = 86400


def alert_op(op: str, query: dict, now: float) -> tuple[int, dict]:
    """«✔️ Принял», «Отложить», «Принять все», /mute и /maint из приложения — то же, что кнопки бота."""
    from commands import set_maint, set_mute
    if op not in ALERT_OPS:
        return 404, {"error": "op: " + ", ".join(ALERT_OPS)}
    if op in ("ack", "snooze"):
        key = query.get("key", "")
        if key not in STATE.active:
            return 410, {"error": _('Эта проблема уже решена')}
        if op == "ack":
            if key not in STATE.acked:
                STATE.acked.append(key)
            STATE.save()
            return 200, {"ok": True, "note": _('Принято: напоминаний не будет, пока проблема не исчезнет')}
        sec = _seconds(query.get("sec", "3600"), SNOOZE_MAX)
        if sec is None:
            return 400, {"error": f"sec: 1..{SNOOZE_MAX}"}
        STATE.snoozed[key] = now + sec
        STATE.save()
        return 200, {"ok": True, "note": _('Об этой проблеме молчу до {fmt_local}',
                                           fmt_local=checks.fmt_local(CFG, STATE.snoozed[key]))}
    if op == "ackall":
        STATE.acked.extend(k for k in list(STATE.active) if k not in STATE.acked)
        STATE.save()
        return 200, {"ok": True, "note": _('Принято: {len}', len=len(STATE.acked)) if STATE.acked
                     else _('Активных алертов нет')}
    arg = query.get("sec", "")
    if arg == "off":
        until = 0.0
    elif arg == "morning" and op == "mute":
        until = checks.next_morning(CFG, now)
    else:
        sec = _seconds(arg, MUTE_MAX)
        if sec is None:
            return 400, {"error": f"sec: 1..{MUTE_MAX}, off" + (", morning" if op == "mute" else "")}
        until = now + sec
    note = set_mute(until) if op == "mute" else set_maint(until)
    return 200, {"ok": True, "note": note}


def _seconds(v: str, top: int) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 0 < n <= top else None


def incidents_data(n: int) -> dict:
    rows = INC.recent(n)
    return {"incidents": [{"key": k, "server": (remote.split_key(k)[0] if k else None) or LOCAL, "text": t,
                           "start": s, "end": e} for k, t, s, e in rows]}


HOSTING = ("billing", "stock", "news")


async def hosting_data(what: str, refresh: bool = False) -> dict:
    """Те же тексты, что «💰 Оплата», «📦 Тарифы» (со ссылками на заказ) и «📣 Хостинги» в Telegram."""
    links: list[tuple[str, str]] = []
    if what == "billing":
        from report_menu import billing_text
        text = await billing_text(force=refresh)
    elif what == "stock":
        import stock
        from stock_menu import stock_view
        text = stock_view()
        links = stock.available_links(CFG, STATE.stock)[:5]
    else:
        from report_menu import news_text
        text = await news_text(force=refresh)
    return {"what": what, "html": text, "links": [{"text": t, "url": u} for t, u in links]}


def report_data(kind: str) -> dict:
    from report_menu import report_live
    return {"period": kind, "html": report.build(CFG, STATE, INC, HIST, REP, kind, None, None, S.dir, report_live)}


# ---------- действия ----------

def can_act(dev: dict) -> bool:
    return dev.get("scope") == SCOPE_ACTIONS


def device_chat(dev: dict) -> str:
    """Кто подтверждает: в журнале действий вместо chat_id — «app:Имя»."""
    return f"app:{dev['name']}"


def server_title(sid: str) -> str:
    return host() if sid == LOCAL else remote.label(sid)


def action_targets(sid: str) -> tuple[list[str], list[str]]:
    """(контейнеры, службы), которые можно перезапускать на сервере — те же, что в «🧰 Действиях» бота."""
    if sid == LOCAL:
        return checks.watched_containers(CFG, STATE), action_services()
    data = remote.last_data(sid)
    srv = remote.server(sid, CFG) or {}
    return remote.watched_containers(srv, data), [str(x) for x in data.get("allowed_services") or []]


def denied(dev: dict, locked: bool) -> tuple[int, str, bytes] | None:
    """Отказ в действии: токен только для просмотра или действия через Funnel выключены (locked)."""
    if not can_act(dev):
        return _err(403, "this token is read-only: /app full NAME")
    if locked:   # 409, а не 403: этот текст приложение показывает как есть
        return _err(409, _('Действия через интернет выключены на сервере (api.funnel_actions в config.yaml)'))
    return None


def actions_data(sid: str, dev: dict, locked: bool = False) -> dict:
    ctrs, svcs = action_targets(sid)
    return {"id": sid, "enabled": actions_on() and not locked, "allowed": can_act(dev), "containers": ctrs, "services": svcs,
            "kinds": list(ACTION_KINDS)}


def prepare(sid: str, kind: str, arg: str, dev: dict) -> tuple[int, dict]:
    """Проверить действие и выдать подтверждение. Блокирующая (очистка сначала считает мусор)."""
    if kind not in ACTION_KINDS:
        return 400, {"error": "kind: " + ", ".join(ACTION_KINDS)}
    if sid == fleet.ALL:   # на всех серверах сразу — только установка обновлений
        if kind != "apt" or arg not in pkgupdates.MODES:
            return 400, {"error": "server=*: only kind=apt, arg: " + ", ".join(pkgupdates.MODES)}
        token, text = fleet.ask_all(arg, device_chat(dev))
        return (400, {"error": text}) if token is None else (200, {"token": token, "html": text, "two_step": False})
    title = server_title(sid)
    head = f"🖥 <b>{html.escape(title)}</b>\n"
    ctrs, svcs = action_targets(sid)
    warn = text = ""
    extra: dict = {}
    if kind in ("ctr", "img") and arg not in ctrs:
        return 400, {"error": _('Контейнера {name} нет среди отслеживаемых', name=arg)}
    if kind == "svc" and arg not in svcs:
        return 400, {"error": _('Службу {name} перезапускать нельзя: её нет в списке разрешённых', name=arg)}
    # разблокировать на своём сервере можно и подсеть: автобан закрывает /24 целиком
    if kind in ("ban", "unban") and not (security.public_ip(arg) or
                                         (kind == "unban" and sid == LOCAL and security.public_net(arg))):
        return 400, {"error": _('Это не публичный IP-адрес: {ip}', ip=arg)}
    if kind == "apt":
        if arg not in pkgupdates.MODES:
            return 400, {"error": "arg: " + ", ".join(pkgupdates.MODES)}
        if sid == LOCAL:
            if pkgupdates.running():
                return 409, {"error": _('установка обновлений уже идёт')}
            chosen = pkgupdates.installable(pkgupdates.upgradable() or [], arg)
            if not chosen:
                return 400, {"error": _('Нечего устанавливать')}
            text = head + _('📦 Установить {what}: {len} пак.?', what=pkgupdates.mode_text(arg), len=len(chosen)) \
                + f"\n<code>{html.escape(pkgupdates.names_short([p.name for p in chosen], 20))}</code>"
        elif remote.last_data(sid).get("apt_running"):
            return 409, {"error": _('установка обновлений уже идёт')}
        warn = _('Установка идёт в фоне, обычно 1–5 минут; итог придёт отдельным сообщением. Сервер сам не '
                 'перезагружается.')
        if text:
            text += "\n\n" + html.escape(warn)
    if kind == "kill":
        found, text = ask_kill(sid, arg)
        if found is None:
            return 409, {"error": text}
        extra = found
        arg = arg.split("-")[0] if sid == LOCAL else arg
        text = head + text + "\n\n" + _('Процесс получит просьбу завершиться и может закрыться не сразу. Службу или '
                                        'контейнер сервер может запустить снова сам.')
    if kind == "reboot":
        arg = "" if sid == LOCAL else "-"
        warn = _('Сервер и все контейнеры будут недоступны 1–2 минуты.')
    if kind == "ctr":
        warn = _('Бот внутри будет недоступен несколько секунд.')
    if kind == "ban" and arg in STATE.known_ips and sid == LOCAL:
        warn = _('⚠️ С этого IP раньше был успешный вход по SSH. Если это вы, не блокируйте.')
    if kind == "clean":
        data, err, old = cleanup.scan("" if sid == LOCAL else sid, ACT._helper)
        if old:
            return 409, {"error": _('помощник на сервере не обновлён (нет такой команды)')}
        if data is None:
            return 502, {"error": _('🧹 Не удалось посчитать мусор: {err}', err=err)}
        sel = {c for c, v in data.items() if c not in cleanup.DEFAULT_OFF and cleanup.has(v)}
        if not sel:
            return 200, {"token": None, "html": head + _('🧹 Мусора нет, чистить нечего.')}
        s = {"scan": data, "sel": sel}
        arg = ",".join(cleanup.chosen(s))
        text = cleanup.confirm_text(s, title)
    if kind == "img":
        text = images.confirm_text(title, arg, images.image_of(images.LOCAL if sid == LOCAL else sid, arg))
    full_kind, full_arg = (kind, arg) if sid == LOCAL else ("r" + kind, f"{sid}{remote.SEP}{arg}")
    pending = actions.Pending(full_kind, full_arg, device_chat(dev))
    token = ACT.ask(full_kind, full_arg, device_chat(dev), **extra)
    if not text:
        desc = html.escape(actions.describe(pending))
        text = head + desc[:1].upper() + desc[1:] + "?" + (f"\n{html.escape(warn)}" if warn else "")
    return 200, {"token": token, "html": text, "two_step": kind == "reboot"}


def _background(coro) -> None:
    """Не держать ответ телефону: сообщения в Telegram и само действие — в фоне."""
    task = asyncio.get_running_loop().create_task(coro)
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)


async def confirm(token: str, step: str, dev: dict) -> tuple[int, dict]:
    job = JOBS.get(token)
    if job is not None and job.get("device") == dev["name"]:
        # Повтор запроса (ответ потерялся в сети): действие уже идёт — отдаём его же, второй раз не запускаем
        return 200, {"job": token, "state": job["state"], "desc": job["desc"]}
    p = ACT.take(token, device_chat(dev))
    if p is None:
        return 410, {"error": _('⌛ Подтверждение устарело, начните заново')}
    if p.kind in ("reboot", "rreboot"):
        if p.stage == 1 or step != "2":   # без step=2 — ещё раз тот же вопрос (повтор первого запроса)
            if p.stage == 1:
                p.stage = 2
                p.expires = time.time() + 60
            return 200, {"stage": 2, "html": _('⚠️ <b>Точно перезагрузить сервер?</b> Это второе и последнее '
                                                'подтверждение.')}
    ACT.drop(token)
    desc = actions.describe(p)
    now = time.time()
    for k in [k for k, j in JOBS.items() if now - j["ts"] > JOB_TTL]:
        JOBS.pop(k, None)
    JOBS[token] = {"state": "running", "ok": None, "html": "", "desc": desc, "ts": now, "device": dev["name"]}
    _background(_run(token, p, dev["name"]))
    return 200, {"job": token, "state": "running", "desc": desc}


async def _run(token: str, p, device: str) -> None:
    """Действие в фоне: итог — в JOBS (приложение спрашивает /actions/job) и в Telegram."""
    who = _('📱 Из приложения «{name}»', name=html.escape(device))
    desc = html.escape(actions.describe(p))
    if APP is not None:
        await broadcast(APP.bot, f"{who}\n⏳ {desc}…", silent=True, kind="action")
    try:
        ok, out = await asyncio.to_thread(ACT.execute, p)
    except Exception as e:  # noqa: BLE001
        log.exception("API: действие %s", p.kind)
        ok, out = False, str(e)
    if ok and p.kind == "rapt":
        fleet.started(*p.arg.split(remote.SEP, 1))
    if ok and p.kind in ("apt", "rapt"):
        out = _('Установка запущена, итог придёт отдельным сообщением (обычно через 1–5 минут).')
    out = out.strip()[-1500:] or (_('готово') if ok else _('ошибка без вывода'))
    text = f"{'✅' if ok else '❌'} {desc}\n<pre>{html.escape(out)}</pre>"
    JOBS[token] = dict(JOBS.get(token) or {}, state="done", ok=ok, html=text, ts=time.time())
    if APP is not None:
        await broadcast(APP.bot, f"{who}\n{text}", kind="action")


# ---------- HTTP ----------

def _json(status: int, data: dict) -> tuple[int, str, bytes]:
    return status, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode()


def _err(status: int, msg: str) -> tuple[int, str, bytes]:
    return _json(status, {"error": msg})


async def route(method: str, target: str, headers: dict[str, str], ip: str,
                now: float | None = None) -> tuple[int, str, bytes]:
    """Ответ на запрос: (код, Content-Type, тело). Отдельно от сокета — для тестов."""
    now = now or time.time()
    funnel = FUNNEL_HEADER in headers
    if funnel:
        if not funnel_url():
            return _err(403, "funnel is disabled on the server")
        ip = funnel_ip(headers)
        if not rate_ok(ip, now):
            return _err(429, "too many requests")
    if method not in ("GET", "POST"):
        return _err(405, "only GET and POST")
    parts = urlsplit(target)
    path = [unquote(p) for p in parts.path.split("/") if p]
    query = {k: v[-1] for k, v in parse_qs(parts.query).items()}
    if path[:2] != ["api", f"v{API_VERSION}"]:
        return _err(404, "not found")
    auth = headers.get("authorization", "")
    token = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
    dev = check_token(token)
    path = path[2:]
    if not dev:
        # Верный токен проходит и с заблокированного IP: иначе приложение с отозванным токеном закрывало бы дорогу
        # новому QR-коду с того же телефона, а перебору 256-битного токена это не помогает
        if banned(ip, now):
            return _err(429, "too many attempts")
        again = linked_again(token_hash(token), ip, now) if path == ["link"] and method == "POST" else None
        if again:
            return _json(200, {"token": again, "device": check_token(again)["name"]})
        note_fail(ip, now)
        return _err(401, "bad token")
    qr = "qr_until" in dev
    if funnel and qr and (path != ["link"] or now > float(dev.get("qr_until") or 0)):
        # Через интернет токен из QR-кода — только для обмена, и недолго: снимок чата не даёт доступа
        note_fail(ip, now)
        return _err(401, "QR token expired: /app add again" if path == ["link"] else "exchange the QR token first")
    if funnel and dev.get("way") == "net":
        note_fail(ip, now)
        return _err(401, "this device is connected through Tailscale only")
    FAILS.pop(ip, None)
    note_way(dev, funnel or "x-forwarded-host" in headers)   # заголовок ставит tailscaled на всё, что идёт через него
    locked = funnel and not funnel_actions()
    _seen(dev["name"], ip, funnel)
    post_only = ((path[:1] == ["actions"] and path[1:2] != ["job"]) or (path[:1] == ["alerts"] and len(path) == 2)
                 or path in (["logout"], ["link"], ["push", "test"]))
    both = path == ["push"] or (len(path) == 3 and path[0] == "servers" and path[2] == "speed")
    if not both and (method == "POST") != post_only:
        return _err(405, "POST only for actions, alert operations and push")
    try:
        if path == ["ping"]:
            return _json(200, {"ok": True, "api": API_VERSION, "server": host(), "device": dev["name"],
                               "version": updater.current().get("sha")})
        if path == ["link"]:
            if not qr:
                return _json(200, {"token": token, "device": dev["name"]})
            new, msg = link_device(dev, now)
            LINKED[token_hash(token)] = {"token": new, "ip": ip, "until": now + LINK_REPEAT}
            if msg and APP is not None:
                _background(_delete_qr(APP.bot, msg[0], msg[1]))
            return _json(200, {"token": new, "device": dev["name"]})
        if path == ["updates"]:
            refresh = query.get("refresh") == "1"
            no = denied(dev, locked) if refresh else None   # apt update на сервере
            if no:
                return no
            return _json(200, await asyncio.to_thread(fleet.api_data, refresh))
        if path == ["servers"]:
            return _json(200, await asyncio.to_thread(servers_data, now))
        if len(path) in (2, 3) and path[0] == "servers":
            sid = path[1]
            if sid not in server_ids():
                return _err(404, "no such server")
            if len(path) == 2:
                return _json(200, await asyncio.to_thread(card_data, sid))
            if path[2] == "actions":
                return _json(200, actions_data(sid, dev, locked))
            if path[2] == "banned":
                return _json(200, await asyncio.to_thread(banned_data, sid))
            if path[2] == "speed":
                if method == "GET":
                    return _json(200, speed_targets())
                no = denied(dev, locked)   # до 140 МБ трафика за тест
                if no:
                    return no
                try:
                    idx = int(query.get("target", "0"))
                except ValueError:
                    return _err(400, "target: number")
                return _json(*await asyncio.to_thread(speed_run, sid, idx))
            if path[2] == "updates":
                refresh = query.get("refresh") == "1"
                no = denied(dev, locked) if refresh else None   # apt update на сервере
                if no:
                    return no
                return _json(200, await asyncio.to_thread(updates_data, sid, refresh))
            if path[2] == "procs":
                by = query.get("by", "cpu")
                if by not in ("cpu", "mem"):
                    return _err(400, "by: cpu, mem")
                return _json(200, await asyncio.to_thread(procs_data, sid, by))
            if path[2] == "logs":
                try:
                    tail = max(1, min(int(query.get("tail", "50")), 300))
                except ValueError:
                    return _err(400, "tail: number")
                return _json(*await asyncio.to_thread(logs_data, sid, query.get("name", ""), tail))
            if path[2] != "chart":
                return _err(404, "not found")
            period = query.get("period", "24h")
            if period not in history.PERIODS:
                return _err(400, "period: " + ", ".join(history.PERIODS))
            png, _caption = await make_chart(period, None if sid == LOCAL else sid)
            if png is None:
                return _err(404, "no history yet")
            return 200, "image/png", png
        if path == ["push"]:
            if method == "POST":
                if push.conf() is None:
                    return _err(409, "push is not configured on the server")
                if "mode" in query and not push.set_mode(dev["name"], query["mode"]):
                    return _err(400, "mode: " + ", ".join(push.MODES))
                if "token" in query or "mode" not in query:
                    if not push.register(dev["name"], query.get("token", "")):
                        return _err(400, "bad FCM token")
                d = find_device(dev["name"]) or {}
                return _json(200, {"ok": True, "registered": bool(d.get("fcm")), "mode": push.mode(d)})
            pkg = query.get("pkg", push.PACKAGE)
            if pkg not in push.PACKAGES:
                return _err(400, "pkg: " + ", ".join(push.PACKAGES))
            opts = await asyncio.to_thread(push.options, pkg)
            return _json(200, {"enabled": opts is not None, "options": opts or {}, "registered": bool(dev.get("fcm")),
                               "mode": push.mode(dev)})
        if path == ["push", "test"]:
            return _json(*await push_probe(dev, query, now))
        if path == ["logout"]:
            return _json(200, logout(dev["name"]))
        if path == ["alerts"]:
            return _json(200, alerts_data(now))
        if path[:1] == ["alerts"] and len(path) == 2:
            no = denied(dev, locked)
            if no:
                return no
            return _json(*alert_op(path[1], query, now))
        if path == ["events"]:
            try:
                after = max(0, int(query["after"])) if "after" in query else None
            except ValueError:
                return _err(400, "after: number")
            return _json(200, await asyncio.to_thread(events.since, after))
        if path == ["incidents"]:
            try:
                n = max(1, min(int(query.get("n", "30")), 200))
            except ValueError:
                return _err(400, "n: number")
            return _json(200, await asyncio.to_thread(incidents_data, n))
        if path[:1] == ["actions"] and len(path) == 2:
            no = denied(dev, locked)
            if no:
                return no
            if not actions_on():
                return _err(403, "actions are disabled in config.yaml")
            if path[1] == "prepare":
                sid = query.get("server", "")
                if sid != fleet.ALL and sid not in server_ids():
                    return _err(404, "no such server")
                return _json(*await asyncio.to_thread(prepare, sid, query.get("kind", ""), query.get("arg", ""), dev))
            if path[1] == "confirm":
                return _json(*await confirm(query.get("token", ""), query.get("step", ""), dev))
            if path[1] == "cancel":
                if ACT.take(query.get("token", ""), device_chat(dev)):
                    ACT.drop(query.get("token", ""))
                return _json(200, {"ok": True})
            if path[1] == "job":
                job = JOBS.get(query.get("id", ""))
                if job is None or job.get("device") != dev["name"]:
                    return _err(404, "no such job")
                return _json(200, {k: v for k, v in job.items() if k != "device"})
        if path == ["hosting"]:
            what = query.get("what", "")
            if what not in HOSTING:
                return _err(400, "what: " + ", ".join(HOSTING))
            return _json(200, await hosting_data(what, query.get("refresh") == "1"))
        if path == ["report"]:
            kind = query.get("period", "d")
            if kind not in REPORT_KINDS:
                return _err(400, "period: " + ", ".join(REPORT_KINDS))
            return _json(200, await asyncio.to_thread(report_data, kind))
    except Exception:
        log.exception("API: ошибка на %s", parts.path)
        return _err(500, "internal error")
    return _err(404, "not found")


def logout(name: str) -> dict:
    """«Выйти» в приложении: токен устройства отзывается (любой уровень, как /app revoke), в /app не остаётся
    мёртвого устройства; в Telegram — короткая запись."""
    revoke_device(name)
    if APP is not None:
        _background(broadcast(APP.bot, _('📱 Приложение «{name}» вышло: доступ этого телефона отозван',
                                         name=html.escape(name)), silent=True, kind="action"))
    return {"ok": True}


def _seen(name: str, ip: str, funnel: bool = False) -> None:
    """Устройство пришло с нового IP — пишем в Telegram. Последний IP помним отдельно для сети Tailscale и для Funnel
    (`ips` у записи): приложение Funnel с включённым Tailscale на телефоне ходит то так, то так, и это не новость.
    Через Funnel IP мобильного интернета меняется часто: пишем только о первом таком подключении устройства."""
    if SEEN.get(name) == ip:
        return
    SEEN[name] = ip
    dev = find_device(name)
    if dev is None:
        return
    way = "funnel" if funnel else "net"
    ips = dict(dev.get("ips") or {})
    last = str(dev.get("ip") or "")
    if last and not ips:   # запись до появления ips
        ips["funnel" if last.startswith("funnel:") else "net"] = last
    before = ips.get(way)
    if last != ip or before != ip:
        ips[way] = ip
        push.change_devices(lambda d: dict(d, ip=ip, ips=ips) if d["name"] == name else d)
    if before == ip or (funnel and before):
        return
    log.info("API: устройство %s с %s", name, ip)
    if APP is not None:
        _background(broadcast(APP.bot, _('📱 Приложение «{name}» подключилось с {ip}', name=html.escape(name),
                                         ip=html.escape(ip)), silent=True))


STATUS_TEXT = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
               405: "Method Not Allowed", 409: "Conflict", 410: "Gone", 429: "Too Many Requests",
               500: "Internal Server Error", 502: "Bad Gateway"}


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
    await resume_qr(app)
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

def connect_uri(url: str, token: str, funnel: str = "") -> str:
    """Что зашито в QR-код: приложение берёт отсюда адрес и токен. url — адрес в сети Tailscale (под прежним ключом:
    старые версии приложения читают и новый QR), f — адрес Funnel для приложения «Монитор · Funnel»."""
    uri = f"monitorbot://connect?url={quote(url, safe='')}&token={quote(token, safe='')}"
    return uri + (f"&f={quote(funnel, safe='')}" if funnel else "")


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
        if funnel_url(c):
            lines.append(_('Адрес Funnel (из интернета, без Tailscale): <code>{url}</code>', url=html.escape(funnel_url(c))))
            if not funnel_actions():
                lines.append(_('Через Funnel — только просмотр, действия выключены (api.funnel_actions).'))
        lines.append(_('Push-уведомления: включены.') if push.conf() is not None else
                     _('Push-уведомления: выключены (секция push в config.yaml, см. README).'))
    devs = devices()
    if devs:
        lines.append(_('Устройства:'))
        for d in devs:
            ip = SEEN.get(d["name"]) or d.get("ip")
            if ip and ip.startswith("funnel:"):
                ip = "🌐 " + ip[7:]
            lines.append(f"• {html.escape(d['name'])}" + (f" · {html.escape(ip)}" if ip else "")
                         + (" · " + _('🔓 с действиями') if can_act(d) else "")
                         + (" · " + _('🔔 push') if d.get("fcm") else ""))
    else:
        lines.append(_('Устройств пока нет.'))
    lines.append(_('/app add Имя — подключить телефон (QR-код), /app revoke Имя — отозвать доступ.'))
    lines.append(_('Второе приложение на том же телефоне («Монитор · Funnel») подключайте под другим именем: '
                   '/app add с тем же именем заменяет устройство.'))
    lines.append(_('/app test — пробный push на телефоны.'))
    lines.append(_('/app full Имя — подключить с правом действий (перезапуск, бан, очистка, перезагрузка; '
                   'каждое — с подтверждением в приложении, итог приходит и сюда).'))
    return "\n".join(lines)


async def _delete_qr(bot, chat_id: int, msg_id: int) -> None:
    try:
        await bot.delete_message(chat_id, msg_id)
    except Exception:
        log.warning("Не удалось удалить сообщение с QR-кодом %s", msg_id)
    STATE.qr_pending = [q for q in STATE.qr_pending if list(q)[:2] != [chat_id, msg_id]]
    STATE.save()


async def _delete_later(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id, msg_id = ctx.job.data
    await _delete_qr(ctx.bot, chat_id, msg_id)


async def resume_qr(app, now: float | None = None) -> None:
    """При запуске: QR-коды с токеном, которые не успели удалить (деплой или перезапуск в эти 5 минут), —
    просроченные удаляем сразу, остальные ставим в очередь заново. Очередь — в state.json (qr_pending)."""
    now = now or time.time()
    jq = getattr(app, "job_queue", None)
    for q in list(STATE.qr_pending):
        try:
            chat_id, msg_id, until = int(q[0]), int(q[1]), float(q[2])
        except (TypeError, ValueError, IndexError):
            STATE.qr_pending.remove(q)
            continue
        if until <= now or jq is None:
            await _delete_qr(app.bot, chat_id, msg_id)
        else:
            jq.run_once(_delete_later, until - now, data=(chat_id, msg_id))


async def push_probe(dev: dict, query: dict, now: float) -> tuple[int, dict]:
    """«Проверить push» в приложении: пробный push только на это устройство. id — метка: телефон по ней считает,
    за сколько push дошёл; delay — через сколько секунд слать (успеть заблокировать телефон)."""
    probe = query.get("id", "")
    try:
        delay = int(query.get("delay") or 0)
    except ValueError:
        return 400, {"error": "delay: number"}
    if not 1 <= len(probe) <= 64 or not 0 <= delay <= PROBE_DELAY_MAX:
        return 400, {"error": "id or delay out of range"}
    if push.conf() is None or not dev.get("fcm"):
        return 409, {"error": "no push"}
    name = dev["name"]
    if now - PROBES.get(name, 0) < PROBE_EVERY:
        return 429, {"error": "too many requests"}
    PROBES[name] = now
    text = _('<b>🔔 Проверка push</b>\nУведомления с «{host}» доходят.', host=html.escape(host()))

    async def run() -> int:
        return await asyncio.to_thread(push.send_all, text, False, key=TEST_KEY, only=[name], probe=probe)

    if delay:
        async def later() -> None:
            await asyncio.sleep(delay)
            await run()
        _background(later())
        return 200, {"ok": True}
    if await run():
        return 200, {"ok": True}
    # Google больше не знает этот телефон — токен уже забыт: пусть приложение пришлёт новый
    return (502, {"error": "push failed"}) if (find_device(name) or {}).get("fcm") else (409, {"error": "no push"})


async def push_test() -> str:
    """/app test: пробный push на все устройства с включёнными уведомлениями (в Telegram не дублируется)."""
    if push.conf() is None:
        return _('Push-уведомления: выключены (секция push в config.yaml, см. README).')
    names = [d["name"] for d in push.targets()]
    if not names:
        return _('Ни одно устройство ещё не включило push: откройте приложение на телефоне.')
    text = _('<b>🔔 Проверка push</b>\nУведомления с «{host}» доходят.', host=html.escape(host()))
    sent = await asyncio.to_thread(push.send_all, text, False, key=TEST_KEY)
    if sent:
        return _('🔔 Пробный push отправлен: {n} из {total} ({names}).', n=sent, total=len(names),
                 names=html.escape(", ".join(names)))
    return _('❌ Push не ушёл ни на одно устройство, подробности — в журнале бота (journalctl -u monitor-bot).')


async def cmd_app(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = list(ctx.args or [])
    sub = args[0].lower() if args else ""
    name = " ".join(args[1:]).strip()
    if sub in ("add", "full"):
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
        token = add_device(name, scope=SCOPE_ACTIONS if sub == "full" else "read")
        uri = connect_uri(base_url(c), token, funnel_url(c))
        caption = _('📱 Отсканируйте QR-код в приложении. Или введите вручную:\nадрес <code>{url}</code>\n'
                    'токен <tg-spoiler><code>{token}</code></tg-spoiler>\nСообщение удалится через 5 мин.',
                    url=html.escape(base_url(c)), token=token)
        if funnel_url(c):
            caption += "\n" + _('🌐 Funnel: <code>{url}</code>', url=html.escape(funnel_url(c)))
        # Подключение с этого же телефона: нажатие на ссылку копирует её, в приложении — «📋 Вставить ссылку»
        caption += "\n" + _('С этого телефона: нажмите на ссылку (скопируется), в приложении — «📋 Вставить ссылку»:') \
            + f"\n<code>{html.escape(uri)}</code>"
        png = qr_png(uri)
        if png:
            msg = await update.effective_message.reply_photo(png, caption=caption, parse_mode=ParseMode.HTML)
        else:
            msg = await update.effective_message.reply_text(caption, parse_mode=ParseMode.HTML)
        set_qr_msg(name, msg.chat_id, msg.message_id)
        STATE.qr_pending.append([int(msg.chat_id), int(msg.message_id), time.time() + QR_TTL])
        STATE.save()
        if ctx.job_queue is not None:
            ctx.job_queue.run_once(_delete_later, QR_TTL, data=(msg.chat_id, msg.message_id))
        return
    if sub == "test":
        await send(update, await push_test())
        return
    if sub == "revoke":
        if revoke_device(name):
            await send(update, _('🗑 Доступ устройства «{name}» отозван.', name=html.escape(name)))
        else:
            await send(update, _('Устройства «{name}» нет.', name=html.escape(name)))
        return
    await send(update, devices_text())

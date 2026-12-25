"""Push-уведомления в приложение на телефоне через Firebase Cloud Messaging (FCM HTTP v1).

Включается секцией push: в config.yaml (пути к двум файлам из консоли Firebase, оба кладутся на сервер вручную):
    push:
      service_account: /var/lib/monitor_bot/firebase-service-account.json   # ключ сервисного аккаунта (секрет)
      google_services: /var/lib/monitor_bot/google-services.json            # настройки Android-приложения

Приложение берёт настройки Firebase у бота (GET /api/v1/push), поэтому google-services.json в репозиторий не
попадает и APK одинаковый у всех. Устройство присылает свой FCM-токен (POST /api/v1/push?token=…), он хранится
в settings.json у записи устройства (api_devices[].fcm). Каждое сообщение, которое бот рассылает в Telegram
(tgcore.broadcast), уходит и push-ом: без звука, если в Telegram оно без звука (тихие часы и т. п.).

Подпись JWT для OAuth2 — библиотекой cryptography; без неё (тесты при обновлении идут до pip install) push
молча выключен."""
from __future__ import annotations

import asyncio
import base64
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from tgcore import CFG, S, log

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
PACKAGE = "io.github.testbox017lab.monitor"
# Сборки приложения: основная (Tailscale) и «Монитор · Funnel» — у каждой свой клиент в google-services.json
PACKAGES = (PACKAGE, PACKAGE + ".funnel")
TIMEOUT = 15
TITLE_MAX = 120
BODY_MAX = 1500          # знаков текста; главный предел — DATA_MAX
DATA_MAX = 3800          # байт данных в сообщении: FCM принимает до 4096 (ключи и значения), русская буква — 2 байта
TTL = "86400s"           # телефон был без сети — доставить в течение суток
TOKEN_RE = re.compile(r"^[\w\-:.]{20,4096}$")

_TOKEN: dict = {}        # кэш access token: {"value", "exp"}
_FILES: dict = {}        # путь → (mtime, разобранный JSON)
TASKS: set = set()


class PushError(Exception):
    """temporary — сеть или Google временно не отвечают, стоит повторить."""

    def __init__(self, msg: str, temporary: bool = False):
        super().__init__(msg)
        self.temporary = temporary


RETRY_DELAYS = (2, 5, 15, 30, 60)   # паузы (с) между повторами при временном сбое


def is_temporary(status: int) -> bool:
    return status == 429 or status >= 500


MODES = ("all", "alerts")

# Вид уведомления: в приложении у каждого свой канал (звук и важность настраиваются в Android по видам),
# уведомления одного вида собираются в группу. Тревоги, восстановление, безопасность и бэкапы — тревоги
# (приходят и в режиме «только тревоги»), остальное — сводки и новости.
ALERT_CATS = ("alert", "ok", "security", "backup")
INFO_CATS = ("update", "report", "news", "action")
CATS = ALERT_CATS + INFO_CATS
# Уточнённые виды из broadcast: kind → (вид, экран приложения).
EXACT = {"stock": ("news", "stock"), "billing": ("news", "billing"), "feed": ("news", "news"),
         "packages": ("update", "updates")}
LINKS_MAX = 3
# Первый значок текста → вид (тексты переводятся, значки — нет). Без значка из списка — «alert».
_EMOJI = (("ok", ("✅", "🔊", "🟢")),
          ("security", ("🔐", "🛡", "🚪", "🚫", "🔓", "🔑", "☁️", "📱", "👤", "🔒")),
          ("backup", ("💾", "🗄", "🗂", "📸")),
          ("update", ("🩹", "🐳", "🚀", "⬆️", "📦", "♻️")),
          ("report", ("📋", "📊", "🧾", "📐", "📜", "📈")),
          ("news", ("📣", "💰", "💶", "🛒", "🔴")))


def classify(body: str) -> str:
    t = (body or "").lstrip("• ")
    for cat, marks in _EMOJI:
        if t.startswith(marks):
            return cat
    return "alert"


def category(kind: str, head: str) -> str:
    """Вид уведомления: явный kind из broadcast (кроме общих alert/info) или по значку заголовка."""
    if kind in EXACT:
        return EXACT[kind][0]
    if kind in CATS and kind != "alert":
        return kind
    cat = classify(head)
    if kind == "alert" and cat in ("report", "news"):
        return "alert"    # тревога со значком сводки остаётся тревогой
    if kind != "alert" and cat in ("alert", "security", "backup"):
        return "report"   # сводка (kind=info), начатая со значка тревоги
    return cat


def is_info(kind: str) -> bool:
    """Не тревога: в режиме «только тревоги» не приходит."""
    return kind not in ALERT_CATS


LOCAL = "local"   # ID своего сервера в API


def server_labels() -> dict[str, str]:
    """Имя сервера в сообщениях → его ID в API (local или name из remote_servers)."""
    try:
        import remote
        from tgcore import host
        out = {s["name"]: s["name"] for s in remote.servers(CFG)}
        out.update({remote.label(s["name"]): s["name"] for s in remote.servers(CFG)})
        out[host()] = LOCAL
        return out
    except Exception:  # noqa: BLE001 — имя сервера в push не главное
        return {}


def split_server(title: str, body: str, labels) -> tuple[str, str, str]:
    """Первая строка сообщения бота — часто просто имя сервера. Тогда сервер отдельно, а заголовок —
    следующая строка (суть). Возвращает (сервер, заголовок, текст)."""
    if title in labels and body:
        head, _sep, rest = body.partition("\n")
        return title, head[:TITLE_MAX], rest
    for lab in labels:   # «[ovh] 🔁 Контейнер …» в тексте без строки-имени
        if lab and title.startswith(f"[{lab}] "):
            return lab, title[len(lab) + 3:][:TITLE_MAX], body
    return "", title, body


def links(markup) -> list[dict]:
    """Кнопки-ссылки под сообщением (🛒 Заказать …): в push — чтобы уведомление вело туда же."""
    out = []
    for row in getattr(markup, "inline_keyboard", None) or []:
        for b in row:
            url = getattr(b, "url", None)
            if url and str(url).startswith("https://"):
                out.append({"text": str(b.text)[:60], "url": str(url)[:500]})
    return out[:LINKS_MAX]

def conf() -> dict | None:
    c = CFG.get("push")
    return c if isinstance(c, dict) and c.get("service_account") and c.get("google_services") else None


def _load(path: str) -> dict:
    mtime = os.stat(path).st_mtime
    cached = _FILES.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    _FILES[path] = (mtime, data)
    return data


def app_options(gs: dict, package: str = PACKAGE) -> dict:
    """Из google-services.json — то, что нужно приложению для FirebaseOptions."""
    info = gs.get("project_info") or {}
    for client in gs.get("client") or []:
        ci = client.get("client_info") or {}
        if (ci.get("android_client_info") or {}).get("package_name") != package:
            continue
        keys = [k.get("current_key") for k in client.get("api_key") or [] if k.get("current_key")]
        if not keys or not ci.get("mobilesdk_app_id"):
            break
        return {"project_id": info.get("project_id", ""), "sender_id": str(info.get("project_number", "")),
                "app_id": ci["mobilesdk_app_id"], "api_key": keys[0]}
    raise PushError(f"google-services.json: no Android app {package}")


def available() -> bool:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return False
    return True


def options(package: str = PACKAGE) -> dict | None:
    """Настройки Firebase для сборки приложения package или None, если push не настроен (или в google-services.json
    нет такого приложения: для «Монитор · Funnel» его добавляют в тот же проект Firebase)."""
    c = conf()
    if c is None or not available():
        return None
    try:
        return app_options(_load(str(c["google_services"])), package)
    except (OSError, ValueError, PushError) as e:
        log.error("Push: не прочитать google_services: %s", e)
        return None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwt_assertion(sa: dict, now: float) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    head = {"alg": "RS256", "typ": "JWT", "kid": sa.get("private_key_id", "")}
    claims = {"iss": sa["client_email"], "scope": SCOPE, "aud": sa.get("token_uri") or "https://oauth2.googleapis.com/token",
              "iat": int(now), "exp": int(now) + 3600}
    signing = _b64(json.dumps(head).encode()) + "." + _b64(json.dumps(claims).encode())
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    sig = key.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
    return signing + "." + _b64(sig)


def http(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict]:
    """HTTP-запрос: (код, JSON). В тестах подменяется."""
    req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "monitor-bot", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise PushError(f"network: {getattr(e, 'reason', e)}", temporary=True) from None
    try:
        return status, json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        return status, {}


def access_token(sa: dict, now: float) -> str:
    if _TOKEN.get("value") and _TOKEN.get("email") == sa.get("client_email") and _TOKEN["exp"] - 300 > now:
        return _TOKEN["value"]
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": jwt_assertion(sa, now)}).encode()
    status, data = http("POST", sa.get("token_uri") or "https://oauth2.googleapis.com/token",
                        {"Content-Type": "application/x-www-form-urlencoded"}, body)
    if status != 200 or not data.get("access_token"):
        raise PushError(f"Google OAuth: HTTP {status} {data.get('error', '')}".strip(), is_temporary(status))
    _TOKEN.update(value=data["access_token"], exp=now + int(data.get("expires_in") or 3600),
                  email=sa.get("client_email"))
    return _TOKEN["value"]


def plain(text: str, limit: int = BODY_MAX) -> tuple[str, str]:
    """HTML-сообщение бота → заголовок (первая строка) и текст уведомления."""
    t = re.sub(r"<br\s*/?>", "\n", text or "")
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    lines = [ln.strip() for ln in t.split("\n") if ln.strip()]
    if not lines:
        return "", ""
    title = lines[0][:TITLE_MAX]
    body = "\n".join(lines[1:])
    if len(body) > limit:
        body = body[:limit - 1] + "…"
    return title, body


def data_size(data: dict) -> int:
    """Сколько байт данные займут в пределе FCM: ключи и значения в UTF-8."""
    return sum(len(k.encode()) + len(v.encode()) for k, v in data.items())


def cut_bytes(text: str, limit: int) -> str:
    """Текст не длиннее limit байт в UTF-8 (буква не режется пополам), обрезанный — с «…»."""
    raw = text.encode()
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - len("…".encode()))].decode(errors="ignore") + "…"


def message(fcm: str, title: str, body: str, silent: bool, now: float, extra: dict | None = None) -> dict:
    # Только data: приложение само показывает уведомление (канал по виду), и в фоне, и открытым.
    # extra: head/text (суть без имени сервера), server, cat, key (ключ алерта: «✅ Восстановлено» заменяет
    # тревогу), links (JSON кнопок-ссылок). body — только без head: приложение с 0.3.8 читает head/text, а один
    # и тот же текст дважды не влезал в предел FCM, и длинные сообщения (сводка «Сразу N событий») терялись.
    data = {"title": title, "silent": "1" if silent else "0", "ts": str(int(now))}
    data.update({k: v for k, v in (extra or {}).items() if v})
    if "head" not in data:
        data["body"] = body
    field = "text" if "head" in data else "body"
    if data.get(field):
        rest = data_size(data) - len(data[field].encode())
        data[field] = cut_bytes(data[field], DATA_MAX - rest)
    return {"message": {"token": fcm, "android": {"priority": "normal" if silent else "high", "ttl": TTL},
                        "data": data}}


def target(cat: str, kind: str, head: str, key: str | None) -> str:
    """Какой экран приложения открыть по нажатию: alerts, report, stock, billing, news — вкладки и разделы;
    card, logs, updates, banned — экраны сервера (srv)."""
    if kind in EXACT:
        return EXACT[kind][1]
    k = (key or "").split("|", 1)[-1]
    if k.startswith(("log:", "slog:")):
        return "logs"
    if k == "apt:updates" or head.startswith("🩹"):
        return "updates"
    if cat == "security":
        return "banned" if head.startswith(("🛡", "🚫")) else "card"
    return {"alert": "alerts", "report": "report", "news": "news"}.get(cat, "card")


def extras(title: str, body: str, kind: str, key: str | None, markup, labels: dict | None = None) -> dict:
    labels = server_labels() if labels is None else labels
    server, head, text = split_server(title, body, labels)
    if not server and key and "|" in key:   # ключ другого сервера «ovh|…»
        name = key.split("|", 1)[0]
        server = next((lab for lab, sid in labels.items() if sid == name and lab != name), name)
    cat = category(kind, head)
    lk = links(markup)
    return {"head": head, "text": text, "server": server, "srv": labels.get(server, "") if server else "",
            "cat": cat, "open": target(cat, kind, head, key), "key": (key or "")[:200],
            "links": json.dumps(lk, ensure_ascii=False) if lk else ""}


def dead(status: int, data: dict) -> bool:
    """Токен устройства больше не действует (приложение удалено, данные стёрты) — забыть его."""
    err = data.get("error") or {}
    details = json.dumps(err.get("details") or [])
    return status == 404 or "UNREGISTERED" in details or (status == 400 and "registration token" in
                                                            str(err.get("message", "")).lower())


def devices(value=None) -> list[dict]:
    value = CFG.get("api_devices") if value is None else value
    return [d for d in (value or []) if isinstance(d, dict) and d.get("hash") and d.get("name")]


def change_devices(fn) -> None:
    """Изменить записи устройств: fn(запись) → новая запись или None (убрать). Под блокировкой настроек: новый
    токен Firebase, отметка пути и отзыв устройства приходят из разных потоков и не должны затирать друг друга."""
    S.update("api_devices", lambda cur: [x for x in (fn(d) for d in devices(cur or [])) if x])


def targets() -> list[dict]:
    return [d for d in devices() if d.get("fcm")]


def mode(d: dict) -> str:
    """Какие сообщения устройство хочет получать: all — все, alerts — только тревоги (без отчётов и сводок)."""
    m = d.get("push_mode")
    return m if m in MODES else "all"


def set_mode(name: str, m: str) -> bool:
    if m not in MODES:
        return False
    change_devices(lambda d: {**d, "push_mode": m} if d["name"] == name else d)
    return True


def send_all(text: str, silent: bool, now: float | None = None, kind: str = "alert", key: str | None = None,
             markup=None, only: list[str] | None = None, failed: list[str] | None = None, probe: str = "") -> int:
    """Разослать push всем устройствам с токеном FCM. Не тревоги (kind=info или вид из INFO_CATS: отчёт,
    сводка, итог действия) не уходят устройствам с режимом «только тревоги». Возвращает, сколько ушло.
    only — лишь эти устройства; failed — сюда складываются имена тех, кому стоит повторить (временный сбой).
    probe — метка проверки из приложения («Проверить push»). Блокирующая — из потока."""
    c = conf()
    failed = [] if failed is None else failed
    devs = [d for d in targets() if (not is_info(kind) or mode(d) == "all") and (only is None or d["name"] in only)]
    if c is None or not devs or not available():
        return 0
    now = now or time.time()
    title, body = plain(text)
    if not title:
        return 0
    extra = extras(title, body, kind, key, markup)
    if probe:
        extra["probe"] = probe
    try:
        sa = _load(str(c["service_account"]))
        project = sa.get("project_id") or options().get("project_id")
        token = access_token(sa, now)
    except (OSError, ValueError, KeyError, AttributeError, PushError) as e:
        if isinstance(e, PushError) and e.temporary:
            log.warning("Push не отправлен: %s", e)
            failed.extend(d["name"] for d in devs)
            return 0
        log.error("Push не отправлен: %s", e)
        return 0
    sent, gone = 0, {}
    for d in devs:
        try:
            status, data = http("POST", FCM_URL.format(project=project),
                                {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                                json.dumps(message(d["fcm"], title, body, silent, now, extra)).encode())
        except PushError as e:
            log.warning("Push на «%s» не ушёл: %s", d["name"], e)
            failed.append(d["name"])
            continue
        if status == 200:
            sent += 1
        elif dead(status, data):
            gone[d["name"]] = d["fcm"]
        else:
            if status == 401:
                _TOKEN.clear()
            if status == 401 or is_temporary(status):
                failed.append(d["name"])
            log.warning("Push на «%s»: HTTP %s %s", d["name"], status, (data.get("error") or {}).get("message", ""))
    if gone:
        log.info("Push: токены устройств %s больше не действуют — забыты", ", ".join(gone))
        forget_tokens(gone)
    return sent


def forget_tokens(dead_tokens: dict[str, str]) -> None:
    """{устройство: мёртвый токен}. Если телефон, пока шла отправка, прислал новый токен, его не трогаем."""
    change_devices(lambda d: {k: v for k, v in d.items() if k != "fcm"}
                   if d.get("fcm") and dead_tokens.get(d["name"]) == d["fcm"] else d)


def register(name: str, fcm: str) -> bool:
    """Токен FCM устройства (пустой — выключить push). Тот же токен у другого устройства снимается."""
    fcm = fcm.strip()
    if fcm and not TOKEN_RE.match(fcm):
        return False

    def one(d: dict) -> dict:
        if d["name"] == name or (fcm and d.get("fcm") == fcm):
            d = {k: v for k, v in d.items() if k != "fcm"}
            if fcm and d["name"] == name:
                d["fcm"] = fcm
        return d
    change_devices(one)
    return True


def _safe_send(text: str, silent: bool, now: float, kind: str, key: str | None, markup,
               only: list[str] | None) -> list[str]:
    """Одна попытка; возвращает имена устройств, которым нужно повторить."""
    failed: list[str] = []
    try:
        send_all(text, silent, now, kind=kind, key=key, markup=markup, only=only, failed=failed)
    except Exception:
        log.exception("Push: сбой отправки")
    return failed


async def _send_retry(text: str, silent: bool, kind: str, key: str | None, markup) -> None:
    """Отправка с повторами. Паузы — здесь, а не в потоке: иначе при сбое Google кончились бы потоки бота.
    Время сообщения у повторов прежнее — по нему приложение не даёт опоздавшей тревоге заменить «✅»."""
    now, only = time.time(), None
    for delay in (*RETRY_DELAYS, None):
        only = await asyncio.to_thread(_safe_send, text, silent, now, kind, key, markup, only)
        if not only:
            return
        if delay is None:
            log.warning("Push: на %s не ушло, попытки кончились", ", ".join(only))
            return
        await asyncio.sleep(delay)


def notify(text: str, silent: bool = False, kind: str = "alert", key: str | None = None, markup=None) -> None:
    """Из tgcore.broadcast: отправить в фоне, Telegram не ждёт."""
    if conf() is None or not targets():
        return
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(_send_retry(text, silent, kind, key, markup))
    except RuntimeError:
        return
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)

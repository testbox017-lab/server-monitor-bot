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
TIMEOUT = 15
TITLE_MAX = 120
BODY_MAX = 1500          # FCM принимает до 4 КБ данных на сообщение
TTL = "86400s"           # телефон был без сети — доставить в течение суток
TOKEN_RE = re.compile(r"^[\w\-:.]{20,4096}$")

_TOKEN: dict = {}        # кэш access token: {"value", "exp"}
_FILES: dict = {}        # путь → (mtime, разобранный JSON)
TASKS: set = set()


class PushError(Exception):
    pass


MODES = ("all", "alerts")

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


def options() -> dict | None:
    """Настройки Firebase для приложения или None, если push не настроен."""
    c = conf()
    if c is None or not available():
        return None
    try:
        return app_options(_load(str(c["google_services"])))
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
        raise PushError(f"network: {getattr(e, 'reason', e)}") from None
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
        raise PushError(f"Google OAuth: HTTP {status} {data.get('error', '')}".strip())
    _TOKEN.update(value=data["access_token"], exp=now + int(data.get("expires_in") or 3600),
                  email=sa.get("client_email"))
    return _TOKEN["value"]


def plain(text: str) -> tuple[str, str]:
    """HTML-сообщение бота → заголовок (первая строка) и текст уведомления."""
    t = re.sub(r"<br\s*/?>", "\n", text or "")
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    lines = [ln.strip() for ln in t.split("\n") if ln.strip()]
    if not lines:
        return "", ""
    title = lines[0][:TITLE_MAX]
    body = "\n".join(lines[1:])
    if len(body) > BODY_MAX:
        body = body[:BODY_MAX - 1] + "…"
    return title, body


def message(fcm: str, title: str, body: str, silent: bool, now: float) -> dict:
    # Только data: приложение само показывает уведомление (свой канал для тихих), и в фоне, и открытым.
    return {"message": {"token": fcm, "android": {"priority": "normal" if silent else "high", "ttl": TTL},
                        "data": {"title": title, "body": body, "silent": "1" if silent else "0",
                                 "ts": str(int(now))}}}


def dead(status: int, data: dict) -> bool:
    """Токен устройства больше не действует (приложение удалено, данные стёрты) — забыть его."""
    err = data.get("error") or {}
    details = json.dumps(err.get("details") or [])
    return status == 404 or "UNREGISTERED" in details or (status == 400 and "registration token" in
                                                            str(err.get("message", "")).lower())


def devices() -> list[dict]:
    return [d for d in (CFG.get("api_devices") or []) if isinstance(d, dict) and d.get("hash") and d.get("name")]


def targets() -> list[dict]:
    return [d for d in devices() if d.get("fcm")]


def mode(d: dict) -> str:
    """Какие сообщения устройство хочет получать: all — все, alerts — только тревоги (без отчётов и сводок)."""
    m = d.get("push_mode")
    return m if m in MODES else "all"


def set_mode(name: str, m: str) -> bool:
    if m not in MODES:
        return False
    S.set("api_devices", [({**d, "push_mode": m} if d["name"] == name else d) for d in devices()])
    return True


def send_all(text: str, silent: bool, now: float | None = None, kind: str = "alert") -> int:
    """Разослать push всем устройствам с токеном FCM. kind=info (отчёт, сводка, итог действия) не уходит
    устройствам с режимом «только тревоги». Возвращает, сколько ушло. Блокирующая — из потока."""
    c = conf()
    devs = [d for d in targets() if kind != "info" or mode(d) == "all"]
    if c is None or not devs or not available():
        return 0
    now = now or time.time()
    title, body = plain(text)
    if not title:
        return 0
    try:
        sa = _load(str(c["service_account"]))
        project = sa.get("project_id") or options().get("project_id")
        token = access_token(sa, now)
    except (OSError, ValueError, KeyError, AttributeError, PushError) as e:
        log.error("Push не отправлен: %s", e)
        return 0
    sent, gone = 0, []
    for d in devs:
        try:
            status, data = http("POST", FCM_URL.format(project=project),
                                {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                                json.dumps(message(d["fcm"], title, body, silent, now)).encode())
        except PushError as e:
            log.warning("Push на «%s» не ушёл: %s", d["name"], e)
            continue
        if status == 200:
            sent += 1
        elif dead(status, data):
            gone.append(d["name"])
        else:
            if status == 401:
                _TOKEN.clear()
            log.warning("Push на «%s»: HTTP %s %s", d["name"], status, (data.get("error") or {}).get("message", ""))
    if gone:
        log.info("Push: токены устройств %s больше не действуют — забыты", ", ".join(gone))
        set_token_many(gone, "")
    return sent


def set_token_many(names: list[str], fcm: str) -> None:
    out = []
    for d in devices():
        if d["name"] in names:
            d = {k: v for k, v in d.items() if k != "fcm"}
            if fcm:
                d["fcm"] = fcm
        out.append(d)
    S.set("api_devices", out)


def register(name: str, fcm: str) -> bool:
    """Токен FCM устройства (пустой — выключить push). Тот же токен у другого устройства снимается."""
    fcm = fcm.strip()
    if fcm and not TOKEN_RE.match(fcm):
        return False
    out = []
    for d in devices():
        if d["name"] == name or (fcm and d.get("fcm") == fcm):
            d = {k: v for k, v in d.items() if k != "fcm"}
            if fcm and d["name"] == name:
                d["fcm"] = fcm
        out.append(d)
    S.set("api_devices", out)
    return True


def _safe_send(text: str, silent: bool, kind: str = "alert") -> None:
    try:
        send_all(text, silent, kind=kind)
    except Exception:
        log.exception("Push: сбой отправки")


def notify(text: str, silent: bool = False, kind: str = "alert") -> None:
    """Из tgcore.broadcast: отправить в фоне, Telegram не ждёт."""
    if conf() is None or not targets():
        return
    try:
        task = asyncio.get_running_loop().create_task(asyncio.to_thread(_safe_send, text, silent, kind))
    except RuntimeError:
        return
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)

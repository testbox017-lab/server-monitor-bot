"""Тест скорости сервера: пинг, загрузка и отдача (только стандартная библиотека).

Цель — speed.cloudflare.com (пинг, загрузка и отдача) или https-адрес большого тестового файла
(пинг и загрузка; отдачу такие сайты не принимают). Список целей — speed_targets в config.yaml.
Функции parse_url и measure_speed слово в слово скопированы в deploy/monitor-agent (агент другого сервера —
один файл без зависимостей); тест сравнивает их исходники, поэтому менять обе копии вместе.
Трафик за тест: не больше 100 МБ загрузки и 40 МБ отдачи; на медленном канале каждая часть
останавливается через 10 секунд.
"""
from __future__ import annotations

import http.client
import os
import re
import socket
import threading
import time

SPEED_HOST = "speed.cloudflare.com"
URL_RE = re.compile(r"^https://([A-Za-z0-9.-]{1,253})(?::(\d{1,5}))?(/[A-Za-z0-9._~/%+=&?-]{0,300})?$")
DEFAULT_TARGETS = [  # цели после Cloudflare, если в config.yaml нет своего speed_targets
    {"name": "Hetzner FSN", "url": "https://fsn1-speed.hetzner.com/100MB.bin"},
    {"name": "Hetzner NBG", "url": "https://nbg1-speed.hetzner.com/100MB.bin"},
    {"name": "Hetzner HEL", "url": "https://hel1-speed.hetzner.com/100MB.bin"},
    {"name": "OVH", "url": "https://proof.ovh.net/files/100Mb.dat"},
]


def parse_url(url: str) -> tuple[str, int, str] | None:
    """(хост, порт, путь) из https-адреса цели; None — адрес не подходит (только https, без пробелов и кавычек)."""
    m = URL_RE.match(url or "")
    if not m or ".." in m.group(1) or (m.group(2) and not 0 < int(m.group(2)) < 65536):
        return None
    return m.group(1), int(m.group(2) or 443), m.group(3) or "/"


def measure_speed(url: str | None = None, down_total: int = 100_000_000, up_total: int = 40_000_000,
                  chunk: int = 10_000_000, streams: int = 4, max_s: float = 10.0, pings: int = 7,
                  conn=None, tcp=None, clock=time.monotonic) -> dict:
    """{"host", "ping_ms", "jitter_ms", "down_bps", "up_bps", "down_bytes", "up_bytes", "colo"} или {"error": …}.

    url None — speed.cloudflare.com: загрузка /__down, отдача /__up, точка Cloudflare из cf-ray. Иначе url —
    https-адрес тестового файла: только загрузка (up_bps None). Пинг — медиана времени TCP-соединения (pings
    раз, это одно касание туда-обратно, как у ping). Загрузка и отдача — streams параллельных соединений,
    которые вместе берут не больше down_total/up_total байт и не дольше max_s; скорость = байты / время от
    общего старта до конца последнего соединения (TLS-рукопожатие не в счёт).
    conn(host, port) и tcp(host, port) — для тестов; по умолчанию HTTPSConnection и socket.create_connection."""
    if url is None:
        host, port, path = SPEED_HOST, 443, None
    else:
        parsed = parse_url(url)
        if parsed is None:
            return {"error": "bad url", "host": str(url)[:100]}
        host, port, path = parsed
    conn = conn or (lambda h, p: http.client.HTTPSConnection(h, p, timeout=30))
    tcp = tcp or (lambda h, p: socket.create_connection((h, p), timeout=10).close())
    hdrs = {"User-Agent": "monitor-bot-speedtest"}
    res = {"host": host, "colo": None}
    rtts = []
    try:
        for _i in range(pings):
            t = clock()
            tcp(host, port)
            rtts.append((clock() - t) * 1000)
        if path is None:  # точка Cloudflare и что сервис отвечает
            c = conn(host, port)
            try:
                c.request("GET", "/__down?bytes=0", headers=hdrs)
                r = c.getresponse()
                r.read()
            finally:
                c.close()
            if r.status != 200:
                return {"error": f"HTTP {r.status}", "host": host}
            ray = r.getheader("cf-ray") or ""
            res["colo"] = ray.rsplit("-", 1)[1] if "-" in ray else None
    except (OSError, http.client.HTTPException) as e:
        return {"error": str(e) or type(e).__name__, "host": host}
    rtts.sort()
    res["ping_ms"] = round(rtts[len(rtts) // 2], 1)
    res["jitter_ms"] = round(sum(abs(a - b) for a, b in zip(rtts, rtts[1:])) / max(1, len(rtts) - 1), 1)
    body = os.urandom(1 << 20) * (chunk // (1 << 20) + 1)   # случайные байты: не сжимаются по пути

    def run(kind: str, total: int) -> tuple[int, float, str | None]:
        lock = threading.Lock()
        state = {"left": total, "bytes": 0, "end": 0.0, "err": None, "t0": 0.0}
        conns = []
        for _i in range(streams):  # соединения открываются до старта, рукопожатие не входит во время
            try:
                cc = conn(host, port)
                cc.connect()
                conns.append(cc)
            except (OSError, http.client.HTTPException) as e:
                state["err"] = str(e) or type(e).__name__
        if not conns:
            return 0, 0.0, state["err"]
        start = threading.Barrier(len(conns), action=lambda: state.__setitem__("t0", clock()))

        def take(n: int) -> int:
            """Сколько байт ещё можно взять (0 — хватит: набрали total или вышло время)."""
            with lock:
                n = min(n, state["left"])
                if n <= 0 or clock() - state["t0"] >= max_s:
                    return 0
                state["left"] -= n
                return n

        def done(n: int) -> None:
            with lock:
                state["bytes"] += n
                state["end"] = max(state["end"], clock())

        def worker(cc) -> None:
            try:
                start.wait()
                while True:
                    if kind == "up":
                        n = take(chunk)
                        if not n:
                            return
                        cc.request("POST", f"/__up?bytes={n}", body=body[:n],
                                   headers={**hdrs, "Content-Type": "application/octet-stream"})
                        r = cc.getresponse()
                        r.read()
                        if r.status != 200:
                            raise http.client.HTTPException(f"HTTP {r.status}")
                        done(n)
                        continue
                    cc.request("GET", path or f"/__down?bytes={chunk}", headers=hdrs)
                    r = cc.getresponse()
                    if r.status != 200:
                        raise http.client.HTTPException(f"HTTP {r.status}")
                    while True:
                        n = take(1 << 18)
                        if not n:
                            return  # недочитанный ответ: соединение просто закрывается
                        b = r.read(n)
                        done(len(b))
                        if len(b) < n:
                            with lock:
                                state["left"] += n - len(b)
                            break  # файл кончился — следующий запрос
            except (OSError, http.client.HTTPException, threading.BrokenBarrierError) as e:
                with lock:
                    state["err"] = state["err"] or (str(e) or type(e).__name__)
            finally:
                cc.close()

        threads = [threading.Thread(target=worker, args=(cc,), daemon=True) for cc in conns]
        for t in threads:
            t.start()
        for t in threads:
            t.join(max_s + 60)
        secs = state["end"] - state["t0"] if state["end"] else 0.0
        return state["bytes"], secs, state["err"]

    for kind, total in (("down", down_total), ("up", up_total if path is None else 0)):
        n, secs, err = run(kind, total) if total else (0, 0.0, None)
        res[f"{kind}_bytes"] = n
        res[f"{kind}_bps"] = round(n * 8 / secs) if n and secs > 0 else None
        if err and not n:
            res[f"{kind}_error"] = err
    return res



# ---------- Для бота: цели, запуск на своём или другом сервере и текст результата ----------

RUNNING: set[str] = set()   # имена серверов, где тест идёт сейчас ("" — свой)
_RUN_LOCK = threading.Lock()


def targets(cfg: dict) -> list[dict]:
    """Цели по порядку кнопок: 0 — Cloudflare (url None), дальше speed_targets из config.yaml или DEFAULT_TARGETS.
    Записи с неверным адресом пропускаются."""
    own = cfg.get("speed_targets")
    lst = own if isinstance(own, list) else DEFAULT_TARGETS
    out = [{"name": "Cloudflare", "url": None}]
    for t in lst:
        if isinstance(t, dict) and parse_url(str(t.get("url") or "")):
            out.append({"name": str(t.get("name") or parse_url(t["url"])[0])[:30], "url": str(t["url"])})
    return out


def mbit(bps) -> str:
    from i18n import _
    if not bps:
        return "—"
    v = bps / 1e6
    return _('{v} Мбит/с', v=f"{v:.0f}" if v >= 100 else f"{v:.1f}")


def run(name: str = "", url: str | None = None) -> tuple[dict | None, str]:
    """Тест на своём сервере ("") или через агента другого: (результат, ошибка). Блокирующая, ~30 с."""
    import json

    import remote
    from i18n import _
    with _RUN_LOCK:
        if name in RUNNING:
            return None, _('тест уже идёт, подождите')
        RUNNING.add(name)
    try:
        if not name:
            res = measure_speed(url)
        else:
            srv = remote.server(name)
            if srv is None:
                return None, _('Сервера {name} нет в remote_servers', name=name)
            if url is not None and parse_url(url) is None:
                return None, _('неверная цель: {target}', target=url)
            ok, out = remote.run_agent(srv, ["speedtest"] + ([url] if url else []), timeout=150)
            if not ok:
                return None, _('тест уже идёт, подождите') if out == "busy" else remote.agent_error(out)
            try:
                res = json.loads(out)
            except ValueError:
                return None, out[:300]
        if res.get("error"):
            return None, _('{host} не ответил: {err}', host=res.get("host") or SPEED_HOST, err=res["error"])
        return res, ""
    finally:
        with _RUN_LOCK:
            RUNNING.discard(name)


def result_text(title: str, res: dict | None, err: str = "", target: str = "") -> str:
    """Сообщение с результатом теста (HTML)."""
    import html

    import checks
    from i18n import _
    head = _('🚀 <b>Скорость · {name}</b>', name=html.escape(title))
    if target:
        head += f" → {html.escape(target)}"
    if res is None:
        return head + "\n❌ " + html.escape(err)
    where = res.get("host") or SPEED_HOST
    if res.get("colo"):
        where += f" ({res['colo']})"
    lines = [head, _('До {where}', where=html.escape(where)),
             _('📶 Пинг: {ping} мс (разброс {jit} мс)', ping=res.get("ping_ms"), jit=res.get("jitter_ms"))]
    kinds = [("down", _('⬇️ Загрузка'))]
    if res.get("up_bps") or res.get("up_bytes") or res.get("up_error"):
        kinds.append(("up", _('⬆️ Отдача')))
    for kind, label in kinds:
        val = mbit(res.get(f"{kind}_bps"))
        if res.get(f"{kind}_error"):
            val += " ❌ " + html.escape(str(res[f"{kind}_error"])[:100])
        lines.append(f"{label}: {val}")
    if len(kinds) == 1:
        lines.append(_('⬆️ Отдачу меряет только Cloudflare'))
    used = (res.get("down_bytes") or 0) + (res.get("up_bytes") or 0)
    lines.append(_('Трафик теста: {size}', size=checks.fmt_bytes(used)))
    return "\n".join(lines)

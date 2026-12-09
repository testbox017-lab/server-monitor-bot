"""Тест скорости сервера: пинг, загрузка и отдача до speed.cloudflare.com (только стандартная библиотека).

Функция measure_speed слово в слово скопирована в deploy/monitor-agent (агент другого сервера — один файл
без зависимостей); тест сравнивает их исходники, поэтому менять обе копии вместе.
Трафик за тест: не больше 100 МБ загрузки и 40 МБ отдачи; на медленном канале каждая часть
останавливается через 10 секунд.
"""
from __future__ import annotations

import http.client
import os
import threading
import time

SPEED_HOST = "speed.cloudflare.com"


def measure_speed(host: str = SPEED_HOST, down_total: int = 100_000_000, up_total: int = 40_000_000,
                  chunk: int = 10_000_000, streams: int = 4, max_s: float = 10.0, pings: int = 8,
                  conn=None, clock=time.monotonic) -> dict:
    """{"ping_ms", "jitter_ms", "down_bps", "up_bps", "down_bytes", "up_bytes", "colo"} или {"error": …}.

    Пинг — время запроса нулевой длины по уже открытому соединению (без времени обработки на стороне
    Cloudflare из Server-Timing), медиана из pings. Загрузка и отдача — streams параллельных соединений,
    каждое повторяет запросы по chunk байт, пока вместе не наберут down_total/up_total или не пройдёт max_s;
    скорость = байты / время от общего старта до конца последнего соединения (TLS-рукопожатие не в счёт).
    conn — фабрика соединений (для тестов), по умолчанию HTTPSConnection."""
    conn = conn or (lambda: http.client.HTTPSConnection(host, timeout=30))
    hdrs = {"User-Agent": "monitor-bot-speedtest"}

    def server_ms(resp) -> float:
        for part in (resp.getheader("Server-Timing") or "").split(","):
            name, _sep, rest = part.strip().partition(";")
            if name == "cfReqDur" and "dur=" in rest:
                try:
                    return float(rest.split("dur=", 1)[1].split(";")[0])
                except ValueError:
                    return 0.0
        return 0.0

    def drain(resp) -> int:
        n = 0
        while True:
            b = resp.read(1 << 18)
            if not b:
                return n
            n += len(b)

    res = {"host": host}
    rtts, colo, c = [], None, None
    try:
        c = conn()
        for _i in range(pings + 1):  # первый запрос открывает соединение — не считается
            t = clock()
            c.request("GET", "/__down?bytes=0", headers=hdrs)
            r = c.getresponse()
            drain(r)
            dt = (clock() - t) * 1000
            if r.status != 200:
                return {"error": f"HTTP {r.status}", "host": host}
            ray = r.getheader("cf-ray") or ""
            colo = colo or (ray.rsplit("-", 1)[1] if "-" in ray else None)
            if _i:
                rtts.append(max(0.0, dt - server_ms(r)))
    except (OSError, http.client.HTTPException) as e:
        return {"error": str(e) or type(e).__name__, "host": host}
    finally:
        if c is not None:
            c.close()
    rtts.sort()
    res["ping_ms"] = round(rtts[len(rtts) // 2], 1)
    res["jitter_ms"] = round(sum(abs(a - b) for a, b in zip(rtts, rtts[1:])) / max(1, len(rtts) - 1), 1)
    res["colo"] = colo
    body = os.urandom(1 << 20) * (chunk // (1 << 20) + 1)   # случайные байты: не сжимаются по пути

    def run(kind: str, total: int) -> tuple[int, float, str | None]:
        lock = threading.Lock()
        state = {"left": total, "bytes": 0, "end": 0.0, "err": None, "t0": 0.0}
        conns = []
        for _i in range(streams):  # соединения открываются до старта, рукопожатие не входит во время
            try:
                cc = conn()
                cc.connect()
                conns.append(cc)
            except (OSError, http.client.HTTPException) as e:
                state["err"] = str(e) or type(e).__name__
        if not conns:
            return 0, 0.0, state["err"]
        start = threading.Barrier(len(conns), action=lambda: state.__setitem__("t0", clock()))

        def worker(cc) -> None:
            try:
                start.wait()
                while True:
                    with lock:
                        n = min(chunk, state["left"])
                        if n <= 0 or clock() - state["t0"] >= max_s:
                            return
                        state["left"] -= n
                    if kind == "down":
                        cc.request("GET", f"/__down?bytes={n}", headers=hdrs)
                        r = cc.getresponse()
                        got = drain(r)
                    else:
                        cc.request("POST", f"/__up?bytes={n}", body=body[:n],
                                   headers={**hdrs, "Content-Type": "application/octet-stream"})
                        r = cc.getresponse()
                        drain(r)
                        got = n
                    if r.status != 200:
                        raise http.client.HTTPException(f"HTTP {r.status}")
                    with lock:
                        state["bytes"] += got
                        state["end"] = max(state["end"], clock())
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

    for kind, total in (("down", down_total), ("up", up_total)):
        n, secs, err = run(kind, total)
        res[f"{kind}_bytes"] = n
        res[f"{kind}_bps"] = round(n * 8 / secs) if n and secs > 0 else None
        if err and not n:
            res[f"{kind}_error"] = err
    return res


# ---------- Для бота: запуск на своём или другом сервере и текст результата ----------

RUNNING: set[str] = set()   # имена серверов, где тест идёт сейчас ("" — свой)
_RUN_LOCK = threading.Lock()


def mbit(bps) -> str:
    from i18n import _
    if not bps:
        return "—"
    v = bps / 1e6
    return _('{v} Мбит/с', v=f"{v:.0f}" if v >= 100 else f"{v:.1f}")


def run(name: str = "") -> tuple[dict | None, str]:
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
            res = measure_speed()
        else:
            srv = remote.server(name)
            if srv is None:
                return None, _('Сервера {name} нет в remote_servers', name=name)
            ok, out = remote.run_agent(srv, ["speedtest"], timeout=150)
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


def result_text(title: str, res: dict | None, err: str = "") -> str:
    """Сообщение с результатом теста (HTML)."""
    import html

    import checks
    from i18n import _
    head = _('🚀 <b>Скорость · {name}</b>', name=html.escape(title))
    if res is None:
        return head + "\n❌ " + html.escape(err)
    where = res.get("host") or SPEED_HOST
    if res.get("colo"):
        where += f" ({res['colo']})"
    lines = [head, _('До {where}', where=html.escape(where)),
             _('📶 Пинг: {ping} мс (разброс {jit} мс)', ping=res.get("ping_ms"), jit=res.get("jitter_ms"))]
    for kind, label in (("down", _('⬇️ Загрузка')), ("up", _('⬆️ Отдача'))):
        val = mbit(res.get(f"{kind}_bps"))
        if res.get(f"{kind}_error"):
            val += " ❌ " + html.escape(str(res[f"{kind}_error"])[:100])
        lines.append(f"{label}: {val}")
    used = (res.get("down_bytes") or 0) + (res.get("up_bytes") or 0)
    lines.append(_('Трафик теста: {size}', size=checks.fmt_bytes(used)))
    return "\n".join(lines)

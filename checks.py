"""Сбор метрик сервера и логика алертов. Работает на Linux и Windows."""
from __future__ import annotations

import fnmatch
import html
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psutil

import errdigest
import smart
from i18n import _

IS_WINDOWS = platform.system() == "Windows"
_save_lock = threading.RLock()
LAST_SAMPLE: dict | None = None  # последний снимок из evaluate(), бот пишет его в историю


# ---------- Метрики ----------

def fmt_bytes(n: float) -> str:
    for unit in (_('Б'), _('КБ'), _('МБ'), _('ГБ'), _('ТБ')):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return _('{n:.1f} ПБ', n=n)


def fmt_duration(sec: float) -> str:
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, __ = divmod(sec, 60)
    parts = []
    if d:
        parts.append(_('{d} д', d=d))
    if h or d:
        parts.append(_('{h} ч', h=h))
    parts.append(_('{m} мин', m=m))
    return " ".join(parts)


def disk_paths(cfg_disks: list[str] | None) -> list[str]:
    if cfg_disks:
        return cfg_disks
    return real_disks(psutil.disk_partitions(all=False))


def real_disks(parts) -> list[str]:
    """Точки монтирования настоящих дисков, по одной на устройство. Песочница systemd (ProtectSystem,
    ReadWritePaths) подключает папки того же диска отдельно (/var, /opt, /etc/ufw…) — это один диск, берём
    самую короткую точку. /boot/efi не показываем, как и агент другого сервера."""
    best: dict[str, str] = {}
    for p in parts:
        if IS_WINDOWS and ("cdrom" in p.opts or not p.fstype):
            continue
        if p.fstype in ("squashfs", "tmpfs", "devtmpfs", "overlay"):
            continue
        if not IS_WINDOWS and p.mountpoint.startswith(("/boot/efi", "/snap/")):
            continue
        dev = p.device or p.mountpoint
        cur = best.get(dev)
        if cur is None or (len(p.mountpoint), p.mountpoint) < (len(cur), cur):
            best[dev] = p.mountpoint
    return sorted(set(best.values()))


def host_name(cfg: dict) -> str:
    """Имя сервера в сообщениях: server_name из config.yaml, иначе hostname системы."""
    return str(cfg.get("server_name") or "").strip() or platform.node()


def valid_server_name(name: str, max_len: int = 64) -> bool:
    """Имя для подписи сообщений: буквы, цифры, пробел, . _ - ( ). Без HTML и спецсимволов графика."""
    return 0 < len(name) <= max_len and all(c.isalnum() or c in " ._-()" for c in name)


_cpu_lock = threading.Lock()
_cpu_mark = [0.0]  # monotonic последнего замера CPU (psutil считает от прошлого вызова)


def cpu_percent(fast: bool = False) -> float:
    """Загрузка CPU. fast: без ожидания — среднее с прошлого замера (минутная проверка делает его каждую минуту);
    если прошлый замер был меньше секунды назад, ждём секунду, иначе цифра будет случайной."""
    with _cpu_lock:
        quick = fast and time.monotonic() - _cpu_mark[0] >= 1
        val = psutil.cpu_percent(interval=None if quick else 1)
        _cpu_mark[0] = time.monotonic()
    return val


def collect(cfg: dict, fast: bool = False) -> dict:
    """Снимок текущего состояния сервера. fast — для карточки: CPU без секундного ожидания."""
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    disks = {}
    for path in disk_paths(cfg.get("disks")):
        try:
            disks[path] = psutil.disk_usage(path)
        except (PermissionError, FileNotFoundError, OSError):
            continue
    try:
        load = psutil.getloadavg()
    except (AttributeError, OSError):
        load = None
    temps = {}
    if hasattr(psutil, "sensors_temperatures"):
        try:
            for name, entries in (psutil.sensors_temperatures() or {}).items():
                for e in entries:
                    if e.current:
                        temps[f"{name}/{e.label or 'temp'}"] = e.current
        except Exception:
            pass
    net = psutil.net_io_counters()
    return {
        "host": host_name(cfg),
        "os": f"{platform.system()} {platform.release()}",
        "cpu": cpu_percent(fast),
        "cpu_count": psutil.cpu_count(),
        "load": load,
        "ram": vm,
        "swap": sw,
        "disks": disks,
        "temps": temps,
        "net": net,
        "uptime": time.time() - psutil.boot_time(),
    }


def status_text(cfg: dict, state: "AlertState | None" = None, banned_fn=None, ports_fn=None,
                now: float | None = None) -> str:
    """Карточка своего сервера. С state показывает то же, что карточка другого сервера (remote.server_text):
    службы, неудачные входы по SSH за час, блокировки бота и открытые наружу порты."""
    s = collect(cfg, fast=True)
    lines = [
        f"🖥 <b>{s['host']}</b> ({s['os']})",
        _('⏱ Аптайм: {fmt_duration}', fmt_duration=fmt_duration(s['uptime'])),
        _('🧠 CPU: {cpu:.0f}% ({cpu_count} ядер)', cpu=s['cpu'], cpu_count=s['cpu_count']),
    ]
    if s["load"]:
        lines.append("📈 Load avg: " + " / ".join(f"{x:.2f}" for x in s["load"]))
    r = s["ram"]
    lines.append(_('💾 RAM: {percent:.0f}% ({fmt_bytes} из {fmt_bytes2})',
                   percent=r.percent, fmt_bytes=fmt_bytes(r.used), fmt_bytes2=fmt_bytes(r.total)))
    if s["swap"].total:
        lines.append(f"🔁 Swap: {s['swap'].percent:.0f}%")
    for path, d in s["disks"].items():
        lines.append(_('🗄 Диск {path}: {percent:.0f}% (свободно {fmt_bytes})',
                       path=path, percent=d.percent, fmt_bytes=fmt_bytes(d.free)))
    for name, t in list(s["temps"].items())[:4]:
        lines.append(f"🌡 {name}: {t:.0f}°C")
    lines.append(_('🌐 Сеть: ↓ {fmt_bytes} ↑ {fmt_bytes2}',
                   fmt_bytes=fmt_bytes(s['net'].bytes_recv), fmt_bytes2=fmt_bytes(s['net'].bytes_sent)))
    if state is not None:
        for svc in cfg.get("services", []) or []:
            st = service_state(svc)
            lines.append(_('{icon} служба {escape}: {escape2}', icon="✅" if st == "running" else "❌",
                           escape=html.escape(svc), escape2=html.escape(st)))
    lines += container_lines(local_containers())
    if cfg.get("update_alerts", True):
        import pkgupdates
        lines += pkgupdates.status_lines()
    if state is not None:
        lines += security_lines(state, banned_fn, ports_fn, now or time.time())
    return "\n".join(lines)


def local_containers() -> dict[str, dict]:
    """{имя: {state, health, cpu, mem}} для карточки своего сервера — в том же виде, что отдаёт агент."""
    states = container_states()
    stats = {n: (cpu, mem) for n, cpu, mem in container_stats()}
    if states is None:  # docker ps не ответил — хотя бы то, что знает docker stats
        states = {n: "running" for n in stats}
    info = container_info(list(states))
    out = {}
    for n, st in states.items():
        item = {"state": st, "health": (info.get(n) or {}).get("health") or ""}
        if n in stats:
            item["cpu"], item["mem"] = stats[n]
        out[n] = item
    return out


def container_lines(ctrs: dict | None) -> list[str]:
    """Строки «🐳 Контейнеры» для карточек всех серверов: состояние, healthcheck и, если известны, CPU и RAM."""
    if not ctrs:
        return []
    lines = [_('🐳 Контейнеры:')]
    for name in sorted(ctrs):
        i = ctrs[name] or {}
        st = str(i.get("state") or "not-found")
        ok = st == "running" and i.get("health") != "unhealthy"
        text = st + (f", {i['health']}" if i.get("health") else "")
        if i.get("cpu") or i.get("mem"):
            text += f" · CPU {i.get('cpu') or '?'}, RAM {i.get('mem') or '?'}"
        lines.append(f"  {'✅' if ok else '❌'} {html.escape(name)}: {html.escape(text)}")
    return lines


def security_lines(state: "AlertState", banned_fn=None, ports_fn=None, now: float = 0.0) -> list[str]:
    """Строки безопасности для карточки своего сервера, в том же порядке, что у другого сервера."""
    import security
    lines = [_('🛡 Неудачных входов по SSH за час: {n}',
               n=sum(x[2] for x in state.ssh_failed if now - x[0] < 3600))]
    ips = banned_fn() if banned_fn else None
    if ips is not None:  # None: помощника нет или он не ответил, строку не показываем
        auto = sum(1 for ip in ips if ip in state.autobans)
        lines.append(_('🚫 Заблокировано ботом: {n} (автобан {auto}, вручную {manual})',
                       n=len(ips), auto=auto, manual=len(ips) - auto))
    ports = (ports_fn or security.listening_ports)()
    return lines + port_lines(ports)


def port_lines(ports) -> list[str]:
    """Строки о портах по группам. Список без групп (агент старше v18) — одной строкой, как раньше."""
    if not ports:
        return []
    if not isinstance(ports, dict):
        return [_('🚪 Порты наружу: {ports}', ports=html.escape(", ".join(sort_ports(ports))))]
    by = {z: html.escape(", ".join(sort_ports(p for p, v in ports.items() if v == z))) for z in ("tailscale", "service")}
    public = html.escape(", ".join(sort_ports(p for p, v in ports.items() if v not in by)))
    lines = [_('🚪 Порты из интернета: {ports}', ports=public or _('нет'))]
    if by["tailscale"]:
        lines.append(_('🔒 Только через Tailscale: {ports}', ports=by["tailscale"]))
    if by["service"]:
        lines.append(_('⚙️ Служебные порты: {ports}', ports=by["service"]))
    return lines


def sort_ports(ports) -> list[str]:
    """tcp/22, tcp/443, udp/68: сначала по протоколу, потом по номеру."""
    def key(p: str):
        proto, __, num = p.partition("/")
        return proto, int(num) if num.isdigit() else 0, num
    return sorted(ports, key=key)


def top_rows(n: int = 10, by: str = "cpu") -> list[tuple[float, float, int, str]]:
    """[(CPU %, RAM %, PID, имя)] — самые нагружающие процессы. Замер — секунда."""
    procs = list(psutil.process_iter(["pid", "name", "memory_percent"]))
    for p in procs:  # первый вызов cpu_percent всегда 0, поэтому замеряем за интервал
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(1)
    rows = []
    for p in procs:
        try:
            rows.append((p.cpu_percent(None), p.info["memory_percent"] or 0, p.info["pid"], p.info["name"] or "?"))
        except psutil.Error:
            continue
    key = 0 if by == "cpu" else 1
    rows.sort(key=lambda r: r[key], reverse=True)
    return rows[:n]


def top_processes(n: int = 10, by: str = "cpu", rows: list | None = None) -> str:
    rows = top_rows(n, by) if rows is None else rows
    title = "CPU" if by == "cpu" else "RAM"
    out = [_('🔝 <b>Топ-{n} процессов по {title}</b>', n=n, title=title), _('<pre>  CPU%  RAM%    PID  Имя')]
    for cpu, mem, pid, name in rows[:n]:
        out.append(f"{cpu:6.1f} {mem:5.1f} {pid:6d}  {html.escape(name[:28])}")
    out.append("</pre>")
    return "\n".join(out)


# ---------- Процессы и службы ----------

def process_running(pattern: str) -> int:
    """Количество процессов, у которых имя или командная строка содержит pattern."""
    pat = pattern.lower()
    count = 0
    me = os.getpid()
    for p in psutil.process_iter(["name", "cmdline"]):
        if p.pid == me:
            continue
        try:
            name = (p.info["name"] or "").lower()
            cmd = " ".join(p.info["cmdline"] or []).lower()
        except psutil.Error:
            continue
        if pat == name or pat in cmd or name == pat + ".exe":
            count += 1
    return count


TRANSITIONAL_STATES = ("activating", "deactivating", "reloading", "refreshing",
                       "start_pending", "stop_pending", "continue_pending", "pause_pending")
SETTLE_TRIES, SETTLE_PAUSE = 3, 2.0  # служба в переходном состоянии: до 3 перепроверок через 2 с


def service_state(name: str, settle: bool = False) -> str:
    """'running' / 'stopped' / 'unknown' и т.п.
    settle=True: если служба как раз перезапускается (deactivating → activating, обычно 1–2 с),
    подождать и спросить ещё раз, чтобы обновление не выглядело падением. Застрявшая в activating
    служба (цикл падений с автоперезапуском) после перепроверок всё равно считается неработающей."""
    st = _service_state_once(name)
    for _i in range(SETTLE_TRIES if settle else 0):
        if st not in TRANSITIONAL_STATES:
            break
        time.sleep(SETTLE_PAUSE)
        st = _service_state_once(name)
    return st


def _service_state_once(name: str) -> str:
    if IS_WINDOWS:
        try:
            return psutil.win_service_get(name).status()
        except Exception:
            return "not found"
    if shutil.which("systemctl"):
        try:  # без таймаута подвисший systemd остановил бы все проверки навсегда
            r = subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            return "unknown"
        out = r.stdout.strip() or "unknown"
        return "running" if out == "active" else out
    return "unknown"


def parse_ps(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        if "\t" in line:
            name, state = line.split("\t", 1)
            out[name] = state
    return out


def container_states() -> dict[str, str] | None:
    """{имя контейнера: статус} для всех контейнеров Docker, None если docker недоступен."""
    cached = _poll_fresh()
    if cached is not None:
        return dict(cached["states"])
    r = docker("ps", "-a", "--format", PS_FMT)
    if r is None or r.returncode != 0:
        return None
    return parse_ps(r.stdout)


# Один вызов помощника «docker-poll» на проверку вместо отдельных docker ps и docker inspect:
# каждый вызов через sudo — это несколько строк в системном журнале, а sudo-rs их не умеет отключать.
POLL_TTL = 30
_poll: dict = {"ts": 0.0, "states": {}, "info": {}, "unsupported_until": 0.0}


def _poll_fresh() -> dict | None:
    return _poll if time.time() - _poll["ts"] < POLL_TTL else None


def docker_poll() -> bool:
    """Обновить кеш состояния всех контейнеров одним вызовом помощника. False — помощник старый или
    docker недоступен (тогда работают обычные вызовы)."""
    _poll["ts"] = 0.0
    if not docker_via_helper() or time.time() < _poll["unsupported_until"]:
        return False
    try:
        r = subprocess.run(["sudo", "-n", HELPER, "docker-poll"], capture_output=True, text=True, timeout=45,
                           encoding="utf-8", errors="replace")
    except Exception:
        return False
    if r.returncode == 2 and "unknown command" in r.stdout:
        _poll["unsupported_until"] = time.time() + DOCKER_DIRECT_RETRY
        return False
    if r.returncode != 0:
        return False
    try:
        data = json.loads(r.stdout)
        states, info = parse_ps(data["ps"]), parse_inspect(data["inspect"])
    except (ValueError, KeyError, TypeError):
        return False
    ports = data.get("ports") if isinstance(data, dict) else None   # старый помощник портов не отдаёт
    _poll.update(ts=time.time(), states=states, info=info, ports=ports if isinstance(ports, str) else None)
    return True


def container_state(name: str, states: dict[str, str] | None) -> str:
    if states is None:
        return _('docker недоступен')
    return states.get(name, "not found")


# Форматы вывода docker. Помощник monitor-bot-action разрешает ровно эти строки.
PS_FMT = "{{.Names}}\t{{.State}}"
INSPECT_FMT = ("{{.Name}}\t{{.RestartCount}}\t{{.State.StartedAt}}\t{{if .State.Health}}{{.State.Health.Status}}{{end}}"
               "\t{{if .State.Health}}{{json .State.Health.Log}}{{end}}")
STATS_FMT = "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"
PORTS_FMT = "{{.Names}}\t{{.Ports}}"   # только напрямую или в docker-poll помощника (через «docker ARGS» нельзя)
HELPER = "/usr/local/sbin/monitor-bot-action"
DOCKER_DIRECT_RETRY = 600
_docker_mode = {"direct_until": 0.0}


def docker_via_helper() -> bool:
    """Linux, бот не root и помощник установлен: docker вызываем через sudo-помощник,
    чтобы пользователю бота не нужна была группа docker (она даёт root)."""
    return (not IS_WINDOWS and hasattr(os, "geteuid") and os.geteuid() != 0 and os.path.exists(HELPER)
            and time.time() >= _docker_mode["direct_until"])


def docker(*args: str, timeout: int = 15) -> subprocess.CompletedProcess | None:
    if docker_via_helper():
        try:
            r = subprocess.run(["sudo", "-n", HELPER, "docker", *args], capture_output=True, text=True,
                               timeout=timeout + 5, encoding="utf-8", errors="replace")
        except Exception:
            return None
        if r.returncode != 2 or "unknown command" not in r.stdout:
            return r
        # Старый помощник без команды docker: пока работаем напрямую (если бот ещё в группе docker)
        _docker_mode["direct_until"] = time.time() + DOCKER_DIRECT_RETRY
    if not shutil.which("docker"):
        return None
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
    except Exception:
        return None


def container_info(names: list[str]) -> dict[str, dict]:
    """{имя: {"restarts": int, "started": str, "health": str, "reason": str}} через docker inspect.
    reason — что написала последняя проверка healthcheck (если она есть)."""
    if not names:
        return {}
    names = [n for n in names if valid_container(n)]
    if not names:
        return {}
    cached = _poll_fresh()
    if cached is not None:  # в кеше все существующие контейнеры; отсутствующих нет и в docker inspect
        return {n: dict(cached["info"][n]) for n in names if n in cached["info"]}
    r = docker("inspect", "--format", INSPECT_FMT, *names)
    if r is None:
        return {}
    return parse_inspect(r.stdout)


def parse_inspect(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for line in text.splitlines():  # для несуществующих имён docker пишет ошибку в stderr, остальные выводит
        parts = line.split("\t")
        if len(parts) >= 4:
            try:
                restarts = int(parts[1])
            except ValueError:
                restarts = 0
            reason = ""
            try:
                log = json.loads(parts[4]) if len(parts) > 4 and parts[4] else []
                if log:
                    reason = " ".join(str(log[-1].get("Output") or "").split())[:200]
            except (ValueError, AttributeError, TypeError):
                pass
            out[parts[0].lstrip("/")] = {"restarts": restarts, "started": parts[2], "health": parts[3],
                                         "reason": reason}
    return out


STATS_MAX_AGE = 180  # с: карточка берёт готовый docker stats из минутной проверки, если он не старше этого
_stats_cache: dict = {"ts": 0.0, "rows": []}
_stats_lock = threading.Lock()


def fetch_container_stats() -> list[tuple[str, str, str]]:
    """[(имя, CPU%, память)] для работающих контейнеров — сам docker stats (около 2 с: Docker делает два замера)."""
    r = docker("stats", "--no-stream", "--format", STATS_FMT, timeout=20)
    if r is None or r.returncode != 0:
        return []
    rows = []
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            rows.append((parts[0], parts[1], parts[2].split(" / ")[0]))
    return sorted(rows)


def refresh_container_stats(now: float | None = None) -> list[tuple[str, str, str]]:
    """Обновить кэш docker stats (вызывается из минутной проверки, в фоне)."""
    rows = fetch_container_stats()
    with _stats_lock:
        _stats_cache["ts"], _stats_cache["rows"] = now or time.time(), rows
    return rows


def container_stats(now: float | None = None) -> list[tuple[str, str, str]]:
    """Для карточки: свежий кэш из минутной проверки, а если его нет — замер на месте."""
    now = now or time.time()
    with _stats_lock:
        if now - _stats_cache["ts"] <= STATS_MAX_AGE:
            return list(_stats_cache["rows"])
    return refresh_container_stats(now)


CONTAINER_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-")


def valid_container(name: str) -> bool:
    """Имя контейнера Docker: буквы, цифры, _ . -, не с «-» (иначе docker примет его за параметр)."""
    return bool(name) and len(name) <= 128 and name[0].isalnum() and set(name) <= CONTAINER_CHARS


def container_logs(name: str, tail: int = 30, since: int | None = None) -> str | None:
    if not valid_container(name):
        return None
    args = ["logs", "--tail", str(tail)] if since is None else ["logs", "--since", str(int(since))]
    r = docker(*args, name, timeout=20)
    if r is None or r.returncode != 0:
        return None
    return (r.stdout or "") + (r.stderr or "")  # docker отдаёт stderr контейнера в stderr


def valid_service(name: str) -> bool:
    """Имя службы systemd: как у контейнера, плюс «@» (getty@tty1)."""
    return valid_container(name.replace("@", "_", 1)) if name else False


def _systemctl_show(name: str, *props: str) -> dict[str, str] | None:
    if IS_WINDOWS or not valid_service(name) or not shutil.which("systemctl"):
        return None
    args = ["systemctl", "show", name]
    for p in props:
        args += ["-p", p]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)


def service_info(names: list[str]) -> dict[str, dict]:
    """{служба: {inv: InvocationID запуска, restarts: автоперезапусков systemd, up: с какой секунды после загрузки}}.
    Без sudo: systemctl show доступен любому пользователю."""
    out = {}
    for name in names:
        d = _systemctl_show(name, "InvocationID", "NRestarts", "ActiveEnterTimestampMonotonic")
        if d is None:
            continue
        try:
            restarts = int(d.get("NRestarts") or 0)
            up = int(d.get("ActiveEnterTimestampMonotonic") or 0) / 1e6
        except ValueError:
            restarts, up = 0, 0.0
        out[name] = {"inv": d.get("InvocationID", ""), "restarts": restarts, "up": up}
    return out


def service_logs(name: str, tail: int = 30, since: int | None = None) -> str | None:
    """Журнал службы systemd. Боту нужна группа systemd-journal (как для проверки SSH)."""
    if IS_WINDOWS or not valid_service(name) or not shutil.which("journalctl"):
        return None
    args = ["journalctl", "-u", name, "-o", "cat", "--no-pager", "-q"]
    args += ["-n", str(tail)] if since is None else ["--since", f"@{int(since)}", "-n", "2000"]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout or ""


def log_services(cfg: dict) -> list[str]:
    """Службы systemd, за журналом и перезапусками которых следим (как за контейнерами)."""
    return [s for s in (cfg.get("log_services") or []) if isinstance(s, str) and valid_service(s)]


def logs_text(name: str, tail: int = 30, service: bool = False) -> str:
    if service:
        logs = service_logs(name, tail)
        if logs is None:
            return _('📜 Не удалось получить логи службы {escape} (нет службы или доступа к журналу)',
                     escape=html.escape(name))
    else:
        logs = container_logs(name, tail)
    if logs is None:
        return _('📜 Не удалось получить логи {escape} (нет контейнера или доступа к docker)', escape=html.escape(name))
    logs = logs.strip() or _('(пусто)')
    if len(logs) > 3500:
        logs = "…" + logs[-3500:]
    return _('📜 <b>{escape}</b>, последние {tail} строк\n'
             '<pre>{escape2}</pre>',
             escape=html.escape(name), tail=tail, escape2=html.escape(logs))


def watched_containers(cfg: dict, state: "AlertState | None" = None) -> list[str]:
    """Контейнеры из настроек плюс (в авто-режиме) все, которые бот когда-либо видел работающими.
    Авто-контейнер, которого больше нет в docker ps -a (его удалили, а не остановили), не проверяем:
    удаление — не авария. Если он появится снова (пересоздали), слежка вернётся сама."""
    names = list(cfg.get("containers") or [])
    if cfg.get("containers_auto") and state is not None:
        for n in state.seen_containers:
            if n not in names and n not in state.seen_missing:
                names.append(n)
    return names


def services_text(cfg: dict, state: "AlertState | None" = None) -> str:
    lines = [_('⚙️ <b>Службы и процессы</b>')]
    for svc in cfg.get("services", []) or []:
        st = service_state(svc)
        icon = "✅" if st == "running" else "❌"
        lines.append(_('{icon} служба {escape}: {escape2}',
                       icon=icon, escape=html.escape(svc), escape2=html.escape(st)))
    for proc in cfg.get("processes", []) or []:
        n = process_running(proc)
        icon = "✅" if n else "❌"
        lines.append(_('{icon} процесс {escape}: {v}',
                       icon=icon, escape=html.escape(proc), v=_('запущен ({n})', n=n) if n else _('не найден')))
    containers = watched_containers(cfg, state)
    if containers:
        states = container_states()
        info = container_info(containers)
        for c in containers:
            st = container_state(c, states)
            i = info.get(c, {})
            extra = []
            if i.get("health"):
                extra.append(i["health"])
            if i.get("restarts"):
                extra.append(_('перезапусков: {restarts}', restarts=i['restarts']))
            ok = st == "running" and i.get("health") != "unhealthy"
            tail = f" ({', '.join(extra)})" if extra else ""
            lines.append(_('{v} контейнер {escape}: {escape2}{escape3}',
                           v='✅' if ok else '❌', escape=html.escape(c), escape2=html.escape(st), escape3=html.escape(tail)))
    if len(lines) == 1:
        lines.append(_('Список пуст. Добавьте services / processes в config.yaml.'))
    if state is not None and cfg.get("probes"):
        import probes
        lines += ["", probes.probes_text(cfg, state)]
    return "\n".join(lines)


def running_services() -> list[str]:
    """Имена работающих служб systemd (для меню «Добавить»)."""
    if IS_WINDOWS or not shutil.which("systemctl"):
        return []
    try:
        r = subprocess.run(["systemctl", "list-units", "--type=service", "--state=running",
                            "--no-legend", "--plain", "--no-pager"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    names = []
    for line in r.stdout.splitlines():
        unit = line.split()[0] if line.split() else ""
        if unit.endswith(".service") and "@" not in unit:
            names.append(unit[:-len(".service")])
    return sorted(names)


def oom_kills() -> int | None:
    """Счётчик убитых OOM killer процессов с момента загрузки (Linux, /proc/vmstat)."""
    try:
        for line in Path("/proc/vmstat").read_text().splitlines():
            if line.startswith("oom_kill "):
                return int(line.split()[1])
    except OSError:
        pass
    return None


def reboot_required() -> bool:
    return Path("/var/run/reboot-required").exists()


# ---------- Время ----------

# Эти службы падают после каждой перезагрузки и это безвредно (cloud-init на Hetzner, см. CLAUDE.md)
FAILED_IGNORE_DEFAULT = ["cloud-init*", "cloud-final*", "cloud-config*"]
TIME_GRACE_SEC = 1800   # часы не синхронизированы дольше — тогда алерт (после загрузки NTP нужно время)
CLOCK_SKEW_SEC = 120    # часы другого сервера расходятся с нашими больше — алерт


def failed_units() -> list[str] | None:
    """Службы systemd в состоянии failed (любые, не только из services). None — узнать не удалось.
    Без sudo: systemctl list-units доступен любому пользователю."""
    if IS_WINDOWS or not shutil.which("systemctl"):
        return None
    try:
        r = subprocess.run(["systemctl", "list-units", "--state=failed", "--plain", "--no-legend", "--no-pager"],
                           capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return parse_failed_units(r.stdout)


def parse_failed_units(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        f = line.split()
        if f and f[0] in ("●", "*"):
            f = f[1:]
        if f and valid_service(f[0]) and f[0] not in out:
            out.append(f[0])
    return out


def failed_ignored(unit: str, cfg: dict, watched: list[str] | None = None) -> bool:
    """Не сообщать: служба в списке исключений или уже проверяется как «svc:» из services."""
    pats = cfg.get("failed_units_ignore")
    pats = FAILED_IGNORE_DEFAULT if pats is None else pats
    base = unit[:-8] if unit.endswith(".service") else unit
    for w in watched or []:
        if w in (unit, base):
            return True
    return any(fnmatch.fnmatchcase(unit, str(p)) or fnmatch.fnmatchcase(base, str(p)) for p in pats or [])


def failed_results(cfg: dict, units: list[str] | None, prev: dict[str, str], prefix: str = "",
                   label: str = "", watched: list[str] | None = None, ignore: list[str] | None = None
                   ) -> dict[str, str | None]:
    """{prefix+"failed:служба": текст} по упавшим службам. prev — ключ прошлой проверки → текст проблемы:
    о службе, которая больше не failed (перезапустили, reset-failed), пишем «Восстановлено», а не забываем
    молча. units=None (узнать не удалось) — прежние проблемы остаются как были."""
    old = {k: v for k, v in prev.items() if k.startswith(prefix + "failed:")}
    if units is None:
        return {k: v or label + _('❌ Служба {svc} упала (failed)', svc=k.split("failed:", 1)[1]) for k, v in old.items()}
    res: dict[str, str | None] = {}
    ign = {"failed_units_ignore": ignore} if ignore is not None else cfg
    for u in units:
        if not failed_ignored(u, ign, watched):
            res[prefix + "failed:" + u] = label + _('❌ Служба {svc} упала (failed)', svc=u)
    for k in old:
        res.setdefault(k, None)
    return res


def time_synced() -> bool | None:
    """Синхронизированы ли часы (NTP). None — не знаем (нет timedatectl, Windows, контейнер без systemd)."""
    if IS_WINDOWS or not shutil.which("timedatectl"):
        return None
    try:
        r = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    v = r.stdout.strip().partition("=")[2] if r.returncode == 0 else ""
    return {"yes": True, "no": False}.get(v)


def time_problem(synced: bool | None, label: str = "") -> str | None:
    return label + _('🕒 Часы сервера не синхронизируются (NTP): время может уходить') if synced is False else None


def tz(cfg: dict) -> ZoneInfo:
    try:
        return ZoneInfo(cfg.get("tz") or "Europe/Kyiv")
    except Exception:
        return ZoneInfo("UTC")


def _hm(s: str) -> dtime:
    h, m = s.split(":")
    return dtime(int(h), int(m))


def in_quiet_hours(cfg: dict, now: float) -> bool:
    q = cfg.get("quiet_hours")
    if not q:
        return False
    t = datetime.fromtimestamp(now, tz(cfg)).time()
    start, end = _hm(q["start"]), _hm(q["end"])
    return start <= t < end if start < end else (t >= start or t < end)


def next_morning(cfg: dict, now: float) -> float:
    """Ближайший конец тихих часов (или 08:00, если они не заданы)."""
    q = cfg.get("quiet_hours") or {"end": "08:00"}
    local = datetime.fromtimestamp(now, tz(cfg))
    target = local.replace(hour=_hm(q["end"]).hour, minute=_hm(q["end"]).minute, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return target.timestamp()


def fmt_local(cfg: dict, ts: float) -> str:
    return datetime.fromtimestamp(ts, tz(cfg)).strftime("%H:%M")


# ---------- Алерты ----------

CRITICAL_PREFIXES = ("svc:", "proc:", "ctr:", "web:")
MAINT_MARK = "🔧 "  # инцидент начался во время обслуживания (плановые работы)


def local_key(key: str) -> str:
    """Ключ без имени другого сервера: «ovh|svc:ssh» → «svc:ssh»."""
    return key.split("|", 1)[1] if "|" in key else key


def is_critical(key: str) -> bool:
    """Критичные алерты приходят и в тихие часы. Недоступность другого сервера и его агента («имя|down», «имя|agent») тоже."""
    k = local_key(key)
    return k.startswith(CRITICAL_PREFIXES) or k == "docker" or (k in ("down", "agent") and k != key)


@dataclass
class AlertState:
    since: dict[str, float] = field(default_factory=dict)      # когда условие впервые стало плохим
    active: list[str] = field(default_factory=list)            # по каким ключам отправлен алерт
    last_sent: dict[str, float] = field(default_factory=dict)  # когда последний раз писали по ключу
    problems: dict[str, str] = field(default_factory=dict)     # текст проблемы по активному ключу
    mute_until: float = 0.0
    boot_time: float = 0.0
    oom_kills: int | None = None
    log: list[list] = field(default_factory=list)              # [ts, key] отправленных алертов, 48 ч
    seen_containers: list[str] = field(default_factory=list)   # для авто-режима
    ctr_started: dict[str, str] = field(default_factory=dict)  # StartedAt по контейнеру
    ctr_restarts: dict[str, int] = field(default_factory=dict)
    svc_inv: dict[str, str] = field(default_factory=dict)      # InvocationID запуска службы из log_services
    svc_restarts: dict[str, int] = field(default_factory=dict)  # NRestarts службы: растёт только при падениях
    log_checked: dict[str, int] = field(default_factory=dict)  # до какого времени логи просмотрены
    log_alert_at: dict[str, float] = field(default_factory=dict)
    ssh_checked: int = 0
    known_ips: list[str] = field(default_factory=list)
    ssh_failed: list[list] = field(default_factory=list)       # [ts, ip, n] за 10 мин
    ssh_fail_alert_at: float = 0.0
    known_ports: list[str] = field(default_factory=list)
    pending_ports: list[str] = field(default_factory=list)     # новые порты, ждущие второй проверки
    updates_checked: float = 0.0
    updates_alert_at: float = 0.0
    heartbeat_ok: bool | None = None
    probe_fails: dict[str, int] = field(default_factory=dict)  # неудач подряд по цели
    probe_last: dict[str, list] = field(default_factory=dict)  # [ok, текст, мс, ts]
    ssl_checked: dict[str, float] = field(default_factory=dict)
    ssl_days: dict[str, float] = field(default_factory=dict)
    ssl_alerted: dict[str, int] = field(default_factory=dict)  # последний порог, о котором писали
    acked: list[str] = field(default_factory=list)             # «Принял»: без напоминаний до восстановления
    snoozed: dict[str, float] = field(default_factory=dict)    # «Этот на 1 ч»: ключ → до какого времени молчим
    ram_trend_at: float = 0.0
    bak_small: dict[str, str] = field(default_factory=dict)    # о какой маленькой копии уже писали
    bak_events: list[str] = field(default_factory=list)
    update_reported: float | None = None                       # о каком обновлении уже сообщили
    apt_reported: float | None = None                          # о какой установке пакетов уже сообщили
    verify_last: dict = field(default_factory=dict)            # последняя проверка копий: ts, results, err
    autobans: dict[str, float] = field(default_factory=dict)   # автобан: IP → до какого времени (0 = навсегда)
    autoban_skip: dict[str, float] = field(default_factory=dict)  # IP, которые помощник не дал заблокировать
    maint_until: float = 0.0                                   # режим обслуживания: молчим и помечаем инциденты
    known_ip_at: dict[str, float] = field(default_factory=dict)   # IP → время последнего успешного входа по SSH
    disk_forecast_at: dict[str, float] = field(default_factory=dict)  # «.» или имя сервера → когда писали прогноз
    image_notified: dict[str, str] = field(default_factory=dict)  # «сервер|контейнер» → о каком digest образа писали
    seen_missing: dict[str, float] = field(default_factory=dict)  # авто-контейнер → с какого времени его нет
    deploy_at: float = 0.0                                     # последний вход по SSH ключом деплоя
    net_fail_at: float = 0.0                                   # когда у бота последний раз пропадала связь
    fail_ips: dict[str, list] = field(default_factory=dict)    # IP → [неудачных попыток за сутки, последняя]
    ssh_daily: dict[str, dict] = field(default_factory=dict)   # «2026-11-16» → {IP: попыток} за 8 дней
    ban_history: dict[str, list] = field(default_factory=dict)  # IP или подсеть → [сколько раз банили, когда]
    bak_first_seen: dict[str, float] = field(default_factory=dict)  # папка бэкапов → когда бот впервые её увидел
    remote_fails: dict[str, int] = field(default_factory=dict)  # другой сервер → неудачных опросов подряд
    remote_last: dict[str, dict] = field(default_factory=dict)  # другой сервер → результаты последнего опроса
    remote_ssh_at: dict[str, int] = field(default_factory=dict)  # другой сервер → до какого времени журнал SSH прочитан
    remote_known_ips: dict[str, dict] = field(default_factory=dict)  # другой сервер → {IP входа: когда}
    remote_ssh_failed: dict[str, list] = field(default_factory=dict)  # другой сервер → [[ts, ip, n]] за час
    remote_fail_alert_at: dict[str, float] = field(default_factory=dict)
    remote_ports: dict[str, list] = field(default_factory=dict)  # другой сервер → известные открытые порты
    remote_pending_ports: dict[str, list] = field(default_factory=dict)  # другой сервер → порты на подтверждении
    remote_upd_alert_at: dict[str, float] = field(default_factory=dict)  # другой сервер → когда писали об обновлениях
    remote_deploy_at: dict[str, float] = field(default_factory=dict)  # другой сервер → последний вход ключом деплоя
    remote_ctr_started: dict[str, str] = field(default_factory=dict)  # «сервер|контейнер» → StartedAt
    access: dict = field(default_factory=dict)                 # норма доступа: ключи SSH, пользователи, sudo
    access_checked: float = 0.0
    docker_exposed: list[str] = field(default_factory=list)    # «контейнер порт», о которых уже писали
    remote_access: dict[str, dict] = field(default_factory=dict)  # другой сервер → норма доступа
    remote_docker_exposed: dict[str, list] = field(default_factory=dict)
    ssh_fail_total: dict[str, int] = field(default_factory=dict)  # «» (свой) или имя сервера → неудачных входов всего
    status_feeds: dict[str, dict] = field(default_factory=dict)  # лента статуса хостинга → {id записи: время обновления}
    stock: dict[str, list | None] = field(default_factory=dict)  # «хостинг|тариф|локация» → где сейчас можно заказать
    stock_miss: dict[str, dict] = field(default_factory=dict)  # ключ → {локация|тариф: проверок подряд без неё}
    stock_at: float = 0.0                                      # когда последний раз проверяли наличие тарифов
    hetzner_watch: dict = field(default_factory=dict)          # тревоги Hetzner API: {"active": …, "pending": …}
    outbox: list = field(default_factory=list)                 # не ушедшие из-за сбоя связи с Telegram сообщения
    autoupd: dict = field(default_factory=dict)                # автообновления: {сервер: {ключ проблемы: текст}}
    autoupd_last: dict = field(default_factory=dict)           # сервер → последний ответ uu-status (для отчёта)
    silence: dict = field(default_factory=dict)                # «бот замолчал»: «сервер:имя» → время последней строки
    status_files: dict = field(default_factory=dict)           # файлы статуса: {путь: {ключ проблемы: текст}}
    status_files_last: list = field(default_factory=list)      # последний ответ status-files (для отчёта)
    err_digest: dict = field(default_factory=dict)             # сводка ошибок за сутки (errdigest.py)
    remote_apt: dict = field(default_factory=dict)             # другой сервер → идущая установка пакетов (fleet.py)
    unsure: dict[str, int] = field(default_factory=dict)       # «docker», «svc:…» → проверок подряд без ответа
    late: list = field(default_factory=list)                   # события во время тишины, о которых напишем после неё
    qr_pending: list = field(default_factory=list)             # сообщения с QR-кодом /app: [[chat_id, msg_id, удалить в]]

    path: Path | None = field(default=None, repr=False, compare=False)
    load_error: str = field(default="", repr=False, compare=False)  # state.json был повреждён (текст для бота)

    @classmethod
    def load(cls, path: Path) -> "AlertState":
        st = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not an object")
            for k, v in data.items():
                if k in cls.__dataclass_fields__ and k not in ("path", "load_error"):
                    setattr(st, k, v)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            # Не начинаем молча с нуля: битый файл сохраняем рядом, бот напишет об этом при запуске
            bad = path.with_name(path.name + ".bad")
            try:
                os.replace(path, bad)
            except OSError:
                bad = path
            st.load_error = _('{name} был повреждён ({name2}), сохранён как {name3}',
                              name=path.name, name2=type(e).__name__, name3=bad.name)
        st.path = path
        now = time.time()
        for ip in st.known_ips:  # состояние из прошлой версии: времени входа ещё нет
            st.known_ip_at.setdefault(ip, now)
        return st

    def save(self) -> None:
        if not self.path:
            return
        # Сохраняют из нескольких потоков (проверка в фоне и кнопки), поэтому под общей блокировкой
        with _save_lock:
            for attempt in range(3):
                try:
                    data = {k: v for k, v in asdict(self).items() if k not in ("path", "load_error")}
                    text = json.dumps(data, ensure_ascii=False)
                    break
                except RuntimeError:  # словарь меняли в другом потоке прямо во время копирования
                    if attempt == 2:
                        raise
                    time.sleep(0.05)
            tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.path)

    def muted(self, now: float) -> bool:
        return now < self.mute_until

    def in_maintenance(self, now: float) -> bool:
        return now < self.maint_until


def key_label(key: str) -> str:
    if "|" in key:  # другой сервер: «ovh · ssh»
        srv, k = key.split("|", 1)
        return f"{srv} · " + key_label(k)
    if key == "down":  # без имени сервера — в отчёте по другому серверу (report._own убирает префикс)
        return _('связь')
    if key == "agent":
        return _('агент')
    if key.startswith("anom:"):
        return _('необычная нагрузка ') + smart.NAMES.get(key[5:], key[5:])
    if key == "bak:pc":
        return _('копии на ПК')
    if key in ("time", "clock"):
        return _('часы сервера')
    if key == "docker":
        return "Docker"
    if key == "disk_forecast":
        return _('прогноз диска')
    return key.split(":", 1)[-1]


UNSURE_AFTER = 2   # столько проверок подряд Docker или systemd не отвечает — тогда это проблема, а не заминка


def _unsure(state: "AlertState", key: str) -> int:
    """Состояние узнать не удалось: сколько проверок подряд."""
    state.unsure[key] = state.unsure.get(key, 0) + 1
    return state.unsure[key]


def _held(state: "AlertState", key: str, problem: str) -> str | None:
    """Пока узнать не удалось, остаётся прежний результат: ни новой тревоги, ни ложного «✅ Восстановлено»."""
    return state.problems.get(key) or problem if key in state.since or key in state.active else None


def _keep_active(state: "AlertState", res: dict, match) -> None:
    """Группа проверок сломалась целиком: её активные алерты остаются как есть, а не забываются молча."""
    for key in state.active:
        if match(key) and state.problems.get(key):
            res.setdefault(key, state.problems[key])


def evaluate(cfg: dict, state: "AlertState | None" = None) -> dict[str, str | None]:
    """Возвращает {ключ: описание проблемы или None, если всё в порядке}."""
    global LAST_SAMPLE
    th = cfg.get("thresholds", {})
    s = collect(cfg)
    LAST_SAMPLE = s
    res: dict[str, str | None] = {}

    def check(key, value, limit, label):
        if limit is None:
            return
        res[key] = _('{label}: {value:.0f}% (порог {limit}%)',
                     label=label, value=value, limit=limit) if value >= limit else None

    check("cpu", s["cpu"], th.get("cpu"), _('🔥 Высокая загрузка CPU'))
    check("ram", s["ram"].percent, th.get("ram"), _('💾 Мало свободной памяти, RAM'))
    if s["swap"].total:
        check("swap", s["swap"].percent, th.get("swap"), _('🔁 Активный swap'))
    for path, d in s["disks"].items():
        check(f"disk:{path}", d.percent, th.get("disk"), _('🗄 Заканчивается место на {path}', path=path))
    if th.get("inode") is not None:
        import network
        for path, pct in network.inode_usage(list(s["disks"])).items():
            check(f"inode:{path}", pct, th["inode"], _('🗂 Заканчиваются inode (файлы) на {path}', path=path))
    if th.get("temp") is not None:
        for name, t in s["temps"].items():
            res[f"temp:{name}"] = (_('🌡 Перегрев {name}: {t:.0f}°C (порог {temp}°C)', name=name, t=t, temp=th['temp'])
                                   if t >= th["temp"] else None)
    for svc in cfg.get("services", []) or []:
        st = service_state(svc, settle=True)
        key = f"svc:{svc}"
        res[key] = None if st == "running" else _('❌ Служба {svc} не работает ({st})', svc=svc, st=st)
        if state is not None:
            if st != "unknown":
                state.unsure.pop(key, None)
            elif _unsure(state, key) < UNSURE_AFTER:  # systemctl не ответил за 15 с — ещё не падение службы
                res[key] = _held(state, key, res[key])
    for proc in cfg.get("processes", []) or []:
        res[f"proc:{proc}"] = None if process_running(proc) else _('❌ Процесс {proc} не найден', proc=proc)
    containers = watched_containers(cfg, state)
    states = container_states() if containers else {}
    if state is not None and containers:
        if states is not None:
            state.unsure.pop("docker", None)
            res["docker"] = None
        else:
            # Молчит сам Docker: одна тревога о нём, а не по одной на каждый контейнер
            n = _unsure(state, "docker")
            for c in containers:
                res[f"ctr:{c}"] = _held(state, f"ctr:{c}", _('❌ Контейнер {c} не работает ({st})', c=c,
                                                             st=container_state(c, None)))
            # остановлена сама служба docker — об этом уже есть алерт «❌ Служба docker не работает»
            told = res.get("svc:docker") and "docker" not in state.active
            res["docker"] = (_('❌ Docker не отвечает: состояние контейнеров неизвестно')
                             if n >= UNSURE_AFTER and not told else None)
            containers = []
    if containers:
        info = container_info(containers)
        for c in containers:
            st = container_state(c, states)
            health = info.get(c, {}).get("health")
            if st != "running":
                res[f"ctr:{c}"] = _('❌ Контейнер {c} не работает ({st})', c=c, st=st)
            elif health == "unhealthy":
                why = info.get(c, {}).get("reason")
                res[f"ctr:{c}"] = (_('❌ Контейнер {c} работает, но завис или не в порядке (healthcheck)', c=c)
                                   + (f": {why}" if why else ""))
            else:
                res[f"ctr:{c}"] = None
    res["reboot_required"] = _('♻️ Серверу нужна перезагрузка после обновлений') if reboot_required() else None
    if cfg.get("failed_units_alerts", True):
        prev = ({k: state.problems.get(k) or "" for k in set(state.since) | set(state.active)}
                if state is not None else {})
        res.update(failed_results(cfg, failed_units(), prev, watched=cfg.get("services")))
    if cfg.get("time_alerts", True):
        res["time"] = time_problem(time_synced())
    if state is not None:
        import backups
        try:
            res.update(backups.evaluate(cfg, state, time.time(), state.path.parent if state.path else None))
        except Exception:
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка проверки бэкапов')
            _keep_active(state, res, lambda k: k.startswith("bak:"))
    if state is not None and cfg.get("probes"):
        import probes
        try:
            res.update(probes.evaluate(cfg, state, time.time()))
        except Exception:  # внешние проверки не должны ломать основную
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка внешних проверок')
            _keep_active(state, res, lambda k: k.startswith("web:"))
    return res


def instant_keys(key: str) -> bool:
    """Падение службы/процесса/контейнера сообщаем сразу, ресурсы только после duration."""
    k = local_key(key)
    return (k.startswith(CRITICAL_PREFIXES) or k.startswith("failed:") or k in ("reboot_required", "docker")
            or (k in ("down", "agent") and k != key))


def need_duration(key: str, duration: float) -> float:
    """Сколько проблема должна держаться до алерта (для неинстантных ключей)."""
    k = local_key(key)
    if key.startswith("anom:"):
        return smart.anomaly_duration(duration)
    if k in ("time", "clock"):
        return max(duration, TIME_GRACE_SEC)
    return duration


@dataclass
class Alert:
    text: str
    key: str | None = None   # ключ проблемы, для кнопок под сообщением
    kind: str = "alert"      # alert / remind / recovered / event
    send: str = "loud"       # loud — как обычно, quiet — без звука, journal — только в журнал инцидентов
    server: str | None = None  # другой сервер (remote_servers), от имени которого сообщение


def step(cfg: dict, state: AlertState, now: float | None = None,
         results: dict[str, str | None] | None = None, hist=None, inc=None) -> list[Alert]:
    """Одна итерация проверки. Возвращает сообщения для отправки и сохраняет состояние."""
    now = now or time.time()
    began = time.monotonic()

    def clock() -> float:
        """Который час сейчас: опрос других серверов занимает до полуминуты, а now — начало проверки."""
        return now + time.monotonic() - began
    th = cfg.get("thresholds", {})
    duration = th.get("duration_sec", 300)
    remind = (cfg.get("remind_min") or 0) * 60
    maint = state.in_maintenance(now)
    muted = state.muted(now) or maint
    quiet = in_quiet_hours(cfg, now)
    out: list[Alert] = []
    real = results is None
    forgotten: list[str] = []
    removed: list[str] = []
    if real:
        if cfg.get("containers") or cfg.get("containers_auto"):
            docker_poll()
        was_missing = set(state.seen_missing)
        forgotten = update_seen_containers(state, cfg, now)
        removed = [n for n in state.seen_missing if n not in was_missing]
    results = evaluate(cfg, state) if real else dict(results)
    if real and cfg.get("remote_servers"):
        import remote
        try:
            results.update(remote.evaluate(cfg, state, now, state.path.parent if state.path else None))
        except Exception:  # другой сервер не должен ломать проверку своего
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка опроса других серверов')
            _keep_active(state, results, lambda k: "|" in k)
    if real and hist is not None:
        try:
            results.update(smart.anomaly_results(cfg, LAST_SAMPLE, hist, now, tz(cfg)))
        except Exception:
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка расчёта нормы')
            _keep_active(state, results, lambda k: k.startswith("anom:"))
    smart.clean(state, now)
    recovered: set[str] = set()

    for key, problem in results.items():
        if problem:
            state.since.setdefault(key, now)
            need = need_duration(key, duration)
            if not (instant_keys(key) or now - state.since[key] >= need):
                continue
            _journal(inc, "open", key, (MAINT_MARK if maint else "") + problem, state.since[key])  # даже в тихие часы
            snoozed = state.snoozed.get(key, 0) > now
            suppressed = muted or snoozed or (quiet and not is_critical(key))
            if suppressed:
                continue  # отправим, когда тишина закончится, если проблема ещё есть
            if key not in state.active:
                state.active.append(key)
                state.last_sent[key] = now
                state.problems[key] = problem
                state.log.append([now, key])
                out.append(Alert(f"🚨 {problem}", key, "alert"))
            elif remind and key not in state.acked and now - state.last_sent.get(key, now) >= remind:
                state.last_sent[key] = now
                state.problems[key] = problem
                mins = int((now - state.since[key]) // 60)
                out.append(Alert(_('⏰ Всё ещё не решено ({mins} мин): {problem}',
                                   mins=mins, problem=problem), key, "remind"))
        else:
            state.since.pop(key, None)
            _journal(inc, "close", key, now)
            if key in state.active:
                state.active.remove(key)
                state.last_sent.pop(key, None)
                state.problems.pop(key, None)
                recovered.add(key)
                if key in state.acked:
                    state.acked.remove(key)
                if not muted:  # ночью об обычном (не критичном) — без звука
                    out.append(Alert(_('✅ Восстановлено: {key_label}', key_label=key_label(key)), key, "recovered",
                                     "quiet" if quiet and not is_critical(key) else "loud"))

    # Ключи, которых больше нет в проверке (убрали из настроек) — забываем молча
    if inc is not None:
        for key in inc.open_keys() - set(results):
            _journal(inc, "close", key, now)
    for key in list(state.active):
        if key not in results:
            state.active.remove(key)
            state.problems.pop(key, None)
            state.last_sent.pop(key, None)
    for key in list(state.since):
        if key not in results:
            state.since.pop(key)
    # на месте, а не новым списком: «✔️ Принял», нажатое во время проверки, не потеряется
    for key in [k for k in state.acked if k not in state.active]:
        try:
            state.acked.remove(key)
        except ValueError:
            pass

    # OOM killer — событие, не состояние
    n = oom_kills()
    if n is not None:
        if state.oom_kills is not None and n > state.oom_kills:
            out.append(Alert(_('💥 OOM killer убил процесс(ы): {v}. Не хватило памяти (swap на сервере нет).',
                               v=n - state.oom_kills), None, "event", "journal" if muted else "loud"))
            state.log.append([now, "oom"])
        state.oom_kills = n

    if real:
        if state.late and not muted:  # тишина закончилась: важное, что случилось, пока она шла
            out += [Alert(x["text"], x.get("key"), "late", server=x.get("server")) for x in state.late]
            state.late = []
        # Сначала SSH: вход ключом деплоя должен быть известен до того, как увидим перезапуск контейнера
        import security
        try:
            out += security.events(cfg, state, now, muted, quiet, clock=clock)
        except Exception:  # безопасность не должна ломать основную проверку
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка проверки безопасности')
        if cfg.get("remote_servers"):
            import remote
            try:
                out += remote.events(cfg, state, now, muted, quiet)
                out += remote.update_events(cfg, state, now, muted, quiet)
            except Exception:
                import logging
                logging.getLogger("monitor_bot").exception('Ошибка проверки безопасности других серверов')
        out += docker_events(cfg, state, now, recovered, muted, quiet, clock=clock)
        out += service_events(cfg, state, now, recovered, muted, quiet, clock=clock)
        import access
        try:
            out += access.events(cfg, state, now, muted, quiet)
        except Exception:  # не должно ломать основную проверку
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка проверки доступа')
        import probes
        try:
            out += probes.ssl_events(cfg, state, now, muted, quiet)
        except Exception:
            import logging
            logging.getLogger("monitor_bot").exception('Ошибка проверки SSL')
        if removed and cfg.get("containers_auto"):
            # удалённый (не остановленный) контейнер — не авария: только запись в журнале инцидентов
            out.append(Alert(_('🗑 Контейнер удалён, не слежу за ним, пока не появится снова: ') + ", ".join(removed),
                             None, "event", "journal"))
        if forgotten and cfg.get("containers_auto"):
            out.append(Alert(_('🗑 Контейнеры удалены больше суток назад, больше не слежу: ') + ", ".join(forgotten),
                             None, "event", "journal"))
        if state.bak_events and not muted:
            out += [Alert(t, None, "event") for t in state.bak_events]
            state.bak_events = []  # при /mute копятся: о маленькой копии напишем, когда тишина закончится
        if hist is not None:
            try:
                out += smart.ram_trend_events(cfg, state, hist, now, muted, quiet)
            except Exception:
                import logging
                logging.getLogger("monitor_bot").exception('Ошибка прогноза памяти')
            try:
                import remote
                out += smart.disk_forecast_events(cfg, state, hist, now, muted, quiet)
                for srv in remote.servers(cfg):
                    out += smart.disk_forecast_events(cfg, state, remote.history(srv["name"], remote.DATA_DIR), now,
                                                      muted, quiet, srv["name"])
            except Exception:
                import logging
                logging.getLogger("monitor_bot").exception('Ошибка прогноза диска')

    for a in out:
        if a.key and "|" in a.key:
            a.server = a.key.split("|", 1)[0]
        if a.kind == "event":
            _journal(inc, "event", event_key(a), a.text, now)
    state.log = [x for x in state.log if now - x[0] < 48 * 3600]
    state.save()
    return out


def event_key(a: Alert) -> str | None:
    """Ключ события в журнале. У события другого сервера без ключа (вход по SSH) — «имя|event»,
    чтобы отчёт знал, чьё оно."""
    return a.key or (f"{a.server}|event" if a.server else None)


LATE_MAX = 20


def late_event(cfg: dict, state: AlertState, a: Alert, now: float) -> Alert:
    """Важное событие во время /mute или обслуживания: сейчас — только в журнал, а когда тишина закончится,
    придёт сообщением с временем."""
    a.send = "journal"
    state.late = (list(state.late) + [{
        "text": a.text + _(' (в {t}, пока уведомления были выключены)', t=fmt_local(cfg, now)),
        "key": a.key, "server": a.server}])[-LATE_MAX:]
    return a


def _journal(inc, op: str, *args) -> None:
    """Запись в журнал инцидентов не должна ломать проверку."""
    if inc is None:
        return
    try:
        getattr(inc, op)(*args)
    except Exception:
        import logging
        logging.getLogger("monitor_bot").exception('Журнал инцидентов: %s', op)


SEEN_FORGET_SEC = 24 * 3600  # авто-контейнер, которого нет столько времени, больше не отслеживаем


def update_seen_containers(state: AlertState, cfg: dict | None = None, now: float | None = None) -> list[str]:
    """Запомнить работающие контейнеры (для авто-режима) и забыть удалённые больше суток назад.
    Контейнеры из списка containers не забываются никогда. Возвращает забытые имена."""
    states = container_states()
    if states is None:
        return []  # docker недоступен — ничего не трогаем
    now = now or time.time()
    for name, st in states.items():
        if st == "running" and name not in state.seen_containers:
            state.seen_containers.append(name)
    fixed = set((cfg or {}).get("containers") or [])
    forgotten = []
    for name in list(state.seen_containers):
        if name in states or name in fixed:
            state.seen_missing.pop(name, None)
            continue
        first = state.seen_missing.setdefault(name, now)
        if now - first >= SEEN_FORGET_SEC:
            state.seen_containers.remove(name)
            state.seen_missing.pop(name, None)
            forgotten.append(name)
    return forgotten


DEFAULT_LOG_PATTERNS = ["Traceback", "ERROR", "CRITICAL", "Exception", "FATAL"]


def docker_events(cfg: dict, state: AlertState, now: float, recovered: set[str],
                  muted: bool, quiet: bool, info: dict | None = None,
                  logs_fn=None, clock=None) -> list[Alert]:
    """Перезапуски контейнеров и ошибки в их логах."""
    out: list[Alert] = []
    names = watched_containers(cfg, state)
    if not names:
        return out
    info = container_info(names) if info is None else info
    logs_fn = logs_fn or (lambda n, since: container_logs(n, since=since))

    for name in names:
        i = info.get(name)
        if not i:
            continue
        prev_started = state.ctr_started.get(name)
        prev_restarts = state.ctr_restarts.get(name)
        restarted = prev_started is not None and i["started"] != prev_started
        state.ctr_started[name] = i["started"]
        state.ctr_restarts[name] = i["restarts"]
        if restarted:
            started = docker_time(i["started"])
            if started is not None and state.boot_time and 0 <= started - state.boot_time < BOOT_WINDOW:
                # контейнер поднялся вместе с сервером: об этом уже сообщение «Сервер перезагружался»
                state.log.append([now, f"boot:{name}"])
                continue
            if state.deploy_at and now - state.deploy_at < DEPLOY_WINDOW:
                # вход ключом деплоя и сразу перезапуск — это выкладка новой версии, а не сбой
                out.append(Alert(_('🚀 Деплой: {name} перезапущен с новой версией',
                                   name=name), f"deploy:{name}", "event",
                                 "journal"))
                state.log.append([now, f"deploy:{name}"])
                continue
        # перезапуск, о котором уже сообщили как «упал → восстановлено», второй раз не дублируем
        if restarted and f"ctr:{name}" not in recovered:
            extra = ""
            if prev_restarts is not None and i["restarts"] > prev_restarts:
                extra = _(' (автоперезапуск Docker, всего {restarts})', restarts=i['restarts'])
            out.append(Alert(_('🔁 Контейнер {name} перезапустился{extra}',
                               name=name, extra=extra), f"log:{name}", "event", "journal" if muted else "loud"))
            state.log.append([now, f"restart:{name}"])

    if not cfg.get("log_alerts", True):
        return out
    for name in names:
        if name in info:
            out += _scan_logs(cfg, state, now, name, name, f"log:{name}", logs_fn, muted, quiet, clock)
    return out


def _scan_logs(cfg: dict, state: AlertState, now: float, name: str, skey: str, akey: str,
               logs_fn, muted: bool, quiet: bool, clock=None) -> list[Alert]:
    """Ошибки в логах контейнера или службы с прошлого просмотра. skey — ключ в state, akey — ключ алерта."""
    patterns = list(cfg.get("log_patterns") or DEFAULT_LOG_PATTERNS)  # с учётом регистра: ERROR, не «error»
    every = (cfg.get("log_alert_min") or 15) * 60
    check_every = int(cfg.get("log_check_min") or 5) * 60  # каждый просмотр логов контейнера — вызов помощника через sudo
    since = state.log_checked.get(skey)
    if since is not None and now - since < check_every - 5:
        return []  # ещё рано: в следующий раз прочитаем всё с момента since, ничего не потеряется
    state.log_checked[skey] = int(clock() if clock else now)  # с момента чтения, а не начала проверки
    if since is None:
        return []  # первый запуск: старые ошибки не присылаем
    logs = logs_fn(name, since)  # читаем и ночью, и при /mute: строки нужны сводке ошибок за сутки
    if not logs:
        return []
    hits = [ln.strip() for ln in logs.splitlines() if any(p in ln for p in patterns)]
    if not hits:
        return []
    errdigest.add(state, "", name, hits, now)
    if muted or quiet or now - state.log_alert_at.get(skey, 0) < every:
        return []
    state.log_alert_at[skey] = now
    sample = "\n".join(h[:200] for h in hits[:3])
    net = network_errors(logs)
    net_at = state.net_fail_at if now - (state.net_fail_at or 0) < NET_WINDOW else 0
    if net or net_at:
        # сбой связи: один инцидент «🌐», без звука — контейнер сам повторит, когда связь вернётся
        when = _(' (у бота связь пропадала в {fmt_local})', fmt_local=fmt_local(cfg, net_at)) if net_at else ""
        state.log.append([now, f"net:{name}"])
        return [Alert(_('🌐 Сетевые ошибки в логах {name}: {len} строк{when}. Похоже на сбой связи, а не '
                        'на ошибку в коде.\n'
                        '{sample}',
                        name=name, len=len(hits), when=when, sample=sample), akey, "event",
                      "quiet")]
    state.log.append([now, f"logerr:{name}"])
    return [Alert(_('⚠️ Ошибки в логах {name}: {len} строк\n'
                    '{sample}',
                    name=name, len=len(hits), sample=sample), akey, "event")]


def service_events(cfg: dict, state: AlertState, now: float, recovered: set[str],
                   muted: bool, quiet: bool, info: dict | None = None,
                   logs_fn=None, clock=None) -> list[Alert]:
    """Службы systemd из log_services: падения, ручные перезапуски (деплой) и ошибки в журнале.
    Падение и ручной перезапуск различаем по NRestarts: systemd увеличивает его только при автоперезапуске
    после сбоя, а systemctl start/restart сбрасывает в 0."""
    out: list[Alert] = []
    names = log_services(cfg)
    if not names:
        return out
    info = service_info(names) if info is None else info
    logs_fn = logs_fn or (lambda n, since: service_logs(n, since=since))
    for name in names:
        i = info.get(name)
        if not i or not i.get("inv"):
            continue  # служба остановлена: об этом алерт «❌ Служба … не работает», если она в services
        prev_inv = state.svc_inv.get(name)
        prev_restarts = state.svc_restarts.get(name)
        state.svc_inv[name] = i["inv"]
        state.svc_restarts[name] = i["restarts"]
        if prev_inv is None or i["inv"] == prev_inv:
            continue
        if 0 < i.get("up", 0) < BOOT_WINDOW:
            state.log.append([now, f"boot:{name}"])  # поднялась вместе с сервером
            continue
        if prev_restarts is not None and i["restarts"] > prev_restarts:
            if f"svc:{name}" not in recovered:
                out.append(Alert(_('🔁 Служба {name} упала, systemd перезапустил её (всего {n})',
                                   name=name, n=i["restarts"]), f"slog:{name}", "event",
                                 "journal" if muted else "loud"))
                state.log.append([now, f"restart:{name}"])
            continue
        # перезапуск через systemctl (выкладка новой версии, кнопка «Перезапустить») — не сбой
        out.append(Alert(_('🚀 Служба {name} перезапущена вручную или обновлена', name=name),
                         f"deploy:{name}", "event", "journal"))
        state.log.append([now, f"deploy:{name}"])

    if not cfg.get("log_alerts", True):
        return out
    for name in names:
        if name in info:
            out += _scan_logs(cfg, state, now, name, f"svc:{name}", f"slog:{name}", logs_fn, muted, quiet, clock)
    return out


BOOT_WINDOW = 300    # контейнер, стартовавший в первые 5 минут после загрузки сервера, поднялся вместе с ним
DEPLOY_WINDOW = 600  # перезапуск в течение 10 минут после входа ключом деплоя — это деплой
NET_WINDOW = 900     # ошибки в логах в течение 15 минут после сбоя связи у самого бота
NET_SIGNS = ("NetworkError", "TimedOut", "ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError",
             "RemoteProtocolError", "ConnectionError", "ConnectionResetError", "ConnectionRefusedError",
             "Temporary failure in name resolution", "Name or service not known", "Network is unreachable",
             "Connection reset by peer", "Bad Gateway", "Gateway Timeout", "Service Unavailable")


def network_errors(logs: str) -> bool:
    """В логах ошибки, похожие на сбой сети (Telegram/HTTP недоступен), а не на ошибку в коде."""
    return any(s in logs for s in NET_SIGNS)


def docker_time(s: str) -> float | None:
    """2026-11-15T17:19:51.273824495Z → unix time. Docker пишет наносекунды, datetime их не понимает."""
    try:
        head, __, frac = s.rstrip("Z").partition(".")
        ts = datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo("UTC")).timestamp()
        return ts + (float("0." + frac[:6]) if frac[:6].isdigit() else 0.0)
    except (ValueError, AttributeError):
        return None


def check_reboot(state: AlertState) -> str | None:
    """Вызывается при старте бота: сообщение, если сервер перезагружался с прошлого запуска."""
    boot = psutil.boot_time()
    msg = None
    if state.boot_time and abs(boot - state.boot_time) > 60:
        msg = _('🔄 Сервер перезагружался, аптайм {fmt_duration}', fmt_duration=fmt_duration(time.time() - boot))
        state.oom_kills = None  # счётчик обнулился вместе с ядром
    state.boot_time = boot
    state.save()
    return msg


def summary_text(cfg: dict, state: AlertState, now: float | None = None, hist=None) -> str:
    now = now or time.time()
    day = [x for x in state.log if now - x[0] < 24 * 3600]
    lines = [_('📋 <b>Сводка за сутки</b>'), status_text(cfg), ""]
    p = hist.peaks(86400, now) if hist else None
    if p:
        lines.append(_('Пик CPU: {cpu:.0f}% в {fmt_local}, в среднем {cpu_avg:.0f}%',
                       cpu=p['cpu'][0], fmt_local=fmt_local(cfg, p['cpu'][1]), cpu_avg=p['cpu_avg']))
        lines.append(_('Пик RAM: {ram:.0f}% в {fmt_local}', ram=p['ram'][0], fmt_local=fmt_local(cfg, p['ram'][1])))
        if p["disk_from"] is not None:
            lines.append(_('Диск: {disk_from:.1f}% → {disk_to:.1f}%', disk_from=p['disk_from'], disk_to=p['disk_to']))
        lines.append(_('Трафик за сутки: ↓ {fmt_bytes} ↑ {fmt_bytes2}',
                       fmt_bytes=fmt_bytes(p['rx']), fmt_bytes2=fmt_bytes(p['tx'])))
        days = hist.disk_forecast(now)
        if days is not None and days < 365:
            lines.append(_('⚠️ При текущем темпе диск заполнится примерно через {days:.0f} дн.', days=days))
    restarts = [k for __, k in day if k.startswith("restart:")]
    if restarts:
        lines.append(_('Перезапусков контейнеров: {len}', len=len(restarts)))
    lines.append(_('Алертов за 24 ч: {len}', len=len(day)))
    if day:
        counts: dict[str, int] = {}
        for __, k in day:
            counts[k] = counts.get(k, 0) + 1
        for k, c in sorted(counts.items(), key=lambda x: -x[1])[:8]:
            lines.append(f"  • {html.escape(key_label(k))}: {c}")
    if state.active:
        lines.append(_('Сейчас активны: ') + ", ".join(html.escape(key_label(k)) for k in state.active))
    return "\n".join(lines)

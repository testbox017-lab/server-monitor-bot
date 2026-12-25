"""Безопасность: входы по SSH, открытые порты, обновления безопасности, сигнал «я жив» во внешний сервис."""
from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
import time
import urllib.request
import pkgupdates
from i18n import _

# «Accepted publickey for root from 1.2.3.4 port 5 ssh2: ED25519 SHA256:abc» — отпечаток ключа в конце
ACCEPTED_RE = re.compile(r"^Accepted (\S+) for (\S+) from (\S+) port \d+(?: ssh2)?(?:: \S+ (SHA256:\S+))?")
# Имя пользователя пишет атакующий, в нём могут быть пробелы и «from 1.2.3.4 port 1». Поэтому IP и порт
# берём с конца строки, а имя — всё, что между.
FAILED_RE = re.compile(r"^Failed \S+ for (?:invalid user )?(.*) from (\S+) port (\d+)(?: ssh2)?$")
INVALID_RE = re.compile(r"^Invalid user (.*) from (\S+) port (\d+)$")
# Пароли выключены — перебор ключами даёт только «Connection closed by authenticating user root 1.2.3.4
# port 5 [preauth]» (или invalid user, или Connection reset / Disconnected from). Это тоже неудачная попытка.
PREAUTH_RE = re.compile(r"^(?:Connection closed|Connection reset|Disconnected from) (?:by )?"
                        r"(?:authenticating|invalid) user (.*) ([0-9A-Fa-f:.]+) port (\d+) \[preauth\]$")
KNOWN_IP_DAYS = 30   # IP с успешным входом не попадает под автобан столько дней после последнего входа


def run(cmd: list[str], timeout: int = 30) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                           errors="replace")
    except Exception:
        return None
    return r.stdout if r.returncode == 0 else None


# ---------- SSH ----------

def ssh_log(since: int, until: int | None = None) -> str | None:
    """Строки sshd из журнала с момента since до until. Пользователю бота нужна группа systemd-journal."""
    return run(["journalctl", "-u", "ssh.service", "-u", "sshd.service", "--since", f"@{since}",
                *(["--until", f"@{until}"] if until else []), "-o", "cat", "--no-pager"])


def parse_ssh(text: str) -> tuple[list[tuple[str, str, str, str]], dict[str, int]]:
    """([(user, ip, method, отпечаток ключа или "")], {ip: число неудачных попыток})"""
    accepted, failed = [], {}
    failed_conns: set[tuple[str, str]] = set()   # (ip, порт) соединений, где уже была строка Failed
    invalid: list[tuple[str, str]] = []
    preauth: list[tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        m = ACCEPTED_RE.match(line)
        if m:
            accepted.append((m.group(2), m.group(3), m.group(1), m.group(4) or ""))
            continue
        m = FAILED_RE.match(line)
        if m:
            ip = m.group(2)
            failed[ip] = failed.get(ip, 0) + 1
            failed_conns.add((ip, m.group(3)))
            continue
        m = INVALID_RE.match(line)
        if m:
            invalid.append((m.group(2), m.group(3)))
            continue
        m = PREAUTH_RE.match(line)
        if m:
            preauth.append((m.group(2), m.group(3)))
    # «Invalid user» и «Failed password for invalid user» — одна и та же попытка. Отдельно считаем
    # только «Invalid user» без пароля (например, перебор только ключами).
    # Закрытие соединения до входа считаем, только если об этом соединении ещё не было строки
    for ip, port in invalid + preauth:
        if (ip, port) not in failed_conns:
            failed[ip] = failed.get(ip, 0) + 1
            failed_conns.add((ip, port))
    return accepted, failed


# ---------- Автобан ----------

AUTOBAN_PER_CHECK = 10   # больше за одну проверку не блокируем
AUTOBAN_RETRY = 3600     # если помощник отказал, повторяем не раньше чем через час


def public_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified
                or a.is_reserved)


def public_net(net: str) -> bool:
    """Подсеть IPv4 не шире /24 — такие ставит автобан, и помощник принимает только их."""
    try:
        n = ipaddress.ip_network(net, strict=True) if "/" in net else None
    except ValueError:
        return False
    return n is not None and n.version == 4 and n.prefixlen >= 24 and public_ip(str(n.network_address))


FAIL_KEEP = 3600          # сколько помним отдельные попытки (окна 10 мин и 1 ч)
REPEAT_DAYS = 30          # повторный бан в течение стольких дней — сразу навсегда
NET_MIN_FAILS = 5         # IP считается подборщиком для правила подсети, если за сутки у него столько попыток


def _hour_threshold(cfg: dict) -> int:
    v = cfg.get("autoban_hour_threshold")
    return 20 if v is None else int(v)


def _in_banned_net(ip: str, state) -> bool:
    for t in state.autobans:
        if "/" in t:
            try:
                if ipaddress.ip_address(ip) in ipaddress.ip_network(t, strict=False):
                    return True
            except ValueError:
                continue
    return False


def autoban_candidates(cfg: dict, state, now: float) -> list[tuple[str, int]]:
    """[(ip, попыток за час)], которые пора заблокировать: autoban_threshold попыток за 10 минут
    (быстрый подбор) или autoban_hour_threshold за час (медленный, «под порогом»). Никогда — IP,
    с которых уже входили по SSH, и IP из autoban_whitelist."""
    if not cfg.get("autoban", True) or not cfg.get("ssh_alerts", True):
        return []
    thr = int(cfg.get("autoban_threshold") or 10)
    hthr = _hour_threshold(cfg)
    by10: dict[str, int] = {}
    by60: dict[str, int] = {}
    for ts, ip, n in state.ssh_failed:
        if now - ts < 3600:
            by60[ip] = by60.get(ip, 0) + n
            if now - ts < 600:
                by10[ip] = by10.get(ip, 0) + n
    skip = recent_known_ips(state, now) | set(cfg.get("autoban_whitelist") or []) | set(state.autobans)
    skip |= {ip for ip, ts in state.autoban_skip.items() if now - ts < AUTOBAN_RETRY}
    out = [(ip, n) for ip, n in sorted(by60.items(), key=lambda x: -x[1])
           if (by10.get(ip, 0) >= thr or (hthr and n >= hthr))
           and ip not in skip and public_ip(ip) and not _in_banned_net(ip, state)]
    return out[:AUTOBAN_PER_CHECK]


def net24(ip: str) -> str | None:
    """Подсеть /24 для IPv4, для IPv6 — None (подсетями IPv6 не баним)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.version != 4:
        return None
    return str(ipaddress.ip_network(f"{ip}/24", strict=False))


def net_candidates(cfg: dict, state, now: float) -> list[tuple[str, list[str]]]:
    """[(подсеть /24, [IP-подборщики в ней])]: из одной /24 подбирают пароль сразу несколько адресов
    (autoban_net_ips, по умолчанию 2) — блокируем всю подсеть. Подборщик — IP, забаненный сейчас или за
    последние 30 дней, или сделавший за сутки 5+ неудачных попыток. Подсеть не трогаем, если в ней есть
    IP, с которого входили, или IP из autoban_whitelist."""
    need = int(cfg.get("autoban_net_ips") or 0) if cfg.get("autoban_net_ips") is not None else 2
    if not cfg.get("autoban", True) or not cfg.get("ssh_alerts", True) or need < 2:
        return []
    bad: dict[str, set[str]] = {}

    def add(ip: str) -> None:
        net = net24(ip)
        if net and public_ip(ip):
            bad.setdefault(net, set()).add(ip)
    for ip, (n, last) in state.fail_ips.items():
        if now - last < 86400 and n >= NET_MIN_FAILS:
            add(ip)
    for t in state.autobans:
        if "/" not in t:
            add(t)
    for t, (__, last) in state.ban_history.items():
        if "/" not in t and now - last < REPEAT_DAYS * 86400:
            add(t)
    protect = recent_known_ips(state, now) | set(cfg.get("autoban_whitelist") or [])
    protected_nets = {net24(ip) for ip in protect}
    skip = set(state.autobans) | {t for t, ts in state.autoban_skip.items() if now - ts < AUTOBAN_RETRY}
    out = [(net, sorted(ips)) for net, ips in sorted(bad.items())
           if len(ips) >= need and net not in skip and net not in protected_nets]
    return out[:AUTOBAN_PER_CHECK]


def ban_hours(cfg: dict, state, target: str, now: float) -> int:
    """На сколько часов банить (0 = навсегда). Кого уже банили за последние 30 дней — сразу навсегда."""
    hours = cfg.get("autoban_hours")
    hours = 24 if hours is None else int(hours)
    prev = state.ban_history.get(target)
    if prev and now - prev[1] < REPEAT_DAYS * 86400 and cfg.get("autoban_repeat_forever", True):
        return 0
    return hours


def remember_ban(state, target: str, now: float) -> None:
    n = (state.ban_history.get(target) or [0, 0])[0]
    state.ban_history[target] = [n + 1, now]
    state.ban_history = {t: v for t, v in state.ban_history.items() if now - v[1] < REPEAT_DAYS * 86400}


def forgive(state, target: str, now: float) -> None:
    """Пользователь сам снял блокировку: прежние попытки с этого адреса (или из этой подсети) забываем, иначе бот
    вернул бы бан на следующей проверке. Новый подбор блокируется как обычно, но не раньше чем через час."""
    try:
        net = ipaddress.ip_network(target, strict=False)
    except ValueError:
        return

    def inside(ip: str) -> bool:
        try:
            other = ipaddress.ip_network(ip, strict=False)
            return other.version == net.version and other.subnet_of(net)
        except ValueError:
            return False
    state.autobans.pop(target, None)
    state.autoban_skip[target] = now
    state.ssh_failed = [x for x in state.ssh_failed if not inside(x[1])]
    state.fail_ips = {ip: v for ip, v in state.fail_ips.items() if not inside(ip)}
    state.ban_history = {t: v for t, v in state.ban_history.items() if not inside(t)}


def is_deploy(cfg: dict, ip: str, fingerprint: str) -> bool:
    """Вход по SSH от автодеплоя: ключ из deploy_keys (отпечаток SHA256:…) или адрес из deploy_nets."""
    if fingerprint and fingerprint in (cfg.get("deploy_keys") or []):
        return True
    try:
        a = ipaddress.ip_address(ip)
        return any(a in ipaddress.ip_network(n, strict=False) for n in cfg.get("deploy_nets") or [])
    except ValueError:
        return False


def recent_known_ips(state, now: float) -> set[str]:
    """IP, с которых входили по SSH за последние KNOWN_IP_DAYS дней. Для старых записей без времени
    (до появления known_ip_at) считаем временем входа момент загрузки состояния."""
    at = getattr(state, "known_ip_at", {}) or {}
    return {ip for ip in state.known_ips if now - at.get(ip, now) < KNOWN_IP_DAYS * 86400}


def expired_autobans(state, now: float) -> list[str]:
    return [ip for ip, until in state.autobans.items() if until and until <= now]


def ban_duration_text(hours: int, bare: bool = False) -> str:
    """«на 24 ч»; bare=True — «24 ч» (для кнопок)."""
    if not hours:
        return _('навсегда')
    if bare:
        return _('{days} дн.', days=hours // 24) if hours >= 48 else _('{hours} ч', hours=hours)
    return _('на {days} дн.', days=hours // 24) if hours >= 48 else _('на {hours} ч', hours=hours)


# ---------- Порты ----------

TAILNETS = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


def port_zone(proto: str, local: str) -> str | None:
    """Кому виден порт из ss: "public" — слушает внешний адрес (файрвол здесь не учитывается), "tailscale" — только
    свои устройства в Tailscale, "service" — DHCP и сам tailscaled. None — только localhost."""
    addr, _sep, port = local.rpartition(":")
    addr, _sep, dev = addr.partition("%")
    addr = addr.strip("[]")
    if addr.startswith("127.") or addr == "::1":
        return None
    num = int(port) if port.isdigit() else 0
    if proto == "udp" and num in (68, 546, 41641):  # DHCP, DHCPv6, Tailscale
        return "service"
    try:
        ip = ipaddress.ip_address(addr)
        tail = any(ip in net for net in TAILNETS if ip.version == net.version)
    except ValueError:  # «*» — все адреса
        tail = False
    if tail or dev == "tailscale0":
        # случайный высокий порт на самом интерфейсе открывает tailscaled для связи между устройствами
        return "service" if dev == "tailscale0" and num >= 32768 else "tailscale"
    return "public"


def port_zones(text: str) -> dict[str, str]:
    """{"tcp/22": "public", …} из ss -H -tuln. Порт на нескольких адресах получает самую открытую группу."""
    order = ("public", "tailscale", "service")
    zones: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        zone = port_zone(parts[0], parts[4])
        if zone is None:
            continue
        name = f"{parts[0]}/{parts[4].rpartition(':')[2]}"
        if name not in zones or order.index(zone) < order.index(zones[name]):
            zones[name] = zone
    return zones


def confirm_new_ports(new: list[str], pending: list[str]) -> tuple[list[str], list[str]]:
    """Новый порт считаем открытым, только если он есть и на второй проверке подряд.

    Так не шумят сокеты, которые живут секунды (например, tailscaled на миг открывает случайные UDP-порты,
    когда опрашивает роутер). Возвращает (подтверждённые, ждущие следующей проверки); порт, который успел
    закрыться, просто выпадает из ожидания."""
    was = set(pending)
    return sorted(p for p in new if p in was), sorted(p for p in new if p not in was)


def listening_ports() -> dict[str, str] | None:
    """Порты TCP/UDP, открытые не только на localhost, с группой: {"tcp/22": "public"}."""
    out = run(["ss", "-H", "-tuln"])
    return None if out is None else port_zones(out)


def port_alert_text(port: str, zone: str | None) -> str | None:
    """Текст про новый порт. Служебные меняются сами (tailscaled берёт случайные), о них не пишем."""
    if zone == "service":
        return None
    if zone == "tailscale":
        return _('🔒 Новый порт, доступен только через Tailscale: {p}', p=port)
    return _('🚪 Новый открытый наружу порт: {p}', p=port)


# ---------- Обновления ----------

def security_updates() -> list[str] | None:
    pkgs = pkgupdates.upgradable()
    return None if pkgs is None else [p.name for p in pkgs if p.security]


# ---------- Сигнал «я жив» ----------

def heartbeat(url: str) -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "monitor-bot"}),
                                    timeout=10) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


# ---------- Статистика попыток ----------

DAILY_KEEP = 8      # дней статистики для недельного отчёта
DAILY_MAX_IPS = 300  # больше адресов за день не храним (оставляем самых активных)


def record_failures(state, failed: dict[str, int], now: float) -> None:
    """Счётчики для правила подсети (сутки) и для недельного отчёта (по дням UTC)."""
    for ip, n in failed.items():
        cur = state.fail_ips.get(ip)
        total = cur[0] if cur and now - cur[1] < 86400 else 0
        state.fail_ips[ip] = [total + n, now]
    state.fail_ips = {ip: v for ip, v in state.fail_ips.items() if now - v[1] < 86400}
    if failed:
        state.ssh_fail_total[""] = state.ssh_fail_total.get("", 0) + sum(failed.values())  # для отчёта за период
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        d = state.ssh_daily.setdefault(day, {})
        for ip, n in failed.items():
            d[ip] = d.get(ip, 0) + n
        if len(d) > DAILY_MAX_IPS:
            state.ssh_daily[day] = dict(sorted(d.items(), key=lambda x: -x[1])[:DAILY_MAX_IPS])
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(now - DAILY_KEEP * 86400))
    state.ssh_daily = {k: v for k, v in state.ssh_daily.items() if k > cutoff}


def ssh_week_lines(state, now: float) -> list[str]:
    """Строки для недельного отчёта: сколько было попыток подбора, откуда, сколько заблокировано."""
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(now - 7 * 86400))
    by_ip: dict[str, int] = {}
    for day, d in state.ssh_daily.items():
        if day > cutoff:
            for ip, n in d.items():
                by_ip[ip] = by_ip.get(ip, 0) + n
    if not by_ip:
        return []
    total = sum(by_ip.values())
    nets: dict[str, int] = {}
    for ip, n in by_ip.items():
        nets[net24(ip) or ip] = nets.get(net24(ip) or ip, 0) + n
    top = ", ".join(f"{t} ({n})" for t, n in sorted(nets.items(), key=lambda x: -x[1])[:3])
    blocked = [t for t in state.autobans]
    lines = [_('🛡 Подбор пароля SSH: {total} попыток с {len} IP. Больше всего: {top}',
               total=total, len=len(by_ip), top=top)]
    if blocked:
        lines.append(_('  Сейчас в автобане: {len} (подсетей: {sum})',
                       len=len(blocked), sum=sum('/' in t for t in blocked)))
    return lines


# ---------- Итерация ----------

def events(cfg: dict, state, now: float, muted: bool, quiet: bool,
           ssh_text_fn=None, ports_fn=listening_ports, updates_fn=pkgupdates.upgradable, clock=None) -> list:
    """clock — который час прямо сейчас: now — начало проверки, а до чтения журнала может пройти полминуты."""
    from checks import Alert, late_event  # избегаем циклического импорта

    out: list = []
    # SSH читаем всегда, даже когда уведомления выключены: иначе в это время не работал бы автобан
    # и не запоминались бы свои IP. При выключенных уведомлениях только не шлём сообщения.
    if cfg.get("ssh_alerts", True):
        since = state.ssh_checked
        # читаем ровно до этого момента и с него же продолжим: одна попытка не посчитается дважды
        at = int(clock() if clock else now)
        ssh_text_fn = ssh_text_fn or (lambda s: ssh_log(s, at))
        text = None
        if since:
            # не дальше часа назад: после долгой паузы старые попытки для автобана уже не важны
            text = ssh_text_fn(max(int(since), int(now) - FAIL_KEEP))
        if not since or text is not None:
            state.ssh_checked = at  # журнал не прочитался — окно не теряем, прочитаем в следующий раз
        if since:
            if text:
                accepted, failed = parse_ssh(text)
                for user, ip, method, fp in accepted:
                    if is_deploy(cfg, ip, fp):
                        # автодеплой: адрес каждый раз новый (GitHub Actions), в «свои» IP его не записываем
                        # и не шумим; перезапуск контейнера следом будет считаться деплоем
                        state.deploy_at = now
                        state.log.append([now, "deploy"])
                        continue
                    new = ip not in state.known_ips
                    if new:
                        state.known_ips.append(ip)
                    state.known_ip_at[ip] = now
                    if new or cfg.get("ssh_alert_all_logins"):
                        tag = _('с нового IP') if new else ""
                        a = Alert(_('🔐 Вход по SSH: {user} {tag} {ip} ({method})',
                                    user=user, tag=tag, ip=ip, method=method).replace("  ", " "), None, "event")
                        out.append(late_event(cfg, state, a, now) if muted else a)
                        state.log.append([now, f"ssh:{ip}"])
                for ip, n in failed.items():
                    state.ssh_failed.append([now, ip, n])
                record_failures(state, failed, now)
        state.ssh_failed = [x for x in state.ssh_failed if now - x[0] < FAIL_KEEP]
        recent = [x for x in state.ssh_failed if now - x[0] < 600]
        total = sum(x[2] for x in recent)
        threshold = cfg.get("ssh_fail_threshold", 30)
        if threshold and total >= threshold and not quiet and not muted and now - state.ssh_fail_alert_at >= 3600:
            by_ip: dict[str, int] = {}
            for __, ip, n in recent:
                by_ip[ip] = by_ip.get(ip, 0) + n
            top = ", ".join(f"{ip} ({n})" for ip, n in sorted(by_ip.items(), key=lambda x: -x[1])[:3])
            worst = max(by_ip.items(), key=lambda x: x[1])[0]
            out.append(Alert(_('🛡 Подбор пароля по SSH: {total} неудачных попыток за 10 мин. Чаще всего: {top}',
                               total=total, top=top),
                             f"brute:{worst}", "event"))
            state.ssh_fail_alert_at = now
            state.log.append([now, "ssh_bruteforce"])

    if muted:
        return out  # порты и обновления проверим, когда уведомления включатся

    # Порты
    if cfg.get("port_alerts", True):
        ports = ports_fn()
        if ports is not None:
            if not state.known_ports:
                state.known_ports = sorted(ports)  # первый запуск: запоминаем как норму
            else:
                new, state.pending_ports = confirm_new_ports(sorted(set(ports) - set(state.known_ports)),
                                                             state.pending_ports)
                for p in new:
                    text = port_alert_text(p, ports.get(p) if isinstance(ports, dict) else None)
                    if text:
                        out.append(Alert(text, None, "event"))
                        state.log.append([now, f"port:{p}"])
                if new:
                    state.known_ports = sorted(set(state.known_ports) | set(new))

    # Обновления пакетов — раз в 6 часов, напоминание не чаще раза в сутки. По умолчанию пишем, только если
    # есть обновления безопасности; update_alerts_all — и об обычных. Под сообщением кнопка со списком.
    if cfg.get("update_alerts", True) and now - state.updates_checked >= 6 * 3600:
        state.updates_checked = now
        pkgs = updates_fn() or []
        sec = [p.name for p in pkgs if p.security]
        if not sec:
            pkgs = [p for p in pkgs if not p.held]  # отложенные Ubuntu поставить всё равно нельзя — не напоминаем
        if (sec or (pkgs and cfg.get("update_alerts_all"))) and not quiet and now - state.updates_alert_at >= 86400:
            state.updates_alert_at = now
            if sec:
                text = _('🩹 Доступны обновления безопасности Ubuntu: {len} ({names})',
                         len=len(sec), names=pkgupdates.names_short(sec))
                if len(pkgs) > len(sec):
                    text += _('. Всего обновлений: {len}', len=len(pkgs))
            else:
                text = _('📦 Доступны обновления Ubuntu: {len} ({names})',
                         len=len(pkgs), names=pkgupdates.names_short([p.name for p in pkgs]))
            out.append(Alert(text, "apt:updates", "event"))
    return out

"""Действия над сервером из Telegram. Всё, что требует root, идёт через deploy/monitor-bot-action и sudo."""
from __future__ import annotations

import os
import secrets
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil
import pkgupdates
from i18n import N_, _

HELPER = pkgupdates.HELPER
CONFIRM_TTL = 120  # секунд на подтверждение
LOG_MAX_BYTES = 1_000_000   # actions.log больше этого — обрезаем до последних LOG_KEEP_LINES строк
LOG_KEEP_LINES = 5000
# Как в помощнике monitor-bot-action: такие процессы он не останавливает
PROTECTED = {"init", "dockerd", "docker-proxy", "dbus-daemon", "dbus-broker", "polkitd", "rsyslogd", "agetty",
             "ufw", "iptables", "nft", "chronyd", "monitor-bot-act"}
# Не предлагаем и не останавливаем, хотя помощник мог бы: связь с приложениями (сам после SIGTERM не поднимется)
# и агент хостинга
KEEP = {"tailscaled", "qemu-ga"}
PROTECTED_PREFIXES = ("systemd", "containerd", "sshd", "apt", "dpkg", "unattended-upgr")
HELPER_ERRORS = {
    "refused: this IP has an open SSH session": N_('с этого IP сейчас открыта SSH-сессия, не блокирую'),
    "refused: local or special address": N_('это локальный или служебный адрес'),
    "ufw is not active": N_('фаервол ufw выключен'),
    "not banned by monitor-bot": N_('этот IP блокировал не бот'),
    "unknown command": N_('помощник на сервере не обновлён (нет такой команды)'),
    "refused: bot update is running": N_('это процесс обновления бота, его нельзя останавливать'),
    "refused: package upgrade is running": N_('это установка обновлений пакетов, её нельзя прерывать'),
    "package upgrade is already running": N_('установка обновлений уже идёт'),
    "package upgrade is running": N_('идёт установка обновлений, списки обновлю после неё'),
}


@dataclass
class Pending:
    kind: str                 # ctr / svc / kill / clean / reboot
    arg: str = ""
    chat_id: int = 0
    expires: float = 0.0
    stage: int = 1            # для перезагрузки нужно два подтверждения
    extra: dict = field(default_factory=dict)


class Actions:
    def __init__(self, log_path: Path, helper: str | None = None):
        self.log_path = log_path
        self.helper = helper or HELPER  # при вызове, а не при импорте: тесты подменяют HELPER
        self.pending: dict[str, Pending] = {}
        self.after = None  # что сделать после удачного действия (ставит tgcore)

    # ---------- подтверждения ----------

    def ask(self, kind: str, arg: str, chat_id: int, **extra) -> str:
        now = time.time()
        self.pending = {k: p for k, p in self.pending.items() if p.expires > now}
        token = secrets.token_hex(4)
        self.pending[token] = Pending(kind, arg, chat_id, now + CONFIRM_TTL, 1, extra)
        return token

    def take(self, token: str, chat_id: int) -> Pending | None:
        p = self.pending.get(token)
        if not p or p.chat_id != chat_id:
            return None  # чужое подтверждение не трогаем
        if p.expires < time.time():
            self.pending.pop(token, None)
            return None
        return p

    def drop(self, token: str) -> None:
        self.pending.pop(token, None)

    # ---------- выполнение ----------

    def _helper(self, *args: str, timeout: int = 300) -> tuple[bool, str]:
        try:
            r = subprocess.run(["sudo", "-n", self.helper, *args], capture_output=True, text=True,
                               timeout=timeout)
        except Exception as e:  # noqa: BLE001
            return False, str(e)
        out = (r.stdout + r.stderr).strip()
        if "a password is required" in out or "not allowed" in out:
            out = _('нет прав: на сервере не настроено правило sudo для бота (см. README)')
        out = _(HELPER_ERRORS[out.strip()]) if out.strip() in HELPER_ERRORS else out
        return r.returncode == 0, out

    def restart_container(self, name: str) -> tuple[bool, str]:
        import checks  # docker идёт через помощник, если он установлен (без группы docker)
        if not checks.valid_container(name):
            return False, _('неверное имя контейнера')
        r = checks.docker("restart", name, timeout=120)
        if r is None:
            return False, _('docker недоступен')
        return r.returncode == 0, (r.stdout + r.stderr).strip()

    def restart_service(self, name: str) -> tuple[bool, str]:
        return self._helper("restart-service", name, timeout=150)

    def kill(self, pid: int, name: str, created: float) -> tuple[bool, str]:
        try:
            p = psutil.Process(pid)
            if is_protected(name):   # кнопка из старого сообщения
                return False, _('Это системный процесс, его останавливать нельзя')
            if p.name() != name or abs(p.create_time() - created) > 1:
                return False, _('процесс уже завершился (PID занят другим процессом)')
        except psutil.NoSuchProcess:
            return False, _('процесс уже завершился')
        return self._helper("kill", str(pid), timeout=15)

    def cleanup_estimate(self) -> str:
        ok, out = self._helper("cleanup-estimate", timeout=60)
        return out if ok else _('оценить не удалось: {out}', out=out)

    def cleanup(self) -> tuple[bool, str]:
        return self._helper("cleanup", timeout=600)

    def reboot(self) -> tuple[bool, str]:
        return self._helper("reboot", timeout=15)

    def execute(self, p: Pending) -> tuple[bool, str]:
        if p.kind == "ctr":
            res = self.restart_container(p.arg)
        elif p.kind == "svc":
            res = self.restart_service(p.arg)
        elif p.kind == "kill":
            res = self.kill(int(p.arg), p.extra.get("name", ""), p.extra.get("created", 0))
        elif p.kind == "clean" and p.arg:  # «🧹 Очистка» по категориям (помощник с clean)
            import cleanup
            ok, out = self._helper("clean", p.arg, timeout=1300) if cleanup.valid(p.arg) \
                else (False, _('неверная цель: {target}', target=p.arg))
            res = (ok, cleanup.result_text(ok, out))
        elif p.kind == "clean":
            res = self.cleanup()
        elif p.kind == "reboot":
            res = self.reboot()
        elif p.kind == "update":
            res = self._helper("update", p.arg, timeout=30)
        elif p.kind == "ban":
            res = self._helper("ban-ip", p.arg, timeout=30)
        elif p.kind == "unban":
            res = self._helper("unban-ip", p.arg, timeout=30)
        elif p.kind == "apt":
            res = self._helper("apt-upgrade", p.arg, timeout=30)
        elif p.kind == "aptall":  # на всех серверах: каждый запуск — ещё и своей строкой в журнале
            import fleet
            res = fleet.install(p)
        elif p.kind == "img":  # «⬆️ Обновить» образ контейнера (помощник с image-update)
            import images
            ok, out = self._helper("image-update", p.arg, timeout=2500)
            res = (images.update_ok(out), images.result_text(ok, out))
        elif p.kind == "prunebak":
            res = self._helper("prune-bak", p.arg, timeout=300)
        elif p.kind in ("rsvc", "rctr", "rban", "runban", "rreboot", "rapt", "rkill", "rclean", "rimg"):  # агент
            import remote
            res = remote.execute(p.kind, p.arg)
            if p.kind == "rimg":
                import images
                res = (res[0] and images.update_ok(res[1]), images.result_text(*res))
            if p.kind == "rclean" and not p.arg.endswith(remote.SEP + "-"):
                import cleanup
                res = (res[0], cleanup.result_text(*res))
        else:
            res = (False, _('неизвестное действие'))
        self.log(p, *res)
        if res[0] and self.after is not None:
            self.after(p)
        return res

    # ---------- журнал ----------

    def log(self, p: Pending, ok: bool, out: str) -> None:
        line = "\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), str(p.chat_id), describe(p),
                          "ok" if ok else "error", out.replace("\n", " ")[:300]])
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            if self.log_path.stat().st_size > LOG_MAX_BYTES:
                self.trim()
        except OSError:
            pass

    def trim(self, keep: int | None = None) -> None:
        """Журнал без конца не растёт: оставляем последние keep строк (каждый автобан — строка)."""
        lines = self.log_path.read_text(encoding="utf-8").splitlines()[-(keep or LOG_KEEP_LINES):]
        tmp = self.log_path.with_name(self.log_path.name + ".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.log_path)

    def since(self, ts: float) -> list[list[str]]:
        """Строки журнала не старше ts, старые первыми: [время, chat_id, что, ok|error, вывод]."""
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for ln in lines:
            r = ln.split("\t")
            try:
                if len(r) >= 4 and time.mktime(time.strptime(r[0], "%Y-%m-%d %H:%M:%S")) >= ts:
                    out.append(r)
            except (ValueError, OverflowError):
                continue
        return out

    def last(self, n: int = 10) -> list[list[str]]:
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        return [ln.split("\t") for ln in lines[-n:]][::-1]


def describe(p: Pending) -> str:
    if p.kind in ("rsvc", "rctr", "rban", "runban", "rreboot", "rapt", "rkill", "rclean", "rimg"):  # «сервер|цель»
        srv, __, target = p.arg.partition("|")
        if p.kind == "rkill":
            target = target.split("-")[0]  # «PID-время запуска» → PID
        return describe(Pending(p.kind[1:], target, p.chat_id, p.expires, p.stage, p.extra)) + f" · {srv}"
    if p.kind == "aptall":
        return _('установка обновлений на всех серверах: {what} ({names})', what=pkgupdates.mode_text(p.arg),
                 names=", ".join(p.extra.get("titles") or []))
    if p.kind == "clean" and p.arg not in ("", "-"):
        import cleanup
        return cleanup.describe(p.arg)
    return {
        "ctr": _('перезапуск контейнера {arg}', arg=p.arg),
        "svc": _('перезапуск службы {arg}', arg=p.arg),
        "kill": _('остановка процесса {name} (PID {arg})', name=p.extra.get('name', '?'), arg=p.arg),
        "clean": _('очистка места'),
        "reboot": _('перезагрузка сервера'),
        "update": _('обновление бота до {arg}', arg=p.arg[:7]),
        "prunebak": _('удаление старых копий кода'),
        "img": _('обновление образа контейнера {arg}', arg=p.arg),
        "apt": _('установка обновлений пакетов: {what}', what=pkgupdates.mode_text(p.arg)),
        "ban": _('блокировка IP {arg}', arg=p.arg),
        "unban": _('разблокировка IP {arg}', arg=p.arg),
    }.get(p.kind, p.kind)


def is_protected(name: str) -> bool:
    """Системный процесс: не останавливаем ни здесь, ни на других серверах."""
    return name in PROTECTED or name in KEEP or name.startswith(PROTECTED_PREFIXES)


def top_for_kill(n: int = 8) -> list[tuple[int, str, float, float]]:
    """[(pid, name, cpu%, create_time)] — кандидаты на остановку, без ядра и системных процессов."""
    procs = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
        try:
            if p.info["pid"] <= 2 or not p.info["cmdline"]:
                continue
            p.cpu_percent(None)
            procs.append(p)
        except psutil.Error:
            continue
    time.sleep(1)
    rows = []
    for p in procs:
        try:
            name = p.info["name"] or "?"
            if is_protected(name):
                continue
            rows.append((p.info["pid"], name, p.cpu_percent(None), p.info["create_time"]))
        except psutil.Error:
            continue
    rows.sort(key=lambda r: r[2], reverse=True)
    return rows[:n]

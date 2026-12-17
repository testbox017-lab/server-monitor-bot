"""«🧹 Очистка» (cleanup.py, помощник clean-scan/clean, агент v14). Настоящие файлы сервера, sudo, ssh и docker
не трогаются: папки подменяются временными, subprocess и агент — заглушками."""

import ast
import asyncio
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402  общий config.yaml и data_dir во временной папке

SRV = {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}
SHARED = ("_clean_sh", "_clean_size", "_clean_old_logs", "_clean_tree", "_clean_old_baks", "_clean_autoremove",
          "clean_scan", "clean_cats", "clean_apply")
CONSTS = ("CLEAN_CATS", "CLEAN_JOURNAL_LIMIT", "CLEAN_LOG_DIRS", "CLEAN_LOG_SKIP", "CLEAN_ROTATED_ONLY", "CLEAN_LOG_AGE", "CLEAN_ROTATED_RE",
          "CLEAN_BAK_DIRS", "CLEAN_BAK_RE", "CLEAN_BAK_KEEP", "CLEAN_BAK_AGE", "CLEAN_LOCK", "CLEAN_ENV")
SCAN = {"docker": {"bytes": 1_500_000_000, "count": 2, "items": ["abc", "def"]},
        "journal": {"bytes": 0, "count": 0, "items": ["150M"]},
        "apt": {"bytes": 50_000_000, "count": 3, "items": []},
        "logs": {"bytes": 2_000_000, "count": 1, "items": ["/var/log/syslog.4.gz"]},
        "baks": {"bytes": 300_000_000, "count": 1, "items": ["/opt/monitor_bot.bak-update-20261201"]},
        "pkgs": {"bytes": 200_000_000, "count": 1, "items": ["linux-image-7.0.0-40-generic"]}}


def load(name: str, mod: str):
    loader = importlib.machinery.SourceFileLoader(mod, str(ROOT / "deploy" / name))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(mod, loader))
    loader.exec_module(m)
    return m


def top_level(path: Path) -> tuple[dict, dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    funcs = {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
    consts = {t.id: ast.dump(n.value) for n in tree.body if isinstance(n, ast.Assign)
              for t in n.targets if isinstance(t, ast.Name)}
    return funcs, consts


class SharedCodeTest(unittest.TestCase):
    def test_helper_and_agent_clean_the_same_way(self):
        hf, hc = top_level(ROOT / "deploy" / "monitor-bot-action")
        af, ac = top_level(ROOT / "deploy" / "monitor-agent")
        for name in SHARED:
            self.assertEqual(hf[name], af[name], name)
        for name in CONSTS:
            self.assertEqual(hc[name], ac[name], name)

    def test_bot_knows_the_same_categories(self):
        import cleanup
        h = load("monitor-bot-action", "monitor_bot_action_clean0")
        self.assertEqual(cleanup.CATS, h.CLEAN_CATS)

    def test_backup_folders_are_not_scanned(self):
        h = load("monitor-bot-action", "monitor_bot_action_clean1")
        for d in h.CLEAN_BAK_DIRS + h.CLEAN_LOG_DIRS:
            self.assertNotIn("backup", d)
            self.assertFalse(d.startswith(("/var/backups", "/var/lib/monitor_bot")), d)


@unittest.skipUnless(sys.platform.startswith("linux"), "помощник — только Linux")
class HelperCleanTest(unittest.TestCase):
    def setUp(self):
        self.h = load("monitor-bot-action", "monitor_bot_action_clean")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def touch(self, rel: str, size: int = 10, age_days: float = 0, is_dir: bool = False) -> Path:
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if is_dir:
            p.mkdir()
            (p / "f").write_bytes(b"x" * size)
        else:
            p.write_bytes(b"x" * size)
        t = time.time() - age_days * 86400
        os.utime(p, (t, t))
        return p

    def test_size(self):
        h = self.h
        self.assertEqual(h._clean_size("1.5GB"), 1_500_000_000)
        self.assertEqual(h._clean_size("512kB"), 512_000)
        self.assertEqual(h._clean_size("0B"), 0)
        self.assertEqual(h._clean_size("1.1G", 1024), int(1.1 * 1024 ** 3))
        self.assertEqual(h._clean_size("96M", 1024), 96 * 1024 ** 2)
        self.assertEqual(h._clean_size("?"), 0)

    def test_cats(self):
        h = self.h
        self.assertEqual(h.clean_cats("docker,logs"), ["docker", "logs"])
        for bad in ("", "docker,docker", "rm", "docker,/etc", "docker;reboot"):
            self.assertIsNone(h.clean_cats(bad), bad)

    def test_old_baks_keep_two_newest_and_young(self):
        h = self.h
        old1 = self.touch("opt/monitor_bot.bak-a", age_days=30, is_dir=True)
        old2 = self.touch("opt/monitor_bot.bak-b", age_days=20, is_dir=True)
        self.touch("opt/monitor_bot.bak-c", age_days=10, is_dir=True)
        self.touch("opt/monitor_bot.bak-d", age_days=5, is_dir=True)
        self.touch("sbin/monitor-agent.bak-v1", age_days=40)
        self.touch("sbin/monitor-agent.bak-v2", age_days=39)
        young = self.touch("sbin/x.bak-1", age_days=1)
        self.touch("sbin/x.bak-2", age_days=0.5)
        self.touch("sbin/x.bak-3", age_days=0.1)
        self.touch("sbin/settings.json.bak", age_days=90)       # без «-метки» — не наша копия
        self.touch("sbin/monitor-agent", age_days=90)
        os.symlink(old1, self.d / "opt" / "z.bak-link1")
        dirs = (str(self.d / "opt"), str(self.d / "sbin"), str(self.d / "nope"))
        with mock.patch.object(h, "CLEAN_BAK_DIRS", dirs):
            found = [p for p, _s in h._clean_old_baks(time.time())]
        self.assertEqual(found, sorted([str(old1), str(old2)]))   # x.bak-1 моложе 3 дней — остаётся
        self.assertNotIn(str(young), found)

    def test_old_logs_only_rotated_and_old(self):
        h = self.h
        log = self.d / "log"
        a = self.touch("log/syslog.2.gz", age_days=10)
        b = self.touch("log/nginx/access.log.1", age_days=8)
        c = self.touch("log/btmp-20261101", age_days=40)
        self.touch("log/syslog", age_days=30)               # текущий лог
        self.touch("log/syslog.1", age_days=1)              # свежий
        self.touch("log/journal/abc/system@1.journal.gz", age_days=30)
        crash = self.touch("crash/app.crash", age_days=9)
        with mock.patch.object(h, "CLEAN_LOG_DIRS", (str(log), str(self.d / "crash"))), \
             mock.patch.object(h, "CLEAN_LOG_SKIP", (str(log / "journal"),)), \
             mock.patch.object(h, "CLEAN_ROTATED_ONLY", str(log)):
            found = [p for p, _s in h._clean_old_logs(time.time())]
        self.assertEqual(found, sorted([str(a), str(b), str(c), str(crash)]))

    def test_apply_removes_what_it_finds_now(self):
        h = self.h
        old = self.touch("opt/monitor_bot.bak-a", age_days=30, is_dir=True)
        for n in "bcd":
            self.touch(f"opt/monitor_bot.bak-{n}", age_days=1)   # моложе 3 дней — остаются все
        with mock.patch.object(h, "CLEAN_BAK_DIRS", (str(self.d / "opt"),)), \
             mock.patch.object(h, "CLEAN_LOCK", str(self.d / "lock")):
            res = h.clean_apply(["baks"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["lines"], ["baks: ok removed 1"])
        self.assertFalse(old.exists())
        self.assertEqual(len(list((self.d / "opt").iterdir())), 3)

    def test_apply_commands(self):
        h = self.h
        calls = []

        def sh(cmd, timeout=120):
            calls.append(cmd)
            return True, "Total reclaimed space: 1GB"
        with mock.patch.object(h, "_clean_sh", sh), mock.patch.object(h.shutil, "which", return_value="/x"), \
             mock.patch.object(h, "apt_busy", return_value=False), \
             mock.patch.object(h, "CLEAN_LOCK", str(self.d / "lock")):
            res = h.clean_apply(["docker", "journal", "apt", "pkgs"])
        self.assertTrue(res["ok"])
        self.assertEqual([c[:3] for c in calls], [["docker", "image", "prune"], ["docker", "builder", "prune"],
                                                  ["journalctl", "--vacuum-size=200M"], ["apt-get", "clean"],
                                                  ["apt-get", "-y", "-q"]])
        self.assertIn("autoremove", calls[-1])
        with mock.patch.object(h, "_clean_sh", sh), mock.patch.object(h, "apt_busy", return_value=True), \
             mock.patch.object(h, "CLEAN_LOCK", str(self.d / "lock")):
            res = h.clean_apply(["pkgs"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["lines"], ["pkgs: error package upgrade is running"])

    def test_scan(self):
        h = self.h
        out = {"docker images": "aaa\t1.5GB\nbbb\t500MB", "docker system df": "Images\t2GB (50%)\nBuild Cache\t100MB",
               "journalctl --disk-usage": "Archived and active journals take up 456.0M in the file system.",
               "apt-get -s autoremove": "NOTE\nRemv linux-image-1 [1]\nRemv libfoo [2]",
               "dpkg-query": "linux-image-1\t1000\nlibfoo\t24"}

        def sh(cmd, timeout=120):
            j = " ".join(cmd)
            return next(((True, v) for k, v in out.items() if j.startswith(k)), (False, ""))
        with mock.patch.object(h, "_clean_sh", sh), mock.patch.object(h.shutil, "which", return_value="/x"), \
             mock.patch.object(h, "CLEAN_BAK_DIRS", ()), mock.patch.object(h, "CLEAN_LOG_DIRS", ()):
            res = h.clean_scan()
        self.assertEqual(res["docker"]["bytes"], 2_100_000_000)
        self.assertEqual(res["docker"]["count"], 2)
        self.assertEqual(res["journal"]["bytes"], int(456 * 1024 ** 2) - 200 * 1024 ** 2)
        self.assertEqual(res["pkgs"], {"bytes": 1024 * 1024, "count": 2, "items": ["linux-image-1", "libfoo"]})
        self.assertEqual(res["logs"]["count"], 0)

    def test_clean_runs_in_own_unit(self):
        h = self.h
        done = subprocess.CompletedProcess([], 0, '{"ok": true, "freed": 5, "lines": []}\n', "")
        with mock.patch.object(h, "run", return_value=done) as r, mock.patch("builtins.print") as pr:
            h.main(["clean", "docker,apt"])
        cmd = r.call_args.args[0]
        self.assertEqual(cmd[0], "systemd-run")
        self.assertIn("--wait", cmd)
        self.assertEqual(cmd[-2:], ["clean-run", "docker,apt"])
        pr.assert_called_once_with('{"ok": true, "freed": 5, "lines": []}')
        for argv in (["clean", "rm"], ["clean"], ["clean-scan", "x"]):
            with self.assertRaises(SystemExit), mock.patch("builtins.print"):
                h.main(argv)
        with mock.patch.dict(os.environ, {"SUDO_USER": "monitor"}), self.assertRaises(SystemExit), \
             mock.patch("builtins.print") as pr:
            h.main(["clean-run", "docker"])
        self.assertIn("run via", pr.call_args.args[0])


@unittest.skipUnless(sys.platform.startswith("linux"), "агент — только Linux")
class AgentCleanTest(unittest.TestCase):
    def setUp(self):
        self.a = load("monitor-agent", "monitor_agent_clean")

    def test_parse_and_run(self):
        a = self.a
        self.assertEqual(a.parse_action("clean-scan"), ["clean-scan"])
        self.assertEqual(a.parse_action("clean docker,baks"), ["clean", "docker,baks"])
        for bad in ("clean", "clean rm", "clean docker baks", "clean-scan x", "clean docker,docker"):
            self.assertIsNone(a.parse_action(bad), bad)
        with mock.patch.object(a, "clean_scan", return_value={"apt": {"bytes": 1, "count": 1, "items": []}}):
            self.assertEqual(json.loads(a.action(["clean-scan"])["out"])["apt"]["bytes"], 1)
        with mock.patch.object(a, "clean_apply", return_value={"ok": True, "freed": 7, "lines": ["apt: ok"]}) as ca:
            res = a.action(["clean", "apt"])
        ca.assert_called_once_with(["apt"])
        self.assertTrue(res["ok"])
        self.assertEqual(json.loads(res["out"])["freed"], 7)


class BotCleanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(test_bot.CONF)]
        import bot
        cls.bot = bot

    def setUp(self):
        import cleanup
        cleanup.SEL.clear()

    def press(self, data):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        upd.callback_query.data = data
        upd.callback_query.answer = mock.AsyncMock()
        upd.callback_query.edit_message_text = mock.AsyncMock()
        asyncio.run(self.bot.on_button(upd, mock.MagicMock()))
        return upd

    @staticmethod
    def cbs(markup):
        return [x.callback_data for r in markup.inline_keyboard for x in r]

    def test_cards_have_cleanup_button(self):
        b = self.bot
        self.assertIn("cl:.:s", self.cbs(b.status_kb()))
        self.assertIn("act:clean", self.cbs(b.actions_menu()[1]))
        with mock.patch.dict(b.CFG, SRV):
            self.assertIn("cl:ovh:s", self.cbs(b.rcard_kb("ovh")))
            self.assertIn("cl:ovh:s", self.cbs(b.alert_kb("ovh|disk:/")))

    def test_local_flow(self):
        b = self.bot
        with mock.patch.object(b.ACT, "_helper", return_value=(True, json.dumps(SCAN))) as h:
            upd = self.press("act:clean")
        h.assert_called_once_with("clean-scan", timeout=180)
        text = upd.effective_message.reply_text.await_args.args[0]
        markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
        self.assertIn("Очистка", text)
        self.assertIn("/var/log/syslog.4.gz", text)
        self.assertIn("▫️ 📜 Журнал systemd сверх 200 МБ — нечего убирать", text)
        self.assertIn("⬜ 🧩", text)                        # пакеты — только если отметить самому
        cbs = self.cbs(markup)
        self.assertNotIn("cl:.:t:journal", cbs)
        self.assertIn("cl:.:go", cbs)
        upd = self.press("cl:.:t:pkgs")
        self.assertIn("✅ 🧩", upd.callback_query.edit_message_text.await_args.args[0])
        self.press("cl:.:t:docker")                         # Docker не трогаем
        upd = self.press("cl:.:go")
        text = upd.callback_query.edit_message_text.await_args.args[0]
        self.assertIn("Очистить на", text)
        self.assertNotIn("Docker", text)
        yes = upd.callback_query.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data
        res = json.dumps({"ok": True, "freed": 3 * 1024 ** 2, "lines": ["apt: ok", "logs: ok removed 1",
                                                                       "baks: ok removed 1", "pkgs: ok"]})
        with mock.patch.object(b.ACT, "_helper", return_value=(True, res)) as h:
            upd = self.press(yes)
        self.assertEqual(h.call_args.args, ("clean", "apt,logs,baks,pkgs"))
        self.assertIn("следующим сообщением", upd.callback_query.edit_message_text.await_args.args[0])
        out = upd.effective_message.reply_text.await_args.args[0]   # итог — новым сообщением (с уведомлением)
        self.assertIn("Освобождено: 3.0 МБ", out)
        self.assertIn("✅ старые копии", out)
        self.assertIn("очистка: кэш apt, старые логи, старые копии, ненужные пакеты", out)

    def test_stale_and_empty(self):
        upd = self.press("cl:.:go")
        self.assertIn("устарел", upd.callback_query.edit_message_text.await_args.args[0])
        empty = {c: {"bytes": 0, "count": 0, "items": []} for c in SCAN}
        with mock.patch.object(self.bot.ACT, "_helper", return_value=(True, json.dumps(empty))):
            upd = self.press("cl:.:s")
        self.assertNotIn("cl:.:go", self.cbs(upd.effective_message.reply_text.await_args.kwargs["reply_markup"]))

    def test_old_helper_falls_back(self):
        b = self.bot
        with mock.patch.object(b.ACT, "_helper", side_effect=[(False, "unknown command"), (True, "apt cache: 5 MB")]):
            upd = self.press("act:clean")
        self.assertIn("<pre>apt cache: 5 MB</pre>", upd.effective_message.reply_text.await_args.args[0])

    def test_remote_flow_and_command(self):
        b = self.bot
        with mock.patch.dict(b.CFG, SRV):
            upd = mock.MagicMock()
            upd.effective_chat.id = 42
            upd.effective_chat.type = "private"
            upd.effective_message.reply_text = mock.AsyncMock()
            ctx = mock.MagicMock()
            ctx.args = []
            with mock.patch.object(b.commands, "allowed", return_value=True):
                asyncio.run(b.cmd_clean(upd, ctx))
            self.assertEqual(self.cbs(upd.effective_message.reply_text.await_args.kwargs["reply_markup"]), ["cl:.:s", "cl:ovh:s"])
            with mock.patch.object(b.remote, "run_agent", return_value=(True, json.dumps(SCAN))) as ra:
                upd = self.press("cl:ovh:s")
            self.assertEqual(ra.call_args.args[1], ["clean-scan"])
            upd = self.press("cl:ovh:go")
            yes = upd.callback_query.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data
            res = json.dumps({"ok": False, "freed": 0, "lines": ["docker: error permission denied"]})
            with mock.patch.object(b.remote, "run_agent", return_value=(False, res)) as ra:
                upd = self.press(yes)
            self.assertEqual(ra.call_args.args[1], ["clean", "docker,apt,logs,baks"])
            self.assertEqual(ra.call_args.kwargs["timeout"], 1200)
            out = upd.effective_message.reply_text.await_args.args[0]
            self.assertIn("❌ Docker: permission denied", out)
            self.assertIn("· ovh", out)

    def test_agent_args(self):
        remote = self.bot.remote
        self.assertEqual(remote.agent_args("rclean", "docker,logs"), ["clean", "docker,logs"])
        self.assertIsNone(remote.agent_args("rclean", "docker;reboot"))
        self.assertIsNone(remote.agent_args("rclean", ""))


if __name__ == "__main__":
    unittest.main()

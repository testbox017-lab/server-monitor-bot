"""Автообновления (autoupd.py, помощник uu-status, агент v13 uu) и «бот замолчал» (silence.py, last-log/lastlog).
В сеть и в настоящие файлы сервера тесты не ходят: subprocess и open подменяются."""

import ast
import datetime as dt
import importlib.machinery
import importlib.util
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import autoupd  # noqa: E402
import i18n  # noqa: E402
import silence  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=UTC).timestamp()
SHARED = ("uu_status", "_log_ts", "last_log")


def load(name: str, mod: str):
    loader = importlib.machinery.SourceFileLoader(mod, str(ROOT / "deploy" / name))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(mod, loader))
    loader.exec_module(m)
    return m


def funcs(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}


UU_LOG = """2026-12-14 06:10:01,100 INFO Starting unattended upgrades script
2026-12-14 06:10:05,100 INFO All upgrades installed
2026-12-15 06:12:01,123 INFO Starting unattended upgrades script
2026-12-15 06:12:03,000 INFO Packages that will be upgraded: openssl libssl3t64
2026-12-15 06:12:40,000 ERROR Installing the upgrades failed!
"""


def fake_run(stdout_by_cmd: dict):
    def run(cmd, **kw):
        for key, out in stdout_by_cmd.items():
            if key in " ".join(cmd):
                if isinstance(out, tuple):
                    return subprocess.CompletedProcess(cmd, out[0], out[1], out[2] if len(out) > 2 else "")
                return subprocess.CompletedProcess(cmd, 0, out, "")
        return subprocess.CompletedProcess(cmd, 1, "", "")
    return run


class SharedCodeTest(unittest.TestCase):
    def test_helper_and_agent_have_same_functions(self):
        h = funcs(ROOT / "deploy" / "monitor-bot-action")
        a = funcs(ROOT / "deploy" / "monitor-agent")
        for name in SHARED:
            self.assertEqual(h[name], a[name], name)


class UuStatusTest(unittest.TestCase):
    def setUp(self):
        self.h = load("monitor-bot-action", "monitor_bot_action_uu")

    def status(self, conf: str, log: str, run_out: dict):
        files = {self.h.UU_CONF[0]: conf}

        real_open = open

        def fake_open(path, mode="r", *a, **kw):
            if path == self.h.UU_LOG:
                return io.BytesIO(log.encode())
            if path in files:
                return io.StringIO(files[path])
            if path in self.h.UU_CONF:
                raise FileNotFoundError(path)
            return real_open(path, mode, *a, **kw)
        with mock.patch("builtins.open", fake_open), mock.patch.object(self.h.subprocess, "run", fake_run(run_out)):
            return self.h.uu_status()

    def test_parse(self):
        st = self.status('APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n', UU_LOG,
                         {"is-enabled": "enabled\n", "show": "Result=exit-code\nExecMainExitTimestamp=@1765779160\n"})
        self.assertEqual((st["enabled"], st["timer"], st["result"], st["last_run"]), (True, True, "exit-code", 1765779160.0))
        self.assertEqual(st["upgraded"], ["openssl", "libssl3t64"])
        self.assertEqual(len(st["errors"]), 1)
        self.assertIn("failed", st["errors"][0])

    def test_disabled_and_never_ran(self):
        st = self.status('APT::Periodic::Unattended-Upgrade "0";', "", {"is-enabled": (1, "disabled\n"), "show": "Result=success\nExecMainExitTimestamp=\n"})
        self.assertEqual((st["enabled"], st["last_run"], st["upgraded"], st["errors"]), (False, None, [], []))
        st = self.status("", "", {})
        self.assertFalse(st["enabled"])

    def test_last_log(self):
        out = {"docker logs": ("0", "2026-12-15T10:00:00.123456789Z hello\n", "2026-12-15T11:00:00Z boom\n")}
        out["docker logs"] = (0, out["docker logs"][1], out["docker logs"][2])
        with mock.patch.object(self.h.subprocess, "run", fake_run(out)):
            t = self.h.last_log("ctr", "app")
        self.assertEqual(t, dt.datetime(2026, 12, 15, 11, 0, tzinfo=UTC).timestamp())
        with mock.patch.object(self.h.subprocess, "run", fake_run({"journalctl": "1765792800.5 host app[1]: hi\n"})):
            self.assertEqual(self.h.last_log("svc", "app"), 1765792800.5)
        with mock.patch.object(self.h.subprocess, "run", fake_run({"docker logs": ""})):
            self.assertIsNone(self.h.last_log("ctr", "app"))
        with mock.patch.object(self.h.subprocess, "run", fake_run({})):
            self.assertIsNone(self.h.last_log("ctr", "app"))

    def test_helper_commands(self):
        with mock.patch.object(self.h, "uu_status", return_value={"enabled": True}), \
             mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.h.main(["uu-status"])
        self.assertEqual(out.getvalue().strip(), '{"enabled": true}')
        with mock.patch.object(self.h, "last_log", return_value=1765792800.4), \
             mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.h.main(["last-log", "bankinfo_bot-bot-1"])
        self.assertEqual(out.getvalue().strip(), "1765792800")
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", new_callable=io.StringIO), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.h.main(["last-log", "bad name;rm"])

    def test_agent_lastlog(self):
        a = load("monitor-agent", "monitor_agent_uu")
        self.assertEqual(a.parse_action("lastlog ctr app-1"), ["lastlog", "ctr", "app-1"])
        self.assertEqual(a.parse_action("lastlog svc weather-bot"), ["lastlog", "svc", "weather-bot"])
        self.assertIsNone(a.parse_action("lastlog ctr a;b"))
        self.assertIsNone(a.parse_action("lastlog x app"))
        with mock.patch.object(a, "last_log", return_value=1765792800.0), mock.patch.object(a.shutil, "which", return_value="/usr/bin/docker"):
            self.assertEqual(a.action(["lastlog", "ctr", "app"]), {"ok": True, "out": "1765792800"})
        with mock.patch.object(a, "last_log", return_value=None):
            self.assertEqual(a.action(["lastlog", "svc", "app"]), {"ok": True, "out": ""})


class AutoupdTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_problems_once_and_cleared(self):
        ok = {"enabled": True, "timer": True, "last_run": NOW - 3600, "result": "success", "upgraded": [], "errors": []}
        st, msgs = autoupd.step({}, {}, "cx33", ok, NOW, UTC)
        self.assertEqual((msgs, st), ([], {"cx33": {}}))
        stale = dict(ok, last_run=NOW - 5 * 86400)
        st, msgs = autoupd.step({}, st, "cx33", stale, NOW, UTC)
        self.assertEqual(len(msgs), 1)
        self.assertIn("не запускались 5 дн.", msgs[0])
        self.assertTrue(msgs[0].startswith("<b>cx33</b>"))
        st, msgs = autoupd.step({}, st, "cx33", stale, NOW, UTC)
        self.assertEqual(msgs, [])
        st, msgs = autoupd.step({}, st, "cx33", None, NOW, UTC)  # не знаем — ничего не меняем
        self.assertIn("stale", st["cx33"])
        st, msgs = autoupd.step({}, st, "cx33", ok, NOW, UTC)
        self.assertEqual((msgs, st["cx33"]), ([], {}))

    def test_error_each_run(self):
        bad = {"enabled": True, "timer": True, "last_run": NOW - 3600, "result": "exit-code", "errors": ["E: dpkg was interrupted"]}
        st, msgs = autoupd.step({}, {}, "ovh", bad, NOW, UTC)
        self.assertIn("ошибкой: E: dpkg was interrupted", msgs[0])
        st, msgs = autoupd.step({}, st, "ovh", bad, NOW, UTC)
        self.assertEqual(msgs, [])
        st, msgs = autoupd.step({}, st, "ovh", dict(bad, last_run=NOW - 60), NOW, UTC)
        self.assertEqual(len(msgs), 1)  # новый неудачный запуск — снова пишем
        only_result = dict(bad, errors=[])
        self.assertIn("итог службы: exit-code", list(autoupd.problems({}, only_result, NOW, UTC).values())[0])

    def test_off(self):
        p = autoupd.problems({}, {"enabled": False, "timer": True}, NOW, UTC)
        self.assertEqual(list(p), ["off"])
        p = autoupd.problems({}, {"enabled": True, "timer": False, "last_run": NOW - 9 * 86400}, NOW, UTC)
        self.assertEqual(list(p), ["off"])
        self.assertEqual(autoupd.problems({"autoupd_max_days": 10}, {"enabled": True, "timer": True,
                                                                     "last_run": NOW - 9 * 86400}, NOW, UTC), {})

    def test_parse_and_week_line(self):
        self.assertIsNone(autoupd.parse("помощник на сервере не обновлён"))
        self.assertEqual(autoupd.parse('{"enabled": true}'), {"enabled": True})
        line = autoupd.week_line("cx33", {"enabled": True, "timer": True, "last_run": NOW - 3600,
                                          "result": "success", "upgraded": ["a", "b"]}, NOW, UTC)
        self.assertEqual(line, "cx33: последний запуск 15.12 11:00, поставлено пакетов: 2")
        self.assertIn("выключены", autoupd.week_line("x", {"enabled": False}, NOW, UTC))
        self.assertIsNone(autoupd.week_line("x", None, NOW, UTC))


class SilenceTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_entries(self):
        cfg = {"silence_alerts": {"bankinfo_bot-bot-1": 6, "ovh:weather-bot": "12", "bad name": 3, "x": 0, "y": "z"}}
        self.assertEqual(silence.entries(cfg), [("", "bankinfo_bot-bot-1", 6.0), ("ovh", "weather-bot", 12.0)])
        self.assertEqual(silence.entries({}), [])
        self.assertEqual(silence.entries({"silence_alerts": ["a"]}), [])

    def test_step_once_and_back(self):
        st, text = silence.step({}, "cx33", ":bot", "bot", 6, NOW - 7 * 3600, NOW, UTC)
        self.assertIn("🔇 bot молчит уже 7 ч", text)
        self.assertTrue(text.startswith("<b>cx33</b>"))
        st, text = silence.step(st, "cx33", ":bot", "bot", 6, NOW - 7 * 3600, NOW + 900, UTC)
        self.assertIsNone(text)  # уже писали
        st, text = silence.step(st, "cx33", ":bot", "bot", 6, None, NOW + 900, UTC)
        self.assertIsNone(text)  # не узнали
        st, text = silence.step(st, "cx33", ":bot", "bot", 6, NOW + 800, NOW + 900, UTC)
        self.assertIn("🔊 bot снова пишет в лог", text)
        self.assertEqual(st, {})
        st, text = silence.step(st, "cx33", ":bot", "bot", 6, NOW - 3600, NOW, UTC)
        self.assertEqual((st, text), ({}, None))

    def test_parse_and_journal(self):
        self.assertEqual(silence.parse_ts("1765792800\n"), 1765792800.0)
        self.assertIsNone(silence.parse_ts("помощник на сервере не обновлён"))
        self.assertIsNone(silence.parse_ts(""))
        cp = subprocess.CompletedProcess([], 0, "1765792800.25 host bot[1]: hi\n", "")
        with mock.patch.object(silence.subprocess, "run", return_value=cp):
            self.assertEqual(silence.journal_last("bot"), 1765792800.25)
        with mock.patch.object(silence.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            self.assertIsNone(silence.journal_last("bot"))


if __name__ == "__main__":
    unittest.main()

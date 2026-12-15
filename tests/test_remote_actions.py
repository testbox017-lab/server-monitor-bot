"""Остановка процесса и очистка места на другом сервере через агента. SSH и настоящий агент не вызываются."""

import asyncio
import importlib.machinery
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402  общий config.yaml и data_dir во временной папке

SRV = {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}
PROCS = [{"pid": 1, "name": "systemd", "cpu": 9.0, "rss": 1, "start": 10},
         {"pid": 900, "name": "sshd", "cpu": 5.0, "rss": 1, "start": 20},
         {"pid": 4242, "name": "python3", "cpu": 80.0, "rss": 1, "start": 777},
         {"pid": 5000, "name": "monitor-agent", "cpu": 1.0, "rss": 1, "start": 30},
         {"pid": 6000, "name": "node", "cpu": 3.0, "rss": 1, "start": 888}]


def load_agent():
    loader = importlib.machinery.SourceFileLoader("monitor_agent_ra", str(ROOT / "deploy" / "monitor-agent"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("monitor_agent_ra", loader))
    loader.exec_module(m)
    return m


class RemoteKillCleanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(test_bot.CONF)]
        import bot
        cls.bot = bot

    def update(self, data=None):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        q = upd.callback_query
        q.data = data
        q.answer = mock.AsyncMock()
        q.edit_message_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        return upd, ctx

    def press(self, data):
        upd, ctx = self.update(data)
        asyncio.run(self.bot.on_button(upd, ctx))
        return upd

    def test_agent_args_and_describe(self):
        import actions
        remote = self.bot.remote
        self.assertEqual(remote.agent_args("rkill", "4242-777"), ["kill", "4242", "777"])
        self.assertIsNone(remote.agent_args("rkill", "4242"))
        self.assertIsNone(remote.agent_args("rkill", "1;reboot-1"))
        self.assertEqual(remote.agent_args("rclean", "-"), ["cleanup"])
        p = actions.Pending("rkill", "ovh|4242-777", 42, 0, 1, {"name": "python3"})
        self.assertEqual(actions.describe(p), "остановка процесса python3 (PID 4242) · ovh")
        self.assertEqual(actions.describe(actions.Pending("rclean", "ovh|-", 42, 0, 1, {})), "очистка места · ovh")

    def test_kill_candidates_filter_and_old_agent(self):
        remote = self.bot.remote
        with mock.patch.dict(self.bot.CFG, SRV), \
             mock.patch.object(remote, "run_agent", return_value=(True, json.dumps(PROCS))) as ra:
            rows, err = remote.kill_candidates("ovh")
        self.assertEqual(ra.call_args.args[1], ["procs", "cpu", "30"])
        self.assertEqual([r["name"] for r in rows], ["python3", "node"])
        self.assertEqual(remote.KILL_NAMES[("ovh", "4242-777")], "python3")
        old = [{k: v for k, v in r.items() if k != "start"} for r in PROCS]
        with mock.patch.dict(self.bot.CFG, SRV), \
             mock.patch.object(remote, "run_agent", return_value=(True, json.dumps(old))):
            self.assertEqual(remote.kill_candidates("ovh"), (None, "агент на сервере не обновлён"))
        with mock.patch.dict(self.bot.CFG, SRV), \
             mock.patch.object(remote, "run_agent", return_value=(False, "command not allowed")):
            self.assertIn("агент на сервере не обновлён", remote.cleanup_estimate("ovh"))

    def test_menu_kill_flow(self):
        b = self.bot
        with mock.patch.dict(b.CFG, SRV), mock.patch.object(b.remote, "last_data", return_value={}):
            cbs = [x.callback_data for r in b.rmenu("ovh")[1].inline_keyboard for x in r]
            self.assertIn("rs:ovh:killmenu", cbs)
            self.assertIn("cl:ovh:s", cbs)
            with mock.patch.object(b.remote, "run_agent", return_value=(True, json.dumps(PROCS))):
                upd = self.press("rs:ovh:killmenu")
            markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
            self.assertEqual([x.callback_data for r in markup.inline_keyboard for x in r],
                             ["rs:ovh:do:kill:4242-777", "rs:ovh:do:kill:6000-888"])
            upd = self.press("rs:ovh:do:kill:4242-777")
            text = upd.effective_message.reply_text.await_args.args[0]
            self.assertIn("Остановить процесс <b>python3</b> (PID 4242)?", text)
            markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
            yes = markup.inline_keyboard[0][0].callback_data
            with mock.patch.object(b.remote, "run_agent", return_value=(True, "SIGTERM sent to 4242 (python3)")) as ra:
                upd = self.press(yes)
            self.assertEqual(ra.call_args.args[1], ["kill", "4242", "777"])
            self.assertIn("SIGTERM sent", upd.callback_query.edit_message_text.await_args.args[0])
            upd = self.press("rs:ovh:do:kill:1-2")        # не из списка — не спрашиваем
            self.assertIn("устарел", upd.effective_message.reply_text.await_args.args[0])

    def test_menu_clean_flow_old_agent(self):
        """Агент до v14 не знает clean-scan — прежняя «Очистить место»."""
        b = self.bot
        with mock.patch.dict(b.CFG, SRV):
            with mock.patch.object(b.remote, "run_agent",
                                   side_effect=[(False, "command not allowed"), (True, "journal: 300M")]) as ra:
                upd = self.press("rs:ovh:do:clean:-")
            self.assertEqual([c.args[1] for c in ra.call_args_list], [["clean-scan"], ["cleanup-estimate"]])
            text = upd.effective_message.reply_text.await_args.args[0]
            self.assertIn("<b>ovh</b>", text)
            self.assertIn("<pre>journal: 300M</pre>", text)
            yes = upd.effective_message.reply_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data
            with mock.patch.object(b.remote, "run_agent", return_value=(True, "apt-get clean: ok")) as ra:
                self.press(yes)
            self.assertEqual(ra.call_args.args[1], ["cleanup"])
            self.assertEqual(ra.call_args.kwargs["timeout"], 1200)


@unittest.skipUnless(sys.platform.startswith("linux"), "агент — только Linux")
class AgentKillCleanTest(unittest.TestCase):
    def setUp(self):
        self.a = load_agent()

    def test_parse(self):
        a = self.a
        self.assertEqual(a.parse_action("kill 4242 777"), ["kill", "4242", "777"])
        for bad in ("kill 4242", "kill x 1", "kill 1 2 3", "cleanup now"):
            self.assertIsNone(a.parse_action(bad), bad)
        self.assertEqual(a.parse_action("cleanup"), ["cleanup"])
        self.assertEqual(a.parse_action("cleanup-estimate"), ["cleanup-estimate"])

    def test_kill_checks(self):
        a = self.a
        self.assertEqual(a.kill_proc(1, 0)["out"], "refused: protected pid")
        with mock.patch.object(a, "proc_start", return_value=5):
            self.assertEqual(a.kill_proc(4242, 777)["out"], "no such process")   # PID достался другому

        def fake_open(name):
            def op(path, mode="r", **kw):
                import io
                if path.endswith("/comm"):
                    return io.StringIO(name + "\n")
                if path.endswith("/cmdline"):
                    return io.BytesIO(b"x\0")
                return io.StringIO("0::/system.slice/x.service\n")
            return op
        with mock.patch.object(a, "proc_start", return_value=777), \
             mock.patch("builtins.open", fake_open("sshd")), mock.patch.object(a.os, "kill") as k:
            self.assertEqual(a.kill_proc(4242, 777)["out"], "refused: sshd is protected")
            k.assert_not_called()
        with mock.patch.object(a, "proc_start", return_value=777), \
             mock.patch("builtins.open", fake_open("python3")), mock.patch.object(a.os, "kill") as k:
            self.assertTrue(a.kill_proc(4242, 777)["ok"])
            k.assert_called_once_with(4242, a.signal.SIGTERM)

    def test_procs_have_start(self):
        rows = self.a.top_procs("mem", 3, interval=0.05)
        self.assertTrue(rows and all(isinstance(r["start"], int) for r in rows))

    def test_cleanup_commands(self):
        a = self.a
        with mock.patch.object(a.shutil, "which", return_value=None), \
             mock.patch.object(a, "_run", return_value={"ok": True, "out": "done"}) as r:
            res = a.cleanup()
        self.assertTrue(res["ok"])
        self.assertEqual([c.args[0][0] for c in r.call_args_list], ["journalctl", "apt-get"])  # без docker


if __name__ == "__main__":
    unittest.main()

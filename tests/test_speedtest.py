"""Тест скорости: измерение (на локальном HTTP-сервере 127.0.0.1, не в интернете), агент и кнопки бота."""

import asyncio
import fcntl
import importlib.machinery
import importlib.util
import inspect
import json
import os
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402,F401  общий config.yaml и data_dir во временной папке
import speedtest  # noqa: E402

SRV = {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}


def load_agent():
    loader = importlib.machinery.SourceFileLoader("monitor_agent_sp", str(ROOT / "deploy" / "monitor-agent"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("monitor_agent_sp", loader))
    loader.exec_module(m)
    return m


class FakeCF(BaseHTTPRequestHandler):
    """Похоже на speed.cloudflare.com: /__down?bytes=N отдаёт N байт, /__up читает тело."""
    protocol_version = "HTTP/1.1"
    status_down = 200
    status_up = 200
    uploaded = 0

    def log_message(self, *a):
        pass

    def _reply(self, status: int, n: int = 0) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(n))
        self.send_header("cf-ray", "8f00aa11bb22cc33-FRA")
        self.send_header("Server-Timing", "cfL4;desc=\"x\", cfReqDur;dur=0.5")
        self.end_headers()
        while n > 0:
            k = min(n, 1 << 16)
            self.wfile.write(b"\0" * k)
            n -= k

    def do_GET(self):
        n = int(self.path.split("bytes=", 1)[1])
        if type(self).status_down != 200:
            self._reply(type(self).status_down)
        else:
            self._reply(200, n)

    def do_POST(self):
        left = int(self.headers.get("Content-Length") or 0)
        while left > 0:
            left -= len(self.rfile.read(min(left, 1 << 16)))
        type(self).uploaded += int(self.headers.get("Content-Length") or 0)
        self._reply(type(self).status_up)


class MeasureTest(unittest.TestCase):
    def setUp(self):
        self.handler = type("H", (FakeCF,), {"status_down": 200, "status_up": 200, "uploaded": 0})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        port = self.srv.server_address[1]
        self.conn = lambda: HTTPConnection("127.0.0.1", port, timeout=10)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def measure(self, **kw):
        return speedtest.measure_speed(down_total=3_000_000, up_total=2_000_000, chunk=500_000, streams=3,
                                       pings=3, conn=self.conn, **kw)

    def test_measures_ping_download_upload(self):
        r = self.measure()
        self.assertNotIn("error", r)
        self.assertEqual(r["colo"], "FRA")
        self.assertIsInstance(r["ping_ms"], float)
        self.assertGreaterEqual(r["ping_ms"], 0)
        self.assertEqual(r["down_bytes"], 3_000_000)   # ровно столько, сколько разрешено, не больше
        self.assertEqual(r["up_bytes"], 2_000_000)
        self.assertEqual(self.handler.uploaded, 2_000_000)
        self.assertGreater(r["down_bps"], 0)
        self.assertGreater(r["up_bps"], 0)

    def test_time_limit_stops_early(self):
        r = self.measure(max_s=0)
        self.assertEqual(r["down_bytes"], 0)
        self.assertIsNone(r["down_bps"])

    def test_refused_by_server(self):
        self.handler.status_down = 429
        r = self.measure()
        self.assertEqual(r["error"], "HTTP 429")

    def test_upload_refused_download_kept(self):
        self.handler.status_up = 403
        r = self.measure()
        self.assertEqual(r["down_bytes"], 3_000_000)
        self.assertEqual(r["up_bytes"], 0)
        self.assertIn("403", r["up_error"])

    def test_unreachable(self):
        def bad():
            raise OSError("Network is unreachable")
        r = speedtest.measure_speed(conn=bad)
        self.assertIn("unreachable", r["error"])


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.a = load_agent()

    def test_same_code_as_bot(self):
        self.assertEqual(inspect.getsource(self.a.measure_speed), inspect.getsource(speedtest.measure_speed))
        self.assertEqual(self.a.SPEED_HOST, speedtest.SPEED_HOST)

    def test_parse_action(self):
        self.assertEqual(self.a.parse_action("speedtest"), ["speedtest"])
        self.assertIsNone(self.a.parse_action("speedtest example.com"))

    def test_speedtest_one_at_a_time(self):
        with tempfile.TemporaryDirectory() as d:
            lock = os.path.join(d, "speed.lock")
            with mock.patch.object(self.a, "SPEED_LOCK", lock), \
                    mock.patch.object(self.a, "measure_speed", return_value={"ping_ms": 1.0}) as ms:
                self.assertEqual(self.a.action(["speedtest"]), {"ok": True, "out": json.dumps({"ping_ms": 1.0})})
                fd = os.open(lock, os.O_WRONLY)
                fcntl.flock(fd, fcntl.LOCK_EX)
                try:
                    self.assertEqual(self.a.action(["speedtest"]), {"ok": False, "out": "busy"})
                finally:
                    os.close(fd)
                self.assertEqual(ms.call_count, 1)


class BotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(test_bot.CONF)]
        import bot
        cls.bot = bot

    def test_run_remote(self):
        b = self.bot
        res = {"host": "speed.cloudflare.com", "ping_ms": 2.0, "down_bps": 9e8, "up_bps": 5e8}
        with mock.patch.dict(b.CFG, SRV), \
                mock.patch.object(b.remote, "run_agent", return_value=(True, json.dumps(res))) as ra:
            self.assertEqual(speedtest.run("ovh"), (res, ""))
        self.assertEqual(ra.call_args.args[1], ["speedtest"])
        with mock.patch.dict(b.CFG, SRV), \
                mock.patch.object(b.remote, "run_agent", return_value=(False, "command not allowed")):
            self.assertEqual(speedtest.run("ovh"), (None, "агент на сервере не обновлён"))
        with mock.patch.dict(b.CFG, SRV), mock.patch.object(b.remote, "run_agent", return_value=(False, "busy")):
            self.assertEqual(speedtest.run("ovh")[1], "тест уже идёт, подождите")
        self.assertEqual(speedtest.RUNNING, set())

    def test_run_local_and_busy(self):
        with mock.patch.object(speedtest, "measure_speed", return_value={"error": "HTTP 429", "host": "h"}):
            self.assertEqual(speedtest.run(""), (None, "h не ответил: HTTP 429"))
        speedtest.RUNNING.add("")
        try:
            with mock.patch.object(speedtest, "measure_speed") as ms:
                self.assertEqual(speedtest.run("")[1], "тест уже идёт, подождите")
                ms.assert_not_called()
        finally:
            speedtest.RUNNING.discard("")

    def test_result_text(self):
        t = speedtest.result_text("ovh", {"host": "speed.cloudflare.com", "colo": "LHR", "ping_ms": 3.4,
                                          "jitter_ms": 0.2, "down_bps": 912_300_000, "up_bps": 45_670_000,
                                          "down_bytes": 100_000_000, "up_bytes": 0, "up_error": "HTTP 403"})
        self.assertIn("speed.cloudflare.com (LHR)", t)
        self.assertIn("912 Мбит/с", t)
        self.assertIn("45.7 Мбит/с", t)
        self.assertIn("HTTP 403", t)
        self.assertIn("95.4 МБ", t)
        self.assertIn("❌ нет связи", speedtest.result_text("ovh", None, "нет связи"))

    def press(self, data):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        msg = mock.MagicMock()
        msg.edit_text = mock.AsyncMock()
        upd.effective_message.reply_text = mock.AsyncMock(return_value=msg)
        upd.callback_query.data = data
        upd.callback_query.answer = mock.AsyncMock()
        asyncio.run(self.bot.on_button(upd, mock.MagicMock()))
        return upd, msg

    def test_buttons(self):
        b = self.bot
        res = {"host": "speed.cloudflare.com", "ping_ms": 2.0, "jitter_ms": 0.1, "down_bps": 9e8, "up_bps": 5e8,
               "down_bytes": 1, "up_bytes": 1}
        with mock.patch.dict(b.CFG, SRV), mock.patch.object(speedtest, "run", return_value=(res, "")) as run:
            upd, msg = self.press("rs:ovh:speed")
            run.assert_called_once_with("ovh")
            upd.callback_query.answer.assert_awaited_once()
            self.assertIn("ovh", msg.edit_text.call_args.args[0])
            kb = msg.edit_text.call_args.kwargs["reply_markup"].inline_keyboard
            self.assertEqual(kb[0][0].callback_data, "rs:ovh:speed")
            run.reset_mock()
            upd, msg = self.press("speed")
            run.assert_called_once_with("")
            self.assertEqual(msg.edit_text.call_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data,
                             "speed")
            run.reset_mock()
            upd, msg = self.press("rs:nope:speed")
            run.assert_not_called()

    def test_card_buttons(self):
        b = self.bot
        with mock.patch.dict(b.CFG, SRV):
            own = [x.callback_data for r in b.status_kb().inline_keyboard for x in r]
            rem = [x.callback_data for r in b.rcard_kb("ovh").inline_keyboard for x in r]
        self.assertIn("speed", own)
        self.assertIn("rs:ovh:speed", rem)


if __name__ == "__main__":
    unittest.main()

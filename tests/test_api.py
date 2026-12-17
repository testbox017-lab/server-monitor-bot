"""API для приложения на телефоне (api.py): токены, ответы, разбор HTTP. Без сети: запросы идут прямо в route()
и в handle() через StreamReader в памяти."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402 — общая подготовка: временный config.yaml, без помощника и настоящих файлов сервера

sys.argv = ["bot.py", str(test_bot.CONF)]
import bot  # noqa: E402,F401
import api  # noqa: E402
import i18n  # noqa: E402
from tgcore import S  # noqa: E402

NOW = 1_800_000_000.0
try:
    import qrcode  # noqa: F401
    HAS_QR = True
except ImportError:
    HAS_QR = False


def call(target, token=None, ip="100.64.0.2", method="GET"):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    with mock.patch.object(api, "broadcast", mock.AsyncMock()):
        return asyncio.run(api.route(method, target, headers, ip, now=NOW))


class ApiTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        S.unset("api_devices")
        api.FAILS.clear()
        api.BANNED.clear()
        api.SEEN.clear()
        self.token = api.add_device("Телефон", now=NOW)

    def tearDown(self):
        S.unset("api_devices")

    def test_token_stored_as_hash(self):
        saved = json.loads((test_bot.TMP / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn(self.token, json.dumps(saved))
        self.assertEqual(saved["api_devices"][0]["hash"], api.token_hash(self.token))
        self.assertEqual(api.check_token(self.token)["name"], "Телефон")
        self.assertIsNone(api.check_token(self.token + "x"))
        self.assertIsNone(api.check_token(""))

    def test_no_or_bad_token(self):
        self.assertEqual(call("/api/v1/ping")[0], 401)
        self.assertEqual(call("/api/v1/ping", "mb_wrong")[0], 401)
        self.assertEqual(call("/api/v1/ping", self.token, method="POST")[0], 405)
        self.assertEqual(call("/other", self.token)[0], 404)

    def test_ping_and_revoke(self):
        st, ctype, body = call("/api/v1/ping", self.token)
        self.assertEqual(st, 200)
        self.assertIn("application/json", ctype)
        self.assertEqual(json.loads(body)["device"], "Телефон")
        self.assertTrue(api.revoke_device("телефон"))
        self.assertEqual(call("/api/v1/ping", self.token)[0], 401)
        self.assertFalse(api.revoke_device("телефон"))

    def test_new_token_replaces_old_for_same_name(self):
        new = api.add_device("Телефон", now=NOW)
        self.assertEqual(len(api.devices()), 1)
        self.assertEqual(call("/api/v1/ping", self.token)[0], 401)
        self.assertEqual(call("/api/v1/ping", new)[0], 200)

    def test_bruteforce_ban(self):
        for _ in range(api.FAIL_LIMIT):
            call("/api/v1/ping", "mb_wrong", ip="100.64.0.9")
        self.assertEqual(call("/api/v1/ping", self.token, ip="100.64.0.9")[0], 429)  # даже с верным токеном
        self.assertEqual(call("/api/v1/ping", self.token, ip="100.64.0.3")[0], 200)  # другой IP — работает

    def test_new_ip_notifies(self):
        sent = mock.AsyncMock()
        with mock.patch.object(api, "broadcast", sent), mock.patch.object(api, "APP", mock.MagicMock()):
            asyncio.run(api.route("GET", "/api/v1/ping", {"authorization": "Bearer " + self.token}, "100.64.0.5"))
            asyncio.run(api.route("GET", "/api/v1/ping", {"authorization": "Bearer " + self.token}, "100.64.0.5"))
        self.assertEqual(sent.await_count, 1)
        self.assertIn("100.64.0.5", sent.await_args.args[1])
        self.assertEqual(api.find_device("Телефон")["ip"], "100.64.0.5")

    def test_servers_alerts_incidents(self):
        st, _c, body = call("/api/v1/servers", self.token)
        self.assertEqual(st, 200)
        data = json.loads(body)
        self.assertEqual(data["servers"][0]["id"], api.LOCAL)
        self.assertTrue(data["servers"][0]["local"])
        st, _c, body = call("/api/v1/alerts", self.token)
        self.assertEqual(st, 200)
        self.assertIn("alerts", json.loads(body))
        st, _c, body = call("/api/v1/incidents?n=5", self.token)
        self.assertEqual(st, 200)
        self.assertEqual(call("/api/v1/incidents?n=x", self.token)[0], 400)

    def test_card_chart_report_args(self):
        self.assertEqual(call("/api/v1/servers/nope", self.token)[0], 404)
        self.assertEqual(call("/api/v1/servers/local/chart?period=99d", self.token)[0], 400)
        self.assertEqual(call("/api/v1/servers/local/x", self.token)[0], 404)
        self.assertEqual(call("/api/v1/report?period=year", self.token)[0], 400)
        with mock.patch.object(api, "card_data", return_value={"id": "local", "html": "<b>x</b>"}):
            st, _c, body = call("/api/v1/servers/local", self.token)
        self.assertEqual((st, json.loads(body)["html"]), (200, "<b>x</b>"))
        with mock.patch.object(api, "make_chart", mock.AsyncMock(return_value=(b"PNG", ""))):
            self.assertEqual(call("/api/v1/servers/local/chart?period=1h", self.token)[:2], (200, "image/png"))
        with mock.patch.object(api, "report_data", side_effect=RuntimeError("boom")):
            self.assertEqual(call("/api/v1/report?period=d", self.token)[0], 500)

    def test_parse_head(self):
        self.assertEqual(api.parse_head(b"GET /api/v1/ping HTTP/1.1\r\nAuthorization: Bearer x\r\nHost: a"),
                         ("GET", "/api/v1/ping", {"authorization": "Bearer x", "host": "a"}))
        self.assertIsNone(api.parse_head(b"hello"))
        self.assertIsNone(api.parse_head(b"GET /x HTTP/1.1\r\nbroken header"))

    def test_handle_over_stream(self):
        async def run(raw):
            reader = asyncio.StreamReader(limit=api.HEAD_LIMIT)
            reader.feed_data(raw)
            reader.feed_eof()
            writer = mock.MagicMock()
            writer.get_extra_info.return_value = ("100.64.0.2", 5555)
            writer.drain = mock.AsyncMock()
            with mock.patch.object(api, "broadcast", mock.AsyncMock()):
                await api.handle(reader, writer)
            writer.close.assert_called_once()
            return b"".join(c.args[0] for c in writer.write.call_args_list)
        out = asyncio.run(run(f"GET /api/v1/ping HTTP/1.1\r\nAuthorization: Bearer {self.token}\r\n\r\n".encode()))
        self.assertTrue(out.startswith(b"HTTP/1.1 200 OK\r\n"))
        self.assertIn(b"Cache-Control: no-store", out)
        self.assertTrue(asyncio.run(run(b"junk\r\n\r\n")).startswith(b"HTTP/1.1 400"))
        self.assertEqual(asyncio.run(run(b"GET / HTTP/1.1\r\n" + b"X: " + b"a" * 20000)), b"")  # слишком длинно

    def test_conf_and_uri(self):
        with mock.patch.dict(api.CFG, {"api": None}):
            self.assertIsNone(api.conf())
        with mock.patch.dict(api.CFG, {"api": {"listen": "100.64.0.1"}}):
            self.assertEqual(api.base_url(api.conf()), "http://100.64.0.1:8787")
        self.assertEqual(api.base_url({"listen": "x", "url": "http://srv.ts.net:9000/"}), "http://srv.ts.net:9000")
        uri = api.connect_uri("http://100.64.0.1:8787", "mb_a-b")
        self.assertEqual(uri, "monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b")
        png = api.qr_png(uri)
        # При обновлении тесты идут до pip install: на старом venv qrcode ещё нет — тогда токен уходит текстом
        if HAS_QR:
            self.assertTrue(png.startswith(b"\x89PNG"))
        else:
            self.assertIsNone(png)

    def test_start_retries_until_address_is_up(self):
        app = mock.MagicMock()
        with mock.patch.dict(api.CFG, {"api": {"listen": "100.64.0.1"}}), \
                mock.patch.object(api.asyncio, "start_server", mock.AsyncMock(side_effect=OSError("no addr"))):
            asyncio.run(api.start(app))
        self.assertIsNone(api.SERVER)
        app.job_queue.run_repeating.assert_called_once()
        with mock.patch.dict(api.CFG, {"api": None}):
            app2 = mock.MagicMock()
            asyncio.run(api.start(app2))
            app2.job_queue.run_repeating.assert_not_called()

    def test_cmd_app(self):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        upd.effective_message.reply_photo = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = ["add", "Планшет"]
        with mock.patch.dict(api.CFG, {"api": None}):
            asyncio.run(api.cmd_app(upd, ctx))
        self.assertIn("API выключено", upd.effective_message.reply_text.await_args.args[0])
        self.assertIsNone(api.find_device("Планшет"))
        with mock.patch.dict(api.CFG, {"api": {"listen": "100.64.0.1"}}):
            asyncio.run(api.cmd_app(upd, ctx))
            self.assertIsNotNone(api.find_device("Планшет"))
            (upd.effective_message.reply_photo if HAS_QR else upd.effective_message.reply_text).assert_awaited()
            ctx.job_queue.run_once.assert_called_once()  # QR-код удалится
            upd.effective_chat.type = "group"
            ctx.args = ["add", "Чужой"]
            asyncio.run(api.cmd_app(upd, ctx))
            self.assertIsNone(api.find_device("Чужой"))
            ctx.args = ["revoke", "Планшет"]
            asyncio.run(api.cmd_app(upd, ctx))
        self.assertIsNone(api.find_device("Планшет"))


if __name__ == "__main__":
    unittest.main()

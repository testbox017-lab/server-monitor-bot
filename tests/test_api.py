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


async def acall(target, token=None, ip="100.64.0.2", method="GET"):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return await api.route(method, target, headers, ip, now=NOW)


async def drained(coro):
    """Ответ и всё, что API делает в фоне после него (сообщения в Telegram)."""
    res = await coro
    await asyncio.gather(*list(api.TASKS))
    return res


def call(target, token=None, ip="100.64.0.2", method="GET"):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    with mock.patch.object(api, "broadcast", mock.AsyncMock()):
        return asyncio.run(drained(api.route(method, target, headers, ip, now=NOW)))


class ApiTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        S.unset("api_devices")
        api.FAILS.clear()
        api.BANNED.clear()
        api.SEEN.clear()
        api.STATE.qr_pending = []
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

    def test_logout_revokes_own_token(self):
        self.assertEqual(call("/api/v1/logout", self.token)[0], 405)   # только POST
        sent = mock.AsyncMock()
        with mock.patch.object(api, "broadcast", sent), mock.patch.object(api, "APP", mock.MagicMock()):
            st, _ctype, body = asyncio.run(drained(acall("/api/v1/logout", self.token, method="POST")))
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["ok"])
        self.assertIsNone(api.find_device("Телефон"))
        self.assertIn("вышло", sent.await_args.args[1])
        self.assertEqual(call("/api/v1/ping", self.token)[0], 401)

    def test_qr_queue_survives_restart(self):
        api.STATE.qr_pending = [[42, 7, NOW - 10], [42, 8, NOW + 100], ["bad"]]
        app = mock.MagicMock()
        app.bot.delete_message = mock.AsyncMock()
        asyncio.run(api.resume_qr(app, now=NOW))
        app.bot.delete_message.assert_awaited_once_with(42, 7)          # просроченный — сразу
        app.job_queue.run_once.assert_called_once()                      # остальной — в очередь заново
        self.assertEqual(app.job_queue.run_once.call_args.kwargs["data"], (42, 8))
        self.assertEqual(api.STATE.qr_pending, [[42, 8, NOW + 100]])

    def test_new_token_replaces_old_for_same_name(self):
        new = api.add_device("Телефон", now=NOW)
        self.assertEqual(len(api.devices()), 1)
        self.assertEqual(call("/api/v1/ping", self.token)[0], 401)
        self.assertEqual(call("/api/v1/ping", new)[0], 200)

    def test_bruteforce_ban(self):
        for _ in range(api.FAIL_LIMIT):
            call("/api/v1/ping", "mb_wrong", ip="100.64.0.9")
        self.assertEqual(call("/api/v1/ping", "mb_wrong", ip="100.64.0.9")[0], 429)
        # верный токен проходит: старое приложение с отозванным токеном не мешает новому QR-коду
        self.assertEqual(call("/api/v1/ping", self.token, ip="100.64.0.9")[0], 200)
        self.assertEqual(call("/api/v1/ping", "mb_wrong", ip="100.64.0.9")[0], 429)  # блокировка не снялась
        self.assertEqual(call("/api/v1/ping", self.token, ip="100.64.0.3")[0], 200)  # другой IP — работает

    def test_new_ip_notifies(self):
        sent = mock.AsyncMock()
        with mock.patch.object(api, "broadcast", sent), mock.patch.object(api, "APP", mock.MagicMock()):
            asyncio.run(drained(api.route("GET", "/api/v1/ping", {"authorization": "Bearer " + self.token}, "100.64.0.5")))
            asyncio.run(drained(api.route("GET", "/api/v1/ping", {"authorization": "Bearer " + self.token}, "100.64.0.5")))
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

    def test_procs_and_logs(self):
        self.assertEqual(call("/api/v1/servers/local/procs?by=io", self.token)[0], 400)
        with mock.patch.object(api.checks, "top_rows", return_value=[(1.0, 2.0, 1, "systemd")]) as top:
            st, _c, body = call("/api/v1/servers/local/procs?by=mem", self.token)
        self.assertEqual(st, 200)
        self.assertIn("systemd", json.loads(body)["html"])
        top.assert_called_once_with(api.PROCS_N, "mem")
        with mock.patch.object(api, "log_names", return_value=["web", "cron"]), \
                mock.patch.object(api, "is_service_log", side_effect=lambda n: n == "cron"):
            st, _c, body = call("/api/v1/servers/local/logs", self.token)
            self.assertEqual(json.loads(body)["targets"], [{"name": "web", "kind": "ctr"}, {"name": "cron", "kind": "svc"}])
            self.assertEqual(call("/api/v1/servers/local/logs?name=evil", self.token)[0], 404)
            self.assertEqual(call("/api/v1/servers/local/logs?name=web&tail=x", self.token)[0], 400)
            with mock.patch.object(api.checks, "container_logs", return_value="line1\nline2\n") as cl:
                st, _c, body = call("/api/v1/servers/local/logs?name=web&tail=999", self.token)
            self.assertEqual((st, json.loads(body)["text"]), (200, "line1\nline2"))
            cl.assert_called_once_with("web", 300)
            with mock.patch.object(api.checks, "service_logs", return_value=None):
                self.assertEqual(call("/api/v1/servers/local/logs?name=cron", self.token)[0], 502)
        with mock.patch.object(api.remote, "servers", return_value=[{"name": "ovh"}]), \
                mock.patch.object(api.remote, "server", return_value={"name": "ovh"}), \
                mock.patch.object(api.remote, "last_data", return_value={"services": {"docker": "active"}}), \
                mock.patch.object(api.remote, "watched_containers", return_value=["bot-1"]), \
                mock.patch.object(api.remote, "logs", return_value="x" * (api.LOGS_MAX + 10)) as rl:
            st, _c, body = call("/api/v1/servers/ovh/logs", self.token)
            self.assertEqual(json.loads(body)["targets"], [{"name": "docker", "kind": "svc"}, {"name": "bot-1", "kind": "ctr"}])
            st, _c, body = call("/api/v1/servers/ovh/logs?name=bot-1&tail=20", self.token)
            self.assertEqual(len(json.loads(body)["text"]), api.LOGS_MAX + 1)
            rl.assert_called_once_with("ovh", "ctr", "bot-1", 20)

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
            self.assertEqual(len(api.STATE.qr_pending), 1)  # и после перезапуска бота (state.json)
            upd.effective_chat.type = "group"
            ctx.args = ["add", "Чужой"]
            asyncio.run(api.cmd_app(upd, ctx))
            self.assertIsNone(api.find_device("Чужой"))
            ctx.args = ["revoke", "Планшет"]
            asyncio.run(api.cmd_app(upd, ctx))
        self.assertIsNone(api.find_device("Планшет"))


FUNNEL = {"listen": "100.64.0.1", "funnel_url": "https://srv.tail1234.ts.net:8443/"}


def fcall(target, token=None, xff="203.0.113.5", method="GET", now=NOW):
    """Запрос через Tailscale Funnel: tailscaled подключается сам (адрес сервера) и ставит заголовки."""
    headers = {"tailscale-funnel-request": "?1", "x-forwarded-for": xff}
    if token:
        headers["authorization"] = f"Bearer {token}"
    with mock.patch.object(api, "broadcast", mock.AsyncMock()):
        return asyncio.run(drained(api.route(method, target, headers, "100.64.0.1", now=now)))


class ApiFunnelTest(unittest.TestCase):
    # conf() подменяется, а не CFG: запись в settings.json (S.set) пересобирает CFG из config.yaml
    def setUp(self):
        i18n.set_lang("ru")
        S.unset("api_devices")
        api.FAILS.clear()
        api.BANNED.clear()
        api.SEEN.clear()
        api.RATE.clear()
        api.LINKED.clear()
        api.STATE.qr_pending = []
        self.qr = api.add_device("Телефон", now=NOW)

    def tearDown(self):
        S.unset("api_devices")

    def test_disabled_without_funnel_url(self):
        with mock.patch.object(api, "conf", return_value={"listen": "100.64.0.1"}):
            self.assertEqual(fcall("/api/v1/ping", self.qr)[0], 403)
            self.assertEqual(api.funnel_url(), "")
        with mock.patch.object(api, "conf", return_value=dict(FUNNEL, funnel_url="http://plain")):
            self.assertEqual(api.funnel_url(), "")  # только https
        # Через Tailscale токен из QR работает как раньше (старые версии приложения)
        self.assertEqual(call("/api/v1/ping", self.qr)[0], 200)

    def test_qr_token_only_for_link(self):
        app = mock.MagicMock()
        app.bot.delete_message = mock.AsyncMock()
        api.set_qr_msg("Телефон", 42, 7)
        api.STATE.qr_pending = [[42, 7, NOW + 300]]
        with mock.patch.object(api, "conf", return_value=FUNNEL), mock.patch.object(api, "APP", app):
            self.assertEqual(api.funnel_url(), "https://srv.tail1234.ts.net:8443")
            self.assertEqual(fcall("/api/v1/servers", self.qr)[0], 401)
            self.assertEqual(fcall("/api/v1/link", self.qr)[0], 405)  # только POST
            status, _ct, body = fcall("/api/v1/link", self.qr, method="POST")
            self.assertEqual(status, 200)
            new = json.loads(body)["token"]
            self.assertNotEqual(new, self.qr)
            app.bot.delete_message.assert_awaited_once_with(42, 7)  # QR-код удалён сразу
            self.assertEqual(api.STATE.qr_pending, [])
            dev = api.find_device("Телефон")
            self.assertNotIn("qr_until", dev)
            self.assertNotIn("qr_msg", dev)
            self.assertEqual(dev["scope"], "read")
            self.assertEqual(fcall("/api/v1/ping", new)[0], 200)
            self.assertEqual(fcall("/api/v1/ping", self.qr)[0], 401)  # старый больше не годится нигде
            self.assertEqual(call("/api/v1/ping", self.qr)[0], 401)
            # Повторный /link с постоянным токеном возвращает его же
            self.assertEqual(json.loads(fcall("/api/v1/link", new, method="POST")[2])["token"], new)

    def test_link_repeat_after_lost_answer(self):
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            new = json.loads(fcall("/api/v1/link", self.qr, method="POST")[2])["token"]
            again = fcall("/api/v1/link", self.qr, method="POST", now=NOW + 30)
            self.assertEqual((again[0], json.loads(again[2])["token"]), (200, new))
            self.assertEqual(fcall("/api/v1/ping", self.qr)[0], 401)   # только для обмена
            self.assertEqual(fcall("/api/v1/link", self.qr, xff="198.51.100.7", method="POST")[0], 401)  # чужой IP
            self.assertEqual(fcall("/api/v1/link", self.qr, method="POST", now=NOW + api.LINK_REPEAT)[0], 401)
            qr = api.add_device("Телефон", now=NOW)
            fcall("/api/v1/link", qr, method="POST")
            api.revoke_device("Телефон")
            self.assertEqual(fcall("/api/v1/link", qr, method="POST")[0], 401)   # отозван — повтор не вернёт доступ

    def test_link_does_not_wait_for_telegram(self):
        async def go():
            hang = asyncio.Event()
            app = mock.MagicMock()
            app.bot.delete_message = mock.AsyncMock(side_effect=lambda *a: hang.wait())
            headers = {"authorization": "Bearer " + self.qr}
            with mock.patch.object(api, "APP", app), \
                    mock.patch.object(api, "broadcast", mock.AsyncMock(side_effect=lambda *a, **k: hang.wait())):
                res = await asyncio.wait_for(api.route("POST", "/api/v1/link", headers, "100.64.0.2", now=NOW), 2)
                hang.set()
                await asyncio.gather(*list(api.TASKS))
            return res
        api.set_qr_msg("Телефон", 42, 7)
        self.assertEqual(asyncio.run(go())[0], 200)

    def test_switching_tailscale_is_not_news(self):
        sent = mock.AsyncMock()
        web = {"x-forwarded-host": "srv.tail1234.ts.net"}   # tailscaled ставит его и на запросы из сети Tailscale
        fun = {"tailscale-funnel-request": "?1", "x-forwarded-for": "203.0.113.5", "authorization": "Bearer "}

        async def go(token):
            for i in range(3):
                h = dict(fun, authorization="Bearer " + token)
                h["x-forwarded-for"] = f"203.0.113.{i + 1}"
                await drained(api.route("GET", "/api/v1/ping", h, "100.64.0.1", now=NOW))
                direct = dict(web, authorization="Bearer " + token)
                await drained(api.route("GET", "/api/v1/ping", direct, "100.64.0.1", now=NOW))
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            token = json.loads(asyncio.run(drained(api.route(
                "POST", "/api/v1/link", dict(web, authorization="Bearer " + self.qr), "100.64.0.1", now=NOW)))[2])["token"]
            api.SEEN.clear()
            with mock.patch.object(api, "broadcast", sent), mock.patch.object(api, "APP", mock.MagicMock()):
                asyncio.run(go(token))
                self.assertEqual(sent.await_count, 1)   # первое подключение через Funnel; адрес Tailscale уже известен
                asyncio.run(drained(api.route("GET", "/api/v1/ping", {"authorization": "Bearer " + token},
                                              "100.64.0.77", now=NOW)))
                self.assertEqual(sent.await_count, 2)   # новый адрес в сети Tailscale — по-прежнему сообщаем

    def test_qr_link_expires(self):
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            late = NOW + api.QR_LINK_TTL + 1
            self.assertEqual(fcall("/api/v1/link", self.qr, method="POST", now=late)[0], 401)
        # через Tailscale обмен работает и позже
        status, _ct, body = call("/api/v1/link", self.qr, method="POST")
        self.assertEqual(status, 200)

    def test_real_ip_for_limits(self):
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            for _i in range(api.FAIL_LIMIT):
                fcall("/api/v1/ping", "mb_wrong_token_123", xff="198.51.100.9")
            self.assertEqual(fcall("/api/v1/ping", "mb_wrong_token_123", xff="198.51.100.9")[0], 429)
            # другие люди через тот же Funnel не заблокированы
            self.assertEqual(fcall("/api/v1/link", self.qr, xff="203.0.113.5", method="POST")[0], 200)
            api.RATE.clear()
            codes = [fcall("/api/v1/ping", "mb_x_0123456789", xff="192.0.2.1")[0] for _i in range(api.FUNNEL_RATE + 1)]
            self.assertEqual(codes[-1], 429)
        self.assertEqual(api.funnel_ip({"x-forwarded-for": "1.2.3.4, 5.6.7.8"}), "funnel:1.2.3.4")
        self.assertEqual(api.funnel_ip({"x-forwarded-for": "<script>"}), "funnel:?")

    def test_tailscale_device_is_refused_over_funnel(self):
        direct, web = api.add_device("Основной", now=NOW), {"x-forwarded-host": "srv.tail1234.ts.net"}
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            main = json.loads(call("/api/v1/link", direct, method="POST")[2])["token"]
            self.assertEqual(api.find_device("Основной")["way"], "net")
            self.assertEqual(fcall("/api/v1/ping", main)[0], 401)
            self.assertEqual(call("/api/v1/ping", main)[0], 200)
            # Сборка Funnel, подключённая при включённом Tailscale: tailscaled ставит X-Forwarded-Host и без Funnel
            headers = dict(web, authorization="Bearer " + self.qr)
            res = asyncio.run(drained(api.route("POST", "/api/v1/link", headers, "100.64.0.1", now=NOW)))
            token = json.loads(res[2])["token"]
            self.assertEqual(api.find_device("Телефон")["way"], "web")
            self.assertEqual(fcall("/api/v1/ping", token)[0], 200)
            # Устройство без пометки (подключено раньше): путь запоминается по первому запросу
            for first, way, code in ((fcall, "web", 200), (call, "net", 401)):
                S.set("api_devices", [{k: v for k, v in d.items() if k != "way"} for d in api.devices()])
                self.assertEqual(first("/api/v1/ping", token)[0], 200)
                self.assertEqual(api.find_device("Телефон")["way"], way)
                self.assertEqual(fcall("/api/v1/ping", token)[0], code)

    def test_funnel_actions_off(self):
        qr = api.add_device("Полный", now=NOW, scope=api.SCOPE_ACTIONS)
        with mock.patch.object(api, "conf", return_value=FUNNEL):
            token = json.loads(fcall("/api/v1/link", qr, method="POST")[2])["token"]
            self.assertTrue(json.loads(fcall("/api/v1/servers/local/actions", token)[2])["enabled"])
            self.assertNotIn("только просмотр", api.devices_text())
        posts = ("actions/prepare?server=local&kind=reboot", "actions/confirm?token=x", "alerts/ackall",
                 "servers/local/speed?target=0")
        with mock.patch.object(api, "conf", return_value=dict(FUNNEL, funnel_actions=False)), \
                mock.patch.object(api.speedtest, "run") as run, mock.patch.object(api, "updates_data") as upd:
            for p in posts:
                status, _ct, body = fcall("/api/v1/" + p, token, method="POST")
                self.assertEqual(status, 409, p)
                self.assertIn("api.funnel_actions", json.loads(body)["error"])
            self.assertEqual(fcall("/api/v1/servers/local/updates?refresh=1", token)[0], 409)
            run.assert_not_called()
            upd.assert_not_called()
            self.assertFalse(json.loads(fcall("/api/v1/servers/local/actions", token)[2])["enabled"])
            self.assertIn("только просмотр", api.devices_text())
            self.assertEqual(fcall("/api/v1/alerts", token)[0], 200)                       # смотреть можно
            self.assertEqual(call("/api/v1/alerts/ackall", token, method="POST")[0], 200)  # через Tailscale — всё
            self.assertEqual(fcall("/api/v1/logout", token, method="POST")[0], 200)

    def test_uri_and_caption(self):
        uri = api.connect_uri("http://100.64.0.1:8787", "mb_a-b", "https://srv.ts.net")
        self.assertEqual(uri, "monitorbot://connect?url=http%3A%2F%2F100.64.0.1%3A8787&token=mb_a-b"
                              "&f=https%3A%2F%2Fsrv.ts.net")
        upd = mock.MagicMock()
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock(return_value=mock.MagicMock(chat_id=42, message_id=9))
        upd.effective_message.reply_photo = mock.AsyncMock(return_value=mock.MagicMock(chat_id=42, message_id=9))
        ctx = mock.MagicMock()
        ctx.args = ["add", "Funnel"]
        with mock.patch.object(api, "conf", return_value=FUNNEL), mock.patch.object(api, "allowed", return_value=True):
            asyncio.run(api.cmd_app(upd, ctx))
            self.assertIn("Funnel", api.devices_text())
        sent = upd.effective_message.reply_photo if HAS_QR else upd.effective_message.reply_text
        caption = sent.await_args.kwargs.get("caption") or sent.await_args.args[0]
        self.assertIn("&amp;f=https%3A%2F%2Fsrv.tail1234.ts.net%3A8443", caption)
        self.assertLessEqual(len(caption), 1024)
        self.assertEqual(api.find_device("Funnel")["qr_msg"], [42, 9])


class ApiActionsTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        S.unset("api_devices")
        api.FAILS.clear()
        api.BANNED.clear()
        api.SEEN.clear()
        api.JOBS.clear()
        api.LINKED.clear()
        self.read = api.add_device("Смотрит", now=NOW)
        self.full = api.add_device("Телефон", now=NOW, scope="actions")
        self.bc = mock.patch.object(api, "broadcast", mock.AsyncMock())
        self.bc.start()
        self.svcs = mock.patch.object(api, "action_services", return_value=["cron"])
        self.svcs.start()

    def tearDown(self):
        self.bc.stop()
        self.svcs.stop()
        S.unset("api_devices")

    def post(self, target, token=None):
        return call(target, token or self.full, method="POST")

    def test_banned_and_speed(self):
        with mock.patch.object(api, "banned_ips", return_value=["203.0.113.5"]):
            st, _c, body = call("/api/v1/servers/local/banned", self.read)
        self.assertEqual((st, json.loads(body)["ips"]), (200, ["203.0.113.5"]))
        with mock.patch.object(api, "banned_ips", return_value=None):
            self.assertIn("error", json.loads(call("/api/v1/servers/local/banned", self.read)[2]))
        st, _c, body = call("/api/v1/servers/local/speed", self.read)
        self.assertEqual(json.loads(body)["targets"][0]["name"], "Cloudflare")
        res = {"host": "speed.cloudflare.com", "ping_ms": 3, "down_bps": 9e8, "up_bps": 5e8}
        with mock.patch.object(api.speedtest, "run", return_value=(res, "")) as run:
            st, _c, body = call("/api/v1/servers/local/speed?target=0", self.full, method="POST")
            self.assertEqual(call("/api/v1/servers/local/speed?target=99", self.full, method="POST")[0], 400)
            # Токен только для просмотра не нагружает сервер
            self.assertEqual(call("/api/v1/servers/local/speed?target=0", self.read, method="POST")[0], 403)
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["ok"])
        run.assert_called_once_with("", None)

    def test_package_updates(self):
        from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup
        markup = InlineKeyboardMarkup([[Btn("🔍", callback_data="pkg:refresh")],
                                       [Btn("🛡 Установить обновления безопасности (2)", callback_data="pkg:go:security")],
                                       [Btn("⬆️ Установить все (5)", callback_data="pkg:go:all")]])
        with mock.patch("settings_menu.pkg_view", return_value=("<b>📦</b>", markup)), \
                mock.patch.object(api.ACT, "_helper", return_value=(True, "")) as helper:
            st, _c, body = call("/api/v1/servers/local/updates?refresh=1", self.full)
            self.assertEqual(call("/api/v1/servers/local/updates?refresh=1", self.read)[0], 403)
            self.assertEqual(call("/api/v1/servers/local/updates", self.read)[0], 200)
        data = json.loads(body)
        self.assertEqual((st, data["html"]), (200, "<b>📦</b>"))
        self.assertEqual([i["mode"] for i in data["install"]], ["security", "all"])
        helper.assert_called_once_with("apt-refresh", timeout=600)
        pkg = api.pkgupdates.Pkg("openssl", "3.1", "3.0", "noble-security")
        with mock.patch.object(api.pkgupdates, "running", return_value=False), \
                mock.patch.object(api.pkgupdates, "upgradable", return_value=[pkg]):
            self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=apt&arg=x")[0], 400)
            st, _c, body = self.post("/api/v1/actions/prepare?server=local&kind=apt&arg=security")
        data = json.loads(body)
        self.assertEqual(st, 200)
        self.assertIn("openssl", data["html"])
        self.assertTrue(data["token"])
        with mock.patch.object(api.pkgupdates, "running", return_value=True):
            self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=apt&arg=all")[0], 409)
        with mock.patch.object(api.pkgupdates, "running", return_value=False), \
                mock.patch.object(api.pkgupdates, "upgradable", return_value=[]):
            self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=apt&arg=all")[0], 400)

    def test_alert_ops(self):
        st_ = bot.STATE
        key = "cpu"
        with mock.patch.object(st_, "active", {key: "x"}), mock.patch.object(st_, "acked", []), \
                mock.patch.object(st_, "snoozed", {}), mock.patch.object(st_, "save"), \
                mock.patch.object(st_, "mute_until", 0.0), mock.patch.object(st_, "maint_until", 0.0):
            self.assertEqual(self.post("/api/v1/alerts/ack?key=cpu", self.read)[0], 403)
            self.assertEqual(call("/api/v1/alerts/ack?key=cpu", self.full)[0], 405)   # только POST
            st, _c, body = self.post("/api/v1/alerts/ack?key=cpu")
            self.assertEqual(st, 200, body)
            self.assertEqual(st_.acked, ["cpu"])
            self.assertEqual(self.post("/api/v1/alerts/ack?key=disk")[0], 410)
            st, _c, _b = self.post("/api/v1/alerts/snooze?key=cpu&sec=3600")
            self.assertEqual((st, st_.snoozed["cpu"]), (200, NOW + 3600))
            self.assertEqual(self.post("/api/v1/alerts/snooze?key=cpu&sec=999999")[0], 400)
            st, _c, body = self.post("/api/v1/alerts/mute?sec=3600")
            self.assertEqual((st, st_.mute_until), (200, NOW + 3600))
            self.assertIn("🔕", json.loads(body)["note"])
            self.post("/api/v1/alerts/mute?sec=off")
            self.assertEqual(st_.mute_until, 0.0)
            self.post("/api/v1/alerts/maint?sec=1800")
            self.assertEqual(st_.maint_until, NOW + 1800)
            self.assertEqual(self.post("/api/v1/alerts/maint?sec=morning")[0], 400)
            self.assertEqual(self.post("/api/v1/alerts/nope")[0], 404)
            self.assertEqual(self.post("/api/v1/alerts/ackall")[0], 200)

    def test_read_token_cannot_act(self):
        st, _c, body = self.post("/api/v1/actions/prepare?server=local&kind=svc&arg=cron", self.read)
        self.assertEqual(st, 403)
        self.assertIn("read-only", json.loads(body)["error"])
        # а список действий смотреть можно
        st, _c, body = call("/api/v1/servers/local/actions", self.read)
        self.assertEqual((st, json.loads(body)["allowed"]), (200, False))
        self.assertEqual(json.loads(body)["services"], ["cron"])

    def test_methods(self):
        self.assertEqual(call("/api/v1/actions/prepare?server=local&kind=svc&arg=cron", self.full)[0], 405)
        self.assertEqual(self.post("/api/v1/servers")[0], 405)
        self.assertEqual(self.post("/api/v1/actions/job?id=x")[0], 405)

    def test_validation(self):
        self.assertEqual(self.post("/api/v1/actions/prepare?server=nope&kind=svc&arg=cron")[0], 404)
        self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=rm&arg=x")[0], 400)
        self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=svc&arg=ssh")[0], 400)
        self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=ctr&arg=nope")[0], 400)
        self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=ban&arg=192.168.1.5")[0], 400)
        with mock.patch.dict(api.CFG, {"actions_enabled": False}):
            self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=svc&arg=cron")[0], 403)

    def test_prepare_confirm_run(self):
        st, _c, body = self.post("/api/v1/actions/prepare?server=local&kind=svc&arg=cron")
        self.assertEqual(st, 200)
        prep = json.loads(body)
        self.assertIn("Перезапуск службы cron?", prep["html"])
        self.assertFalse(prep["two_step"])
        # чужим токеном подтвердить нельзя
        other = api.add_device("Планшет", now=NOW, scope="actions")
        self.assertEqual(self.post(f"/api/v1/actions/confirm?token={prep['token']}", other)[0], 410)

        async def go():
            with mock.patch.object(api.ACT, "execute", return_value=(True, "done")) as ex:
                st, _c, body = await acall(f"/api/v1/actions/confirm?token={prep['token']}", self.full, method="POST")
                self.assertEqual(st, 200)
                job = json.loads(body)["job"]
                await asyncio.gather(*list(api.TASKS))
                ex.assert_called_once()
                self.assertEqual(ex.call_args.args[0].chat_id, "app:Телефон")
            return job
        with mock.patch.object(api, "APP", mock.MagicMock()):
            job = asyncio.run(go())
        st, _c, body = call(f"/api/v1/actions/job?id={job}", self.full)
        res = json.loads(body)
        self.assertEqual((st, res["state"], res["ok"]), (200, "done", True))
        self.assertIn("done", res["html"])
        self.assertEqual(call(f"/api/v1/actions/job?id={job}", other)[0], 404)  # чужой итог не виден
        texts = [c.args[1] for c in api.broadcast.await_args_list]
        self.assertTrue(any("Из приложения «Телефон»" in t and "⏳" in t for t in texts))
        self.assertTrue(any("✅" in t for t in texts))
        # повтор (ответ потерялся в сети) отдаёт ту же задачу, второй раз действие не запускается
        with mock.patch.object(api.ACT, "execute", side_effect=AssertionError("второй запуск")):
            st, _c, body = self.post(f"/api/v1/actions/confirm?token={prep['token']}")
        self.assertEqual((st, json.loads(body)["job"]), (200, job))
        self.assertEqual(self.post(f"/api/v1/actions/confirm?token={prep['token']}", other)[0], 410)

    def test_reboot_two_steps(self):
        prep = json.loads(self.post("/api/v1/actions/prepare?server=local&kind=reboot")[2])
        self.assertTrue(prep["two_step"])
        st, _c, body = self.post(f"/api/v1/actions/confirm?token={prep['token']}")
        self.assertEqual((st, json.loads(body)["stage"]), (200, 2))
        with mock.patch.object(api.ACT, "execute", side_effect=AssertionError("без step=2")):
            st, _c, body = self.post(f"/api/v1/actions/confirm?token={prep['token']}")   # повтор: тот же вопрос
        self.assertEqual((st, json.loads(body)["stage"]), (200, 2))
        with mock.patch.object(api.ACT, "execute", return_value=(True, "")) as ex:
            async def go():
                r = await acall(f"/api/v1/actions/confirm?token={prep['token']}&step=2", self.full, method="POST")
                await asyncio.gather(*list(api.TASKS))
                return r
            self.assertEqual(asyncio.run(go())[0], 200)
        self.assertEqual(ex.call_args.args[0].kind, "reboot")

    def test_cancel(self):
        prep = json.loads(self.post("/api/v1/actions/prepare?server=local&kind=ban&arg=1.2.3.4")[2])
        self.assertEqual(self.post(f"/api/v1/actions/cancel?token={prep['token']}")[0], 200)
        self.assertEqual(self.post(f"/api/v1/actions/confirm?token={prep['token']}")[0], 410)

    def test_clean_uses_scan_defaults(self):
        data = {"docker": {"bytes": 10_000_000, "count": 2, "items": []},
                "pkgs": {"bytes": 5_000_000, "count": 3, "items": []},
                "apt": {"bytes": 0, "count": 0, "items": []}}
        with mock.patch.object(api.cleanup, "scan", return_value=(data, "", False)):
            prep = json.loads(self.post("/api/v1/actions/prepare?server=local&kind=clean")[2])
        p = api.ACT.take(prep["token"], "app:Телефон")
        self.assertEqual((p.kind, p.arg), ("clean", "docker"))  # pkgs по умолчанию выключено, apt пустой
        with mock.patch.object(api.cleanup, "scan", return_value=({"apt": {"bytes": 0, "count": 0, "items": []}}, "", False)):
            prep = json.loads(self.post("/api/v1/actions/prepare?server=local&kind=clean")[2])
        self.assertIsNone(prep["token"])
        with mock.patch.object(api.cleanup, "scan", return_value=(None, "", True)):
            self.assertEqual(self.post("/api/v1/actions/prepare?server=local&kind=clean")[0], 409)

    def test_remote_args(self):
        with mock.patch.object(api.remote, "servers", return_value=[{"name": "ovh", "host": "x"}]), \
                mock.patch.object(api.remote, "server", return_value={"name": "ovh", "host": "x"}), \
                mock.patch.object(api.remote, "last_data", return_value={"allowed_services": ["docker"]}):
            prep = json.loads(self.post("/api/v1/actions/prepare?server=ovh&kind=svc&arg=docker")[2])
            p = api.ACT.take(prep["token"], "app:Телефон")
            self.assertEqual((p.kind, p.arg), ("rsvc", "ovh|docker"))
            prep = json.loads(self.post("/api/v1/actions/prepare?server=ovh&kind=reboot")[2])
            p = api.ACT.take(prep["token"], "app:Телефон")
            self.assertEqual((p.kind, p.arg), ("rreboot", "ovh|-"))

    def test_kill_local(self):
        import os
        import psutil
        me = psutil.Process()
        rows = [(5.0, 1.0, me.pid, "python"), (0.0, 0.1, 1, "systemd"), (0.0, 0.1, me.pid, "dockerd")]
        with mock.patch.object(api.checks, "top_rows", return_value=rows):
            data = json.loads(call("/api/v1/servers/local/procs", self.read)[2])
        target = f"{os.getpid()}-{int(me.create_time())}"
        self.assertEqual([i["kill"] for i in data["items"]], [target, None, None])
        self.assertIn("dockerd", data["html"])
        url = "/api/v1/actions/prepare?server=local&kind=kill&arg="
        self.assertEqual(self.post(url + target, self.read)[0], 403)
        with mock.patch.object(api.actions, "is_protected", return_value=False):
            prep = json.loads(self.post(url + target)[2])
        self.assertIn(f"PID {me.pid}", prep["html"])
        self.assertFalse(prep["two_step"])
        p = api.ACT.take(prep["token"], "app:Телефон")
        self.assertEqual((p.kind, p.arg, p.extra), ("kill", str(me.pid), {"name": me.name(), "created": me.create_time()}))
        with mock.patch.object(api.ACT, "_helper", return_value=(True, "SIGTERM")) as h, mock.patch.object(api.ACT, "log"):
            self.assertTrue(api.ACT.execute(p)[0])
        h.assert_called_once_with("kill", str(me.pid), timeout=15)
        self.assertEqual(self.post(url + f"{me.pid}-5")[0], 409)   # PID достался другому процессу
        self.assertEqual(self.post(url + str(me.pid))[0], 409)
        with mock.patch.object(api.actions, "is_protected", return_value=True):
            st, _c, body = self.post(url + target)
        self.assertEqual(st, 409)
        self.assertIn("системный", json.loads(body)["error"])

    def test_kill_keeps_tailscale(self):
        for name in ("tailscaled", "qemu-ga"):
            self.assertTrue(api.actions.is_protected(name))
            self.assertIsNone(api._local_kill(4242, name))
            with mock.patch.object(api.actions.psutil, "Process"), mock.patch.object(api.ACT, "_helper") as h:
                self.assertFalse(api.ACT.kill(4242, name, 1.0)[0])   # кнопка из старого сообщения в Telegram
            h.assert_not_called()

    def test_kill_remote(self):
        api.PROCS.clear()
        rows = [{"pid": 100, "name": "node", "cpu": 40.0, "rss": 1 << 20, "start": 6},
                {"pid": 50, "name": "kworker/0:1", "cpu": 1.0, "rss": 0, "start": 7},
                {"pid": 60, "name": "fail2ban-server", "cpu": 1.0, "rss": 9, "start": 8},
                {"pid": 70, "name": "sshd", "cpu": 1.0, "rss": 9, "start": 9},
                {"pid": 80, "name": "old-agent", "cpu": 1.0, "rss": 9}]
        url = "/api/v1/actions/prepare?server=ovh&kind=kill&arg="
        with mock.patch.object(api.remote, "servers", return_value=[{"name": "ovh", "host": "x"}]), \
                mock.patch.object(api.remote, "server", return_value={"name": "ovh", "host": "x"}), \
                mock.patch.object(api.remote, "last_data", return_value={"ram": {"total": 1 << 21}}), \
                mock.patch.object(api.remote, "run_agent", return_value=(True, json.dumps(rows))) as ra:
            self.assertEqual(self.post(url + "100-6")[0], 409)   # в списке его ещё не показывали
            items = json.loads(call("/api/v1/servers/ovh/procs", self.read)[2])["items"]
            self.assertEqual([i["kill"] for i in items], ["100-6", None, None, None, None])
            self.assertEqual(items[0]["mem"], 50.0)
            self.assertEqual(self.post(url + "70-9")[0], 409)
            prep = json.loads(self.post(url + "100-6")[2])
            self.assertIn("node", prep["html"])
            p = api.ACT.take(prep["token"], "app:Телефон")
            self.assertEqual((p.kind, p.arg), ("rkill", "ovh|100-6"))
            self.assertIn("node", api.actions.describe(p))
            ra.return_value = (True, "SIGTERM sent")
            with mock.patch.object(api.ACT, "log"):
                self.assertTrue(api.ACT.execute(p)[0])
            self.assertEqual(ra.call_args.args[1], ["kill", "100", "6"])
            ra.return_value = (False, "timeout")
            data = json.loads(call("/api/v1/servers/ovh/procs", self.read)[2])
            self.assertEqual(data["items"], [])
            self.assertIn("timeout", data["html"])

    def test_app_full_command(self):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        upd.effective_message.reply_photo = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = ["full", "Ноут"]
        with mock.patch.dict(api.CFG, {"api": {"listen": "100.64.0.1"}}):
            asyncio.run(api.cmd_app(upd, ctx))
            # проверяем внутри: patch.dict на выходе вернёт прежний CFG вместе с прежним списком устройств
            self.assertEqual(api.find_device("Ноут")["scope"], "actions")
            self.assertIn("с действиями", api.devices_text())


if __name__ == "__main__":
    unittest.main()

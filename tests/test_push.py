"""Push-уведомления (push.py) и /api/v1/push. Без сети: push.http подменяется, ключ сервисного аккаунта —
временный, создаётся в тесте."""
import asyncio
import base64
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402

sys.argv = ["bot.py", str(test_bot.CONF)]
import bot  # noqa: E402,F401
import api  # noqa: E402
import i18n  # noqa: E402
import push  # noqa: E402
import tgcore  # noqa: E402
from tgcore import S  # noqa: E402

NOW = 1_800_000_000.0
FCM = "fcm-token_" + "a" * 140

GS = {"project_info": {"project_number": "123456789", "project_id": "monitor-test"},
      "client": [{"client_info": {"mobilesdk_app_id": "1:123456789:android:other",
                                  "android_client_info": {"package_name": "com.example.other"}},
                  "api_key": [{"current_key": "KEY-OTHER"}]},
                 {"client_info": {"mobilesdk_app_id": "1:123456789:android:abc",
                                  "android_client_info": {"package_name": push.PACKAGE}},
                  "api_key": [{"current_key": "KEY-APP"}]}]}


def b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class PushTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = test_bot.TMP / "push"
        cls.dir.mkdir(exist_ok=True)
        (cls.dir / "gs.json").write_text(json.dumps(GS), encoding="utf-8")
        cls.has_crypto = push.available()
        if cls.has_crypto:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = cls.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()).decode()
            sa = {"type": "service_account", "project_id": "monitor-test", "private_key_id": "kid1",
                  "private_key": pem, "client_email": "push@monitor-test.iam.gserviceaccount.com",
                  "token_uri": "https://oauth2.googleapis.com/token"}
            (cls.dir / "sa.json").write_text(json.dumps(sa), encoding="utf-8")

    def setUp(self):
        i18n.set_lang("ru")
        S.unset("api_devices")
        api.SEEN.clear()
        push._TOKEN.clear()
        self.token = api.add_device("Телефон", now=NOW)
        # CFG не подменяем: S.set пересобирает его на месте и убрал бы секцию push
        self.conf = mock.patch.object(push, "conf", return_value={"service_account": str(self.dir / "sa.json"),
                                                                  "google_services": str(self.dir / "gs.json")})
        self.conf.start()

    def tearDown(self):
        self.conf.stop()
        S.unset("api_devices")

    def call(self, target, method="GET"):
        with mock.patch.object(api, "broadcast", mock.AsyncMock()):
            return asyncio.run(api.route(method, target, {"authorization": f"Bearer {self.token}"},
                                         "100.64.0.2", now=NOW))

    def test_app_options_pick_our_package(self):
        self.assertEqual(push.app_options(GS), {"project_id": "monitor-test", "sender_id": "123456789",
                                                "app_id": "1:123456789:android:abc", "api_key": "KEY-APP"})
        with self.assertRaises(push.PushError):
            push.app_options(GS, "com.example.none")

    def test_plain_strips_html(self):
        title, body = push.plain("<b>ubuntu-cx33</b>\n🔴 CPU 95% &gt; 90%\n<code>top</code>")
        self.assertEqual(title, "ubuntu-cx33")
        self.assertEqual(body, "🔴 CPU 95% > 90%\ntop")
        _t, long_body = push.plain("t\n" + "x" * 5000)
        self.assertEqual(len(long_body), push.BODY_MAX)
        self.assertEqual(push.plain("  \n "), ("", ""))

    def test_category_and_target(self):
        self.assertEqual(push.category("alert", "🚨 CPU: 95%"), "alert")
        self.assertEqual(push.category("ok", "✅ Восстановлено: cpu"), "ok")
        self.assertEqual(push.category("alert", "✅ Сервер снова работает"), "ok")
        self.assertEqual(push.category("alert", "🔐 Вход по SSH: root"), "security")
        self.assertEqual(push.category("alert", "🩹 Доступны обновления"), "update")
        self.assertEqual(push.category("alert", "📋 похоже на сводку"), "alert")   # тревога остаётся тревогой
        self.assertEqual(push.category("info", "🚨 сводка"), "report")
        self.assertEqual(push.category("stock", "🟢 можно заказать"), "news")
        self.assertTrue(push.is_info("stock") and push.is_info("info") and push.is_info("report"))
        self.assertFalse(push.is_info("alert") or push.is_info("backup") or push.is_info("security"))
        self.assertEqual(push.target("alert", "alert", "🚨 CPU", "cpu"), "alerts")
        self.assertEqual(push.target("alert", "alert", "⚠️ Ошибки в логах", "ovh|log:bot"), "logs")
        self.assertEqual(push.target("update", "alert", "🩹 Доступны", "apt:updates"), "updates")
        self.assertEqual(push.target("security", "security", "🚫 Автобан", None), "banned")
        self.assertEqual(push.target("ok", "ok", "✅ Восстановлено", "cpu"), "card")
        self.assertEqual(push.target("news", "stock", "🟢", None), "stock")
        self.assertEqual(push.target("report", "report", "📊", None), "report")

    def test_extras(self):
        labels = {"ubuntu-cx33": "local", "ovh": "ovh", "ovh-vps2": "ovh"}
        e = push.extras("ubuntu-cx33", "🚨 CPU 95%\nподробнее", "alert", "cpu", None, labels)
        self.assertEqual((e["server"], e["srv"], e["head"], e["text"], e["open"], e["key"]),
                         ("ubuntu-cx33", "local", "🚨 CPU 95%", "подробнее", "alerts", "cpu"))
        e = push.extras("ovh-vps2", "✅ Восстановлено: ovh · cpu", "ok", "ovh|cpu", None, labels)
        self.assertEqual((e["srv"], e["cat"], e["open"]), ("ovh", "ok", "card"))
        e = push.extras("[ovh-vps2] 🔁 Контейнер bot перезапустился", "", "alert", None, None, labels)
        self.assertEqual((e["srv"], e["head"]), ("ovh", "🔁 Контейнер bot перезапустился"))
        from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
        markup = M([[B("🛒 OVH VPS-3", url="https://www.ovhcloud.com/x")], [B("📦 Наличие", callback_data="stk:new")]])
        e = push.extras("🟢 VPS-3 можно заказать", "UK", "stock", None, markup, labels)
        self.assertEqual((e["cat"], e["open"], e["srv"]), ("news", "stock", ""))
        self.assertEqual(json.loads(e["links"]), [{"text": "🛒 OVH VPS-3", "url": "https://www.ovhcloud.com/x"}])
        msg = push.message("t", "a", "b", False, NOW, e)["message"]["data"]
        self.assertNotIn("key", msg)          # пустые поля не шлём
        self.assertEqual(msg["open"], "stock")

    def test_long_text_fits_fcm_limit(self):
        line = "🚨 Контейнер weather-bot: ошибка в логе, превышено время ожидания\n"
        title, body = push.plain("<b>ubuntu-cx33</b>\nСразу 40 событий:\n" + line * 40)
        links = json.dumps([{"text": "🛒" * 60, "url": "https://example.com/" + "a" * 480}] * 3, ensure_ascii=False)
        for extra_links in ("", links):
            e = dict(push.extras(title, body, "alert", "ovh|" + "k" * 300, None, {"ubuntu-cx33": "local"}), links=extra_links)
            data = push.message("t", title, body, False, NOW, e)["message"]["data"]
            self.assertLessEqual(push.data_size(data), 4096)
            self.assertNotIn("body", data)            # один и тот же текст дважды не шлём
            self.assertEqual(data["head"], "Сразу 40 событий:")
            self.assertTrue(data["text"].startswith("🚨 Контейнер"))
            self.assertTrue(data["text"].endswith("…"))
        short = push.message("t", "a", "b", False, NOW, {"head": "a", "text": "коротко"})["message"]["data"]
        self.assertEqual(short["text"], "коротко")
        self.assertEqual(push.message("t", "a", "b", False, NOW)["message"]["data"]["body"], "b")
        self.assertEqual(push.cut_bytes("приём", 7), "пр…")

    def test_mode_survives_new_qr_but_token_does_not(self):
        push.register("Телефон", FCM)
        push.set_mode("Телефон", "alerts")
        api.add_device("телефон", now=NOW, scope="actions")
        d = api.find_device("Телефон")
        self.assertEqual((d["push_mode"], d["scope"]), ("alerts", "actions"))
        self.assertNotIn("fcm", d)   # прежний телефон с этим именем уведомлений больше не получает

    def test_push_kind_of_alerts(self):
        from checks import Alert
        self.assertEqual(bot.jobs.push_kind(Alert("✅ Восстановлено: cpu", "cpu", "recovered")), "ok")
        self.assertEqual(bot.jobs.push_kind(Alert("🚨 копии", "bak:pc")), "backup")
        self.assertEqual(bot.jobs.push_kind(Alert("🛡 Подбор", "ovh|brute:ssh", "event")), "security")
        self.assertEqual(bot.jobs.push_kind(Alert("🚨 CPU", "cpu")), "alert")

    def test_hosting_api(self):
        with mock.patch("report_menu.billing_text", mock.AsyncMock(return_value="💰 <b>Оплата</b>")):
            status, _c, body = self.call("/api/v1/hosting?what=billing")
        self.assertEqual((status, json.loads(body)["html"]), (200, "💰 <b>Оплата</b>"))
        with mock.patch("stock.available_links", return_value=[("🛒 Hetzner CX33", "https://console.hetzner.com/projects")]):
            data = json.loads(self.call("/api/v1/hosting?what=stock")[2])
        self.assertEqual(data["links"][0]["url"], "https://console.hetzner.com/projects")
        self.assertEqual(self.call("/api/v1/hosting?what=x")[0], 400)

    def test_register_and_unregister(self):
        status, _ct, body = self.call("/api/v1/push?token=" + FCM, "POST")
        self.assertEqual(status, 200, body)
        self.assertEqual(api.find_device("Телефон")["fcm"], FCM)
        self.assertIn("🔔 push", api.devices_text())
        # тот же токен у другого устройства снимается
        api.add_device("Планшет", now=NOW)
        push.register("Планшет", FCM)
        self.assertNotIn("fcm", api.find_device("Телефон"))
        self.assertEqual(api.find_device("Планшет")["fcm"], FCM)
        status, _ct, _b = self.call("/api/v1/push?token=", "POST")
        self.assertEqual(status, 200)
        self.assertEqual(self.call("/api/v1/push?token=bad%20token", "POST")[0], 400)

    def test_probe_from_app(self):
        """«Проверить push» в приложении: только на это устройство, с меткой, не чаще раза в 5 с."""
        def ask(query):
            api.PROBES.clear()
            return self.call("/api/v1/push/test" + query, "POST")[0]
        with mock.patch.object(push, "send_all", return_value=1) as sent:
            self.assertEqual(ask("?id=p1"), 409)   # телефон ещё не прислал токен FCM
            push.register("Телефон", FCM)
            for bad in ("", "?id=" + "x" * 65, "?id=p&delay=61", "?id=p&delay=a"):
                self.assertEqual(ask(bad), 400)
            self.assertEqual(self.call("/api/v1/push/test?id=p1")[0], 405)
            sent.assert_not_called()
            self.assertEqual(ask("?id=p1"), 200)
            self.assertEqual(sent.call_args.kwargs, {"key": api.TEST_KEY, "only": ["Телефон"], "probe": "p1"})
            self.assertEqual(self.call("/api/v1/push/test?id=p2", "POST")[0], 429)
            sent.return_value = 0
            self.assertEqual(ask("?id=p3"), 502)
            sent.side_effect = lambda *a, **k: push.forget_tokens({"Телефон": FCM}) or 0
            self.assertEqual(ask("?id=p4"), 409)   # Google забыл телефон — приложение пришлёт новый токен

    def test_probe_later(self):
        push.register("Телефон", FCM)
        api.PROBES.clear()

        async def go():
            with mock.patch.object(push, "send_all", return_value=1) as sent, \
                    mock.patch.object(api.asyncio, "sleep", mock.AsyncMock()) as pause:
                res = await api.push_probe(api.find_device("Телефон"), {"id": "p", "delay": "30"}, NOW)
                self.assertEqual(res[0], 200)
                sent.assert_not_called()   # ответ телефону — сразу
                await asyncio.gather(*list(api.TASKS))
                pause.assert_awaited_once_with(30)
                sent.assert_called_once()
        asyncio.run(go())

    def test_register_needs_config(self):
        with mock.patch.object(push, "conf", return_value=None):
            self.assertEqual(self.call("/api/v1/push?token=" + FCM, "POST")[0], 409)
            status, _ct, body = self.call("/api/v1/push")
            self.assertEqual(json.loads(body)["enabled"], False)
            with mock.patch.object(api, "conf", return_value={"listen": "100.64.0.1"}):
                self.assertIn("Push-уведомления: выключены", api.devices_text())

    def test_get_options(self):
        if not self.has_crypto:
            self.skipTest("cryptography не установлена")
        status, _ct, body = self.call("/api/v1/push")
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(data["enabled"])
        self.assertEqual(data["options"]["api_key"], "KEY-APP")
        self.assertFalse(data["registered"])
        self.assertEqual(self.call("/api/v1/push", "PUT")[0], 405)
        # Сборка «Монитор · Funnel»: своего клиента в google-services.json нет — push для неё выключен
        status, _ct, body = self.call("/api/v1/push?pkg=" + push.PACKAGE + ".funnel")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["enabled"])
        self.assertEqual(self.call("/api/v1/push?pkg=com.evil")[0], 400)

    def test_send_all(self):
        if not self.has_crypto:
            self.skipTest("cryptography не установлена")
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        push.register("Телефон", FCM)
        api.add_device("Старый", now=NOW)
        push.register("Старый", "old-token_" + "b" * 140)
        calls = []

        def fake_http(method, url, headers, body):
            calls.append((url, headers, body))
            if "oauth2" in url:
                form = dict(p.split("=", 1) for p in body.decode().split("&"))
                head, claims, sig = form["assertion"].split(".")
                self.key.public_key().verify(b64d(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(),
                                             hashes.SHA256())  # подпись верна
                c = json.loads(b64d(claims))
                self.assertEqual(c["scope"], push.SCOPE)
                self.assertEqual(c["exp"] - c["iat"], 3600)
                return 200, {"access_token": "ya29.test", "expires_in": 3599}
            msg = json.loads(body)["message"]
            if msg["token"].startswith("old-token"):
                return 404, {"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}
            self.assertEqual(headers["Authorization"], "Bearer ya29.test")
            self.assertEqual(msg["data"]["title"], "ubuntu-cx33")
            self.assertIn(msg["data"]["head"], ("тест", "ещё"))
            self.assertEqual(msg["data"]["cat"], "alert")
            self.assertEqual(msg["data"]["silent"], "1")
            self.assertEqual(msg["android"]["priority"], "normal")
            return 200, {"name": "projects/monitor-test/messages/1"}

        with mock.patch.object(push, "http", fake_http), \
                mock.patch.object(push, "server_labels", return_value={"ubuntu-cx33": "local"}):
            self.assertEqual(push.send_all("<b>ubuntu-cx33</b>\nтест", True, now=NOW), 1)
            self.assertNotIn("fcm", api.find_device("Старый"))   # мёртвый токен забыт
            self.assertIn("projects/monitor-test/messages:send", calls[1][0])
            n = len(calls)
            self.assertEqual(push.send_all("<b>ubuntu-cx33</b>\nещё", True, now=NOW + 60), 1)
            self.assertEqual(len(calls), n + 1)   # access token из кэша

    def test_send_all_oauth_error(self):
        if not self.has_crypto:
            self.skipTest("cryptography не установлена")
        push.register("Телефон", FCM)
        with mock.patch.object(push, "http", return_value=(400, {"error": "invalid_grant"})), \
                self.assertLogs(tgcore.log, "ERROR"):
            self.assertEqual(push.send_all("<b>x</b>", False, now=NOW), 0)

    def test_notify_retries_only_failed_devices(self):
        push.register("Телефон", FCM)
        api.add_device("Второй", now=NOW)
        push.register("Второй", "second_" + "b" * 140)
        calls = []

        def run(answers):
            calls.clear()

            def fake_http(method, url, headers, body):
                msg = json.loads(body)["message"]
                calls.append((msg["token"][:6], msg["data"]["ts"]))
                r = answers.pop(0) if msg["token"].startswith("second") and answers else (200, {})
                if isinstance(r, Exception):
                    raise r
                return r

            async def go():
                push.notify("<b>Алерт</b>\nx")
                await asyncio.gather(*push.TASKS)
            with mock.patch.object(push, "RETRY_DELAYS", (0, 0)), \
                    mock.patch.object(push, "_load", return_value={"project_id": "p"}), \
                    mock.patch.object(push, "access_token", return_value="t"), \
                    mock.patch.object(push, "http", fake_http), self.assertLogs(tgcore.log, "WARNING"):
                asyncio.run(go())
            return [t for t, _ts in calls].count("second")

        self.assertEqual(run([(503, {}), push.PushError("network", temporary=True)]), 3)
        self.assertEqual(len(calls), 4)                      # первому телефону — один раз
        self.assertEqual(len({ts for _t, ts in calls}), 1)   # время сообщения у повторов прежнее
        self.assertEqual(run([(503, {})] * 9), 3)            # попытки кончились
        self.assertEqual(run([(400, {})]), 1)                # постоянная ошибка — без повторов

    def test_nothing_without_devices_or_config(self):
        with mock.patch.object(push, "http", side_effect=AssertionError("no network")):
            self.assertEqual(push.send_all("<b>x</b>", False, now=NOW), 0)   # нет токенов
            push.register("Телефон", FCM)
            with mock.patch.object(push, "conf", return_value=None):
                self.assertEqual(push.send_all("<b>x</b>", False, now=NOW), 0)

    def test_app_test_command(self):
        with mock.patch.object(push, "send_all", return_value=1) as sa:
            self.assertIn("Ни одно устройство", asyncio.run(api.push_test()))
            sa.assert_not_called()
            push.register("Телефон", FCM)
            text = asyncio.run(api.push_test())
            self.assertIn("1 из 1", text)
            self.assertIn("Проверка push", sa.call_args[0][0])
            self.assertFalse(sa.call_args[0][1])   # со звуком
        with mock.patch.object(push, "send_all", return_value=0):
            self.assertIn("❌", asyncio.run(api.push_test()))
        with mock.patch.object(push, "conf", return_value=None):
            self.assertIn("выключены", asyncio.run(api.push_test()))

    def test_push_mode(self):
        push.register("Телефон", FCM)
        status, _c, body = self.call("/api/v1/push?mode=alerts", "POST")
        data = json.loads(body)
        self.assertEqual((status, data["mode"], data["registered"]), (200, "alerts", True))  # токен не тронут
        self.assertEqual(json.loads(self.call("/api/v1/push")[2])["mode"], "alerts")
        self.assertEqual(self.call("/api/v1/push?mode=x", "POST")[0], 400)
        with mock.patch.object(push, "available", return_value=True), \
                mock.patch.object(push, "_load", return_value={"project_id": "p"}), \
                mock.patch.object(push, "access_token", return_value="t"), \
                mock.patch.object(push, "http", return_value=(200, {})) as http:
            self.assertEqual(push.send_all("<b>Отчёт</b>\nx", False, now=NOW, kind="info"), 0)
            http.assert_not_called()
            self.assertEqual(push.send_all("<b>Алерт</b>\nx", False, now=NOW), 1)
            self.assertEqual(json.loads(self.call("/api/v1/push?mode=all", "POST")[2])["mode"], "all")
            self.assertEqual(push.send_all("<b>Отчёт</b>\nx", False, now=NOW, kind="info"), 1)

    def test_broadcast_calls_hook(self):
        hook = mock.Mock()
        bot_ = mock.Mock(send_message=mock.AsyncMock())
        with mock.patch.object(tgcore, "PUSH", hook):
            asyncio.run(tgcore.broadcast(bot_, "<b>x</b>\ny", silent=True))
        hook.assert_called_once_with("<b>x</b>\ny", True, "alert", key=None, markup=None)
        with mock.patch.object(tgcore, "PUSH", mock.Mock(side_effect=RuntimeError)), \
                self.assertLogs(tgcore.log, "ERROR"):
            asyncio.run(tgcore.broadcast(bot_, "z"))   # сбой push не мешает Telegram
        self.assertTrue(bot_.send_message.await_count >= 2)


if __name__ == "__main__":
    unittest.main()

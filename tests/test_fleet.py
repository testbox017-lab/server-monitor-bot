"""«⬆️ Обновления» всех серверов (fleet.py): отчёт, установка на всех, итог на других серверах, API. Без сети и apt."""
import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402 — общая подготовка: временный config.yaml, без помощника и настоящих файлов сервера

sys.argv = ["bot.py", str(test_bot.CONF)]
import bot  # noqa: E402
import actions  # noqa: E402
import api  # noqa: E402
import fleet  # noqa: E402
import i18n  # noqa: E402
import pkgupdates  # noqa: E402
import remote  # noqa: E402
from tgcore import ACT, CFG, S, STATE  # noqa: E402

LOCAL_PKGS = [pkgupdates.Pkg("openssl", "3.1", "3.0", "noble-security"), pkgupdates.Pkg("vim", "9.1", "9.0", "noble-updates"),
              pkgupdates.Pkg("snapd", "2", "1", "noble-updates", held="phased")]
OVH = [{"name": "curl", "security": True}, {"name": "nano", "security": False}]


def cbs(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class FleetTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        for d in (remote.LAST, remote.ERRORS, remote.UPDATES):
            d.clear()
        STATE.remote_apt = {}
        now = time.time()
        for n in ("ovh", "contabo"):
            remote.LAST[n] = {"ts": now, "data": {"apt_running": False, "apt_lists_at": now}, "new": False}
        remote.UPDATES["ovh"] = {"ts": now, "pkgs": OVH, "stale": 0}
        remote.UPDATES["contabo"] = {"ts": now, "pkgs": [], "stale": 0}
        self.agent = mock.MagicMock(return_value=(True, "Running as unit"))
        self.helper = mock.MagicMock(return_value=(True, "started"))
        servers = [{"name": "ovh", "host": "203.0.113.5", "title": "ovh-vps"}, {"name": "contabo", "host": "203.0.113.6"}]
        for p in (mock.patch.object(remote, "servers", return_value=servers),   # CFG меняется при записи настроек
                  mock.patch.object(remote, "run_agent", self.agent), mock.patch.object(ACT, "_helper", self.helper),
                  mock.patch.object(STATE, "save"), mock.patch.object(ACT, "log"),
                  mock.patch.object(pkgupdates, "upgradable", return_value=LOCAL_PKGS),
                  mock.patch.object(pkgupdates, "running", return_value=False),
                  mock.patch.object(pkgupdates, "reboot_info", return_value=None),
                  mock.patch.object(pkgupdates, "lists_age", return_value=now)):
            p.start()
            self.addCleanup(p.stop)
        remote.setup(CFG, test_bot.TMP)

    def tearDown(self):
        STATE.remote_apt = {}
        ACT.pending.clear()

    def test_view(self):
        text, markup = fleet.view()
        self.assertIn("ovh-vps", text)
        self.assertIn("openssl", text)
        self.assertIn("✅ Все пакеты обновлены", text)          # contabo
        self.assertIn("⏸ Ubuntu пока отложила: snapd 1 → 2", text)
        self.assertEqual(cbs(markup), ["fu:go:security", "fu:go:all", "pkg:go:security", "pkg:go:all",
                                       "rs:ovh:do:apt:security", "rs:ovh:do:apt:all",
                                       "pkg:view:all", "rs:ovh:upd:all", "rs:contabo:upd:all", "fu:r"])
        self.assertIn("(4)", markup.inline_keyboard[1][0].text)  # 2 своих (без snapd) + 2 на ovh
        self.agent.assert_not_called()                           # списки ещё свежие

    def test_no_link_busy_and_actions_off(self):
        remote.ERRORS["ovh"] = "timeout <1>"
        STATE.remote_apt = {"contabo": {"mode": "all", "ts": time.time(), "names": []}}
        text, markup = fleet.view()
        self.assertIn("Нет связи: timeout &lt;1&gt;", text)
        self.assertIn("идёт установка", text)
        self.assertNotIn("rs:ovh:do:apt:all", cbs(markup))
        with mock.patch.dict(CFG, {"actions_enabled": False}):
            self.assertFalse([c for c in cbs(fleet.view()[1]) if "go:" in c or ":do:" in c])

    def test_kept_kernel_is_named(self):
        """Ядро, которое apt держит, названо в общем отчёте, а не спрятано за «✅ Все пакеты обновлены»."""
        pkgs = [pkgupdates.Pkg("linux-image-virtual", "7.0.0-56.56", "7.0.0-48.48", "noble-updates", held="kept")]
        remote.UPDATES["contabo"]["pkgs"] = [{"name": "libfoo", "security": False, "held": "kept"}]
        with mock.patch.object(pkgupdates, "upgradable", return_value=pkgs):
            text, markup = fleet.view()
            data = fleet.api_data()["servers"]
        own = text.split("🖥")[1]
        self.assertIn("🐧 Новое ядро: linux-image-virtual 7.0.0-48.48 → 7.0.0-56.56", own)
        self.assertIn("⚠️ Осталось поставить вручную: 1", own)
        self.assertNotIn("✅", own)
        self.assertIn("⏸ apt держит: libfoo", text)
        self.assertNotIn("pkg:go:all", cbs(markup))
        self.assertEqual([s["manual"] for s in data], [1, 0, 1])
        self.assertIn("linux-image-virtual", data[0]["held_lines"][0])

    def test_kernel_installed_by_button(self):
        """Помощник новый — ядро не «вручную», а ставится кнопкой «Всё»."""
        pkgs = [pkgupdates.Pkg("linux-image-virtual", "7.0.0-56.56", "7.0.0-48.48", "noble-updates")]
        with mock.patch.object(pkgupdates, "upgradable", return_value=pkgs):
            text, markup = fleet.view()
        self.assertIn("🐧 <code>linux-image-virtual</code>", text.split("🖥")[1])
        self.assertIn("pkg:go:all", cbs(markup))

    def test_held_follows_helper(self):
        """Симуляция — теми же ключами apt, что у установленного помощника."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "helper"
            for text, new in (("old", False), ("--with-new-pkgs", True), (None, False)):
                f.write_text(text) if text else f.unlink()
                with mock.patch.object(pkgupdates, "HELPER", str(f)), mock.patch.object(pkgupdates, "_run") as run, \
                        mock.patch.object(pkgupdates.shutil, "which", return_value="/usr/bin/apt-get"):
                    run.return_value = mock.Mock(returncode=0, stdout="")
                    pkgupdates.held()
                self.assertEqual("--with-new-pkgs" in run.call_args.args[0], new)

    def test_reboot_button(self):
        remote.LAST["ovh"]["data"]["reboot_required"] = True
        self.assertEqual([c for c in cbs(fleet.view()[1]) if "reboot" in c], ["rs:ovh:do:reboot:-"])
        with mock.patch.object(pkgupdates, "reboot_info", return_value=[]):
            _t, markup = fleet.view()
            self.assertEqual([c for c in cbs(markup) if "reboot" in c], ["act:reboot", "rs:ovh:do:reboot:-"])
            self.assertIn("🔄 Перезагрузить ovh-vps", [b.text for row in markup.inline_keyboard for b in row])
            self.assertEqual([s["can_reboot"] for s in fleet.api_data()["servers"]], [True, True, False])
            with mock.patch.dict(CFG, {"actions_enabled": False}):
                self.assertFalse(any(s["can_reboot"] for s in fleet.api_data()["servers"]))
            with mock.patch.object(pkgupdates, "running", return_value=True):   # установку не обрываем
                self.assertNotIn("act:reboot", cbs(fleet.view()[1]))
        remote.ERRORS["ovh"] = "timeout"
        self.assertFalse([c for c in cbs(fleet.view()[1]) if "reboot" in c])

    def test_refresh(self):
        self.agent.return_value = (True, json.dumps(OVH))
        self.helper.return_value = (False, "нет прав")
        text, _m = fleet.view(refresh=True)
        self.helper.assert_called_once_with("apt-refresh", timeout=600)
        self.assertEqual(self.agent.call_count, 2)
        self.assertIn("Не удалось обновить списки пакетов: нет прав", text)

    def test_install_all(self):
        token, text = fleet.ask_all("all", 42)
        self.assertIn("на всех серверах", text)
        self.assertNotIn("contabo", text)
        p = ACT.take(token, 42)
        self.assertEqual(p.extra["targets"], ["local", "ovh"])
        order = []
        self.agent.side_effect = lambda srv, args, **k: order.append(args) or (True, "ok")
        self.helper.side_effect = lambda *a, **k: order.append(a) or (True, "ok")
        ok, out = ACT.execute(p)
        self.assertTrue(ok)
        self.assertEqual(order, [["apt-upgrade", "all"], ("apt-upgrade", "all")])  # свой сервер последним
        self.assertIn("✅ ovh-vps: установка запущена", out)
        self.assertEqual(STATE.remote_apt["ovh"]["names"], ["curl", "nano"])
        self.assertIn("всех серверах", actions.describe(p))

    def test_install_partly_failed(self):
        token, _t = fleet.ask_all("security", 42)
        self.agent.return_value = (False, "package upgrade is already running")
        ok, out = ACT.execute(ACT.take(token, 42))
        self.assertFalse(ok)
        self.assertIn("❌ ovh-vps", out)
        self.assertIn(f"✅ {fleet.host()}", out)
        self.assertEqual(STATE.remote_apt, {})

    def test_nothing_to_install(self):
        remote.UPDATES["ovh"]["pkgs"] = []
        with mock.patch.object(pkgupdates, "upgradable", return_value=[]):
            self.assertEqual(fleet.ask_all("all", 42), (None, "Нечего устанавливать"))
        self.assertIsNone(fleet.ask_all("dist", 42)[0])

    def test_remote_result(self):
        fleet.started("ovh", "all")
        now = time.time()
        self.assertEqual(fleet.finished(now), [])                # отчёт агента ещё старый
        remote.LAST["ovh"] = {"ts": now + 60, "data": {"apt_running": True}}
        self.assertEqual(fleet.finished(now + 60), [])           # установка идёт
        remote.LAST["ovh"] = {"ts": now + 120, "data": {"apt_running": False, "reboot_required": True}}
        self.agent.return_value = (True, json.dumps([OVH[1]]))
        sent = mock.AsyncMock()
        with mock.patch.object(fleet, "broadcast", sent):
            asyncio.run(fleet.report_remote(None))
            asyncio.run(fleet.report_remote(None))
        sent.assert_awaited_once()
        text, markup = sent.await_args.args[1:3]
        self.assertTrue(text.startswith("<b>ovh-vps</b>"))
        self.assertIn("1 пак. (curl)", text)
        self.assertIn("Остались без обновления: 1 (nano)", text)
        self.assertIn("rs:ovh:do:reboot:-", cbs(markup))

    def test_remote_result_failed_unknown_and_timeout(self):
        job = {"mode": "all", "ts": 0, "names": ["curl"]}
        self.assertIn("не удалась", fleet.result("ovh", job, OVH))
        self.assertIn("завершена", fleet.result("ovh", dict(job, names=None), []))
        now = time.time()
        STATE.remote_apt = {"ovh": {"mode": "all", "ts": now, "names": ["curl"]}, "gone": {"mode": "all", "ts": now, "names": []}}
        out = fleet.finished(now + fleet.WAIT_MAX + 1)
        self.assertEqual([n for n, _t in out], ["ovh"])          # сервер убрали из настроек — молча забыть
        self.assertIn("Не дождался", out[0][1])
        self.assertEqual(STATE.remote_apt, {})

    def test_buttons_and_command(self):
        upd = mock.MagicMock()
        upd.effective_chat.id, upd.effective_chat.type = 42, "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        q = upd.callback_query
        q.answer = mock.AsyncMock()
        q.edit_message_text = mock.AsyncMock()
        q.data = "fu:r"
        self.agent.return_value = (True, "[]")
        asyncio.run(bot.on_button(upd, mock.MagicMock()))
        self.assertIn("Обновления серверов", q.edit_message_text.await_args.args[0])
        q.data = "fu:go:all"
        asyncio.run(bot.on_button(upd, mock.MagicMock()))
        self.assertIn("на всех серверах", upd.effective_message.reply_text.await_args.args[0])
        ctx = mock.MagicMock(args=[])
        upd.effective_message.text = "⬆️ Обновления"
        asyncio.run(bot.on_text(upd, ctx))
        self.assertIn("Обновления серверов", upd.effective_message.reply_text.await_args.args[0])

    def test_back_to_all_servers(self):
        """Окно сервера, открытое из общего отчёта: «Назад» — к отчёту (и после «Проверить заново»), а не к карточке."""
        self.agent.return_value = (True, json.dumps(OVH))
        for start, title in (("rs:ovh:upd:all", "ovh-vps"), ("pkg:view:all", fleet.host())):
            q = mock.MagicMock(data=start, answer=mock.AsyncMock(), edit_message_text=mock.AsyncMock())
            upd = mock.MagicMock(callback_query=q)
            upd.effective_chat.id, upd.effective_chat.type = 42, "private"
            upd.effective_message.reply_text = mock.AsyncMock()
            for _step in range(2):
                asyncio.run(bot.on_button(upd, mock.MagicMock()))
                call = q.edit_message_text.await_args
                self.assertIn(f"<b>{title}</b>", call.args[0])
                back = cbs(call.kwargs["reply_markup"])
                self.assertIn("fu:view", back)
                q.data = next(c for c in back if "refresh" in c)
            upd.effective_message.reply_text.assert_not_awaited()   # всё в одном сообщении
        self.assertNotIn("fu:view", cbs(bot.rupd_view("ovh")[1]) + cbs(bot.pkg_view()[1]))

    def test_api(self):
        S.unset("api_devices")
        self.addCleanup(S.unset, "api_devices")
        full, read = api.add_device("Полный", scope="actions"), api.add_device("Чтение")

        def call(target, token, method="GET"):
            with mock.patch.object(api, "broadcast", mock.AsyncMock()):
                st, _c, body = asyncio.run(api.route(method, target, {"authorization": f"Bearer {token}"}, "100.64.0.2"))
            return st, json.loads(body)

        st, data = call("/api/v1/updates", read)
        self.assertEqual(st, 200)
        self.assertEqual([(s["id"], s["security"], s["all"]) for s in data["servers"]],
                         [("local", 1, 2), ("ovh", 1, 2), ("contabo", 0, 0)])
        self.assertEqual([i["mode"] for i in data["install"]], ["security", "all"])
        self.assertEqual(call("/api/v1/updates?refresh=1", read)[0], 403)
        self.assertEqual(call("/api/v1/actions/prepare?server=*&kind=reboot", full, "POST")[0], 400)
        self.assertEqual(call("/api/v1/actions/prepare?server=*&kind=apt&arg=all", read, "POST")[0], 403)
        st, data = call("/api/v1/actions/prepare?server=*&kind=apt&arg=security", full, "POST")
        self.assertEqual(st, 200)
        self.assertEqual(ACT.pending[data["token"]].kind, "aptall")


if __name__ == "__main__":
    unittest.main()

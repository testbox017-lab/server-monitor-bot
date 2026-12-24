"""Лента сообщений для приложения на ПК (events.py, GET /api/v1/events). Без сети, база — во временной папке."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402

sys.argv = ["bot.py", str(test_bot.CONF)]
import bot  # noqa: E402,F401
import api  # noqa: E402
import events  # noqa: E402
import i18n  # noqa: E402
import tgcore  # noqa: E402
from tgcore import S  # noqa: E402

NOW = 1_800_000_000.0


class EventsTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(events, "_path", return_value=Path(tmp.name) / "events.db")
        p.start()
        self.addCleanup(p.stop)

    def test_first_request_gives_only_number(self):
        self.assertEqual(events.since(None), {"events": [], "last": 0, "more": False, "reset": False})
        events.add("🔴 Диск\nзанято 95%", now=NOW)
        self.assertEqual(events.since(None), {"events": [], "last": 1, "more": False, "reset": False})

    def test_fields(self):
        with mock.patch.object(events.push, "server_labels", return_value={"host1": "local", "ovh": "ovh"}):
            events.add("<b>host1</b>\n🔴 Диск &lt;/&gt;\nзанято 95%", key="disk:/", now=NOW)
            events.add("✅ Диск: норма", silent=True, kind="ok", key="ovh|disk:/", now=NOW + 1)
        r = events.since(0)
        self.assertEqual(r["last"], 2)
        a, b = r["events"]
        self.assertEqual((a["id"], a["head"], a["text"], a["server"], a["srv"], a["cat"], a["key"], a["open"]),
                         (1, "🔴 Диск </>", "занято 95%", "host1", "local", "alert", "disk:/", "alerts"))
        self.assertFalse(a["silent"])
        self.assertEqual((b["cat"], b["srv"], b["silent"], b["links"]), ("ok", "ovh", True, []))
        self.assertEqual([e["id"] for e in events.since(1)["events"]], [2])
        self.assertEqual(events.since(2)["events"], [])

    def test_old_removed_numbers_grow(self):
        with mock.patch.object(events, "KEEP", 3):
            for i in range(5):
                events.add(f"т{i}", now=NOW)
        self.assertEqual([e["id"] for e in events.since(0)["events"]], [3, 4, 5])

    def test_more_and_reset(self):
        with mock.patch.object(events, "LIMIT", 2):
            for i in range(3):
                events.add(f"т{i}", now=NOW)
            r = events.since(0)
            self.assertEqual((len(r["events"]), r["more"]), (2, True))
            self.assertFalse(events.since(2)["more"])
        r = events.since(99)   # базу завели заново: номер приложения больше последнего
        self.assertEqual((r["reset"], r["last"], r["events"]), (True, 3, []))

    def test_long_text_not_cut_like_push(self):
        events.add("Отчёт\n" + "я" * 4000, now=NOW)
        self.assertEqual(len(events.since(0)["events"][0]["text"]), 4000)

    def test_broadcast_writes_in_order(self):
        async def run():
            for i in range(20):
                await tgcore.broadcast(SimpleNamespace(send_message=mock.AsyncMock()), f"сообщение {i}")
            await asyncio.gather(*list(events._TASKS))
        with mock.patch.object(tgcore, "PUSH", None), mock.patch.object(tgcore, "EVENTS", events.notify), \
                mock.patch.object(events, "_enabled", return_value=True):
            asyncio.run(run())
        self.assertEqual([e["head"] for e in events.since(0)["events"]], [f"сообщение {i}" for i in range(20)])

    def test_without_api_section_nothing_written(self):
        async def run():
            events.notify("текст")
        with mock.patch.object(events, "_enabled", return_value=False):
            asyncio.run(run())
        self.assertEqual(events.since(None)["last"], 0)

    def test_api(self):
        S.unset("api_devices")
        self.addCleanup(S.unset, "api_devices")
        token = api.add_device("ПК", now=NOW)
        events.add("🔴 Диск", now=NOW)

        def call(target, tok):
            async def run():
                r = await api.route("GET", target, {"authorization": f"Bearer {tok}"}, "100.64.0.2", now=NOW)
                await asyncio.gather(*list(api.TASKS))
                return r
            with mock.patch.object(api, "broadcast", mock.AsyncMock()):
                status, _ctype, body = asyncio.run(run())
            return status, json.loads(body)
        self.assertEqual(call("/api/v1/events", "bad")[0], 401)
        self.assertEqual(call("/api/v1/events?after=x", token)[0], 400)
        self.assertEqual(call("/api/v1/events", token), (200, {"events": [], "last": 1, "more": False, "reset": False}))
        status, r = call("/api/v1/events?after=0", token)
        self.assertEqual((status, r["events"][0]["head"]), (200, "🔴 Диск"))


if __name__ == "__main__":
    unittest.main()

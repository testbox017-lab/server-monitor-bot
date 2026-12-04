"""Графики CPU/RAM, диска и сети картинкой в отчёте (report_menu.report_charts, send_report)."""

import asyncio
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bot  # noqa: E402  общий config.yaml и data_dir во временной папке
from test_bot import T0, TMP, filled_history  # noqa: E402

import history  # noqa: E402


class ReportChartsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(test_bot.CONF)]
        import bot
        import report_menu
        cls.bot, cls.rm = bot, report_menu
        cls.hist = filled_history(TMP / "report_charts.db")

    def setUp(self):
        self.bot.S.reset()

    def tearDown(self):
        self.bot.S.reset()

    def test_chart_png_window(self):
        png = history.chart_png(self.hist, "24h", dt.timezone.utc, "H", T0 - 3 * 86400, T0 - 4 * 86400, "H: 01.01")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertIsNone(history.chart_png(self.hist, "24h", dt.timezone.utc, "H", T0 - 30 * 86400,
                                            T0 - 31 * 86400))   # истории за то время нет

    def test_charts_for_all_servers(self):
        rm = self.rm
        remote_hist = filled_history(TMP / "report_charts_ovh.db", days=1)
        cfg = {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}, {"name": "new", "host": "203.0.113.6"}]}
        empty = history.History(TMP / "report_charts_new.db")
        with mock.patch.dict(rm.CFG, cfg), mock.patch.object(rm, "HIST", self.hist), \
             mock.patch.object(rm, "host", return_value="Hetzner"), \
             mock.patch.object(rm.remote, "history", side_effect=lambda n, d: remote_hist if n == "ovh" else empty):
            charts = rm.report_charts("w", None, T0)
        self.assertEqual([name for _png, name in charts], ["Hetzner", "ovh"])  # у «new» истории нет
        self.assertTrue(all(png.startswith(b"\x89PNG") for png, _n in charts))

    def test_send_report_attaches_charts_and_toggle(self):
        rm = self.rm
        botapi = mock.MagicMock()
        botapi.send_message = mock.AsyncMock()
        botapi.send_photo = mock.AsyncMock()
        botapi.send_media_group = mock.AsyncMock()
        with mock.patch.object(rm.report, "build", return_value=["text"]), \
             mock.patch.object(rm, "report_charts", return_value=[(b"png1", "Hetzner")]):
            asyncio.run(rm.send_report(botapi, 42, "d"))
        botapi.send_photo.assert_awaited_once()
        self.assertEqual(botapi.send_photo.await_args.kwargs["caption"], "Hetzner")
        with mock.patch.object(rm.report, "build", return_value=["text"]), \
             mock.patch.object(rm, "report_charts", return_value=[(b"p1", "Hetzner"), (b"p2", "ovh")]):
            asyncio.run(rm.send_report(botapi, 42, "d", silent=True))
        media = botapi.send_media_group.await_args.args[1]
        self.assertEqual([m.caption for m in media], ["Hetzner", "ovh"])
        self.assertTrue(botapi.send_media_group.await_args.kwargs["disable_notification"])

        self.assertIn("rep:charts", [b.callback_data for r in rm.report_kb().inline_keyboard for b in r])
        upd, ctx = mock.MagicMock(), mock.MagicMock()
        upd.callback_query.edit_message_text = mock.AsyncMock()
        asyncio.run(rm.handle_report(upd, ctx, ["rep", "charts"]))
        self.assertFalse(rm.CFG["report_charts"])
        botapi.send_photo.reset_mock()
        with mock.patch.object(rm.report, "build", return_value=["text"]), \
             mock.patch.object(rm, "report_charts") as rc:
            asyncio.run(rm.send_report(botapi, 42, "d"))
        rc.assert_not_called()
        botapi.send_photo.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()

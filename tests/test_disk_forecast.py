"""Прогноз заполнения диска: тренд, алерт по всем серверам, строка в отчёте, настройка."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bot import T0, TMP, filled_history  # noqa: E402

import checks  # noqa: E402
import history  # noqa: E402
import i18n  # noqa: E402
import incidents  # noqa: E402
import report  # noqa: E402
import smart  # noqa: E402
import test_bot  # noqa: E402


class DiskForecastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hist = filled_history(TMP / "forecast.db")          # диск 50% → 70% за 7 дней

    def setUp(self):
        i18n.set_lang("ru")

    def test_trend(self):
        days, per_day, last = self.hist.disk_trend(T0)
        self.assertAlmostEqual(per_day, 20 / 7, delta=0.1)
        self.assertAlmostEqual(last, 70, delta=0.1)
        self.assertAlmostEqual(days, 30 / per_day, delta=0.5)
        self.assertEqual(self.hist.disk_forecast(T0), days)
        self.assertIsNone(history.History(TMP / "forecast_empty.db").disk_trend(T0))

    def test_alert_once_a_day_per_server(self):
        st = checks.AlertState()
        cfg = {"disk_forecast_days": 14}
        out = smart.disk_forecast_events(cfg, st, self.hist, T0, False, False)
        self.assertEqual(len(out), 1)
        self.assertIn("💽 Диск / заполнится примерно через 11 дн.: сейчас занято 70%, растёт на 2.9% в сутки", out[0].text)
        self.assertIsNone(out[0].server)
        self.assertEqual(smart.disk_forecast_events(cfg, st, self.hist, T0 + 3600, False, False), [])  # не чаще раза в сутки
        other = smart.disk_forecast_events(cfg, st, self.hist, T0 + 3600, False, False, "ovh")       # другой сервер — свой счёт
        self.assertEqual([a.server for a in other], ["ovh"])
        self.assertEqual(checks.key_label("ovh|disk_forecast"), "ovh · прогноз диска")
        self.assertEqual(incidents.event_kind(out[0].text), "прогноз диска")

    def test_alert_limits(self):
        for cfg, muted, quiet in (({"disk_forecast_days": 7}, False, False),   # 10 дней > 7 — рано
                                  ({"disk_forecast_days": 0}, False, False),   # выключено
                                  ({}, True, False), ({}, False, True)):        # /mute и ночь
            self.assertEqual(smart.disk_forecast_events(cfg, checks.AlertState(), self.hist, T0, muted, quiet), [], cfg)
        self.assertEqual(len(smart.disk_forecast_events({}, checks.AlertState(), self.hist, T0, False, False)), 1)  # по умолчанию 14

    def test_report_line(self):
        inc = incidents.Incidents(TMP / "forecast_inc.db")
        text = report.server_section({}, "Hetzner", "", T0 - 86400, T0, T0, inc=inc, hist=self.hist, live={})
        self.assertIn("🔮 Прогноз: диск / заполнится примерно через 11 дн. (+2.9% в сутки)", text)
        self.assertIn("диск заполнится примерно через 11 дн.", text)   # и в «Обратить внимание»
        empty = history.History(TMP / "forecast_empty2.db")
        text = report.server_section({}, "ovh", "ovh", T0 - 86400, T0, T0, inc=inc, hist=empty, live={})
        self.assertIn("🔮 Прогноз: место на диске / не убывает", text)


class DiskForecastSettingTest(unittest.TestCase):
    def test_smd_button(self):
        import asyncio
        from unittest import mock
        sys.argv = ["bot.py", str(test_bot.CONF)]
        import bot
        bot.S.reset()
        self.assertEqual(bot.CFG["disk_forecast_days"], 14)
        cbs = [x.callback_data for r in bot.settings_menu.smart_view()[1].inline_keyboard for x in r]
        self.assertTrue({"smd:0", "smd:7", "smd:14", "smd:30"} <= set(cbs))
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.callback_query.data = "smd:30"
        upd.callback_query.answer = mock.AsyncMock()
        upd.callback_query.edit_message_text = mock.AsyncMock()
        asyncio.run(bot.on_button(upd, mock.MagicMock()))
        self.assertEqual(bot.CFG["disk_forecast_days"], 30)
        bot.S.reset()


if __name__ == "__main__":
    unittest.main()

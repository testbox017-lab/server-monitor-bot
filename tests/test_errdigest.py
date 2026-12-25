"""errdigest.py: сводка ошибок ботов за сутки; строки считаются и ночью, и при /mute."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import checks  # noqa: E402
import errdigest  # noqa: E402
import i18n  # noqa: E402
import remote  # noqa: E402

NOW = 1_800_000_000


class TemplateTest(unittest.TestCase):
    def test_variable_parts_removed(self):
        a = errdigest.template("2026-12-15 10:00:01,123 ERROR chat 12345 timeout after 5.2s from 1.2.3.4:443")
        b = errdigest.template("2026-12-15 11:22:33,999 ERROR chat 777 timeout after 30s from 10.0.0.1:80")
        self.assertEqual(a, b)
        self.assertIn("ERROR chat", a)
        self.assertNotIn("2026", a)

    def test_ids(self):
        self.assertEqual(errdigest.template("Exception id=550e8400-e29b-41d4-a716-446655440000"),
                         errdigest.template("Exception id=123e4567-e89b-12d3-a456-426614174000"))


class DigestTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        self.st = checks.AlertState()

    def test_top_and_text(self):
        lines = ["ERROR db timeout 1"] * 7 + ["ERROR db timeout 2"] * 3 + [f"ERROR kind{c} x" for c in "abcdefg"]
        errdigest.add(self.st, "", "bankinfo_bot-bot-1", lines, NOW - 3600 * 20)
        errdigest.add(self.st, "ovh", "weather-bot", ["Traceback (most recent call last):"], NOW)
        text = errdigest.text(self.st.err_digest, {"": "cx33", "ovh": "OVH VPS"}, NOW, lambda ts: "09:00")
        self.assertIn("🧾 <b>Ошибки ботов за 20 ч</b>", text)
        self.assertIn("<b>bankinfo_bot-bot-1</b> — 17 строк с ошибками", text)
        self.assertIn("10× <code>ERROR db timeout 1</code> (последний раз 09:00)", text)
        self.assertIn("и ещё 3 строк других видов", text)  # топ-5: 10 + 4×1, остальные 3
        self.assertIn("<b>weather-bot [OVH VPS]</b>", text)
        self.assertLess(text.index("bankinfo"), text.index("weather-bot"))  # больше ошибок — выше

    def test_empty_and_reset(self):
        self.assertIsNone(errdigest.text(self.st.err_digest, {}, NOW))
        errdigest.add(self.st, "", "x", ["ERROR a"], NOW)
        errdigest.take(self.st, NOW)
        self.assertIsNone(errdigest.text(self.st.err_digest, {}, NOW))

    def test_template_cap(self):
        errdigest.add(self.st, "", "x", [f"ERROR word{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(200)], NOW)
        per = self.st.err_digest["items"]["|x"]
        self.assertEqual(len(per), errdigest.MAX_TEMPLATES + 1)
        self.assertEqual(sum(r[0] for r in per.values()), 200)

    def test_html_escaped(self):
        errdigest.add(self.st, "", "a<b", ["ERROR <script>"], NOW)
        text = errdigest.text(self.st.err_digest, {}, NOW)
        self.assertIn("a&lt;b", text)
        self.assertIn("&lt;script&gt;", text)


class CountedWhenSilentTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_own_logs_counted_when_muted(self):
        st = checks.AlertState()
        st.log_checked["c"] = NOW - 600
        logs = lambda name, since: "ok\nERROR boom 1\nERROR boom 2\n"  # noqa: E731
        out = checks._scan_logs({}, st, NOW, "c", "c", "log:c", logs, muted=True, quiet=False)
        self.assertEqual(out, [])
        self.assertEqual(sum(r[0] for r in st.err_digest["items"]["|c"].values()), 2)

    def test_own_logs_alert_still_works(self):
        st = checks.AlertState()
        st.log_checked["c"] = NOW - 600
        out = checks._scan_logs({}, st, NOW, "c", "c", "log:c", lambda n, s: "ERROR boom", False, False)
        self.assertEqual(len(out), 1)
        self.assertIn("|c", st.err_digest["items"])

    def test_remote_counted_when_quiet(self):
        st = checks.AlertState()
        out = remote._log_alerts({}, st, NOW, "ovh", ["weather-bot"], {"weather-bot": ["ERROR x", "fine"]},
                                 "log", muted=False, quiet=True)
        self.assertEqual(out, [])
        self.assertEqual(st.err_digest["items"]["ovh|weather-bot"][errdigest.template("ERROR x")][0], 1)


if __name__ == "__main__":
    unittest.main()

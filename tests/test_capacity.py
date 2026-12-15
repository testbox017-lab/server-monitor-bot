"""capacity.py: совет по запасу мощности по истории метрик (во временной базе)."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import capacity  # noqa: E402
import history  # noqa: E402
import i18n  # noqa: E402

NOW = 1_800_000_000


def fill(h, cpu_fn, ram_fn, days=30, step=3600):
    for i in range(int(days * 86400 / step)):
        ts = NOW - i * step
        h.record_row(ts, cpu_fn(i), ram_fn(i), 40, None, None, 0.5)


class CapacityTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def hist(self, name):
        return history.History(Path(self.tmp.name) / f"{name}.db")

    def test_pct(self):
        self.assertEqual(capacity.pct(list(range(101)), 95), 95)
        self.assertEqual(capacity.pct([5], 95), 5)

    def test_spike_is_not_upgrade(self):
        h = self.hist("a")
        fill(h, lambda i: 100 if i == 3 else 10, lambda i: 50)  # один всплеск CPU до 100%
        st = capacity.stats(h.rows(NOW - 30 * 86400, NOW))
        self.assertEqual(st["cpu_max"], 100)
        self.assertEqual(capacity.verdict({}, st), "ok")

    def test_verdicts_and_text(self):
        busy, idle, mid = self.hist("busy"), self.hist("idle"), self.hist("mid")
        fill(busy, lambda i: 30, lambda i: 88)
        fill(idle, lambda i: 3, lambda i: 15)
        fill(mid, lambda i: 40, lambda i: 60)
        text = "\n".join(capacity.advice({}, [("cx33", busy), ("ovh", idle), ("cb", mid), ("none", None)], now=NOW))
        self.assertIn("📐", text)
        self.assertIn("⬆️ <b>cx33</b>", text)
        self.assertIn("Упирается: память", text)
        self.assertIn("⬇️ <b>ovh</b>", text)
        self.assertIn("✅ <b>cb</b>", text)
        self.assertNotIn("none", text)

    def test_thresholds_from_config(self):
        h = self.hist("t")
        fill(h, lambda i: 30, lambda i: 70)
        st = capacity.stats(h.rows(NOW - 30 * 86400, NOW))
        self.assertEqual(capacity.verdict({"capacity_high": 65}, st), "up")
        self.assertEqual(capacity.verdict({"capacity_low": 75}, st), "low")

    def test_too_little_data(self):
        h = self.hist("new")
        fill(h, lambda i: 99, lambda i: 99, days=1)
        self.assertEqual(capacity.advice({}, [("new", h)], now=NOW), [])

    def test_html_escaped_and_disabled(self):
        h = self.hist("e")
        fill(h, lambda i: 40, lambda i: 60)
        self.assertIn("a&lt;b", "\n".join(capacity.advice({}, [("a<b", h)], now=NOW)))
        self.assertFalse(capacity.enabled({"capacity_advice": False}))
        self.assertTrue(capacity.enabled({}))


if __name__ == "__main__":
    unittest.main()

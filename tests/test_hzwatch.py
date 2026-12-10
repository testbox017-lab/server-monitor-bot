"""Тревоги Hetzner Cloud API (hzwatch.py): сервер не running, трафик тарифа. В сеть не ходим."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hzwatch  # noqa: E402

TB = 10 ** 12
CFG = {"billing": {"hetzner_token": "t"}}


def srv(sid, name, status="running", out=0, incl=20 * TB):
    return {"id": sid, "name": name, "status": status, "outgoing_traffic": out, "included_traffic": incl}


class HzWatchTest(unittest.TestCase):
    def test_enabled_needs_token(self):
        self.assertTrue(hzwatch.enabled(CFG))
        self.assertFalse(hzwatch.enabled({}))
        self.assertFalse(hzwatch.enabled({**CFG, "hetzner_alerts": False}))

    def test_levels(self):
        self.assertEqual(hzwatch.traffic_levels({}), [80, 100])
        self.assertEqual(hzwatch.traffic_levels({"hetzner_traffic_pct": []}), [])
        self.assertEqual(hzwatch.traffic_levels({"hetzner_traffic_pct": [100, "90", "x", 0]}), [90, 100])
        self.assertEqual(hzwatch.traffic_levels({"hetzner_traffic_pct": 95}), [95])

    def test_fetch_uses_get(self):
        calls = []

        def get(path):
            calls.append(path)
            return {"servers": [srv(1, "a")]}
        self.assertEqual(len(hzwatch.fetch("t", get)), 1)
        self.assertTrue(calls[0].startswith("servers"))

    def test_status_needs_two_polls(self):
        servers = [srv(1, "main"), srv(2, "spare", status="off")]
        st, msgs = hzwatch.step(CFG, {}, servers)
        self.assertEqual(msgs, [])  # первый опрос: могла быть перезагрузка
        st, msgs = hzwatch.step(CFG, st, servers)
        self.assertEqual(len(msgs), 1)
        key, text, critical = msgs[0]
        self.assertEqual(key, "status:2")
        self.assertIn("spare", text)
        self.assertIn("off", text)
        self.assertTrue(critical)
        st, msgs = hzwatch.step(CFG, st, servers)
        self.assertEqual(msgs, [])  # не повторяем
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main"), srv(2, "spare")])
        self.assertEqual(len(msgs), 1)
        self.assertIn("✅", msgs[0][1])
        self.assertEqual(st["active"], {})

    def test_short_reboot_is_quiet(self):
        st, msgs = hzwatch.step(CFG, {}, [srv(1, "main", status="starting")])
        st, msgs2 = hzwatch.step(CFG, st, [srv(1, "main")])
        self.assertEqual(msgs + msgs2, [])
        self.assertEqual(st, {"active": {}, "pending": {}})

    def test_deleted_server_resolves_silently(self):
        st = {"active": {"status:2": "x"}, "pending": {}}
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main")])
        self.assertEqual(msgs, [])
        self.assertEqual(st["active"], {})

    def test_ignore(self):
        cfg = {**CFG, "hetzner_alerts_ignore": ["spare"]}
        st, _m = hzwatch.step(cfg, {}, [srv(2, "spare", status="off")])
        st, msgs = hzwatch.step(cfg, st, [srv(2, "spare", status="off")])
        self.assertEqual(msgs, [])

    def test_traffic_thresholds(self):
        st, msgs = hzwatch.step(CFG, {}, [srv(1, "main", out=10 * TB)])
        self.assertEqual(msgs, [])
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main", out=17 * TB)])
        self.assertEqual([m[0] for m in msgs], ["traffic:1:80"])
        self.assertIn("85%", msgs[0][1])
        self.assertFalse(msgs[0][2])
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main", out=18 * TB)])
        self.assertEqual(msgs, [])
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main", out=21 * TB)])
        self.assertEqual([m[0] for m in msgs], ["traffic:1:100"])
        self.assertIn("платный", msgs[0][1])
        st, msgs = hzwatch.step(CFG, st, [srv(1, "main", out=0)])  # новый месяц
        self.assertEqual(msgs, [])
        self.assertEqual(st["active"], {})

    def test_no_included_traffic(self):
        self.assertEqual(hzwatch.problems(CFG, [srv(1, "main", out=5 * TB, incl=0)]), {})


if __name__ == "__main__":
    unittest.main()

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


class HzExtraTest(unittest.TestCase):
    """Защита от удаления, старые снимки, действия в панели."""
    NOW = 1_800_000_000.0

    def iso(self, days_ago):
        import datetime as dt
        return dt.datetime.fromtimestamp(self.NOW - days_ago * 86400, dt.timezone.utc).isoformat()

    def test_fetch_extra_paths(self):
        calls = []

        def get(path):
            calls.append(path)
            return {"images": [], "actions": []}
        out = hzwatch.fetch_extra("t", {**CFG, "hetzner_alerts_ignore": ["spare"]}, [srv(1, "a"), srv(2, "spare")], get)
        self.assertEqual(calls, ["images?type=snapshot&per_page=50", "servers/1/actions?sort=id:desc&per_page=25"])
        self.assertEqual(out["actions"], {"1": []})
        calls.clear()
        hzwatch.fetch_extra("t", {**CFG, "hetzner_snapshot_days": 0, "hetzner_actions_alert": False}, [srv(1, "a")], get)
        self.assertEqual(calls, [])

    def test_protection_and_snapshots_once(self):
        s = dict(srv(1, "main"), protection={"delete": False, "rebuild": False})
        images = [{"id": 7, "description": "before-upgrade", "image_size": 2.5, "created": self.iso(45)},
                  {"id": 8, "description": "fresh", "image_size": 1, "created": self.iso(3)}]
        st, msgs = hzwatch.extra_step(CFG, {}, [s], {"images": images, "actions": {}}, self.NOW)
        keys = sorted(k for k, _t, _c in msgs)
        self.assertEqual(keys, ["protect:1", "snap:7"])
        self.assertIn("before-upgrade", dict((k, t) for k, t, _c in msgs)["snap:7"])
        self.assertTrue(all(not c for _k, _t, c in msgs))
        st, msgs = hzwatch.extra_step(CFG, st, [s], {"images": images, "actions": {}}, self.NOW)
        self.assertEqual(msgs, [])  # второй раз молчим
        s["protection"] = {"delete": True, "rebuild": True}
        st, msgs = hzwatch.extra_step(CFG, st, [s], {"images": [], "actions": {}}, self.NOW)
        self.assertEqual((msgs, st["notes"]), ([], {}))
        cfg = {**CFG, "hetzner_protection_alert": False}
        s["protection"] = {"delete": False}
        self.assertEqual(hzwatch.notes(cfg, [s], [], self.NOW), {})

    def test_actions_first_poll_silent_then_new(self):
        old = [{"id": 10, "command": "reboot", "status": "success", "started": self.iso(1)}]
        st, msgs = hzwatch.extra_step(CFG, {}, [srv(1, "main")], {"images": [], "actions": {"1": old}}, self.NOW)
        self.assertEqual((msgs, st["last_action"]), ([], 10))
        new = [{"id": 12, "command": "rebuild", "status": "error", "started": self.iso(0)},
               {"id": 11, "command": "poweroff", "status": "success", "started": self.iso(0)}] + old
        st, msgs = hzwatch.extra_step(CFG, st, [srv(1, "main")], {"images": [], "actions": {"1": new}}, self.NOW)
        self.assertEqual([k for k, _t, _c in msgs], ["action:11", "action:12"])
        self.assertEqual([c for _k, _t, c in msgs], [False, True])  # rebuild — критично
        self.assertIn("переустановка системы", msgs[1][1])
        self.assertIn("ошибкой", msgs[1][1])
        self.assertEqual(st["last_action"], 12)
        st, msgs = hzwatch.extra_step(CFG, st, [srv(1, "main")], {"images": [], "actions": {"1": new}}, self.NOW)
        self.assertEqual(msgs, [])

    def test_no_actions_yet_then_first_one_reported(self):
        st, msgs = hzwatch.extra_step(CFG, {}, [srv(1, "main")], {"images": [], "actions": {"1": []}}, self.NOW)
        self.assertEqual(st["last_action"], 0)
        a = [{"id": 5, "command": "reset_password", "status": "success", "started": self.iso(0)}]
        st, msgs = hzwatch.extra_step(CFG, st, [srv(1, "main")], {"images": [], "actions": {"1": a}}, self.NOW)
        self.assertEqual([(k, c) for k, _t, c in msgs], [("action:5", True)])

    def test_step_keeps_extra_state(self):
        st, _m = hzwatch.step(CFG, {"notes": {"snap:1": "x"}, "last_action": 3}, [srv(1, "main")])
        self.assertEqual((st["notes"], st["last_action"]), ({"snap:1": "x"}, 3))


if __name__ == "__main__":
    unittest.main()

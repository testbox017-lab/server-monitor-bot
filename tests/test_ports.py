"""Группы портов: из интернета, только Tailscale, служебные (security.py, агент v18, карточки)."""
import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import checks  # noqa: E402
import remote  # noqa: E402
import security  # noqa: E402

T0 = 1_800_000_000
SS = """udp UNCONN 0 0 127.0.0.53%lo:53 0.0.0.0:*
udp UNCONN 0 0 203.0.113.5%eth0:68 0.0.0.0:*
udp UNCONN 0 0 0.0.0.0:41641 0.0.0.0:*
udp UNCONN 0 0 [::1]:323 [::]:*
tcp LISTEN 0 5 100.101.102.103:8787 0.0.0.0:*
tcp LISTEN 0 5 0.0.0.0:22 0.0.0.0:*
tcp LISTEN 0 5 [::]:22 [::]:*
tcp LISTEN 0 5 100.101.102.103%tailscale0:8081 0.0.0.0:*
tcp LISTEN 0 5 [fd7a:115c:a1e0::1]%tailscale0:8081 [::]:*
tcp LISTEN 0 5 100.101.102.103%tailscale0:57882 0.0.0.0:*
tcp LISTEN 0 5 [fd7a:115c:a1e0::1]%tailscale0:35009 [::]:*
tcp LISTEN 0 5 *:9000 *:*
tcp LISTEN 0 5 100.101.102.103:9000 0.0.0.0:*
tcp LISTEN 0 5 100.101.102.103:40000 0.0.0.0:*
"""
ZONES = {"udp/68": "service", "udp/41641": "service", "tcp/57882": "service", "tcp/35009": "service",
         "tcp/8787": "tailscale", "tcp/8081": "tailscale", "tcp/40000": "tailscale",
         "tcp/22": "public", "tcp/9000": "public"}


def shared(path: Path) -> dict:
    res = {}
    for n in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(n, ast.FunctionDef) and n.name in ("port_zone", "port_zones"):
            res[n.name] = ast.dump(n)
        elif isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TAILNETS":
            res["TAILNETS"] = ast.dump(n)
    return res


class PortZonesTest(unittest.TestCase):
    def test_zones(self):
        self.assertEqual(security.port_zones(SS), ZONES)

    def test_most_exposed_wins_in_any_order(self):
        lines = SS.splitlines()
        self.assertEqual(security.port_zones("\n".join(reversed(lines))), ZONES)

    def test_agent_has_the_same_code(self):
        a = shared(ROOT / "deploy" / "monitor-agent")
        self.assertEqual(len(a), 3)
        self.assertEqual(a, shared(ROOT / "security.py"))

    def test_confirm_new_ports(self):
        self.assertEqual(security.confirm_new_ports(["udp/1", "udp/2"], []), ([], ["udp/1", "udp/2"]))
        self.assertEqual(security.confirm_new_ports(["udp/2", "udp/3"], ["udp/1", "udp/2"]), (["udp/2"], ["udp/3"]))
        self.assertEqual(security.confirm_new_ports([], ["udp/1"]), ([], []))

    def test_lines(self):
        self.assertEqual(checks.port_lines(ZONES), [
            "🚪 Порты из интернета: tcp/22, tcp/9000",
            "🔒 Только через Tailscale: tcp/8081, tcp/8787, tcp/40000",
            "⚙️ Служебные порты: tcp/35009, tcp/57882, udp/68, udp/41641"])
        self.assertEqual(checks.port_lines({"udp/68": "service"})[0], "🚪 Порты из интернета: нет")
        self.assertEqual(checks.port_lines(["udp/68", "tcp/22"]), ["🚪 Порты наружу: tcp/22, udp/68"])
        self.assertEqual(checks.port_lines(None), [])

    def events(self, ports, known):
        st = checks.AlertState()
        st.known_ports = list(known)
        cfg = {"ssh_alerts": False, "update_alerts": False}
        out = []
        for t in (T0, T0 + 60):  # новый порт подтверждается второй проверкой подряд
            out = security.events(cfg, st, t, False, False, ssh_text_fn=lambda s: "", ports_fn=lambda: ports,
                                  updates_fn=lambda: [])
        return [a.text for a in out], st.known_ports

    def test_alerts_by_zone(self):
        texts, known = self.events(ZONES, ["tcp/22", "tcp/8081", "tcp/40000"])
        self.assertEqual(texts, ["🔒 Новый порт, доступен только через Tailscale: tcp/8787",
                                 "🚪 Новый открытый наружу порт: tcp/9000"])
        self.assertEqual(known, sorted(ZONES))

    def test_remote_alerts_by_zone(self):
        cfg = {"remote_servers": [{"name": "ovh", "host": "203.0.113.9"}]}
        for zones, want in ((ZONES, 2), (None, 6)):  # агент старше v18: групп нет, пишем обо всех новых
            st = checks.AlertState()
            st.remote_ports["ovh"] = ["tcp/22", "tcp/8081", "tcp/40000"]
            data = {"ports": sorted(ZONES), "port_zones": zones}
            with mock.patch.dict(remote.LAST, {"ovh": {"ts": T0, "data": data, "new": True}}, clear=True):
                self.assertFalse(any("порт" in a.text for a in remote.events(cfg, st, T0, False, False)))
            with mock.patch.dict(remote.LAST, {"ovh": {"ts": T0 + 60, "data": data, "new": True}}, clear=True):
                out = remote.events(cfg, st, T0 + 60, False, False)  # вторая проверка подряд: порт подтверждён
            self.assertEqual(sum("порт" in a.text for a in out), want)
            self.assertEqual(st.remote_ports["ovh"], sorted(ZONES))


if __name__ == "__main__":
    unittest.main()

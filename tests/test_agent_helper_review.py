"""Агент v20 и помощник: исправления по ревью 2026-12-25 (длинный список пакетов, двойные строки, опечатка в списке папок)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bot import load_agent, load_helper


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.a = load_agent()

    def test_long_package_list_is_complete(self):
        names = [f"package-with-a-long-name-{i:03d}" for i in range(150)]
        listing = "Listing...\n" + "".join(
            f"{n}/resolute-updates,resolute-security 1.2.3-0ubuntu1.1 amd64 [upgradable from: 1.2.3-0ubuntu1]\n"
            for n in names)
        sim = ("The following upgrades have been deferred due to phasing:\n  " + names[0]
               + "\nThe following packages will be upgraded:\n  " + "\n  ".join(names[1:]) + "\n"
               + "".join(f"Inst {n} [1.2.3-0ubuntu1] (1.2.3-0ubuntu1.1 Ubuntu:26.04/resolute-updates [amd64])\n"
                         for n in names[1:]))

        def run(cmd, **kw):
            return NS(returncode=0, stdout=listing if cmd[0] == "apt" else sim, stderr="")
        with mock.patch.object(self.a.subprocess, "run", run):
            pkgs = json.loads(self.a.upgradable()["out"])
        self.assertEqual([p["name"] for p in pkgs], names)
        self.assertEqual(pkgs[0].get("held"), "phased")

    def test_other_output_is_still_cut(self):
        with mock.patch.object(self.a.subprocess, "run", return_value=NS(returncode=0, stdout="x" * 9000, stderr="")):
            self.assertEqual(len(self.a._run(["x"], 1)["out"]), 6000)

    def test_journals_are_read_up_to_reported_time(self):
        """Верхняя граница чтения — то самое время, с которого бот продолжит в следующий раз."""
        a, seen = self.a, []

        def run(cmd, **kw):
            seen.append(cmd)
            return NS(returncode=0, stdout="", stderr="")
        real_open = open

        def fake_open(path, *args, **kw):
            text = {"/proc/meminfo": "MemTotal: 100 kB\nMemAvailable: 50 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",
                    "/proc/uptime": "100.0 1.0\n", "/proc/net/dev": "a\nb\n"}.get(str(path))
            return mock.mock_open(read_data=text)() if text else real_open(path, *args, **kw)
        stubs = {n: mock.DEFAULT for n in ("cpu_percent", "disks", "ports", "access_audit", "ntp_synced", "fail2ban",
                                           "backups_status", "offsite", "uu_status", "svc_info", "failed_units",
                                           "apt_running")}
        with mock.patch.multiple(a, **stubs) as m, mock.patch("builtins.open", fake_open), \
                mock.patch.object(a, "containers", return_value={"app": {"state": "running"}}), \
                mock.patch.object(a.os, "getloadavg", return_value=(0, 0, 0), create=True), \
                mock.patch.object(a.subprocess, "run", run):
            m["ports"].return_value = None
            data = a.status([], since=1000, logs=["cron"])
        until = str(int(data["time"]))
        self.assertGreaterEqual(data["v"], 20)
        reads = [c for c in seen if "--since" in c]
        self.assertEqual(len(reads), 3)      # sshd, служба, контейнер
        for c in reads:
            self.assertEqual(c[c.index("--until") + 1].lstrip("@"), until, c)


class HelperTest(unittest.TestCase):
    def test_typo_does_not_hide_other_folders(self):
        h = load_helper()
        with tempfile.TemporaryDirectory() as d:
            watch = Path(d) / "watch"
            watch.write_text("/a 30\n/b 26h nopull\n/c 40\n", encoding="utf-8")
            with mock.patch.object(h, "WATCH_FILE", str(watch)):
                self.assertEqual(h.watch_entries(), [(str(Path("/a")), 30.0, True), (str(Path("/b")), 26.0, False),
                                                     (str(Path("/c")), 40.0, True)])


if __name__ == "__main__":
    unittest.main()

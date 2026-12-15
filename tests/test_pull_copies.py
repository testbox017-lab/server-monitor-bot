"""deploy/pull-copies: rsync подменяется копированием из временной папки, сеть не нужна."""

import contextlib
import gzip
import importlib.machinery
import importlib.util
import io
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load():
    loader = importlib.machinery.SourceFileLoader("pull_copies", str(ROOT / "deploy" / "pull-copies"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m


def make_tgz(path: Path, ok=True):
    if not ok:
        path.write_bytes(b"\x1f\x8b\x08\x00broken")
        return
    with tarfile.open(path, "w:gz") as tf:
        data = b'{"a": 1}'
        info = tarfile.TarInfo("data/subscriptions.json")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))


class PullCopiesTest(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name, "src")
        self.dest = Path(self.tmp.name, "dest")
        self.src.mkdir()
        self.calls = []

    def fake_rsync(self, cmd, **kw):
        self.calls.append(cmd)
        pattern = cmd[cmd.index("--include") + 1]
        import fnmatch
        for f in self.src.iterdir():
            if fnmatch.fnmatch(f.name, pattern):
                shutil.copy2(f, self.dest / f.name)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def run_main(self, *extra, now=None):
        out = io.StringIO()
        args = ["--host", "root@example", "--key", "/k", "--dest", str(self.dest),
                "--pattern", "weather-bot-*.tar.gz", *extra]
        with mock.patch.object(self.m.subprocess, "run", side_effect=self.fake_rsync), \
                contextlib.redirect_stdout(out):
            code = self.m.main(args, now=now)
        return code, out.getvalue()

    def test_pulls_checks_and_keeps(self):
        for d in ("13", "14", "15"):
            make_tgz(self.src / f"weather-bot-2026-12-{d}_0330.tar.gz")
        (self.src / "other.txt").write_text("x")
        code, out = self.run_main("--keep", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("OK новых/изменённых: 2, удалено старых: 1, всего копий: 2", out)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()),
                         ["weather-bot-2026-12-14_0330.tar.gz", "weather-bot-2026-12-15_0330.tar.gz"])
        cmd = self.calls[0]
        self.assertEqual(cmd[0], "rsync")
        self.assertIn("-i /k", cmd[cmd.index("-e") + 1])
        self.assertEqual(cmd[-2], "root@example:")

    def test_broken_copy_removed_and_fails(self):
        make_tgz(self.src / "weather-bot-2026-12-15_0330.tar.gz", ok=False)
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("битая", out)
        self.assertIn("копий нет", out)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_stale(self):
        make_tgz(self.src / "weather-bot-2026-12-15_0330.tar.gz")
        code, out = self.run_main(now=time.time() + 40 * 3600)
        self.assertEqual(code, 1)
        self.assertIn("старше 30 ч", out)

    def test_rsync_error_reported(self):
        def bad(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 255, "", "Permission denied")
        out = io.StringIO()
        with mock.patch.object(self.m.subprocess, "run", side_effect=bad), contextlib.redirect_stdout(out):
            code = self.m.main(["--host", "h", "--dest", str(self.dest), "--pattern", "x-*.gz"])
        self.assertEqual(code, 1)
        self.assertIn("rsync 255: Permission denied", out.getvalue())

    def test_checks(self):
        p = Path(self.tmp.name)
        db = p / "bot.db"
        con = sqlite3.connect(db)
        con.execute("create table subs (a)")
        con.commit()
        con.close()
        self.assertIsNone(self.m.check(str(db)))
        (p / "bad.db").write_bytes(b"not sqlite at all, just text" * 10)
        self.assertIsNotNone(self.m.check(str(p / "bad.db")))
        with gzip.open(p / "d.sql.gz", "wb") as f:
            f.write(b"-- dump")
        self.assertIsNone(self.m.check(str(p / "d.sql.gz")))
        (p / "e.bin").write_bytes(b"")
        self.assertEqual(self.m.check(str(p / "e.bin")), "пустой файл")

    def test_bad_pattern(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.m.main(["--host", "h", "--dest", str(self.dest), "--pattern", "../*"])


if __name__ == "__main__":
    unittest.main()

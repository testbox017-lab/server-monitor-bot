"""Файлы статуса чужих скриптов (statusfiles.py, помощник status-files). Настоящие файлы сервера не читаются:
список и файлы — во временной папке, путь списка подменяется."""

import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import i18n  # noqa: E402
import statusfiles as sf  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 20, 12, 0, tzinfo=UTC).timestamp()
OK = "15.12.2026 05:30 OK, 169 КБ, копия вне сервера OK"
OFFSITE_BAD = "15.12.2026 05:30 OK, 169 КБ, копия вне сервера НЕ УДАЛАСЬ"
RESTORE_BAD = "20.12.2026 06:30 НЕ УДАЛАСЬ: ошибка на шаге: pg_restore, см. /var/log/bankinfo-restore-check.log"


def item(text=OK, age_h=1.0, hours=26, label="BankInfo: копия", exists=True, path="/x/backup-status"):
    return {"path": path, "max_age_h": hours, "label": label, "exists": exists,
            "mtime": NOW - age_h * 3600 if exists else None, "text": text if exists else ""}


class StatusFilesLogicTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_ok_quiet(self):
        st, msgs = sf.step({}, [item()], NOW, UTC)
        self.assertEqual((st, msgs), ({}, []))

    def test_failure_once_then_recovery(self):
        st, msgs = sf.step({}, [item(OFFSITE_BAD)], NOW, UTC)
        self.assertEqual(len(msgs), 1)
        self.assertIn("НЕ УДАЛАСЬ", msgs[0])
        self.assertTrue(msgs[0].startswith("🗂 BankInfo: копия: ❌"))
        st, msgs = sf.step(st, [item(OFFSITE_BAD)], NOW + 3600, UTC)
        self.assertEqual(msgs, [])
        st, msgs = sf.step(st, [item(OK)], NOW + 7200, UTC)
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0].startswith("✅"))
        self.assertEqual(st, {})

    def test_new_failure_text_is_new_message(self):
        st, _ = sf.step({}, [item(RESTORE_BAD)], NOW, UTC)
        other = RESTORE_BAD.replace("20.12", "27.12")
        st, msgs = sf.step(st, [item(other)], NOW, UTC)
        self.assertEqual(len(msgs), 1)

    def test_stale(self):
        st, msgs = sf.step({}, [item(age_h=30)], NOW, UTC)
        self.assertEqual(len(msgs), 1)
        self.assertIn("30 ч", msgs[0])
        self.assertIn("stale", st["/x/backup-status"])

    def test_missing_file_silent(self):
        st, msgs = sf.step({}, [item(exists=False)], NOW, UTC)
        self.assertEqual((st, msgs), ({}, []))
        self.assertIn("файла ещё нет", sf.week_lines([item(exists=False)])[0])

    def test_unknown_keeps_state(self):
        prev = {"/x": {"stale": "t"}}
        self.assertEqual(sf.step(prev, None, NOW, UTC), (prev, []))

    def test_removed_from_watch_forgotten(self):
        st, msgs = sf.step({"/gone": {"stale": "t"}}, [item()], NOW, UTC)
        self.assertEqual((st, msgs), ({}, []))

    def test_parse_and_week(self):
        self.assertIsNone(sf.parse("unknown command"))
        self.assertIsNone(sf.parse('{"a": 1}'))
        self.assertEqual(len(sf.parse(json.dumps([item(), {"x": 1}]))), 1)
        lines = sf.week_lines([item(), item(RESTORE_BAD, label="BankInfo: восстановление")])
        self.assertFalse(lines[0].startswith("❌"))
        self.assertTrue(lines[1].startswith("❌ BankInfo: восстановление"))

    def test_html_escaped(self):
        _, msgs = sf.step({}, [item("ERROR <b>", label="a<b>")], NOW, UTC)
        self.assertIn("&lt;b&gt;", msgs[0])
        self.assertIn("a&lt;b&gt;", msgs[0])


class HelperStatusFilesTest(unittest.TestCase):
    def setUp(self):
        loader = importlib.machinery.SourceFileLoader("monitor_bot_action_sf", str(ROOT / "deploy" / "monitor-bot-action"))
        self.h = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(self.h)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def test_reads_first_line_and_skips_bad_lines(self):
        (self.d / "backup-status").write_text(OK + "\nвторая строка\n", encoding="utf-8")
        (self.d / "dir").mkdir()
        watch = self.d / "status-watch"
        watch.write_text(
            f"# комментарий\n{self.d}/backup-status 26 BankInfo: копия\n"
            f"{self.d}/missing 192\nrelative/path 5\n{self.d}/../etc 5\n{self.d}/dir 5\n{self.d}/x abc\n",
            encoding="utf-8")
        with mock.patch.object(self.h, "STATUS_WATCH", str(watch)):
            res = self.h.status_files()
        self.assertEqual([r["path"] for r in res], [f"{self.d}/backup-status", f"{self.d}/missing", f"{self.d}/dir"])
        self.assertEqual(res[0]["text"], OK)
        self.assertEqual(res[0]["label"], "BankInfo: копия")
        self.assertEqual(res[0]["max_age_h"], 26.0)
        self.assertTrue(res[0]["exists"])
        self.assertFalse(res[1]["exists"])
        self.assertFalse(res[2]["exists"])  # папка — не файл

    def test_symlink_not_followed(self):
        (self.d / "real").write_text("secret\n", encoding="utf-8")
        os.symlink(self.d / "real", self.d / "link")
        watch = self.d / "status-watch"
        watch.write_text(f"{self.d}/link 26\n", encoding="utf-8")
        with mock.patch.object(self.h, "STATUS_WATCH", str(watch)):
            res = self.h.status_files()
        self.assertFalse(res[0]["exists"])

    def test_no_watch_file(self):
        with mock.patch.object(self.h, "STATUS_WATCH", str(self.d / "nope")):
            self.assertEqual(self.h.status_files(), [])


if __name__ == "__main__":
    unittest.main()

"""Проверки логики без Telegram: python -m unittest discover tests"""
import collections
import datetime as dt
import asyncio
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp())
CONF = TMP / "config.yaml"
CONF.write_text('token: "123456:' + "A" * 35 + '"\nallowed_chats: [42]\nservices: [ssh]\n'
                f"data_dir: '{TMP}'\n", encoding="utf-8")

import checks  # noqa: E402
import history  # noqa: E402
import backups  # noqa: E402
import network  # noqa: E402
import probes  # noqa: E402
import updater  # noqa: E402
import smart  # noqa: E402
from settings import Settings  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402
import billing as _billing  # noqa: E402


def _no_network():
    raise OSError("в тестах сети нет")


_billing.RATES_FETCH = _no_network  # курсы ЕЦБ для итога «💰 Оплаты»: тесты в сеть не ходят

T0 = 1_800_000_000
backups.OFFSITE_STATUS = TMP / "no-offsite-status.json"  # тесты не читают настоящий файл сервера
# На сервере помощник установлен, и docker пошёл бы через sudo. Тесты не должны зависеть от этого.
checks.HELPER = str(TMP / "no-helper")
# Упавшие службы и NTP настоящего сервера (тесты идут и на нём) не должны попадать в проверки
REAL_FAILED_UNITS, REAL_TIME_SYNCED = checks.failed_units, checks.time_synced
checks.failed_units = lambda: None
checks.time_synced = lambda: None
import access  # noqa: E402
# Доступ и порты Docker настоящего сервера тоже не читаем
REAL_LOCAL_SNAPSHOT, REAL_LOCAL_EXPOSED = access.local_snapshot, access.local_exposed
access.local_snapshot = lambda helper=None: None
access.local_exposed = lambda: None
import actions  # noqa: E402
import pkgupdates  # noqa: E402
# На сервере есть настоящие /run/monitor-bot-apt.json и замок установки: тесты их читать не должны
pkgupdates.RESULT_FILE = TMP / "no-apt-result.json"
pkgupdates.LOCK_FILE = TMP / "no-apt-lock"
pkgupdates.REBOOT_FILE = TMP / "no-reboot-required"
pkgupdates._CACHE.update(t=float("inf"), pkgs=[])  # карточка статуса в тестах не вызывает настоящий apt
backups.HELPER = actions.HELPER = checks.HELPER  # и бэкапы, и действия: на сервере sudo к настоящему помощнику работает


def fake_sample(cpu, ram, disk, rx, tx):
    return {"cpu": cpu, "ram": NS(percent=ram), "disks": {"/": NS(percent=disk)},
            "net": NS(bytes_recv=rx, bytes_sent=tx), "load": (0.5, 0.4, 0.3)}


def filled_history(path, days=7, step=600):
    h = history.History(path)
    n = days * 86400 // step
    for i in range(n):
        ts = T0 - (n - i) * step
        rx = (i % 500) * 10_000_000  # счётчик иногда «сбрасывается»
        h.record(fake_sample(20 + (i % 10) * 5, 40 + (i % 7), 50 + i * 20 / n, rx, rx // 2), ts)
    return h


def results(**kw):
    base = {"cpu": None, "ram": None, "svc:ssh": None, "reboot_required": None}
    base.update(kw)
    return base


class SettingsTest(unittest.TestCase):
    def test_set_toggle_reset(self):
        s = Settings(CONF)
        s.reset()
        self.assertEqual(s.cfg["thresholds"]["cpu"], 90)
        s.set("thresholds.cpu", 80)
        self.assertTrue(s.toggle_item("containers", "weather-bot"))
        s2 = Settings(CONF)
        self.assertEqual(s2.cfg["thresholds"]["cpu"], 80)
        self.assertEqual(s2.cfg["thresholds"]["ram"], 90)
        self.assertEqual(s2.cfg["containers"], ["weather-bot"])
        self.assertTrue((TMP / "settings.json.bak").exists())
        self.assertFalse(s2.toggle_item("services", "ssh"))
        self.assertEqual(s2.cfg["services"], [])
        with self.assertRaises(KeyError):
            s2.set("token", "x")
        s2.reset()
        self.assertEqual(s2.cfg["services"], ["ssh"])


class Review1202SettingsTest(unittest.TestCase):
    """Ревью 02.12: повреждённый settings.json, настройки не пустеют при изменении, «Принял» не теряется."""

    def setUp(self):
        self.s = Settings(CONF)
        self.s.reset()
        self.addCleanup(self.s.reset)

    def test_corrupt_settings_restored_from_bak(self):
        self.s.set("thresholds.cpu", 70)
        self.s.set("thresholds.cpu", 75)          # в .bak — 70
        (TMP / "settings.json").write_text("{broken", encoding="utf-8")
        s2 = Settings(CONF)
        self.assertEqual(s2.load_error, "JSONDecodeError")
        self.assertTrue(s2.load_restored)
        self.assertEqual(s2.cfg["thresholds"]["cpu"], 70)
        self.assertEqual((TMP / "settings.json.bad").read_text(encoding="utf-8"), "{broken")
        self.assertEqual(json.loads((TMP / "settings.json").read_text(encoding="utf-8"))["thresholds"]["cpu"], 70)
        (TMP / "settings.json").write_text("[1]", encoding="utf-8")
        (TMP / "settings.json.bak").write_text("nope", encoding="utf-8")
        s3 = Settings(CONF)
        self.assertEqual(s3.load_error, "ValueError")
        self.assertFalse(s3.load_restored)
        self.assertEqual(s3.cfg["thresholds"]["cpu"], 90)
        self.assertEqual(Settings(CONF).load_error, "")

    def test_merge_never_empties_cfg(self):
        seen = []
        real_update = dict.update

        class Watched(dict):
            def update(self_, *a, **k):
                seen.append(len(self_))
                real_update(self_, *a, **k)
        cfg = Watched(self.s.cfg)
        self.s.cfg = cfg
        self.s.set("thresholds.cpu", 80)
        self.assertTrue(seen and min(seen) > 0)    # в момент обновления словарь не пустой
        self.assertEqual(cfg["thresholds"]["cpu"], 80)

    def test_ack_during_check_survives(self):
        st = checks.AlertState()
        st.active = ["cpu", "ram"]
        st.acked = ["ram", "gone"]
        acked = st.acked
        with mock.patch.object(checks, "oom_kills", return_value=0):
            checks.step({}, st, time.time(), {"cpu": "high", "ram": "high"})
        self.assertIs(st.acked, acked)             # тот же список: параллельное «Принял» в него и попадёт
        self.assertEqual(st.acked, ["ram"])


class HostNameTest(unittest.TestCase):
    def test_server_name_from_config(self):
        with mock.patch.object(checks.platform, "node", return_value="ubuntu-1gb-hel1-1"):
            self.assertEqual(checks.host_name({}), "ubuntu-1gb-hel1-1")
            self.assertEqual(checks.host_name({"server_name": None}), "ubuntu-1gb-hel1-1")
            self.assertEqual(checks.host_name({"server_name": "  "}), "ubuntu-1gb-hel1-1")
            self.assertEqual(checks.host_name({"server_name": " prod-1 "}), "prod-1")

    def test_valid_server_name(self):
        self.assertTrue(checks.valid_server_name("ubuntu-cx23"))
        self.assertTrue(checks.valid_server_name("Прод (Hetzner) 1.2_a"))
        for bad in ("", "<b>x</b>", "a&b", "$x$", "a\nb", "x" * 65):
            self.assertFalse(checks.valid_server_name(bad), bad)


class StepTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"thresholds": {"duration_sec": 300}, "remind_min": 60, "tz": "Europe/Kyiv"}
        self.st = checks.AlertState.load(TMP / f"state_{self._testMethodName}.json")
        self.p = mock.patch.object(checks, "oom_kills", return_value=None)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def run_step(self, now, **kw):
        return checks.step(self.cfg, self.st, now, results(**kw))

    def test_duration_reminder_recovery(self):
        t = 1_800_000_000
        self.assertEqual(self.run_step(t, cpu="CPU 95%"), [])
        a = self.run_step(t + 301, cpu="CPU 95%")
        self.assertEqual([x.kind for x in a], ["alert"])
        self.assertEqual(self.run_step(t + 600, cpu="CPU 95%"), [])
        a = self.run_step(t + 301 + 3600, cpu="CPU 95%")
        self.assertEqual([x.kind for x in a], ["remind"])
        a = self.run_step(t + 4000)
        self.assertEqual([x.kind for x in a], ["recovered"])
        self.assertEqual(self.st.active, [])

    def test_agent_alert_absorbed_by_server_down(self):
        """Агент молчал, потом сервер пропал целиком: «🚨 недоступен», но без «✅ Восстановлено: ovh · агент»."""
        t = 1_800_000_000
        a = self.run_step(t, **{"ovh|agent": "агент не отвечает", "ovh|down": None})
        self.assertEqual([(x.kind, x.key) for x in a], [("alert", "ovh|agent")])
        a = self.run_step(t + 60, **{"ovh|down": "сервер недоступен"})
        self.assertEqual([(x.kind, x.key) for x in a], [("alert", "ovh|down")])
        self.assertEqual(self.st.active, ["ovh|down"])
        a = self.run_step(t + 120, **{"ovh|down": None, "ovh|agent": None})
        self.assertEqual([(x.kind, x.key) for x in a], [("recovered", "ovh|down")])

    def test_state_persists(self):
        t = 1_800_000_000
        self.run_step(t, **{"svc:ssh": "down"})
        st2 = checks.AlertState.load(self.st.path)
        self.assertEqual(st2.active, ["svc:ssh"])
        self.st = st2
        self.assertEqual(self.run_step(t + 60, **{"svc:ssh": "down"}), [])  # без повтора после перезапуска
        self.assertEqual([x.kind for x in self.run_step(t + 120)], ["recovered"])

    def test_quiet_hours(self):
        self.cfg["quiet_hours"] = {"start": "23:00", "end": "08:00"}
        night = 1_800_000_000 - (1_800_000_000 % 86400) + 1 * 3600  # 01:00 UTC = 03:00 Киев
        self.assertTrue(checks.in_quiet_hours(self.cfg, night))
        self.run_step(night, cpu="hi")
        a = self.run_step(night + 400, cpu="hi", **{"svc:ssh": "down"})
        self.assertEqual([x.key for x in a], ["svc:ssh"])  # критичный проходит, CPU ждёт утра
        morning = night + 6 * 3600  # 09:00 Киев
        self.assertFalse(checks.in_quiet_hours(self.cfg, morning))
        a = self.run_step(morning, cpu="hi", **{"svc:ssh": "down"})
        self.assertEqual([(x.key, x.kind) for x in a], [("cpu", "alert"), ("svc:ssh", "remind")])

    def test_mute(self):
        t = 1_800_000_000
        self.st.mute_until = t + 3600
        self.assertEqual(self.run_step(t, **{"svc:ssh": "down"}), [])
        a = self.run_step(t + 3700, **{"svc:ssh": "down"})
        self.assertEqual([x.kind for x in a], ["alert"])

    def test_removed_key_forgotten(self):
        t = 1_800_000_000
        self.run_step(t, **{"svc:ssh": "down"})
        checks.step(self.cfg, self.st, t + 60, {"cpu": None})
        self.assertEqual(self.st.active, [])

    def test_oom_event(self):
        self.p.stop()
        with mock.patch.object(checks, "oom_kills", side_effect=[3, 3, 5]):
            t = 1_800_000_000
            self.assertEqual(self.run_step(t), [])
            self.assertEqual(self.run_step(t + 60), [])
            self.assertEqual([x.kind for x in self.run_step(t + 120)], ["event"])
        self.p.start()

    def test_next_morning(self):
        cfg = {"tz": "Europe/Kyiv"}
        t = checks.next_morning(cfg, 1_800_000_000)
        self.assertEqual(checks.fmt_local(cfg, t), "08:00")
        self.assertLess(t - 1_800_000_000, 86400)


class ServiceSettleTest(unittest.TestCase):
    def state(self, seq, settle=True):
        calls = iter(seq)
        with mock.patch.object(checks, "_service_state_once", side_effect=lambda n: next(calls)), \
             mock.patch.object(checks.time, "sleep") as sleep:
            return checks.service_state("hetzner-bot", settle=settle), sleep.call_count

    def test_restart_in_progress_is_not_a_failure(self):
        self.assertEqual(self.state(["deactivating", "activating", "running"]), ("running", 2))
        self.assertEqual(self.state(["running"]), ("running", 0))
        self.assertEqual(self.state(["failed"]), ("failed", 0))           # настоящее падение — сразу

    def test_stuck_in_activating_still_reported(self):
        st, sleeps = self.state(["activating"] * 10)
        self.assertEqual((st, sleeps), ("activating", checks.SETTLE_TRIES))

    def test_no_settle_for_display(self):
        self.assertEqual(self.state(["deactivating"], settle=False), ("deactivating", 0))


class ServiceEventsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"log_services": ["hetzner-bot"], "log_alert_min": 15, "log_check_min": 1}
        self.st = checks.AlertState()

    def ev(self, now, inv="a", restarts=0, up=5000.0, logs="", recovered=(), muted=False, quiet=False):
        info = {"hetzner-bot": {"inv": inv, "restarts": restarts, "up": up}}
        return checks.service_events(self.cfg, self.st, now, set(recovered), muted, quiet, info,
                                     lambda n, since: logs)

    def test_crash_is_loud_manual_restart_is_journal(self):
        self.assertEqual(self.ev(T0), [])                          # первый раз только запоминаем
        a = self.ev(T0 + 60, inv="b", restarts=1)                  # systemd поднял после падения
        self.assertEqual(len(a), 1)
        self.assertTrue(a[0].text.startswith("🔁 Служба hetzner-bot упала"))
        self.assertEqual((a[0].key, a[0].send), ("slog:hetzner-bot", "loud"))
        self.assertEqual(self.ev(T0 + 120, inv="b", restarts=1), [])
        a = self.ev(T0 + 180, inv="c", restarts=0)                 # systemctl restart сбрасывает NRestarts
        self.assertEqual(len(a), 1)
        self.assertTrue(a[0].text.startswith("🚀 Служба hetzner-bot перезапущена"))
        self.assertEqual((a[0].key, a[0].send), ("deploy:hetzner-bot", "journal"))
        import incidents
        self.assertEqual(incidents.event_kind(a[0].text), "деплои")

    def test_boot_and_recovered_are_not_reported(self):
        self.ev(T0)
        self.assertEqual(self.ev(T0 + 60, inv="b", restarts=0, up=20.0), [])   # поднялась вместе с сервером
        self.assertEqual(self.ev(T0 + 120, inv="c", restarts=1, recovered={"svc:hetzner-bot"}), [])
        self.assertEqual(self.ev(T0 + 180, inv="", restarts=1), [])            # остановлена: не трогаем
        self.assertEqual(self.st.svc_inv["hetzner-bot"], "c")

    def test_errors_in_journal(self):
        self.ev(T0)
        tb = "Traceback (most recent call last):\nAttributeError: 'Server' object has no attribute 'datacenter'"
        a = self.ev(T0 + 60, logs=tb)
        self.assertEqual(len(a), 1)
        self.assertTrue(a[0].text.startswith("⚠️ Ошибки в логах hetzner-bot"))
        self.assertEqual(a[0].key, "slog:hetzner-bot")
        self.assertIn("svc:hetzner-bot", self.st.log_checked)          # не путается с контейнером того же имени
        self.assertNotIn("hetzner-bot", self.st.log_checked)
        self.assertEqual(self.ev(T0 + 120, logs=tb), [])               # не чаще log_alert_min
        net = "ERROR:aiogram:Failed to fetch updates - TelegramNetworkError: ClientConnectorError"
        self.st.log_alert_at.clear()
        a = self.ev(T0 + 200, logs=net)
        self.assertTrue(a[0].text.startswith("🌐 Сетевые ошибки в логах hetzner-bot"))
        self.assertEqual(a[0].send, "quiet")
        self.cfg["log_alerts"] = False
        self.st.log_alert_at.clear()
        self.assertEqual(self.ev(T0 + 400, logs=tb), [])

    def test_nothing_configured(self):
        self.assertEqual(checks.service_events({}, self.st, T0, set(), False, False), [])
        self.assertEqual(checks.log_services({"log_services": ["ok-name", "-bad", 5, "getty@tty1"]}),
                         ["ok-name", "getty@tty1"])

    def test_service_info_and_logs_commands(self):
        out = "InvocationID=abc\nNRestarts=2\nActiveEnterTimestampMonotonic=7000000\n"
        run = mock.Mock(return_value=NS(returncode=0, stdout=out, stderr=""))
        with mock.patch.object(checks, "IS_WINDOWS", False), \
             mock.patch.object(checks.shutil, "which", return_value="/usr/bin/x"), \
             mock.patch.object(checks.subprocess, "run", run):
            self.assertEqual(checks.service_info(["hetzner-bot"]),
                             {"hetzner-bot": {"inv": "abc", "restarts": 2, "up": 7.0}})
            run.return_value = NS(returncode=0, stdout="line\n", stderr="")
            self.assertEqual(checks.service_logs("hetzner-bot", since=T0), "line\n")
            args = run.call_args[0][0]
            self.assertEqual(args[:3], ["journalctl", "-u", "hetzner-bot"])
            self.assertIn(f"@{T0}", args)
            self.assertIsNone(checks.service_logs("--all"))
            self.assertIn("line", checks.logs_text("hetzner-bot", service=True))


class DockerEventsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"containers": ["weather-bot"], "log_alert_min": 15, "log_check_min": 1}
        self.st = checks.AlertState()

    def ev(self, now, started="t1", restarts=0, logs="", recovered=(), quiet=False):
        info = {"weather-bot": {"restarts": restarts, "started": started, "health": ""}}
        return checks.docker_events(self.cfg, self.st, now, set(recovered), False, quiet, info,
                                    lambda n, since: logs)

    def test_restart_detected_once(self):
        t = 1_800_000_000
        self.assertEqual(self.ev(t), [])                       # первый раз только запоминаем
        self.assertEqual(self.ev(t + 60), [])
        a = self.ev(t + 120, started="t2", restarts=1)
        self.assertEqual(len(a), 1)
        self.assertIn("перезапустился", a[0].text)
        self.assertIn("автоперезапуск", a[0].text)
        self.assertEqual(a[0].key, "log:weather-bot")
        self.assertEqual(self.ev(t + 180, started="t2", restarts=1), [])

    def test_restart_not_duplicated_after_recovery(self):
        t = 1_800_000_000
        self.ev(t)
        self.assertEqual(self.ev(t + 60, started="t2", recovered={"ctr:weather-bot"}), [])

    def test_log_errors_rate_limited(self):
        t = 1_800_000_000
        self.assertEqual(self.ev(t, logs="Traceback boom"), [])  # первый запуск: старое не шлём
        a = self.ev(t + 60, logs="ok\nTraceback (most recent call last)\nValueError: x\nERROR db")
        self.assertEqual(len(a), 1)
        self.assertIn("2 строк", a[0].text)
        self.assertEqual(self.ev(t + 120, logs="ERROR again"), [])  # 15 мин не прошло
        self.assertEqual(len(self.ev(t + 60 + 901, logs="ERROR again")), 1)
        self.assertEqual(self.ev(t + 3000, logs="all good"), [])

    def test_log_alerts_off_and_quiet(self):
        t = 1_800_000_000
        self.ev(t)
        self.assertEqual(self.ev(t + 60, logs="ERROR", quiet=True), [])
        self.cfg["log_alerts"] = False
        self.assertEqual(self.ev(t + 2000, logs="ERROR"), [])

    def test_auto_containers(self):
        cfg = {"containers": ["a"], "containers_auto": True}
        st = checks.AlertState(seen_containers=["a", "b"])
        self.assertEqual(checks.watched_containers(cfg, st), ["a", "b"])
        cfg["containers_auto"] = False
        self.assertEqual(checks.watched_containers(cfg, st), ["a"])
        with mock.patch.object(checks, "container_states", return_value={"c": "running", "d": "exited"}):
            checks.update_seen_containers(st)
        self.assertEqual(st.seen_containers, ["a", "b", "c"])

    def test_removed_auto_container_is_not_down(self):
        # контейнер удалили (docker compose down / переезд на другой сервер) — это не авария
        cfg = {"containers": ["fixed"], "containers_auto": True, "thresholds": {}}
        st = checks.AlertState(seen_containers=["fixed", "app", "gone"])
        with mock.patch.object(checks, "container_states", return_value={"app": "exited"}):
            checks.update_seen_containers(st, cfg, T0)
            self.assertEqual(checks.watched_containers(cfg, st), ["fixed", "app"])  # остановленный — следим
            with mock.patch.object(checks, "container_info", return_value={}):
                res = checks.evaluate(cfg, st)
        self.assertNotIn("ctr:gone", res)
        self.assertIn("exited", res["ctr:app"])
        self.assertIn("not found", res["ctr:fixed"])  # из списка containers — всегда ждём
        with mock.patch.object(checks, "container_states", return_value={"app": "running", "gone": "running"}):
            checks.update_seen_containers(st, cfg, T0 + 60)  # пересоздали — слежка вернулась
        self.assertEqual(checks.watched_containers(cfg, st), ["fixed", "app", "gone"])

    def test_container_info_parse(self):
        out = mock.Mock(stdout="/weather-bot\t2\t2026-11-15T07:00:00Z\thealthy\n/x\tbad\t\t\n")
        with mock.patch.object(checks, "docker", return_value=out):
            info = checks.container_info(["weather-bot", "x"])
        self.assertEqual(info["weather-bot"], {"restarts": 2, "started": "2026-11-15T07:00:00Z", "health": "healthy",
                                               "reason": ""})
        self.assertEqual(info["x"]["restarts"], 0)
        log = json.dumps([{"ExitCode": 0, "Output": "ok\n"}, {"ExitCode": 1, "Output": "метка не обновлялась 400 с: бот завис\n"}])
        out = mock.Mock(stdout=f"/w\t0\t2026-11-15T07:00:00Z\tunhealthy\t{log}\n")
        with mock.patch.object(checks, "docker", return_value=out):
            self.assertEqual(checks.container_info(["w"])["w"]["reason"], "метка не обновлялась 400 с: бот завис")

    def test_unhealthy_is_problem(self):
        cfg = {"containers": ["w"], "thresholds": {}}
        with mock.patch.object(checks, "container_states", return_value={"w": "running"}), \
             mock.patch.object(checks, "container_info", return_value={"w": {"health": "unhealthy"}}):
            res = checks.evaluate(cfg)
        self.assertIn("завис или не в порядке", res["ctr:w"])
        with mock.patch.object(checks, "container_states", return_value={"w": "running"}), \
             mock.patch.object(checks, "container_info", return_value={"w": {"health": "unhealthy", "reason": "бот завис"}}):
            self.assertTrue(checks.evaluate(cfg)["ctr:w"].endswith(": бот завис"))


class HistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = filled_history(TMP / "hist_test.db")

    def test_peaks_and_traffic(self):
        p = self.h.peaks(86400, T0)
        self.assertEqual(p["cpu"][0], 65)
        self.assertEqual(p["ram"][0], 46)
        self.assertGreater(p["rx"], 0)
        self.assertLess(p["disk_from"], p["disk_to"])

    def test_forecast(self):
        days = self.h.disk_forecast(T0)
        # 20% за 7 дней ≈ 2.86%/сут, осталось ~30% → ~10.5 дней
        self.assertAlmostEqual(days, 10.5, delta=1.0)

    def test_forecast_flat_and_short(self):
        h = history.History(TMP / "flat.db")
        for i in range(100):
            h.record(fake_sample(10, 10, 40.0, i, i), T0 - (100 - i) * 600)
        self.assertIsNone(h.disk_forecast(T0))
        h2 = history.History(TMP / "short.db")
        for i in range(5):
            h2.record(fake_sample(10, 10, 40 + i, i, i), T0 - (5 - i) * 60)
        self.assertIsNone(h2.disk_forecast(T0))

    def test_retention(self):
        h = history.History(TMP / "ret.db")
        h.record(fake_sample(1, 1, 1, 1, 1), T0 - 40 * 86400)
        h._last_cleanup = 0
        h.record(fake_sample(1, 1, 1, 1, 1), T0)
        self.assertEqual(len(h.rows(0, T0 + 1)), 1)

    def test_chart_png(self):
        for period in history.PERIODS:
            png = history.chart_png(self.h, period, ZoneInfo("Europe/Kyiv"), "srv", T0)
            self.assertTrue(png.startswith(b"\x89PNG"), period)
        (TMP / "chart_7d.png").write_bytes(history.chart_png(self.h, "7d", ZoneInfo("Europe/Kyiv"), "srv", T0))
        self.assertIsNone(history.chart_png(history.History(TMP / "empty.db"), "1h", ZoneInfo("UTC"), "srv", T0))

    def test_caption(self):
        c = history.chart_caption(self.h, "7d", T0)
        self.assertIn("Пик CPU 65%", c)
        self.assertIn("диск заполнится", c)

    def test_bucket(self):
        rows = self.h.rows(0, T0)
        self.assertEqual(len(history._bucket(rows, 100)), 100)

    def test_summary_with_history(self):
        st = checks.AlertState(log=[[T0 - 100, "restart:w"], [T0 - 50, "cpu"]])
        with mock.patch.object(checks, "status_text", return_value="STATUS"):
            t = checks.summary_text({"tz": "Europe/Kyiv"}, st, T0, self.h)
        self.assertIn("Пик CPU: 65%", t)
        self.assertIn("Перезапусков контейнеров: 1", t)
        self.assertIn("диск заполнится", t)


import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402
import subprocess  # noqa: E402

import actions  # noqa: E402
import pkgupdates  # noqa: E402


def load_helper():
    path = str(ROOT / "deploy" / "monitor-bot-action")
    loader = importlib.machinery.SourceFileLoader("monitor_bot_action", path)
    spec = importlib.util.spec_from_loader("monitor_bot_action", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class HelperScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()
        allow = TMP / "allowed-services"
        allow.write_text("# comment\ndocker\ncron\n")
        cls.h.ALLOWED_FILE = str(allow)

    def code(self, *argv):
        with mock.patch("builtins.print"), self.assertRaises(SystemExit) as e:
            self.h.main(list(argv))
        return e.exception.code

    def test_restart_service_allowlist(self):
        with mock.patch.object(self.h, "run") as run:
            self.assertEqual(self.code("restart-service", "ssh"), 2)
            self.assertEqual(self.code("restart-service", "docker;rm -rf /"), 2)
            run.assert_not_called()
            run.return_value = mock.Mock(returncode=0, stdout="active", stderr="")
            with mock.patch("builtins.print"):
                self.h.main(["restart-service", "cron"])
            self.assertEqual(run.call_args_list[0].args[0], ["systemctl", "restart", "cron"])

    def test_kill_rules(self):
        self.assertEqual(self.code("kill", "1"), 2)
        self.assertEqual(self.code("kill", "-1"), 2)
        self.assertEqual(self.code("kill", "abc"), 2)
        self.assertEqual(self.code("kill", "2"), 2)
        with mock.patch.object(self.h, "proc_name", return_value="sshd"), \
             mock.patch("builtins.open", mock.mock_open(read_data=b"/usr/sbin/sshd")):
            self.assertEqual(self.code("kill", "12345"), 2)
        child = subprocess.Popen(["sleep", "30"])
        real_open = open
        for _i in range(200):   # под нагрузкой Popen возвращается раньше, чем у процесса появится командная строка
            if Path(f"/proc/{child.pid}/cmdline").read_bytes():
                break
            time.sleep(0.01)

        def plain_cgroup(path, *a, **kw):
            # тесты идут и внутри службы monitor-bot-update-* (обновление из бота): дочерний sleep попал бы в её
            # cgroup, и помощник правильно отказался бы его останавливать. Здесь проверяем обычный процесс.
            if str(path).endswith("/cgroup"):
                return mock.mock_open(read_data="0::/user.slice/session-1.scope\n")()
            return real_open(path, *a, **kw)
        try:
            with mock.patch("builtins.print"), mock.patch("builtins.open", plain_cgroup):
                self.h.main(["kill", str(child.pid)])
            self.assertEqual(child.wait(5), -15)
        finally:
            child.kill()

    def test_backup_status_and_fetch(self):
        h = self.h
        root = Path(tempfile.mkdtemp())
        wb = root / "weather-bot"
        wb.mkdir()
        for name, size, age in (("weather-bot-1.tar.gz", 500, 7200), ("weather-bot-2.tar.gz", 8000, 60),
                                ("latest.tar.gz", 8000, 30)):
            f = wb / name
            f.write_bytes(b"x" * size)
            os.utime(f, (time.time() - age, time.time() - age))
        (wb / "link.tar.gz").symlink_to(wb / "latest.tar.gz")
        watch = root / "backup-watch"
        watch.write_text(f"# c\n{wb} 26\nrelative/path 5\n{root / 'missing'}\n")
        h.WATCH_FILE = str(watch)
        h.OUTBOX = str(root / "outbox")
        out = []
        with mock.patch("builtins.print", side_effect=out.append):
            h.main(["backup-status"])
        data = json.loads(out[0])
        self.assertEqual(len(data), 2)                       # относительный путь отброшен
        self.assertEqual(data[0]["newest"][0], "weather-bot-2.tar.gz")  # latest и ссылки не считаются
        self.assertEqual(data[0]["previous"][0], "weather-bot-1.tar.gz")
        self.assertEqual(data[0]["count"], 2)
        self.assertFalse(data[1]["exists"])
        with mock.patch.object(h.os, "chown"), mock.patch("builtins.print", side_effect=out.append):
            h.main(["backup-fetch", "0"])
            h.main(["backup-fetch", "0"])                    # повтор: старый файл заменяется
        got = json.loads(out[-1])
        self.assertEqual(Path(got["file"]).read_bytes(), b"x" * 8000)
        self.assertEqual(os.listdir(root / "outbox"), ["weather-bot-2.tar.gz"])
        self.assertEqual(self.code("backup-fetch", "5"), 2)
        self.assertEqual(self.code("backup-fetch", "../x"), 2)
        self.assertEqual(self.code("backup-fetch", "1"), 1)  # папки нет
        bad = root / "outbox2"
        bad.symlink_to(root)
        h.OUTBOX = str(bad)
        self.assertEqual(self.code("backup-fetch", "0"), 1)  # подложенная ссылка вместо папки

    def make_tree(self, root, version, extra=None):
        root.mkdir(parents=True)
        (root / "bot.py").write_text(f"V = {version!r}\n")
        (root / "requirements.txt").write_text("psutil\n")
        (root / "tests").mkdir()
        (root / "tests" / "test_x.py").write_text("")
        (root / "deploy").mkdir()
        (root / "deploy" / "monitor-bot-action").write_text(f"# helper {version}\n")
        for k, v in (extra or {}).items():
            (root / k).write_text(v)
        return root

    def update_env(self):
        h = self.h
        base = Path(tempfile.mkdtemp())
        app = self.make_tree(base / "monitor_bot", "old", {"config.yaml": "token: secret\n", "old_only.py": "x"})
        (app / "venv").mkdir()
        (app / "VERSION").write_text(json.dumps({"sha": "a" * 40}))
        new_src = self.make_tree(base / "dl" / "server-monitor-bot-bbb", "new", {"new_module.py": "y"})
        installed_helper = base / "installed-helper"
        installed_helper.write_text("# helper old\n")
        patches = [mock.patch.object(h, "APP_DIR", str(app)), mock.patch.object(h, "RESULT_FILE", str(base / "res.json")),
                   mock.patch.object(h, "LOCK_FILE", str(base / "lock")),
                   mock.patch.object(h, "NOT_AUTO", (("deploy/monitor-bot-action", str(installed_helper)),)),
                   mock.patch.object(h, "download", return_value=str(new_src)),
                   mock.patch.object(h, "check_ownership"), mock.patch.object(h, "check_in_main"),
                   mock.patch.object(h.os, "chown"), mock.patch.object(h, "gid", return_value=0)]
        for p_ in patches:
            p_.start()
            self.addCleanup(p_.stop)
        return base, app

    def test_update_success(self):
        h = self.h
        base, app = self.update_env()
        ok_tests = mock.Mock(returncode=0, stdout="", stderr="Ran 79 tests\n\nOK")
        with mock.patch.object(h.subprocess, "run", return_value=ok_tests), \
             mock.patch.object(h, "healthy_after_restart", return_value=(True, "active")):
            h.update_run("b" * 40)
        res = json.loads((base / "res.json").read_text())
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["from"], "a" * 40)
        self.assertEqual((app / "bot.py").read_text(), "V = 'new'\n")
        self.assertTrue((app / "new_module.py").exists())
        self.assertEqual((app / "config.yaml").read_text(), "token: secret\n")   # конфиг не тронут
        self.assertEqual(json.loads((app / "VERSION").read_text())["sha"], "b" * 40)
        self.assertTrue(any("обновить вручную" in n for n in res["notes"]))
        bak = Path(res["backup"])
        self.assertEqual((bak / "bot.py").read_text(), "V = 'old'\n")
        self.assertFalse((bak / "config.yaml").exists())
        self.assertFalse((base / "lock").exists())

    def test_same_config_ignores_comments(self):
        h = self.h
        d = Path(tempfile.mkdtemp())
        (d / "a.service").write_text("[Service]\n# кэш\nUser=monitor\n\n")
        (d / "b.service").write_text("[Service]\nUser=monitor\n")
        (d / "c.service").write_text("[Service]\nUser=root\n")
        self.assertTrue(h.same_config(str(d / "a.service"), str(d / "b.service")))
        self.assertFalse(h.same_config(str(d / "a.service"), str(d / "c.service")))
        (d / "monitor-bot-action").write_text("# v1\nx\n")
        (d / "inst-monitor-bot-action").write_text("# v2\nx\n")
        self.assertFalse(h.same_config(str(d / "monitor-bot-action"), str(d / "inst-monitor-bot-action")))

    def test_update_tests_fail_changes_nothing(self):
        h = self.h
        base, app = self.update_env()
        bad = mock.Mock(returncode=1, stdout="", stderr="FAILED (failures=1)")
        with mock.patch.object(h.subprocess, "run", return_value=bad), \
             mock.patch.object(h, "healthy_after_restart") as restart:
            h.update_run("b" * 40)
        restart.assert_not_called()
        res = json.loads((base / "res.json").read_text())
        self.assertFalse(res["ok"])
        self.assertIn("тесты", res["error"])
        self.assertEqual((app / "bot.py").read_text(), "V = 'old'\n")

    def test_update_rollback(self):
        h = self.h
        base, app = self.update_env()
        ok_tests = mock.Mock(returncode=0, stdout="", stderr="OK")
        with mock.patch.object(h.subprocess, "run", return_value=ok_tests), \
             mock.patch.object(h, "healthy_after_restart", side_effect=[(False, "activating, автоперезапусков 2"),
                                                                       (True, "active")]):
            h.update_run("b" * 40)
        res = json.loads((base / "res.json").read_text())
        self.assertEqual(res["stage"], "rolled_back")
        self.assertEqual((app / "bot.py").read_text(), "V = 'old'\n")
        self.assertFalse((app / "new_module.py").exists())
        self.assertTrue((app / "old_only.py").exists())
        self.assertEqual(json.loads((app / "VERSION").read_text())["sha"], "a" * 40)

    def test_update_args_and_lock(self):
        h = self.h
        self.assertEqual(self.code("update", "main"), 2)
        self.assertEqual(self.code("update", "b" * 39), 2)
        self.assertEqual(self.code("update-run", "../../etc"), 2)
        base, _ = self.update_env()
        (base / "lock").write_text("")
        self.assertEqual(self.code("update", "b" * 40), 1)
        with mock.patch.object(h, "run", return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            (base / "lock").unlink()
            with mock.patch("builtins.print"):
                h.main(["update", "b" * 40])
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[0], "systemd-run")
        self.assertEqual(cmd[-2:], ["update-run", "b" * 40])

    def test_download_extracts_single_dir(self):
        import io
        import tarfile as tf
        h = self.h
        buf = io.BytesIO()
        with tf.open(fileobj=buf, mode="w:gz") as t:
            data = b"print(1)"
            info = tf.TarInfo("server-monitor-bot-abc/bot.py")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(buf.getvalue())
        d = tempfile.mkdtemp()
        with mock.patch.object(h.urllib.request, "urlopen", return_value=resp) as uo, \
             mock.patch.object(h, "repo", return_value="o/r"):
            src = h.download("b" * 40, d)
        self.assertEqual(Path(src, "bot.py").read_bytes(), b"print(1)")
        self.assertEqual(uo.call_args.args[0].full_url, "https://codeload.github.com/o/r/tar.gz/" + "b" * 40)

    def test_prune_bak(self):
        h = self.h
        base = Path(tempfile.mkdtemp())
        (base / "monitor_bot").mkdir()
        for i, n in enumerate(("monitor_bot.bak-1", "monitor_bot.bak-2", "monitor_bot.bak-3", "other.bak-4")):
            (base / n).mkdir()
            (base / n / "f").write_text("x" * 100)
            os.utime(base / n, (T0 + i, T0 + i))
        (base / "monitor_bot.bak-link").symlink_to(base / "monitor_bot")
        with mock.patch.object(h, "APP_DIR", str(base / "monitor_bot")), \
             mock.patch.object(h, "du_bytes", return_value=100):
            out = []
            with mock.patch("builtins.print", side_effect=out.append):
                h.main(["bak-list"])
                self.assertEqual([Path(x["path"]).name for x in json.loads(out[0])],
                                 ["monitor_bot.bak-3", "monitor_bot.bak-2", "monitor_bot.bak-1"])
                h.main(["prune-bak", "2"])
            self.assertEqual(json.loads(out[1])["removed"], ["monitor_bot.bak-1"])
            self.assertEqual(self.code("prune-bak", "0"), 2)
            self.assertEqual(self.code("prune-bak", "x"), 2)
        self.assertTrue((base / "other.bak-4").exists())
        self.assertTrue((base / "monitor_bot").exists())

    UFW_STATUS = """Status: active

To                         Action      From
--                         ------      ----
Anywhere                   DENY        185.220.101.5                # monitor-bot
Anywhere                   DENY        94.102.61.1
22/tcp                     ALLOW       Anywhere
Anywhere (v6)              DENY        2001:db8::7                # monitor-bot
"""

    def fake_run(self, peers=""):
        calls = []

        def run(cmd, timeout=300):
            calls.append(cmd)
            if cmd[:2] == ["ufw", "status"]:
                return mock.Mock(returncode=0, stdout=self.UFW_STATUS, stderr="")
            if cmd[0] == "ss":
                return mock.Mock(returncode=0, stdout=peers, stderr="")
            if cmd[0] == "loginctl":   # без logind: любое соединение считается сессией
                return mock.Mock(returncode=1, stdout="", stderr="")
            return mock.Mock(returncode=0, stdout="Rule inserted", stderr="")
        return run, calls

    def test_ban_rules(self):
        h = self.h
        run, calls = self.fake_run("0 0 5.161.0.10:22 91.240.118.7:51234\n")
        with mock.patch.object(h, "run", run):
            self.assertEqual(h.banned(), ["185.220.101.5", "2001:db8::7"])   # только поставленные ботом
            self.assertEqual(self.code("ban-ip", "10.0.0.5"), 2)
            self.assertEqual(self.code("ban-ip", "127.0.0.1"), 2)
            self.assertEqual(self.code("ban-ip", "1.2.3.4; rm -rf /"), 2)
            self.assertEqual(self.code("ban-ip", "91.240.118.7"), 2)         # открытая SSH-сессия
            with mock.patch("builtins.print"):
                h.main(["ban-ip", "45.155.205.233"])
            self.assertEqual(calls[-1], ["ufw", "prepend", "deny", "from", "45.155.205.233", "to", "any",
                                         "comment", "monitor-bot"])
            n = len(calls)
            with mock.patch("builtins.print"):
                h.main(["ban-ip", "185.220.101.5"])                          # уже заблокирован
            self.assertFalse(any(c[:2] == ["ufw", "prepend"] for c in calls[n:]))
            self.assertEqual(self.code("unban-ip", "94.102.61.1"), 1)      # блокировал не бот
            with mock.patch("builtins.print"):
                h.main(["unban-ip", "185.220.101.5"])
            self.assertEqual(calls[-1][:3], ["ufw", "delete", "deny"])

    def test_ssh_peers_parse(self):
        h = self.h
        out = "0 0 5.161.0.10:22 91.240.118.7:51234\n0 0 [::ffff:5.161.0.10]:22 [::ffff:80.94.95.3]:4000\n"

        def run(cmd, timeout=300):
            if cmd[0] == "loginctl":
                return mock.Mock(returncode=1, stdout="", stderr="no logind")
            return mock.Mock(returncode=0, stdout=out, stderr="")
        with mock.patch.object(h, "run", run):   # без logind — любое соединение считается сессией
            self.assertEqual(h.ssh_peers(), {"91.240.118.7", "80.94.95.3"})

    def test_ssh_peers_only_logged_in(self):
        """Перебор ключей ([preauth]) не прикрывается: сессией считается только вход по данным logind."""
        h = self.h
        ss = "0 0 5.161.0.10:22 91.240.118.7:51234\n0 0 5.161.0.10:22 202.165.25.8:4000\n"
        sessions = {"620": "Remote=yes\nRemoteHost=91.240.118.7\nService=sshd\n",
                    "621": "Remote=no\nRemoteHost=\nService=systemd-user\n",
                    "700": "Remote=yes\nRemoteHost=198.51.100.1\nService=sshd\n"}   # уже отключился

        def run(cmd, timeout=300):
            if cmd[:2] == ["loginctl", "list-sessions"]:
                return mock.Mock(returncode=0, stdout="620 0 root - 1 user - no -\n621 0 root - 2 manager-early - no -\n"
                                                      "700 0 root - 3 user - no -\n", stderr="")
            if cmd[:2] == ["loginctl", "show-session"]:
                return mock.Mock(returncode=0, stdout=sessions[cmd[2]], stderr="")
            if cmd[0] == "ss" and "-tlnp" in cmd:
                return mock.Mock(returncode=0, stdout="", stderr="")
            if cmd[0] == "ss":
                return mock.Mock(returncode=0, stdout=ss, stderr="")
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(h, "run", run):
            self.assertEqual(h.ssh_peers(), {"91.240.118.7"})
            self.assertFalse(h.covers_peer(h.parse_ip("202.165.25.8"), h.ssh_peers()))

    def test_io_top(self):
        h = self.h
        snaps = [{1: ("a", 0, 0), 2: ("b", 100, 0)}, {1: ("a", 4000, 2000), 2: ("b", 100, 0), 3: ("c", 5, 5)}]
        out = []
        with mock.patch.object(h, "read_io", side_effect=snaps), mock.patch.object(h.time, "sleep"), \
             mock.patch("builtins.print", side_effect=out.append):
            h.main(["io-top"])
        self.assertEqual(json.loads(out[0]), [{"pid": 1, "name": "a", "read": 2000.0, "write": 1000.0}])

    def test_unknown_and_extra_args(self):
        self.assertEqual(self.code("rm", "-rf"), 2)
        self.assertEqual(self.code("reboot", "now"), 2)
        self.assertEqual(self.code("cleanup", "--all"), 2)
        self.assertEqual(self.code("backup-status", "x"), 2)


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.a = actions.Actions(TMP / f"actions_{self._testMethodName}.log", helper="/nonexistent")

    def test_confirmations(self):
        t = self.a.ask("ctr", "w", 42)
        self.assertIsNone(self.a.take(t, 7))          # чужой чат
        self.assertIsNotNone(self.a.take(t, 42))
        self.a.pending[t].expires = time.time() - 1
        self.assertIsNone(self.a.take(t, 42))         # истекло
        self.assertNotIn(t, self.a.pending)

    def test_execute_and_log(self):
        with mock.patch.object(actions.subprocess, "run",
                               return_value=mock.Mock(returncode=0, stdout="w\n", stderr="")) as run:
            ok, _ = self.a.execute(actions.Pending("ctr", "w", 42))
        self.assertTrue(ok)
        self.assertEqual(run.call_args.args[0], ["docker", "restart", "w"])
        with mock.patch.object(actions.subprocess, "run",
                               return_value=mock.Mock(returncode=1, stdout="",
                                                      stderr="sudo: a password is required")) as run:
            ok, out = self.a.execute(actions.Pending("svc", "cron", 42))
        self.assertFalse(ok)
        self.assertIn("нет прав", out)
        self.assertEqual(run.call_args.args[0], ["sudo", "-n", "/nonexistent", "restart-service", "cron"])
        log = self.a.last()
        self.assertEqual(len(log), 2)
        self.assertEqual(log[0][3], "error")
        self.assertIn("cron", log[0][2])

    def test_kill_pid_reuse(self):
        child = subprocess.Popen(["sleep", "30"])
        try:
            p = actions.psutil.Process(child.pid)
            ok, out = self.a.kill(child.pid, "other-name", p.create_time())
            self.assertFalse(ok)
            self.assertIn("PID занят", out)
        finally:
            child.kill()
            child.wait()
        ok, out = self.a.kill(child.pid, "sleep", 0)
        self.assertFalse(ok)


import security  # noqa: E402

SSH_LOG = """Accepted publickey for root from 203.0.113.5 port 51122 ssh2: ED25519 SHA256:xx
Failed password for invalid user admin from 198.51.100.7 port 4242 ssh2
Invalid user test from 198.51.100.7 port 4243
Failed password for root from 198.51.100.9 port 1 ssh2
Connection closed by 198.51.100.7 port 4243 [preauth]
"""

SS_OUT = """tcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:*
tcp LISTEN 0 4096 [::]:22 [::]:*
tcp LISTEN 0 4096 127.0.0.53%lo:53 0.0.0.0:*
tcp LISTEN 0 4096 127.0.0.1:35217 0.0.0.0:*
udp UNCONN 0 0 [::1]:323 [::]:*
tcp LISTEN 0 511 0.0.0.0:8080 0.0.0.0:*
"""


class SecurityTest(unittest.TestCase):
    def setUp(self):
        self.st = checks.AlertState()
        self.cfg = {"ssh_fail_threshold": 3}
        self.ssh = ""
        self.ports = {"tcp/22"}
        self.updates = []

    def ev(self, now, muted=False, quiet=False):
        return security.events(self.cfg, self.st, now, muted, quiet,
                               ssh_text_fn=lambda since: self.ssh, ports_fn=lambda: set(self.ports),
                               updates_fn=lambda: list(self.updates))

    def test_parse(self):
        acc, failed = security.parse_ssh(SSH_LOG)
        self.assertEqual(acc, [("root", "203.0.113.5", "publickey", "SHA256:xx")])
        self.assertEqual(failed, {"198.51.100.7": 2, "198.51.100.9": 1})

    def test_ports_parse(self):
        with mock.patch.object(security, "run", return_value=SS_OUT):
            self.assertEqual(set(security.listening_ports()), {"tcp/22", "tcp/8080"})

    def test_ssh_new_ip_then_known(self):
        self.ssh = SSH_LOG
        self.assertEqual(self.ev(T0), [])          # первый запуск: только отметка времени
        a = self.ev(T0 + 60)
        texts = [x.text for x in a]
        self.assertTrue(any("нового IP 203.0.113.5" in t for t in texts), texts)
        self.assertTrue(any("Подбор пароля" in t and "198.51.100.7 (2)" in t for t in texts), texts)
        self.assertIn("brute:198.51.100.7", [x.key for x in a])
        a = self.ev(T0 + 120)                       # тот же IP — уже известен, подбор — не чаще раза в час
        self.assertEqual(a, [])
        self.cfg["ssh_alert_all_logins"] = True
        self.assertTrue(any("Вход по SSH" in x.text for x in self.ev(T0 + 180)))

    def test_bruteforce_hourly_and_window(self):
        self.ssh = "Failed password for root from 1.1.1.1 port 1 ssh2\n" * 2
        self.ev(T0)
        self.assertEqual(self.ev(T0 + 60), [])     # 2 < 3
        self.assertEqual(len(self.ev(T0 + 120)), 1)  # 4 >= 3
        self.assertEqual(self.ev(T0 + 180), [])
        self.assertEqual(self.ev(T0 + 3700), [])            # окно 10 мин: старые попытки уже не считаются
        self.assertEqual(len(self.ev(T0 + 3760)), 1)        # снова ≥3, и прошёл час
        self.ssh = ""
        self.ev(T0 + 9000)
        self.assertEqual(self.st.ssh_failed, [])   # старше 10 минут забываются

    def test_ports_baseline_and_new(self):
        self.assertEqual(self.ev(T0), [])
        self.ports = {"tcp/22", "tcp/8080"}
        self.assertEqual(self.ev(T0 + 60), [])      # первая проверка: ждём подтверждения
        a = self.ev(T0 + 120)
        self.assertEqual([x.text for x in a], ["🚪 Новый открытый наружу порт: tcp/8080"])
        self.assertEqual(self.ev(T0 + 180), [])

    def test_ports_transient_ignored(self):
        self.assertEqual(self.ev(T0), [])
        self.ports = {"tcp/22", "udp/47373", "udp/57142"}   # сокеты на секунды
        self.assertEqual(self.ev(T0 + 60), [])
        self.ports = {"tcp/22"}
        self.assertEqual(self.ev(T0 + 120), [])
        self.assertEqual(self.st.pending_ports, [])
        self.assertNotIn("udp/47373", self.st.known_ports)
        self.ports = {"tcp/22", "udp/47373"}                 # снова появился — опять ждём второй проверки
        self.assertEqual(self.ev(T0 + 180), [])

    def test_updates_daily(self):
        self.updates = [pkgupdates.Pkg("openssl", "2", "1", "noble-security"),
                        pkgupdates.Pkg("libc6", "2", "1", "noble-updates,noble-security"),
                        pkgupdates.Pkg("vim", "2", "1", "noble-updates")]
        a = self.ev(T0)
        self.assertEqual(len(a), 1)
        self.assertIn("безопасности Ubuntu: 2 (openssl, libc6). Всего обновлений: 3", a[0].text)
        self.assertEqual(a[0].key, "apt:updates")         # под сообщением кнопка со списком
        self.assertEqual(self.ev(T0 + 7 * 3600), [])        # проверено, но напоминание раз в сутки
        self.assertEqual(len(self.ev(T0 + 25 * 3600)), 1)

    def test_updates_regular_only_when_enabled(self):
        self.updates = [pkgupdates.Pkg("vim", "2", "1", "noble-updates")]
        self.assertEqual(self.ev(T0), [])                    # без безопасности по умолчанию молчим
        self.cfg["update_alerts_all"] = True
        a = self.ev(T0 + 7 * 3600)
        self.assertEqual([x.text for x in a], ["📦 Доступны обновления Ubuntu: 1 (vim)"])
        self.updates = [pkgupdates.Pkg("distro-info", "2", "1", "noble-updates", "phased")]
        self.assertEqual(self.ev(T0 + 40 * 3600), [])         # поэтапные поставить нельзя — не напоминаем

    def test_muted_and_quiet(self):
        self.ssh = SSH_LOG
        self.ev(T0)
        self.assertEqual({a.send for a in self.ev(T0 + 60, muted=True)}, {"journal"})   # только в журнал
        self.assertEqual(self.st.ssh_checked, T0 + 60)     # отметка сдвинулась, старое после тишины не прилетит
        self.st.ssh_checked = T0 + 100
        a = self.ev(T0 + 200, quiet=True)
        self.assertTrue(all("Подбор" not in x.text for x in a))  # подбор ночью молчит, вход приходит

    def test_heartbeat(self):
        resp = mock.MagicMock(status=200)
        resp.__enter__.return_value = resp
        with mock.patch.object(security.urllib.request, "urlopen", return_value=resp):
            self.assertTrue(security.heartbeat("https://hc-ping.com/x"))
        with mock.patch.object(security.urllib.request, "urlopen", side_effect=OSError):
            self.assertFalse(security.heartbeat("https://hc-ping.com/x"))


class SmartTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"thresholds": {"duration_sec": 300, "cpu": 90, "ram": 90}, "remind_min": 60, "tz": "UTC"}
        self.st = checks.AlertState()
        self.p = mock.patch.object(checks, "oom_kills", return_value=None)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def run_step(self, now, **kw):
        return checks.step(self.cfg, self.st, now, results(**kw))

    def test_ack_stops_reminders_until_recovered(self):
        self.run_step(T0, **{"svc:ssh": "down"})
        self.st.acked.append("svc:ssh")
        self.assertEqual(self.run_step(T0 + 4000, **{"svc:ssh": "down"}), [])   # напоминания нет
        self.assertEqual([x.kind for x in self.run_step(T0 + 4100)], ["recovered"])
        self.assertEqual(self.st.acked, [])
        a = self.run_step(T0 + 4200, **{"svc:ssh": "down"})                    # упало снова — снова алерт
        self.assertEqual([x.kind for x in a], ["alert"])

    def test_snooze_one_key(self):
        self.run_step(T0, **{"svc:ssh": "down"})
        self.st.snoozed["svc:ssh"] = T0 + 3600
        self.assertEqual(self.run_step(T0 + 3000, **{"svc:ssh": "down"}), [])
        self.run_step(T0 + 3100)                                               # восстановилось
        self.assertEqual(self.run_step(T0 + 3200, **{"svc:ssh": "down"}), [])  # снова упало, но молчим
        a = self.run_step(T0 + 3700, **{"svc:ssh": "down"})
        self.assertEqual([x.kind for x in a], ["alert"])                       # час прошёл
        self.assertEqual(self.st.snoozed, {})

    def test_anomaly_rules(self):
        prof = {"cpu": (10.0, 3.0, 5), "ram": (40.0, 2.0, 2)}
        sample = {"cpu": 50.0, "ram": NS(percent=80.0)}
        tzinfo = ZoneInfo("UTC")
        r = smart.anomaly_results(self.cfg, sample, object(), T0, tzinfo, prof)
        self.assertIn("обычно в этот час около 10%", r["anom:cpu"])
        self.assertIsNone(r["anom:ram"])                      # мало истории (2 дня)
        sample["cpu"] = 30.0
        self.assertIsNone(smart.anomaly_results(self.cfg, sample, object(), T0, tzinfo, prof)["anom:cpu"])
        sample["cpu"] = 95.0                                  # выше порога: будет обычный алерт, не дублируем
        self.assertIsNone(smart.anomaly_results(self.cfg, sample, object(), T0, tzinfo, prof)["anom:cpu"])
        self.cfg["anomaly_alerts"] = False
        self.assertEqual(smart.anomaly_results(self.cfg, sample, object(), T0, tzinfo, prof), {})

    def test_anomaly_needs_15_minutes(self):
        text = "🧐 Необычно высокая CPU"
        self.assertEqual(self.run_step(T0, **{"anom:cpu": text}), [])
        self.assertEqual(self.run_step(T0 + 600, **{"anom:cpu": text}), [])
        a = self.run_step(T0 + 901, **{"anom:cpu": text})
        self.assertEqual([x.kind for x in a], ["alert"])
        a = self.run_step(T0 + 1000, **{"anom:cpu": None})
        self.assertEqual(a[0].text, "✅ Восстановлено: необычная нагрузка CPU")

    def test_hour_profile(self):
        h = history.History(TMP / "smart_profile.db")
        tzinfo = ZoneInfo("UTC")
        now = T0 - T0 % 86400 + 10 * 3600 + 1800        # 10:30 UTC
        for d in range(1, 6):
            for m in range(0, 60, 5):
                ts = now - d * 86400 - 1800 + m * 60    # 10:00–10:55 прошлых дней
                h.record(fake_sample(12, 40, 50, 0, 0), ts)
                h.record(fake_sample(80, 90, 50, 0, 0), ts - 4 * 3600)  # другой час — не считается
        prof = h.hour_profile(now, tzinfo)
        self.assertAlmostEqual(prof["cpu"][0], 12)
        self.assertEqual(prof["cpu"][2], 5)

    def test_ram_trend(self):
        h = history.History(TMP / "smart_trend.db")
        for i in range(0, 6 * 60 + 1, 5):               # 6 часов, RAM от 55% до 79%
            h.record(fake_sample(10, 55 + i * 4 / 60, 50, 0, 0), T0 - 6 * 3600 + i * 60)
        top = lambda: ("java", 2 * 1024 ** 3)
        a = smart.ram_trend_events(self.cfg, self.st, h, T0, False, False, top_fn=top)
        self.assertEqual(len(a), 1)
        self.assertIn("Память растёт: +24% за 6 ч, сейчас 79%", a[0].text)
        self.assertIn("через 5 ч", a[0].text)
        self.assertIn("java (2.0 ГБ)", a[0].text)
        self.assertEqual(smart.ram_trend_events(self.cfg, self.st, h, T0 + 60, False, False, top_fn=top), [])
        st = checks.AlertState()
        self.assertEqual(smart.ram_trend_events(self.cfg, st, h, T0, False, True, top_fn=top), [])  # ночью молчим

    def test_ram_flat_no_alert(self):
        h = history.History(TMP / "smart_flat.db")
        for i in range(0, 361, 5):
            h.record(fake_sample(10, 70 + (i % 10) * 0.1, 50, 0, 0), T0 - 6 * 3600 + i * 60)
        self.assertEqual(smart.ram_trend_events(self.cfg, self.st, h, T0, False, False, top_fn=lambda: None), [])


class BackupsTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.conf = self.dir / "config.yaml"
        self.conf.write_text("token: x\n")
        (self.dir / "settings.json").write_text("{}")
        (self.dir / "state.json").write_text("{}")
        history.History(self.dir / "metrics.db").record(fake_sample(10, 20, 30, 0, 0), T0)
        self.st = checks.AlertState()
        self.cfg = {"backup_time": "03:45", "backup_alerts": True}

    def test_make_and_prune(self):
        import tarfile
        for i in range(4):
            path, size, removed = backups.make_backup(self.conf, self.dir, keep=3, now=T0 + i)
        self.assertEqual(removed, 1)
        self.assertEqual(len(backups.own_files(self.dir)), 3)
        with tarfile.open(path) as t:
            names = sorted(t.getnames())
        self.assertEqual(names, ["config.yaml", "data/metrics.db", "data/settings.json", "data/state.json"])
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(backups.own_dir(self.dir)).st_mode & 0o777, 0o700)

    def watched(self, newest_age_h, prev_size=8000, new_size=8000, exists=True):
        def fn(now):
            return [{"path": "/var/backups/weather-bot", "max_age_h": 26, "exists": exists, "count": 2,
                     "total": prev_size + new_size,
                     "newest": ["w-2.tar.gz", new_size, now - newest_age_h * 3600] if newest_age_h is not None else None,
                     "previous": ["w-1.tar.gz", prev_size, now - 86400]}]
        return fn

    def test_age_alerts(self):
        now = time.time()
        self.st.bak_first_seen = {"бот": now - 2 * 86400}   # папку наблюдаем давно
        r = backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(3))
        self.assertIsNone(r["bak:/var/backups/weather-bot"])
        self.assertIn("нет ни одной", r["bak:бот"])            # своих копий ещё нет
        backups.make_backup(self.conf, self.dir)
        r = backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(30))
        self.assertIsNone(r["bak:бот"])
        self.assertIn("уже 30 ч", r["bak:/var/backups/weather-bot"])
        r = backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(None, exists=False))
        self.assertIn("нет", r["bak:/var/backups/weather-bot"])
        self.cfg["backup_time"] = None                         # своё расписание выключено — не проверяем
        self.assertNotIn("bak:бот", backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(3)))
        self.cfg["backup_alerts"] = False
        self.assertEqual(backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(30)), {})

    def test_size_drop_once(self):
        now = time.time()
        backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(1, 8000, 900))
        self.assertEqual(len(self.st.bak_events), 1)
        self.assertIn("намного меньше", self.st.bak_events[0])
        backups.evaluate(self.cfg, self.st, now, self.dir, self.watched(1, 8000, 900))
        self.assertEqual(len(self.st.bak_events), 1)          # о той же копии второй раз не пишем

    def test_watched_cache_and_helper_errors(self):
        calls = []

        def helper_fn(*args):
            calls.append(args)
            return True, '[{"path": "/x", "max_age_h": 26, "exists": true, "count": 0, "total": 0, "newest": null, "previous": null}]'
        backups._cache.update(at=0.0, watched=None, ok_at=0.0)
        self.assertEqual(backups.watched_status(T0, helper_fn=helper_fn)[0]["path"], "/x")
        backups.watched_status(T0 + 60, helper_fn=helper_fn)
        self.assertEqual(len(calls), 1)                       # кэш 30 минут
        fail = lambda *a: (False, "sudo: a password is required")  # noqa: E731
        # один сбой помощника не снимает алерты: остаётся прошлый ответ, повтор через 5 минут
        self.assertEqual(backups.watched_status(T0 + 60, force=True, helper_fn=fail)[0]["path"], "/x")
        backups.watched_status(T0 + 200, helper_fn=helper_fn)
        self.assertEqual(len(calls), 1)
        backups.watched_status(T0 + 400, helper_fn=helper_fn)
        self.assertEqual(len(calls), 2)                       # повтор через 5 минут, ответ снова свежий
        backups.watched_status(T0 + 400 + backups.STALE_MAX + 1, force=True, helper_fn=fail)
        self.assertIsNone(backups._cache["watched"])          # дольше 2 часов — помощник недоступен
        self.assertEqual(backups.fetch(0, helper_fn=lambda *a, **k: (False, "too big: 99"))[1],
                         "файл больше 45 МБ, Telegram его не примет")
        self.assertEqual(backups.fetch(0, helper_fn=lambda *a, **k: (True, '{"file": "/run/x/a.tgz", "size": 1}'))[0],
                         Path("/run/x/a.tgz"))
        backups._cache.update(at=0.0, watched=None, ok_at=0.0)

    def test_status_text(self):
        backups.make_backup(self.conf, self.dir)
        text = backups.status_text(self.cfg, self.dir, watched_fn=self.watched(30))
        self.assertIn("✅ Бот (настройки, состояние, история): последняя", text)
        self.assertIn("❌ /var/backups/weather-bot", text)
        self.assertIn("помощник не настроен", backups.status_text(self.cfg, self.dir, watched_fn=lambda now: None))

    def test_step_sends_events(self):
        st = checks.AlertState()
        st.bak_events = ["⚠️ маленькая копия"]
        cfg = {"thresholds": {}, "remind_min": 0, "tz": "UTC"}
        with mock.patch.object(checks, "evaluate", return_value=results()), \
             mock.patch.object(checks, "oom_kills", return_value=None), \
             mock.patch.object(checks, "update_seen_containers"), \
             mock.patch.object(checks, "docker_events", return_value=[]), \
             mock.patch("security.events", return_value=[]):
            a = checks.step(cfg, st, T0)
        self.assertEqual([x.text for x in a], ["⚠️ маленькая копия"])
        self.assertEqual(st.bak_events, [])


class UpdaterTest(unittest.TestCase):
    def test_version_and_api(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(updater.current(d), {})
        (d / "VERSION").write_text(json.dumps({"sha": "c" * 40, "installed": T0}))
        self.assertEqual(updater.short(updater.current(d)["sha"]), "ccccccc")
        (d / "VERSION").write_text('{"sha": "nope"}')
        self.assertEqual(updater.current(d), {})

        def api_fn(path):
            if "/commits/" in path:
                return {"sha": "d" * 40, "commit": {"message": "Этап 11\n\nподробности",
                                                    "committer": {"date": "2026-11-15T10:00:00Z"}}}
            return {"commits": [{"commit": {"message": "Изменение A"}, "parents": [1]},
                                {"commit": {"message": "Merge pull request"}, "parents": [1, 2]}]}
        self.assertEqual(updater.latest("o/r", api_fn=api_fn)["message"], "Этап 11")
        self.assertEqual(updater.changes("o/r", "a", "b", api_fn=api_fn), ["Изменение A"])

    def test_result_text(self):
        self.assertIn("✅ Бот обновлён до bbbbbbb (было aaaaaaa)",
                      updater.result_text({"ok": True, "sha": "b" * 40, "from": "a" * 40, "notes": []}))
        t = updater.result_text({"ok": False, "sha": "b" * 40, "stage": "rolled_back", "error": "не запустилась",
                                 "notes": ["помощник изменился"]})
        self.assertIn("Работает прежняя версия", t)
        self.assertIn("⚠️ помощник изменился", t)
        self.assertIn("Тесты: FAILED", updater.result_text({"ok": False, "sha": "b" * 40, "stage": "tests",
                                                             "error": "тесты не прошли", "tests": "FAILED"}))


class NetworkTest(unittest.TestCase):
    def test_remote_ips(self):
        C = lambda ip, st="ESTABLISHED": NS(status=st, raddr=(ip, 443) if ip else ())
        conns = [C("140.82.121.3"), C("140.82.121.3"), C("::ffff:1.1.1.1"), C("127.0.0.1"), C("10.0.0.2"),
                 C("8.8.8.8", "TIME_WAIT"), C(None)]
        self.assertEqual(network.remote_ips(conns=conns), [("140.82.121.3", 2), ("1.1.1.1", 1)])

    def test_net_text(self):
        h = mock.Mock()
        h.peaks.return_value = {"rx": 5 * 1024 ** 2, "tx": 1024 ** 2}
        text = network.net_text({"disks": ["/"]}, None, lambda *a, **k: (True, '[{"pid": 5, "name": "dockerd", "read": 1024, "write": 2048}]'),
                                rates_fn=lambda: [("eth0", 2048.0, 1024.0)], ips_fn=lambda: [("140.82.121.3", 3)])
        self.assertIn("eth0: ↓ 2.0 КБ/с ↑ 1.0 КБ/с", text)
        self.assertIn("140.82.121.3: 3", text)
        self.assertIn("dockerd (5): 1.0 КБ / 2.0 КБ", text)
        self.assertIn("Inode на /:", text)
        text = network.net_text({}, h, lambda *a, **k: (False, "unknown command"), rates_fn=lambda: [], ips_fn=lambda: [])
        self.assertIn("помощник не обновлён", text)
        self.assertIn("Трафик за сутки", text)

    def test_inode_alert(self):
        with mock.patch.object(network, "inode_usage", return_value={"/": 95.0}):
            r = checks.evaluate({"thresholds": {"inode": 90}, "disks": ["/"]})
        self.assertIn("inode", r["inode:/"])
        with mock.patch.object(network, "inode_usage", return_value={"/": 13.0}):
            r = checks.evaluate({"thresholds": {"inode": 90}, "disks": ["/"]})
        self.assertIsNone(r["inode:/"])


class ProbesTest(unittest.TestCase):
    def setUp(self):
        self.st = checks.AlertState()
        self.cfg = {"probes": ["https://site.ru", "tcp://db.local:5432"], "probe_fail_count": 2,
                    "ssl_alerts": True, "ssl_warn_days": 14}
        self.res = {}

    def run_fn(self, raws, timeout):
        return {r: self.res.get(r, (True, "HTTP 200", 50)) for r in raws}

    def test_parse_and_normalize(self):
        self.assertEqual(probes.normalize("site.ru"), "https://site.ru")
        self.assertEqual(probes.normalize("db.local:5432"), "tcp://db.local:5432")
        self.assertEqual(probes.normalize("https://site.ru/health | OK"), "https://site.ru/health | OK")
        self.assertEqual(probes.normalize("ping://1.1.1.1"), "ping://1.1.1.1")
        self.assertEqual(probes.parse("https://site.ru:8443").port, 8443)
        for bad in ("", "ftp://x", "tcp://host", "dns://x.ru | OK", "a b c", "x" * 300, "https://"):
            self.assertIsNone(probes.normalize(bad), bad)

    def test_fail_needs_two_in_a_row(self):
        self.res["https://site.ru"] = (False, "HTTP 502", 30)
        r = probes.evaluate(self.cfg, self.st, T0, self.run_fn)
        self.assertIsNone(r["web:https://site.ru"])          # одна неудача — ещё не падение
        r = probes.evaluate(self.cfg, self.st, T0 + 60, self.run_fn)
        self.assertIn("HTTP 502", r["web:https://site.ru"])
        self.assertIsNone(r["web:tcp://db.local:5432"])
        self.res.clear()
        r = probes.evaluate(self.cfg, self.st, T0 + 120, self.run_fn)
        self.assertIsNone(r["web:https://site.ru"])
        self.assertEqual(self.st.probe_fails["https://site.ru"], 0)

    def test_alert_via_step_is_critical(self):
        self.assertTrue(checks.is_critical("web:https://site.ru"))
        st = checks.AlertState()
        cfg = {"thresholds": {"duration_sec": 300}, "remind_min": 0,
               "quiet_hours": {"start": "00:00", "end": "23:59"}, "tz": "UTC"}
        a = checks.step(cfg, st, T0, results(**{"web:https://site.ru": "🌐 Не отвечает https://site.ru: HTTP 502"}))
        self.assertTrue(any("Не отвечает" in x.text for x in a))   # приходит и в тихие часы

    def test_removed_target_forgotten(self):
        self.res["https://site.ru"] = (False, "x", 0)
        probes.evaluate(self.cfg, self.st, T0, self.run_fn)
        self.cfg["probes"] = ["tcp://db.local:5432"]
        probes.evaluate(self.cfg, self.st, T0 + 60, self.run_fn)
        self.assertNotIn("https://site.ru", self.st.probe_fails)

    def test_run_all_parallel_and_bad(self):
        out = probes.run_all(["https://a.ru", "https://b.ru", "ftp://x"], 1,
                             check_fn=lambda t, timeout: (True, t.host, 1))
        self.assertEqual(out["https://a.ru"], (True, "a.ru", 1))
        self.assertFalse(out["ftp://x"][0])

    def test_http_check(self):
        resp = mock.MagicMock(status=200)
        resp.__enter__.return_value = resp
        resp.read.return_value = b"status: OK"
        t = probes.parse("https://site.ru | OK")
        with mock.patch.object(probes.urllib.request, "urlopen", return_value=resp):
            self.assertTrue(probes.check_http(t, 1)[0])
            self.assertFalse(probes.check_http(probes.parse("https://site.ru | FINE"), 1)[0])
        err = probes.urllib.error.HTTPError("https://site.ru", 503, "x", {}, None)
        with mock.patch.object(probes.urllib.request, "urlopen", side_effect=err):
            self.assertEqual(probes.check_http(t, 1), (False, "HTTP 503"))

    def test_tcp_check_real_socket(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        self.assertTrue(probes.check_tcp(probes.parse(f"tcp://127.0.0.1:{port}"), 2)[0])
        srv.close()
        self.assertFalse(probes.check_tcp(probes.parse(f"tcp://127.0.0.1:{port}"), 2)[0])

    def test_ssl_steps(self):
        days = {"v": 30.0}
        ev = lambda now, **kw: probes.ssl_events(self.cfg, self.st, now, kw.get("muted", False),
                                                 kw.get("quiet", False), days_fn=lambda h, p: days["v"])
        self.assertEqual(ev(T0), [])
        days["v"] = 13.2
        self.assertEqual(ev(T0 + 3600), [])                  # перепроверка раз в 6 часов
        a = ev(T0 + 7 * 3600)
        self.assertEqual(len(a), 1)
        self.assertIn("через 13 дн", a[0].text)
        self.assertEqual(ev(T0 + 14 * 3600), [])             # тот же порог — молчим
        days["v"] = 6.5
        self.assertEqual(ev(T0 + 21 * 3600, quiet=True), [])  # ночью ждём
        self.assertEqual(len(ev(T0 + 22 * 3600)), 1)          # утром приходит
        days["v"] = -0.5
        self.assertIn("истёк", ev(T0 + 29 * 3600)[0].text)
        days["v"] = 89
        ev(T0 + 36 * 3600)
        self.assertNotIn("site.ru", self.st.ssl_alerted)     # продлили — счётчик сброшен
        self.cfg["probes"] = []
        ev(T0 + 43 * 3600)
        self.assertEqual(self.st.ssl_days, {})

    def test_probes_text(self):
        probes.evaluate(self.cfg, self.st, T0, self.run_fn)
        self.st.ssl_days["site.ru"] = 40
        text = probes.probes_text(self.cfg, self.st)
        self.assertIn("✅ https://site.ru — HTTP 200, 50 мс, SSL ещё 40 дн.", text)


class BotButtonsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot
        bot.S.reset()

    def press(self, data, chat=42):
        q = mock.MagicMock()
        q.data = data
        q.answer = mock.AsyncMock()
        q.edit_message_text = mock.AsyncMock()
        q.edit_message_media = mock.AsyncMock()
        q.edit_message_reply_markup = mock.AsyncMock()
        upd = mock.MagicMock()
        upd.effective_message.reply_photo = mock.AsyncMock()
        upd.callback_query = q
        upd.effective_chat.id = chat
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.bot.send_document = mock.AsyncMock()
        ctx.bot.send_message = mock.AsyncMock()
        ctx.bot.send_photo = mock.AsyncMock()
        self.ctx = ctx
        with mock.patch.object(self.bot.buttons, "reschedule"):
            asyncio.run(self.bot.on_button(upd, ctx))
        return q, upd

    def all_callbacks(self, markup):
        return [b.callback_data for row in markup.inline_keyboard for b in row]

    def test_callback_lengths(self):
        b = self.bot
        views = [b.status_kb(), b.procs_kb("cpu", 10), b.services_kb(), b.alert_kb(), b.alerts_kb(),
                 b.settings_kb()] + [f()[1] for f in (b.thresholds_view, b.interval_view, b.watch_view,
                                                       b.quiet_view, b.remind_view, b.summary_view)]
        for m in views:
            for d in self.all_callbacks(m):
                self.assertLessEqual(len(d.encode()), 64, d)

    def test_every_button_works(self):
        b = self.bot
        seen = set()
        todo = self.all_callbacks(b.settings_kb()) + ["status", "procs:mem:20", "services", "alerts",
                                                       "mute:3600", "mute:off", "mute:morning:a",
                                                       "logs:weather-bot", "logs:weather-bot:100",
                                                       "dk:auto", "dk:logs", "dk:logs", "dk:every:60"]
        with mock.patch.object(checks, "running_services", return_value=["ssh", "cron", "docker"]), \
             mock.patch.object(checks, "container_states", return_value={"weather-bot": "running"}), \
             mock.patch.object(checks, "container_info", return_value={}), \
             mock.patch.object(checks, "container_stats", return_value=[("weather-bot", "0.5%", "50MiB")]), \
             mock.patch.object(checks, "container_logs", return_value="line <b>1</b>"), \
             mock.patch.object(pkgupdates, "upgradable", return_value=[]):
            while todo:
                d = todo.pop()
                if d in seen or d == "set:reset:yes":
                    continue
                seen.add(d)
                q, upd = self.press(d)
                q.answer.assert_awaited()
                note = q.answer.await_args.args[0] if q.answer.await_args.args else None
                self.assertNotEqual(note, "Ошибка, подробности в журнале бота", d)
                if q.edit_message_text.await_args:
                    markup = q.edit_message_text.await_args.kwargs.get("reply_markup")
                    if markup and d.startswith(("set", "add")):
                        # язык проверяет test_i18n: здесь он сменил бы язык ответов посреди обхода
                        todo += [x for x in self.all_callbacks(markup) if not x.startswith(("tg", "th:", "int", "lang:"))]
        self.assertGreater(len(seen), 15)

    def test_settings_changes(self):
        b = self.bot
        b.S.reset()
        self.press("th:cpu:-5")
        self.assertEqual(b.CFG["thresholds"]["cpu"], 85)
        self.press("quiet:23:00-08:00")
        self.assertEqual(b.CFG["quiet_hours"], {"start": "23:00", "end": "08:00"})
        self.press("summary:09:00")
        self.assertEqual(b.CFG["daily_summary"], "09:00")
        self.press("tg:containers:weather-bot:add")
        self.assertIn("weather-bot", b.CFG["containers"])
        self.press("int:300")
        self.assertEqual(b.CFG["check_interval_sec"], 300)
        saved = json.loads((TMP / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["remind_min"] if "remind_min" in saved else 60, 60)
        b.S.set("server_titles", {"ovh": "Лондон"})
        q, _upd = self.press("set:reset")   # сначала вопрос: одно нажатие ничего не стирает
        self.assertEqual(b.CFG["thresholds"]["cpu"], 85)
        self.assertIn("set:reset:yes", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
        self.press("set:reset:yes")
        self.assertEqual(b.CFG["thresholds"]["cpu"], 90)
        self.assertEqual(b.CFG["server_titles"], {"ovh": "Лондон"})   # данные остаются
        b.S.reset()

    def test_alert_kb_logs_button(self):
        b = self.bot
        self.assertIn("logs:weather-bot", self.all_callbacks(b.alert_kb("ctr:weather-bot")))
        self.assertIn("logs:weather-bot", self.all_callbacks(b.alert_kb("log:weather-bot")))
        self.assertNotIn("logs:cpu", self.all_callbacks(b.alert_kb("cpu")))

    def test_alert_kb_service(self):
        b = self.bot
        with mock.patch.dict(b.CFG, {"log_services": ["hetzner-bot"], "action_services": ["hetzner-bot"]}):
            cbs = self.all_callbacks(b.alert_kb("slog:hetzner-bot"))
            self.assertIn("logs:hetzner-bot", cbs)
            if b.actions_on():
                self.assertIn("act:svc:hetzner-bot", cbs)
            self.assertNotIn("act:ctr:hetzner-bot", cbs)
            self.assertTrue(b.is_service_log("hetzner-bot"))
            self.assertFalse(b.is_service_log("weather-bot"))
            self.assertIn("logs:hetzner-bot", self.all_callbacks(b.services_kb()))

    def test_logs_text_escaped(self):
        with mock.patch.object(checks, "container_logs", return_value="<script>" + "x" * 5000):
            t = checks.logs_text("w")
        self.assertNotIn("<script>", t)
        self.assertLess(len(t), 4096)

    def test_docker_settings(self):
        b = self.bot
        b.S.reset()
        self.press("dk:auto")
        self.assertTrue(b.CFG["containers_auto"])
        self.press("dk:every:60")
        self.assertEqual(b.CFG["log_alert_min"], 60)
        b.S.reset()
        self.assertFalse(b.CFG["containers_auto"])

    def test_chart_buttons(self):
        b = self.bot
        q, upd = self.press("chart:24h")  # истории ещё нет — текст вместо графика
        upd.effective_message.reply_text.assert_awaited()
        self.assertIn("chart:24h", self.all_callbacks(b.status_kb()))
        with mock.patch.object(b.views, "HIST", filled_history(TMP / "bot_hist.db")), \
             mock.patch.object(history.time, "time", return_value=T0):
            q, upd = self.press("chart:7d")
            upd.effective_message.reply_photo.assert_awaited()
            self.assertTrue(upd.effective_message.reply_photo.await_args.args[0].startswith(b"\x89PNG"))
            q, upd = self.press("chart:24h:e")
            q.edit_message_media.assert_awaited()
            self.assertEqual(q.answer.await_args.args, (None,))

    def last_markup(self, upd):
        return upd.effective_message.reply_text.await_args.kwargs.get("reply_markup") \
            or upd.effective_message.reply_text.await_args.args[1]

    def token_from(self, upd):
        markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
        return markup.inline_keyboard[0][0].callback_data.split(":")[1]

    def test_long_action_result_is_a_new_message(self):
        # правка сообщения приходит без уведомления: итог долгого действия — отдельным сообщением
        b = self.bot
        token = b.ACT.ask("img", "bankinfo_bot-db-1", 42)
        with mock.patch.object(b.ACT, "execute", return_value=(True, "Образ: postgres:16-alpine")):
            q, upd = self.press(f"do:{token}")
        self.assertIn("следующим сообщением", q.edit_message_text.await_args.args[0])
        self.assertIn("postgres:16-alpine", upd.effective_message.reply_text.await_args.args[0])

    def test_action_restart_container_flow(self):
        b = self.bot
        q, upd = self.press("act:ctr:weather-bot")
        token = self.token_from(upd)
        with mock.patch.object(b.ACT, "restart_container", return_value=(True, "weather-bot")) as rc:
            q, upd = self.press(f"do:{token}")
        rc.assert_called_once_with("weather-bot")
        self.assertIn("✅", q.edit_message_text.await_args.args[0])
        q, upd = self.press(f"do:{token}")  # повторное нажатие не выполняет второй раз
        self.assertIn("устарело", q.edit_message_text.await_args.args[0])

    def test_action_reboot_needs_two_confirmations(self):
        b = self.bot
        q, upd = self.press("act:reboot")
        token = self.token_from(upd)
        with mock.patch.object(b.ACT, "reboot", return_value=(True, "rebooting")) as rb:
            q, _ = self.press(f"do:{token}")
            rb.assert_not_called()
            self.assertIn("второе", q.edit_message_text.await_args.args[0])
            self.assertEqual(q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data,
                             f"do:{token}:2")
            q, _ = self.press(f"do:{token}", chat=7)  # чужой чат
            rb.assert_not_called()
            q, _ = self.press(f"do:{token}")  # двойное нажатие кнопки первого шага — не второе подтверждение
            rb.assert_not_called()
            q.edit_message_text.assert_not_awaited()
            self.assertIn("Перезагрузить сейчас", q.answer.await_args.args[0])
            q, _ = self.press(f"do:{token}:2")
            rb.assert_called_once()

    def test_action_cancel_and_service_allowlist(self):
        b = self.bot
        b.CFG["action_services"] = ["cron"]
        try:
            q, upd = self.press("act:svc:ssh")
            self.assertIn("не входит", upd.effective_message.reply_text.await_args.args[0])
            q, upd = self.press("act:svc:cron")
            token = self.token_from(upd)
            with mock.patch.object(b.ACT, "restart_service") as rs:
                q, _ = self.press(f"no:{token}")
                rs.assert_not_called()
            self.assertIn("Отменено", q.edit_message_text.await_args.args[0])
            self.assertIn("act:svc:cron", self.all_callbacks(b.alert_kb("svc:cron")))
            self.assertNotIn("act:svc:ssh", self.all_callbacks(b.alert_kb("svc:ssh")))
            self.assertIn("act:ctr:weather-bot", self.all_callbacks(b.alert_kb("ctr:weather-bot")))
            self.assertIn("act:clean", self.all_callbacks(b.alert_kb("disk:/")))
        finally:
            b.CFG["action_services"] = []

    def test_actions_menu_and_disabled(self):
        b = self.bot
        with mock.patch.object(b.ACT, "cleanup_estimate", return_value="docker Images: 1GB"), \
             mock.patch.object(actions, "top_for_kill", return_value=[(123, "python", 50.0, 1.0)]):
            for d in ("act:menu", "act:clean", "act:killmenu", "act:log"):
                q, upd = self.press(d)
                self.assertNotEqual(q.answer.await_args.args, ("Ошибка, подробности в журнале бота",), d)
        b.CFG["actions_enabled"] = False
        try:
            self.assertNotIn("act:ctr:weather-bot", self.all_callbacks(b.alert_kb("ctr:weather-bot")))
            q, upd = self.press("act:reboot")
            upd.effective_message.reply_text.assert_not_awaited()
        finally:
            b.CFG["actions_enabled"] = True

    def test_security_settings(self):
        b = self.bot
        b.S.reset()
        b.STATE.known_ips = ["203.0.113.5"]
        self.press("sec:ssh_alerts")
        self.assertFalse(b.CFG["ssh_alerts"])
        self.press("sec:ssh_alert_all_logins")
        self.assertTrue(b.CFG["ssh_alert_all_logins"])
        self.press("secthr:100")
        self.assertEqual(b.CFG["ssh_fail_threshold"], 100)
        q, _ = self.press("secforget")
        self.assertEqual(b.STATE.known_ips, [])
        q, _ = self.press("set:sec")
        self.assertIn("Безопасность", q.edit_message_text.await_args.args[0])
        b.S.reset()

    def test_server_name_from_telegram(self):
        b = self.bot
        b.S.reset()
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        with mock.patch.object(checks.platform, "node", return_value="old-host"):
            self.assertEqual(b.host(), "old-host")
            ctx.args = ["ubuntu-cx23"]
            asyncio.run(b.cmd_name(upd, ctx))
            self.assertEqual(b.host(), "ubuntu-cx23")  # сразу, без перезапуска
            saved = json.loads((TMP / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["server_name"], "ubuntu-cx23")
            self.assertIn("ubuntu-cx23", b.group_text([NS(text="x")]))
            ctx.args = ["<b>bad</b>"]
            asyncio.run(b.cmd_name(upd, ctx))
            self.assertIn("Имя может содержать", upd.effective_message.reply_text.await_args.args[0])
            self.assertEqual(b.host(), "ubuntu-cx23")
            q, _ = self.press("set:name")
            self.assertIn("ubuntu-cx23", q.edit_message_text.await_args.args[0])
            self.assertIn("name:reset", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            self.press("name:reset")
            self.assertEqual(b.host(), "old-host")
            self.assertNotIn("server_name", b.S.overrides)
        b.S.reset()

    def test_probe_command_and_buttons(self):
        b = self.bot
        b.S.reset()
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = ["site.ru"]
        with mock.patch.object(probes, "run_all", return_value={"https://site.ru": (True, "HTTP 200", 10)}), \
             mock.patch.object(probes, "ssl_days_left", return_value=50.0):
            asyncio.run(b.cmd_probe(upd, ctx))
            self.assertEqual(b.CFG["probes"], ["https://site.ru"])
            ctx.args = ["ftp://x"]
            asyncio.run(b.cmd_probe(upd, ctx))
            self.assertIn("Не понял", upd.effective_message.reply_text.await_args.args[0])
            q, _ = self.press("set:probes")
            text = q.edit_message_text.await_args.args[0]
            self.assertIn("SSL ещё 50 дн.", text)
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            for d in cbs:
                self.assertLessEqual(len(d.encode()), 64, d)
            self.press("pr:run")
            self.press("pr:fails:3")
            self.assertEqual(b.CFG["probe_fail_count"], 3)
            self.press("pr:ssl")
            self.assertFalse(b.CFG["ssl_alerts"])
            self.press([d for d in cbs if d.startswith("pr:del:")][0])
            self.assertEqual(b.CFG["probes"], [])
        b.S.reset()

    def test_ack_snooze_buttons(self):
        b = self.bot
        b.STATE.active = ["web:https://site.ru/very/long/path/that/is/long"]
        key = b.STATE.active[0]
        m = b.alert_kb(key, True)
        cbs = self.all_callbacks(m)
        for d in cbs:
            self.assertLessEqual(len(d.encode()), 64, d)
        ack = [d for d in cbs if d.startswith("ack:")][0]
        q, _ = self.press(ack)
        self.assertIn(key, b.STATE.acked)
        self.assertIn("Принято", q.answer.await_args.args[0])
        new_markup = q.edit_message_reply_markup.await_args.args[0]
        self.assertFalse(any(d.startswith("ack:") for d in self.all_callbacks(new_markup)))
        q, _ = self.press([d for d in cbs if d.startswith("snz:")][0])
        self.assertGreater(b.STATE.snoozed[key], time.time() + 3000)
        self.assertIn("✔️ принято", b.alerts_text())
        q, _ = self.press("ack:0000000000")
        self.assertEqual(q.answer.await_args.args[0], "Эта проблема уже решена")
        b.STATE.acked = []
        self.press("ackall")
        self.assertEqual(b.STATE.acked, [key])
        b.STATE.active, b.STATE.acked, b.STATE.snoozed = [], [], {}

    def test_grouped_alerts(self):
        b = self.bot
        b.S.reset()
        alerts = [checks.Alert(f"🚨 проблема {i} <x>", f"svc:s{i}", "alert") for i in range(5)]
        sent = []

        async def fake_broadcast(bot, text, markup=None, silent=False, kind="alert", key=None, apps=True):
            sent.append((text, markup))
        with mock.patch.object(checks, "step", return_value=alerts), \
             mock.patch.object(updater, "last_result", return_value=None), \
             mock.patch.object(b.jobs, "broadcast", fake_broadcast), mock.patch.object(b.HIST, "record"):
            asyncio.run(b.monitor_job(mock.MagicMock()))
            self.assertEqual(len(sent), 1)
            self.assertIn("Сразу 5 событий", sent[0][0])
            self.assertIn("&lt;x&gt;", sent[0][0])
            sent.clear()
            b.S.set("group_alerts", False)
            asyncio.run(b.monitor_job(mock.MagicMock()))
            self.assertEqual(len(sent), 5)
            self.assertTrue(any(d.startswith("ack:") for d in self.all_callbacks(sent[0][1])))
        b.S.reset()

    def test_smart_settings(self):
        b = self.bot
        b.S.reset()
        q, _ = self.press("set:smart")
        self.assertIn("Умные алерты", q.edit_message_text.await_args.args[0])
        self.press("sm:anomaly_alerts")
        self.assertFalse(b.CFG["anomaly_alerts"])
        self.press("sm:group_alerts")
        self.assertFalse(b.CFG["group_alerts"])
        b.S.reset()

    def test_backup_menu(self):
        b = self.bot
        b.S.reset()
        watched = [{"path": "/var/backups/weather-bot", "max_age_h": 26, "exists": True, "count": 1,
                    "total": 10, "newest": ["w.tar.gz", 10, time.time()], "previous": None}]
        out = Path(tempfile.mkdtemp()) / "w.tar.gz"
        out.write_bytes(b"data")
        with mock.patch.object(backups, "watched_status", return_value=watched), \
             mock.patch.object(backups, "fetch", return_value=(out, "")):
            q, upd = self.press("set:backup")
            self.assertIn("Резервные копии", q.edit_message_text.await_args.args[0])
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertIn("bk:send:0", cbs)
            for d in cbs:
                self.assertLessEqual(len(d.encode()), 64, d)
            q, upd = self.press("bk:send:own")
            self.assertIn("Копий бота ещё нет", upd.effective_message.reply_text.await_args.args[0])
            q, upd = self.press("bk:make")
            self.assertIn("Готово: monitor-bot-", upd.effective_message.reply_text.await_args.args[0])
            self.assertEqual(q.answer.await_count, 1)
            q, _ = self.press("bk:send:own")
            self.ctx.bot.send_document.assert_awaited()
            q, _ = self.press("bk:send:0")
            self.assertEqual(self.ctx.bot.send_document.await_args.kwargs["filename"], "w.tar.gz")
            self.press("bk:time:off")
            self.assertIsNone(b.CFG["backup_time"])
            self.press("bk:time:05:00")
            self.assertEqual(b.CFG["backup_time"], "05:00")
            self.press("bk:daily")
            self.assertTrue(b.CFG["backup_send_daily"])
            # ежедневная задача: копия + отправка
            ctx = mock.MagicMock()
            ctx.bot.send_document = mock.AsyncMock()
            ctx.bot.send_message = mock.AsyncMock()
            asyncio.run(b.backup_job(ctx))
            self.assertEqual(ctx.bot.send_document.await_count, 2)
        with mock.patch.object(backups, "make_backup", side_effect=OSError("disk full")):
            ctx = mock.MagicMock()
            ctx.bot.send_message = mock.AsyncMock()
            asyncio.run(b.backup_job(ctx))
            self.assertIn("disk full", ctx.bot.send_message.await_args.args[1])
        b.S.reset()

    def test_update_menu_flow(self):
        b = self.bot
        b.S.reset()
        b.LATEST.clear()
        with mock.patch.object(updater, "current", return_value={"sha": "a" * 40, "installed": time.time()}), \
             mock.patch.object(updater, "latest", return_value={"sha": "b" * 40, "message": "Этап 11", "date": ""}), \
             mock.patch.object(updater, "changes", return_value=["Обновление кнопкой <b>"]):
            q, _ = self.press("up:check")
            text = q.edit_message_text.await_args.args[0]
            self.assertIn("Доступна версия bbbbbbb", text)
            self.assertIn("&lt;b&gt;", text)
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertIn("up:go:" + "b" * 40, cbs)
            for d in cbs:
                self.assertLessEqual(len(d.encode()), 64, d)
            q, upd = self.press("up:go:" + "b" * 40)
            markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
            yes = self.all_callbacks(markup)[0]
            with mock.patch.object(b.ACT, "_helper", return_value=(True, "started")) as hp:
                q, _ = self.press(yes)
            hp.assert_called_once_with("update", "b" * 40, timeout=30)
            self.assertIn("запущено", q.edit_message_text.await_args.args[0])
            q, _ = self.press("up:go:notasha")
            self.assertEqual(q.answer.await_args.args[0], "Неверная версия")
        with mock.patch.object(updater, "latest", side_effect=OSError("no network")):
            q, _ = self.press("up:check")
            self.assertIn("Не удалось проверить GitHub", q.edit_message_text.await_args.args[0])
        baks = [{"path": f"/opt/monitor_bot.bak-{i}", "mtime": 0, "size": 1000} for i in range(4)]
        with mock.patch.object(b.ACT, "_helper", return_value=(True, json.dumps(baks))):
            q, upd = self.press("up:prune")
            self.assertIn("Удалить 2 старых копий", upd.effective_message.reply_text.await_args.args[0])
        with mock.patch.object(b.ACT, "_helper", return_value=(True, json.dumps(baks[:2]))):
            q, _ = self.press("up:prune")
            self.assertIn("удалять нечего", q.answer.await_args.args[0])
        b.LATEST.clear()

    def test_report_update_once(self):
        b = self.bot
        sent = []

        async def fake_broadcast(bot, text, markup=None, silent=False, kind="alert", key=None):
            sent.append(text)
        res = {"ok": True, "sha": "b" * 40, "from": "a" * 40, "finished": 123.0, "notes": []}
        b.STATE.update_reported = None
        with mock.patch.object(updater, "last_result", return_value=res), mock.patch.object(b.settings_menu, "broadcast", fake_broadcast):
            asyncio.run(b.report_update(None))
            asyncio.run(b.report_update(None))
        self.assertEqual(len(sent), 1)
        self.assertIn("обновлён до bbbbbbb", sent[0])

    def test_kb_drops_none_buttons(self):
        b = self.bot
        long = "x" * 60
        m = b.kb([b.rbtn("🔄", f"rs:ovh:logs:ctr:{long}")], [b.Btn("ok", callback_data="status"), None])
        self.assertEqual([[x.text for x in r] for r in m.inline_keyboard], [["ok"]])
        self.assertNotIn("null", json.dumps(m.to_dict()))

    def test_error_handler_network_one_line(self):
        b = self.bot
        from telegram.error import BadRequest, NetworkError
        app = b.build_app()
        self.assertIn(b.on_error, app.error_handlers)
        with self.assertLogs("monitor_bot", "WARNING") as cm:
            asyncio.run(b.on_error(None, NS(error=NetworkError("Bad Gateway"))))
            asyncio.run(b.on_error(None, NS(error=BadRequest("Button_data_invalid"))))
        self.assertEqual(cm.records[0].levelname, "WARNING")
        self.assertIsNone(cm.records[0].exc_info)
        self.assertEqual(cm.records[1].levelname, "ERROR")
        self.assertIsNotNone(cm.records[1].exc_info)

    def test_menu_commands_registered(self):
        b = self.bot
        names = {n for n, _ in b.COMMANDS}
        app = b.build_app()
        handled = {c for h in app.handlers[0] for c in getattr(h, "commands", ())}
        self.assertTrue(names <= handled, names - handled)
        for n, d in b.COMMANDS:
            self.assertTrue(1 <= len(d) <= 256 and n.islower(), n)
        app2 = mock.MagicMock()
        app2.bot.set_my_commands = mock.AsyncMock()
        app2.bot.send_message = mock.AsyncMock()
        with mock.patch.object(checks, "check_reboot", return_value=None):
            asyncio.run(b.on_startup(app2))
        self.assertEqual(len(app2.bot.set_my_commands.await_args.args[0]), len(b.COMMANDS))

    def test_ban_flow(self):
        b = self.bot
        key = "brute:185.220.101.5"
        cbs = self.all_callbacks(b.alert_kb(key))
        self.assertIn("act:ban:185.220.101.5", cbs)
        q, upd = self.press("act:ban:2a00:1450:4001::7")                    # IPv6 с двоеточиями
        self.assertIn("2a00:1450:4001::7", upd.effective_message.reply_text.await_args.args[0])
        q, upd = self.press("act:ban:185.220.101.5")
        yes = self.all_callbacks(upd.effective_message.reply_text.await_args.kwargs["reply_markup"])[0]
        with mock.patch.object(b.ACT, "_helper", return_value=(False, "с этого IP сейчас открыта SSH-сессия, не блокирую")) as hp:
            q, _ = self.press(yes)
        hp.assert_called_once_with("ban-ip", "185.220.101.5", timeout=30)
        self.assertIn("SSH-сессия", q.edit_message_text.await_args.args[0])
        with mock.patch.object(b.ACT, "_helper", return_value=(True, '["185.220.101.5"]')):
            q, upd = self.press("act:banned")
        m = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
        self.assertEqual(self.all_callbacks(m), ["act:unban:185.220.101.5"])
        b.STATE.known_ips = ["80.94.95.4"]
        q, upd = self.press("act:ban:80.94.95.4")
        self.assertIn("раньше был успешный вход", upd.effective_message.reply_text.await_args.args[0])
        q, upd = self.press("act:ban:10.1.1.1")
        self.assertIn("Локальные адреса", upd.effective_message.reply_text.await_args.args[0])
        b.STATE.known_ips = []

    def test_net_button(self):
        b = self.bot
        with mock.patch.object(network, "net_text", return_value="🌐 <b>Сеть и диск</b>"):
            q, upd = self.press("net")
            self.assertIn("Сеть и диск", upd.effective_message.reply_text.await_args.args[0])
            q, _ = self.press("net:r")
            q.edit_message_text.assert_awaited()
        self.assertIn("net", self.all_callbacks(b.status_kb()))

    def test_stranger_blocked(self):
        b = self.bot
        b.S.reset()
        q, _ = self.press("th:cpu:-5", chat=7)
        self.assertEqual(b.CFG["thresholds"]["cpu"], 90)
        q.edit_message_text.assert_not_awaited()

    def test_reschedule_real(self):
        b = self.bot
        app = b.build_app()
        b.S.set("daily_summary", "09:00")
        b.reschedule(app)
        names = sorted(j.name for j in app.job_queue.jobs() if not j.removed)
        self.assertIn("summary", names)
        self.assertIn("monitor", names)
        b.S.reset()


class OffsiteTest(unittest.TestCase):
    """Этап 13: копии на ПК и проверка, что копии читаются."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.conf = self.dir / "config.yaml"
        self.conf.write_text("token: x\n")
        (self.dir / "state.json").write_text("{}")
        history.History(self.dir / "metrics.db").record(fake_sample(10, 20, 30, 0, 0), T0)

    def test_offsite_alert(self):
        st, now = checks.AlertState(), time.time()
        cfg = {"backup_alerts": True, "offsite_max_age_h": 72}
        never = backups.evaluate(cfg, st, now, None, lambda n: [], offsite_fn=lambda: None)
        self.assertNotIn("bak:pc", never)                       # ПК ещё не настроен — не шумим
        old = backups.evaluate(cfg, st, now, None, lambda n: [], offsite_fn=lambda: {"ts": now - 80 * 3600})
        self.assertIn("уже 80 ч", old["bak:pc"])
        fresh = backups.evaluate(cfg, st, now, None, lambda n: [], offsite_fn=lambda: {"ts": now - 3600})
        self.assertIsNone(fresh["bak:pc"])
        cfg["offsite_max_age_h"] = None
        self.assertNotIn("bak:pc", backups.evaluate(cfg, st, now, None, lambda n: [], offsite_fn=lambda: {"ts": 0}))
        self.assertEqual(checks.key_label("bak:pc"), "копии на ПК")

    def test_offsite_status_file(self):
        f = self.dir / "status.json"
        self.assertIsNone(backups.offsite_status(f))
        f.write_text('{"ts": 5, "files": [{"name": "a"}], "bytes": 2048}')
        self.assertEqual(backups.offsite_status(f)["ts"], 5)
        text = backups.offsite_text({"offsite_max_age_h": 72}, 5 + 3600, lambda: backups.offsite_status(f))
        self.assertIn("✅ На ПК: забраны", text)
        self.assertIn("ещё ни разу", backups.offsite_text({}, 0, lambda: None))

    def test_verify_own(self):
        self.assertFalse(backups.verify_own(self.dir)["ok"])     # копий нет
        path, _, _ = backups.make_backup(self.conf, self.dir)
        r = backups.verify_own(self.dir)
        self.assertTrue(r["ok"], r)
        self.assertIn("история: 1 записей", r["note"])
        path.write_bytes(path.read_bytes()[:200])               # обрезанная копия
        r = backups.verify_own(self.dir)
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"])

    def test_verify_all_and_text(self):
        backups.make_backup(self.conf, self.dir)
        other = [{"label": "weather-bot", "path": "/var/backups/weather-bot", "name": "w.tar.gz", "size": 10,
                  "ok": False, "members": 0, "error": "EOFError: обрыв"}]
        res, err = backups.verify_all(self.dir, helper_fn=lambda *a, **k: (True, json.dumps(other)))
        self.assertIsNone(err)
        self.assertEqual([r["ok"] for r in res], [True, False])
        self.assertTrue(backups.verify_failed(res))
        text = backups.verify_text(res, err, "15.11 04:30")
        self.assertIn("✅ бот", text)
        self.assertIn("❌ /var/backups/weather-bot: EOFError", text)
        res, err = backups.verify_all(self.dir, helper_fn=lambda *a, **k: (False, "sudo: a password is required"))
        self.assertEqual(len(res), 1)
        self.assertIn("не проверены", backups.verify_text(res, err))


class HelperOffsiteTest(unittest.TestCase):
    def setUp(self):
        import gzip
        import tarfile
        self.h = load_helper()
        base = Path(tempfile.mkdtemp())
        own, w = base / "own", base / "weather-bot"
        own.mkdir()
        w.mkdir()
        good = own / "monitor-bot-2026-11-15_034500.tar.gz"
        with tarfile.open(good, "w:gz") as t:
            src = base / "f.txt"
            src.write_text("hello")
            t.add(src, arcname="config.yaml")
        (own / "junk.txt").write_text("не копия бота")
        self.bad = w / "weather-2026-11-15.tar.gz"
        self.bad.write_bytes(gzip.compress(b"x" * 5000)[:100])
        os.symlink("/etc/passwd", w / "zzz-link.tar.gz")         # ссылки помощник не трогает
        watch = base / "backup-watch"
        watch.write_text(f"{w} 26\n")
        self.h.OWN_BACKUPS, self.h.WATCH_FILE = str(own), str(watch)
        self.h.OFFSITE_DIR = str(base / "offsite")
        self.h.OFFSITE_STATUS = str(base / "offsite" / "status.json")

    def run_cmd(self, *argv):
        import io
        out = io.BytesIO()
        fake = NS(buffer=out, write=lambda s: out.write(s.encode()), flush=lambda: None)
        with mock.patch.object(sys, "stdout", fake), mock.patch.dict(os.environ, {"SSH_CONNECTION": "93.184.216.34 5 6 22"}):
            self.h.main(list(argv))
        return out.getvalue()

    def test_newest_copies(self):
        items = self.h.newest_copies()
        self.assertEqual([(i[0], i[2]) for i in items],
                         [("monitor-bot", "monitor-bot-2026-11-15_034500.tar.gz"),
                          ("weather-bot", "weather-2026-11-15.tar.gz")])

    def test_newest_copies_nopull(self):
        other = Path(self.h.WATCH_FILE).parent / "copies"
        other.mkdir()
        (other / "bot-2026-11-15.db").write_bytes(b"x")
        with open(self.h.WATCH_FILE, "a", encoding="utf-8") as f:
            f.write(f"{other} 30 nopull\n")
        self.assertEqual([(i[0], i[2]) for i in self.h.newest_copies()],
                         [("monitor-bot", "monitor-bot-2026-11-15_034500.tar.gz"),
                          ("weather-bot", "weather-2026-11-15.tar.gz")])
        self.assertEqual(self.h.watch_dirs()[-1], (str(other), 30.0))   # за свежестью бот следит

    def test_pull_stream(self):
        import hashlib
        import io
        import tarfile
        data = self.run_cmd("pull-stream")
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            names = t.getnames()
            sums = t.extractfile("SHA256SUMS").read().decode().split("\n")
            files = {n: t.extractfile(n).read() for n in names if n != "SHA256SUMS"}
        self.assertEqual(names, ["monitor-bot/monitor-bot-2026-11-15_034500.tar.gz",
                                 "weather-bot/weather-2026-11-15.tar.gz", "SHA256SUMS"])
        for line in filter(None, sums):
            digest, name = line.split("  ")
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(), digest)
        st = json.loads(Path(self.h.OFFSITE_STATUS).read_text())
        self.assertEqual(len(st["files"]), 2)
        self.assertEqual(st["client"], "93.184.216.34")
        self.assertEqual(os.stat(self.h.OFFSITE_STATUS).st_mode & 0o777, 0o644)

    def test_backup_verify(self):
        res = json.loads(self.run_cmd("backup-verify"))
        self.assertEqual([(r["label"], r["ok"]) for r in res], [("monitor-bot", True), ("weather-bot", False)])
        self.assertEqual(res[0]["members"], 1)
        self.assertTrue(res[1]["error"])

    def test_pull_stream_no_backups(self):
        self.h.OWN_BACKUPS, self.h.WATCH_FILE = "/nonexistent", "/nonexistent"
        with self.assertRaises(SystemExit):
            self.run_cmd("pull-stream")
        self.assertFalse(os.path.exists(self.h.OFFSITE_STATUS))


class OffsiteButtonsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_backup_view_and_buttons(self):
        b = self.bot
        b.S.reset()
        b.STATE.verify_last = {}
        text, markup = b.backup_view()
        self.assertIn("ещё не проверялись", text)
        self.assertIn("ещё ни разу", text)
        cbs = [x.callback_data for row in markup.inline_keyboard for x in row]
        self.assertIn("bk:verify", cbs)
        self.assertIn("bk:pc:168", cbs)
        self.assertTrue(all(len(c.encode()) <= 64 for c in cbs))
        press = BotButtonsTest.press.__get__(self)
        press("bk:pc:168")
        self.assertEqual(b.CFG["offsite_max_age_h"], 168)
        press("bk:pc:off")
        self.assertIsNone(b.CFG["offsite_max_age_h"])
        press("bk:vauto")
        self.assertFalse(b.CFG["verify_backups"])
        res = [{"path": "бот", "name": "a.tar.gz", "ok": True, "members": 3, "size": 10}]
        with mock.patch.object(b.backups, "verify_all", return_value=(res, None)):
            q, upd = press("bk:verify")
        self.assertIn("читается целиком", upd.effective_message.reply_text.call_args[0][0])
        self.assertIn("все копии читаются", b.verify_line())
        b.S.reset()
        b.STATE.verify_last = {}


class IncidentsTest(unittest.TestCase):
    """Этап 15: журнал инцидентов и недельный отчёт."""

    def setUp(self):
        import incidents
        self.m = incidents
        self.inc = incidents.Incidents(Path(tempfile.mkdtemp()) / "metrics.db")
        self.cfg = {"thresholds": {"duration_sec": 300}, "remind_min": 0, "tz": "UTC",
                    "quiet_hours": {"start": "00:00", "end": "23:59"}}

    def run_step(self, st, now, res):
        with mock.patch.object(checks, "oom_kills", return_value=None):
            return checks.step(self.cfg, st, now, res, None, self.inc)

    def test_step_records_even_in_quiet_hours(self):
        st = checks.AlertState()
        self.run_step(st, T0, results(cpu="CPU 99%"))
        self.assertEqual(self.inc.recent(), [])                  # ещё не дольше порога
        out = self.run_step(st, T0 + 400, results(cpu="CPU 99%"))
        self.assertEqual(out, [])                                # тихие часы: cpu не критичен, молчим
        rows = self.inc.recent()
        self.assertEqual([(r[0], r[2], r[3]) for r in rows], [("cpu", T0, None)])  # но в журнал попал
        self.run_step(st, T0 + 500, results(cpu="CPU 99%"))
        self.assertEqual(len(self.inc.recent()), 1)              # не дублируется
        self.run_step(st, T0 + 900, results())
        self.assertEqual(self.inc.recent()[0][3], T0 + 900)
        self.assertEqual(self.inc.open_keys(), set())

    def test_removed_key_closed_and_events(self):
        st = checks.AlertState()
        self.inc.open("svc:old", "служба old", T0)
        self.run_step(st, T0 + 60, results())
        self.assertEqual(self.inc.recent()[0][3], T0 + 60)       # ключ убрали из настроек — закрываем
        reopened = self.m.Incidents(self.inc.path)
        self.assertEqual(reopened.open_keys(), set())
        self.inc.event("log:w", "🔁 Контейнер w перезапустился", T0)
        self.inc.event(None, "💥 OOM killer убил процесс(ы): 1", T0 + 1)
        ev = self.inc.between(T0 - 10, T0 + 10, "event")
        self.assertEqual([self.m.event_kind(e[1]) for e in ev], ["перезапуски контейнеров", "OOM killer"])

    def test_open_survives_restart(self):
        self.inc.open("ctr:w", "контейнер w", T0)
        again = self.m.Incidents(self.inc.path)
        self.assertEqual(again.open_keys(), {"ctr:w"})
        again.open("ctr:w", "контейнер w", T0 + 5)
        self.assertEqual(len(again.recent()), 1)

    def test_incidents_text(self):
        self.assertIn("Пока пусто", self.m.incidents_text(self.inc, self.cfg, T0))
        self.inc.open("web:https://site.example", "не отвечает", T0 - 3 * 3600)
        self.inc.close("web:https://site.example", T0 - 3 * 3600 + 600)
        self.inc.open("ctr:weather-bot", "лежит", T0 - 1800)
        text = self.m.incidents_text(self.inc, self.cfg, T0)
        self.assertIn("🔴 weather-bot: с", text)
        self.assertIn("https://site.example: 10 мин", text)
        self.assertIn("За 7 дней: 2 инцидент(ов), простоя в сумме 40 мин", text)

    def test_weekly_text(self):
        cfg = dict(self.cfg, probes=["https://site.example", "tcp://db.example:5432"])
        self.inc.open("web:https://site.example", "x", T0 - 2 * 86400)
        self.inc.close("web:https://site.example", T0 - 2 * 86400 + 3024)  # 50,4 мин = 0,5% недели
        self.inc.open("cpu", "x", T0 - 10 * 86400)                          # прошлая неделя
        self.inc.close("cpu", T0 - 10 * 86400 + 600)
        self.inc.event(None, "🛡 Подбор пароля по SSH", T0 - 100)
        h = filled_history(TMP / "weekly.db")
        text = self.m.weekly_text(cfg, self.inc, h, T0, ["💾 Бэкапы: ok"])
        self.assertIn("Инцидентов: 1 (неделей раньше 1)", text)
        self.assertIn("https://site.example: 99.50%", text)
        self.assertIn("tcp://db.example:5432: 100%", text)
        self.assertIn("CPU в среднем", text)
        self.assertIn("подбор пароля по SSH — 1", text)
        self.assertTrue(text.endswith("💾 Бэкапы: ok"))
        empty = self.m.weekly_text(self.cfg, self.m.Incidents(Path(tempfile.mkdtemp()) / "m.db"), None, T0)
        self.assertIn("✅ Инцидентов не было", empty)


class WeeklyButtonsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_buttons(self):
        b = self.bot
        b.S.reset()
        press = BotButtonsTest.press.__get__(self)
        text, markup = b.summary_view()
        cbs = [x.callback_data for row in markup.inline_keyboard for x in row]
        self.assertIn("wk:now", cbs)
        self.assertIn("• 09:00", [x.text for row in markup.inline_keyboard for x in row])  # по умолчанию включён
        press("wk:time:off")
        self.assertIsNone(b.CFG["weekly_report"])
        press("wk:time:20:00")
        self.assertEqual(b.CFG["weekly_report"], "20:00")
        q, upd = press("inc")
        self.assertIn("Журнал инцидентов", upd.effective_message.reply_text.call_args[0][0])
        with mock.patch.object(b.ACT, "_helper", return_value=(True, '["185.220.101.5"]')), \
             mock.patch.object(b.history, "chart_png", return_value=b"png"):
            press("wk:now")
        self.ctx.bot.send_message.assert_called()
        sent = self.ctx.bot.send_message.call_args[0][1]
        self.assertIn("📅 <b>Неделя", sent)
        self.assertIn("Заблокировано IP ботом: 1", sent)
        self.ctx.bot.send_photo.assert_called()
        self.assertIn(("incidents", "📒 Журнал инцидентов"), b.COMMANDS)
        b.S.reset()


class AutobanTest(unittest.TestCase):
    """Этап 14: автобан при подборе пароля."""

    def state(self, *fails):
        st = checks.AlertState()
        st.ssh_failed = [[T0 - 60, ip, n] for ip, n in fails]
        return st

    def test_candidates(self):
        import security
        cfg = {"autoban": True, "autoban_threshold": 10, "autoban_whitelist": ["45.155.205.9"]}
        st = self.state(("185.220.101.5", 7), ("185.220.101.5", 5), ("91.240.118.7", 3),
                        ("80.94.95.3", 50), ("45.155.205.9", 40), ("10.0.0.5", 99))
        st.known_ips = ["80.94.95.3"]                       # с него уже входили — не трогаем
        self.assertEqual(security.autoban_candidates(cfg, st, T0), [("185.220.101.5", 12)])
        st.ssh_failed.append([T0 - 4000, "93.184.216.34", 100])  # старше часа
        self.assertEqual(len(security.autoban_candidates(cfg, st, T0)), 1)
        st.autoban_skip = {"185.220.101.5": T0 - 60}         # помощник недавно отказал
        self.assertEqual(security.autoban_candidates(cfg, st, T0), [])
        st.autoban_skip = {}
        st.autobans = {"185.220.101.5": T0 + 100}            # уже заблокирован
        self.assertEqual(security.autoban_candidates(cfg, st, T0), [])
        st.autobans = {}
        self.assertEqual(security.autoban_candidates(dict(cfg, autoban=False), st, T0), [])
        st.autobans = {"1.1.1.1": T0 - 1, "2.2.2.2": 0, "3.3.3.3": T0 + 10}
        self.assertEqual(security.expired_autobans(st, T0), ["1.1.1.1"])
        self.assertEqual(security.ban_duration_text(0), "навсегда")
        self.assertEqual(security.ban_duration_text(24), "на 24 ч")
        self.assertEqual(security.ban_duration_text(168), "на 7 дн.")


class AutobanBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def setUp(self):
        b = self.bot
        b.S.reset()
        self.saved = (b.STATE.ssh_failed, b.STATE.known_ips, b.STATE.autobans, b.STATE.autoban_skip,
                      b.STATE.ban_history, b.STATE.fail_ips)
        (b.STATE.ssh_failed, b.STATE.known_ips, b.STATE.autobans, b.STATE.autoban_skip,
         b.STATE.ban_history, b.STATE.fail_ips) = [], [], {}, {}, {}, {}

    def tearDown(self):
        b = self.bot
        (b.STATE.ssh_failed, b.STATE.known_ips, b.STATE.autobans, b.STATE.autoban_skip,
         b.STATE.ban_history, b.STATE.fail_ips) = self.saved
        b.S.reset()

    def test_slow_bruteforce_subnet_and_repeat(self):
        """Часть 4: медленный подбор (за час), подсеть /24, повторный бан — навсегда."""
        b = self.bot
        now = time.time()
        # 195.178.110.217: по 1 попытке в минуту — за 10 минут мало, за час 40
        b.STATE.ssh_failed = [[now - 60 * i, "195.178.110.217", 1] for i in range(40)]
        b.STATE.fail_ips = {"195.178.110.26": [110, now - 3000]}          # вчерашний сосед по подсети
        calls = []

        def helper(cmd, target, timeout=0):
            calls.append((cmd, target))
            return True, f"banned {target}"
        with mock.patch.object(b.ACT, "_helper", side_effect=helper):
            banned, _ = b.autoban_step(now)
        self.assertEqual(banned, [("195.178.110.217", 40), ("195.178.110.0/24", 2)])
        self.assertEqual(calls[-1], ("ban-ip", "195.178.110.0/24"))
        self.assertIn("подсеть 195.178.110.0/24", b.autoban_line("195.178.110.0/24", 2))
        self.assertIn("за час", b.autoban_line("195.178.110.217", 40))
        # подсеть уже в бане: отдельные IP из неё больше не баним
        b.STATE.ssh_failed = [[now - 30, "195.178.110.5", 30]]
        with mock.patch.object(b.ACT, "_helper", side_effect=helper):
            self.assertEqual(b.autoban_step(now + 60), ([], []))
        # бан истёк, подборщик вернулся — второй раз навсегда
        b.STATE.autobans = {}
        b.STATE.ssh_failed = [[now + 100, "91.240.118.7", 15]]
        b.STATE.ban_history["91.240.118.7"] = [1, now - 86400]
        with mock.patch.object(b.ACT, "_helper", side_effect=helper):
            b.autoban_step(now + 120)
        self.assertEqual(b.STATE.autobans["91.240.118.7"], 0)
        self.assertIn("навсегда (уже банили)", b.autoban_line("91.240.118.7", 15))

    def test_step(self):
        b = self.bot
        now = time.time()
        b.STATE.ssh_failed = [[now - 30, "185.220.101.5", 15], [now - 30, "91.240.118.7", 12],
                              [now - 30, "80.94.95.3", 11]]
        b.STATE.autobans = {"45.155.205.9": now - 5}

        def helper(cmd, ip, timeout=0):
            return {"185.220.101.5": (True, "banned 185.220.101.5"),
                    "91.240.118.7": (True, "already banned 91.240.118.7"),
                    "80.94.95.3": (False, "refused: this IP has an open SSH session"),
                    "45.155.205.9": (True, "unbanned 45.155.205.9")}[ip]
        with mock.patch.object(b.ACT, "_helper", side_effect=helper) as hp:
            banned, lifted = b.autoban_step(now)
        self.assertEqual(banned, [("185.220.101.5", 15)])
        self.assertEqual(lifted, ["45.155.205.9"])
        self.assertAlmostEqual(b.STATE.autobans["185.220.101.5"], now + 24 * 3600)
        self.assertNotIn("91.240.118.7", b.STATE.autobans)      # ручной бан остаётся постоянным
        self.assertIn("80.94.95.3", b.STATE.autoban_skip)
        self.assertEqual([c.args[0] for c in hp.call_args_list].count("ban-ip"), 3)
        with mock.patch.object(b.ACT, "_helper", side_effect=helper) as hp:
            self.assertEqual(b.autoban_step(now + 60), ([], []))  # повторно не трогаем
        hp.assert_not_called()

    def test_forever_and_buttons(self):
        b = self.bot
        now = time.time()
        b.S.set("autoban_hours", 0)
        b.STATE.ssh_failed = [[now - 30, "185.220.101.5", 15]]
        with mock.patch.object(b.ACT, "_helper", return_value=(True, "banned")):
            b.autoban_step(now)
        self.assertEqual(b.STATE.autobans["185.220.101.5"], 0)
        text, markup = b.security_view()
        self.assertIn("навсегда", text)
        cbs = [x.callback_data for row in markup.inline_keyboard for x in row]
        for c in ("sec:autoban", "abthr:5", "abh:168", "abh:0"):
            self.assertIn(c, cbs)
        press = BotButtonsTest.press.__get__(self)
        press("abthr:20")
        self.assertEqual(b.CFG["autoban_threshold"], 20)
        press("sec:autoban")
        self.assertFalse(b.CFG["autoban"])
        self.assertIn("Автобан: выкл", b.security_view()[0])


class MaintenanceTest(unittest.TestCase):
    """Этап 17: обслуживание и тихие часы 23:00–06:00."""

    def test_step_silent_and_planned(self):
        import incidents
        inc = incidents.Incidents(Path(tempfile.mkdtemp()) / "m.db")
        cfg = {"thresholds": {"duration_sec": 0}, "remind_min": 0, "tz": "UTC"}
        st = checks.AlertState()
        st.maint_until = T0 + 1800
        with mock.patch.object(checks, "oom_kills", return_value=None):
            out = checks.step(cfg, st, T0, results(**{"svc:ssh": "служба ssh не работает"}), None, inc)
            self.assertEqual(out, [])                            # даже критичный алерт молчит
            self.assertTrue(inc.recent()[0][1].startswith(checks.MAINT_MARK))
            out = checks.step(cfg, st, T0 + 1900, results(**{"svc:ssh": "служба ssh не работает"}), None, inc)
        self.assertEqual([a.kind for a in out], ["alert"])       # после обслуживания алерт приходит
        inc.close("svc:ssh", T0 + 2000)
        inc.open("cpu", "CPU 99%", T0 + 2100)
        inc.close("cpu", T0 + 2700)
        text = incidents.weekly_text(cfg, inc, None, T0 + 3000)
        self.assertIn("Инцидентов: 1 ", text)                    # плановый не считается
        self.assertIn("🔧 Во время обслуживания: 1", text)
        self.assertIn("(обслуживание)", incidents.incidents_text(inc, cfg, T0 + 3000))
        self.assertIn("простоя в сумме 10 мин", incidents.incidents_text(inc, cfg, T0 + 3000))

    def test_quiet_23_06(self):
        cfg = {"tz": "UTC", "quiet_hours": {"start": "23:00", "end": "06:00"}}
        from datetime import datetime, timezone
        ts = lambda h: datetime(2026, 11, 15, h, 30, tzinfo=timezone.utc).timestamp()
        self.assertTrue(checks.in_quiet_hours(cfg, ts(23)))
        self.assertTrue(checks.in_quiet_hours(cfg, ts(5)))
        self.assertFalse(checks.in_quiet_hours(cfg, ts(6)))


class MaintenanceBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_buttons(self):
        b = self.bot
        b.S.reset()
        _, markup = b.quiet_view()
        self.assertIn("quiet:23:00-06:00", [x.callback_data for row in markup.inline_keyboard for x in row])
        press = BotButtonsTest.press.__get__(self)
        press("quiet:23:00-06:00")
        self.assertEqual(b.CFG["quiet_hours"], {"start": "23:00", "end": "06:00"})
        cbs = [x.callback_data for row in b.alerts_kb().inline_keyboard for x in row]
        self.assertIn("mt:1800", cbs)
        press("mt:3600")
        self.assertTrue(b.STATE.in_maintenance(time.time()))
        self.assertIn("Идёт обслуживание", b.alerts_text())
        self.assertIn("mt:off", [x.callback_data for row in b.alerts_kb().inline_keyboard for x in row])
        press("mt:off")
        self.assertFalse(b.STATE.in_maintenance(time.time()))
        saved = b.STATE.since
        b.STATE.since = {"ctr:weather-bot": time.time()}
        self.assertIn("weather-bot", b.maint_end_text())
        b.STATE.since = saved
        self.assertIn("maint", [c for c, _ in b.COMMANDS])
        b.S.reset()


# ---------- исправления по ревью 2026-11-15 ----------

class ReviewFixesHelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()

    def code(self, *argv):
        with mock.patch("builtins.print"), self.assertRaises(SystemExit) as e:
            self.h.main(list(argv))
        return e.exception.code

    def test_docker_formats_match_bot(self):
        self.assertEqual(self.h.PS_FMT, checks.PS_FMT)
        self.assertEqual(self.h.INSPECT_FMT, checks.INSPECT_FMT)
        self.assertEqual(self.h.STATS_FMT, checks.STATS_FMT)

    def test_docker_allowlist(self):
        h = self.h
        with mock.patch.object(h.subprocess, "run") as run:
            for bad in (["run", "-v", "/:/host", "alpine"], ["ps", "-a", "--format", "{{json .}}"],
                        ["inspect", "--format", "{{.Config.Env}}", "w"], ["logs", "--tail", "30", "-f"],
                        ["logs", "--tail", "99999", "w"], ["restart", "--time=0"], ["exec", "w", "sh"],
                        ["inspect", "--format", h.INSPECT_FMT, "w;rm"]):
                self.assertEqual(self.code("docker", *bad), 2, bad)
            run.assert_not_called()
            run.return_value = mock.Mock(returncode=0, stdout=b"w\trunning\n", stderr=b"")
            with mock.patch.object(h.sys, "stdout", mock.Mock()), mock.patch.object(h.sys, "stderr", mock.Mock()):
                for good in (["ps", "-a", "--format", h.PS_FMT], ["stats", "--no-stream", "--format", h.STATS_FMT],
                             ["inspect", "--format", h.INSPECT_FMT, "weather-bot", "x"],
                             ["logs", "--tail", "30", "weather-bot"], ["logs", "--since", "1800000000", "w"],
                             ["restart", "weather-bot"]):
                    self.assertEqual(self.code("docker", *good), 0, good)
                    self.assertEqual(run.call_args.args[0], ["docker", *good])

    def test_kill_protects_packages_and_update(self):
        h = self.h
        child = subprocess.Popen(["sleep", "30"])
        self.addCleanup(child.kill)
        for comm in ("dpkg", "apt-get", "unattended-upgr", "containerd-shim", "systemd-udevd", "sshd-auth"):
            with mock.patch.object(h, "proc_name", return_value=comm), mock.patch.object(h.os, "kill") as k:
                self.assertEqual(self.code("kill", str(child.pid)), 2, comm)
                k.assert_not_called()
        real_open = open

        def fake_open(path, *a, **kw):
            if str(path).endswith("/cgroup"):
                return io.StringIO("0::/system.slice/monitor-bot-update-abcdef1.service\n")
            return real_open(path, *a, **kw)
        with mock.patch("builtins.open", fake_open), mock.patch.object(h.os, "kill") as k:
            self.assertEqual(self.code("kill", str(child.pid)), 2)
            k.assert_not_called()

    def test_check_in_main(self):
        h = self.h
        h.check_in_main("a" * 40, api_fn=lambda p: {"status": "behind"})
        h.check_in_main("a" * 40, api_fn=lambda p: {"status": "identical"})
        for st in ("diverged", "ahead", None):
            with self.assertRaises(RuntimeError):
                h.check_in_main("a" * 40, api_fn=lambda p, st=st: {"status": st})

    def test_update_refuses_commit_outside_main(self):
        h = self.h
        base = Path(tempfile.mkdtemp())
        with mock.patch.object(h, "RESULT_FILE", str(base / "res.json")), \
             mock.patch.object(h, "LOCK_FILE", str(base / "lock")), \
             mock.patch.object(h, "check_ownership"), \
             mock.patch.object(h, "github_api", return_value={"status": "diverged"}), \
             mock.patch.object(h, "download") as dl:
            h.update_run("c" * 40)
        dl.assert_not_called()
        res = json.loads((base / "res.json").read_text())
        self.assertFalse(res["ok"])
        self.assertIn("не входит в ветку main", res["error"])

    def test_unsafe_paths(self):
        d = Path(tempfile.mkdtemp())
        (d / "bin").mkdir()
        (d / "bin" / "pip").write_text("x")
        if os.geteuid() == 0:
            os.chmod(d, 0o755)
            os.chmod(d / "bin", 0o755)
            os.chmod(d / "bin" / "pip", 0o644)
            self.assertEqual(self.h.unsafe_paths(str(d)), [])
            os.chmod(d / "bin" / "pip", 0o666)
            self.assertEqual(self.h.unsafe_paths(str(d)), [str(d / "bin" / "pip")])
        else:
            self.assertIn(str(d), self.h.unsafe_paths(str(d)))  # владелец не root

    def test_pip_only_wheels(self):
        with mock.patch.object(self.h, "run") as run:
            self.h.pip_install("/x/requirements.txt")
        self.assertIn("--only-binary=:all:", run.call_args.args[0])

    def test_copy_code_does_not_follow_planted_symlink(self):
        h = self.h
        base = Path(tempfile.mkdtemp())
        src, dst = base / "src", base / "dst"
        src.mkdir()
        dst.mkdir()
        (src / "bot.py").write_text("new\n")
        target = base / "victim"
        target.write_text("secret\n")
        (dst / "bot.py").symlink_to(target)
        with mock.patch.object(h.os, "chown"):
            h.copy_code(str(src), str(dst), 0)
        self.assertEqual(target.read_text(), "secret\n")
        self.assertFalse((dst / "bot.py").is_symlink())
        self.assertEqual((dst / "bot.py").read_text(), "new\n")

    def test_hardlink_refused_without_protection(self):
        h = self.h
        d = Path(tempfile.mkdtemp())
        (d / "a").write_text("x")
        os.link(d / "a", d / "b")
        with mock.patch.object(h, "hardlinks_protected", return_value=False):
            with self.assertRaises(OSError):
                h.open_regular(str(d / "b"))
        with mock.patch.object(h, "hardlinks_protected", return_value=True):
            h.open_regular(str(d / "b")).close()

    def test_sshd_ports(self):
        h = self.h
        ss = ('LISTEN 0 128 0.0.0.0:2222 0.0.0.0:* users:(("sshd",pid=1,fd=3))\n'
              'LISTEN 0 128 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=2,fd=3))\n')

        def run(cmd, timeout=300):
            if cmd[0] == "ss" and "-tlnp" in cmd:
                return mock.Mock(returncode=0, stdout=ss, stderr="")
            if cmd[0] == "ss":
                return mock.Mock(returncode=0, stdout="0 0 5.1.1.1:2222 91.240.118.7:5000\n"
                                                      "0 0 5.1.1.1:80 80.94.95.3:4000\n", stderr="")
            if cmd[0] == "loginctl":
                return mock.Mock(returncode=1, stdout="", stderr="")
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(h, "run", run):
            self.assertEqual(h.sshd_ports(), {"2222"})
            self.assertEqual(h.ssh_peers(), {"91.240.118.7"})
        sock = mock.Mock(returncode=0, stdout="[::]:2200 (Stream)\n", stderr="")
        with mock.patch.object(h, "run", lambda cmd, timeout=300: sock if cmd[0] == "systemctl"
                               else mock.Mock(returncode=0, stdout="", stderr="")):
            self.assertEqual(h.sshd_ports(), {"2200"})


class ReviewFixesTest(unittest.TestCase):
    def test_ssh_username_injection(self):
        text = ("Invalid user x from 8.8.8.8 port 1 from 203.0.113.9 port 51000\n"
                "Failed password for invalid user x from 8.8.8.8 port 1 from 203.0.113.9 port 51000 ssh2\n")
        _, failed = security.parse_ssh(text)
        self.assertEqual(failed, {"203.0.113.9": 1})

    def test_ssh_preauth_key_bruteforce(self):
        """Пароли выключены: перебор ключами виден только как закрытие соединения до входа."""
        text = ("Connection closed by authenticating user root 202.165.25.8 port 36876 [preauth]\n"
                "Connection reset by authenticating user root 202.165.25.8 port 36880 [preauth]\n"
                "Disconnected from authenticating user root 202.165.25.8 port 36890 [preauth]\n"
                "Invalid user ubuntu from 202.165.25.8 port 36900\n"
                "Connection closed by invalid user ubuntu 202.165.25.8 port 36900 [preauth]\n"   # то же соединение
                "Failed publickey for root from 1.2.3.4 port 7 ssh2\n"
                "Connection closed by authenticating user root 1.2.3.4 port 7 [preauth]\n"      # то же соединение
                "Connection closed by invalid user x 8.8.8.8 port 1 203.0.113.9 port 51000 [preauth]\n"
                "Connection closed by 198.51.100.7 port 4243 [preauth]\n"                      # без имени — не считаем
                "Connection reset by 198.51.100.8 port 4244\n")
        _, failed = security.parse_ssh(text)
        self.assertEqual(failed, {"202.165.25.8": 4, "1.2.3.4": 1, "203.0.113.9": 1})

    def test_ssh_invalid_user_counted_once(self):
        text = ("Invalid user bob from 1.2.3.4 port 5\n"
                "Failed password for invalid user bob from 1.2.3.4 port 5 ssh2\n"
                "Failed password for invalid user bob from 1.2.3.4 port 5 ssh2\n"
                "Invalid user eve from 1.2.3.4 port 6\n")
        _, failed = security.parse_ssh(text)
        self.assertEqual(failed, {"1.2.3.4": 3})   # два пароля в одном соединении + одно без пароля

    def test_ssh_read_while_muted(self):
        cfg = {"ssh_alerts": True, "port_alerts": False, "update_alerts": False}
        st = checks.AlertState(ssh_checked=T0)
        text = ("Failed password for root from 1.1.1.1 port 1 ssh2\n"
                "Accepted publickey for root from 203.0.113.5 port 2 ssh2: ED25519 SHA256:x\n")
        out = security.events(cfg, st, T0 + 60, True, False, ssh_text_fn=lambda since: text)
        self.assertEqual([a.send for a in out], ["journal"])   # молчим, но в журнал запишем
        self.assertEqual(len(st.late), 1)                       # и скажем, когда тишина закончится
        self.assertEqual(st.ssh_failed[0][1:], ["1.1.1.1", 1])  # но попытки посчитаны (автобан работает)
        self.assertIn("203.0.113.5", st.known_ips)

    def test_known_ips_expire_for_autoban(self):
        st = checks.AlertState(known_ips=["80.94.95.3"], known_ip_at={"80.94.95.3": T0},
                               ssh_failed=[[T0 + 40 * 86400, "80.94.95.3", 50]])
        cfg = {"autoban_threshold": 10}
        self.assertEqual(security.autoban_candidates(cfg, st, T0 + 40 * 86400 + 10), [("80.94.95.3", 50)])
        st.known_ip_at["80.94.95.3"] = T0 + 39 * 86400
        self.assertEqual(security.autoban_candidates(cfg, st, T0 + 40 * 86400 + 10), [])

    def test_corrupt_state_kept_and_reported(self):
        p = TMP / "state_corrupt.json"
        p.write_text("{not json", encoding="utf-8")
        st = checks.AlertState.load(p)
        self.assertIn("повреждён", st.load_error)
        self.assertTrue((TMP / "state_corrupt.json.bad").exists())
        st.save()
        self.assertNotIn("load_error", json.loads(p.read_text()))
        self.assertEqual(checks.AlertState.load(p).load_error, "")

    def test_old_state_gets_known_ip_time(self):
        p = TMP / "state_old_ips.json"
        p.write_text(json.dumps({"known_ips": ["1.2.3.4"]}), encoding="utf-8")
        st = checks.AlertState.load(p)
        self.assertIn("1.2.3.4", st.known_ip_at)

    def test_save_from_threads(self):
        import threading
        st = checks.AlertState.load(TMP / "state_threads.json")
        errors = []

        def work(i):
            try:
                for j in range(30):
                    st.since[f"k{i}-{j}"] = j
                    st.save()
            except Exception as e:  # noqa: BLE001
                errors.append(e)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads((TMP / "state_threads.json").read_text())["since"]), 120)

    def test_seen_containers_forgotten_after_a_day(self):
        st = checks.AlertState(seen_containers=["keep", "tmp", "fixed"])
        cfg = {"containers": ["fixed"]}
        with mock.patch.object(checks, "container_states", return_value={"keep": "exited"}):
            self.assertEqual(checks.update_seen_containers(st, cfg, T0), [])
            self.assertEqual(checks.update_seen_containers(st, cfg, T0 + 86400), ["tmp"])
        self.assertEqual(st.seen_containers, ["keep", "fixed"])
        with mock.patch.object(checks, "container_states", return_value=None):  # docker недоступен
            self.assertEqual(checks.update_seen_containers(st, cfg, T0 + 10 * 86400), [])
        self.assertEqual(st.seen_containers, ["keep", "fixed"])

    def test_container_name_validation(self):
        self.assertTrue(checks.valid_container("weather-bot"))
        for bad in ("-f", "--follow", "", "a b", "a;b", "x" * 200, "имя"):
            self.assertFalse(checks.valid_container(bad), bad)
        with mock.patch.object(checks, "docker") as d:
            self.assertIsNone(checks.container_logs("--follow"))
            d.assert_not_called()

    def test_docker_via_helper_and_fallback(self):
        checks._docker_mode["direct_until"] = 0.0
        self.addCleanup(checks._docker_mode.update, {"direct_until": 0.0})
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            if cmd[0] == "sudo":
                return mock.Mock(returncode=2, stdout="unknown command\n", stderr="")
            return mock.Mock(returncode=0, stdout="w\trunning\n", stderr="")
        with mock.patch.object(checks, "docker_via_helper", side_effect=[True, False]), \
             mock.patch.object(checks.shutil, "which", return_value="/usr/bin/docker"), \
             mock.patch.object(checks.subprocess, "run", run):
            self.assertEqual(checks.container_states(), {"w": "running"})
        self.assertEqual(calls[0][:4], ["sudo", "-n", checks.HELPER, "docker"])
        self.assertEqual(calls[1][0], "docker")              # старый помощник: напрямую
        self.assertGreater(checks._docker_mode["direct_until"], time.time())

    def test_helper_repo(self):
        f = TMP / "update-repo"
        f.write_text("someone/fork\n")
        self.assertEqual(updater.helper_repo(f), "someone/fork")
        f.write_text("bad repo; rm\n")
        self.assertIsNone(updater.helper_repo(f))
        self.assertIsNone(updater.helper_repo(TMP / "no-such-file"))


class ReviewFixesBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_parse_duration_overflow(self):
        self.assertIsNone(self.bot.parse_duration("1e400d"))
        self.assertEqual(self.bot.parse_duration("2h"), 7200)

    def test_allowed_in_group(self):
        b = self.bot
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        self.assertTrue(b.allowed(upd))
        upd.effective_chat.id = 7
        self.assertFalse(b.allowed(upd))
        b.CFG["allowed_chats"] = [42, -100500]
        try:
            upd.effective_chat.id = -100500
            upd.effective_chat.type = "supergroup"
            upd.effective_user.id = 999
            self.assertFalse(b.allowed(upd))     # чужой участник группы
            upd.effective_user.id = 42
            self.assertTrue(b.allowed(upd))
        finally:
            b.CFG["allowed_chats"] = [42]

    def test_long_name_button_not_truncated(self):
        btn = self.bot.toggle_btn("x", "services", "a" * 80)
        self.assertEqual(btn.callback_data, "noop")
        self.assertEqual(self.bot.toggle_btn("x", "services", "cron").callback_data, "tg:services:cron")

    def test_failed_unban_is_retried_not_forgotten(self):
        b = self.bot
        saved = (dict(b.STATE.autobans), b.STATE.ssh_failed)
        self.addCleanup(lambda: (setattr(b.STATE, "autobans", saved[0]), setattr(b.STATE, "ssh_failed", saved[1])))
        now = time.time()
        b.STATE.autobans = {"45.155.205.9": now - 5}
        b.STATE.ssh_failed = []
        with mock.patch.object(b.ACT, "_helper", return_value=(False, "ufw failed")):
            banned, lifted = b.autoban_step(now)
        self.assertEqual(lifted, [])
        self.assertGreater(b.STATE.autobans["45.155.205.9"], now)   # повторим позже
        with mock.patch.object(b.ACT, "_helper", return_value=(False, "этот IP блокировал не бот")):
            b.autoban_step(now + 4000)
        self.assertNotIn("45.155.205.9", b.STATE.autobans)          # правила уже нет — забываем


class Part4Test(unittest.TestCase):
    """Часть 4: меньше шума от деплоя, перезагрузки и сбоев связи; честный недельный отчёт."""
    DEPLOY_FP = "SHA256:RRBViC4+Wqsi4RUOvklwpOd/6ztXeUWJoabjbmasyls"

    def test_deploy_login_and_restart_are_journal_only(self):
        cfg = {"ssh_alerts": True, "port_alerts": False, "update_alerts": False, "deploy_keys": [self.DEPLOY_FP],
               "containers": ["weather-bot"], "log_alerts": False}
        st = checks.AlertState(ssh_checked=T0, ctr_started={"weather-bot": "2026-11-15T13:12:00Z"})
        text = f"Accepted publickey for root from 172.200.165.147 port 61569 ssh2: ED25519 {self.DEPLOY_FP}\n"
        self.assertEqual(security.events(cfg, st, T0 + 60, False, False, ssh_text_fn=lambda s: text), [])
        self.assertNotIn("172.200.165.147", st.known_ips)       # не «новый IP» и не копится в своих
        self.assertEqual(st.deploy_at, T0 + 60)
        info = {"weather-bot": {"restarts": 0, "started": "2026-11-15T17:19:51.273824495Z", "health": ""}}
        out = checks.docker_events(cfg, st, T0 + 70, set(), False, False, info)
        self.assertEqual([(a.text[:8], a.send) for a in out], [("🚀 Деплой", "journal")])
        # без деплоя тот же перезапуск — обычный алерт
        info["weather-bot"]["started"] = "2026-11-15T18:00:00Z"
        out = checks.docker_events(cfg, st, T0 + 60 + checks.DEPLOY_WINDOW + 1, set(), False, False, info)
        self.assertEqual([a.send for a in out], ["loud"])
        self.assertIn("перезапустился", out[0].text)
        # чужой ключ — обычный вход с нового IP
        other = "Accepted publickey for root from 9.9.9.9 port 1 ssh2: ED25519 SHA256:other\n"
        st.ssh_checked = T0
        out = security.events(cfg, st, T0 + 5000, False, False, ssh_text_fn=lambda s: other)
        self.assertTrue(any("нового IP 9.9.9.9" in a.text for a in out))
        self.assertTrue(security.is_deploy({"deploy_nets": ["20.0.0.0/8"]}, "20.171.127.98", ""))

    def test_container_started_with_server_boot_is_silent(self):
        cfg = {"containers": ["w"], "log_alerts": False}
        boot = checks.docker_time("2026-11-15T12:47:00Z")
        st = checks.AlertState(boot_time=boot, ctr_started={"w": "2026-11-15T10:00:00Z"})
        info = {"w": {"restarts": 0, "started": "2026-11-15T12:47:40.5Z", "health": ""}}
        self.assertEqual(checks.docker_events(cfg, st, boot + 100, set(), False, False, info), [])
        self.assertEqual(st.ctr_started["w"], "2026-11-15T12:47:40.5Z")
        self.assertAlmostEqual(checks.docker_time("2026-11-15T12:47:40.5Z") - boot, 40.5)
        self.assertIsNone(checks.docker_time("t1"))

    def test_network_errors_in_logs_are_quiet(self):
        cfg = {"containers": ["w"], "log_check_min": 1}
        st = checks.AlertState()
        info = {"w": {"restarts": 0, "started": "s", "health": ""}}
        net = "ERROR:root:ошибка рассылки\nTraceback (most recent call last):\ntelegram.error.TimedOut: Timed out\n"
        checks.docker_events(cfg, st, T0, set(), False, False, info, lambda n, s: "")
        out = checks.docker_events(cfg, st, T0 + 60, set(), False, False, info, lambda n, s: net)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].text.startswith("🌐 Сетевые ошибки в логах w"))
        self.assertEqual(out[0].send, "quiet")
        # бот сам только что терял связь — ошибки рядом по времени тоже считаем сбоем связи
        st.net_fail_at = T0 + 1000
        out = checks.docker_events(cfg, st, T0 + 1100, set(), False, False, info, lambda n, s: "ERROR x")
        self.assertIn("связь пропадала", out[0].text)
        st.net_fail_at = 0
        out = checks.docker_events(cfg, st, T0 + 2200, set(), False, False, info, lambda n, s: "ERROR x")
        self.assertTrue(out[0].text.startswith("⚠️ Ошибки в логах"))
        import incidents
        self.assertEqual(incidents.event_kind("🌐 Сетевые ошибки"), "сбои связи")

    def test_logs_checked_every_5_min_by_default(self):
        cfg = {"containers": ["w"]}
        st = checks.AlertState()
        info = {"w": {"restarts": 0, "started": "s", "health": ""}}
        seen = []

        def logs(n, since):
            seen.append(since)
            return ""
        for i in range(11):
            checks.docker_events(cfg, st, T0 + 60 * i, set(), False, False, info, logs)
        self.assertEqual(seen, [T0, T0 + 300])                   # с первого просмотра ничего не теряется

    def test_docker_poll_cache(self):
        self.addCleanup(checks._poll.update, {"ts": 0.0, "unsupported_until": 0.0})
        payload = json.dumps({"ps": "w\trunning\nx\texited\n",
                              "inspect": "/w\t1\t2026-11-15T07:00:00Z\thealthy\t\n/x\t0\t2026-11-14T07:00:00Z\t\t\n"})
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout=payload, stderr="")
        with mock.patch.object(checks, "docker_via_helper", return_value=True), \
             mock.patch.object(checks.subprocess, "run", run):
            self.assertTrue(checks.docker_poll())
            self.assertEqual(checks.container_states(), {"w": "running", "x": "exited"})
            self.assertEqual(checks.container_info(["w", "nope"])["w"]["restarts"], 1)
            self.assertNotIn("nope", checks.container_info(["w", "nope"]))
        self.assertEqual(calls, [["sudo", "-n", checks.HELPER, "docker-poll"]])   # один вызов на всё
        # старый помощник без docker-poll: обычные вызовы, повтор не раньше чем через 10 минут
        with mock.patch.object(checks, "docker_via_helper", return_value=True), \
             mock.patch.object(checks.subprocess, "run",
                               return_value=mock.Mock(returncode=2, stdout="unknown command\n", stderr="")):
            self.assertFalse(checks.docker_poll())
        self.assertGreater(checks._poll["unsupported_until"], time.time())
        self.assertIsNone(checks._poll_fresh())

    def test_helper_net_ban_and_poll(self):
        h = load_helper()
        self.assertEqual(str(h.parse_ip("195.178.110.0/24")), "195.178.110.0/24")
        for bad in ("195.178.0.0/16", "195.178.110.1/24", "10.0.0.0/24", "2001:db8::/64"):
            with self.assertRaises(SystemExit):
                with mock.patch("sys.stdout", io.StringIO()):
                    h.parse_ip(bad)
        net = h.parse_ip("195.178.110.0/24")
        self.assertTrue(h.covers_peer(net, {"195.178.110.9"}))
        self.assertFalse(h.covers_peer(net, {"198.51.100.109"}))
        self.assertTrue(h.covers_peer(h.parse_ip("8.8.8.8"), {"8.8.8.8"}))
        ps = mock.Mock(returncode=0, stdout="w\trunning\nbad name\texited\n", stderr="")
        insp = mock.Mock(returncode=0, stdout="/w\t0\tx\t\t\n", stderr="")
        prt = mock.Mock(returncode=0, stdout="w\t0.0.0.0:8080->80/tcp\n", stderr="")
        out = io.StringIO()
        with mock.patch.object(h.subprocess, "run", side_effect=[ps, insp, prt]) as run, \
             mock.patch("sys.stdout", out):
            h.docker_poll()
        self.assertEqual(run.call_args_list[1].args[0], ["docker", "inspect", "--format", h.INSPECT_FMT, "w"])
        self.assertEqual(run.call_args_list[2].args[0], ["docker", "ps", "--format", h.PORTS_FMT])
        self.assertEqual(json.loads(out.getvalue())["inspect"], "/w\t0\tx\t\t\n")
        self.assertEqual(json.loads(out.getvalue())["ports"], "w\t0.0.0.0:8080->80/tcp\n")
        self.assertEqual(h.PORTS_FMT, checks.PORTS_FMT)

    def test_weekly_partial_period_and_deploys(self):
        import incidents
        inc = incidents.Incidents(Path(tempfile.mkdtemp()) / "m.db")
        h = history.History(Path(tempfile.mkdtemp()) / "h.db")
        h.record(fake_sample(5, 40, 50, 1000, 1000), T0 - 23 * 3600)
        h.record(fake_sample(5, 40, 50, 2000, 2000), T0 - 60)
        inc.event("deploy:w", "🚀 Деплой: w перезапущен с новой версией", T0 - 3600)
        inc.event("autoban", "🚫 Автобан: 1.2.3.4", T0 - 3600)
        cfg = {"tz": "UTC", "probes": ["https://site.example"]}
        inc.open("web:https://site.example", "x", T0 - 4 * 3600)
        inc.close("web:https://site.example", T0 - 4 * 3600 + 828)        # 13,8 мин из 23 ч = 1%
        text = incidents.weekly_text(cfg, inc, h, T0)
        self.assertIn("Данные только с", text)
        self.assertIn("23 ч", text)
        self.assertIn("site.example: 99.00%", text)
        self.assertIn("🗒 События: автобан IP — 1", text)
        self.assertIn("🚀 Плановое: деплои — 1", text)

    def test_ssh_stats_and_week_lines(self):
        st = checks.AlertState(autobans={"195.178.110.0/24": 0})
        security.record_failures(st, {"195.178.110.26": 60, "80.94.92.179": 30}, T0)
        security.record_failures(st, {"195.178.110.217": 40}, T0 + 3600)
        self.assertEqual(st.fail_ips["195.178.110.26"], [60, T0])
        lines = security.ssh_week_lines(st, T0 + 7200)
        self.assertIn("130 попыток с 3 IP", lines[0])
        self.assertIn("195.178.110.0/24 (100)", lines[0])
        self.assertIn("подсетей: 1", lines[1])
        security.record_failures(st, {}, T0 + 2 * 86400)
        self.assertEqual(st.fail_ips, {})                              # старше суток забываются

    def test_backup_folder_grace(self):
        st = checks.AlertState()
        cfg = {"backup_alerts": True, "offsite_max_age_h": None}

        def watched(now):
            return [{"path": "/var/backups/new", "max_age_h": 26, "exists": True, "newest": None}]
        self.assertIsNone(backups.evaluate(cfg, st, T0, None, watched)["bak:/var/backups/new"])
        self.assertIn("нет ни одной",
                      backups.evaluate(cfg, st, T0 + 27 * 3600, None, watched)["bak:/var/backups/new"])

    def test_new_settings_defaults(self):
        s = Settings(CONF)
        self.assertEqual((s.cfg["autoban_hour_threshold"], s.cfg["autoban_net_ips"], s.cfg["log_check_min"]),
                         (20, 2, 5))
        self.assertTrue(s.cfg["autoban_repeat_forever"])
        self.assertEqual(s.cfg["deploy_keys"], [])


APT_LIST = """Listing...
openssl/noble-updates,noble-security 3.0.13-0ubuntu3.5 amd64 [upgradable from: 3.0.13-0ubuntu3.4]
vim/noble-updates 2:9.1.0016-1ubuntu7.9 amd64 [upgradable from: 2:9.1.0016-1ubuntu7.8]
libc6/noble-security 2.39-0ubuntu8.6 amd64 [upgradable from: 2.39-0ubuntu8.5]
"""


class PackageUpdatesTest(unittest.TestCase):
    """Список обновлений пакетов, установка через помощник, отчёт о результате."""

    def test_parse(self):
        pk = pkgupdates.parse(APT_LIST)
        self.assertEqual([p.name for p in pk], ["libc6", "openssl", "vim"])  # сначала безопасность
        self.assertEqual([p.security for p in pk], [True, True, False])
        self.assertEqual(pk[1].old, "3.0.13-0ubuntu3.4")
        self.assertEqual(pk[2].new, "2:9.1.0016-1ubuntu7.9")
        self.assertEqual(pkgupdates.pkg_line(pk[1]), "🛡 openssl 3.0.13-0ubuntu3.4 → 3.0.13-0ubuntu3.5")

    def test_view_lines(self):
        self.assertIn("apt", pkgupdates.view_lines(None)[0])
        self.assertEqual(pkgupdates.view_lines([]), ["✅ Все пакеты обновлены"])
        only_phased = [pkgupdates.Pkg("libsqlite3-0", "2", "1", "resolute-updates", "phased")]
        lines = pkgupdates.view_lines(only_phased)
        self.assertEqual(lines[:2], ["✅ Все пакеты обновлены", "⏸ libsqlite3-0 1 → 2"])
        self.assertEqual(pkgupdates.pkg_line(pkgupdates.from_agent([{"name": "vim"}])[0]), "• vim")
        many = [pkgupdates.Pkg(f"p{i:02}", "2", "1", "noble-updates") for i in range(pkgupdates.LIST_MAX + 5)]
        lines = pkgupdates.view_lines(many)
        self.assertEqual(lines[0], f"Доступно обновлений: {len(many)}, из них безопасности: 0")
        self.assertEqual(lines[-1], "…и ещё 5")
        self.assertEqual(len(lines), pkgupdates.LIST_MAX + 2)

    def test_result_text(self):
        t = pkgupdates.result_text({"mode": "security", "ok": True, "upgraded": ["openssl", "libc6"],
                                    "restarted": ["cron.service"], "reboot_required": True,
                                    "reboot_pkgs": ["linux-image-generic"]})
        self.assertIn("✅ Установлены обновления безопасности: 2 пак. (openssl, libc6)", t)
        self.assertIn("Перезапущены службы: cron.service", t)
        self.assertIn("♻️ Нужна перезагрузка сервера (linux-image-generic)", t)
        t = pkgupdates.result_text({"mode": "all", "ok": False, "error": "apt-get exit 100",
                                    "upgraded": [], "left": ["vim"], "log_tail": "E: Broken"})
        self.assertIn("❌ Установка (все обновления) не удалась: apt-get exit 100", t)
        self.assertIn("Остались без обновления: 1 (vim)", t)
        self.assertIn("E: Broken", t)
        t = pkgupdates.result_text({"mode": "all", "ok": True, "upgraded": []})
        self.assertIn("новых версий не было", t)

    def test_phased_and_kept(self):
        sim = ("Calculating upgrade...\nThe following upgrades have been deferred due to phasing:\n"
               "  distro-info python3-distro-info\nThe following packages have been kept back:\n"
               "  linux-generic\n0 upgraded, 0 newly installed, 0 to remove and 3 not upgraded.\n")
        self.assertEqual(pkgupdates.parse_held(sim), {"distro-info": "phased", "python3-distro-info": "phased",
                                                      "linux-generic": "kept"})
        pk = pkgupdates.parse(APT_LIST + "distro-info/resolute-updates 1.15ubuntu0.1 amd64 [upgradable from: 1.15]\n")
        for p in pk:
            p.held = pkgupdates.parse_held(sim).get(p.name, "")
        self.assertEqual([p.name for p in pkgupdates.installable(pk, "all")], ["libc6", "openssl", "vim"])
        lines = pkgupdates.view_lines(pk)
        self.assertIn("⏸ distro-info 1.15 → 1.15ubuntu0.1", lines)
        self.assertTrue(any("поэтапно" in ln for ln in lines))
        t = pkgupdates.result_text({"mode": "all", "ok": True, "upgraded": [], "left": ["distro-info", "vim"],
                                    "phased": ["distro-info"]})
        self.assertIn("⏸ Отложены Ubuntu (поэтапный выпуск, придут позже): 1 (distro-info)", t)
        self.assertIn("Остались без обновления: 1 (vim)", t)

    def test_status_lines(self):
        pk = pkgupdates.parse(APT_LIST)
        pk[2].held = "phased"
        with mock.patch.object(pkgupdates, "upgradable", return_value=pk) as up, \
                mock.patch.dict(pkgupdates._CACHE, {"t": 0.0, "pkgs": None}):
            self.assertEqual(pkgupdates.status_lines(),
                             ["📦 Обновления: 3 (🛡 безопасности: 2, ⏸ отложено: 1)"])
            pkgupdates._CACHE.update(t=time.time(), pkgs=pk)
            pkgupdates.status_lines()
            up.assert_called_once()                              # второй раз из кэша
            pkgupdates._CACHE.update(t=time.time(), pkgs=[])
            self.assertEqual(pkgupdates.status_lines(), ["📦 Обновления: нет"])
            pkgupdates.invalidate()
            up.return_value = None
            self.assertEqual(pkgupdates.status_lines(), [])     # apt недоступен — строки нет

    def test_last_result_and_reboot(self):
        f = TMP / "apt-result.json"
        self.assertIsNone(pkgupdates.last_result(f))
        f.write_text("[1]")
        self.assertIsNone(pkgupdates.last_result(f))
        f.write_text('{"ok": true}')
        self.assertEqual(pkgupdates.last_result(f), {"ok": True})
        with mock.patch.object(pkgupdates, "REBOOT_FILE", TMP / "no-reboot"):
            self.assertIsNone(pkgupdates.reboot_info())
        (TMP / "reboot-required").write_text("")
        (TMP / "reboot-required.pkgs").write_text("linux-base\nlinux-base\n")
        with mock.patch.object(pkgupdates, "REBOOT_FILE", TMP / "reboot-required"), \
             mock.patch.object(pkgupdates, "REBOOT_PKGS", TMP / "reboot-required.pkgs"):
            self.assertEqual(pkgupdates.reboot_info(), ["linux-base"])


class HelperReview1202Test(unittest.TestCase):
    """Ревью 02.12: откат зависимостей по pip freeze, запуск *-run только через systemd-run, зависший замок."""

    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()

    def code(self, *argv):
        with mock.patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit) as e:
            self.h.main(list(argv))
        return e.exception.code

    def test_run_commands_refuse_direct_sudo(self):
        h = self.h
        with mock.patch.dict(h.os.environ, {"SUDO_USER": "monitor"}), \
             mock.patch.object(h, "update_run") as ur, mock.patch.object(h, "apt_upgrade_run") as ar:
            self.assertEqual(self.code("update-run", "b" * 40), 2)
            self.assertEqual(self.code("apt-upgrade-run", "all"), 2)
        ur.assert_not_called()
        ar.assert_not_called()
        env = {k: v for k, v in h.os.environ.items() if k != "SUDO_USER"}
        with mock.patch.dict(h.os.environ, env, clear=True), mock.patch.object(h, "apt_upgrade_run") as ar:
            h.main(["apt-upgrade-run", "all"])   # из systemd-run SUDO_USER нет
        ar.assert_called_once_with("all")

    def test_stale_lock_is_taken_over(self):
        h = self.h
        d = Path(tempfile.mkdtemp(dir=TMP))
        lock = d / "lock"
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        lock.write_text(str(child.pid))          # процесс убит, замок остался
        self.assertFalse(h.lock_busy(str(lock)))
        self.assertFalse(lock.exists())
        lock.write_text(str(os.getpid()))        # живой процесс
        self.assertTrue(h.lock_busy(str(lock)))
        self.assertIsNone(h.take_lock(str(lock), 0o600))
        lock.write_text("")                      # замок старого помощника — не трогаем
        self.assertTrue(h.lock_busy(str(lock)))
        lock.write_text(str(child.pid))
        fd = h.take_lock(str(lock), 0o600)
        self.assertIsNotNone(fd)
        os.close(fd)
        self.assertEqual(lock.read_text(), str(os.getpid()))

    def test_pip_freeze_lines(self):
        h = self.h
        out = "psutil==7.2.2\n-e git+https://x#egg=y\n# comment\nPyYAML==6.0.4\n"
        with mock.patch.object(h, "run", return_value=mock.Mock(returncode=0, stdout=out)):
            self.assertEqual(h.pip_freeze(), "psutil==7.2.2\nPyYAML==6.0.4\n")
        with mock.patch.object(h, "run", return_value=mock.Mock(returncode=1, stdout="")):
            self.assertIsNone(h.pip_freeze())

    def test_rollback_restores_frozen_versions(self):
        h = self.h
        base = Path(tempfile.mkdtemp(dir=TMP))
        app = base / "monitor_bot"
        for root, req in ((app, "psutil>=7.2\n"), (base / "dl" / "src", "psutil>=7.3\n")):
            (root / "tests").mkdir(parents=True)
            (root / "deploy").mkdir()
            (root / "bot.py").write_text("x\n")
            (root / "requirements.txt").write_text(req)
        (app / "venv").mkdir()
        installs = []

        def pip_install(req):
            installs.append((req, Path(req).read_text()))
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(h, "APP_DIR", str(app)), mock.patch.object(h, "RESULT_FILE", str(base / "res.json")), \
             mock.patch.object(h, "LOCK_FILE", str(base / "lock")), mock.patch.object(h, "NOT_AUTO", ()), \
             mock.patch.object(h, "download", return_value=str(base / "dl" / "src")), \
             mock.patch.object(h, "check_ownership"), mock.patch.object(h, "check_in_main"), \
             mock.patch.object(h.os, "chown"), mock.patch.object(h, "gid", return_value=0), \
             mock.patch.object(h.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="", stderr="OK")), \
             mock.patch.object(h, "pip_freeze", return_value="psutil==7.2.2\n"), \
             mock.patch.object(h, "pip_install", side_effect=pip_install), \
             mock.patch.object(h, "healthy_after_restart", side_effect=[(False, "failed"), (True, "active")]):
            h.update_run("b" * 40)
        res = json.loads((base / "res.json").read_text())
        self.assertEqual(res["stage"], "rolled_back", res)
        self.assertEqual(installs[0][1], "psutil>=7.3\n")                   # обновление
        self.assertTrue(installs[1][0].endswith("requirements.lock"))      # откат — точные версии
        self.assertEqual(installs[1][1], "psutil==7.2.2\n")
        self.assertIn("зависимости возвращены", res["notes"])
        self.assertFalse((base / "lock").exists())


class HelperAptTest(unittest.TestCase):
    """Команды помощника apt-upgrade / apt-upgrade-run без настоящего apt."""

    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()

    def setUp(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        self.res, self.lock, self.log = d / "apt.json", d / "apt.lock", d / "apt.log"
        self.patches = [mock.patch.object(self.h, "APT_RESULT", str(self.res)),
                        mock.patch.object(self.h, "APT_LOCK", str(self.lock)),
                        mock.patch.object(self.h, "APT_LOG", str(self.log))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def fake_run(self, lists, apt_rc=0, apt_out="Setting up openssl\n"):
        """subprocess.run: apt list отдаёт lists по очереди, apt-get — apt_rc."""
        calls = []
        lists = list(lists)

        def run(cmd, **kw):
            calls.append(cmd)
            if cmd[:2] == ["apt", "list"]:
                return subprocess.CompletedProcess(cmd, 0, lists.pop(0), "")
            return subprocess.CompletedProcess(cmd, apt_rc, apt_out, "")
        return run, calls

    def test_upgradable(self):
        run, __ = self.fake_run([APT_LIST + "bad name/x 1 amd64\n"])
        with mock.patch.object(self.h.subprocess, "run", side_effect=run):
            pk = self.h.apt_upgradable()
        self.assertEqual(pk, {"openssl": ("3.0.13-0ubuntu3.5", True), "vim": ("2:9.1.0016-1ubuntu7.9", False),
                              "libc6": ("2.39-0ubuntu8.6", True)})

    def test_security_run(self):
        after = "Listing...\nvim/noble-updates 2:9.1.0016-1ubuntu7.9 amd64 [upgradable from: 1]\n"
        out = "Setting up openssl\nRestarting services...\n systemctl restart cron.service ssh.service\n"
        run, calls = self.fake_run([APT_LIST, after], apt_out=out)
        with mock.patch.object(self.h.subprocess, "run", side_effect=run):
            self.h.apt_upgrade_run("security")
        apt = [c for c in calls if c[0] == "apt-get"][0]
        self.assertEqual(apt[-4:], ["--only-upgrade", "--", "libc6", "openssl"])  # только безопасность
        self.assertIn("Dpkg::Options::=--force-confold", apt)
        res = json.loads(self.res.read_text())
        self.assertTrue(res["ok"])
        self.assertEqual(res["upgraded"], ["libc6", "openssl"])
        self.assertEqual(res["left"], [])
        self.assertEqual(res["restarted"], ["cron.service", "ssh.service"])
        self.assertFalse(self.lock.exists())                  # замок снят
        self.assertIn("Setting up openssl", self.log.read_text())

    def test_all_run_failure(self):
        run, calls = self.fake_run([APT_LIST, APT_LIST], apt_rc=100, apt_out="E: dpkg was interrupted\n")
        with mock.patch.object(self.h.subprocess, "run", side_effect=run):
            self.h.apt_upgrade_run("all")
        self.assertEqual([c for c in calls if c[0] == "apt-get"][0][-2:], ["--with-new-pkgs", "upgrade"])  # и ядра
        res = json.loads(self.res.read_text())
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "apt-get exit 100")
        self.assertEqual(res["upgraded"], [])
        self.assertEqual(sorted(res["left"]), ["libc6", "openssl", "vim"])
        self.assertIn("dpkg was interrupted", res["log_tail"])

    def test_nothing_to_do(self):
        run, calls = self.fake_run(["Listing...\nvim/noble-updates 2 amd64 [upgradable from: 1]\n"])
        with mock.patch.object(self.h.subprocess, "run", side_effect=run):
            self.h.apt_upgrade_run("security")
        self.assertFalse([c for c in calls if c[0] == "apt-get"])
        self.assertTrue(json.loads(self.res.read_text())["ok"])

    def test_refuses(self):
        for fn in (self.h.apt_upgrade, self.h.apt_upgrade_run):
            with self.assertRaises(SystemExit), mock.patch("sys.stdout", io.StringIO()):
                fn("everything; rm -rf /")
        self.lock.write_text("")
        with self.assertRaises(SystemExit), mock.patch("sys.stdout", io.StringIO()) as out, \
                mock.patch.object(self.h, "run") as r:
            self.h.apt_upgrade("all")
        r.assert_not_called()
        self.assertIn("already running", out.getvalue())
        with self.assertRaises(SystemExit), mock.patch("sys.stdout", io.StringIO()):
            self.h.main(["apt-upgrade"])                       # без режима — неизвестная команда

    def test_starts_in_own_unit(self):
        with mock.patch.object(self.h, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as r, \
                mock.patch("sys.stdout", io.StringIO()):
            self.h.apt_upgrade("security")
        cmd = r.call_args.args[0]
        self.assertEqual(cmd[0], "systemd-run")
        self.assertTrue(cmd[1].startswith("--unit=monitor-bot-apt-"))
        self.assertEqual(cmd[-2:], ["apt-upgrade-run", "security"])


class BotPackagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    press = BotButtonsTest.press
    all_callbacks = BotButtonsTest.all_callbacks

    def setUp(self):
        self.pk = pkgupdates.parse(APT_LIST)
        self.patches = [mock.patch.object(pkgupdates, "upgradable", side_effect=lambda: list(self.pk)),
                        mock.patch.object(pkgupdates, "LOCK_FILE", TMP / "no-apt-lock"),
                        mock.patch.object(pkgupdates, "REBOOT_FILE", TMP / "no-reboot")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_view_and_install(self):
        b = self.bot
        q, __ = self.press("pkg:view")
        text = q.edit_message_text.await_args.args[0]
        self.assertIn("Доступно обновлений: 3, из них безопасности: 2", text)
        self.assertIn("🛡 openssl", text)
        cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
        self.assertIn("pkg:go:security", cbs)
        self.assertIn("pkg:go:all", cbs)
        self.assertNotIn("act:reboot", cbs)
        q, upd = self.press("pkg:go:security")
        ask = upd.effective_message.reply_text.await_args
        self.assertIn("2 пак.", ask.args[0])
        self.assertIn("libc6, openssl", ask.args[0])
        yes = self.all_callbacks(ask.kwargs["reply_markup"])[0]
        with mock.patch.object(b.ACT, "_helper", return_value=(True, "started")) as hp:
            q, __ = self.press(yes)
        hp.assert_called_once_with("apt-upgrade", "security", timeout=30)
        self.assertIn("Установка обновлений запущена", q.edit_message_text.await_args.args[0])
        q, __ = self.press("pkg:go:rm")
        self.assertEqual(q.answer.await_args.args[0], "неизвестное действие")

    def test_nothing_or_busy(self):
        self.pk = [p for p in self.pk if not p.security]
        q, __ = self.press("pkg:go:security")
        self.assertEqual(q.answer.await_args.args[0], "Нечего устанавливать")
        lock = TMP / "apt-lock-busy"
        lock.write_text("")
        with mock.patch.object(pkgupdates, "LOCK_FILE", lock):
            q, __ = self.press("pkg:view")
            self.assertIn("идёт установка", q.edit_message_text.await_args.args[0])
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertFalse([c for c in cbs if c.startswith("pkg:go")])
        self.pk = []
        q, __ = self.press("pkg:view")
        self.assertIn("Все пакеты обновлены", q.edit_message_text.await_args.args[0])

    def test_only_phased_left(self):
        for p in self.pk:
            p.held = "" if p.security else "phased"
        self.pk = [p for p in self.pk if not p.security]
        q, __ = self.press("pkg:view")
        cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
        self.assertNotIn("pkg:go:all", cbs)                    # ставить нечего, кнопку не показываем
        self.assertIn("поэтапно", q.edit_message_text.await_args.args[0])
        q, __ = self.press("pkg:go:all")
        self.assertEqual(q.answer.await_args.args[0], "Нечего устанавливать")

    def test_report_marks_phased(self):
        b = self.bot
        f = TMP / "apt-report-phased.json"
        f.write_text(json.dumps({"mode": "all", "ok": True, "upgraded": [], "left": ["distro-info"],
                                 "finished": time.time()}))
        bot_api = mock.MagicMock()
        bot_api.send_message = mock.AsyncMock()
        b.STATE.apt_reported = 1.0
        with mock.patch.object(pkgupdates, "RESULT_FILE", f), mock.patch.object(b.STATE, "save"), \
                mock.patch.object(pkgupdates, "held", return_value={"distro-info": "phased"}):
            asyncio.run(b.report_apt(bot_api))
        self.assertIn("Отложены Ubuntu", bot_api.send_message.await_args.args[1])
        self.assertNotIn("Остались без обновления", bot_api.send_message.await_args.args[1])

    def test_refresh(self):
        with mock.patch.object(self.bot.ACT, "_helper", return_value=(False, "помощник на сервере не обновлён")) as hp:
            q, upd = self.press("pkg:refresh")
        hp.assert_called_once_with("apt-refresh", timeout=600)
        q.answer.assert_awaited()
        self.assertIn("Не удалось обновить списки", upd.effective_message.reply_text.await_args.args[0])

    def test_report_once(self):
        b = self.bot
        f = TMP / "apt-report.json"
        res = {"mode": "security", "ok": True, "upgraded": ["openssl"], "reboot_required": True,
               "finished": time.time()}
        f.write_text(json.dumps(res))
        bot_api = mock.MagicMock()
        bot_api.send_message = mock.AsyncMock()
        b.STATE.apt_reported = 1.0
        with mock.patch.object(pkgupdates, "RESULT_FILE", f), mock.patch.object(b.STATE, "save"):
            asyncio.run(b.report_apt(bot_api))
            asyncio.run(b.report_apt(bot_api))       # второй раз не шлём
        bot_api.send_message.assert_awaited_once()
        kw = bot_api.send_message.await_args
        self.assertIn("Установлены обновления безопасности: 1 пак. (openssl)", kw.args[1])
        self.assertIn("act:reboot", self.all_callbacks(kw.kwargs["reply_markup"]))
        # первый запуск новой версии бота: старый результат не присылаем
        res["finished"] = time.time() - 7200
        f.write_text(json.dumps(res))
        b.STATE.apt_reported = None
        bot_api.send_message.reset_mock()
        with mock.patch.object(pkgupdates, "RESULT_FILE", f), mock.patch.object(b.STATE, "save"):
            asyncio.run(b.report_apt(bot_api))
        bot_api.send_message.assert_not_awaited()
        self.assertEqual(b.STATE.apt_reported, res["finished"])




# ---------- Другие серверы (remote_servers) ----------

import remote  # noqa: E402
# Проверка порта SSH ходила бы в сеть: в тестах сервер «не принимает соединения», если не сказано иначе
REAL_SSH_PORT_OPEN = remote.ssh_port_open
remote.ssh_port_open = lambda srv, timeout=10: False

AGENT_DATA = {"v": 1, "host": "vps-1", "os": "Linux 7.0", "cpu": 12.0, "cpu_count": 4, "load": [0.1, 0.2, 0.3],
              "ram": {"total": 8 << 30, "used": 1 << 30, "percent": 12.5}, "swap": {"total": 0, "used": 0, "percent": 0},
              "disks": {"/": {"total": 70 << 30, "used": 3 << 30, "free": 67 << 30, "percent": 4.0}},
              "uptime": 3600, "reboot_required": False, "services": {"ssh": "running"},
              "containers": {"app": {"state": "running", "health": ""}}}


def load_agent():
    path = str(ROOT / "deploy" / "monitor-agent")
    loader = importlib.machinery.SourceFileLoader("monitor_agent", path)
    spec = importlib.util.spec_from_loader("monitor_agent", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class AgentReview1202Test(unittest.TestCase):
    """Ревью 02.12: pull-stream отдаёт только обычные файлы, apt ждёт освободившийся замок."""

    @classmethod
    def setUpClass(cls):
        cls.a = load_agent()

    def test_open_regular(self):
        a = self.a
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "f").write_bytes(b"x")
        with a.open_regular(str(d / "f")) as f:
            self.assertEqual(f.read(), b"x")
        os.symlink(d / "f", d / "sym")
        os.mkfifo(d / "fifo")
        for bad in ("sym", "fifo", "nope"):
            with self.assertRaises(OSError):
                a.open_regular(str(d / bad))
        os.link(d / "f", d / "hard")
        with mock.patch.object(a, "hardlinks_protected", return_value=False), self.assertRaises(OSError):
            a.open_regular(str(d / "hard"))
        with mock.patch.object(a, "hardlinks_protected", return_value=True), a.open_regular(str(d / "hard")) as f:
            self.assertEqual(f.read(), b"x")

    def test_pull_stream_skips_hardlink(self):
        import io
        import tarfile
        a = self.a
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "b-1.tar.gz").write_bytes(b"one")
        os.link(d / "b-1.tar.gz", d / "b-1.copy")
        watch = d / "watch"
        watch.write_text(f"{d} 26\n")
        buf = io.BytesIO()
        with mock.patch.object(a, "BACKUP_WATCH", str(watch)), mock.patch.object(a, "OFFSITE_STATUS", str(d / "o.json")), \
                mock.patch.object(a, "newest_copies", return_value=[("x", str(d), "b-1.tar.gz")]), \
                mock.patch.object(a, "hardlinks_protected", return_value=False):
            a.pull_stream(buf)
        buf.seek(0)
        with tarfile.open(fileobj=buf) as t:
            self.assertEqual(t.getnames(), ["SHA256SUMS"])

    def test_apt_waits_for_lock(self):
        a = self.a
        for mode in ("security", "all"):
            with mock.patch.object(a, "apt_running", return_value=False), \
                    mock.patch.object(a, "_run", return_value={"ok": True, "out": ""}) as run:
                a.apt_upgrade(mode)
            script = run.call_args_list[-1].args[0][-1]
            self.assertIn("apt-get -o DPkg::Lock::Timeout=300 update", script)
            if mode == "all":
                self.assertIn("-o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confold --with-new-pkgs upgrade", script)


class AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load_agent()

    def test_parse_cmd(self):
        a = self.a
        self.assertEqual(a.parse_cmd("status"), ([], None, []))
        self.assertEqual(a.parse_cmd("status ssh,docker"), (["ssh", "docker"], None, []))
        self.assertEqual(a.parse_cmd("status ssh,"), (["ssh"], None, []))
        self.assertEqual(a.parse_cmd("status ssh since=1795400000"), (["ssh"], 1795400000, []))
        self.assertEqual(a.parse_cmd("status since=5"), ([], 5, []))
        self.assertEqual(a.parse_cmd("status ssh,bot since=5 logs=bot"), (["ssh", "bot"], 5, ["bot"]))
        for bad in ("", "bash", "status ssh;id", "status a b", "status $(id)", "rm -rf /", "status ../x y",
                    "status since=1 since=2", "status since=-1", "status since=x", "status ssh since=1 z",
                    "status ssh logs=", "status ssh logs=a;id", "status ssh logs=a logs=b", "status since=1 ssh",
                    "status ssh logs=" + ",".join(f"s{i}" for i in range(11))):
            self.assertIsNone(a.parse_cmd(bad), bad)

    def test_main_refuses_other_commands(self):
        a = self.a
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "cat /etc/shadow"}), \
             mock.patch("sys.stdout", out):
            self.assertEqual(a.main(), 2)
        self.assertIn("not allowed", out.getvalue())

    def test_proc_parsers(self):
        a = self.a
        self.assertEqual(a.cpu_times("cpu  10 0 10 70 10 0 0 0 0 0\ncpu0 1 2 3"), (80, 100))
        m = a.meminfo("MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 250 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
        self.assertEqual(m["ram"]["percent"], 75.0)
        self.assertEqual(m["swap"]["percent"], 0.0)
        mnt = ("/dev/sda1 / ext4 rw 0 0\ntmpfs /run tmpfs rw 0 0\n/dev/sda15 /boot/efi vfat rw 0 0\n"
               "/dev/loop0 /snap/core/1 squashfs ro 0 0\noverlay /var/lib/docker/x overlay rw 0 0\n"
               "/dev/sdb1 /mnt/data\\040x ext4 rw 0 0\n")
        self.assertEqual(a.mounts(mnt), ["/", "/mnt/data x"])
        # bind mount того же диска (песочница systemd) — один диск
        self.assertEqual(a.mounts("/dev/sda1 /var ext4 rw 0 0\n/dev/sda1 / ext4 rw 0 0\n"
                                  "/dev/sda1 /opt/monitor_bot ext4 ro 0 0\n"), ["/"])

    def test_parse_stats(self):
        self.assertEqual(self.a.parse_stats("web\t0.15%\t260MiB / 3.7GiB\nbad\n"),
                         {"web": {"cpu": "0.15%", "mem": "260MiB"}})

    def test_parse_ps(self):
        a = self.a
        ps = "web\trunning\tUp 2 hours (healthy)\ndb\texited\tExited (1) 3 min ago\nq\trunning\tUp 1 min (unhealthy)\n"
        self.assertEqual(a.parse_ps(ps), {"web": {"state": "running", "health": "healthy"},
                                          "db": {"state": "exited", "health": ""},
                                          "q": {"state": "running", "health": "unhealthy"}})


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"thresholds": {"cpu": 90, "ram": 90, "disk": 90, "duration_sec": 300}, "remind_min": 0,
                    "tz": "Europe/Kyiv",
                    "remote_servers": [{"name": "ovh", "host": "203.0.113.5", "services": ["ssh"],
                                        "containers": ["app"]}]}
        self.st = checks.AlertState.load(TMP / f"rstate_{self._testMethodName}.json")
        remote.LAST.clear()
        remote.ERRORS.clear()

    def fetcher(self, data=None, err="Connection timed out"):
        return lambda *a: (data, "") if data is not None else (None, err)

    def test_servers_validated(self):
        cfg = {"remote_servers": [{"name": "ok", "host": "h.example"}, {"name": "bad name", "host": "h"},
                                  {"name": "x", "host": "-oProxyCommand=id"}, "junk", {"name": "y"}]}
        self.assertEqual([s["name"] for s in remote.servers(cfg)], ["ok"])

    def test_ssh_cmd_is_locked_down(self):
        srv = {"name": "ovh", "host": "203.0.113.5", "services": ["ssh", "bad;id", "docker"]}
        cmd = remote.ssh_cmd(srv, {}, Path("/var/lib/monitor_bot"))
        self.assertEqual(cmd[0], "ssh")
        self.assertIn("BatchMode=yes", cmd)
        self.assertIn("/var/lib/monitor_bot/remote_ed25519", [c.replace("\\", "/") for c in cmd])
        self.assertEqual(cmd[-2:], ["root@203.0.113.5", "status ssh,docker"])

    def test_results_from_agent(self):
        data = json.loads(json.dumps(AGENT_DATA))
        data["cpu"] = 97
        data["services"]["ssh"] = "failed"
        data["containers"]["app"] = {"state": "running", "health": "unhealthy"}
        data["reboot_required"] = True
        r = remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(data))
        self.assertIn("[ovh] ", r["ovh|cpu"])
        self.assertIsNone(r["ovh|ram"])
        self.assertIn("ssh", r["ovh|svc:ssh"])
        self.assertIn("healthcheck", r["ovh|ctr:app"])
        self.assertTrue(r["ovh|reboot_required"])
        self.assertIsNone(r["ovh|down"])
        self.assertIsNone(r["ovh|disk:/"])

    def test_remote_unhealthy_reason(self):
        """Агент v9 присылает вывод healthcheck — он попадает в алерт (alerts_bot пишет, что сломалось)."""
        data = json.loads(json.dumps(AGENT_DATA))
        data["containers"]["app"] = {"state": "running", "health": "unhealthy",
                                     "reason": "график не грузится: Чернігівобленерго"}
        r = remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(data))
        self.assertTrue(r["ovh|ctr:app"].endswith("(healthcheck): график не грузится: Чернігівобленерго"))

    def test_down_after_two_failures_keeps_old_problems(self):
        data = json.loads(json.dumps(AGENT_DATA))
        data["services"]["ssh"] = "failed"
        remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(data))
        r1 = remote.evaluate(self.cfg, self.st, T0 + 60, None, self.fetcher())
        self.assertIsNone(r1["ovh|down"])                 # одна неудача — ещё не тревога
        self.assertTrue(r1["ovh|svc:ssh"])                 # старая проблема не «выздоровела»
        r2 = remote.evaluate(self.cfg, self.st, T0 + 120, None, self.fetcher())
        self.assertIn("Connection timed out", r2["ovh|down"])
        r3 = remote.evaluate(self.cfg, self.st, T0 + 180, None, self.fetcher(AGENT_DATA))
        self.assertIsNone(r3["ovh|down"])
        self.assertIsNone(r3["ovh|svc:ssh"])
        self.assertEqual(self.st.remote_fails["ovh"], 0)

    def test_agent_down_but_server_up(self):
        remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(AGENT_DATA))
        up = lambda srv: True  # noqa: E731
        r1 = remote.evaluate(self.cfg, self.st, T0 + 60, None, self.fetcher(None, "Permission denied"), up)
        self.assertIsNone(r1["ovh|agent"])                # одна неудача — ещё не тревога
        r2 = remote.evaluate(self.cfg, self.st, T0 + 120, None, self.fetcher(None, "Permission denied"), up)
        self.assertIn("Агент не отвечает", r2["ovh|agent"])
        self.assertIn("Permission denied", r2["ovh|agent"])
        self.assertIsNone(r2["ovh|down"])
        # порт SSH тоже перестал отвечать — сервер недоступен целиком, тревога «агента» снимается
        r3 = remote.evaluate(self.cfg, self.st, T0 + 180, None, self.fetcher(), lambda srv: False)
        self.assertIn("недоступен целиком", r3["ovh|down"])
        self.assertNotIn("ovh|agent", r3)                 # закрывается молча, без «✅ Восстановлено: агент»
        r4 = remote.evaluate(self.cfg, self.st, T0 + 240, None, self.fetcher(AGENT_DATA), up)
        self.assertIsNone(r4["ovh|down"])
        self.assertIsNone(r4["ovh|agent"])
        self.assertTrue(checks.is_critical("ovh|agent"))
        self.assertTrue(checks.instant_keys("ovh|agent"))
        self.assertFalse(checks.is_critical("agent"))
        self.assertEqual(checks.key_label("ovh|agent"), "ovh · агент")
        self.assertEqual(checks.key_label("agent"), "агент")   # отчёт по другому серверу: без префикса
        self.assertEqual(checks.key_label("down"), "связь")

    def test_ssh_port_open_real_socket(self):
        import socket
        srv_sock = socket.socket()
        srv_sock.bind(("127.0.0.1", 0))
        srv_sock.listen(1)
        port = srv_sock.getsockname()[1]
        try:
            self.assertTrue(REAL_SSH_PORT_OPEN({"host": "127.0.0.1", "port": port}, timeout=2))
        finally:
            srv_sock.close()
        self.assertFalse(REAL_SSH_PORT_OPEN({"host": "127.0.0.1", "port": port}, timeout=2))

    def test_removed_server_forgotten(self):
        remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(AGENT_DATA))
        self.cfg["remote_servers"] = []
        remote.evaluate(self.cfg, self.st, T0 + 60, None, self.fetcher(AGENT_DATA))
        self.assertNotIn("ovh", self.st.remote_last)

    def test_step_alerts_carry_server_and_are_critical(self):
        self.assertTrue(checks.is_critical("ovh|down"))
        self.assertTrue(checks.is_critical("ovh|svc:ssh"))
        self.assertFalse(checks.is_critical("ovh|cpu"))
        self.assertFalse(checks.is_critical("down"))
        self.assertTrue(checks.instant_keys("ovh|ctr:app"))
        self.assertFalse(checks.instant_keys("ovh|cpu"))
        self.assertEqual(checks.key_label("ovh|svc:ssh"), "ovh · ssh")
        self.assertEqual(checks.key_label("ovh|down"), "ovh · связь")
        self.cfg["quiet_hours"] = {"start": "00:00", "end": "23:59"}
        with mock.patch.object(checks, "oom_kills", return_value=None):
            a = checks.step(self.cfg, self.st, T0, results(**{"ovh|down": "[ovh] 📡 Сервер недоступен целиком: x",
                                                              "ovh|cpu": "[ovh] cpu"}))
            self.assertEqual([(x.kind, x.key, x.server) for x in a], [("alert", "ovh|down", "ovh")])
            a = checks.step(self.cfg, self.st, T0 + 60, results(**{"ovh|down": None, "ovh|cpu": "[ovh] cpu"}))
            self.assertEqual([(x.kind, x.server) for x in a], [("recovered", "ovh")])
            self.assertIn("ovh · связь", a[0].text)

    def test_step_real_calls_remote(self):
        with mock.patch.object(checks, "oom_kills", return_value=None), \
             mock.patch.object(checks, "evaluate", return_value=results()), \
             mock.patch.object(remote, "fetch", side_effect=lambda *a: (None, "refused")), \
             mock.patch("security.events", return_value=[]), \
             mock.patch.object(checks, "docker_events", return_value=[]), \
             mock.patch.object(checks, "service_events", return_value=[]), \
             mock.patch("probes.ssl_events", return_value=[]):
            checks.step(self.cfg, self.st, T0)
            a = checks.step(self.cfg, self.st, T0 + 60)
        self.assertEqual([(x.key, x.server) for x in a], [("ovh|down", "ovh")])

    def test_server_text(self):
        self.assertIn("первая проверка", remote.servers_text(self.cfg))
        remote.evaluate(self.cfg, self.st, T0, None, self.fetcher(AGENT_DATA))
        t = remote.server_text(self.cfg["remote_servers"][0], self.cfg, T0 + 30)
        self.assertIn("<b>ovh</b>", t)
        self.assertIn("30 с назад", t)
        self.assertIn("служба ssh: running", t)
        self.assertIn("app: running", t)
        remote.evaluate(self.cfg, self.st, T0 + 60, None, self.fetcher(None, "No route <to> host"))
        t = remote.server_text(self.cfg["remote_servers"][0], self.cfg, T0 + 60)
        self.assertIn("No route &lt;to&gt; host", t)
        self.assertIn("Других серверов нет", remote.servers_text({}))


class RemoteBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def cbs(self, markup):
        return [x.callback_data for row in markup.inline_keyboard for x in row]

    def test_alert_kb_remote_has_no_local_actions(self):
        b = self.bot
        for key in ("ovh|svc:cron", "ovh|ctr:weather-bot", "ovh|disk:/", "ovh|down"):
            cbs = self.cbs(b.alert_kb(key, True))
            self.assertIn("rs:ovh:card:new", cbs)
            self.assertFalse([c for c in cbs if c.startswith(("act:", "logs:", "status"))], (key, cbs))

    def test_servers_button_and_alert_header(self):
        b = self.bot
        self.assertNotIn("servers", self.cbs(b.status_kb()))  # один сервер — «Все серверы» не нужна
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}):
            self.assertIn("servers", self.cbs(b.status_kb()))
            sent = []
            alert = checks.Alert("[ovh] ❌ Служба ssh не работает (failed)", "ovh|svc:ssh", "alert", server="ovh")

            async def fake_broadcast(bot, text, markup=None, silent=False, kind="alert", key=None):
                sent.append(text)
            ctx = mock.MagicMock()
            with mock.patch.object(checks, "step", return_value=[alert]), \
                 mock.patch.object(b.jobs, "broadcast", fake_broadcast), \
                 mock.patch.object(b.HIST, "record"), \
                 mock.patch.object(b.jobs, "run_autoban", mock.AsyncMock()), \
                 mock.patch.object(b.jobs, "report_update", mock.AsyncMock()), \
                 mock.patch.object(b.jobs, "report_apt", mock.AsyncMock()), \
                 mock.patch.dict(b.CFG, {"heartbeat_url": ""}):
                asyncio.run(b.monitor_job(ctx))
            self.assertEqual(sent, ["<b>ovh</b>\n❌ Служба ssh не работает (failed)"])

    def test_servers_command_and_button(self):
        b = self.bot
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = None
        with mock.patch.object(b.commands, "status_text", return_value="card"):
            asyncio.run(b.cmd_servers(upd, ctx))  # другого сервера нет — сразу карточка своего
        self.assertEqual(upd.effective_message.reply_text.await_args.args[0], "card")
        self.assertIn("servers", {n for n, _ in b.COMMANDS})
        remote.ERRORS.clear()
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}), \
             mock.patch.object(b.views, "last_row", side_effect=[(0, 12.4, 40.0, 55.0), None]), \
             mock.patch.object(b.STATE, "active", ["disk:/", "ovh|svc:cron", "ovh|down"]), \
             mock.patch.dict(remote.ERRORS, {"ovh": "timeout"}):
            asyncio.run(b.cmd_servers(upd, ctx))
            text = upd.effective_message.reply_text.await_args.args[0]
            markup = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
        self.assertIn(f"🔴 <b>{b.host()}</b> · CPU 12% · RAM 40% · диск 55% · алертов: 1", text)
        self.assertIn("📡 <b>ovh</b> · нет связи", text)
        self.assertEqual(self.cbs(markup), ["status", "rs:ovh:card", "servers"])

    def test_servers_traffic_line(self):
        b = self.bot
        h = history.History(TMP / "traffic.db")
        now = time.mktime((2026, 12, 15, 12, 0, 0, 0, 0, -1))
        h.record_row(now - 5 * 86400, 1, 1, 1, 0, 0, None)                # начало периода
        h.record_row(now - 2 * 86400, 1, 1, 1, 10 * 2**30, 2 * 2**30, None)  # до суток: 10 ГБ ↓ 2 ГБ ↑
        h.record_row(now - 3600, 1, 1, 1, 50, 50, None)                    # перезагрузка: счётчик сброшен
        h.record_row(now, 1, 1, 1, 50 + 2**30, 50 + 2**20, None)           # за сутки: 1 ГБ ↓ 1 МБ ↑
        line = b.traffic_line(h, now)
        self.assertIn("сутки ↓ 1.0 ГБ ↑ 1.0 МБ", line)
        self.assertIn("месяц ↓ 11.0 ГБ ↑ 2.0 ГБ", line)
        self.assertIsNone(b.traffic_line(history.History(TMP / "empty-traffic.db"), now))
        self.assertIsNone(b.traffic_line(None, now))

    def cmd(self, fn, args):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        upd.effective_message.reply_photo = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = args
        asyncio.run(fn(upd, ctx))
        return upd.effective_message.reply_text.await_args

    def test_split_server(self):
        b = self.bot
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}), \
             mock.patch.object(b.views, "host", return_value="Hetzner"):
            self.assertEqual(b.split_server(None), (None, []))
            self.assertEqual(b.split_server(["1.2.3.4", "OVH"]), ("ovh", ["1.2.3.4"]))
            self.assertEqual(b.split_server(["ovh", "ovh", "50"]), ("ovh", ["ovh", "50"]))  # контейнер ovh на ovh
            self.assertEqual(b.split_server(["hetzner", "weather-bot"]), ("", ["weather-bot"]))
            self.assertEqual(b.split_server(["weather-bot"]), (None, ["weather-bot"]))

    def test_server_title(self):
        """Имя другого сервера в сообщениях (/name ovh …): ключи, callback-данные и команды остаются по name."""
        b = self.bot
        b.S.reset()
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        srv = {"name": "ovh", "host": "203.0.113.5"}
        srvs = [srv, {"name": "contabo", "host": "203.0.113.6", "title": "contabo-vps20"}]
        with mock.patch.dict(b.CFG, {"remote_servers": srvs}), mock.patch.object(remote, "CFG", b.CFG), \
             mock.patch.object(b.views, "host", return_value="hetzner"), \
             mock.patch.object(b.settings_menu, "host", return_value="hetzner"):
            self.assertEqual(remote.label("ovh"), "ovh")
            self.assertEqual(remote.label("contabo"), "contabo-vps20")  # title из config.yaml
            ctx.args = ["OVH", "ovh-vps2"]
            asyncio.run(b.cmd_name(upd, ctx))
            self.assertIn("ovh-vps2", upd.effective_message.reply_text.await_args.args[0])
            self.assertEqual(b.S.overrides["server_titles"], {"ovh": "ovh-vps2"})
            b.CFG["remote_servers"] = srvs  # S.set заново собирает CFG из config.yaml теста, где серверов нет
            self.assertEqual(remote.label("ovh"), "ovh-vps2")
            self.assertEqual(b.host(), b.checks.host_name(b.CFG))  # своё имя не тронуто
            for taken in (["ovh", "contabo-vps20"], ["contabo", "hetzner"]):
                ctx.args = taken
                asyncio.run(b.cmd_name(upd, ctx))
                self.assertIn("занято", upd.effective_message.reply_text.await_args.args[0], taken)
            self.assertEqual(b.split_server(["ovh-vps2", "50"]), ("ovh", ["50"]))  # и по новому имени
            self.assertEqual(b.split_server(["ovh", "50"]), ("ovh", ["50"]))      # и по старому
            with mock.patch.object(remote, "history", return_value=None):
                text, markup = b.servers_view()
            self.assertIn("<b>ovh-vps2</b>", text)
            self.assertIn("<b>contabo-vps20</b>", text)
            btns = {x.callback_data: x.text for row in markup.inline_keyboard for x in row}
            self.assertEqual(btns["rs:ovh:card"], "🖥 ovh-vps2")
            self.assertEqual(btns["rs:contabo:card"], "🖥 contabo-vps20")
            res = remote.results_from(srv, b.CFG, {"cpu": 99, "mem": {"percent": 10}})
            self.assertTrue(all(v.startswith("[ovh-vps2] ") for v in res.values() if v), res)
            self.assertTrue(all(k.startswith("ovh|") for k in res), res)  # ключи алертов прежние
            text, markup = b.name_view()
            self.assertIn("ovh → ovh-vps2", text)
            self.assertIn("name:reset:ovh", self.cbs(markup))
            self.assertNotIn("name:reset:contabo", self.cbs(markup))
            self.assertIn("name:edit:ovh", self.cbs(markup))
            self.assertIn("name:edit", self.cbs(markup))
            # кнопка ✏️ → имя следующим сообщением
            sm = b.settings_menu
            self.assertIn("ovh-vps2", sm.ask_name(42, "ovh"))
            self.assertTrue(asyncio.run(sm.take_name_input(upd, ctx, "<bad>")))  # неверное — ждём дальше
            self.assertIn("Пришлите другое имя", upd.effective_message.reply_text.await_args_list[-1].args[0])
            self.assertTrue(asyncio.run(sm.take_name_input(upd, ctx, "ovh-vps3")))
            b.CFG["remote_servers"] = srvs
            self.assertEqual(remote.label("ovh"), "ovh-vps3")
            self.assertNotIn(42, sm.WAIT_NAME)
            self.assertFalse(asyncio.run(sm.take_name_input(upd, ctx, "просто текст")))  # больше не ждём
            sm.ask_name(42, "ovh")
            sm.WAIT_NAME[42] = ("ovh", time.time() - 1)  # 5 минут прошли
            self.assertFalse(asyncio.run(sm.take_name_input(upd, ctx, "ovh-vps4")))
            self.assertEqual(remote.label("ovh"), "ovh-vps3")
            b.settings_menu.set_server_title("ovh", None)
            b.CFG["remote_servers"] = srvs
            self.assertEqual(remote.label("ovh"), "ovh")
            self.assertNotIn("server_titles", b.S.overrides)
        b.S.reset()

    def test_actions_choose_server(self):
        b = self.bot
        text, markup = b.actions_entry()  # без других серверов — сразу своё меню, без «Назад»
        self.assertIn("act:reboot", self.cbs(markup))
        self.assertNotIn("act:menu", self.cbs(markup))
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}):
            text, markup = b.actions_entry()
            self.assertEqual(self.cbs(markup), ["act:local", "rs:ovh:menu"])
            text, markup = b.actions_menu()
            self.assertTrue(text.startswith(f"🖥 <b>{b.host()}</b>"))
            self.assertEqual(self.cbs(markup)[-1], "status")  # назад — к карточке сервера
            self.assertEqual(self.cmd(b.cmd_actions, []).kwargs["reply_markup"].inline_keyboard[0][0].callback_data, "act:local")
            self.assertIn("rs:ovh:do:reboot:-", self.cbs(self.cmd(b.cmd_actions, ["ovh"]).kwargs["reply_markup"]))
            self.assertIn("act:reboot", self.cbs(self.cmd(b.cmd_actions, [b.host()]).kwargs["reply_markup"]))

    def test_commands_for_other_server(self):
        b = self.bot
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}):
            with mock.patch.object(b.remote, "procs_text", return_value="procs-ovh") as procs:
                self.assertEqual(self.cmd(b.cmd_mem, ["ovh"]).args[0], "procs-ovh")
                procs.assert_called_once_with("ovh", "mem", 10)
            with mock.patch.object(b.remote, "services_text", return_value="svcs-ovh"):
                self.assertEqual(self.cmd(b.cmd_services, ["ovh"]).args[0], "svcs-ovh")
            with mock.patch.object(b.remote, "logs", return_value="line") as logs, \
                 mock.patch.object(b.remote, "last_data", return_value={"services": {"cron": "active"}}):
                self.cmd(b.cmd_logs, ["ovh", "cron", "50"])
                logs.assert_called_once_with("ovh", "svc", "cron", 50)
                logs.reset_mock()
                self.cmd(b.cmd_logs, ["ovh", "alerts_bot-bot-1"])
                logs.assert_called_once_with("ovh", "ctr", "alerts_bot-bot-1", 30)
                self.assertIn("rs:ovh:logs:svc:cron", self.cbs(self.cmd(b.cmd_logs, ["ovh"]).kwargs["reply_markup"]))
            with mock.patch.object(b.commands, "rupd_view", return_value=("upd-ovh", None)) as rupd:
                self.assertEqual(self.cmd(b.cmd_updates, ["ovh"]).args[0], "upd-ovh")
                rupd.assert_called_once_with("ovh")
            with mock.patch.object(b.remote, "net_text", return_value="net-ovh"):
                self.assertEqual(self.cmd(b.cmd_net, ["ovh"]).args[0], "net-ovh")
            with mock.patch.object(b.views, "make_chart", mock.AsyncMock(return_value=(None, ""))) as chart:
                self.cmd(b.cmd_chart, ["7d", "ovh"])
                chart.assert_awaited_once_with("7d", "ovh")

    def test_ban_on_other_server(self):
        b = self.bot
        with mock.patch.dict(b.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}):
            text = self.cmd(b.cmd_ban, ["8.8.8.8", "ovh"]).args[0]
            self.assertIn("ovh", text)
            self.assertIn("fail2ban", text)
            self.assertIn("Это не IP-адрес", self.cmd(b.cmd_ban, ["ovh", "nope"]).args[0])
            self.assertIn("/ban 203.0.113.5 ovh", self.cmd(b.cmd_ban, ["ovh"]).args[0])
            with mock.patch.object(b.remote, "banned_ips", return_value=[]):
                self.assertIn("/ban IP ovh", b.rbanned_view("ovh")[0])




# ---------- Другие серверы: безопасность (этап Б2) ----------

class AgentSecurityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load_agent()

    def test_own_fingerprint_and_ssh_lines(self):
        a = self.a
        import base64 as b64
        import hashlib as hl
        blob = b64.b64encode(b"\x00\x00\x00\x0bssh-ed25519" + b"k" * 36).decode()
        fp = "SHA256:" + b64.b64encode(hl.sha256(b64.b64decode(blob)).digest()).decode().rstrip("=")
        ak = (f'command="/usr/local/sbin/monitor-agent",restrict ssh-ed25519 {blob} monitor-bot\n'
              f'ssh-ed25519 {b64.b64encode(b"other").decode()} me@pc\n')
        self.assertEqual(a.own_fingerprints(ak), {fp})
        log = (f"Accepted publickey for root from 203.0.113.153 port 1 ssh2: ED25519 {fp}\n"
               "pam_unix(sshd:session): session opened for user root\n"
               "Accepted publickey for ubuntu from 9.9.9.9 port 2 ssh2: ED25519 SHA256:me\n"
               "Connection closed by authenticating user root 1.2.3.4 port 3 [preauth]\n"
               "Invalid user admin from 5.6.7.8 port 4\n")
        self.assertEqual(a.ssh_lines(log, {fp}), [
            "Accepted publickey for ubuntu from 9.9.9.9 port 2 ssh2: ED25519 SHA256:me",
            "Connection closed by authenticating user root 1.2.3.4 port 3 [preauth]",
            "Invalid user admin from 5.6.7.8 port 4"])

    def test_ports_and_fail2ban(self):
        a = self.a
        ss = ("tcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:*\ntcp LISTEN 0 4096 [::]:22 [::]:*\n"
              "udp UNCONN 0 0 127.0.0.54:53 0.0.0.0:*\ntcp LISTEN 0 5 [::1]:631 [::]:*\n"
              "tcp LISTEN 0 5 0.0.0.0:8080 0.0.0.0:*\n")
        self.assertEqual(a.port_zones(ss), {"tcp/22": "public", "tcp/8080": "public"})
        f2b = ("Status for the jail: sshd\n|- Filter\n|  |- Currently failed:\t3\n`- Actions\n"
               "   |- Currently banned:\t2\n   |- Total banned:\t7\n   `- Banned IP list:\t1.2.3.4 5.6.7.8\n")
        self.assertEqual(a.parse_f2b(f2b), {"banned": 2, "total": 7, "ips": ["1.2.3.4", "5.6.7.8"]})


class RemoteSecurityTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"thresholds": {}, "tz": "Europe/Kyiv", "ssh_fail_threshold": 5,
                    "remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}
        self.st = checks.AlertState.load(TMP / f"rsec_{self._testMethodName}.json")
        remote.LAST.clear()
        remote.ERRORS.clear()

    def poll(self, now, **extra):
        data = dict(AGENT_DATA, time=now, **extra)
        seen = []

        def fetcher(srv, cfg, d, since):
            seen.append(since)
            return data, ""
        remote.evaluate(self.cfg, self.st, now, None, fetcher)
        return seen, remote.events(self.cfg, self.st, now, False, False)

    def test_since_passed_and_logins(self):
        self.st.known_ips = ["145.224.101.1"]  # с него уже входили на главный сервер
        seen, ev = self.poll(T0, ports=["tcp/22"])
        self.assertEqual((seen, ev), ([None], []))
        lines = ["Accepted publickey for ubuntu from 145.224.101.1 port 1 ssh2: ED25519 SHA256:a",
                 "Accepted publickey for root from 198.51.100.7 port 2 ssh2: ED25519 SHA256:b"]
        seen, ev = self.poll(T0 + 60, ssh=lines, ports=["tcp/22"])
        self.assertEqual(seen, [T0])
        self.assertEqual([(e.server, e.key) for e in ev], [("ovh", None)])
        self.assertIn("198.51.100.7", ev[0].text)
        seen, ev = self.poll(T0 + 120, ssh=lines[1:], ports=["tcp/22"])  # тот же IP второй раз — тихо
        self.assertEqual(ev, [])
        self.assertEqual(remote.events(self.cfg, self.st, T0 + 130, False, False), [])  # без нового опроса — ничего

    def test_bruteforce_and_ports(self):
        self.poll(T0, ports=["tcp/22"])
        bad = ["Connection closed by authenticating user root 192.0.2.9 port %d [preauth]" % i for i in range(6)]
        __, ev = self.poll(T0 + 60, ssh=bad, ports=["tcp/22", "tcp/8080"])
        texts = [e.text for e in ev]
        self.assertTrue(any("192.0.2.9 (6)" in t for t in texts), texts)
        self.assertFalse(any("tcp/8080" in t for t in texts), texts)  # новый порт ждёт второй проверки
        self.assertTrue(all(e.server == "ovh" and e.key == "ovh|brute:192.0.2.9" for e in ev), ev)
        __, ev = self.poll(T0 + 120, ssh=bad, ports=["tcp/22", "tcp/8080"])
        self.assertEqual([(e.server, e.key) for e in ev], [("ovh", None)])  # о подборе — не чаще раза в час
        self.assertIn("tcp/8080", ev[0].text)
        __, ev = self.poll(T0 + 180, ports=["tcp/22", "tcp/8080"])
        self.assertEqual(ev, [])  # порт уже известен
        t = remote.server_text(self.cfg["remote_servers"][0], self.cfg, T0 + 130, self.st)
        self.assertIn("за час: 12", t)
        self.assertIn("tcp/22, tcp/8080", t)

    def test_fail2ban_line(self):
        self.poll(T0, fail2ban={"sshd": {"banned": 2, "total": 5, "ips": []}})
        t = remote.server_text(self.cfg["remote_servers"][0], self.cfg, T0, self.st)
        self.assertIn("заблокировано сейчас 2, всего 5", t)




# ---------- Другие серверы: карточка, действия, история (этап Б3) ----------

class AgentActionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load_agent()

    def test_parse_action(self):
        a = self.a
        for ok in ("logs svc ssh 30", "logs ctr web-1 200", "restart svc cron", "restart ctr app", "ban 8.8.8.8",
                   "unban 2a00:1450::1", "procs cpu 10", "procs mem 30", "updates", "apt-upgrade security",
                   "apt-upgrade all", "reboot"):
            self.assertIsNotNone(a.parse_action(ok), ok)
        for bad in ("logs svc ssh 0", "logs svc ssh 500", "logs ctr -x 10", "restart ctr --rm", "ban 10.0.0.1",
                    "ban 127.0.0.1", "ban x", "procs cpu 99", "apt-upgrade dist", "reboot now", "rm -rf /",
                    "restart svc a;b", "updates x"):
            self.assertIsNone(a.parse_action(bad), bad)

    def test_ban_refuses_main_server_and_unknown_service(self):
        a = self.a
        with mock.patch.dict(os.environ, {"SSH_CLIENT": "8.8.8.8 5555 22"}):
            self.assertIn("main server", a.action(["ban", "8.8.8.8"])["out"])
        with mock.patch.object(a, "allowed_services", return_value=["cron"]):
            self.assertIn("not allowed", a.action(["restart", "svc", "ssh"])["out"])

    def test_parsers(self):
        a = self.a
        dev = ("Inter-|   Receive\n face |bytes\n    lo: 100 1 0 0 0 0 0 0 100 1 0 0 0 0 0 0\n"
               "  eth0: 1000 5 0 0 0 0 0 0 2000 6 0 0 0 0 0 0\n")
        self.assertEqual(a.net_counters(dev), {"rx": 1000, "tx": 2000})
        up = ("Listing...\nopenssl/noble-security 3.1 amd64 [upgradable from: 3.0]\n"
              "vim/noble-updates 9.1 amd64 [upgradable from: 9.0]\n")
        self.assertEqual(a.parse_upgradable(up), [{"name": "openssl", "security": True},
                                                  {"name": "vim", "security": False}])
        sim = ("Calculating upgrade...\nThe following upgrades have been deferred due to phasing:\n  vim\n"
               "0 upgraded, 0 newly installed, 0 to remove and 1 not upgraded.\n")
        self.assertEqual(a.parse_held(sim), {"vim": "phased"})
        with mock.patch.object(a, "_run", side_effect=[{"ok": True, "out": up}, {"ok": True, "out": sim}]):
            self.assertEqual(json.loads(a.upgradable()["out"]),
                             [{"name": "openssl", "security": True}, {"name": "vim", "security": False, "held": "phased"}])
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("cron\n# comment\ndocker  # engine\nbad;name\n")
        with mock.patch.object(a, "ALLOWED_SERVICES", f.name):
            self.assertEqual(a.allowed_services(), ["cron", "docker"])


class RemoteActionsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"thresholds": {}, "tz": "Europe/Kyiv", "remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}
        remote.setup(self.cfg, TMP)
        remote.LAST.clear()
        remote.ERRORS.clear()
        remote.UPDATES.clear()
        remote.HISTS.clear()

    def test_agent_args_and_execute(self):
        self.assertEqual(remote.agent_args("rsvc", "cron"), ["restart", "svc", "cron"])
        self.assertEqual(remote.agent_args("rban", "8.8.8.8"), ["ban", "8.8.8.8"])
        self.assertIsNone(remote.agent_args("rban", "10.0.0.1"))
        self.assertIsNone(remote.agent_args("rctr", "-rf"))
        self.assertEqual(remote.agent_args("rapt", "security"), ["apt-upgrade", "security"])
        self.assertIsNone(remote.agent_args("rapt", "dist-upgrade"))
        calls = []
        with mock.patch.object(remote, "run_agent", side_effect=lambda srv, args, **k: calls.append(args) or (True, "ok")):
            self.assertEqual(remote.execute("rctr", "ovh|app"), (True, "ok"))
            self.assertFalse(remote.execute("rctr", "nope|app")[0])
        self.assertEqual(calls, [["restart", "ctr", "app"]])
        p = actions.Pending("rsvc", "ovh|cron")
        self.assertIn("ovh", actions.describe(p))
        self.assertIn("cron", actions.describe(p))

    def test_history_recorded_and_net_text(self):
        st = checks.AlertState.load(TMP / "ract_hist.json")
        for i, rx in enumerate((1000, 61000)):
            data = dict(AGENT_DATA, time=T0 + 60 * i, net={"rx": rx, "tx": rx // 2})
            remote.evaluate(self.cfg, st, T0 + 60 * i, TMP, lambda *a, d=data: (d, ""))
        rows = remote.history("ovh", TMP).rows(T0 - 1, T0 + 120)
        self.assertEqual([r[4] for r in rows], [1000, 61000])
        t = remote.net_text("ovh", st, TMP, T0 + 61)
        self.assertIn("/с", t)

    def test_procs_and_updates_text(self):
        remote.LAST["ovh"] = {"ts": T0, "data": dict(AGENT_DATA), "new": False}
        procs = json.dumps([{"pid": 7, "name": "python3", "cpu": 12.5, "rss": 1 << 30}])
        with mock.patch.object(remote, "run_agent", return_value=(True, procs)):
            t = remote.procs_text("ovh", "cpu", 10)
        self.assertIn("python3", t)
        self.assertIn("12.5  12.5", t)
        pkgs = json.dumps([{"name": "openssl", "security": True}, {"name": "vim", "security": False}])
        with mock.patch.object(remote, "run_agent", return_value=(True, pkgs)) as ra:
            t = pkgupdates.view_text("ovh", pkgupdates.from_agent(remote.check_updates("ovh")))
            remote.check_updates("ovh")  # второй раз — из кэша
            self.assertEqual(ra.call_count, 1)
        self.assertIn("openssl", t)
        self.assertIn("vim", t)
        self.assertIn("🛡", remote.updates_line("ovh"))

    def test_update_events_once_a_day(self):
        st = checks.AlertState.load(TMP / "ract_upd.json")
        remote.LAST["ovh"] = {"ts": T0, "data": dict(AGENT_DATA), "new": False}
        pkgs = json.dumps([{"name": "openssl", "security": True}])
        with mock.patch.object(remote, "run_agent", return_value=(True, pkgs)):
            ev = remote.update_events(self.cfg, st, time.time(), False, False)
            self.assertEqual([(e.server, e.key) for e in ev], [("ovh", "ovh|apt:updates")])
            remote.UPDATES.clear()
            self.assertEqual(remote.update_events(self.cfg, st, time.time() + 60, False, False), [])

    def test_phased_not_installable(self):
        remote.UPDATES.clear()
        remote.LAST["ovh"] = {"ts": T0, "data": dict(AGENT_DATA), "new": False}
        pkgs = json.dumps([{"name": "libsqlite3-0", "security": False, "held": "phased"}])
        with mock.patch.object(remote, "run_agent", return_value=(True, pkgs)):
            t = pkgupdates.view_text("ovh", pkgupdates.from_agent(remote.check_updates("ovh")))
        self.assertIn("✅ Все пакеты обновлены", t)              # ставить нечего — как у своего сервера
        self.assertIn("⏸ libsqlite3-0", t)
        self.assertIn("поэтапно", t)
        self.assertNotIn("🛡 — обновление безопасности", t)
        self.assertIn("отложено: 1", remote.updates_line("ovh"))
        self.assertEqual(remote.installable(remote.UPDATES["ovh"]["pkgs"], "all"), [])

    def test_list_refreshed_after_install(self):
        st = checks.AlertState.load(TMP / "ract_upd2.json")
        remote.UPDATES.clear()
        now = time.time()
        remote.LAST["ovh"] = {"ts": now, "data": dict(AGENT_DATA), "new": False}
        old = json.dumps([{"name": "vim", "security": False}])
        with mock.patch.object(remote, "run_agent", return_value=(True, old)):
            remote.check_updates("ovh")
        remote.updates_started("ovh")
        with mock.patch.object(remote, "run_agent", return_value=(True, "[]")) as ra:
            remote.update_events(self.cfg, st, now, False, False)
            self.assertEqual(ra.call_count, 0)        # отчёт агента ещё старый (до запуска установки)
            remote.LAST["ovh"] = {"ts": time.time() + 1, "data": dict(AGENT_DATA, apt_running=True), "new": False}
            remote.update_events(self.cfg, st, now, False, False)
            self.assertEqual(ra.call_count, 0)        # установка ещё идёт
            remote.LAST["ovh"] = {"ts": time.time() + 2, "data": dict(AGENT_DATA), "new": False}
            remote.update_events(self.cfg, st, now, False, False)
            self.assertEqual(ra.call_count, 1)        # закончилась — список обновлён
        self.assertEqual(remote.updates_line("ovh"), "📦 Обновления: нет")
        self.assertFalse(remote.UPDATES["ovh"]["stale"])


class RemoteCardBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def setUp(self):
        remote.LAST.clear()
        remote.ERRORS.clear()
        remote.UPDATES.clear()
        data = dict(AGENT_DATA, allowed_services=["cron"], fail2ban={"sshd": {"banned": 1, "total": 1, "ips": ["8.8.4.4"]}},
                    net={"rx": 10, "tx": 20})
        remote.LAST["ovh"] = {"ts": time.time(), "data": data, "new": False}
        self.p = mock.patch.dict(self.bot.CFG, {"remote_servers": [{"name": "ovh", "host": "203.0.113.5",
                                                                    "services": ["ssh"], "containers": ["app"]}]})
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def cbs(self, markup):
        return [x.callback_data for row in markup.inline_keyboard for x in row]

    def test_updates_window_same_as_local(self):
        """Когда ставить нечего, окно обновлений своего сервера и сервера с агентом выглядит одинаково."""
        b = self.bot
        remote.LAST["ovh"]["data"]["apt_lists_at"] = 1_700_000_000
        with mock.patch.object(remote, "run_agent", return_value=(True, "[]")):
            rtext, rkb = b.rupd_view("ovh")
        with mock.patch.object(pkgupdates, "upgradable", return_value=[]), \
                mock.patch.object(pkgupdates, "running", return_value=False), \
                mock.patch.object(pkgupdates, "reboot_info", return_value=None), \
                mock.patch.object(pkgupdates, "lists_age", return_value=1_700_000_000), \
                mock.patch.object(b.settings_menu, "host", return_value="ovh"):
            ltext, lkb = b.pkg_view()
        self.assertEqual(rtext, ltext)
        self.assertIn("✅ Все пакеты обновлены", rtext)
        self.assertIn("Списки пакетов обновлены", rtext)
        self.assertEqual([[x.text for x in r] for r in rkb.inline_keyboard],
                         [[x.text for x in r] for r in lkb.inline_keyboard])
        self.assertEqual(self.cbs(lkb), ["pkg:refresh", "status"])

    def press(self, data):
        q = mock.MagicMock()
        q.data = data
        q.answer = mock.AsyncMock()
        q.edit_message_text = mock.AsyncMock()
        q.edit_message_media = mock.AsyncMock()
        upd = mock.MagicMock()
        upd.callback_query = q
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        upd.effective_message.reply_photo = mock.AsyncMock()
        asyncio.run(self.bot.on_button(upd, mock.MagicMock()))
        return q, upd

    def test_card_has_same_buttons_as_main(self):
        b = self.bot
        self.assertIn("rs:ovh:card", self.cbs(b.servers_view()[1]))
        cbs = self.cbs(b.rcard_kb("ovh"))
        for want in ("rs:ovh:card", "rs:ovh:chart:24h", "rs:ovh:procs:cpu:10", "rs:ovh:svcs", "rs:ovh:net",
                     "rs:ovh:upd", "rs:ovh:menu", "rs:ovh:banned", "servers"):
            self.assertIn(want, cbs)
        # карточка своего сервера — те же кнопки в том же порядке
        self.assertEqual([[x.text for x in r] for r in b.status_kb().inline_keyboard],
                         [[x.text for x in r] for r in b.rcard_kb("ovh").inline_keyboard])

    def test_every_remote_button_works(self):
        b = self.bot
        procs = json.dumps([{"pid": 7, "name": "python3", "cpu": 1.0, "rss": 1000}])
        pkgs = json.dumps([{"name": "openssl", "security": True}])

        def agent(srv, args, **k):
            return True, {"procs": procs, "updates": pkgs, "logs": "line <1>"}.get(args[0], "done")
        seen, todo = set(), self.cbs(b.servers_view()[1])
        with mock.patch.object(remote, "run_agent", side_effect=agent), \
             mock.patch.object(b.history, "chart_png", return_value=b"png"):
            while todo:
                d = todo.pop()
                if d in seen or not d.startswith("rs:"):
                    continue
                seen.add(d)
                q, upd = self.press(d)
                note = q.answer.await_args.args[0] if q.answer.await_args and q.answer.await_args.args else None
                self.assertNotEqual(note, "Ошибка, подробности в журнале бота", d)
                for call in (q.edit_message_text.await_args, upd.effective_message.reply_text.await_args,
                             upd.effective_message.reply_photo.await_args, q.edit_message_media.await_args):
                    if call and call.kwargs.get("reply_markup"):
                        todo += [x for x in self.cbs(call.kwargs["reply_markup"]) if x.startswith("rs:")]
        for want in ("rs:ovh:do:svc:cron", "rs:ovh:do:ctr:app", "rs:ovh:do:unban:8.8.4.4", "rs:ovh:do:reboot:-",
                     "rs:ovh:do:apt:security", "rs:ovh:logs:ctr:app", "rs:ovh:chart:7d:e"):
            self.assertIn(want, seen)
        for d in seen:
            self.assertLessEqual(len(d.encode()), 64, d)

    def test_confirm_runs_on_remote(self):
        __, upd = self.press("rs:ovh:do:ctr:app")
        kbd = upd.effective_message.reply_text.await_args.kwargs["reply_markup"]
        yes = next(c for c in self.cbs(kbd) if c.startswith("do:"))
        with mock.patch.object(remote, "run_agent", return_value=(True, "app")) as ra:
            q, __ = self.press(yes)
        ra.assert_called_once()
        self.assertEqual(ra.call_args.args[1], ["restart", "ctr", "app"])
        self.assertIn("✅", q.edit_message_text.await_args.args[0])

    def test_alert_buttons_go_to_remote(self):
        b = self.bot
        cbs = self.cbs(b.alert_kb("ovh|ctr:app", True))
        self.assertIn("rs:ovh:do:ctr:app", cbs)
        self.assertIn("rs:ovh:logs:ctr:app", cbs)
        self.assertIn("rs:ovh:card:new", cbs)
        self.assertIn("rs:ovh:do:svc:cron", self.cbs(b.alert_kb("ovh|svc:cron", True)))
        self.assertNotIn("rs:ovh:do:svc:ssh", self.cbs(b.alert_kb("ovh|svc:ssh", True)))  # не в allowed-services
        self.assertIn("rs:ovh:do:ban:8.8.8.8", self.cbs(b.alert_kb("ovh|brute:8.8.8.8")))


class RemoteContainersTest(unittest.TestCase):
    """Б4: перезапуски и ошибки в логах контейнеров другого сервера, копии с него."""

    def setUp(self):
        self.cfg = {"thresholds": {}, "tz": "Europe/Kyiv", "deploy_keys": ["SHA256:dep"],
                    "remote_servers": [{"name": "ovh", "host": "203.0.113.5", "containers_auto": True}]}
        self.st = checks.AlertState.load(TMP / f"rctr_{self._testMethodName}.json")
        remote.LAST.clear()
        remote.ERRORS.clear()

    def poll(self, now, started="2026-11-23T10:00:00Z", restarts=0, uptime=86400, **extra):
        data = dict(AGENT_DATA, time=now, uptime=uptime,
                    containers={"app": {"state": "running", "health": "", "restarts": restarts, "started": started}},
                    **extra)
        remote.evaluate(self.cfg, self.st, now, None, lambda *a: (data, ""))
        return remote.events(self.cfg, self.st, now, False, False)

    def test_restart_deploy_and_boot(self):
        self.assertEqual(self.poll(T0), [])
        self.assertEqual(self.poll(T0 + 60), [])  # не менялся
        ev = self.poll(T0 + 120, started="2026-11-23T11:00:00Z", restarts=1)
        self.assertEqual([(e.key, e.server, e.send) for e in ev], [("ovh|log:app", "ovh", "loud")])
        self.assertIn("1", ev[0].text)
        dep = ["Accepted publickey for root from 198.51.100.7 port 2 ssh2: ED25519 SHA256:dep"]
        ev = self.poll(T0 + 180, started="2026-11-23T11:05:00Z", ssh=dep)
        self.assertEqual([(e.key, e.send) for e in ev], [("ovh|deploy:app", "journal")])  # и без «нового IP»
        boot = checks.docker_time("2026-11-23T12:00:00Z")
        ev = self.poll(boot + 100, started="2026-11-23T12:00:30Z", uptime=100)
        self.assertEqual(ev, [])
        self.assertIn("ovh|boot:app", [k for __, k in self.st.log])

    def test_log_errors(self):
        self.poll(T0)
        ev = self.poll(T0 + 60, ctr_logs={"app": ["INFO ok", "ERROR boom", "Traceback (most recent call last)"]})
        self.assertEqual([(e.key, e.send) for e in ev], [("ovh|log:app", "loud")])
        self.assertIn("boom", ev[0].text)
        self.assertEqual(self.poll(T0 + 120, ctr_logs={"app": ["ERROR again"]}), [])  # не чаще log_alert_min
        ev = self.poll(T0 + 2000, ctr_logs={"app": ["ERROR aiogram TelegramNetworkError: ConnectError"]})
        self.assertEqual([e.send for e in ev], ["quiet"])
        self.assertEqual(self.poll(T0 + 4000, ctr_logs={"app": ["Timeout waiting, retry"]}), [])  # не по шаблонам

    def test_service_crash_update_and_boot(self):
        self.cfg["remote_servers"][0]["log_services"] = ["hetzner-bot"]

        def poll(now, inv, restarts=0, up=10000.0, svc_logs=None):
            data = dict(AGENT_DATA, time=now, svc_info={"hetzner-bot": {"inv": inv, "restarts": restarts, "up": up}},
                        svc_logs=svc_logs)
            remote.evaluate(self.cfg, self.st, now, None, lambda *a: (data, ""))
            return remote.events(self.cfg, self.st, now, False, False)

        self.assertEqual(poll(T0, "a"), [])
        self.assertEqual(poll(T0 + 60, "a"), [])
        ev = poll(T0 + 120, "b", restarts=1)  # NRestarts вырос — упала
        self.assertEqual([(e.key, e.server, e.send) for e in ev], [("ovh|slog:hetzner-bot", "ovh", "loud")])
        ev = poll(T0 + 180, "c", restarts=0)  # systemctl restart — обновление, только журнал
        self.assertEqual([(e.key, e.send) for e in ev], [("ovh|deploy:hetzner-bot", "journal")])
        self.assertEqual(poll(T0 + 240, "d", up=50), [])  # вместе с сервером
        self.assertIn("ovh|boot:hetzner-bot", [k for __, k in self.st.log])
        ev = poll(T0 + 300, "d", up=50, svc_logs={"hetzner-bot": ["ERROR boom"]})
        self.assertEqual([(e.key, e.send) for e in ev], [("ovh|slog:hetzner-bot", "loud")])
        self.assertEqual(self.st.svc_inv.get("hetzner-bot"), None)  # свой сервер не задет

    def test_service_logs_requested_only_from_new_agent(self):
        srv = {"name": "ovh", "host": "203.0.113.5", "services": ["ssh"], "log_services": ["hetzner-bot", "bad;id"]}
        self.assertEqual(remote.ssh_cmd(srv, {}, None, 100)[-1], "status ssh,hetzner-bot since=100")
        remote.LAST["ovh"] = {"ts": T0, "data": {"v": 6}}
        self.assertEqual(remote.ssh_cmd(srv, {}, None, 100)[-1], "status ssh,hetzner-bot since=100 logs=hetzner-bot")
        self.assertEqual(remote.ssh_cmd(srv, {}, None)[-1], "status ssh,hetzner-bot")
        a = load_agent()
        self.assertEqual(a.parse_cmd("status ssh,hetzner-bot since=100 logs=hetzner-bot"),
                         (["ssh", "hetzner-bot"], 100, ["hetzner-bot"]))

    def test_agent_helpers(self):
        a = load_agent()
        self.assertEqual(a.parse_inspect("/web\t2\t2026-11-23T10:00:00Z\nbad\n"),
                         {"web": {"restarts": 2, "started": "2026-11-23T10:00:00Z"}})
        log = json.dumps([{"ExitCode": 0, "Output": "ok\n"}, {"ExitCode": 1, "Output": "завис цикл:\n alerts\n"}])
        self.assertEqual(a.parse_inspect(f"/bot\t0\t2026-12-04T10:00:00Z\t{log}\n/web\t0\tx\t\n/odd\t0\tx\tnot-json\n"),
                         {"bot": {"restarts": 0, "started": "2026-12-04T10:00:00Z", "reason": "завис цикл: alerts"},
                          "web": {"restarts": 0, "started": "x"}, "odd": {"restarts": 0, "started": "x"}})
        self.assertEqual(a.log_hits("INFO a\nERROR b\nok\nTraceback x\n"), ["ERROR b", "Traceback x"])
        for bad in ("backups", "backup-get 0", "pull-stream"):  # забор копий — только ключом ПК (аргументом)
            self.assertIsNone(a.parse_action(bad), bad)

    def test_agent_backups_and_pull_stream(self):
        import io
        import tarfile
        import hashlib
        a = load_agent()
        d = Path(tempfile.mkdtemp())
        (d / "latest.tar.gz").write_bytes(b"L")
        (d / "b-1.tar.gz").write_bytes(b"one")
        os.utime(d / "b-1.tar.gz", (T0, T0))
        (d / "b-2.tar.gz").write_bytes(b"two!")
        os.utime(d / "b-2.tar.gz", (T0 + 100, T0 + 100))
        watch = Path(tempfile.mkdtemp()) / "watch"
        watch.write_text(f"# c\n{d} 30\nrelative/x\n/nonexistent/dir\n")
        off = d / "off" / "offsite.json"
        with mock.patch.object(a, "BACKUP_WATCH", str(watch)), mock.patch.object(a, "OFFSITE_STATUS", str(off)):
            self.assertEqual(a.backup_dirs(), [(str(d), 30.0), ("/nonexistent/dir", 26.0)])
            st = a.backups_status()
            self.assertEqual((st[0]["count"], st[0]["newest"][0], st[0]["previous"][0], st[0]["max_age_h"]),
                             (2, "b-2.tar.gz", "b-1.tar.gz", 30.0))
            self.assertFalse(st[1]["exists"])
            self.assertIsNone(a.offsite())
            buf = io.BytesIO()
            with mock.patch.dict(os.environ, {"SSH_CONNECTION": "9.9.9.9 1 2 22"}):
                self.assertEqual(a.pull_stream(buf), 0)
            buf.seek(0)
            with tarfile.open(fileobj=buf) as t:
                names = t.getnames()
                sums = t.extractfile("SHA256SUMS").read().decode()
            label = d.name
            self.assertEqual(names, [f"{label}/b-2.tar.gz", "SHA256SUMS"])
            self.assertEqual(sums, f"{hashlib.sha256(b'two!').hexdigest()}  {label}/b-2.tar.gz\n")
            o = a.offsite()
            self.assertEqual((o["bytes"], o["client"], len(o["files"])), (4, "9.9.9.9", 1))
        with mock.patch.object(a, "BACKUP_WATCH", str(d / "none")):
            self.assertEqual(a.pull_stream(io.BytesIO()), 1)
        with mock.patch.object(sys, "argv", ["monitor-agent", "pull-stream"]), \
                mock.patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "reboot"}), \
                mock.patch.object(a, "pull_stream", return_value=0) as ps, mock.patch.object(a, "action") as act:
            self.assertEqual(a.main(), 0)
            ps.assert_called_once()
            act.assert_not_called()

    def test_remote_backup_alerts_and_text(self):
        cfg = dict(self.cfg, offsite_max_age_h=48)
        bak = [{"path": "/var/backups/w", "max_age_h": 26, "exists": True, "count": 3, "total": 300,
                "newest": ["w-1.tar.gz", 100, T0 - 3600], "previous": None}]
        res = remote.backup_results(cfg, self.st, T0, cfg["remote_servers"][0],
                                    {"backups": bak, "offsite": {"ts": T0 - 3600, "files": [1], "bytes": 100}})
        self.assertEqual(res, {"ovh|bak:/var/backups/w": None, "ovh|bak:pc": None})
        bak[0]["newest"][2] = T0 - 30 * 3600
        res = remote.backup_results(cfg, self.st, T0, cfg["remote_servers"][0],
                                    {"backups": bak, "offsite": {"ts": T0 - 50 * 3600, "files": [], "bytes": 0}})
        self.assertTrue(res["ovh|bak:/var/backups/w"].startswith("[ovh] 💾"), res)
        self.assertIn("30", res["ovh|bak:/var/backups/w"])
        self.assertIn("monitor-bot-pull", res["ovh|bak:pc"])
        # через общий опрос: ключ попадает в результаты
        data = dict(AGENT_DATA, time=T0, backups=bak)
        r = remote.evaluate(cfg, self.st, T0, None, lambda *x: (data, ""))
        self.assertIn("ovh|bak:/var/backups/w", r)
        text = backups.status_text(cfg, TMP, T0, watched_fn=lambda now: [], offsite_fn=lambda: None)
        self.assertIn("🖥 <b>ovh</b>", text)
        self.assertIn("/var/backups/w", text)
        remote.LAST.clear()
        self.assertNotIn("🖥 <b>ovh</b>", backups.status_text(cfg, TMP, T0, watched_fn=lambda now: [],
                                                             offsite_fn=lambda: None))


class FastLocalCardTest(unittest.TestCase):
    """Карточка своего сервера не ждёт docker stats и секундный замер CPU."""

    def setUp(self):
        checks._stats_cache.update(ts=0.0, rows=[])
        self.addCleanup(checks._stats_cache.update, ts=0.0, rows=[])

    def test_stats_from_cache(self):
        rows = [("bot", "1.0%", "10MiB")]
        with mock.patch.object(checks, "fetch_container_stats", return_value=rows) as f:
            self.assertEqual(checks.refresh_container_stats(T0), rows)
            self.assertEqual(checks.container_stats(T0 + 60), rows)
            self.assertEqual(f.call_count, 1)

    def test_stale_cache_fetches(self):
        with mock.patch.object(checks, "fetch_container_stats", return_value=[("a", "1%", "1MiB")]) as f:
            checks.refresh_container_stats(T0)
            checks.container_stats(T0 + checks.STATS_MAX_AGE + 1)
            checks.container_stats()  # без кэша (ts=0) — тоже замер на месте
            self.assertEqual(f.call_count, 2)

    def test_cpu_fast_no_wait(self):
        with mock.patch.object(checks.psutil, "cpu_percent", return_value=7.0) as cp:
            checks._cpu_mark[0] = 0.0
            self.assertEqual(checks.cpu_percent(fast=True), 7.0)
            cp.assert_called_with(interval=None)
            checks.cpu_percent(fast=True)  # второй раз сразу: интервал слишком мал, ждём секунду
            cp.assert_called_with(interval=1)
            checks._cpu_mark[0] = 0.0
            checks.cpu_percent()  # минутная проверка — как раньше, за секунду
            cp.assert_called_with(interval=1)


class LocalCardTest(unittest.TestCase):
    """Карточка своего сервера показывает те же строки, что карточка другого сервера."""

    def card(self, st, states=None, stats=(), info=None, **kw):
        cfg = {"services": ["ssh", "hetzner-bot"], "update_alerts": False}
        with mock.patch.object(checks, "service_state", side_effect=lambda s: "running" if s == "ssh" else "failed"), \
             mock.patch.object(checks, "container_states", return_value=states), \
             mock.patch.object(checks, "container_info", return_value=info or {}), \
             mock.patch.object(checks, "container_stats", return_value=list(stats)):
            return checks.status_text(cfg, st, now=T0, **kw)

    def test_containers_like_remote(self):
        t = self.card(None, states={"web": "running", "db": "exited"}, stats=[("web", "0.50%", "260MiB")],
                      info={"web": {"health": "healthy"}})
        self.assertIn("🐳 Контейнеры:\n  ❌ db: exited\n  ✅ web: running, healthy · CPU 0.50%, RAM 260MiB", t)
        # та же строка, что у другого сервера (агент v12)
        self.assertEqual(checks.container_lines({"web": {"state": "running", "health": "healthy", "cpu": "0.50%",
                                                         "mem": "260MiB"}})[1],
                         "  ✅ web: running, healthy · CPU 0.50%, RAM 260MiB")
        self.assertEqual(checks.container_lines({"q": {"state": "running", "health": "unhealthy"}})[1],
                         "  ❌ q: running, unhealthy")

    def test_disks_one_per_device(self):
        P = collections.namedtuple("P", "device mountpoint fstype opts")
        parts = [P("/dev/sda1", "/", "ext4", "rw"), P("/dev/sda1", "/var", "ext4", "rw"),
                 P("/dev/sda1", "/opt/monitor_bot", "ext4", "ro"), P("/dev/sda15", "/boot/efi", "vfat", "rw"),
                 P("/dev/sdb1", "/data", "ext4", "rw"), P("tmpfs", "/run", "tmpfs", "rw")]
        with mock.patch.object(checks, "IS_WINDOWS", False):
            self.assertEqual(checks.real_disks(parts), ["/", "/data"])

    def test_security_lines(self):
        st = checks.AlertState()
        st.ssh_failed = [[T0 - 60, "203.0.113.5", 4], [T0 - 1800, "198.51.100.7", 2], [T0 - 4000, "203.0.113.5", 9]]
        st.autobans = {"203.0.113.5": 0}
        t = self.card(st, banned_fn=lambda: ["203.0.113.5", "198.51.100.0/24", "192.0.2.1"],
                      ports_fn=lambda: {"udp/68", "tcp/443", "tcp/22"})
        self.assertIn("✅ служба ssh: running", t)
        self.assertIn("❌ служба hetzner-bot: failed", t)
        self.assertIn("Неудачных входов по SSH за час: 6", t)
        self.assertIn("Заблокировано ботом: 3 (автобан 1, вручную 2)", t)
        self.assertIn("Порты наружу: tcp/22, tcp/443, udp/68", t)
        self.assertNotIn("Контейнеры", t)
        lines = t.splitlines()
        self.assertLess(lines.index("✅ служба ssh: running"),
                        [i for i, x in enumerate(lines) if "Неудачных входов" in x][0])

    def test_no_helper_hides_bans_and_no_state_keeps_old_card(self):
        t = self.card(checks.AlertState(), banned_fn=lambda: None, ports_fn=lambda: None)
        self.assertIn("Неудачных входов по SSH за час: 0", t)
        self.assertNotIn("Заблокировано", t)
        self.assertNotIn("Порты наружу", t)
        t = self.card(None)
        self.assertNotIn("служба", t)
        self.assertNotIn("Неудачных входов", t)

    def test_bot_status_uses_state_and_helper(self):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        with mock.patch.object(bot.ACT, "_helper", return_value=(True, '["203.0.113.5"]')):
            self.assertEqual(bot.banned_ips(), ["203.0.113.5"])
        with mock.patch.object(bot.ACT, "_helper", return_value=(False, "нет прав")):
            self.assertIsNone(bot.banned_ips())
        with mock.patch.object(bot.ACT, "_helper", return_value=(True, "{oops")):
            self.assertIsNone(bot.banned_ips())
        with mock.patch.object(checks, "status_text", return_value="S") as f:
            self.assertEqual(bot.status_text(), "S")
        self.assertIs(f.call_args.args[1], bot.STATE)


class HealthTest(unittest.TestCase):
    """Упавшие службы systemd и часы (NTP, расхождение с другим сервером)."""
    CFG = {"thresholds": {"duration_sec": 300}, "remind_min": 0, "tz": "Europe/Kyiv", "services": ["ssh"],
           "failed_units_ignore": ["cloud-init*", "cloud-final*"]}

    def setUp(self):
        remote.LAST.clear()
        remote.ERRORS.clear()

    def test_parse_failed_units(self):
        text = ("● hetzner-bot.service loaded failed failed Hetzner bot\n"
                "cloud-final.service loaded failed failed Cloud-init final\n"
                "bad;id loaded failed failed x\n")
        self.assertEqual(checks.parse_failed_units(text), ["hetzner-bot.service", "cloud-final.service"])
        r = mock.Mock(returncode=0, stdout="x.service loaded failed failed X\n")
        with mock.patch.object(checks.shutil, "which", return_value="/usr/bin/systemctl"), \
             mock.patch.object(checks, "IS_WINDOWS", False), \
             mock.patch.object(checks.subprocess, "run", return_value=r) as run:
            self.assertEqual(REAL_FAILED_UNITS(), ["x.service"])
        self.assertIn("--state=failed", run.call_args.args[0])
        with mock.patch.object(checks.shutil, "which", return_value=None):
            self.assertIsNone(REAL_FAILED_UNITS())

    def test_ignored_units(self):
        self.assertTrue(checks.failed_ignored("cloud-init-main.service", {}))       # по умолчанию
        self.assertTrue(checks.failed_ignored("ssh.service", {}, ["ssh"]))          # уже есть svc:ssh
        self.assertFalse(checks.failed_ignored("hetzner-bot.service", {}, ["ssh"]))
        self.assertFalse(checks.failed_ignored("cloud-init-main.service", {"failed_units_ignore": []}))

    def test_failed_unit_alert_and_recovery(self):
        st = checks.AlertState()
        with mock.patch.object(checks, "failed_units", return_value=["hetzner-bot.service", "ssh.service",
                                                                     "cloud-init-main.service"]):
            r = checks.evaluate(self.CFG, st)
        self.assertEqual([k for k in r if k.startswith("failed:")], ["failed:hetzner-bot.service"])
        r = {k: v for k, v in r.items() if k.startswith("failed:")}
        out = checks.step(self.CFG, st, T0, results=r)
        self.assertEqual([a.key for a in out], ["failed:hetzner-bot.service"])  # сразу, без duration
        self.assertIn("hetzner-bot.service", out[0].text)
        with mock.patch.object(checks, "failed_units", return_value=None):  # не удалось узнать — не «выздоровела»
            r = {k: v for k, v in checks.evaluate(self.CFG, st).items() if k.startswith("failed:")}
        self.assertTrue(r["failed:hetzner-bot.service"])
        self.assertEqual(checks.step(self.CFG, st, T0 + 60, results=r), [])
        with mock.patch.object(checks, "failed_units", return_value=[]):     # reset-failed / перезапустили
            r = {k: v for k, v in checks.evaluate(self.CFG, st).items() if k.startswith("failed:")}
        self.assertIsNone(r["failed:hetzner-bot.service"])
        out = checks.step(self.CFG, st, T0 + 120, results=r)
        self.assertEqual([a.kind for a in out], ["recovered"])
        with mock.patch.object(checks, "failed_units", return_value=[]):
            self.assertNotIn("failed:hetzner-bot.service", checks.evaluate(self.CFG, st))
        with mock.patch.object(checks, "failed_units", side_effect=AssertionError("не должно вызываться")):
            self.assertNotIn("failed:x", checks.evaluate(dict(self.CFG, failed_units_alerts=False), st))

    def test_failed_unit_not_loud_at_night(self):
        self.assertFalse(checks.is_critical("failed:x.service"))

    def test_time_synced(self):
        def run(stdout, code=0):
            return mock.patch.object(checks.subprocess, "run", return_value=mock.Mock(returncode=code, stdout=stdout))
        with mock.patch.object(checks.shutil, "which", return_value="/usr/bin/timedatectl"), \
             mock.patch.object(checks, "IS_WINDOWS", False):
            with run("NTPSynchronized=yes\n"):
                self.assertTrue(REAL_TIME_SYNCED())
            with run("NTPSynchronized=no\n"):
                self.assertFalse(REAL_TIME_SYNCED())
            with run("", 1):
                self.assertIsNone(REAL_TIME_SYNCED())

    def test_time_alert_waits_half_hour(self):
        st = checks.AlertState()
        with mock.patch.object(checks, "time_synced", return_value=False):
            r = {"time": checks.evaluate(self.CFG, st)["time"]}
        self.assertIn("NTP", r["time"])
        self.assertEqual(checks.step(self.CFG, st, T0, results=r), [])
        self.assertEqual(checks.step(self.CFG, st, T0 + 600, results=r), [])           # 10 мин — ещё рано
        out = checks.step(self.CFG, st, T0 + checks.TIME_GRACE_SEC, results=r)
        self.assertEqual([a.key for a in out], ["time"])
        with mock.patch.object(checks, "time_synced", return_value=None):
            self.assertIsNone(checks.evaluate(self.CFG, st)["time"])

    def remote_eval(self, st, data, now=T0):
        cfg = dict(self.CFG, remote_servers=[{"name": "ovh", "host": "203.0.113.5", "services": ["ssh"]}])
        return remote.evaluate(cfg, st, now, None, lambda *a: (data, ""))

    def test_remote_failed_units_and_ntp(self):
        st = checks.AlertState(path=None)
        data = json.loads(json.dumps(AGENT_DATA))
        r = self.remote_eval(st, data)  # старый агент: таких полей нет — проверок нет
        self.assertFalse([k for k in r if "failed:" in k or k in ("ovh|time", "ovh|clock")])
        data.update(failed_units=["weather-watch.service", "ssh.service", "cloud-final.service"], ntp_synced=False,
                    time=time.time())
        r = self.remote_eval(st, data)
        self.assertEqual([k for k in r if "failed:" in k], ["ovh|failed:weather-watch.service"])
        self.assertTrue(r["ovh|failed:weather-watch.service"].startswith("[ovh] "))
        self.assertIn("NTP", r["ovh|time"])
        self.assertIsNone(r["ovh|clock"])
        data.update(failed_units=[], ntp_synced=True)
        r = self.remote_eval(st, data)
        self.assertIsNone(r["ovh|failed:weather-watch.service"])   # → «Восстановлено»
        self.assertIsNone(r["ovh|time"])
        r = self.remote_eval(st, data)
        self.assertNotIn("ovh|failed:weather-watch.service", r)    # и потом забыта

    def test_remote_clock_skew(self):
        st = checks.AlertState(path=None)
        data = json.loads(json.dumps(AGENT_DATA))
        data["time"] = time.time() - 600
        self.assertIn("отстают на", self.remote_eval(st, data)["ovh|clock"])
        data["time"] = time.time() + 600
        self.assertIn("спешат на", self.remote_eval(st, data)["ovh|clock"])
        self.assertEqual(checks.key_label("ovh|clock"), "ovh · часы сервера")

    def test_agent_reports_failed_units_and_ntp(self):
        a = load_agent()
        r = mock.Mock(returncode=0, stdout="● x.service loaded failed failed X\nbad;id loaded failed failed\n")
        with mock.patch.object(a.subprocess, "run", return_value=r):
            self.assertEqual(a.failed_units(), ["x.service"])
        with mock.patch.object(a.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="NTPSynchronized=no\n")):
            self.assertIs(a.ntp_synced(), False)
        with mock.patch.object(a.subprocess, "run", side_effect=OSError):
            self.assertIsNone(a.failed_units())
            self.assertIsNone(a.ntp_synced())

    def test_no_real_ip_in_remote_docstring(self):
        import re
        ips = re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", remote.__doc__)
        self.assertTrue(all(ip.startswith(("203.0.113.", "198.51.100.", "192.0.2.")) for ip in ips), ips)


KEY1 = "AAAAC3NzaC1lZDI1NTE5AAAAIGq1n3cKTx0Z1mJ1Yq3nY3m1sYp6d7A8m1Qw9mVQyX0a"
KEY2 = "AAAAC3NzaC1lZDI1NTE5AAAAIB0x9lM7t1pK2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p7q"


def make_root(tmp: Path, extra_key: bool = False) -> Path:
    (tmp / "etc/sudoers.d").mkdir(parents=True, exist_ok=True)
    (tmp / "root/.ssh").mkdir(parents=True, exist_ok=True)
    (tmp / "home/ubuntu/.ssh").mkdir(parents=True, exist_ok=True)
    (tmp / "home/svc/.ssh").mkdir(parents=True, exist_ok=True)
    (tmp / "etc/passwd").write_text(
        "root:x:0:0:root:/root:/bin/bash\nubuntu:x:1000:1000::/home/ubuntu:/bin/bash\n"
        "svc:x:999:999::/home/svc:/usr/sbin/nologin\nmonitor:x:998:998::/nonexistent:/usr/sbin/nologin\n")
    (tmp / "etc/group").write_text("root:x:0:\nsudo:x:27:ubuntu\ndocker:x:120:\nubuntu:x:1000:\n")
    (tmp / "etc/sudoers").write_text("root ALL=(ALL) ALL\n")
    (tmp / "etc/sudoers.d/monitor-bot").write_text("monitor ALL=(root) NOPASSWD: /usr/local/sbin/x *\n")
    (tmp / "root/.ssh/authorized_keys").write_text(
        f'# comment\ncommand="/usr/local/sbin/monitor-agent",restrict ssh-ed25519 {KEY1} bot@main\n'
        + (f"ssh-ed25519 {KEY2} intruder\n" if extra_key else ""))
    (tmp / "home/svc/.ssh/authorized_keys").write_text(f"ssh-ed25519 {KEY2} svc\n")   # без оболочки — не считаем
    target = tmp / "secret"
    target.write_text(f"ssh-ed25519 {KEY2} via-symlink\n")
    link = tmp / "home/ubuntu/.ssh/authorized_keys"
    if not link.exists():
        link.symlink_to(target)
    return tmp


class AccessTest(unittest.TestCase):
    """Изменения доступа (ключи SSH, пользователи, sudo) и порты Docker в обход ufw."""

    def setUp(self):
        remote.LAST.clear()
        remote.ERRORS.clear()

    def test_audit_in_helper_and_agent(self):
        root = make_root(Path(tempfile.mkdtemp()))
        h, a = load_helper(), load_agent()
        snap = h.access_audit(str(root))
        self.assertEqual(snap, a.access_audit(str(root)))     # один и тот же код в помощнике и агенте
        self.assertEqual(snap["login_users"], ["root", "ubuntu"])
        self.assertEqual(snap["uid0"], ["root"])
        self.assertEqual(snap["groups"], {"sudo": ["ubuntu"]})
        self.assertEqual(sorted(snap["sudoers"]), ["/etc/sudoers", "/etc/sudoers.d/monitor-bot"])
        self.assertEqual(list(snap["keys"]), ["root"])         # symlink не читаем, у svc нет оболочки
        k = snap["keys"]["root"][0]
        self.assertTrue(k["fp"].startswith("SHA256:"))
        self.assertEqual(k["comment"], "bot@main")
        self.assertIn("restrict", k["opts"])
        self.assertNotIn(KEY1, json.dumps(snap))                # сами ключи не выдаются
        self.assertEqual(k["fp"], a.key_fingerprint(KEY1))     # отпечаток как в журнале sshd

    def test_helper_command_registered(self):
        h = load_helper()
        self.assertIn("access-audit", h.__doc__)
        out = io.StringIO()
        with mock.patch.object(h, "access_audit", return_value={"keys": {}}), mock.patch("sys.stdout", out):
            h.main(["access-audit"])
        self.assertEqual(json.loads(out.getvalue()), {"keys": {}})
        with self.assertRaises(SystemExit), mock.patch("sys.stdout", io.StringIO()):
            h.main(["access-audit", "x"])

    def test_diff_and_events(self):
        h = load_helper()
        tmp = Path(tempfile.mkdtemp())
        old = h.access_audit(str(make_root(tmp)))
        new = h.access_audit(str(make_root(Path(tempfile.mkdtemp()), extra_key=True)))
        new["groups"]["docker"] = ["mallory"]
        new["login_users"].append("mallory")
        new["uid0"].append("toor")
        new["sudoers"]["/etc/sudoers.d/monitor-bot"] = "changed"
        new["sudoers"]["/etc/sudoers.d/evil"] = "x"
        lines = access.diff(old, new)
        text = "\n".join(lines)
        self.assertIn("➕ ключ SSH для root: ssh-ed25519", text)
        self.assertIn("«intruder»", text)
        self.assertIn("mallory в группе docker", text)
        self.assertIn("новый пользователь со входом: mallory", text)
        self.assertIn("uid 0", text)
        self.assertIn("изменён файл sudo: /etc/sudoers.d/monitor-bot", text)
        self.assertIn("новый файл sudo: /etc/sudoers.d/evil", text)
        self.assertEqual(access.diff(old, old), [])
        cfg = {}
        ev, base = access.access_events(cfg, None, old, T0, False)       # первый снимок — норма
        self.assertEqual((ev, base), ([], old))
        ev, base = access.access_events(cfg, old, new, T0, True)          # уведомления выключены — ждём
        self.assertEqual((ev, base), ([], old))
        log = []
        ev, base = access.access_events(cfg, old, new, T0, False, "ovh", log)
        self.assertEqual(base, new)
        self.assertEqual(ev[0].key, "ovh|access")
        self.assertEqual(ev[0].server, "ovh")
        self.assertIn("Изменился доступ", ev[0].text)
        self.assertEqual(log, [[T0, "ovh|access"]])
        self.assertEqual(access.access_events({"access_alerts": False}, old, new, T0, False), ([], old))
        bad = dict(new, keys={"root": [{"fp": "SHA256:x", "comment": "<b>"}]})
        # текст алерта обычный: HTML экранирует отправка (monitor_job), иначе было бы двойное экранирование
        self.assertIn("«<b>»", access.access_events(cfg, old, bad, T0, False)[0][0].text)

    def test_local_check_interval(self):
        st = checks.AlertState()
        calls = []
        snap = {"keys": {}, "sudoers": {"/etc/sudoers": "a"}}

        def fn():
            calls.append(1)
            return dict(snap)
        cfg = {"access_check_min": 10}
        self.assertEqual(access.events(cfg, st, T0, False, False, fn), [])
        self.assertEqual(access.events(cfg, st, T0 + 60, False, False, fn), [])
        self.assertEqual(len(calls), 1)
        snap["sudoers"] = {"/etc/sudoers": "b"}
        out = access.events(cfg, st, T0 + 600, False, True, fn)   # и в тихие часы
        self.assertEqual([a.key for a in out], ["access"])
        self.assertEqual(st.access["sudoers"], {"/etc/sudoers": "b"})

    def test_local_snapshot_old_helper(self):
        helper = TMP / "fake-helper"
        helper.write_text("")
        r = mock.Mock(returncode=2, stdout="unknown command", stderr="")
        access._helper["unsupported_until"] = 0.0
        with mock.patch.object(access.subprocess, "run", return_value=r) as run, \
             mock.patch.object(checks, "IS_WINDOWS", False), mock.patch.object(os, "geteuid", return_value=998, create=True):
            self.assertIsNone(REAL_LOCAL_SNAPSHOT(str(helper)))
            self.assertIsNone(REAL_LOCAL_SNAPSHOT(str(helper)))     # не дёргаем старый помощник каждый раз
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ["sudo", "-n", str(helper), "access-audit"])
        access._helper["unsupported_until"] = 0.0
        ok = mock.Mock(returncode=0, stdout=json.dumps({"keys": {}, "sudoers": {}}), stderr="")
        with mock.patch.object(access.subprocess, "run", return_value=ok), \
             mock.patch.object(checks, "IS_WINDOWS", False), mock.patch.object(os, "geteuid", return_value=998, create=True):
            self.assertEqual(REAL_LOCAL_SNAPSHOT(str(helper)), {"keys": {}, "sudoers": {}})
        self.assertIsNone(REAL_LOCAL_SNAPSHOT(str(TMP / "no-such-helper")))

    def test_public_ports(self):
        self.assertEqual(access.public_ports(
            "0.0.0.0:8080->80/tcp, [::]:8080->80/tcp, 127.0.0.1:5432->5432/tcp, 80/tcp, [::1]:9000->9000/tcp, "
            ":::53->53/udp, 203.0.113.5:443->443/tcp"), ["8080/tcp", "53/udp", "443/tcp"])
        self.assertEqual(access.public_ports(""), [])
        self.assertEqual(access.parse_ports("web\t0.0.0.0:80->80/tcp\ndb\t127.0.0.1:5432->5432/tcp\nq\t\n"),
                         {"web": ["80/tcp"]})

    def test_port_events(self):
        cfg = {}
        ev, known = access.port_events(cfg, [], {"web": ["80/tcp"]}, T0, False, False)
        self.assertEqual([a.key for a in ev], ["dport:web"])
        self.assertIn("127.0.0.1:80:", ev[0].text)
        self.assertEqual(known, ["web 80/tcp"])
        ev, known = access.port_events(cfg, known, {"web": ["80/tcp"]}, T0 + 60, False, False)
        self.assertEqual(ev, [])
        ev, known2 = access.port_events(cfg, known, {"web": ["80/tcp", "443/tcp"]}, T0, False, True)  # ночь
        self.assertEqual((ev, known2), ([], known))
        ev, known = access.port_events(cfg, known, {"web": ["80/tcp", "443/tcp"]}, T0, False, False)
        self.assertEqual(len(ev), 1)
        self.assertIn("443/tcp", ev[0].text)
        self.assertNotIn("80/tcp,", ev[0].text)
        ev, known = access.port_events(cfg, known, {}, T0, False, False)       # закрыли
        self.assertEqual((ev, known), ([], []))
        self.assertEqual(access.port_events(cfg, ["x 1/tcp"], None, T0, False, False), ([], ["x 1/tcp"]))
        self.assertEqual(access.port_events({"docker_port_alerts": False}, [], {"w": ["1/tcp"]}, T0, False, False),
                         ([], []))

    def test_local_exposed_from_poll(self):
        with mock.patch.dict(checks._poll, ts=time.time(), states={}, info={}, ports="web\t0.0.0.0:80->80/tcp\n"):
            self.assertEqual(REAL_LOCAL_EXPOSED(), {"web": ["80/tcp"]})
        with mock.patch.dict(checks._poll, ts=time.time(), states={}, info={}, ports=None), \
             mock.patch.object(checks, "docker_via_helper", return_value=True):
            self.assertIsNone(REAL_LOCAL_EXPOSED())             # старый помощник: не знаем

    def test_step_runs_access_events(self):
        cfg = {"thresholds": {}, "containers": ["web"], "remind_min": 0, "tz": "UTC"}
        st = checks.AlertState()
        with mock.patch.object(access, "local_exposed", return_value={"web": ["80/tcp"]}), \
             mock.patch.object(checks, "docker_poll", return_value=False), \
             mock.patch.object(checks, "container_states", return_value={"web": "running"}), \
             mock.patch.object(checks, "container_info", return_value={}), \
             mock.patch.object(checks, "evaluate", return_value={}):
            out = checks.step(cfg, st, T0)
        self.assertIn("dport:web", [a.key for a in out])

    def test_remote_access_and_ports(self):
        cfg = {"thresholds": {}, "remind_min": 0, "tz": "UTC",
               "remote_servers": [{"name": "ovh", "host": "203.0.113.5"}]}
        st = checks.AlertState()
        data = json.loads(json.dumps(AGENT_DATA))

        def poll(d):
            remote.evaluate(cfg, st, T0, None, lambda *a: (json.loads(json.dumps(d)), ""))
            return [a for a in remote.events(cfg, st, T0, False, False) if a.key and ("access" in a.key or "dport" in a.key)]
        self.assertEqual(poll(data), [])                       # старый агент: ни доступа, ни портов
        self.assertEqual(st.remote_access, {})
        data["access"] = {"keys": {"root": [{"type": "ssh-ed25519", "fp": "SHA256:aaa", "comment": "me"}]},
                          "sudoers": {}, "login_users": ["root"]}
        data["containers"]["app"]["ports"] = "0.0.0.0:8080->80/tcp"
        out = poll(data)
        self.assertEqual([a.key for a in out], ["ovh|dport:app"])   # доступ: первый снимок — норма
        data["access"]["keys"]["root"].append({"type": "ssh-rsa", "fp": "SHA256:bbb", "comment": "new"})
        out = poll(data)
        self.assertEqual([a.key for a in out], ["ovh|access"])
        self.assertEqual(out[0].server, "ovh")
        self.assertIn("SHA256:bbb", out[0].text)


class ReportTest(unittest.TestCase):
    """Отчёт о состоянии серверов: снимки, период, разделы своего и другого сервера."""

    def setUp(self):
        import incidents
        import report
        self.r = report
        db = Path(tempfile.mkdtemp()) / "metrics.db"
        self.inc = incidents.Incidents(db)
        self.store = report.Store(db)
        self.hist = history.History(db)
        self.cfg = {"tz": "UTC", "thresholds": {"ram": 90, "disk": 90}, "server_name": "hetzner",
                    "offsite_max_age_h": 48}
        self.utc = ZoneInfo("UTC")

    def test_store_keeps_last_snapshot_per_day(self):
        for i in range(48):  # 2 суток по часу, 20 дней назад
            self.store.add_snapshot("", {"i": i}, T0 - 20 * 86400 + i * 3600, self.utc)
        self.store.add_snapshot("ovh", {"i": 100}, T0, self.utc)
        self.store.cleanup(T0, self.utc, force=True)
        old = self.store.snapshots("", 0, T0)
        self.assertLessEqual(len(old), 3)                     # от каждого дня остался последний
        self.assertEqual(old[-1][1], {"i": 47})
        self.assertEqual(self.store.snapshot_before("ovh", T0)[1], {"i": 100})
        self.assertIsNone(self.store.snapshot_before("ovh", T0 - 1))

    def test_parse_date(self):
        from datetime import date
        today = date(2026, 11, 29)
        self.assertEqual(self.r.parse_date("25.11", today), date(2026, 11, 25))
        self.assertEqual(self.r.parse_date("30.12", today), date(2025, 12, 30))  # ещё не было — прошлый год
        self.assertEqual(self.r.parse_date("2026-11-01", today), date(2026, 11, 1))
        self.assertEqual(self.r.parse_date("01.11.2026", today), date(2026, 11, 1))
        self.assertIsNone(self.r.parse_date("вчера", today))
        self.assertIsNone(self.r.parse_date("32.13", today))

    def test_sections_separate_servers_and_attention(self):
        now = T0
        for i in range(100):
            self.hist.record(fake_sample(10 + i % 5, 50 + i % 40, 40, i * 1000, i * 500), now - 86000 + i * 600)
        self.inc.open("ctr:web", "❌ web", now - 5000)
        self.inc.close("ctr:web", now - 4000)
        self.inc.open("ovh|down", "[ovh] 📡", now - 3000)
        self.inc.close("ovh|down", now - 2400)
        self.inc.open("ovh|failed:x.service", "x", now - 1000)    # ещё идёт
        self.inc.event("log:web", "🔁 Контейнер web перезапустился", now - 3900)
        self.inc.event("log:web", "⚠️ Ошибки в логах web: 3 строк", now - 3000)
        self.inc.event("deploy:web", "🚀 Деплой: web", now - 2000)
        self.inc.event("autoban", "🚫 Автобан: 1.2.3.4 (12 попыток); 5.6.7.8 (10 попыток)", now - 100)
        self.inc.event("ovh|log:bot", "🔁 Контейнер bot перезапустился", now - 500)
        self.inc.event("ovh|event", "🔐 Вход по SSH: root 1.1.1.1 (publickey)", now - 400)
        self.store.add_snapshot("ovh", {"f2b_total": 10, "ssh_fail": 100}, now - 90000, self.utc)
        live = {"boot": now - 3 * 86400, "load": [0.1, 0.2, 0.3], "disks": {"/": [41, 10 ** 10]},
                "failed": [], "services": {"ssh": "running"}, "ntp": True,
                "ctrs": {"web": {"state": "running", "health": ""}},
                "upd": {"n": 3, "sec": 1, "held": 1}, "reboot": False, "banned": 7,
                "baks": [{"path": "/var/backups/w", "age_h": 5, "max_age_h": 26, "bad": False}], "pc_age_h": 60}
        own = self.r.server_section(self.cfg, "hetzner", "", now - 86400, now, now, inc=self.inc, hist=self.hist,
                                    store=self.store, live=live)
        self.assertIn("🖥 <b>hetzner</b>", own)
        self.assertIn("Аптайм: 3 д 0 ч 0 мин", own)
        self.assertIn("CPU: в среднем", own)
        self.assertIn("Инцидентов: 1", own)                          # ovh|down — не наш
        self.assertIn("Перезапуски (сбои): web — 1", own)
        self.assertIn("Деплои и ручные перезапуски: web — 1", own)
        self.assertIn("Ошибки в логах: web — 1", own)
        self.assertIn("автобан 2 IP; заблокировано сейчас: 7", own)
        self.assertIn("Обновления: 3", own)
        self.assertIn("NTP синхронизирован", own)
        self.assertNotIn("Вход по SSH", own)
        att = own.split("На что обратить внимание")[1]
        self.assertIn("обновления безопасности: 1", att)
        self.assertIn("ПК давно не забирал копии: 60 ч", att)
        self.assertIn("ошибки в логах: web", att)

        rlive = {"failed": ["x.service"], "ctrs": {"bot": {"state": "exited", "health": ""}},
                 "f2b_total": 14, "banned": 2, "ssh_fail": 130, "ntp": False}
        ovh = self.r.server_section(self.cfg, "ovh", "ovh", now - 86400, now, now, inc=self.inc, hist=None,
                                    store=self.store, live=rlive)
        self.assertIn("Метрик за этот период нет", ovh)
        self.assertIn("Инцидентов: 2", ovh)
        self.assertIn("Перезапуски (сбои): bot — 1", ovh)
        self.assertIn("Входов по SSH (о которых сообщал бот): 1", ovh)
        self.assertIn("Неудачных попыток входа: 30", ovh)
        self.assertIn("fail2ban 4 IP; заблокировано сейчас: 2", ovh)
        att = ovh.split("На что обратить внимание")[1]
        self.assertIn("сервер был недоступен: 10 мин", att)
        self.assertIn("не решено сейчас: x.service", att)
        self.assertIn("службы не работают: x.service", att)
        self.assertIn("контейнеры не в порядке: bot (exited)", att)
        self.assertIn("часы не синхронизируются", att)

    def test_past_date_uses_snapshot_and_daily(self):
        from datetime import date
        day = date(2026, 11, 20)
        since, until = self.r.day_bounds(day, self.utc)
        self.store.add_snapshot("", {"boot": since - 3600, "ntp": True, "upd": {"n": 0}}, until - 600, self.utc)
        self.store.set_daily("", "2026-11-20", {"points": 1000, "first": since, "last": until - 60, "rx": 0, "tx": 0,
                                                 "cpu_avg": 7.0, "cpu_max": 80.0, "cpu_max_ts": since + 3600})
        texts = self.r.build(self.cfg, checks.AlertState(), self.inc, self.hist, self.store, "date", until + 86400,
                             day, None, live_fn=mock.Mock(side_effect=AssertionError("не нужно")))
        self.assertEqual(len(texts), 1)
        self.assertIn("Отчёт за 20.11.2026", texts[0])
        self.assertIn("CPU: в среднем 7%, пик 80% (20.11 01:00)", texts[0])
        self.assertIn("Состояние — на 20.11 23:50", texts[0])
        self.assertIn("Обновления: нет", texts[0])
        texts = self.r.build(self.cfg, checks.AlertState(), self.inc, self.hist, self.store, "date",
                             since - 10, day, None)
        self.assertIn("ещё не наступила", texts[0])
        empty = self.r.build(self.cfg, checks.AlertState(), self.inc, self.hist, self.store, "date",
                             until + 86400, date(2026, 10, 1), None)[0]
        self.assertIn("Снимка состояния на этот момент нет", empty)
        self.assertIn("Метрик за этот период нет", empty)

    def test_long_text_is_cut(self):
        self.assertLessEqual(len(self.r._fit("строка\n" * 2000)), self.r.MSG_MAX)

    def test_month_grid(self):
        from datetime import date
        rows = self.r.month_grid(2026, 11, date(2026, 11, 29), date(2026, 10, 15))
        cbs = [d for row in rows for __, d in row]
        self.assertIn("rep:cal:202610", cbs)                  # назад можно: в октябре данные есть
        self.assertNotIn("rep:cal:202612", cbs)               # вперёд — нет
        self.assertIn("rep:day:20261129", cbs)
        self.assertNotIn("rep:day:20261130", cbs)            # будущее
        self.assertTrue(all(len(row) == 7 for row in rows[1:]))
        self.assertTrue(all(len(d.encode()) <= 64 for d in cbs))
        oct_rows = self.r.month_grid(2026, 10, date(2026, 11, 29), date(2026, 10, 15))
        oct_cbs = [d for row in oct_rows for __, d in row]
        self.assertNotIn("rep:day:20261014", oct_cbs)
        self.assertIn("rep:day:20261015", oct_cbs)

    def test_local_snapshot_and_record(self):
        st = checks.AlertState()
        st.ssh_fail_total = {"": 12}
        old = checks.LAST_SAMPLE
        checks.LAST_SAMPLE = dict(fake_sample(5, 30, 40, 0, 0), uptime=7200,
                                  disks={"/": NS(percent=40.0, free=5 * 2 ** 30)})
        try:
            with mock.patch.object(checks, "service_state", return_value="running"), \
                 mock.patch.object(checks, "container_states", return_value={"web": "running"}), \
                 mock.patch.object(checks, "container_info", return_value={"web": {"health": "healthy", "restarts": 1}}):
                cfg = dict(self.cfg, services=["ssh"], containers=["web"])
                snap = self.r.local_snapshot(cfg, st, None, T0, banned_fn=lambda: ["1.2.3.4"],
                                             watched_fn=lambda now: [], offsite_fn=lambda: {"ts": T0 - 3600})
                self.r.record(self.store, cfg, st, self.hist, None, T0, banned_fn=lambda: None)
        finally:
            checks.LAST_SAMPLE = old
        self.assertEqual(snap["boot"], T0 - 7200)
        self.assertEqual(snap["banned"], 1)
        self.assertEqual(snap["ctrs"]["web"]["health"], "healthy")
        self.assertEqual(snap["pc_age_h"], 1)
        self.assertEqual(snap["ssh_fail"], 12)
        self.assertEqual(snap["services"], {"ssh": "running"})
        self.assertIsNotNone(self.store.snapshot_before("", T0))

    def test_remote_snapshot(self):
        import remote
        cfg = dict(self.cfg, remote_servers=[{"name": "ovh", "host": "h", "containers_auto": True}])
        st = checks.AlertState()
        data = {"time": T0, "uptime": 3600, "failed_units": ["cloud-init.service", "x.service"], "ntp_synced": True,
                "containers": {"bot": {"state": "running", "restarts": 2}},
                "fail2ban": {"sshd": {"banned": 3, "total": 40}},
                "backups": [{"path": "/b", "max_age_h": 26, "exists": True, "newest": ["f", 1, T0 - 7200]}]}
        with mock.patch.dict(remote.LAST, {"ovh": {"ts": T0, "data": data}}, clear=True):
            snap = self.r.remote_snapshot("ovh", cfg, st, T0)
            self.assertIsNone(self.r.remote_snapshot("ovh", cfg, st, T0 + 3600))   # ответ устарел
        self.assertEqual(snap["failed"], ["x.service"])                            # cloud-init в исключениях
        self.assertEqual((snap["banned"], snap["f2b_total"]), (3, 40))
        self.assertEqual(snap["baks"][0]["age_h"], 2)
        self.assertEqual(snap["ctrs"]["bot"]["state"], "running")

    def test_remote_event_without_key_keeps_server(self):
        self.assertEqual(checks.event_key(checks.Alert("🔐 x", None, "event", server="ovh")), "ovh|event")
        self.assertEqual(checks.event_key(checks.Alert("🔁 x", "ovh|log:bot", "event", server="ovh")), "ovh|log:bot")
        self.assertIsNone(checks.event_key(checks.Alert("🔐 x", None, "event")))

    def test_ssh_fail_counter(self):
        import security
        st = checks.AlertState()
        security.record_failures(st, {"1.2.3.4": 3, "5.6.7.8": 2}, T0)
        security.record_failures(st, {"1.2.3.4": 1}, T0 + 60)
        self.assertEqual(st.ssh_fail_total[""], 6)


class ReportBotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_keyboard_menu_and_buttons(self):
        b = self.bot
        b.S.reset()
        texts = [x.text for row in b.main_kb().keyboard for x in row]
        self.assertIn("📋 Отчёт", texts)
        self.assertIn("report", [c for c, __ in b.COMMANDS])

    def test_servers_keyboard_and_old_buttons(self):
        b = self.bot
        b.S.reset()
        self.assertEqual([[x.text for x in r] for r in b.main_kb().keyboard],
                         [["🖥 Серверы", "🚨 Алерты", "📣 Хостинги"], ["📋 Отчёт", "💰 Оплата", "📦 Тарифы"],
                          ["⬆️ Обновления", "🛠 Настройки"]])
        # новая кнопка на любом языке и кнопки старой клавиатуры, которая ещё осталась у пользователя
        for text, key in (("🖥 Servers", b.B_SERVERS), ("📊 Статус", b.B_STATUS), ("🔝 Процессы", b.B_PROCS),
                          ("⚙️ Службы", b.B_SERVICES)):
            upd = mock.MagicMock()
            upd.effective_message.text = text
            fakes = {k: mock.AsyncMock() for k in b.TEXT_BUTTONS}
            with mock.patch.dict(b.TEXT_BUTTONS, fakes):
                asyncio.run(b.on_text(upd, mock.MagicMock()))
            self.assertEqual([k for k, f in fakes.items() if f.await_count], [key], text)

    def test_report_command(self):
        b = self.bot
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.bot.send_message = mock.AsyncMock()
        ctx.args = []
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("Отчёт о состоянии серверов", upd.effective_message.reply_text.await_args.args[0])
        with mock.patch.object(b.report, "local_snapshot", return_value={}):
            ctx.args = ["week"]
            asyncio.run(b.cmd_report(upd, ctx))
            self.assertIn("Отчёт за неделю", ctx.bot.send_message.await_args.args[1])
        ctx.args = ["2020-01-01"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("Отчёт за 01.01.2020", ctx.bot.send_message.await_args.args[1])
        ctx.args = ["abc"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("Не понял дату", upd.effective_message.reply_text.await_args.args[0])
        ctx.args = ["2099-01-01"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("ещё не наступила", upd.effective_message.reply_text.await_args.args[0])

    def test_billing_button_and_command(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        self.assertIn("💰 Оплата", [x.text for row in b.main_kb().keyboard for x in row])
        q, upd = press("bill:new")  # ключей нет — инструкция, в сеть не ходим
        self.assertIn("API tokens", upd.effective_message.reply_text.await_args.args[0])
        with mock.patch.object(b.BILL, "text", return_value="💰 цена") as t:
            q, upd = press("bill:r")
            self.assertTrue(t.call_args.args[2])  # «Обновить» — мимо кэша
            self.assertEqual(q.edit_message_text.await_args.args[0], "💰 цена")
            upd = mock.MagicMock()
            upd.effective_chat.id = 42
            upd.effective_chat.type = "private"
            upd.effective_message.text = "💰 Billing"
            upd.effective_message.reply_text = mock.AsyncMock()
            asyncio.run(b.on_text(upd, mock.MagicMock()))
            self.assertEqual(upd.effective_message.reply_text.await_args.args[0], "💰 цена")
        ctx = mock.MagicMock()
        ctx.args = ["setup"]
        asyncio.run(b.cmd_billing(upd, ctx))
        self.assertIn("createToken", upd.effective_message.reply_text.await_args.args[0])
        q, upd = press("bill:setup")
        self.assertIn("config.yaml", upd.effective_message.reply_text.await_args.args[0])

    def test_billing_remind_job(self):
        b = self.bot
        ctx = mock.MagicMock()
        ctx.bot.send_message = mock.AsyncMock()
        with mock.patch.object(b.BILL, "reminders", return_value=["💰 скоро"]) as r:
            asyncio.run(b.billing_remind_job(ctx))
            self.assertEqual(r.call_args.args[2], (7, 1))
        self.assertEqual(ctx.bot.send_message.await_args.args[1], "💰 скоро")
        with mock.patch.object(b.BILL, "reminders", side_effect=RuntimeError("нет связи")):
            asyncio.run(b.billing_remind_job(ctx))  # ошибка API не роняет задачу

    def test_news_button_and_command(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        with mock.patch.object(b.statusfeed, "view_text", return_value="📣 новости") as v:
            upd = mock.MagicMock()
            upd.effective_chat.id = 42
            upd.effective_chat.type = "private"
            upd.effective_message.text = "📣 Hosting"
            upd.effective_message.reply_text = mock.AsyncMock()
            asyncio.run(b.on_text(upd, mock.MagicMock()))
            self.assertEqual(upd.effective_message.reply_text.await_args.args[0], "📣 новости")
            self.assertFalse(v.call_args.args[3])  # из кэша
            q, upd = press("news:r")
            self.assertTrue(v.call_args.args[3])  # «Обновить» — заново
            self.assertEqual(q.edit_message_text.await_args.args[0], "📣 новости")
        self.assertIn("hosting", [c for c, __ in b.COMMANDS])

    def test_status_feed_job(self):
        b = self.bot
        ctx = mock.MagicMock()
        ctx.bot.send_message = mock.AsyncMock()
        with mock.patch.object(b.statusfeed, "check", return_value=(["📣 новость"], ["X: нет связи"])),                 mock.patch.object(b.checks, "in_quiet_hours", return_value=True),                 mock.patch.object(b.STATE, "save"):
            asyncio.run(b.status_feed_job(ctx))
        self.assertEqual(ctx.bot.send_message.await_args.args[1], "📣 новость")
        self.assertTrue(ctx.bot.send_message.await_args.kwargs["disable_notification"])  # тихие часы — без звука
        ctx.bot.send_message.reset_mock()
        with mock.patch.object(b.statusfeed, "check", side_effect=RuntimeError("x")):
            asyncio.run(b.status_feed_job(ctx))  # ошибка не роняет задачу
        ctx.bot.send_message.assert_not_awaited()

    def test_stock_upgrade_several_plans(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        self.all_callbacks = BotButtonsTest.all_callbacks.__get__(self)
        b.S.unset("stock_watch")
        b.STATE.stock = {}
        both = {"hetzner": "t", "ovh": {"endpoint": "ovh-ca"}, "manual": []}
        srv = {"id": 7, "name": "srv", "location": {"name": "fsn1"},
               "server_type": {"name": "cx23", "cores": 2, "memory": 4, "disk": 40, "architecture": "x86"}}
        types = [{"name": n, "cores": c, "memory": m, "disk": d, "architecture": "x86", "prices": [],
                  "locations": [{"name": "fsn1", "available": False}]} for n, c, m, d in
                 [("cx33", 4, 8, 80), ("cx43", 8, 16, 160)]]
        vps = {"name": "vps-x.vps.ovh.net", "display": "vps-x", "plan": "vps-2027-model1", "dc": "UK",
               "upgrades": ["vps-2027-model3", "vps-2027-model4"]}
        try:
            with mock.patch.object(b.report_menu.billing, "configured", return_value=both), \
                 mock.patch.object(b.STOCK, "hetzner_servers", return_value=[srv]), \
                 mock.patch.object(b.STOCK, "hetzner_types", return_value=types), \
                 mock.patch.object(b.STOCK, "ovh_vps", return_value=[vps]), \
                 mock.patch.object(b.STOCK, "ovh_datacenters", return_value={"UK": False}), \
                 mock.patch.object(b.STOCK, "check", return_value=({}, [])), \
                 mock.patch.object(b.STATE, "save"), mock.patch("jobs.reschedule"):
                q, upd = press("stk:up:h:7")
                self.assertIn("stk:aum:h:7", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
                q, upd = press("stk:aum:h:7")
                cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
                self.assertIn("stk:aut:h:7:cx33", cbs)
                self.assertNotIn("stk:au:7:+", cbs)
                press("stk:aut:h:7:cx33")
                q, upd = press("stk:aut:h:7:cx43")
                self.assertIn("Выбрано: CX33, CX43", q.edit_message_text.await_args.args[0])
                q, upd = press("stk:au:7:+")
                self.assertIn("👁 Слежу за апгрейдом: srv → CX33 / CX43", q.edit_message_text.await_args.args[0])
                self.assertEqual(b.CFG["stock_watch"][-1],
                                 {"p": "hetzner", "plan": "cx33,cx43", "loc": "fsn1", "for": "srv"})
                q, upd = press("stk:up:o:vps-x.vps.ovh.net")
                self.assertIn("stk:aum:o:vps-x.vps.ovh.net",
                              self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
                press("stk:aum:o:vps-x.vps.ovh.net")
                press("stk:aut:o:vps-x.vps.ovh.net:vps-2027-model3")
                q, upd = press("stk:aut:o:vps-x.vps.ovh.net:vps-2027-model4")
                cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
                for d in cbs:
                    self.assertLessEqual(len(d.encode()), 64, d)
                q, upd = press("stk:auo:vps-x.vps.ovh.net:+")
                self.assertEqual(b.CFG["stock_watch"][-1], {"p": "ovh", "plan": "vps-2027-model3,vps-2027-model4",
                                                             "loc": "UK", "for": "vps-x"})
                # правка: тарифы записи апгрейда — экран апгрейда с галочками нынешних тарифов, «💾 Сохранить»
                q, upd = press("stk:ep:1")
                text = q.edit_message_text.await_args.args[0]
                self.assertIn("Выбрано: CX33, CX43", text)
                rows = q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                self.assertIn("💾 Сохранить (2)", [x.text for r in rows for x in r])
                self.assertEqual(rows[-1][0].callback_data, "stk:ed")
                press("stk:aut:h:7:cx43")
                q, upd = press("stk:au:7:+")
                self.assertIn("✏️ Запись 1 изменена", q.edit_message_text.await_args.args[0])
                self.assertEqual(b.CFG["stock_watch"][0], {"p": "hetzner", "plan": "cx33", "loc": "fsn1", "for": "srv"})
                self.assertEqual(len(b.CFG["stock_watch"]), 2)
                q, upd = press("stk:ep:2")
                self.assertIn("💾 Сохранить (2)", [x.text for r in q.edit_message_text.await_args.kwargs[
                    "reply_markup"].inline_keyboard for x in r])
                press("stk:aut:o:vps-x.vps.ovh.net:vps-2027-model4")
                press("stk:auo:vps-x.vps.ovh.net:+")
                self.assertEqual(b.CFG["stock_watch"][1], {"p": "ovh", "plan": "vps-2027-model3", "loc": "UK",
                                                           "for": "vps-x"})
                self.assertEqual(b.stock_menu.STOCK_EDIT, {})
        finally:
            b.S.unset("stock_watch")

    def test_stock_edit_records(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        self.all_callbacks = BotButtonsTest.all_callbacks.__get__(self)
        b.S.set("stock_watch", [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"},
                                {"p": "hetzner", "plan": "cx43", "loc": "*", "for": "srv"},
                                {"p": "ovh", "plan": "vps-2027-model1", "loc": "BHS,GRA"}])
        b.STATE.stock = {"hetzner|cx33|fsn1": ["fsn1"]}
        states = {"BHS": "ok", "GRA": "win", "UK": "none"}
        try:
            with mock.patch.object(b.STATE, "save"), mock.patch("jobs.reschedule"), \
                 mock.patch.object(b.STOCK, "check", return_value=({}, [])), \
                 mock.patch.object(b.STOCK, "ovh_states", return_value=states):
                q, upd = press("stk")
                self.assertIn("stk:ed", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
                def bare(markup):  # без короткой метки записи в конце
                    return [re.sub(r":[0-9a-f]{6}$", "", c) for c in self.all_callbacks(markup)]
                q, upd = press("stk:ed")
                self.assertEqual(bare(q.edit_message_text.await_args.kwargs["reply_markup"]),
                                 ["stk:e:1", "stk:e:2", "stk:e:3", "stk"])
                q, upd = press("stk:e:1")
                cbs = bare(q.edit_message_text.await_args.kwargs["reply_markup"])
                self.assertIn("✅ Hetzner CX33", q.edit_message_text.await_args.args[0])
                # двигаем только внутри раздела: запись 2 — апгрейд, соседи 1 и 3 — новый сервер
                self.assertEqual(cbs, ["stk:el:1", "stk:mv:1:d", "stk:d:1", "stk:ed"])
                q, upd = press("stk:e:2")
                self.assertEqual(bare(q.edit_message_text.await_args.kwargs["reply_markup"]),
                                 ["stk:ep:2", "stk:d:2", "stk:ed"])
                rid1 = b.stock_menu._rid(b.CFG["stock_watch"][0])  # метка CX33, пока она первая
                q, upd = press("stk:mv:1:d")
                self.assertEqual([w["plan"] for w in b.CFG["stock_watch"]], ["vps-2027-model1", "cx43", "cx33"])
                self.assertIn("stk:mv:3:u", bare(q.edit_message_text.await_args.kwargs["reply_markup"]))
                # кнопка из старого сообщения: номер 1, но запись с этой меткой теперь третья
                q, upd = press(f"stk:e:1:{rid1}")
                self.assertIn("CX33", q.edit_message_text.await_args.args[0])
                self.assertIn(f"stk:d:3:{rid1}", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
                q, upd = press("stk:d:1:abcdef")  # такой записи уже нет — ничего не убираем
                self.assertIn("Список изменился", q.edit_message_text.await_args.args[0])
                self.assertEqual(len(b.CFG["stock_watch"]), 3)
                # локации записи OVH: галочки нынешних, сохранение заменяет запись на месте
                q, upd = press("stk:el:1")
                self.assertIn("Выбрано: BHS (Монреаль), GRA (Гравлин)", q.edit_message_text.await_args.args[0])
                rows = q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                self.assertIn("💾 Сохранить (2)", [x.text for r in rows for x in r])
                self.assertEqual(rows[-1][0].callback_data, "stk:ed")
                press("stk:at:o:vps-2027-model1:GRA")
                q, upd = press("stk:aw:o:vps-2027-model1:+")
                self.assertIn("✏️ Запись 1 изменена", q.edit_message_text.await_args.args[0])
                self.assertEqual(b.CFG["stock_watch"][0], {"p": "ovh", "plan": "vps-2027-model1", "loc": "BHS"})
                self.assertEqual(len(b.CFG["stock_watch"]), 3)
                # правка начата и брошена — обычное добавление потом не заменяет запись
                press("stk:el:1")
                press("stk:add")
                q, upd = press("stk:aw:o:vps-2027-model1:UK")
                self.assertEqual(len(b.CFG["stock_watch"]), 4)
                q, upd = press("stk:d:4")
                self.assertIn("🗑 Убрано", q.edit_message_text.await_args.args[0])
                self.assertEqual(len(b.CFG["stock_watch"]), 3)
        finally:
            b.S.unset("stock_watch")
            b.stock_menu.STOCK_EDIT.clear()
            b.stock_menu.STOCK_SEL.clear()

    def test_stock_buttons(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        self.all_callbacks = BotButtonsTest.all_callbacks.__get__(self)
        b.S.unset("stock_watch")
        b.STATE.stock, b.STATE.stock_at = {}, 0.0
        locs = {"fsn1": False, "nbg1": True}
        with mock.patch.object(b.STATE, "save"), \
             mock.patch.object(b.STOCK, "check", return_value=({"hetzner|cx33|fsn1": []}, [])), \
             mock.patch.object(b.STOCK, "locations", return_value=locs), \
             mock.patch.object(b.STOCK, "hetzner_types", return_value=[
                 {"name": "cx33", "locations": [{"name": "fsn1", "available": False}]},
                 {"name": "cx22", "locations": [{"name": "fsn1", "available": True, "deprecation": {"x": 1}}]}]), \
             mock.patch.object(b.STOCK, "ovh_plans", return_value=[{"plan": "vps-2027-model1", "name": "VPS-1"}]), \
             mock.patch("jobs.reschedule") as resch:
            q, upd = press("stk")
            self.assertIn("пока ничего — кнопка «🆕 Новый сервер»", q.edit_message_text.await_args.args[0])
            self.assertEqual(self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]),
                             ["stk:add", "stk:up"])
            q, upd = press("stk:ah")
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertIn("stk:ah:cx33", cbs)
            self.assertNotIn("stk:ah:cx22", cbs)  # снят с продажи везде
            q, upd = press("stk:ao")
            self.assertIn("stk:ao:vps-2027-model1", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            self.assertIn("stk:sub", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press("stk:sub")
            self.assertIn("stk:sub:GB", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press("stk:sub:GB")
            self.assertEqual(b.CFG["stock_ovh_subsidiary"], "GB")
            self.assertIn("Каталог OVH: GB", q.edit_message_text.await_args.args[0])
            q, upd = press("stk:sub:auto")
            self.assertIsNone(b.CFG.get("stock_ovh_subsidiary"))
            states = {"BHS": "ok", "GRA": "win", "DE": "win", "UK": "none", "WAW": "none"}
            with mock.patch.object(b.STOCK, "ovh_states", return_value=states):
                q, upd = press("stk:ao:vps-2027-model2")  # где нет ничего — спрятано, как на сайте OVH
                text = q.edit_message_text.await_args.args[0]
                cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
                self.assertIn("✅ BHS (Монреаль)", text)
                self.assertIn("⏳ GRA (Гравлин)", text)
                self.assertNotIn("Лондон", text)
                self.assertIn("Скрыто 2", text)
                self.assertNotIn("stk:aw:o:vps-2027-model2:UK", cbs)
                self.assertIn("stk:aw:o:vps-2027-model2:GRA", cbs)
                self.assertIn("stk:ao:vps-2027-model2:all", cbs)
                labels = [x.text for row in q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                          for x in row]
                self.assertIn("✅ BHS (Монреаль)", labels)  # и на кнопках с городом
                order = [x for row in q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                         for x in row if x.url]
                self.assertEqual([x.text for x in order], ["🛒 Заказать VPS-2 (2027)"])
                self.assertTrue(order[0].url.endswith("/vps/configurator/?planCode=vps-2027-model2"))
                q, upd = press("stk:am:o:vps-2027-model2")
                labels = [x.text for row in q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                          for x in row]
                self.assertIn("⬜ ⏳ GRA (Гравлин)", labels)
                q, upd = press("stk:ao:vps-2027-model2:all")
                text = q.edit_message_text.await_args.args[0]
                cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
                self.assertIn("❌ UK (Лондон)", text)
                self.assertIn("stk:aw:o:vps-2027-model2:UK", cbs)
                self.assertNotIn("stk:ao:vps-2027-model2:all", cbs)
            q, upd = press("stk:ah:cx33")
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertIn("stk:aw:h:cx33:fsn1", cbs)
            self.assertIn("stk:aw:h:cx33:*", cbs)
            self.assertIn("https://console.hetzner.com/projects",
                          [x.url for row in q.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
                           for x in row])  # NBG1 ✅ — есть кнопка заказа
            for d in cbs:
                if d is not None:  # у кнопки-ссылки callback_data нет
                    self.assertLessEqual(len(d.encode()), 64, d)
            self.assertIn("stk:am:h:cx33", cbs)
            q, upd = press("stk:am:h:cx33")  # несколько локаций галочками
            cbs = self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"])
            self.assertIn("stk:at:h:cx33:nbg1", cbs)
            self.assertNotIn("stk:aw:h:cx33:+", cbs)  # пока ничего не выбрано
            press("stk:at:h:cx33:fsn1")
            press("stk:at:h:cx33:hel1")
            q, upd = press("stk:at:h:cx33:hel1")  # повторное нажатие снимает галочку (hel1 у тарифа и нет)
            q, upd = press("stk:at:h:cx33:nbg1")
            self.assertIn("Выбрано: FSN1 (Фалькенштайн), NBG1 (Нюрнберг)", q.edit_message_text.await_args.args[0])
            q, upd = press("stk:aw:h:cx33:+")
            self.assertIn("👁 Добавлено: Hetzner CX33 · FSN1 (Фалькенштайн), NBG1", q.edit_message_text.await_args.args[0])
            self.assertEqual(b.CFG["stock_watch"], [{"p": "hetzner", "plan": "cx33", "loc": "fsn1,nbg1"}])
            b.S.set("stock_watch", [])
            b.STATE.stock = {}
            q, upd = press("stk:aw:h:cx33:fsn1")
            text = q.edit_message_text.await_args.args[0]
            self.assertIn("👁 Добавлено: Hetzner CX33 · FSN1", text)
            self.assertIn("1. ❌ Hetzner CX33 · FSN1", text)
            self.assertEqual(b.CFG["stock_watch"], [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"}])
            self.assertEqual(b.STATE.stock, {"hetzner|cx33|fsn1": []})  # первая проверка запомнена, без уведомления
            resch.assert_called()
            q, upd = press("stk:aw:h:cx33:fsn1")
            self.assertIn("уже в списке", q.edit_message_text.await_args.args[0])
            b.STATE.stock = {"hetzner|cx33|fsn1": ["fsn1"]}  # можно заказать — на экране списка кнопка заказа
            rows = b.stock_menu.stock_kb().inline_keyboard
            self.assertEqual((rows[0][0].text, rows[0][0].url), ("🛒 Hetzner CX33", "https://console.hetzner.com/projects"))
            b.STATE.stock = {"hetzner|cx33|fsn1": []}
            self.assertIsNone(b.stock_menu.stock_kb().inline_keyboard[0][0].url)
            q, upd = press("stk:r")
            self.assertTrue(b.STOCK.check.call_args.args[1])  # «Проверить сейчас» — мимо кэша
            q, upd = press("stk:del")  # кнопка старых сообщений ведёт к правке
            rid = b.stock_menu._rid(b.CFG["stock_watch"][0])
            self.assertIn(f"stk:e:1:{rid}", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press(f"stk:e:1:{rid}")
            self.assertIn(f"stk:d:1:{rid}", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press(f"stk:d:1:{rid}")
            self.assertIn("🗑 Убрано", q.edit_message_text.await_args.args[0])
            self.assertEqual(b.CFG["stock_watch"], [])
            self.assertEqual(b.STATE.stock, {})
        q, upd = press("stk:up")  # ключей нет
        self.assertIn("/billing setup", q.edit_message_text.await_args.args[0])
        both = {"hetzner": "t", "ovh": {"endpoint": "ovh-ca"}, "manual": []}
        conf = mock.patch.object(b.report_menu.billing, "configured", return_value=both)
        conf.start()
        self.addCleanup(conf.stop)
        with mock.patch.object(b.STOCK, "hetzner_servers", side_effect=b.report_menu.billing.ApiError("нужен токен")), \
             mock.patch.object(b.STOCK, "ovh_vps", return_value=[]):
            q, upd = press("stk:up")
            self.assertIn("нужен токен", q.edit_message_text.await_args.args[0])
        srv = {"id": 7, "name": "srv", "location": {"name": "fsn1"},
               "server_type": {"name": "cx23", "cores": 2, "memory": 4, "disk": 40, "architecture": "x86"}}
        big = {"name": "cx33", "cores": 4, "memory": 8, "disk": 80, "architecture": "x86",
               "prices": [], "locations": [{"name": "fsn1", "available": False}]}
        vps = {"name": "vps-x.vps.ovh.net", "display": "vps-x", "plan": "vps-2027-model1", "dc": "UK", "upgrades": None}
        with mock.patch.object(b.STOCK, "hetzner_servers", return_value=[srv]), \
             mock.patch.object(b.STOCK, "ovh_vps", return_value=[vps]), \
             mock.patch.object(b.STOCK, "ovh_plans", return_value=[{"plan": "vps-2027-model1", "name": "VPS-1"},
                                                                 {"plan": "vps-2027-model2", "name": "VPS-2"}]), \
             mock.patch.object(b.STOCK, "ovh_datacenters", return_value={"UK": False, "WAW": True}), \
             mock.patch.object(b.STOCK, "hetzner_types", return_value=[big]), \
             mock.patch.object(b.STOCK, "check", return_value=({}, [])), \
             mock.patch.object(b.STATE, "save"), mock.patch("jobs.reschedule"):
            q, upd = press("stk:up")  # два сервера — сначала выбор
            self.assertEqual(self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]),
                             ["stk:up:h:7", "stk:up:o:vps-x.vps.ovh.net", "stk"])
            q, upd = press("stk:up:o:vps-x.vps.ovh.net")
            text = q.edit_message_text.await_args.args[0]
            self.assertIn("Сейчас: VPS-1 (2027), UK (Лондон)", text)
            self.assertIn("❌ VPS-2 (2027)", text)
            self.assertIn("из каталога OVH", text)
            self.assertIn("stk:auo:vps-x.vps.ovh.net:vps-2027-model2",
                          self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press("stk:auo:vps-x.vps.ovh.net:vps-2027-model2")
            self.assertIn("👁 Слежу за апгрейдом: vps-x → VPS-2 (2027)", q.edit_message_text.await_args.args[0])
            self.assertEqual(b.CFG["stock_watch"][-1],
                             {"p": "ovh", "plan": "vps-2027-model2", "loc": "UK", "for": "vps-x"})
            b.S.unset("stock_watch")
            q, upd = press("stk:up:h:7")
            self.assertIn("❌ CX33", q.edit_message_text.await_args.args[0])
            self.assertIn("stk:au:7:cx33", self.all_callbacks(q.edit_message_text.await_args.kwargs["reply_markup"]))
            q, upd = press("stk:au:7:cx33")
            text = q.edit_message_text.await_args.args[0]
            self.assertIn("👁 Слежу за апгрейдом: srv → CX33", text)
            self.assertIn("1. srv → ", text.split("Апгрейд текущего сервера")[1])
            self.assertEqual(b.CFG["stock_watch"], [{"p": "hetzner", "plan": "cx33", "loc": "fsn1", "for": "srv"}])
            q, upd = press("stk:au:99:cx33")
            self.assertIn("Сервер не найден", q.edit_message_text.await_args.args[0])
        self.assertNotIn("stk", self.all_callbacks(b.billing_kb()))  # теперь своя кнопка внизу чата
        upd = mock.MagicMock()
        upd.effective_message.text = "📦 Plans"
        self.assertIs(next(f for k, f in b.buttons.TEXT_BUTTONS.items() if upd.effective_message.text in b.buttons.i18n.variants(k)),
                      b.stock_menu.cmd_stock)
        self.assertIn("stock", [c for c, __ in b.COMMANDS])
        b.S.unset("stock_watch")

    def test_stock_job(self):
        b = self.bot
        ctx = mock.MagicMock()
        ctx.bot.send_message = mock.AsyncMock()
        b.S.set("stock_watch", [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"}])
        b.STATE.stock = {"hetzner|cx33|fsn1": [], "hetzner|old|*": []}
        try:
            with mock.patch.object(b.STOCK, "check", return_value=({"hetzner|cx33|fsn1": ["fsn1"]}, [])), \
                 mock.patch.object(b.checks, "in_quiet_hours", return_value=False), \
                 mock.patch.object(b.STATE, "save"):
                asyncio.run(b.jobs.stock_job(ctx))
            self.assertIn("🟢 <b>Hetzner</b>: тариф CX33 можно заказать", ctx.bot.send_message.await_args.args[1])
            rows = ctx.bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard
            self.assertEqual((rows[0][0].text, rows[0][0].url), ("🛒 Hetzner CX33", "https://console.hetzner.com/projects"))
            self.assertEqual(rows[-1][0].callback_data, "stk:new")
            self.assertEqual(b.STATE.stock, {"hetzner|cx33|fsn1": ["fsn1"]})  # убранные из списка забываются
            ctx.bot.send_message.reset_mock()
            with mock.patch.object(b.STOCK, "check", return_value=({"hetzner|cx33|fsn1": []}, [])), \
                 mock.patch.object(b.checks, "in_quiet_hours", return_value=False), \
                 mock.patch.object(b.STATE, "save"):
                asyncio.run(b.jobs.stock_job(ctx))  # пропал один раз — ещё не «закончился»
                ctx.bot.send_message.assert_not_awaited()
                self.assertEqual(b.STATE.stock, {"hetzner|cx33|fsn1": ["fsn1"]})
                asyncio.run(b.jobs.stock_job(ctx))  # и второй раз подряд — 🔴
                self.assertIn("🔴", ctx.bot.send_message.await_args.args[1])
                self.assertEqual((b.STATE.stock, b.STATE.stock_miss), ({"hetzner|cx33|fsn1": []}, {}))
            ctx.bot.send_message.reset_mock()
            with mock.patch.object(b.STOCK, "check", side_effect=RuntimeError("x")):
                asyncio.run(b.jobs.stock_job(ctx))  # ошибка не роняет задачу
            ctx.bot.send_message.assert_not_awaited()
            app = mock.MagicMock()
            b.jobs.reschedule(app)
            names = [c.kwargs.get("name") for c in app.job_queue.run_repeating.call_args_list]
            self.assertIn("stock", names)
        finally:
            b.S.unset("stock_watch")
            b.STATE.stock = {}

    def test_stock_manual_check_notifies(self):
        """«🔄 Проверить сейчас» заметил 🟢 — уведомление уходит сразу, а не теряется; счётчики пропаж не двигает."""
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        b.S.set("stock_watch", [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"},
                                {"p": "hetzner", "plan": "cx43", "loc": "fsn1"}])
        b.STATE.stock = {"hetzner|cx33|fsn1": [], "hetzner|cx43|fsn1": ["fsn1"]}
        b.STATE.stock_miss = {}
        try:
            with mock.patch.object(b.STOCK, "check", return_value=({"hetzner|cx33|fsn1": ["fsn1"],
                                                                   "hetzner|cx43|fsn1": []}, [])), \
                 mock.patch.object(b.STATE, "save"), \
                 mock.patch.object(b.checks, "in_quiet_hours", return_value=False), \
                 mock.patch.object(b.stock_menu, "broadcast", new=mock.AsyncMock()) as bc:
                press("stk:r")
                bc.assert_awaited_once()
                self.assertIn("🟢 <b>Hetzner</b>: тариф CX33 можно заказать", bc.await_args.args[1])
                self.assertFalse(bc.await_args.kwargs["silent"])
                # CX43 пропал один раз: держится, а ручная проверка счётчик не трогает
                self.assertEqual(b.STATE.stock["hetzner|cx43|fsn1"], ["fsn1"])
                self.assertEqual(b.STATE.stock_miss, {})
                bc.reset_mock()
                press("stk:r")
                bc.assert_not_awaited()  # то же самое — писать не о чем
        finally:
            b.S.unset("stock_watch")
            b.STATE.stock = {}

    def test_stock_loud_night(self):
        b = self.bot
        press = BotButtonsTest.press.__get__(self)
        b.S.set("stock_watch", [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"}])
        b.STATE.mute_until = b.STATE.maint_until = 0.0
        try:
            with mock.patch.object(b.checks, "in_quiet_hours", return_value=True):
                self.assertTrue(b.stock_menu.stock_silent())
                with mock.patch.object(b.STATE, "save"), mock.patch.object(b.STOCK, "check", return_value=({}, [])):
                    q, upd = press("stk:loud")
                self.assertTrue(b.CFG["stock_loud_night"])
                self.assertIn("со звуком", q.edit_message_text.await_args.args[0])
                self.assertFalse(b.stock_menu.stock_silent())
                b.STATE.mute_until = time.time() + 60  # /mute — всё равно тихо
                self.assertTrue(b.stock_menu.stock_silent())
        finally:
            b.STATE.mute_until = 0.0
            b.S.unset("stock_watch")
            b.S.unset("stock_loud_night")

    def test_outbox(self):
        """Сбой связи с Telegram: сообщение не теряется, а досылается с пометкой о задержке."""
        b = self.bot
        import tgcore
        from telegram import InlineKeyboardButton
        from telegram.error import BadRequest, NetworkError
        bot = mock.MagicMock()
        bot.send_message = mock.AsyncMock(side_effect=NetworkError("Bad Gateway"))
        b.STATE.outbox = []
        markup = b.kb([InlineKeyboardButton("✅", callback_data="ack:x")])
        with mock.patch.object(b.STATE, "save"):
            asyncio.run(tgcore.broadcast(bot, "<b>алерт</b>", markup))
            self.assertEqual(len(b.STATE.outbox), len(b.CFG["allowed_chats"]))
            asyncio.run(tgcore.flush_outbox(bot))  # связи всё ещё нет — очередь цела
            self.assertEqual(len(b.STATE.outbox), len(b.CFG["allowed_chats"]))
            bot.send_message = mock.AsyncMock()
            sent = asyncio.run(tgcore.flush_outbox(bot, time.time() + 600))
            self.assertEqual(sent, len(b.CFG["allowed_chats"]))
            self.assertEqual(b.STATE.outbox, [])
            text = bot.send_message.await_args.args[1]
            self.assertTrue(text.startswith("⏳ Задержано на 10 мин"), text)
            self.assertIn("<b>алерт</b>", text)
            self.assertEqual(bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data,
                             "ack:x")
            # BadRequest — не сбой связи: не копим
            bot.send_message = mock.AsyncMock(side_effect=BadRequest("Can't parse entities"))
            asyncio.run(tgcore.broadcast(bot, "x"))
            self.assertEqual(b.STATE.outbox, [])
            # старше суток — не досылаем
            b.STATE.outbox = [{"chat": 1, "text": "old", "ts": time.time() - 2 * 86400}]
            bot.send_message = mock.AsyncMock()
            self.assertEqual(asyncio.run(tgcore.flush_outbox(bot)), 0)
            self.assertEqual(b.STATE.outbox, [])

    def test_report_job_and_text_button(self):
        b = self.bot
        with mock.patch.object(b.report, "record") as rec:
            asyncio.run(b.report_job(mock.MagicMock()))
            rec.assert_called_once()
        with mock.patch.object(b.report, "record", side_effect=RuntimeError("x")):
            asyncio.run(b.report_job(mock.MagicMock()))  # ошибка не роняет задачу
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.text = "📋 Report"
        upd.effective_message.reply_text = mock.AsyncMock()
        asyncio.run(b.on_text(upd, mock.MagicMock()))
        self.assertIn("Отчёт о состоянии серверов", upd.effective_message.reply_text.await_args.args[0])


class ReportScheduleTest(unittest.TestCase):
    """Отчёт за сутки по расписанию: время кнопкой, сообщением и командой."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def tearDown(self):
        self.bot.S.reset()
        self.bot.WAIT_TIME.clear()

    def msg(self, text):
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.text = text
        upd.effective_message.reply_text = mock.AsyncMock()
        return upd

    def test_parse(self):
        b = self.bot
        self.assertEqual(b.parse_hm("8:30"), "08:30")
        self.assertEqual(b.parse_hm("0745"), "07:45")
        self.assertEqual(b.parse_hm("21.05"), "21:05")
        self.assertIsNone(b.parse_hm("24:00"))
        self.assertIsNone(b.parse_hm("7:5"))
        self.assertTrue(b.is_off("выкл"))
        self.assertTrue(b.is_off("Вимк"))
        self.assertTrue(b.is_off("off"))
        self.assertFalse(b.is_off("08:00"))

    def test_buttons_and_schedule(self):
        b = self.bot
        b.S.reset()
        press = BotButtonsTest.press.__get__(self)
        q, __ = press("rep:sched")
        self.assertIn("Отчёт за сутки по расписанию", q.edit_message_text.await_args.args[0])
        cbs = [x.callback_data for row in b.report_sched_view()[1].inline_keyboard for x in row]
        self.assertIn("rep:time:08:00", cbs)
        self.assertIn("rep:time:ask", cbs)
        self.assertIn("rep:sched", [x.callback_data for row in b.report_kb().inline_keyboard for x in row])
        self.assertIn("rep:sched", [x.callback_data for row in b.summary_view()[1].inline_keyboard for x in row])
        app = mock.MagicMock()
        b.reschedule(app)
        names = [c.kwargs.get("name") for c in app.job_queue.run_daily.call_args_list]
        self.assertNotIn("report_daily", names)
        press("rep:time:20:00")
        self.assertEqual(b.CFG["daily_report"], "20:00")
        self.assertIn("• 20:00", [x.text for row in b.report_sched_view()[1].inline_keyboard for x in row])
        app = mock.MagicMock()
        b.reschedule(app)
        call = next(c for c in app.job_queue.run_daily.call_args_list if c.kwargs.get("name") == "report_daily")
        self.assertEqual((call.kwargs["time"].hour, call.kwargs["time"].minute), (20, 0))
        self.assertEqual(str(call.kwargs["time"].tzinfo), "Europe/Kyiv")
        press("rep:time:off")
        self.assertIsNone(b.CFG["daily_report"])

    def test_typed_time(self):
        b = self.bot
        b.S.reset()
        press = BotButtonsTest.press.__get__(self)
        q, upd = press("rep:time:ask")
        self.assertIn("Пришлите время отчёта", upd.effective_message.reply_text.await_args.args[0])
        ctx = mock.MagicMock()
        upd = self.msg("абв")
        asyncio.run(b.on_text(upd, ctx))
        self.assertIn("Не понял время", upd.effective_message.reply_text.await_args.args[0])
        upd = self.msg("7:45")
        asyncio.run(b.on_text(upd, ctx))
        self.assertEqual(b.CFG["daily_report"], "07:45")
        self.assertIn("каждый день в 07:45", upd.effective_message.reply_text.await_args.args[0])
        upd = self.msg("8:00")  # больше не ждём: обычный текст не трогает настройку
        asyncio.run(b.on_text(upd, ctx))
        self.assertEqual(b.CFG["daily_report"], "07:45")
        upd.effective_message.reply_text.assert_not_awaited()
        b.WAIT_TIME[42] = time.time() - 1   # ожидание истекло
        asyncio.run(b.on_text(self.msg("9:00"), ctx))
        self.assertEqual(b.CFG["daily_report"], "07:45")
        b.WAIT_TIME[42] = time.time() + 60
        asyncio.run(b.on_text(self.msg("выкл"), ctx))
        self.assertIsNone(b.CFG["daily_report"])

    def test_quiet_hours_note_and_command(self):
        b = self.bot
        b.S.reset()
        b.S.set("quiet_hours", {"start": "23:00", "end": "06:00"})
        upd = self.msg("")
        ctx = mock.MagicMock()
        ctx.args = ["time", "23:30"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertEqual(b.CFG["daily_report"], "23:30")
        self.assertIn("тихие часы", upd.effective_message.reply_text.await_args.args[0])
        ctx.args = ["time", "nope"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("Не понял время", upd.effective_message.reply_text.await_args.args[0])
        ctx.args = ["time", "off"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIsNone(b.CFG["daily_report"])
        ctx.args = ["time"]
        asyncio.run(b.cmd_report(upd, ctx))
        self.assertIn("по расписанию", upd.effective_message.reply_text.await_args.args[0])

    def test_daily_job_sends_silently_in_quiet_hours(self):
        b = self.bot
        ctx = mock.MagicMock()
        ctx.bot.send_message = mock.AsyncMock()
        with mock.patch.object(b.report, "local_snapshot", return_value={}), \
             mock.patch.object(b.checks, "in_quiet_hours", return_value=True):
            asyncio.run(b.report_daily_job(ctx))
        call = ctx.bot.send_message.await_args
        self.assertEqual(call.args[0], 42)
        self.assertIn("Отчёт за сутки", call.args[1])
        self.assertTrue(call.kwargs["disable_notification"])


if __name__ == "__main__":
    unittest.main()


class Review1202Test(unittest.TestCase):
    """Исправления по ревью 02.12.2026."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_group_text_names_other_server(self):
        a = [checks.Alert("🔐 Вход по SSH: root с нового IP 1.2.3.4 (publickey)", None, "event", server="ovh"),
             checks.Alert("[ovh] ❌ Служба cron не работает (failed)", "ovh|svc:cron", server="ovh"),
             checks.Alert("🔥 Высокая загрузка CPU", "cpu")]
        text = self.bot.group_text(a)
        self.assertIn("• [ovh] 🔐 Вход по SSH", text)
        self.assertIn("• [ovh] ❌ Служба cron", text)
        self.assertNotIn("[ovh] [ovh]", text)
        self.assertIn("• 🔥 Высокая", text)

    def test_systemctl_timeout_does_not_hang(self):
        err = subprocess.TimeoutExpired(["systemctl"], 15)
        with mock.patch.object(checks, "IS_WINDOWS", False), \
             mock.patch.object(checks.shutil, "which", return_value="/bin/systemctl"), \
             mock.patch.object(checks.subprocess, "run", side_effect=err) as run:
            self.assertEqual(checks._service_state_once("cron"), "unknown")
            self.assertEqual(checks.running_services(), [])
        self.assertTrue(all(c.kwargs.get("timeout") for c in run.call_args_list))

    def test_remote_since_capped(self):
        st = checks.AlertState()
        st.remote_ssh_at["ovh"] = T0 - 86400   # сервер не отвечал сутки
        got = []

        def fetcher(srv, cfg, data_dir, since):
            got.append(since)
            return None, "timeout"
        remote.evaluate({"remote_servers": [{"name": "ovh", "host": "h"}]}, st, T0, None, fetcher)
        self.assertEqual(got, [T0 - remote.SINCE_MAX])
        st.remote_ssh_at["ovh"] = T0 - 60
        remote.evaluate({"remote_servers": [{"name": "ovh", "host": "h"}]}, st, T0, None, fetcher)
        self.assertEqual(got[-1], T0 - 60)

    def test_ssh_window_kept_when_journal_fails(self):
        cfg = {"ssh_alerts": True, "port_alerts": False, "update_alerts": False}
        st = checks.AlertState(ssh_checked=T0)
        security.events(cfg, st, T0 + 60, False, False, ssh_text_fn=lambda since: None)
        self.assertEqual(st.ssh_checked, T0)            # журнал не прочитался — окно не потеряно
        seen = []
        security.events(cfg, st, T0 + 120, False, False, ssh_text_fn=lambda since: seen.append(since) or "")
        self.assertEqual(seen, [T0])
        self.assertEqual(st.ssh_checked, T0 + 120)
        st.ssh_checked = T0 - 86400                     # долгая пауза — читаем не дальше часа назад
        security.events(cfg, st, T0, False, False, ssh_text_fn=lambda since: seen.append(since) or "")
        self.assertEqual(seen[-1], T0 - security.FAIL_KEEP)

    def test_ssl_expired_certificate(self):
        e = probes.ssl.SSLCertVerificationError("certificate verify failed")
        e.verify_code = probes.X509_V_ERR_CERT_HAS_EXPIRED
        sock = mock.MagicMock()
        sock.__enter__.return_value = sock
        with mock.patch.object(probes.socket, "create_connection", return_value=sock), \
             mock.patch.object(probes.ssl.SSLContext, "wrap_socket", side_effect=e):
            self.assertLess(probes.ssl_days_left("example.com"), 0)
            e.verify_code = 62   # имя не совпадает — срок неизвестен
            self.assertIsNone(probes.ssl_days_left("example.com"))
        st = checks.AlertState(ssl_days={"example.com": probes.EXPIRED_DAYS}, ssl_checked={"example.com": T0})
        cfg = {"probes": ["https://example.com"]}
        out = probes.ssl_events(cfg, st, T0 + 10, False, False, days_fn=lambda h, p: None)
        self.assertIn("истёк", out[0].text)
        st.probe_last["https://example.com"] = [False, "SSL", 0, T0]
        self.assertIn("SSL истёк", probes.probes_text(cfg, st))

    def test_access_text_not_double_escaped(self):
        old = {"keys": {}, "sudoers": {}, "login_users": []}
        new = {"keys": {"root": [{"type": "ssh-ed25519", "fp": "SHA256:abc", "comment": "a&b"}]}, "sudoers": {},
               "login_users": ["x<y"]}
        text = access.access_events({}, old, new, T0, False)[0][0].text
        self.assertIn("«a&b»", text)
        self.assertIn("x<y", text)
        self.assertIn("Контейнер a&b открыт", access.exposed_text("a&b", ["80/tcp"]))

    def test_logs_command_accepts_service_with_at(self):
        b = self.bot
        upd = mock.MagicMock()
        upd.effective_chat.id = 42
        upd.effective_chat.type = "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        ctx = mock.MagicMock()
        ctx.args = ["getty@tty1"]
        with mock.patch.dict(b.CFG, {"log_services": ["getty@tty1"]}), \
             mock.patch.object(checks, "logs_text", return_value="📜 ok") as lt:
            asyncio.run(b.cmd_logs(upd, ctx))
        lt.assert_called_once_with("getty@tty1", 30, True)
        ctx.args = ["bad name;"]
        asyncio.run(b.cmd_logs(upd, ctx))
        self.assertIn("Неверное имя", upd.effective_message.reply_text.await_args.args[0])


class Review1212Test(unittest.TestCase):
    """Исправления ревью 12.12.2026."""

    def test_http_json_incomplete_read(self):
        import http.client
        import billing
        with mock.patch.object(billing.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"x", 10)):
            with self.assertRaises(billing.ApiError):
                billing.http_json("GET", "https://api.example/x", {})

    def test_data_dir_colon(self):
        import settings
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STATE_DIRECTORY", None)
            odd = Path(d) / "a:b"  # на Windows так выглядит «C:\…»: путь к config.yaml не режем по «:»
            self.assertEqual(settings.data_dir({}, odd / "config.yaml"), odd)
            os.environ["STATE_DIRECTORY"] = f"{d}/one:{d}/two"  # systemd: несколько папок через «:»
            self.assertEqual(settings.data_dir({}, odd / "config.yaml"), Path(d) / "one")

    def test_actions_log_trim(self):
        import actions
        with tempfile.TemporaryDirectory() as d:
            a = actions.Actions(Path(d) / "actions.log")
            with mock.patch.object(actions, "LOG_MAX_BYTES", 2000), mock.patch.object(actions, "LOG_KEEP_LINES", 5):
                for i in range(50):
                    a.log(actions.Pending("ban", f"10.0.0.{i}"), True, "banned")
            lines = (Path(d) / "actions.log").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 30)
            self.assertIn("10.0.0.49", lines[-1])
            self.assertEqual(a.last(1)[0][2], actions.describe(actions.Pending("ban", "10.0.0.49")))

    def test_incident_kinds_hetzner(self):
        import incidents
        self.assertEqual(incidents.event_kind("🔴 Hetzner: сервер x не работает, статус off"), "сервер Hetzner не работает")
        self.assertEqual(incidents.event_kind("📶 Hetzner: сервер x израсходовал 80%"), "трафик тарифа Hetzner")

    def test_disk_trend_cached(self):
        hist = mock.MagicMock()
        hist.disk_trend.return_value = None
        smart._disk_trend.clear()
        st = checks.AlertState()
        cfg = {"disk_forecast_days": 14}
        t0 = 1_800_000_000.0
        for i in range(5):
            smart.disk_forecast_events(cfg, st, hist, t0 + i * 60, False, False, "srv")
        self.assertEqual(hist.disk_trend.call_count, 1)
        smart.disk_forecast_events(cfg, st, hist, t0 + 3700, False, False, "srv")
        self.assertEqual(hist.disk_trend.call_count, 2)

    def test_kill_names_only_last_list(self):
        import remote
        rows1 = [{"pid": 100, "start": 5, "name": "python3", "cpu": 50}]
        rows2 = [{"pid": 200, "start": 6, "name": "node", "cpu": 40}]
        remote.KILL_NAMES.clear()
        with mock.patch.object(remote, "server", return_value={"name": "ovh"}), \
             mock.patch.object(remote, "run_agent", side_effect=[(True, json.dumps(rows1)), (True, json.dumps(rows2))]):
            remote.kill_candidates("ovh")
            remote.kill_candidates("ovh")
        self.assertEqual(remote.KILL_NAMES, {("ovh", "200-6"): "node"})


class Improvements1212Test(unittest.TestCase):
    """Улучшения после ревью 12.12.2026: сторож systemd, цена апгрейда, недельный отчёт, журнал действий, дамп."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["bot.py", str(CONF)]
        import bot
        cls.bot = bot

    def test_watchdog_notify(self):
        import socket as sk
        import watchdog
        self.assertFalse(watchdog.notify("WATCHDOG=1", {}))  # не из systemd — ничего не делаем
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "notify")
            srv = sk.socket(sk.AF_UNIX, sk.SOCK_DGRAM)
            srv.bind(path)
            srv.settimeout(2)
            try:
                env = {"NOTIFY_SOCKET": path}
                now = time.time()
                watchdog.check_done(now)
                self.assertTrue(watchdog.ping({"check_interval_sec": 60}, now + 100, env))
                self.assertEqual(srv.recv(100), b"WATCHDOG=1")
                # проверка не заканчивалась дольше 3 интервалов + 2 мин — сигнала нет, systemd перезапустит
                self.assertFalse(watchdog.ping({"check_interval_sec": 60}, now + 301, env))
                self.assertTrue(watchdog.ping({"check_interval_sec": 300}, now + 301, env))
            finally:
                srv.close()
                watchdog.check_done()

    def test_watchdog_job_scheduled_and_unit(self):
        b = self.bot
        app = mock.MagicMock()
        b.jobs.reschedule(app)
        names = [c.kwargs.get("name") for c in app.job_queue.run_repeating.call_args_list]
        self.assertIn("watchdog", names)
        unit = (ROOT / "deploy" / "monitor-bot.service").read_text(encoding="utf-8")
        self.assertIn("WatchdogSec=300", unit)
        self.assertIn("NotifyAccess=main", unit)
        import watchdog
        watchdog.LAST_CHECK[0] = 0.0
        with mock.patch.object(b.checks, "step", side_effect=RuntimeError("x")):
            asyncio.run(b.jobs.monitor_job(mock.MagicMock()))  # даже упавшая проверка — «закончилась»
        self.assertGreater(watchdog.LAST_CHECK[0], time.time() - 10)

    def test_upgrade_price_in_notification(self):
        import stock
        srv = {"id": 7, "name": "srv", "location": {"name": "fsn1"},
               "server_type": {"name": "cx23", "prices": [{"location": "fsn1", "price_monthly": {"gross": "4.99"}}]}}
        types = [{"name": "cx33", "prices": [{"location": "fsn1", "price_monthly": {"gross": "7.99"}}]}]
        self.assertEqual(stock.upgrade_price_note(srv, types, ["cx33"]),
                         "💶 CX33: 7.99 € в месяц (+3.00 € к нынешнему CX23)")
        cfg = {"stock_watch": [{"p": "hetzner", "plan": "cx33", "loc": "fsn1", "for": "srv"}]}
        k = "hetzner|cx33|fsn1|srv"
        st = stock.Stock()
        with mock.patch.object(st, "hetzner_servers", return_value=[srv]), \
             mock.patch.object(st, "hetzner_types", return_value=types):
            notes = st.upgrade_notes(cfg, stock.gained(cfg, {k: []}, {k: ["fsn1"]}))
        msgs = stock.changes(cfg, {k: []}, {k: ["fsn1"]}, notes)
        self.assertIn("можно перевести на тариф CX33", msgs[0])
        self.assertIn("💶 CX33: 7.99 € в месяц (+3.00 €", msgs[0])
        self.assertNotIn("💶", stock.changes(cfg, {k: ["fsn1"]}, {k: []}, notes)[0])  # к 🔴 цену не пишем
        with mock.patch.object(st, "hetzner_servers", side_effect=stock.ApiError("нет связи")):
            self.assertEqual(st.upgrade_notes(cfg, {k: ["fsn1"]}), {})  # API не ответил — без цены

    def test_week_lines(self):
        import billing
        import stock
        cfg = {"stock_watch": [{"p": "hetzner", "plan": "cx33", "loc": "fsn1", "for": "srv"},
                               {"p": "ovh", "plan": "vps-2027-model3", "loc": "UK"}]}
        lines = stock.week_lines(cfg, {"hetzner|cx33|fsn1|srv": ["fsn1"], "ovh|vps-2027-model3|UK": []})
        self.assertEqual(lines[0], "📦 Тарифы:")
        self.assertIn("✅ можно заказать: srv → Hetzner CX33 (FSN1 (Фалькенштайн))", lines[1])
        self.assertIn("⏳ ждём: OVH VPS-3 (2027) · UK (Лондон)", lines[2])
        self.assertEqual(stock.week_lines({}, {}), [])
        hz = {"servers": [{"id": 1, "name": "srv", "location": {"name": "fsn1"}, "created": "2026-01-01T00:00:00+00:00",
                           "server_type": {"name": "cx23", "prices": [{"location": "fsn1",
                                                                      "price_monthly": {"gross": "4.99"},
                                                                      "price_hourly": {"gross": "0.008"}}]}}],
              "primary_ips": [], "volumes": [], "pricing": {"currency": "EUR"}}
        bill = billing.Billing(hetzner=lambda tok: hz)
        today = dt.date(2026, 12, 12)
        manual = [{"provider": "Contabo", "name": "vps", "price": 8.64, "currency": "USD", "paid": "2026-12-03",
                   "period": 1, "auto": True}]
        conf = {"hetzner": "t", "ovh": None, "manual": manual}
        with mock.patch.object(billing, "configured", return_value=conf):
            lines = bill.week_lines({}, today, time.mktime(today.timetuple()))
        self.assertEqual(lines[0], "💰 Оплата:")
        self.assertIn("Hetzner srv: с начала месяца", lines[1])
        self.assertIn("Ближайшее списание: Contabo", lines[-1])
        with mock.patch.object(billing, "configured", return_value={"hetzner": None, "ovh": None, "manual": []}):
            self.assertEqual(bill.week_lines({}, today), [])
        b = self.bot
        with mock.patch.object(b.jobs.BILL, "week_lines", side_effect=RuntimeError("x")), \
             mock.patch.object(b.jobs, "verify_line", return_value=""), \
             mock.patch.object(b.jobs, "banned_ips", return_value=None):
            b.jobs.weekly_extra()  # сбой оплаты не роняет недельный отчёт

    def test_actions_week(self):
        b = self.bot
        import actions
        with tempfile.TemporaryDirectory() as d:
            a = actions.Actions(Path(d) / "actions.log")
            old = time.time() - 10 * 86400
            Path(d, "actions.log").write_text(
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(old)) + "\t42\tперезагрузка сервера\tok\t\n",
                encoding="utf-8")
            a.log(actions.Pending("ban", "185.220.101.5"), True, "banned")
            a.log(actions.Pending("unban", "45.155.205.9"), False, "not banned")
            a.log(actions.Pending("ctr", "weather-bot", 42), True, "ok")
            self.assertEqual(len(a.since(time.time() - 7 * 86400)), 3)
            with mock.patch.object(b.views, "ACT", a):
                text = b.views.actions_week_text()
        self.assertIn("Всего 3: из Telegram — 1, сам бот — 2 (из них блокировок IP — 1). С ошибкой — 1.", text)
        self.assertIn("перезапуск контейнера weather-bot", text)
        self.assertNotIn("перезагрузка сервера", text)  # старше недели
        self.assertIn("разблокировка IP 45.155.205.9: not banned", text)
        self.assertIn("rep:acts", [x.callback_data for r in b.report_menu.report_kb().inline_keyboard for x in r])
        press = BotButtonsTest.press.__get__(self)
        with mock.patch.object(b.report_menu, "actions_week_text", return_value="📜 журнал"):
            q, upd = press("rep:acts")
        self.assertEqual(upd.effective_message.reply_text.await_args.args[0], "📜 журнал")

    def test_monthly_report_only_on_first(self):
        b = self.bot
        rm = b.report_menu
        ctx = mock.MagicMock()
        with mock.patch.object(rm, "send_monthly", new=mock.AsyncMock()) as sm, \
             mock.patch.object(rm, "today_local", return_value=dt.date(2027, 1, 2)):
            asyncio.run(rm.monthly_report_job(ctx))
        sm.assert_not_called()
        with mock.patch.object(rm, "send_monthly", new=mock.AsyncMock()) as sm, \
             mock.patch.object(rm, "today_local", return_value=dt.date(2027, 1, 1)):
            asyncio.run(rm.monthly_report_job(ctx))
        sm.assert_awaited_once()
        bot = mock.MagicMock()
        bot.send_message = mock.AsyncMock()
        with mock.patch.object(rm, "send_report", new=mock.AsyncMock()) as sr, \
             mock.patch.object(rm.BILL, "month_lines", return_value=["💰 x", "🧾 Итого"]):
            asyncio.run(rm.send_monthly(bot, [42]))
        self.assertEqual(sr.await_args.args[2], "pm")
        self.assertEqual(bot.send_message.await_args.args[1], "💰 x\n🧾 Итого")
        with mock.patch.object(rm, "send_report", new=mock.AsyncMock()) as sr, \
             mock.patch.object(rm.BILL, "month_lines", side_effect=RuntimeError("x")):
            bot.send_message.reset_mock()
            asyncio.run(rm.send_monthly(bot, [42]))  # сбой оплаты — отчёт всё равно уходит
        sr.assert_awaited_once()
        bot.send_message.assert_not_called()
        datas = [x.callback_data for r in rm.report_kb().inline_keyboard for x in r]
        self.assertIn("rep:pm", datas)
        datas = [x.callback_data for r in b.settings_menu.summary_view()[1].inline_keyboard for x in r]
        self.assertIn("mo:time:off", datas)

    def test_billing_currency_button(self):
        b = self.bot
        rm = b.report_menu
        press = BotButtonsTest.press.__get__(self)
        b.S.set("billing_currency", None)
        try:
            self.assertIn("bill:cur", [x.callback_data for r in rm.billing_kb().inline_keyboard for x in r])
            with mock.patch.object(rm, "billing_text", new=mock.AsyncMock(return_value="💰")):
                press("bill:cur")
            self.assertEqual(b.CFG.get("billing_currency"), "USD")
            self.assertIn("💱 Итог в USD", [x.text for r in rm.billing_kb().inline_keyboard for x in r])
        finally:
            b.S.set("billing_currency", None)

    def test_hetzner_job_extra(self):
        b = self.bot
        j = b.jobs
        ctx = mock.MagicMock()
        srv = {"id": 1, "name": "cx33", "status": "running", "protection": {"delete": False}}
        extra = {"images": [], "actions": {"1": [{"id": 9, "command": "rebuild", "status": "success",
                                                   "started": "2026-12-15T10:00:00+00:00"}]}}
        saved = dict(j.STATE.hetzner_watch or {})
        j.STATE.hetzner_watch = {"last_action": 5}
        try:
            with mock.patch.dict(j.CFG, {"billing": {"hetzner_token": "t"}}), \
                 mock.patch.object(j.hzwatch, "fetch", return_value=[srv]), \
                 mock.patch.object(j.hzwatch, "fetch_extra", return_value=extra), \
                 mock.patch.object(j, "broadcast", new=mock.AsyncMock()) as bc, \
                 mock.patch.object(j.INC, "event"), mock.patch.object(j.STATE, "save"):
                asyncio.run(j.hetzner_job(ctx))
            texts = [c.args[1] for c in bc.await_args_list]
            self.assertTrue(any(t.startswith("🔓 Hetzner: у сервера cx33") for t in texts))
            self.assertTrue(any("переустановка системы" in t for t in texts))
            self.assertEqual(j.STATE.hetzner_watch["last_action"], 9)
            with mock.patch.dict(j.CFG, {"billing": {"hetzner_token": "t"}}), \
                 mock.patch.object(j.hzwatch, "fetch", return_value=[srv]), \
                 mock.patch.object(j.hzwatch, "fetch_extra", side_effect=j.billing.ApiError("нет связи")), \
                 mock.patch.object(j, "broadcast", new=mock.AsyncMock()) as bc, \
                 mock.patch.object(j.STATE, "save"):
                asyncio.run(j.hetzner_job(ctx))  # сбой снимков/действий не роняет задачу
            bc.assert_not_called()
        finally:
            j.STATE.hetzner_watch = saved

    def test_helper_sql_dump(self):
        import gzip as gz
        h = load_helper()
        full = (b"--\n-- PostgreSQL database dump\n--\nCREATE TABLE public.users (\n id int\n);\n"
                b"COPY public.users (id) FROM stdin;\n1\n\\.\n\n--\n-- PostgreSQL database dump complete\n--\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "ok.sql.gz").write_bytes(gz.compress(full))
            Path(d, "cut.sql.gz").write_bytes(gz.compress(full[:120]))
            Path(d, "other.sql").write_bytes(b"select 1;\n")
            r = h.verify_file(d, "ok.sql.gz")
            self.assertTrue(r["ok"], r)
            self.assertIn("таблиц 1, блоков данных 1", r["note"])
            r = h.verify_file(d, "cut.sql.gz")
            self.assertFalse(r["ok"])
            self.assertIn("неполный", r["error"])
            self.assertIn("не дамп PostgreSQL", h.verify_file(d, "other.sql")["note"])

"""Исправления по ревью 2026-12-25: отправка сообщений, события во время тишины, автобан, Docker, настройки."""
import asyncio
import datetime as dt
import sqlite3
import sys
import tarfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_bot as t   # config.yaml и временная папка для бота
from test_bot import TMP

sys.argv = ["bot.py", str(t.CONF)]
import bot as b
import actions
import api
import backups
import billing
import checks
import errdigest
import i18n
import jobs
import pkgupdates
import push
import remote
import report_menu
import security
import tgcore
from telegram.error import BadRequest, NetworkError, RetryAfter

S, ST, CFG = tgcore.S, tgcore.STATE, tgcore.CFG
DAY = 1_800_014_400.0     # 15.01.2027, 12:00 UTC: не тихие часы
NIGHT = DAY + 10 * 3600   # 22:00 UTC, в Киеве полночь


class Tg:
    """Вместо Telegram: fn(номер, текст) может бросить ошибку, иначе сообщение считается отправленным."""

    def __init__(self, fn=None):
        self.fn, self.sent, self.kw, self.photos = fn, [], [], 0

    async def send_message(self, chat, text, **kw):
        await asyncio.sleep(0)
        if self.fn:
            self.fn(len(self.sent), text)
        if tgcore._size(text) > 4096:
            raise BadRequest("Message is too long")
        self.sent.append(text)
        self.kw.append(kw)

    async def send_photo(self, *a, **kw):
        self.photos += 1


class Base(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        S.reset()
        self.clean()
        self.addCleanup(self.clean)
        p = mock.patch.object(ST, "save")
        p.start()
        self.addCleanup(p.stop)

    def clean(self):
        tgcore.FLOOD.clear()
        jobs.APP_KEYS.clear()
        ST.outbox, ST.autobans, ST.autoban_skip, ST.ssh_failed, ST.fail_ips, ST.ban_history = [], {}, {}, [], {}, {}


class SendTest(Base):
    def test_split_keeps_tags_and_everything(self):
        lines = [f"строка {i} &lt;x&gt; 🚨" for i in range(900)]
        text = "<b>Заголовок</b>\n<pre>" + "\n".join(lines) + "</pre>\nконец"
        parts = tgcore.split_html(text)
        self.assertGreater(len(parts), 2)
        for p in parts:
            self.assertLessEqual(tgcore._size(p), tgcore.TEXT_MAX)
            self.assertEqual(p.count("<pre>"), p.count("</pre>"))
        joined = "\n".join(tgcore.TAG_RE.sub("", p) for p in parts)
        self.assertEqual(joined, tgcore.TAG_RE.sub("", text))
        self.assertEqual(tgcore.split_html("коротко"), ["коротко"])

    def test_split_one_huge_line(self):
        parts = tgcore.split_html("начало\n<code>" + "<&".replace("<", "&lt;").replace("&&", "&") * 3000 + "</code>")
        for p in parts:
            self.assertLessEqual(tgcore._size(p), tgcore.TEXT_MAX)
            self.assertNotIn("<code>", p)

    def test_flood_is_queued_not_lost(self):
        def flood(n, text):
            raise RetryAfter(30)
        asyncio.run(tgcore.broadcast(Tg(flood), "тревога"))
        self.assertEqual([m["text"] for m in ST.outbox], ["тревога"])
        tg = Tg()
        asyncio.run(tgcore.broadcast(tg, "ещё"))        # Telegram просил подождать — даже не пробуем
        self.assertEqual(tg.sent, [])
        self.assertEqual(asyncio.run(tgcore.flush_outbox(tg)), 0)
        tgcore.FLOOD.clear()
        self.assertEqual(asyncio.run(tgcore.flush_outbox(tg)), 2)
        self.assertIn("ограничил частоту", tg.sent[0])

    def test_flood_in_the_middle_of_flush(self):
        ST.outbox = [{"chat": 42, "text": str(i), "ts": time.time()} for i in range(50)]

        def limit(n, text):
            if n >= 20:
                raise RetryAfter(5)
        self.assertEqual(asyncio.run(tgcore.flush_outbox(Tg(limit))), 20)
        self.assertEqual([m["text"] for m in ST.outbox], [str(i) for i in range(20, 50)])

    def test_message_added_during_flush_survives(self):
        ST.outbox = [{"chat": 42, "text": "старое", "ts": time.time()}]

        def add(n, text):
            tgcore._queue(42, "новое", None, False, time.time())
        asyncio.run(tgcore.flush_outbox(Tg(add)))
        self.assertEqual([m["text"] for m in ST.outbox], ["новое"])

    def test_rest_of_long_message_is_queued_in_order(self):
        text = "\n".join("я" * 100 for _i in range(100))
        whole = tgcore.split_html(text)

        def drop(n, _text):
            if n == 1:
                raise NetworkError("x")
        kb = b.kb([b.Btn("x", callback_data="y")])
        tg = Tg(drop)
        self.assertFalse(asyncio.run(tgcore.deliver(tg, 42, text, kb)))
        self.assertEqual(tg.sent + [m["text"] for m in ST.outbox], whole)
        self.assertEqual([("markup" in m) for m in ST.outbox], [False] * (len(whole) - 2) + [True])

    def test_long_error_digest_arrives(self):
        ST.err_digest = {}
        for name in "abcdef":
            for i in range(5):
                errdigest.add(ST, "", name, ["ERROR " + chr(1072 + i) * 250], time.time())
        tg = Tg()
        asyncio.run(jobs.error_digest_job(NS(bot=tg)))
        self.assertGreater(len(tg.sent), 1)
        self.assertEqual(ST.err_digest["items"], {})

    def test_report_waits_for_connection(self):
        def down(n, text):
            raise NetworkError("x")
        tg = Tg(down)
        with mock.patch.object(report_menu.report, "build", return_value=["отчёт"]), \
                mock.patch.object(report_menu, "report_charts", return_value=[(b"png", "x")]):
            asyncio.run(report_menu.send_report(tg, 42, "d"))
        self.assertEqual([m["text"] for m in ST.outbox], ["отчёт"])
        self.assertEqual(tg.photos, 0)

    def test_startup_message(self):
        for boot, apps in ((None, 0), ("🔄 Сервер перезагружался", 1)):
            tg = Tg()
            app = NS(bot=tg)
            with mock.patch.object(b, "register_commands", mock.AsyncMock()), \
                    mock.patch.object(b.api, "start", mock.AsyncMock()), \
                    mock.patch.object(checks, "check_reboot", return_value=boot), \
                    mock.patch.object(tgcore, "to_apps") as to_apps:
                asyncio.run(b.on_startup(app))
            self.assertEqual(len(tg.sent), 1)
            self.assertEqual(to_apps.call_count, apps)   # обычный запуск телефон не беспокоит
        tgcore.PUSH = tgcore.EVENTS = None


class GroupTest(Base):
    def run_group(self, alerts):
        with mock.patch.object(jobs, "broadcast", mock.AsyncMock()) as bc, mock.patch.object(jobs, "to_apps") as apps:
            asyncio.run(jobs.send_group(None, alerts))
        return bc.await_args, apps.call_args_list

    def test_quiet_recoveries_stay_quiet(self):
        a = [checks.Alert(f"✅ {i}", f"disk:/{i}", "recovered", "quiet") for i in range(4)]
        jobs.APP_KEYS.add("disk:/1")
        bc, apps = self.run_group(a)
        self.assertTrue(bc.kwargs["silent"])
        self.assertEqual(bc.kwargs["kind"], "ok")
        self.assertEqual([c.args[4] for c in apps], ["disk:/1", "disk:/0", "disk:/2", "disk:/3"])

    def test_big_group_is_one_push(self):
        jobs.APP_KEYS.add("disk:/1")
        _bc, apps = self.run_group([checks.Alert(f"✅ {i}", f"disk:/{i}", "recovered") for i in range(8)])
        self.assertEqual(len(apps), 2)                  # своя тревога заменена, остальное — одним уведомлением
        self.assertEqual(apps[0].args[4], "disk:/1")

    def test_one_loud_makes_group_loud(self):
        a = [checks.Alert("✅", f"k{i}", "recovered", "quiet") for i in range(3)] + [checks.Alert("🚨", "svc:x")]
        bc, _apps = self.run_group(a)
        self.assertFalse(bc.kwargs["silent"])
        self.assertEqual(bc.kwargs["kind"], "alert")


class ChecksTest(Base):
    def setUp(self):
        super().setUp()
        self.st = checks.AlertState()
        self.cfg = {**CFG, "services": [], "containers": ["a", "b"], "failed_units_alerts": False, "time_alerts": False,
                    "backup_alerts": False, "quiet_hours": {"start": "23:00", "end": "06:00"}, "tz": "Europe/Kyiv"}

    def evaluate(self, states):
        with mock.patch.object(checks.psutil, "cpu_percent", return_value=5.0), \
                mock.patch.object(checks, "container_states", return_value=states), \
                mock.patch.object(checks, "container_info", return_value={}):
            r = checks.evaluate(self.cfg, self.st)
        return {k: v for k, v in r.items() if k.startswith(("ctr:", "docker", "svc:"))}

    def test_docker_down_is_one_alert(self):
        up = {"a": "running", "b": "exited"}
        checks.step(self.cfg, self.st, DAY, self.evaluate(up))
        self.assertEqual(self.st.active, ["ctr:b"])
        first = self.evaluate(None)
        self.assertIsNone(first["docker"])          # одна заминка — ещё не авария
        self.assertIsNone(first["ctr:a"])
        self.assertTrue(first["ctr:b"])             # упавший раньше не «восстановился»
        self.assertEqual(checks.step(self.cfg, self.st, DAY + 60, first), [])
        out = checks.step(self.cfg, self.st, NIGHT, self.evaluate(None))
        self.assertEqual([a.key for a in out if a.kind == "alert"], ["docker"])   # и ночью тоже
        out = checks.step(self.cfg, self.st, NIGHT + 60, self.evaluate(up))
        self.assertEqual([(a.key, a.kind) for a in out], [("docker", "recovered")])
        self.assertIn("Docker", out[0].text)

    def test_docker_service_down_tells_it_once(self):
        self.cfg["services"] = ["docker"]
        with mock.patch.object(checks, "service_state", return_value="failed"):
            self.evaluate(None)
            r = self.evaluate(None)
        self.assertTrue(r["svc:docker"])
        self.assertIsNone(r["docker"])

    def test_silent_systemctl_is_not_a_crash(self):
        self.cfg.update(services=["cron"], containers=[])
        with mock.patch.object(checks, "service_state", side_effect=["unknown", "running", "unknown", "unknown"]):
            got = [bool(self.evaluate({})["svc:cron"]) for _i in range(4)]
        self.assertEqual(got, [False, False, False, True])

    def test_recovery_at_night_is_silent(self):
        self.st.active = ["disk:/", "svc:ssh"]
        out = checks.step(self.cfg, self.st, NIGHT, {"disk:/": None, "svc:ssh": None})
        self.assertEqual({a.key: a.send for a in out}, {"disk:/": "quiet", "svc:ssh": "loud"})

    def test_broken_group_keeps_its_alerts(self):
        self.cfg.update(containers=[], backup_alerts=True)
        self.st.active, self.st.problems = ["bak:/x"], {"bak:/x": "копия старая"}
        with mock.patch.object(checks.psutil, "cpu_percent", return_value=5.0), \
                mock.patch.object(backups, "evaluate", side_effect=RuntimeError("x")), self.assertLogs("monitor_bot"):
            self.assertEqual(checks.evaluate(self.cfg, self.st)["bak:/x"], "копия старая")


class MutedTest(Base):
    LOGIN = "Accepted publickey for root from 8.8.4.4 port 5 ssh2: ED25519 SHA256:abc"

    def test_login_is_told_after_mute(self):
        st = checks.AlertState(ssh_checked=1, known_ports=["tcp/22"])
        cfg = {**CFG, "services": [], "containers": [], "containers_auto": False}
        real = security.events
        text = [self.LOGIN]

        def fake(*a, **kw):
            return real(*a, ssh_text_fn=lambda s: text[0], ports_fn=lambda: None, updates_fn=lambda: None, **kw)
        with mock.patch.object(security, "events", fake), mock.patch.object(checks, "evaluate", return_value={}), \
                mock.patch.object(checks, "oom_kills", return_value=None), \
                mock.patch("access.events", return_value=[]), mock.patch.object(st, "save"):
            st.mute_until = DAY + 100
            inc = mock.MagicMock()
            inc.open_keys.return_value = set()
            out = checks.step(cfg, st, DAY, inc=inc)
            self.assertEqual([a.send for a in out], ["journal"])
            self.assertIn("8.8.4.4", inc.event.call_args.args[1])
            text[0] = ""
            inc.event.reset_mock()
            out = checks.step(cfg, st, DAY + 160, inc=inc)
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0].send, "loud")
            self.assertIn("пока уведомления были выключены", out[0].text)
            inc.event.assert_not_called()    # в журнале вход уже записан
            self.assertEqual(checks.step(cfg, st, DAY + 220, inc=inc), [])

    def test_restarts_and_oom_go_to_journal(self):
        st = checks.AlertState(ctr_started={"c": "2027-01-01T00:00:00Z"}, ctr_restarts={"c": 0}, oom_kills=1)
        info = {"c": {"restarts": 1, "started": "2027-01-02T00:00:00Z", "health": "", "reason": ""}}
        cfg = {"containers": ["c"], "log_alerts": False}
        out = checks.docker_events(cfg, st, DAY, set(), True, False, info=info)
        self.assertEqual([a.send for a in out], ["journal"])
        st.mute_until = DAY + 100
        with mock.patch.object(checks, "oom_kills", return_value=3):
            out = checks.step({}, st, DAY, {})
        self.assertEqual([a.send for a in out], ["journal"])


class SecurityTest(Base):
    def test_attempts_counted_once_when_check_is_slow(self):
        st = checks.AlertState(ssh_checked=int(DAY) - 60)
        when = DAY + 20       # попытки — между началом проверки и чтением журнала
        for now in (DAY, DAY + 60):
            clock = now + 40

            def log(cmd, *a, **kw):
                since, until = (int(cmd[cmd.index(k) + 1][1:]) for k in ("--since", "--until"))
                self.assertEqual(until, int(clock))
                return "Failed password for root from 9.9.9.9 port 1 ssh2\n" * 5 if since <= when <= until else ""
            with mock.patch.object(security, "run", log):
                security.events({**CFG, "port_alerts": False, "update_alerts": False}, st, now, False, False,
                                clock=lambda: clock)
        self.assertEqual(sum(x[2] for x in st.ssh_failed), 5)

    def act(self, kind, arg):
        with mock.patch.object(tgcore.ACT, "_helper", return_value=(True, "ok")):
            return tgcore.ACT.execute(actions.Pending(kind, arg, 42))

    def test_manual_unban_forgets_autoban(self):
        now = time.time()
        ST.autobans = {"8.8.8.0/24": 0, "9.9.9.9": now + 100}
        ST.ssh_failed = [[now, "8.8.8.8", 50], [now, "1.2.3.4", 1]]
        ST.fail_ips = {"8.8.8.8": [50, now], "8.8.8.9": [50, now]}
        ST.ban_history = {"8.8.8.8": [1, now], "8.8.8.9": [1, now]}
        self.act("unban", "8.8.8.0/24")
        self.assertEqual(list(ST.autobans), ["9.9.9.9"])
        cfg = {**CFG, "autoban": True}
        self.assertEqual(security.autoban_candidates(cfg, ST, now), [])
        self.assertEqual(security.net_candidates(cfg, ST, now), [])
        self.assertEqual([x[1] for x in ST.ssh_failed], ["1.2.3.4"])

    def test_manual_ban_is_permanent(self):
        ST.autobans = {"9.9.9.9": 1.0}
        self.act("ban", "9.9.9.9")
        self.assertEqual(security.expired_autobans(ST, time.time()), [])   # автобан его больше не снимет

    def test_failed_unban_changes_nothing(self):
        ST.autobans = {"9.9.9.9": 0}
        with mock.patch.object(tgcore.ACT, "_helper", return_value=(False, "нет")):
            tgcore.ACT.execute(actions.Pending("unban", "9.9.9.9", 42))
        self.assertIn("9.9.9.9", ST.autobans)

    def test_app_unbans_network(self):
        dev = {"name": "Телефон", "scope": "actions"}
        self.assertEqual(api.prepare("local", "unban", "8.8.8.0/24", dev)[0], 200)
        for kind, arg in (("ban", "8.8.8.0/24"), ("unban", "8.8.0.0/16"), ("unban", "10.0.0.0/24"), ("unban", "x/24")):
            self.assertEqual(api.prepare("local", kind, arg, dev)[0], 400, (kind, arg))


class ButtonsTest(Base):
    def press(self, data, answer=None):
        q = mock.MagicMock(data=data)
        q.answer = answer or mock.AsyncMock()
        q.edit_message_text = mock.AsyncMock()
        upd = mock.MagicMock(callback_query=q)
        upd.effective_chat.id, upd.effective_chat.type = CFG["allowed_chats"][0], "private"
        upd.effective_message.reply_text = mock.AsyncMock()
        asyncio.run(b.on_button(upd, mock.MagicMock()))
        return q, upd

    def test_late_answer_is_not_an_error(self):
        self.press("noop", mock.AsyncMock(side_effect=BadRequest("Query is too old")))

    def test_slow_action_answers_early(self):
        async def slow(update, parts):
            await asyncio.sleep(0.2)
            return "Ничего <не> выбрано"
        with mock.patch.object(b.buttons, "ANSWER_AFTER", 0.01), mock.patch.object(b.buttons, "handle_clean", slow):
            q, upd = self.press("cl:.:go")
        q.answer.assert_awaited_once_with(None)
        self.assertEqual(upd.effective_message.reply_text.await_args.args[0], "Ничего &lt;не&gt; выбрано")

    def test_process_name_is_escaped(self):
        for cmd in ("do", "no"):
            token = tgcore.ACT.ask("kill", "5", CFG["allowed_chats"][0], name="<defunct>", created=0)
            with mock.patch.object(tgcore.ACT, "execute", return_value=(True, "ok")):
                q, _upd = self.press(f"{cmd}:{token}")
            for call in q.edit_message_text.await_args_list:
                self.assertNotIn("<defunct>", call.args[0])


class SettingsTest(Base):
    def test_parallel_updates_do_not_erase(self):
        def add(i):
            S.update("api_devices", lambda cur: (cur or []) + [{"name": f"d{i}", "hash": "h"}])
        ts = [threading.Thread(target=add, args=(i,)) for i in range(20)]
        [x.start() for x in ts]
        [x.join() for x in ts]
        self.assertEqual(len(CFG["api_devices"]), 20)

    def test_new_push_token_is_not_erased(self):
        S.set("api_devices", [{"name": "A", "hash": "1", "fcm": "new"}, {"name": "B", "hash": "2", "fcm": "dead"}])
        push.forget_tokens({"A": "old", "B": "dead"})
        self.assertEqual([d.get("fcm") for d in CFG["api_devices"]], ["new", None])

    def test_billing_cache_knows_language(self):
        bill = billing.Billing()
        bill.cache = (1000.0, "ru", "по-русски")
        today = dt.date(2027, 1, 2)
        self.assertEqual(bill.text({}, today, now=1001.0), "по-русски")
        i18n.set_lang("en")
        self.addCleanup(i18n.set_lang, "ru")
        self.assertNotEqual(bill.text({}, today, now=1001.0), "по-русски")


class UpdatesTest(Base):
    def test_lock_of_dead_process(self):
        lock = TMP / "apt.lock.test"
        self.addCleanup(lock.unlink, missing_ok=True)
        self.assertFalse(pkgupdates.running(lock))
        for text, busy in (("", True), ("abc", True), (str(t.os.getpid()), True), ("999999999", False)):
            lock.write_text(text)
            self.assertEqual(pkgupdates.running(lock), busy, text)

    def test_failed_check_is_not_repeated_every_minute(self):
        cfg = {**CFG, "remote_servers": [{"name": "zz", "host": "h"}]}
        self.addCleanup(remote.LAST.pop, "zz", None)
        self.addCleanup(remote.UPDATES_TRIED.pop, "zz", None)
        remote.LAST["zz"] = {"ts": 1, "data": {}}
        with mock.patch.object(remote, "check_updates", return_value=None) as check:
            for i in range(31):
                remote.update_events(cfg, checks.AlertState(), DAY + 60 * i, False, False)
        self.assertEqual(check.call_count, 2)


class BackupTest(Base):
    def test_history_of_other_servers_is_copied(self):
        d = TMP / "bak18"
        d.mkdir()
        for n in ("metrics.db", "metrics-ovh.db"):
            c = sqlite3.connect(d / n)
            c.execute("CREATE TABLE m (ts REAL)")
            c.commit()
            c.close()
        (d / "config.yaml").write_text("token: x\n", encoding="utf-8")
        path, _size, _removed = backups.make_backup(d / "config.yaml", d, now=DAY)
        with tarfile.open(path) as tar:
            self.assertIn("data/metrics-ovh.db", tar.getnames())
        self.assertTrue(backups.verify_own(d)["ok"])

    def test_unfinished_copy_is_removed(self):
        d = TMP / "bak18b"
        d.mkdir()
        with mock.patch.object(backups.tarfile, "open", side_effect=OSError("нет места")), self.assertRaises(OSError):
            backups.make_backup(d / "config.yaml", d, now=DAY)
        self.assertEqual(list(backups.own_dir(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()

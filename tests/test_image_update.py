"""«⬆️ Обновить» образ контейнера (images.py, помощник image-update, агент v15). Docker, sudo и ssh не вызываются:
subprocess и команды docker подменяются заглушками, папки — временные."""

import ast
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import actions  # noqa: E402
import i18n  # noqa: E402
import images  # noqa: E402
import remote  # noqa: E402

ID1 = "sha256:" + "a" * 64
ID2 = "sha256:" + "b" * 64
SHARED = ("_imgup_sh", "imgup_db_kind", "imgup_info", "imgup_compose", "imgup_env", "imgup_prune_dumps",
          "imgup_dump", "imgup_wait", "image_update")
CONSTS = ("IMGUP_NAME_RE", "IMGUP_LOCK", "IMGUP_DUMP_DIR", "IMGUP_DUMP_KEEP", "IMGUP_WAIT", "IMGUP_ENV",
          "IMGUP_INFO_FMT", "IMGUP_DB")


def load(name: str, mod: str):
    loader = importlib.machinery.SourceFileLoader(mod, str(ROOT / "deploy" / name))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(mod, loader))
    loader.exec_module(m)
    return m


def top_level(path: Path) -> tuple[dict, dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    funcs = {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
    consts = {t.id: ast.dump(n.value) for n in tree.body if isinstance(n, ast.Assign)
              for t in n.targets if isinstance(t, ast.Name)}
    return funcs, consts


class SharedCodeTest(unittest.TestCase):
    def test_helper_and_agent_update_the_same_way(self):
        hf, hc = top_level(ROOT / "deploy" / "monitor-bot-action")
        af, ac = top_level(ROOT / "deploy" / "monitor-agent")
        for name in SHARED:
            self.assertEqual(hf[name], af[name], name)
        for name in CONSTS:
            self.assertEqual(hc[name], ac[name], name)

    def test_bot_knows_the_same_databases(self):
        h = load("monitor-bot-action", "helper_imgup_db")
        self.assertEqual(images.DB_REPOS, set(h.IMGUP_DB))
        for img in ("postgres:16-alpine", "docker.io/library/mariadb:11", "ghcr.io/x/app:latest", "redis:7",
                    "postgres@sha256:" + "1" * 64, "registry:5000/mysql:8"):
            self.assertEqual(images.is_db(img), h.imgup_db_kind(img) is not None, img)


class HelperFlowTest(unittest.TestCase):
    def setUp(self):
        self.h = load("monitor-bot-action", "helper_imgup")
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "proj").mkdir()
        (self.d / "proj" / "docker-compose.yml").write_text("services: {}\n")
        self.calls = []
        self.image_ids = [ID1, ID2]   # что отдаст docker image inspect после pull
        self.labels = {"com.docker.compose.project": "bankinfo_bot", "com.docker.compose.service": "db",
                       "com.docker.compose.project.working_dir": str(self.d / "proj"),
                       "com.docker.compose.project.config_files": str(self.d / "proj" / "docker-compose.yml")}
        self.pull_ok = True
        self.ctr_ids = []   # что отдаст docker inspect {{.Image}} после каждого up (пусто — новый образ)

    def tearDown(self):
        self.tmp.cleanup()

    def sh(self, cmd, timeout=60, env=None):
        self.calls.append(cmd)
        if cmd[:3] == ["docker", "inspect", "--format"] and cmd[3] == self.h.IMGUP_INFO_FMT:
            return True, f"{json.dumps(self.labels)}\tpostgres:16-alpine\t{ID1}\trunning\thealthy"
        if cmd[:3] == ["docker", "image", "inspect"]:
            return True, self.image_ids[1]
        if cmd[:3] == ["docker", "inspect", "--format"] and cmd[3] == "{{.Image}}":
            return True, self.ctr_ids.pop(0) if self.ctr_ids else self.image_ids[1]
        if "pull" in cmd:
            return self.pull_ok, "pulled" if self.pull_ok else "Error: manifest unknown"
        if "up" in cmd:
            return True, "Recreated"
        return False, "unexpected"

    def run_update(self, dump=None):
        h = self.h
        dump = dump or {"path": str(self.d / "x.sql.gz"), "size": 12345}
        with mock.patch.object(h, "_imgup_sh", self.sh), \
             mock.patch.object(h, "IMGUP_LOCK", str(self.d / "lock")), \
             mock.patch.object(h.shutil, "which", return_value="/usr/bin/docker"), \
             mock.patch.object(h, "imgup_dump", return_value=dump) as dm, \
             mock.patch.object(h, "imgup_wait", return_value=("running", "healthy")) as wt:
            res = h.image_update("bankinfo_bot-db-1")
        return res, dm, wt

    def test_database_dumped_then_recreated(self):
        res, dm, wt = self.run_update()
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["changed"])
        self.assertEqual(res["dump_size"], 12345)
        dm.assert_called_once_with("bankinfo_bot-db-1", "postgres")
        ups = [c for c in self.calls if "up" in c]
        self.assertEqual(ups[0][-4:], ["up", "-d", "--no-deps", "db"])
        self.assertIn("--project-directory", ups[0])
        self.assertEqual(self.calls.index(ups[0]) > self.calls.index([c for c in self.calls if "pull" in c][0]), True)
        self.assertNotIn("PASSWORD", json.dumps(res))

    def test_not_recreated_retries_with_force(self):
        # compose v5 не увидел новый образ под тем же тегом: «up» ничего не сделал — повтор с --force-recreate
        self.ctr_ids = [ID1, ID2]
        res, dm, wt = self.run_update()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["new_id"], ID2)
        ups = [c for c in self.calls if "up" in c]
        self.assertEqual(len(ups), 2)
        self.assertNotIn("--force-recreate", ups[0])
        self.assertEqual(ups[1][-5:], ["up", "-d", "--no-deps", "--force-recreate", "db"])
        self.assertEqual(res["steps"][-2:], ["up: ok", "recreate: ok"])

    def test_still_old_image_is_an_error(self):
        self.ctr_ids = [ID1, ID1]
        res, dm, wt = self.run_update()
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "container was not recreated")
        self.assertEqual(res["new_id"], ID1)
        self.assertTrue(images.stale(res))
        t = images.result_text(False, json.dumps(res))
        self.assertIn("не пересоздан", t)
        self.assertNotIn("Прежний образ", t)
        self.assertNotIn("→ стало", t)

    def test_one_up_when_recreated(self):
        res, dm, wt = self.run_update()
        self.assertEqual(len([c for c in self.calls if "up" in c]), 1)

    def test_same_image_not_restarted(self):
        self.image_ids = [ID1, ID1]
        res, dm, wt = self.run_update()
        self.assertTrue(res["ok"])
        self.assertFalse(res["changed"])
        dm.assert_not_called()
        self.assertFalse([c for c in self.calls if "up" in c])

    def test_failed_dump_leaves_container(self):
        res, dm, wt = self.run_update(dump={"error": "dump failed: role does not exist"})
        self.assertFalse(res["ok"])
        self.assertFalse([c for c in self.calls if "up" in c])
        self.assertIn("Контейнер не трогали", images.result_text(False, json.dumps(res)))

    def test_failed_pull(self):
        self.pull_ok = False
        res, dm, wt = self.run_update()
        self.assertEqual(res["error"], "pull failed")
        self.assertFalse([c for c in self.calls if "up" in c])

    def test_not_compose(self):
        self.labels = {}
        res, dm, wt = self.run_update()
        self.assertEqual(res["error"], "not a docker compose container")
        self.assertFalse([c for c in self.calls if "pull" in c])

    def test_bad_name_and_busy_lock(self):
        self.assertEqual(self.h.image_update("../x")["error"], "bad container name")
        import fcntl
        lock = self.d / "lock"
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with mock.patch.object(self.h, "IMGUP_LOCK", str(lock)), \
                 mock.patch.object(self.h.shutil, "which", return_value="/usr/bin/docker"):
                self.assertEqual(self.h.image_update("db")["error"], "image update is already running")
        finally:
            os.close(fd)

    def test_dump_writes_gzip_and_keeps_three(self):
        h = self.h
        out = self.d / "dumps"
        real_popen = subprocess.Popen
        seen = []

        def popen(cmd, **kw):
            seen.append((cmd, kw["env"]))
            return real_popen([sys.executable, "-c", "print('-- PostgreSQL database cluster dump\\n' * 20)"], **kw)
        for i in range(4):
            out.mkdir(exist_ok=True)
            (out / f"db-2026010{i}-000000.sql.gz").write_bytes(b"old")
        with mock.patch.object(h, "IMGUP_DUMP_DIR", str(out)), \
             mock.patch.object(h, "imgup_env", return_value={"POSTGRES_USER": "app", "POSTGRES_PASSWORD": "s3cret"}), \
             mock.patch.object(h.subprocess, "Popen", popen):
            d = h.imgup_dump("db", "postgres")
        self.assertIn("path", d, d)
        import gzip
        self.assertIn(b"cluster dump", gzip.open(d["path"]).read())
        self.assertEqual(len(os.listdir(out)), h.IMGUP_DUMP_KEEP)
        cmd, env = seen[0]
        self.assertNotIn("s3cret", " ".join(cmd))       # пароль не в командной строке
        self.assertEqual(env["PGPASSWORD"], "s3cret")
        self.assertIn("app", cmd)

    def test_dump_failure_removes_file(self):
        h = self.h
        out = self.d / "dumps"
        real_popen = subprocess.Popen

        def popen(cmd, **kw):
            return real_popen([sys.executable, "-c", "import sys; sys.stderr.write('no such role'); sys.exit(1)"], **kw)
        with mock.patch.object(h, "IMGUP_DUMP_DIR", str(out)), \
             mock.patch.object(h, "imgup_env", return_value={}), \
             mock.patch.object(h.subprocess, "Popen", popen):
            d = h.imgup_dump("db", "postgres")
        self.assertIn("no such role", d["error"])
        self.assertEqual(os.listdir(out), [])

    def test_mysql_needs_password(self):
        with mock.patch.object(self.h, "imgup_env", return_value={}):
            self.assertIn("no root password", self.h.imgup_dump("db", "mysql")["error"])

    def test_run_only_via_systemd(self):
        with mock.patch.dict(os.environ, {"SUDO_USER": "monitor"}), mock.patch("builtins.print"), \
                self.assertRaises(SystemExit):
            self.h.main(["image-update-run", "db"])


class AgentTest(unittest.TestCase):
    def test_parse_action(self):
        a = load("monitor-agent", "agent_imgup")
        self.assertEqual(a.parse_action("image-update alerts_bot-bot-1"), ["image-update", "alerts_bot-bot-1"])
        self.assertIsNone(a.parse_action("image-update ../x"))
        self.assertIsNone(a.parse_action("image-update a b"))
        with mock.patch.object(a, "image_update", return_value={"ok": True, "changed": False}):
            r = a.action(["image-update", "x"])
        self.assertTrue(r["ok"])
        self.assertEqual(json.loads(r["out"])["changed"], False)


class BotTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_buttons(self):
        fresh = [({"id": ".", "name": "Hetzner"}, {"name": "bankinfo_bot-db-1"}),
                 ({"id": "ovh", "name": "ovh-vps"}, {"name": "alerts_bot-bot-1"}),
                 ({"id": "ovh", "name": "ovh-vps"}, {"name": "x" * 70})]
        mk = images.update_kb(fresh)
        rows = mk.inline_keyboard
        self.assertEqual(len(rows), 2)   # слишком длинное имя — без кнопки
        self.assertEqual(rows[0][0].callback_data, "iu:.:bankinfo_bot-db-1")
        self.assertEqual(rows[1][0].callback_data, "iu:ovh:alerts_bot-bot-1")
        self.assertIn("ovh-vps", rows[1][0].text)
        self.assertIsNone(images.update_kb([]))

    def test_confirm_text(self):
        self.assertIn("дамп", images.confirm_text("Hetzner", "db", "postgres:16-alpine"))
        self.assertNotIn("дамп", images.confirm_text("Hetzner", "app", "ghcr.io/x/app:1"))

    def test_result_text(self):
        ok = {"ok": True, "changed": True, "image": "postgres:16-alpine", "old_id": ID1, "new_id": ID2,
              "dump": "/var/backups/monitor-image-update/db.sql.gz", "dump_size": 2048, "state": "running",
              "health": "healthy", "steps": ["pull: ok", "dump: ok", "up: ok"]}
        t = images.result_text(True, json.dumps(ok))
        self.assertIn("aaaaaaaaaaaa → стало: bbbbbbbbbbbb", t)
        self.assertIn("running, healthy", t)
        self.assertNotIn("Шаги", t)
        bad = dict(ok, ok=False, state="exited", health="", error="container did not start")
        t = images.result_text(False, json.dumps(bad))
        self.assertIn("новый контейнер не заработал", t)
        self.assertIn("Прежний образ", t)
        self.assertEqual(images.result_text(False, "помощник на сервере не обновлён"), "помощник на сервере не обновлён")
        self.assertTrue(images.update_ok(json.dumps(ok)))
        self.assertFalse(images.update_ok(json.dumps(bad)))
        self.assertFalse(images.update_ok("oops"))
        # помощник до v16: «ok», хотя контейнер остался на прежнем образе
        old = dict(ok, new_id=ID1)
        self.assertFalse(images.update_ok(json.dumps(old)))
        t = images.result_text(True, json.dumps(old))
        self.assertIn("⚠️", t)
        self.assertNotIn("→ стало", t)

    def test_execute_local_and_remote(self):
        with tempfile.TemporaryDirectory() as d:
            act = actions.Actions(Path(d) / "actions.log", helper="/nonexistent")
            out = json.dumps({"ok": True, "changed": False, "image": "postgres:16-alpine"})
            with mock.patch.object(act, "_helper", return_value=(True, out)) as hp:
                ok, text = act.execute(actions.Pending("img", "db", 1))
            hp.assert_called_once_with("image-update", "db", timeout=2500)
            self.assertTrue(ok)
            self.assertIn("Новой версии нет", text)
            with mock.patch.object(remote, "execute", return_value=(False, json.dumps(
                    {"ok": False, "error": "not a docker compose container"}))) as ex:
                ok, text = act.execute(actions.Pending("rimg", "ovh|app", 1))
            ex.assert_called_once_with("rimg", "ovh|app")
            self.assertFalse(ok)
            self.assertIn("не через docker compose", text)
            self.assertEqual(actions.describe(actions.Pending("rimg", "ovh|app", 1)),
                             "обновление образа контейнера app · ovh")
        self.assertEqual(remote.agent_args("rimg", "app-1"), ["image-update", "app-1"])
        self.assertIsNone(remote.agent_args("rimg", "a b"))

    def test_image_of_falls_back_to_helper(self):
        images.LAST.clear()
        with mock.patch.object(images, "local_images", return_value=([{"name": "db", "image": "postgres:16"}], None)):
            self.assertEqual(images.image_of(".", "db"), "postgres:16")
            self.assertIsNone(images.image_of(".", "nope"))


if __name__ == "__main__":
    unittest.main()

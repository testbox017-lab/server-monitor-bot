"""Новые версии образов Docker (images.py, помощник docker-images, агент images). В сеть тесты не ходят."""

import importlib.machinery
import importlib.util
import io
import json
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import i18n  # noqa: E402
import images  # noqa: E402

D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
ID1 = "sha256:" + "a" * 64
ID2 = "sha256:" + "b" * 64
ID3 = "sha256:" + "c" * 64


def load(name: str, mod: str):
    loader = importlib.machinery.SourceFileLoader(mod, str(ROOT / "deploy" / name))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(mod, loader))
    loader.exec_module(m)
    return m


def fake_docker(calls: list):
    """docker ps / inspect / image inspect для двух контейнеров: один с образом из реестра, другой собран."""
    def run(args):
        calls.append(args)
        if args[0] == "ps":
            out = "db\napp\nbad name\n"
        elif args[0] == "inspect":
            out = f"/db\tpostgres:16-alpine\t{ID1}\n/app\tapp-bot\t{ID2}\n"
        elif "{{json .RepoTags}}" in args[3]:   # куда указывает тег: у db уже скачан новый образ
            out = f'{ID3}\t["postgres:16-alpine"]\n{ID2}\t["app-bot:latest"]\n'
        else:
            out = f'{ID1}\t["postgres@{D1}"]\n{ID2}\t[]\n'
        return subprocess.CompletedProcess(args, 0, out, "")
    return run


class State:
    def __init__(self):
        self.image_notified = {}


class ImagesTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_parse_ref(self):
        p = images.parse_ref
        self.assertEqual(p("postgres:16-alpine"), ("registry-1.docker.io", "library/postgres", "16-alpine"))
        self.assertEqual(p("nginx"), ("registry-1.docker.io", "library/nginx", "latest"))
        self.assertEqual(p("grafana/grafana:11.2"), ("registry-1.docker.io", "grafana/grafana", "11.2"))
        self.assertEqual(p("docker.io/library/redis:7"), ("registry-1.docker.io", "library/redis", "7"))
        self.assertEqual(p("ghcr.io/owner/app:main"), ("ghcr.io", "owner/app", "main"))
        self.assertEqual(p("reg.example.com:5000/team/app"), ("reg.example.com:5000", "team/app", "latest"))
        self.assertIsNone(p(f"postgres@{D1}"))            # закреплён по digest
        self.assertIsNone(p("localhost:5000/app:1"))       # реестр на самом сервере
        self.assertIsNone(p(""))
        self.assertIsNone(p("Bad Ref"))

    def test_remote_digest_with_anonymous_token(self):
        reqs = []

        class Resp(io.BytesIO):
            def __init__(self, body=b"", headers=None):
                super().__init__(body)
                self.headers = headers or {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout=None):
            reqs.append(req)
            if "auth.docker.io" in req.full_url:
                return Resp(json.dumps({"token": "tkn"}).encode())
            if "Authorization" not in req.headers:
                raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {
                    "WWW-Authenticate": 'Bearer realm="https://auth.docker.io/token",service="registry.docker.io",'
                                        'scope="repository:library/postgres:pull"'}, None)
            return Resp(headers={"Docker-Content-Digest": D2})

        with mock.patch.object(images.urllib.request, "urlopen", urlopen):
            d = images.remote_digest("registry-1.docker.io", "library/postgres", "16-alpine")
        self.assertEqual(d, D2)
        self.assertEqual(reqs[0].get_method(), "HEAD")
        self.assertEqual(reqs[0].full_url, "https://registry-1.docker.io/v2/library/postgres/manifests/16-alpine")
        self.assertIn("scope=repository%3Alibrary%2Fpostgres%3Apull", reqs[1].full_url)
        self.assertEqual(reqs[2].headers["Authorization"], "Bearer tkn")

    def test_token_realm_must_be_https(self):
        self.assertIsNone(images._token('Bearer realm="http://evil/token"', "a/b"))
        self.assertIsNone(images._token("Basic realm=x", "a/b"))

    def test_image_list(self):
        calls = []
        out = images.image_list(fake_docker(calls))
        self.assertEqual(out, [{"name": "db", "image": "postgres:16-alpine", "id": ID1, "digests": [f"postgres@{D1}"],
                                "tag_id": ID3},
                               {"name": "app", "image": "app-bot", "id": ID2, "digests": [], "tag_id": ID2}])
        self.assertEqual(calls[3][4:], ["app-bot", "postgres:16-alpine"])
        self.assertEqual(calls[1][3:], ["db", "app"])     # имя с пробелом отброшено
        self.assertEqual(calls[2][4:], [ID1, ID2])

    def servers(self):
        return [{"id": ".", "name": "Hetzner", "error": None, "items": [
                    {"name": "db", "image": "postgres:16-alpine", "id": ID1, "digests": [f"postgres@{D1}"]},
                    {"name": "app", "image": "app-bot", "id": ID2, "digests": []},
                    {"name": "pin", "image": f"redis@{D1}", "id": ID2, "digests": [f"redis@{D1}"]}]},
                {"id": "ovh", "name": "ovh", "error": None, "items": [
                    {"name": "db2", "image": "postgres:16-alpine", "id": ID1, "digests": [f"postgres@{D1}"]}]}]

    def test_stale_container_gets_update_button(self):
        # pull прошёл, контейнер не пересоздан: у прежнего образа нет RepoDigests, но тег указывает на новый
        servers = [{"id": ".", "name": "Hetzner", "error": None, "items": [
            {"name": "db", "image": "postgres:16-alpine", "id": ID1, "digests": [], "tag_id": ID3},
            {"name": "app", "image": "app-bot", "id": ID2, "digests": [], "tag_id": ID2}]}]
        images.classify(servers, digest=lambda *ref: self.fail("реестр не нужен"))
        self.assertEqual([c["status"] for c in servers[0]["items"]], ["stale", "local"])
        self.assertEqual([c["name"] for _s, c in images.new_items(servers)], ["db"])
        self.assertEqual(images.update_kb(images.new_items(servers)).inline_keyboard[0][0].callback_data, "iu:.:db")
        self.assertIn("⚠️ db", images.status_text(servers))
        self.assertIn("контейнер на старом", images.status_text(servers))
        st = State()
        with mock.patch.object(images, "gather", return_value=servers):
            _servers, fresh = images.check({}, st, "Hetzner", digest=lambda *ref: D1)
        self.assertEqual(fresh, [])   # отдельного уведомления нет, только кнопка на экране проверки

    def test_check_notifies_once_and_forgets_after_update(self):
        st, digests = State(), []

        def digest(*ref):
            digests.append(ref)
            return D2
        with mock.patch.object(images, "gather", return_value=self.servers()):
            servers, fresh = images.check({}, st, "Hetzner", digest=digest)
        self.assertEqual(len(digests), 1)                  # один тег — один запрос к реестру
        self.assertEqual([(s["id"], c["name"]) for s, c in fresh], [(".", "db"), ("ovh", "db2")])
        self.assertEqual({c["name"]: c["status"] for s in servers for c in s["items"]},
                         {"db": "new", "app": "local", "pin": "pinned", "db2": "new"})
        self.assertEqual(st.image_notified, {".|db": D2, "ovh|db2": D2})
        text = images.new_text(fresh)
        self.assertIn("<b>Hetzner</b>\n• db — <code>postgres:16-alpine</code>", text)
        self.assertIn("<b>ovh</b>\n• db2", text)

        with mock.patch.object(images, "gather", return_value=self.servers()):
            _s, fresh = images.check({}, st, "Hetzner", digest=digest)
        self.assertEqual(fresh, [])                        # о том же digest второй раз не пишем

        updated = self.servers()
        updated[0]["items"][0]["digests"] = [f"postgres@{D2}"]   # на Hetzner образ обновили
        updated[1]["items"] = None                               # ovh не ответил — его ключ не трогаем
        with mock.patch.object(images, "gather", return_value=updated):
            _s, fresh = images.check({}, st, "Hetzner", digest=digest)
        self.assertEqual(fresh, [])
        self.assertEqual(st.image_notified, {"ovh|db2": D2})

    def test_registry_error_keeps_key_and_shows_in_status(self):
        st = State()
        st.image_notified = {".|db": D2}

        def digest(*ref):
            raise OSError("timeout")
        with mock.patch.object(images, "gather", return_value=self.servers()[:1]):
            servers, fresh = images.check({}, st, "Hetzner", digest=digest)
        self.assertEqual(fresh, [])
        self.assertEqual(st.image_notified, {".|db": D2})
        text = images.status_text(servers)
        self.assertIn("❔ db — <code>postgres:16-alpine</code>: реестр не ответил: timeout", text)
        self.assertIn("🛠 app — <code>app-bot</code>: собран на сервере", text)
        self.assertIn("📌 pin", text)

    def test_not_in_registry_is_local(self):
        # compose build оставляет у образа digest с локальным именем — реестр на него отвечает 401/404
        def urlopen(req, timeout=None):
            if "auth.docker.io" in req.full_url:
                return io.BytesIO(json.dumps({"token": "tkn"}).encode())
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {
                "WWW-Authenticate": 'Bearer realm="https://auth.docker.io/token",service="registry.docker.io"'}, None)
        with mock.patch.object(images.urllib.request, "urlopen", urlopen):
            with self.assertRaises(images.NotInRegistry):
                images.remote_digest("registry-1.docker.io", "library/weather-bot-weather-bot", "latest")

        def digest(*ref):
            raise images.NotInRegistry("HTTP Error 401")
        srv = [{"id": ".", "name": "Hetzner", "error": None,
                "items": [{"name": "w", "image": "weather-bot-weather-bot", "digests": [f"weather-bot-weather-bot@{D1}"]}]}]
        st = State()
        st.image_notified = {".|w": D2}
        with mock.patch.object(images, "gather", return_value=srv):
            servers, fresh = images.check({}, st, "Hetzner", digest=digest)
        self.assertEqual((fresh, st.image_notified), ([], {}))
        self.assertIn("🛠 w — <code>weather-bot-weather-bot</code>: собран на сервере", images.status_text(servers))

    def test_status_text_server_error_and_translation(self):
        i18n.set_lang("en")
        try:
            text = images.status_text([{"id": "ovh", "name": "ovh", "items": None, "error": "agent outdated"}])
        finally:
            i18n.set_lang("ru")
        self.assertEqual(text, "🐳 <b>Docker images</b>\n<b>ovh</b>: could not check (agent outdated)")

    def test_local_images_via_old_helper(self):
        r = subprocess.CompletedProcess([], 2, "unknown command\n", "")
        with mock.patch.object(images.checks, "docker_via_helper", return_value=True), \
             mock.patch.object(images.subprocess, "run", return_value=r):
            items, err = images.local_images()
        self.assertIsNone(items)
        self.assertIn("помощник на сервере не обновлён", err)

    def test_remote_images(self):
        srv = {"name": "ovh"}
        with mock.patch.object(images.remote, "run_agent", return_value=(False, "command not allowed")):
            self.assertEqual(images.remote_images(srv), (None, "агент на сервере не обновлён"))
        with mock.patch.object(images.remote, "run_agent", return_value=(False, "docker is not installed")):
            self.assertEqual(images.remote_images(srv), ([], None))
        with mock.patch.object(images.remote, "run_agent", return_value=(True, '[{"name": "x"}]')) as ra:
            self.assertEqual(images.remote_images(srv), ([{"name": "x"}], None))
        self.assertEqual(ra.call_args.args[1], ["images"])

    def test_gather_skips_servers_without_docker(self):
        cfg = {"remote_servers": [{"name": "ovh", "host": "203.0.113.5"}, {"name": "contabo", "host": "203.0.113.6"}]}
        last = {"ovh": {"containers": {"db2": {}}}, "contabo": {"containers": None}}
        with mock.patch.object(images, "local_images", return_value=([], None)), \
             mock.patch.object(images.remote, "last_data", side_effect=lambda n: last[n]), \
             mock.patch.object(images, "remote_images", return_value=([{"name": "db2"}], None)) as ri:
            out = images.gather(cfg, "Hetzner")
        self.assertEqual([s["id"] for s in out], ["ovh"])  # у своего контейнеров нет, у contabo нет Docker
        self.assertEqual(ri.call_count, 1)


@unittest.skipUnless(sys.platform.startswith("linux"), "помощник и агент — только Linux")
class DeployImagesTest(unittest.TestCase):
    def test_helper_docker_images(self):
        h = load("monitor-bot-action", "monitor_bot_action_img")
        calls = []
        run = fake_docker(calls)
        out = io.StringIO()
        with mock.patch.object(h.shutil, "which", return_value="/usr/bin/docker"), \
             mock.patch.object(h.subprocess, "run", side_effect=lambda cmd, **kw: run(cmd[1:])), \
             mock.patch("sys.stdout", out):
            h.main(["docker-images"])
        self.assertEqual(json.loads(out.getvalue()), images.image_list(fake_docker([])))
        self.assertIn("docker-images", h.__doc__)

    def test_agent_images(self):
        a = load("monitor-agent", "monitor_agent_img")
        self.assertEqual(a.parse_action("images"), ["images"])
        self.assertIsNone(a.parse_action("images x"))
        run = fake_docker([])
        with mock.patch.object(a.shutil, "which", return_value="/usr/bin/docker"), \
             mock.patch.object(a.subprocess, "run", side_effect=lambda cmd, **kw: run(cmd[1:])):
            res = a.action(["images"])
        self.assertTrue(res["ok"])
        self.assertEqual(json.loads(res["out"]), images.image_list(fake_docker([])))
        with mock.patch.object(a.shutil, "which", return_value=None):
            self.assertEqual(a.action(["images"]), {"ok": False, "out": "docker is not installed"})


if __name__ == "__main__":
    unittest.main()

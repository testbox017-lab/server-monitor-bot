"""Новые версии образов Docker на всех серверах.

Помощник (свой сервер) и агент (другие серверы) отдают для каждого контейнера ссылку на образ из его
конфигурации (repo:tag), ID образа и RepoDigests. Главный бот сам спрашивает реестр (Docker Hub, ghcr.io и др.),
какой digest сейчас у этого тега, и пишет, если он не совпадает с тем, что скачан на сервере. Раз в день,
только чтение: в реестр — анонимный HEAD-запрос манифеста (у Docker Hub он не тратит лимит скачиваний).
Образы, собранные на самом сервере (compose build), реестра не имеют и не проверяются.
"""
from __future__ import annotations

import html
import json
import logging
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

import checks
import remote
from i18n import _

log = logging.getLogger("monitor_bot")

LOCAL = "."  # свой сервер в ключах STATE.image_notified: «.|контейнер», другой — «имя|контейнер»
TIMEOUT = 15
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
))
REF_RE = re.compile(r"^[a-z0-9][a-z0-9._:/-]{0,254}$")
ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
IMAGES_FMT = "{{.Name}}\t{{.Config.Image}}\t{{.Image}}"   # тот же формат у помощника и агента


def parse_ref(ref: str) -> tuple[str, str, str] | None:
    """«postgres:16-alpine» → ("registry-1.docker.io", "library/postgres", "16-alpine").
    None — образ закреплён по digest, реестр на самом сервере или ссылка непонятна."""
    if not ref or "@" in ref or not REF_RE.match(ref):
        return None
    name, tag = ref, "latest"
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    first, _sep, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        registry, repo = first, rest
    else:
        registry, repo = "docker.io", name
    host = registry.split(":", 1)[0]
    if host in ("localhost", "127.0.0.1") or not repo or not tag:
        return None
    if registry in ("docker.io", "index.docker.io"):
        registry = "registry-1.docker.io"
        if "/" not in repo:
            repo = "library/" + repo
    return registry, repo, tag


def _token(challenge: str, repo: str) -> str | None:
    """Анонимный токен по заголовку WWW-Authenticate: Bearer realm="…",service="…",scope="…"."""
    if not challenge.lower().startswith("bearer "):
        return None
    params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = params.get("realm", "")
    if not realm.startswith("https://"):
        return None
    q = {"scope": params.get("scope") or f"repository:{repo}:pull"}
    if params.get("service"):
        q["service"] = params["service"]
    url = realm + ("&" if "?" in realm else "?") + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "server-monitor-bot"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        data = json.loads(r.read(1_000_000))
    return data.get("token") or data.get("access_token")


class NotInRegistry(Exception):
    """Реестр не знает такой образ (404) или не пускает без входа (401 и с анонимным токеном):
    образ собран на сервере (compose build) или он приватный — проверить нельзя."""


def remote_digest(registry: str, repo: str, tag: str) -> str | None:
    """Digest, который реестр сейчас отдаёт по тегу (для многоплатформенных образов — digest списка).
    Сетевая ошибка — исключение."""
    url = f"https://{registry}/v2/{repo}/manifests/{urllib.parse.quote(tag)}"
    headers = {"Accept": ACCEPT, "User-Agent": "server-monitor-bot"}
    for attempt in range(2):
        req = urllib.request.Request(url, method="HEAD", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                d = r.headers.get("Docker-Content-Digest") or ""
                return d if DIGEST_RE.match(d) else None
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                token = _token(e.headers.get("WWW-Authenticate", ""), repo)
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                    continue
            if e.code in (401, 403, 404):
                raise NotInRegistry(str(e)) from e
            raise
    return None


def image_list(run) -> list[dict]:
    """Контейнеры и их образы (как у помощника и агента): run(args) → CompletedProcess docker."""
    ps = run(["ps", "-a", "--format", "{{.Names}}"])
    names = [n for n in (ps.stdout or "").splitlines() if checks.valid_container(n)][:200]
    if not names:
        return []
    out, ids = [], []
    for ln in (run(["inspect", "--format", IMAGES_FMT, *names]).stdout or "").splitlines():
        p = ln.split("\t")
        if len(p) == 3 and ID_RE.match(p[2]):
            out.append({"name": p[0].lstrip("/"), "image": p[1], "id": p[2]})
            if p[2] not in ids:
                ids.append(p[2])
    digests: dict[str, list[str]] = {}
    if ids:
        for ln in (run(["image", "inspect", "--format", "{{.Id}}\t{{json .RepoDigests}}", *ids]).stdout
                   or "").splitlines():
            iid, _sep, js = ln.partition("\t")
            try:
                d = json.loads(js)
            except ValueError:
                d = None
            digests[iid] = [x for x in d or [] if isinstance(x, str)][:20]
    for c in out:
        c["digests"] = digests.get(c["id"], [])
    return out


def local_images() -> tuple[list[dict] | None, str | None]:
    """Образы контейнеров своего сервера: (список, ошибка). Через помощника, если бот не root."""
    if checks.docker_via_helper():
        try:
            r = subprocess.run(["sudo", "-n", checks.HELPER, "docker-images"], capture_output=True, text=True,
                               timeout=90, encoding="utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            return None, str(e)
        if r.returncode != 0:
            out = (r.stdout + r.stderr).strip()
            if "unknown command" in out:
                return None, _('помощник на сервере не обновлён (нет такой команды)')
            return None, out[:200] or "docker-images failed"
        try:
            data = json.loads(r.stdout)
        except ValueError:
            return None, "docker-images: bad JSON"
        return (data if isinstance(data, list) else None), None
    if not shutil.which("docker"):
        return [], None

    def run(args):
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60,
                              encoding="utf-8", errors="replace")
    try:
        return image_list(run), None
    except Exception as e:  # noqa: BLE001
        return None, str(e)


def remote_images(srv: dict) -> tuple[list[dict] | None, str | None]:
    ok, out = remote.run_agent(srv, ["images"], timeout=90)
    if not ok:
        if "command not allowed" in out:
            return None, _('агент на сервере не обновлён')
        if "docker is not installed" in out:
            return [], None
        return None, out[:200]
    try:
        data = json.loads(out)
    except ValueError:
        return None, "images: bad JSON"
    return (data if isinstance(data, list) else None), None


def gather(cfg: dict, local_name: str) -> list[dict]:
    """[{"id": "." или имя, "name": как показывать, "items": [...] или None, "error": ...}] по всем серверам.
    Сервер, где агент не видит Docker, пропускается."""
    items, err = local_images()
    out = [{"id": LOCAL, "name": local_name, "items": items, "error": err}]
    for srv in remote.servers(cfg):
        last = remote.last_data(srv["name"])
        if last and not last.get("containers"):
            continue  # Docker там нет (или нет контейнеров) — агента лишний раз не зовём
        items, err = remote_images(srv)
        out.append({"id": srv["name"], "name": remote.label(srv["name"], cfg), "items": items, "error": err})
    return [s for s in out if s["error"] or s["items"]]


LOCAL_MARK = object()  # в кэше classify: образа нет в реестре


def classify(servers: list[dict], digest=None) -> None:
    """Каждому контейнеру — status: new / ok / local (собран на сервере) / pinned / error, и remote (digest)."""
    digest = digest or remote_digest
    cache: dict[tuple, tuple] = {}
    for s in servers:
        for c in s["items"] or []:
            ref = parse_ref(str(c.get("image") or ""))
            have = {d.split("@", 1)[1] for d in c.get("digests") or [] if "@" in d}
            if ref is None:
                c["status"] = "pinned"
                continue
            if not have:
                c["status"] = "local"
                continue
            if ref not in cache:
                try:
                    cache[ref] = (digest(*ref), None)
                except NotInRegistry:
                    cache[ref] = (None, LOCAL_MARK)
                except Exception as e:  # noqa: BLE001
                    log.warning("Реестр образа %s: %s", c.get("image"), e)
                    cache[ref] = (None, str(e)[:120])
            c["remote"], c["error"] = cache[ref]
            if c["error"] is LOCAL_MARK:
                c["status"], c["remote"], c["error"] = "local", None, None
            elif c["remote"] is None:
                c["status"] = "error"
                c["error"] = c["error"] or _('реестр не отдал digest')
            else:
                c["status"] = "ok" if c["remote"] in have else "new"


def check(cfg: dict, state, local_name: str, digest=None) -> tuple[list[dict], list[tuple[dict, dict]]]:
    """Проверить все серверы. Возвращает (серверы с контейнерами, о чём ещё не писали: [(сервер, контейнер)]).
    О новой версии пишем один раз на digest; обновили образ — ключ забываем."""
    servers = gather(cfg, local_name)
    classify(servers, digest)
    fresh, keep = [], set()
    for s in servers:
        for c in s["items"] or []:
            key = f"{s['id']}|{c['name']}"
            if c["status"] == "new":
                keep.add(key)
                if state.image_notified.get(key) != c["remote"]:
                    state.image_notified[key] = c["remote"]
                    fresh.append((s, c))
            elif c["status"] == "error":
                keep.add(key)
    answered = {s["id"] for s in servers if s["items"] is not None}
    for key in list(state.image_notified):
        if key.split("|", 1)[0] in answered and key not in keep:
            del state.image_notified[key]
    return servers, fresh


def new_text(fresh: list[tuple[dict, dict]]) -> str:
    lines = [_('🐳 <b>Новые версии образов Docker</b>')]
    last = None
    for s, c in fresh:
        if s["name"] != last:
            lines.append(f"<b>{html.escape(s['name'])}</b>")
            last = s["name"]
        lines.append(f"• {html.escape(c['name'])} — <code>{html.escape(str(c.get('image')))}</code>")
    lines.append(_('Обновить: в папке проекта <code>docker compose pull</code>, затем '
                   '<code>docker compose up -d</code>.'))
    return "\n".join(lines)


def status_text(servers: list[dict]) -> str:
    lines = [_('🐳 <b>Образы Docker</b>')]
    if not servers:
        lines.append(_('Контейнеров нет.'))
    icons = {"new": "🆕", "ok": "✅", "local": "🛠", "pinned": "📌", "error": "❔"}
    for s in servers:
        name = f"<b>{html.escape(s['name'])}</b>"
        if s["items"] is None:
            lines.append(_('{name}: не удалось узнать ({err})', name=name, err=html.escape(str(s["error"]))))
            continue
        lines.append(name)
        for c in sorted(s["items"], key=lambda x: ("new", "error", "ok", "local", "pinned").index(x["status"])):
            what = {"new": _('есть новая версия'), "ok": _('актуален'), "local": _('собран на сервере'),
                    "pinned": _('закреплён по digest'),
                    "error": _('реестр не ответил: {err}', err=html.escape(str(c.get("error"))))}[c["status"]]
            lines.append(f"{icons[c['status']]} {html.escape(c['name'])} — "
                         f"<code>{html.escape(str(c.get('image')))}</code>: {what}")
    return "\n".join(lines)

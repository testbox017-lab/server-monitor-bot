"""Новости со страниц статуса хостингов (RSS/Atom): сбои и плановые работы приходят в Telegram.

В config.yaml:
    status_feeds:
      - name: Contabo
        url: https://contabo-status.com/rss
        match: [EU, Germany]     # необязательно: только записи, где есть хоть одно из слов (без учёта регистра)
      - name: OVH
        url: https://public-cloud.status-ovhcloud.com/history.atom
        match: [[VPS, Virtual Private Server], [UK, UK2, Global]]   # группы: из каждой хоть одно слово
        scope: По вашему VPS (Лондон)   # для «📣 Хостинги»: «✅ По вашему VPS (Лондон) сбоев и работ нет»

Слова ищутся целиком: «HEL1» найдётся в «HEL1-DC3», а «UK» в «UKRAINE» — нет.
Новая запись — сообщение с описанием; запись обновилась (поменялось время обновления) — сообщение
с последним обновлением. Запись узнаём по ссылке, а не по id. При первом опросе ленты ничего не шлём, только запоминаем, что уже есть:
иначе пришли бы все старые новости разом. Работает и с Atom (Contabo), и с RSS 2.0.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import http.client
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import i18n
from i18n import _

TIMEOUT = 10
ATTEMPTS = 3  # страница статуса OVH (Atlassian) иногда отвечает 503 или молчит — пробуем ещё раз
MAX_BYTES = 2_000_000
MAX_TEXT = 600


class FeedError(Exception):
    """Ленту не удалось получить или разобрать; текст для журнала."""


def fetch(url: str, timeout: int = TIMEOUT, attempts: int = ATTEMPTS, pause: float = 2.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "monitor-bot"})
    err = None
    for i in range(attempts):
        if i:
            time.sleep(pause)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(MAX_BYTES)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as e:
            err = getattr(e, "reason", None) or repr(e)  # IncompleteRead и др.: ответ оборвался на середине
    raise FeedError(f"{url}: {err}")


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(el, name: str):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _text(el) -> str:
    """Весь текст элемента без тегов, пробелы схлопнуты."""
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _html_text(s: str) -> str:
    """Текст из HTML в строке (описание в RSS 2.0 обычно экранированный HTML)."""
    s = re.sub(r"<br\s*/?>|</p>|</div>", "\n", s or "", flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*", "\n", s)).strip()


def _blocks(summary) -> list[tuple[str, str]]:
    """Блоки «заголовок — текст» из xhtml-описания (у Contabo: Description, Estimated duration, Update …)."""
    out = []
    if summary is None:
        return out
    for div in summary.iter():
        if _local(div.tag) != "div":
            continue
        b, p = _child(div, "b"), _child(div, "p")
        if b is not None and p is not None:
            out.append((_text(b), _text(p)))
    return out


def parse(data: bytes) -> list[dict]:
    """Записи ленты: id, title, link, updated, category, blocks, text."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise FeedError(f"not XML: {e}") from None
    items = []
    if _local(root.tag) not in ("feed", "rss"):  # страница-заглушка в XML, а не лента
        raise FeedError(f"not a feed: <{_local(root.tag)}>")
    if _local(root.tag) == "feed":  # Atom
        for e in root:
            if _local(e.tag) != "entry":
                continue
            link = next(
                (
                    c.get("href")
                    for c in e
                    if _local(c.tag) == "link"
                    and c.get("rel", "alternate") == "alternate"
                ),
                "",
            )
            cat = next((c.get("term") for c in e if _local(c.tag) == "category"), "")
            summary = _child(e, "summary")
            if summary is None:
                summary = _child(e, "content")
            blocks = _blocks(summary)
            text = (
                ""
                if blocks
                else (
                    _html_text(summary.text or "")
                    if summary is not None and len(summary) == 0
                    else _text(summary)
                )
            )
            items.append(
                {
                    "id": _text(_child(e, "id")) or link,
                    "title": _text(_child(e, "title")),
                    "link": link or "",
                    "updated": _text(_child(e, "updated"))
                    or _text(_child(e, "published")),
                    "category": cat or "",
                    "blocks": blocks,
                    "text": text,
                }
            )
    else:  # RSS 2.0
        channel = _child(root, "channel")
        if channel is None:
            raise FeedError("no <channel>")
        for e in channel if channel is not None else []:
            if _local(e.tag) != "item":
                continue
            link = _text(_child(e, "link"))
            items.append(
                {
                    "id": _text(_child(e, "guid")) or link or _text(_child(e, "title")),
                    "title": _text(_child(e, "title")),
                    "link": link,
                    "updated": _text(_child(e, "updated"))
                    or _text(_child(e, "pubDate")),
                    "category": _text(_child(e, "category")),
                    "blocks": [],
                    "text": _html_text(
                        (_child(e, "description").text or "")
                        if _child(e, "description") is not None
                        else ""
                    ),
                }
            )
    return items


def _short(s: str, n: int = MAX_TEXT) -> str:
    s = s.strip()
    return s if len(s) <= n else s[:n].rstrip() + "…"


def _updates(item: dict) -> list[tuple[str, str]]:
    return [
        b for b in item["blocks"] if b[0].lower().startswith(("update",))
    ]


def _groups(match) -> list[list[str]]:
    """match: список слов (одна группа) или список групп; пустые группы отбрасываются."""
    if not match:
        return []
    if isinstance(match, str):
        match = [match]
    if all(isinstance(w, (list, tuple)) for w in match):
        return [[str(w) for w in g] for g in match if g]
    return [[str(w) for w in match if not isinstance(w, (list, tuple))]]


def _matches(item: dict, match) -> bool:
    """Из каждой группы в записи есть хоть одно слово (целым словом, без учёта регистра)."""
    hay = " ".join(
        [item["title"], item["category"], item["text"]]
        + [t for b in item["blocks"] for t in b]
    )
    return all(
        any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", hay, re.I) for w in g)
        for g in _groups(match)
    )


def new_text(name: str, item: dict) -> str:
    head = _("📣 <b>{name}</b>: новость на странице статуса", name=html.escape(name))
    lines = [
        head + (f" · {html.escape(item['category'])}" if item["category"] else ""),
        f"<b>{html.escape(item['title'])}</b>",
    ]
    desc = (
        next(
            (
                t
                for label, t in item["blocks"]
                if label.lower() in ("description",)
            ),
            "",
        )
        or item["text"]
    )
    if desc:
        lines.append(html.escape(_short(desc)))
    upd = _updates(item)
    if upd:
        lines.append(
            f"<i>{html.escape(upd[-1][0])}</i>: {html.escape(_short(upd[-1][1], 300))}"
        )
    if item["link"]:
        lines.append(html.escape(item["link"]))
    return "\n".join(lines)


def update_text(name: str, item: dict) -> str:
    lines = [
        _("🔄 <b>{name}</b>: обновление на странице статуса", name=html.escape(name)),
        f"<b>{html.escape(item['title'])}</b>",
    ]
    upd = _updates(item)
    if upd:
        lines.append(
            f"<i>{html.escape(upd[-1][0])}</i>: {html.escape(_short(upd[-1][1]))}"
        )
    elif item["text"]:
        lines.append(html.escape(_short(item["text"])))
    if item["link"]:
        lines.append(html.escape(item["link"]))
    return "\n".join(lines)


def feeds(cfg: dict) -> list[dict]:
    return [
        f for f in cfg.get("status_feeds") or [] if isinstance(f, dict) and f.get("url")
    ]


def check(cfg: dict, seen: dict, get=fetch) -> tuple[list[str], list[str]]:
    """Опросить ленты. seen ({лента: {id записи: время обновления}}) меняется на месте.

    Возвращает (сообщения, ошибки). Ошибка одной ленты не мешает остальным; её записи остаются как были."""
    msgs, errors = [], []
    for f in feeds(cfg):
        name = str(f.get("name") or f["url"])
        try:
            items = parse(get(f["url"]))
            _last_good[name] = (time.time(), items)
        except FeedError as e:
            errors.append(f"{name}: {e}")
            continue
        if not items and seen.get(name):
            # Лента вдруг пустая: не забываем записи, иначе в следующий раз все старые придут как новые
            errors.append(f"{name}: empty feed")
            continue
        first = name not in seen
        old = seen.get(name) or {}
        cur = {}
        for it in items:
            key = (
                it["link"] or it["id"]
            )  # у Hetzner id меняется с каждым обновлением, ссылка — нет
            if key in cur:  # одна запись несколько раз — берём первую (самую свежую)
                continue
            cur[key] = it["updated"]
            if first or not _matches(it, f.get("match")):
                continue
            if key not in old:
                msgs.append(new_text(name, it))
            elif old[key] != it["updated"]:
                msgs.append(update_text(name, it))
        seen[name] = cur  # записи, которые ушли из ленты, забываем
    return msgs, errors


# ---------- Кнопка «📣 Хостинги»: последние записи по каждой ленте ----------

VIEW_PER_FEED = 3
VIEW_CACHE_SEC = 600
_last_good: dict[str, tuple[float, list[dict]]] = {}  # лента → (когда, записи) последнего удачного чтения
_view_cache: tuple[float, str, str] | None = None  # (когда, язык, текст)


def _dt(s: str) -> dt.datetime | None:
    """Время записи: ISO (Atom) или RFC 822 (RSS); непонятное — None."""
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _when(s: str, tz=None) -> str:
    """Дата записи «03.12.2026»; непонятную показываем как есть."""
    d = _dt(s)
    if d is None:
        return (s or "")[:16]
    return (d.astimezone(tz) if tz else d).strftime("%d.%m.%Y")


def _newest_first(items: list[dict]) -> list[dict]:
    """Hetzner отдаёт записи не по времени — сортируем сами; без даты — в конец."""
    return sorted(items, key=lambda it: (_dt(it["updated"]) or dt.datetime.min.replace(tzinfo=dt.timezone.utc)),
                  reverse=True)


def view_text(cfg: dict, get=fetch, tz=None, force: bool = False, now: float | None = None) -> str:
    """Последние записи (с учётом фильтра match) по каждой ленте; ответ помнится VIEW_CACHE_SEC."""
    global _view_cache
    now = now or time.time()
    if not force and _view_cache and now - _view_cache[0] < VIEW_CACHE_SEC and _view_cache[1] == i18n.lang():
        return _view_cache[2]
    fs = feeds(cfg)
    if not fs:
        return _(
            "📣 <b>Новости хостингов</b>\nЛенты не настроены: добавьте status_feeds в config.yaml (см. README)."
        )
    lines = [_("📣 <b>Новости хостингов</b>"), ""]
    for f in fs:
        name = html.escape(str(f.get("name") or f["url"]))
        key = str(f.get("name") or f["url"])
        stale = None
        try:
            raw = parse(get(f["url"]))
            _last_good[key] = (now, raw)
        except FeedError:
            if key not in _last_good:
                lines += [_("<b>{name}</b>: страница статуса не открылась", name=name), ""]
                continue
            stale, raw = _last_good[key]
        items = _newest_first([it for it in raw if _matches(it, f.get("match"))])
        lines.append(f"<b>{name}</b>")
        if stale:
            lines.append(_("⚠️ страница не ответила, показано на {t}",
                           t=dt.datetime.fromtimestamp(stale, tz).strftime("%d.%m %H:%M")))
        if not items:
            scope = str(f.get("scope") or "").strip()  # например «По вашему VPS (Лондон)»
            lines.append(_("✅ {scope} сбоев и работ нет", scope=html.escape(scope)) if scope
                         else _("✅ По вашим серверам сбоев и работ нет"))
        for it in items[:VIEW_PER_FEED]:
            title = html.escape(_short(it["title"], 120))
            if it["link"]:
                title = f'<a href="{html.escape(it["link"])}">{title}</a>'
            when = _when(it["updated"], tz)
            lines.append(f"• {when + ' — ' if when else ''}{title}")
        lines.append("")
    lines.append(_("Новые записи и обновления бот присылает сам. Обновлено {t}",
                   t=dt.datetime.fromtimestamp(now, tz).strftime("%H:%M")))
    text = "\n".join(lines).strip()
    _view_cache = (now, i18n.lang(), text)
    return text

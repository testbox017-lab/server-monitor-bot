"""Новости со страниц статуса хостингов (statusfeed.py). В сеть тесты не ходят."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import i18n  # noqa: E402
import statusfeed  # noqa: E402

CONTABO = """<?xml version='1.0' encoding='utf-8'?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Contabo Server Status</title>
  <entry>
    <title>VDS reboots due to kernel patches</title>
    <link rel='alternate' href='https://contabo-status.com#231' />
    <id>https://contabo-status.com/231</id>
    <updated>{updated}</updated>
    <category term="Interruptions"></category>
    <summary type="xhtml">
      <div xmlns="http://www.w3.org/1999/xhtml">
        <div><b>Description</b><p>Hosts must be rebooted,
          which affects all VDS.</p></div>
        <div><b>Estimated duration</b><p>0 minutes</p></div>
        {update}
      </div>
    </summary>
  </entry>
</feed>"""

HETZNER = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>https://status.hetzner.com/abc/{n}</id>
    <updated>2026-12-03T0{n}:00:00+00:00</updated>
    <link href="https://status.hetzner.com/incident/abc" />
    <title>Maintenance UPS systems in HEL1-DC11</title>
    <category term="HEL1-DC11"/>
    <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Start: 2026-12-03T07:00:00+00:00</p></div></content>
  </entry>
  <entry>
    <id>https://status.hetzner.com/def/0</id>
    <updated>2026-12-03T08:00:00+00:00</updated>
    <link href="https://status.hetzner.com/incident/def" />
    <title>Function tests in FSN1-DC15</title>
    <category term="FSN1-DC15"/>
    <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>UPS tests.</p></div></content>
  </entry>
</feed>"""

OVH = """<?xml version="1.0" encoding="UTF-8"?>
<feed xml:lang="en-US" xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>tag:public-cloud.status-ovhcloud.com,2005:Incident/1</id>
    <updated>2026-11-20T18:53:00Z</updated>
    <link rel="alternate" type="text/html" href="https://public-cloud.status-ovhcloud.com/incidents/a1"/>
    <title>[UK][Public Cloud] - VPS Incident Notification</title>
    <content type="html">&lt;p&gt;&lt;strong&gt;Resolved&lt;/strong&gt; - Some VPS in UK2 were unavailable.&lt;/p&gt;</content>
  </entry>
  <entry>
    <id>tag:public-cloud.status-ovhcloud.com,2005:Incident/2</id>
    <updated>2026-11-20T18:00:00Z</updated>
    <link rel="alternate" type="text/html" href="https://public-cloud.status-ovhcloud.com/incidents/a2"/>
    <title>[US-WEST-LZ-LAX][LocalZones] - VPS Incident Notification</title>
    <content type="html">&lt;p&gt;Resolved&lt;/p&gt;</content>
  </entry>
  <entry>
    <id>tag:public-cloud.status-ovhcloud.com,2005:Incident/3</id>
    <updated>2026-11-20T17:00:00Z</updated>
    <link rel="alternate" type="text/html" href="https://public-cloud.status-ovhcloud.com/incidents/a3"/>
    <title>[UKRAINE][Storage] - Object Storage incident</title>
    <content type="html">&lt;p&gt;Resolved&lt;/p&gt;</content>
  </entry>
</feed>"""

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Status</title>
  <item><title>Network issue</title><link>https://example.com/i/1</link><guid>i1</guid>
    <pubDate>Wed, 03 Dec 2026 10:00:00 +0000</pubDate>
    <description>&lt;p&gt;Packet loss in &lt;b&gt;HEL1&lt;/b&gt;&lt;/p&gt;</description></item>
</channel></rss>"""

UPDATE = (
    "<div><b>Update 25.11.2026 03:41 pm (UTC+1)</b><p>All patches applied.</p></div>"
)


def contabo(updated="2026-11-24T10:24:53+01:00", update=""):
    return CONTABO.format(updated=updated, update=update).encode()


class StatusFeedTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_parse_contabo_blocks(self):
        it = statusfeed.parse(contabo(update=UPDATE))[0]
        self.assertEqual(it["link"], "https://contabo-status.com#231")
        self.assertEqual(it["category"], "Interruptions")
        self.assertEqual(
            it["blocks"][0],
            ("Description", "Hosts must be rebooted, which affects all VDS."),
        )
        text = statusfeed.new_text("Contabo", it)
        self.assertIn(
            "📣 <b>Contabo</b>: новость на странице статуса · Interruptions", text
        )
        self.assertIn("<b>VDS reboots due to kernel patches</b>", text)
        self.assertIn("Hosts must be rebooted", text)
        self.assertIn(
            "<i>Update 25.11.2026 03:41 pm (UTC+1)</i>: All patches applied.", text
        )
        self.assertNotIn("Estimated duration", text)

    def test_parse_rss_and_html(self):
        it = statusfeed.parse(RSS.encode())[0]
        self.assertEqual((it["id"], it["link"]), ("i1", "https://example.com/i/1"))
        self.assertEqual(it["text"], "Packet loss in HEL1")
        it = statusfeed.parse(OVH.encode())[0]
        self.assertIn("Some VPS in UK2 were unavailable.", it["text"])
        with self.assertRaises(statusfeed.FeedError):
            statusfeed.parse(b"<html><body>oops")

    def test_first_run_silent_then_new_and_updates(self):
        cfg = {"status_feeds": [{"name": "Contabo", "url": "u"}]}
        seen = {}
        feed = {"u": contabo()}
        msgs, err = statusfeed.check(cfg, seen, get=lambda u: feed[u])
        self.assertEqual((msgs, err), ([], []))  # первый опрос: старые новости не шлём
        self.assertIn("https://contabo-status.com#231", seen["Contabo"])
        self.assertEqual(
            statusfeed.check(cfg, seen, get=lambda u: feed[u])[0], []
        )  # ничего нового
        feed["u"] = contabo(updated="2026-11-25T15:41:00+01:00", update=UPDATE)
        msgs, _ = statusfeed.check(cfg, seen, get=lambda u: feed[u])
        self.assertEqual(len(msgs), 1)
        self.assertIn("🔄 <b>Contabo</b>: обновление на странице статуса", msgs[0])
        self.assertIn("All patches applied.", msgs[0])
        feed["u"] = contabo().replace(b"#231", b"#232").replace(b"/231", b"/232")
        msgs, _ = statusfeed.check(cfg, seen, get=lambda u: feed[u])
        self.assertEqual(len(msgs), 1)
        self.assertIn("📣", msgs[0])
        self.assertEqual(
            list(seen["Contabo"]), ["https://contabo-status.com#232"]
        )  # ушедшие записи забыты

    def test_hetzner_id_changes_but_link_same(self):
        cfg = {
            "status_feeds": [
                {"name": "Hetzner", "url": "h", "match": ["HEL1", "Cloud", "General"]}
            ]
        }
        seen = {"Hetzner": {}}
        msgs, _ = statusfeed.check(
            cfg, seen, get=lambda u: HETZNER.format(n=1).encode()
        )
        self.assertEqual(len(msgs), 1)  # FSN1 отфильтрован
        self.assertIn("HEL1-DC11", msgs[0])
        msgs, _ = statusfeed.check(
            cfg, seen, get=lambda u: HETZNER.format(n=2).encode()
        )
        self.assertEqual(len(msgs), 1)
        self.assertIn(
            "🔄", msgs[0]
        )  # новый id, та же ссылка — это обновление, а не новость

    def test_match_groups_whole_words(self):
        cfg = {
            "status_feeds": [
                {
                    "name": "OVH",
                    "url": "o",
                    "match": [
                        ["VPS", "Virtual Private Server"],
                        ["UK", "UK2", "Global"],
                    ],
                }
            ]
        }
        seen = {"OVH": {}}
        msgs, _ = statusfeed.check(cfg, seen, get=lambda u: OVH.encode())
        self.assertEqual(len(msgs), 1)  # LAX — не тот регион, UKRAINE — не «UK»
        self.assertIn("[UK][Public Cloud] - VPS Incident Notification", msgs[0])
        self.assertEqual(statusfeed._groups(["a", "b"]), [["a", "b"]])
        self.assertEqual(statusfeed._groups("a"), [["a"]])
        self.assertEqual(statusfeed._groups(None), [])

    def test_errors_keep_state_and_other_feeds(self):
        cfg = {
            "status_feeds": [
                {"name": "A", "url": "a"},
                {"name": "B", "url": "b"},
                {"url": ""},
                "junk",
            ]
        }
        seen = {"A": {"x": "1"}, "B": {}}

        def get(url):
            if url == "a":
                raise statusfeed.FeedError("нет связи")
            return contabo()

        msgs, err = statusfeed.check(cfg, seen, get=get)
        self.assertEqual(err, ["A: нет связи"])
        self.assertEqual(
            seen["A"], {"x": "1"}
        )  # недоступная лента не теряет запомненное
        self.assertEqual(len(msgs), 1)
        self.assertEqual(len(statusfeed.feeds(cfg)), 2)
        self.assertEqual(statusfeed.check({}, seen), ([], []))


    def test_view_text(self):
        statusfeed._view_cache = None
        cfg = {
            "status_feeds": [
                {"name": "Contabo", "url": "c"},
                {"name": "Hetzner", "url": "h", "match": ["HEL1"]},
                {"name": "OVH", "url": "o", "match": [["VPS"], ["UK2"]]},
                {"name": "Down", "url": "d"},
            ]
        }
        n = {"calls": 0}

        def get(url):
            n["calls"] += 1
            if url == "d":
                raise statusfeed.FeedError("нет")
            return {"c": contabo(), "h": HETZNER.format(n=1).encode(), "o": OVH.encode()}[url]

        text = statusfeed.view_text(cfg, get=get, now=1_800_000_000)
        self.assertIn("📣 <b>Новости хостингов</b>", text)
        self.assertIn('• 24.11.2026 — <a href="https://contabo-status.com#231">VDS reboots due to kernel patches</a>', text)
        self.assertIn("HEL1-DC11", text)
        self.assertNotIn("FSN1", text)
        self.assertIn("[UK][Public Cloud] - VPS Incident Notification", text)
        self.assertIn("<b>Down</b>: страница статуса не открылась", text)
        calls = n["calls"]
        statusfeed.view_text(cfg, get=get, now=1_800_000_060)
        self.assertEqual(n["calls"], calls)  # из кэша
        statusfeed.view_text(cfg, get=get, force=True, now=1_800_000_060)
        self.assertEqual(n["calls"], calls * 2)
        statusfeed._view_cache = None
        self.assertIn("не настроены", statusfeed.view_text({}, get=get))
        self.assertEqual(statusfeed._when("Wed, 03 Dec 2026 10:00:00 +0000"), "03.12.2026")
        self.assertEqual(statusfeed._when("вчера"), "вчера")
        items = [{"updated": "2026-06-12T09:26:02+00:00"}, {"updated": ""}, {"updated": "2026-12-03T08:12:23+00:00"}]
        self.assertEqual([x["updated"][:4] for x in statusfeed._newest_first(items)], ["2026", "2026", ""])
        self.assertEqual(statusfeed._newest_first(items)[0]["updated"][:10], "2026-12-03")
        statusfeed._view_cache = None
        empty = {"status_feeds": [{"name": "OVH", "url": "o", "match": ["Mars"]},
                                  {"name": "OVH2", "url": "o", "match": ["Mars"], "scope": "По вашему VPS (Лондон)"}]}
        text = statusfeed.view_text(empty, get=get, now=1_800_000_000)
        self.assertIn("✅ По вашим серверам сбоев и работ нет", text)
        self.assertIn("✅ По вашему VPS (Лондон) сбоев и работ нет", text)
        statusfeed._view_cache = None
        statusfeed._view_cache = None

    def test_fetch_retries_and_view_shows_last_good(self):
        from unittest import mock
        import urllib.error

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return b"ok"

        calls = [TimeoutError("timed out"), urllib.error.URLError("Service Unavailable"), Resp()]
        with mock.patch.object(statusfeed.urllib.request, "urlopen", side_effect=calls) as u,                 mock.patch.object(statusfeed.time, "sleep"):
            self.assertEqual(statusfeed.fetch("https://x"), b"ok")
        self.assertEqual(u.call_count, 3)
        with mock.patch.object(statusfeed.urllib.request, "urlopen", side_effect=TimeoutError("timed out")),                 mock.patch.object(statusfeed.time, "sleep"):
            with self.assertRaises(statusfeed.FeedError):
                statusfeed.fetch("https://x")

        statusfeed._view_cache = None
        statusfeed._last_good.clear()
        cfg = {"status_feeds": [{"name": "OVH", "url": "o", "match": [["VPS"], ["UK2"]]}]}
        statusfeed.view_text(cfg, get=lambda u: OVH.encode(), now=1_800_000_000)

        def down(url):
            raise statusfeed.FeedError("503")
        text = statusfeed.view_text(cfg, get=down, force=True, now=1_800_000_600)
        self.assertIn("страница не ответила, показано на", text)
        self.assertIn("VPS Incident Notification", text)  # последние удачные данные
        statusfeed._view_cache = None
        statusfeed._last_good.clear()

    def test_empty_or_stub_feed_keeps_old_entries(self):
        """Пустая лента или XML-заглушка не стирает запомненное: старые новости не приходят повторно."""
        cfg = {"status_feeds": [{"name": "Contabo", "url": "u"}]}
        seen = {}
        statusfeed.check(cfg, seen, get=lambda u: contabo())
        empty = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>x</title></feed>'
        for bad in (empty, b"<html><body>maintenance</body></html>", b"<rss version='2.0'/>"):
            msgs, err = statusfeed.check(cfg, seen, get=lambda u, b=bad: b)
            self.assertEqual(msgs, [])
            self.assertEqual(len(err), 1)
            self.assertIn("https://contabo-status.com#231", seen["Contabo"])
        msgs, err = statusfeed.check(cfg, seen, get=lambda u: contabo())
        self.assertEqual((msgs, err), ([], []))  # та же запись — не новость

    def test_fetch_catches_broken_response(self):
        import http.client
        from unittest import mock
        with mock.patch.object(statusfeed.urllib.request, "urlopen",
                               side_effect=http.client.IncompleteRead(b"")),                 mock.patch.object(statusfeed.time, "sleep"):
            with self.assertRaises(statusfeed.FeedError):
                statusfeed.fetch("https://x")

    def test_view_cache_follows_language(self):
        statusfeed._view_cache = None
        statusfeed._last_good.clear()
        cfg = {"status_feeds": [{"name": "Contabo", "url": "u"}]}
        old = i18n.lang()
        try:
            i18n.set_lang("ru")
            ru = statusfeed.view_text(cfg, get=lambda u: contabo(), now=1_800_000_000)
            i18n.set_lang("en")
            en = statusfeed.view_text(cfg, get=lambda u: contabo(), now=1_800_000_010)
            self.assertNotEqual(ru, en)
            self.assertIn("Новости хостингов", ru)
            self.assertNotIn("Новости хостингов", en)
        finally:
            i18n.set_lang(old)
            statusfeed._view_cache = None
            statusfeed._last_good.clear()


if __name__ == "__main__":
    unittest.main()

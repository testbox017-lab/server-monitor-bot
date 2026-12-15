"""Оплата серверов (billing.py): разбор ответов Hetzner Cloud API и OVH API. В сеть тесты не ходят."""
import datetime as dt
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import billing  # noqa: E402
import i18n  # noqa: E402


def _no_network():
    raise OSError("в тестах сети нет")


billing.RATES_FETCH = _no_network  # курсы ЕЦБ: тесты в сеть не ходят

NOW = dt.datetime(2026, 12, 10, 12, 30, tzinfo=dt.timezone.utc).timestamp()
TODAY = dt.date(2026, 12, 10)


def price(loc, m, h):
    return {"location": loc, "price_monthly": {"net": "0", "gross": str(m)}, "price_hourly": {"net": "0", "gross": str(h)}}


HETZNER = {
    "servers": [{"id": 7, "name": "ubuntu-cx23", "created": "2026-11-01T10:00:00+00:00", "backup_window": "22-02",
                 "location": {"name": "hel1"}, "outgoing_traffic": 2_500_000_000, "included_traffic": 20_000_000_000_000,
                 "server_type": {"name": "cx23", "cores": 2, "memory": 4.0, "disk": 40,
                                 "prices": [price("fsn1", 9, 0.1), price("hel1", 4.0, 0.0064)]}}],
    "primary_ips": [{"id": 1, "type": "ipv4", "assignee_id": 7, "assignee_type": "server",
                     "datacenter": {"location": {"name": "hel1"}}},
                    {"id": 2, "type": "ipv4", "assignee_id": 99, "assignee_type": "server"}],
    "volumes": [],
    "pricing": {"currency": "EUR", "server_backup": {"percentage": "20.000000"},
                "primary_ips": [{"type": "ipv4", "prices": [price("hel1", 0.6, 0.001)]}],
                "volume": {"price_per_gb_month": {"gross": "0.05"}}},
}

OVH = {
    "vps": [{"name": "vps-x.vps.ovh.net",
             "info": {"serviceId": 5, "expiration": "2026-12-23", "renew": {"automatic": True}},
             "vps": {"displayName": "vps-x", "model": {"offer": "VPS-1", "vcore": 4, "memory": 8192, "disk": 75}},
             "service": {"billing": {"nextBillingDate": "2026-12-23", "plan": {"invoiceName": "VPS-1 2025"},
                                     "pricing": {"price": {"value": 5.49, "currencyCode": "EUR", "text": "5.49 €"},
                                                 "duration": "P1M"},
                                     "renew": {"current": {"mode": "automatic"}}}}}],
    "bills": [{"date": "2026-10-23T10:00:00+02:00", "priceWithTax": {"text": "6.00 €"}},
              {"date": "2026-11-23T10:00:00+01:00", "priceWithTax": {"text": "6.59 €"}}],
    "debt": {"dueAmount": {"value": 0, "text": "0.00 €"}},
}


class BillingTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_hetzner_summary(self):
        x = billing.hetzner_summary(HETZNER, NOW)[0]
        self.assertEqual(x["type"], "CX23")
        self.assertAlmostEqual(x["server"], 4.0)
        self.assertAlmostEqual(x["ipv4"], 0.6)  # только IP этого сервера
        self.assertAlmostEqual(x["backups"], 0.8)  # 20% цены сервера
        self.assertAlmostEqual(x["monthly"], 5.4)
        hours = 9 * 24 + 13  # с 1 декабря 00:00 UTC до 12:30 — 12,5 ч, округляется вверх
        self.assertEqual(x["hours"], hours)
        self.assertAlmostEqual(x["so_far"], hours * (0.0064 + 0.001 + 0.0064 * 0.2))
        text = "\n".join(billing.hetzner_text([x], NOW))
        self.assertIn("5.40 € в месяц", text)
        self.assertIn("01.01.2027", text)
        self.assertIn("2.5 ГБ из 20.0 ТБ", text)

    def test_hourly_capped_by_monthly_and_created_this_month(self):
        late = dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.timezone.utc).timestamp()
        x = billing.hetzner_summary(HETZNER, late)[0]
        self.assertAlmostEqual(x["so_far"], x["monthly"])
        data = {**HETZNER, "servers": [{**HETZNER["servers"][0], "created": "2026-12-10T10:00:00Z"}]}
        self.assertEqual(billing.hetzner_summary(data, NOW)[0]["hours"], 3)

    def test_ovh_text(self):
        text = "\n".join(billing.ovh_text(OVH, NOW, TODAY))
        self.assertIn("VPS-1 2025", text)
        self.assertIn("5.49 € в месяц", text)
        self.assertIn("23.12.2026 (через 13 дн.)", text)
        self.assertIn("✅ включено", text)
        self.assertIn("Последний счёт OVH: 23.11.2026 — 6.59 €", text)
        self.assertNotIn("Долг", text)
        manual = {"vps": [{**OVH["vps"][0], "service": {},
                           "info": {"serviceId": 5, "expiration": "2026-12-23", "renew": {"automatic": False}}}],
                  "debt": {"dueAmount": {"value": 6.59, "text": "6.59 €"}}}
        text = "\n".join(billing.ovh_text(manual, NOW, TODAY))
        self.assertIn("Автопродление выключено: услуга закончится 23.12.2026", text)
        self.assertIn("Долг OVH: 6.59 €", text)

    def test_ovh_yearly_and_reminders(self):
        yearly = {"vps": [{"name": "vps-x", "vps": {}, "service": {},
                           "info": {"serviceId": 5, "expiration": "2027-11-23",
                                    "renew": {"automatic": True, "period": 12}}}],
                  "bills": [{"date": "2026-11-23", "priceWithTax": {"text": "$96.00 USD"}}]}
        yearly["vps"][0]["service"] = {"billing": {"pricing": {"price": {"value": 8.0, "currencyCode": "USD",
                                                                         "text": "$8.00 USD"}, "duration": "P1M"}}}
        text = "\n".join(billing.ovh_text(yearly, NOW, TODAY))
        self.assertIn("$8.00 USD в месяц, оплата раз в год ≈ 96.00 $", text)
        self.assertIn("✅ Оплачено до 23.11.2027", text)
        # период не пришёл: год между прошлым счётом и следующим списанием — сумма прошлого счёта
        no_period = {**yearly, "vps": [{**yearly["vps"][0], "service": {},
                                        "info": {"expiration": "2027-11-23", "renew": {"automatic": True}}}]}
        no_period["vps"][0]["service"] = {"billing": {"pricing": {"price": {"text": "$8.00 USD"}}}}
        self.assertIn("оплата раз в год ≈ $96.00 USD", "\n".join(billing.ovh_text(no_period, NOW, TODAY)))
        monthly_field = {**yearly, "vps": [{**yearly["vps"][0],
                                            "info": {"expiration": "2027-11-23", "renew": {"automatic": True, "period": 1}}}]}
        self.assertIn("оплата раз в год ≈ 96.00 $", "\n".join(billing.ovh_text(monthly_field, NOW, TODAY)))
        self.assertNotIn("раз в год", "\n".join(billing.ovh_text(OVH, NOW, TODAY)))  # помесячно — как было

        cfg = {"billing": {"ovh": {"app_key": "a", "app_secret": "s", "consumer_key": "c"}}}
        b = billing.Billing(hetzner=None, ovh=lambda conf, now: yearly)
        self.assertEqual(b.reminders(cfg, dt.date(2027, 11, 10)), [])
        r = b.reminders(cfg, dt.date(2027, 11, 16))
        self.assertEqual(len(r), 1)
        self.assertIn("через 7 дн. (23.11.2027) спишет ≈ 96.00 $ за vps-x", r[0])
        self.assertTrue(b.reminders(cfg, dt.date(2027, 11, 22)))
        self.assertEqual(b.reminders({}, dt.date(2027, 11, 16)), [])
        yearly["vps"][0]["info"]["renew"]["automatic"] = False
        self.assertIn("автопродление выключено", b.reminders(cfg, dt.date(2027, 11, 16))[0])

    def test_manual_contabo(self):
        entry = {"name": "contabo", "provider": "Contabo", "plan": "Cloud VPS 6", "price": 8.64,
                 "currency": "USD", "period": 24, "paid": "2026-12-03", "auto": True}
        cfg = {"billing": {"manual": [entry, "мусор", {"name": "пусто"}]}}
        c = billing.configured(cfg)
        self.assertEqual(c["manual"], [entry])  # мусор и записи без цены и даты пропускаются
        text = "\n".join(billing.manual_text(c["manual"], TODAY))
        self.assertIn("<b>Contabo</b> · contabo", text)
        self.assertIn("Тариф: Cloud VPS 6", text)
        self.assertIn("8.64 $ в месяц, оплата раз в 24 мес. ≈ 207.36 $", text)
        self.assertIn("✅ Оплачено до 03.12.2028", text)
        self.assertIn("Следующее списание: 03.12.2028", text)
        self.assertIn("✅ включено", text)
        # срок прошёл, автопродление: дата переходит на следующий срок
        x = billing.manual_items(c["manual"], dt.date(2028, 12, 4))[0]
        self.assertEqual(x["next"], dt.date(2030, 12, 3))
        # без автопродления: срок закончился
        off = [{**entry, "auto": False}]
        self.assertIn("Оплаченный срок закончился 03.12.2028",
                      "\n".join(billing.manual_text(off, dt.date(2029, 1, 1))))
        self.assertIn("услуга закончится 03.12.2028", "\n".join(billing.manual_text(off, TODAY)))
        monthly = [{**entry, "period": 1, "paid": "2026-01-31"}]
        self.assertEqual(billing.manual_items(monthly, TODAY)[0]["next"], dt.date(2026, 12, 31))
        self.assertNotIn("оплата раз", "\n".join(billing.manual_text(monthly, TODAY)))
        self.assertEqual(billing.add_months(dt.date(2027, 1, 31), 1), dt.date(2027, 2, 28))

    def test_manual_in_text_and_reminders(self):
        entry = {"name": "contabo", "provider": "Contabo", "price": 8.64, "currency": "USD",
                 "period": 24, "paid": "2026-12-03"}
        cfg = {"billing": {"manual": [entry]}}
        b = billing.Billing(hetzner=None, ovh=None)
        text = b.text(cfg, TODAY, now=NOW)
        self.assertIn("<b>Contabo</b> · contabo", text)  # одной ручной записи хватает, без инструкции
        self.assertIn("Contabo: цена и даты из config.yaml", text)
        self.assertIn("Не настроено: Hetzner, OVH", text)
        r = b.reminders(cfg, dt.date(2028, 11, 26))
        self.assertEqual(len(r), 1)
        self.assertIn("<b>Contabo</b>: через 7 дн. (03.12.2028) спишет ≈ 207.36 $ за contabo", r[0])
        self.assertEqual(b.reminders(cfg, dt.date(2028, 11, 25)), [])
        self.assertEqual(b.reminders(cfg, dt.date(2028, 11, 26), days=()), [])
        off = {"billing": {"manual": [{**entry, "auto": False}]}}
        self.assertIn("автопродление выключено", b.reminders(off, dt.date(2028, 12, 2))[0])

        def broken(conf, now):
            raise billing.ApiError("нет связи")
        both = {"billing": {"manual": [entry], "ovh": {"app_key": "a", "app_secret": "s", "consumer_key": "c"}}}
        b2 = billing.Billing(hetzner=None, ovh=broken)
        self.assertEqual(len(b2.reminders(both, dt.date(2028, 11, 26))), 1)  # OVH упал — Contabo всё равно
        with self.assertRaises(billing.ApiError):
            b2.reminders(both, dt.date(2028, 11, 1))

    def test_ovh_balance(self):
        with_money = {**OVH, "balances": [{"name": "P", "type": "PREPAID_ACCOUNT", "amount": {"value": 12.5, "text": "$12.50"}},
                                          {"name": "V", "type": "VOUCHER", "amount": {"value": 0, "text": "$0.00"}}]}
        text = "\n".join(billing.ovh_text(with_money, NOW, TODAY))
        self.assertIn("Остаток на счёте OVH: $12.50 (предоплата)", text)
        self.assertNotIn("ваучер", text)
        self.assertIn("Остаток на счёте OVH: 0", "\n".join(billing.ovh_text({**OVH, "balances": []}, NOW, TODAY)))
        self.assertNotIn("Остаток", "\n".join(billing.ovh_text(OVH, NOW, TODAY)))  # API не ответил — молчим

        def http(method, url, headers):
            if url.endswith("/auth/time"):
                return 1_800_000_000
            if url.endswith("/me/credit/balance"):
                return ["PREPAID_ACCOUNT"]
            if "/me/credit/balance/" in url:
                return {"type": "PREPAID_ACCOUNT", "amount": {"value": 3, "text": "$3.00"}}
            if url.endswith("/me/ovhAccount"):
                raise billing.ApiError("нет")
            return []
        c = billing.Ovh({"app_key": "a", "app_secret": "s", "consumer_key": "c"}, http=http)
        self.assertEqual(billing.ovh_balances(c), [{"name": "PREPAID_ACCOUNT", "type": "PREPAID_ACCOUNT",
                                                     "amount": {"value": 3, "text": "$3.00"}}])

    def test_ovh_signature_and_requests(self):
        calls = []

        def http(method, url, headers):
            calls.append((url, headers))
            if url.endswith("/auth/time"):
                return 1_800_000_000
            if url.endswith("/vps"):
                return ["vps-x.vps.ovh.net"]
            if "/me/bill?" in url:
                return ["FR1", "FR2"]
            if "/me/bill/" in url:
                return {"date": "2026-11-23", "priceWithTax": {"text": "1 €"}}
            if url.endswith("/serviceInfos"):
                return {"serviceId": 5}
            if "/services/" in url:
                raise billing.ApiError("нет прав")
            return {}

        c = billing.Ovh({"app_key": "AK", "app_secret": "AS", "consumer_key": "CK"}, http=http)
        data = billing.ovh_fetch(c, NOW)
        self.assertEqual(len(data["vps"]), 1)
        self.assertEqual(data["vps"][0]["service"], {})  # без прав на /services/* не падаем
        self.assertEqual(len(data["bills"]), 2)
        url, h = calls[1]
        self.assertEqual(url, "https://eu.api.ovh.com/1.0/vps")
        raw = "+".join(["AS", "CK", "GET", url, "", h["X-Ovh-Timestamp"]])
        self.assertEqual(h["X-Ovh-Signature"], "$1$" + hashlib.sha1(raw.encode()).hexdigest())
        self.assertEqual(h["X-Ovh-Application"], "AK")
        self.assertNotIn("AS", h.values())  # секрет не уходит в заголовках

    def test_ovh_service_account(self):
        calls = []

        def http(method, url, headers, form=None):
            calls.append((method, url, headers, form))
            if url.endswith("/oauth2/token"):
                return {"access_token": "TOK", "expires_in": 3599}
            return ["vps-x"] if url.endswith("/vps") else {}

        conf = {"client_id": "ID", "client_secret": "SEC"}
        self.assertTrue(billing.configured({"billing": {"ovh": conf}})["ovh"])
        c = billing.Ovh(conf, http=http)
        self.assertEqual(c.get("/vps"), ["vps-x"])
        c.get("/me/debtAccount")
        tok = [x for x in calls if x[1].endswith("/oauth2/token")]
        self.assertEqual(len(tok), 1)  # токен берётся один раз и живёт час
        self.assertEqual(tok[0][0], "POST")
        self.assertEqual(tok[0][3]["grant_type"], "client_credentials")
        self.assertEqual(calls[1][2], {"Authorization": "Bearer TOK"})
        self.assertNotIn("/auth/time", " ".join(x[1] for x in calls))

    def test_text_cache_errors_and_setup(self):
        cfg = {"billing": {"hetzner_token": "t", "ovh": {"app_key": "a", "app_secret": "s", "consumer_key": "c"}}}
        n = {"h": 0}

        def het(token):
            n["h"] += 1
            self.assertEqual(token, "t")
            return HETZNER

        def ovh(conf, now):
            raise billing.ApiError("ключ не принят")

        b = billing.Billing(hetzner=het, ovh=ovh)
        text = b.text(cfg, TODAY, now=NOW)
        self.assertIn("ubuntu-cx23", text)
        self.assertIn("OVH</b>: не удалось узнать: ключ не принят", text)
        b.text(cfg, TODAY, now=NOW + 60)
        self.assertEqual(n["h"], 1)  # из кэша
        b.text(cfg, TODAY, force=True, now=NOW + 60)
        self.assertEqual(n["h"], 2)
        setup = billing.Billing(hetzner=het, ovh=ovh).text({}, TODAY, now=NOW)
        self.assertIn("API tokens", setup)
        self.assertIn("GET=/vps/%2A", setup)
        self.assertEqual(n["h"], 2)  # без ключей в API не ходим
        only_h = billing.Billing(hetzner=het, ovh=ovh).text({"billing": {"hetzner_token": "t"}}, TODAY, now=NOW)
        self.assertIn("Не настроено: OVH", only_h)

    def test_http_errors_hide_details(self):
        import urllib.error
        from unittest import mock
        err = urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, None)
        with mock.patch.object(billing.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(billing.ApiError) as e:
                billing.http_json("GET", "https://x", {"Authorization": "Bearer SECRET"})
        self.assertIn("401", str(e.exception))
        self.assertNotIn("SECRET", str(e.exception))


ECB_XML = """<gesmes:Envelope><Cube><Cube time='2026-12-14'>
<Cube currency='USD' rate='1.0500'/><Cube currency='GBP' rate='0.8400'/></Cube></Cube></gesmes:Envelope>"""


class TotalTest(unittest.TestCase):
    """Итог «💰 Оплаты» в одной валюте и оплата для отчёта за месяц."""

    def setUp(self):
        billing._rates.update(at=0.0, rates=None, day="")

    def tearDown(self):
        billing._rates.update(at=0.0, rates=None, day="")

    def test_ecb_parse(self):
        rates, day = billing.ecb_rates(lambda: ECB_XML)
        self.assertEqual((rates["USD"], rates["EUR"], day), (1.05, 1.0, "2026-12-14"))
        with self.assertRaises(billing.ApiError):
            billing.ecb_rates(lambda: "<html>")

    def test_total_converted_to_eur(self):
        parts = [("cx33", 6.49, "EUR"), ("vps", 8.5, "USD"), ("contabo", 8.64, "$")]
        line = billing.total_line(parts, {}, NOW, lambda: ECB_XML)
        total = 6.49 + (8.5 + 8.64) / 1.05
        self.assertIn(f"{total:.2f} €", line)
        self.assertIn(f"{total * 12:.2f} €", line)
        self.assertIn("ЕЦБ на 14.12.2026", line)
        self.assertIsNone(billing.total_line([("cx33", 6.49, "EUR")], {}, NOW, lambda: ECB_XML))

    def test_total_without_ecb(self):
        parts = [("cx33", 6.49, "EUR"), ("vps", 8.5, "USD")]
        line = billing.total_line(parts, {}, NOW)  # ЕЦБ недоступен (заглушка в тестах)
        self.assertIn("6.49 € + 8.50 $ в месяц", line)
        billing._rates.update(at=0.0, rates=None, day="")
        line = billing.total_line(parts, {"billing": {"rates": {"USD": 1.25}}}, NOW)
        self.assertIn(f"{6.49 + 8.5 / 1.25:.2f} €", line)
        self.assertIn("config.yaml", line)
        billing._rates.update(at=0.0, rates=None, day="")
        line = billing.total_line(parts, {"billing": {"currency": "USD"}}, NOW, lambda: ECB_XML)
        self.assertIn(f"{6.49 * 1.05 + 8.5:.2f} $", line)

    def test_currency_choice(self):
        self.assertEqual(billing.target_currency({}), "EUR")
        self.assertEqual(billing.target_currency({"billing": {"currency": "usd"}}), "USD")
        self.assertEqual(billing.target_currency({"billing": {"currency": "USD"}, "billing_currency": "GBP"}), "GBP")
        self.assertEqual(billing.next_currency({}), "USD")
        self.assertEqual(billing.next_currency({"billing_currency": "GBP"}), "EUR")
        self.assertEqual(billing.next_currency({"billing_currency": "PLN"}), "EUR")
        line = billing.total_line([("a", 10, "EUR"), ("b", 5, "USD")], {"billing_currency": "USD"}, NOW, lambda: ECB_XML)
        self.assertIn(f"{10 * 1.05 + 5:.2f} $ в месяц", line)

    def test_snapshots_and_month_lines(self):
        data = dict(HETZNER, images=[{"type": "snapshot", "image_size": 10}],
                    pricing=dict(HETZNER["pricing"], image={"price_per_gb_month": {"gross": "0.0119"}}))
        snap = billing.hetzner_snapshots(data)
        self.assertEqual((snap["count"], round(snap["monthly"], 3)), (1, 0.119))
        self.assertIn("Снимки Hetzner: 1 шт.", billing.snapshots_line(snap))
        self.assertIsNone(billing.hetzner_snapshots(HETZNER))
        manual = {"provider": "Contabo", "name": "vps", "price": 8.64, "currency": "USD", "paid": "2026-12-03"}
        b = billing.Billing(hetzner=lambda tok: data, ovh=None)
        cfg = {"billing": {"hetzner_token": "t", "manual": [manual]}}
        billing._rates.update(at=NOW, rates={"EUR": 1.0, "USD": 1.05}, day="2026-12-14")
        lines = b.month_lines(cfg, TODAY, NOW)
        self.assertEqual(lines[0], "💰 <b>Оплата серверов в месяц</b>")
        self.assertTrue(any(ln.strip().startswith("Contabo vps: 8.64 $") for ln in lines))
        self.assertTrue(any("снимки (1 шт.)" in ln for ln in lines))
        self.assertIn("Итого за все серверы", lines[-1])
        text = b.text(cfg, TODAY, force=True, now=NOW)
        self.assertIn("📸 Снимки Hetzner", text)
        self.assertIn("🧾 Итого за все серверы", text)
        self.assertEqual(billing.Billing(hetzner=None).month_lines({}, TODAY, NOW), [])

    def test_monthly_value_ovh_and_manual(self):
        x = billing.manual_items([{"name": "c", "price": 8.64, "currency": "USD", "paid": "2026-12-03"}], TODAY)[0]
        self.assertEqual((x["monthly_value"], x["cur"]), (8.64, "USD"))
        o = billing.ovh_items(OVH, TODAY)[0]
        self.assertEqual((o["monthly_value"], o["cur"]), (5.49, "EUR"))

    def test_previous_month_bounds(self):
        import report
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Kyiv")
        first, prev = report.month_bounds(dt.date(2027, 1, 1), tz)
        self.assertEqual(dt.datetime.fromtimestamp(prev, tz).strftime("%Y-%m-%d %H:%M"), "2026-12-01 00:00")
        self.assertEqual(dt.datetime.fromtimestamp(first, tz).strftime("%Y-%m-%d %H:%M"), "2027-01-01 00:00")
        now = dt.datetime(2027, 1, 1, 9, 0, tzinfo=tz).timestamp()
        since, until, title = report.bounds("pm", {"tz": "Europe/Kyiv"}, now)
        self.assertEqual((since, until), (prev, first))
        self.assertIn("12.2026", title)


if __name__ == "__main__":
    unittest.main()

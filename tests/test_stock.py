"""Наличие тарифов (stock.py): разбор ответов Hetzner Cloud API и OVH, уведомления, смена тарифа. В сеть не ходим."""
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import billing  # noqa: E402
import i18n  # noqa: E402
import stock  # noqa: E402


def st(name, cores, mem, disk, locs, arch="x86", price=5.0):
    return {"name": name, "cores": cores, "memory": mem, "disk": disk, "architecture": arch,
            "prices": [{"location": n, "price_monthly": {"gross": str(price)}, "price_hourly": {"gross": "0.01"}}
                       for n in locs],
            "locations": [{"id": i, "name": n, "available": ok, "recommended": False, "deprecation": dep}
                          for i, (n, (ok, dep)) in enumerate(locs.items())]}


TYPES = [st("cx23", 2, 4, 40, {"fsn1": (True, None), "hel1": (True, None)}, price=4),
         st("cx33", 4, 8, 80, {"fsn1": (False, None), "nbg1": (True, None), "hel1": (True, None)}, price=7),
         st("cx43", 8, 16, 160, {"fsn1": (True, None)}, price=12),
         st("cx22", 2, 4, 40, {"fsn1": (True, {"announced": "2025-10-16"})}, price=4),
         st("cax21", 4, 8, 80, {"fsn1": (True, None)}, arch="arm", price=7),
         st("cpx11", 2, 2, 40, {"fsn1": (True, None)}, price=5)]

CATALOG = {"plans": [{"planCode": "vps-2025-model1", "invoiceName": "VPS-1"},
                     {"planCode": "vps-2027-model2", "invoiceName": "VPS-2"},
                     {"planCode": "vps-2027-model1", "invoiceName": "VPS-1"},
                     {"planCode": "option-windows", "invoiceName": "Windows"}]}
RULE = {"datacenters": [{"datacenter": "WAW", "status": "available", "linuxStatus": "out-of-stock",
                         "windowsStatus": "available"},
                        {"datacenter": "UK", "status": "available", "linuxStatus": "available"},
                        {"datacenter": "GRA", "status": "out-of-stock", "linuxStatus": "out-of-stock"}]}


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, **kw):
        self.calls.append((url, headers))
        for part, resp in self.routes.items():
            if part in url:
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise billing.ApiError("404")


CFG = {"billing": {"hetzner_token": "tok", "ovh": {"endpoint": "ovh-ca"}},
       "stock_watch": [{"p": "hetzner", "plan": "cx33", "loc": "fsn1"}, {"p": "hetzner", "plan": "cx33", "loc": "*"},
                       {"p": "ovh", "plan": "vps-2027-model1", "loc": "WAW"}, {"p": "bad"}]}


class StockTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        self.http = FakeHttp({"/server_types": {"server_types": TYPES, "meta": {"pagination": {"next_page": None}}},
                              "/vps/order/rule/datacenter": RULE, "/order/catalog/public/vps": CATALOG})
        self.s = stock.Stock(self.http)

    def test_parse(self):
        self.assertEqual(stock.hetzner_status(TYPES[1]), {"fsn1": False, "nbg1": True, "hel1": True})
        self.assertEqual(stock.hetzner_status(TYPES[3]), {})  # снят с продажи — не показываем
        self.assertEqual(stock.ovh_status(RULE), {"WAW": False, "UK": True, "GRA": False})  # смотрим linuxStatus
        self.assertEqual(stock.ovh_plan_list(CATALOG), [{"plan": "vps-2027-model1", "name": "VPS-1"},
                                                        {"plan": "vps-2027-model2", "name": "VPS-2"}])
        self.assertEqual(stock.plan_name("ovh", "vps-2027-model2"), "VPS-2 (2027)")
        self.assertEqual(stock.loc_name("hetzner", "fsn1"), "FSN1 (Фалькенштайн)")
        self.assertEqual(stock.loc_name("ovh", "XYZ"), "XYZ")
        self.assertEqual(stock.loc_name("ovh", "EU-SOUTH-MIL"), "EU-SOUTH-MIL (Милан)")
        self.assertEqual(len(stock.watch_list(CFG)), 3)

    def test_ovh_state(self):
        """Ответ правила заказа OVH для VPS-2 (2027), каталог CA, 2026-12-10 (сокращён)."""
        rule = {"datacenters": [
            {"datacenter": "BHS", "status": "available", "linuxStatus": "available", "windowsStatus": "available"},
            {"datacenter": "SYD", "status": "available", "linuxStatus": "available", "windowsStatus": "out-of-stock"},
            {"datacenter": "GRA", "status": "available", "linuxStatus": "out-of-stock", "windowsStatus": "available"},
            {"datacenter": "DE", "status": "available", "linuxStatus": "out-of-stock", "windowsStatus": "available"},
            {"datacenter": "UK", "status": "out-of-stock", "linuxStatus": "out-of-stock",
             "windowsStatus": "out-of-stock"}]}
        self.assertEqual(stock.ovh_state(rule), {"BHS": "ok", "SYD": "ok", "GRA": "win", "DE": "win", "UK": "none"})
        self.assertEqual(stock.ovh_status(rule), {"BHS": True, "SYD": True, "GRA": False, "DE": False, "UK": False})
        s = stock.Stock(FakeHttp({"/vps/order/rule/datacenter": rule}))
        self.assertEqual(s.ovh_states(CFG, "vps-2027-model2")["GRA"], "win")
        self.assertEqual(s.ovh_datacenters(CFG, "vps-2027-model2")["SYD"], True)

    def test_check(self):
        res, errors = self.s.check(CFG)
        self.assertEqual(errors, [])
        self.assertEqual(res, {"hetzner|cx33|fsn1": [], "hetzner|cx33|*": ["hel1", "nbg1"],
                               "ovh|vps-2027-model1|WAW": []})
        self.assertEqual(sum("/server_types" in u for u, _h in self.http.calls), 1)  # один запрос, дальше кэш
        self.assertEqual(self.http.calls[0][1]["Authorization"], "Bearer tok")
        ovh_url = next(u for u, _h in self.http.calls if "rule/datacenter" in u)
        self.assertTrue(ovh_url.startswith("https://ca.api.ovh.com/1.0/"))
        self.assertIn("ovhSubsidiary=CA", ovh_url)
        self.assertIn("planCode=vps-2027-model1", ovh_url)
        self.assertEqual(stock.ovh_endpoint({"stock_ovh_subsidiary": "gb"})[1], "GB")
        # Британский каталог — с европейского API, даже если ключи канадские
        self.assertEqual(stock.ovh_endpoint({**CFG, "stock_ovh_subsidiary": "GB"}),
                         ("https://eu.api.ovh.com/1.0", "GB"))
        self.assertEqual(stock.ovh_endpoint(CFG), ("https://ca.api.ovh.com/1.0", "CA"))

    def test_check_errors_and_missing(self):
        self.http.routes["/server_types"] = billing.ApiError("нет связи")
        cfg = {**CFG, "stock_watch": CFG["stock_watch"] + [{"p": "ovh", "plan": "vps-1999-model9", "loc": "*"}]}
        self.http.routes = {"planCode=vps-1999": {"datacenters": []}, **self.http.routes}
        res, errors = self.s.check(cfg)
        self.assertEqual(errors, ["Hetzner: нет связи"])  # одна ошибка на хостинг
        self.assertNotIn("hetzner|cx33|fsn1", res)  # прошлое состояние не трогаем
        self.assertIsNone(res["ovh|vps-1999-model9|*"])
        res, errors = stock.Stock(self.http).check({"stock_watch": CFG["stock_watch"][:1]})
        self.assertIn("токен", errors[0])

    def test_changes(self):
        old = {"hetzner|cx33|fsn1": [], "hetzner|cx33|*": ["hel1"], "ovh|vps-2027-model1|WAW": ["WAW"]}
        new = {"hetzner|cx33|fsn1": ["fsn1"], "hetzner|cx33|*": ["hel1", "nbg1"], "ovh|vps-2027-model1|WAW": []}
        msgs = stock.changes(CFG, old, new)
        self.assertEqual(len(msgs), 3)
        self.assertIn("🟢 <b>Hetzner</b>: тариф CX33 можно заказать — FSN1 (Фалькенштайн)", msgs[0])
        self.assertIn("NBG1", msgs[1])
        self.assertNotIn("HEL1", msgs[1])  # уже был
        self.assertIn("🔴 <b>OVH</b>: тариф VPS-1 (2027) закончился (WAW (Варшава))", msgs[2])
        self.assertEqual(stock.changes(CFG, {}, new), [])  # первая проверка — молча
        self.assertEqual(stock.changes(CFG, {"hetzner|cx33|*": ["hel1"]}, {"hetzner|cx33|*": ["hel1"]}), [])
        # Из двух локаций пропала одна — не шумим; пропал из каталога — отдельный текст
        self.assertEqual(stock.changes(CFG, {"hetzner|cx33|*": ["hel1", "nbg1"]}, {"hetzner|cx33|*": ["hel1"]}), [])
        self.assertIn("пропал из каталога", stock.changes(CFG, {"hetzner|cx33|*": ["hel1"]}, {"hetzner|cx33|*": None})[0])
        up = {"stock_watch": [{"p": "hetzner", "plan": "cx43", "loc": "fsn1", "for": "srv"}]}
        self.assertEqual(stock.key(up["stock_watch"][0]), "hetzner|cx43|fsn1|srv")
        msg = stock.changes(up, {"hetzner|cx43|fsn1|srv": []}, {"hetzner|cx43|fsn1|srv": ["fsn1"]})
        self.assertEqual(msg, ["⬆️ <b>Hetzner</b>: сервер srv можно перевести на тариф CX43 — ресурсы в FSN1 (Фалькенштайн) появились"])
        msg = stock.changes(up, {"hetzner|cx43|fsn1|srv": ["fsn1"]}, {"hetzner|cx43|fsn1|srv": []})
        self.assertIn("перейти на CX43 на сервере srv снова нельзя", msg[0])

    def test_several_locations(self):
        self.assertEqual(stock.available_in({"fsn1": False, "nbg1": True, "hel1": True, "ash": True}, "fsn1,nbg1,hel1"),
                         ["hel1", "nbg1"])
        self.assertEqual(stock.available_in({"fsn1": False, "ash": True}, "fsn1,hel1"), [])
        self.assertEqual(stock.loc_name("hetzner", "fsn1,hel1"), "FSN1 (Фалькенштайн), HEL1 (Хельсинки)")
        w = {"p": "hetzner", "plan": "cx33", "loc": "fsn1,nbg1,hel1"}
        self.assertEqual(stock.status_line(w, ["nbg1"]), "✅ Hetzner CX33 · есть: NBG1 (Нюрнберг)")
        self.assertIn("❌ Hetzner CX33 · FSN1 (Фалькенштайн), NBG1", stock.status_line(w, []))
        cfg = {"stock_watch": [w]}
        msg = stock.changes(cfg, {stock.key(w): []}, {stock.key(w): ["hel1"]})
        self.assertEqual(msg, ["🟢 <b>Hetzner</b>: тариф CX33 можно заказать — HEL1 (Хельсинки)"])
        self.assertIn("закончился", stock.changes(cfg, {stock.key(w): ["hel1"]}, {stock.key(w): []})[0])

    def test_several_plans(self):
        w = {"p": "hetzner", "plan": "cx33,cx43", "loc": "fsn1", "for": "srv"}
        cfg = {**CFG, "stock_watch": [w]}
        res, errors = self.s.check(cfg)
        self.assertEqual(res, {"hetzner|cx33,cx43|fsn1|srv": ["cx43"]})  # cx33 в fsn1 нет, cx43 есть
        bad = {**CFG, "stock_watch": [{"p": "hetzner", "plan": "zz1,zz2", "loc": "fsn1"}]}
        self.assertEqual(self.s.check(bad)[0], {"hetzner|zz1,zz2|fsn1": None})
        self.assertEqual(stock.plan_name("hetzner", "cx33,cx43"), "CX33 / CX43")
        self.assertEqual(stock.plan_name("ovh", "vps-2027-model3,vps-2027-model4"), "VPS-3 (2027) / VPS-4 (2027)")
        k = stock.key(w)
        self.assertEqual(stock.changes(cfg, {k: []}, {k: ["cx43"]}),
                         ["⬆️ <b>Hetzner</b>: сервер srv можно перевести на CX43 — ресурсы в FSN1 (Фалькенштайн) появились"])
        self.assertIn("снова нельзя", stock.changes(cfg, {k: ["cx43"]}, {k: []})[0])
        self.assertEqual(stock.status_line(w, ["cx43"]), "✅ Hetzner CX33 / CX43 · FSN1 (Фалькенштайн) — есть: CX43")
        self.assertIn("❌ Hetzner CX33 / CX43", stock.status_line(w, []))
        self.assertEqual([t for t, _u in stock.available_links(cfg, {k: ["cx43"]})], ["🛒 Hetzner CX33 / CX43"])

    def test_order_links(self):
        old = {"hetzner|cx33|fsn1": [], "hetzner|cx33|*": ["hel1"], "ovh|vps-2027-model1|WAW": []}
        new = {"hetzner|cx33|fsn1": ["fsn1"], "hetzner|cx33|*": ["hel1", "nbg1"], "ovh|vps-2027-model1|WAW": ["WAW"]}
        self.assertEqual(stock.order_links(CFG, old, new), [
            ("🛒 Hetzner CX33", "https://console.hetzner.com/projects"),  # две записи CX33 — одна кнопка
            ("🛒 OVH VPS-1 (2027)", "https://www.ovhcloud.com/en-ca/vps/configurator/?planCode=vps-2027-model1")])
        self.assertEqual(stock.order_links(CFG, new, new), [])  # ничего не появилось
        self.assertEqual(stock.order_links(CFG, {}, new), [])  # первая проверка
        gb = {**CFG, "stock_ovh_subsidiary": "GB"}
        self.assertIn("www.ovhcloud.com/en-gb/vps/configurator/", stock.order_url(gb, {"p": "ovh", "plan": "x"}))
        self.assertIn("en-ie", stock.order_url({**CFG, "stock_ovh_subsidiary": "ZZ"}, {"p": "ovh", "plan": "x"}))
        up = {"stock_watch": [{"p": "ovh", "plan": "vps-2027-model2", "loc": "UK", "for": "vps-x"}]}
        self.assertEqual(stock.order_links(up, {"ovh|vps-2027-model2|UK|vps-x": []},
                                           {"ovh|vps-2027-model2|UK|vps-x": ["UK"]}), [])  # апгрейд — в панели
        state = {"hetzner|cx33|fsn1": [], "hetzner|cx33|*": ["nbg1"], "ovh|vps-2027-model1|WAW": ["WAW"]}
        self.assertEqual([t for t, _u in stock.available_links(CFG, state)], ["🛒 Hetzner CX33", "🛒 OVH VPS-1 (2027)"])
        self.assertEqual(stock.available_links(CFG, {}), [])

    def test_order_link_account_country(self):
        """Ссылка на заказ — на сайт страны аккаунта (GET /me), как в панели: аккаунт WE на ca.api — /en/, не /en-ca/."""
        keys = {**CFG, "billing": {"ovh": {"endpoint": "ovh-ca", "app_key": "a", "app_secret": "b", "consumer_key": "c"}},
                "stock_watch": [{"p": "ovh", "plan": "vps-2027-model3", "loc": "UK"}]}
        st = stock.Stock(http=lambda *a: {})
        self.addCleanup(stock.ACCOUNT.clear)
        with mock.patch.object(stock.billing.Ovh, "get", return_value={"ovhSubsidiary": "WE"}) as get, \
             mock.patch.object(st, "locations", return_value={"UK": False}):
            st.check(keys)
            st.check(keys)
        get.assert_called_once_with("/me")  # кэш на 6 ч
        self.assertEqual(stock.order_url(keys, {"p": "ovh", "plan": "vps-2027-model3"}),
                         "https://www.ovhcloud.com/en/vps/configurator/?planCode=vps-2027-model3")
        self.assertIsNone(stock.Stock(http=lambda *a: {}).ovh_account_subsidiary(CFG))  # без ключей — не спрашиваем
        st2 = stock.Stock(http=lambda *a: {})
        with mock.patch.object(stock.billing.Ovh, "get", side_effect=stock.ApiError("403")):
            self.assertIsNone(st2.ovh_account_subsidiary(keys))

    def test_view(self):
        state = {"hetzner|cx33|fsn1": [], "hetzner|cx33|*": ["hel1", "nbg1"], "ovh|vps-2027-model1|WAW": None}
        text = stock.view_text(CFG, state, ["OVH: нет связи"], "09.12 20:00")
        self.assertIn("1. ❌ Hetzner CX33 · FSN1 (Фалькенштайн) — нет в наличии", text)
        self.assertIn("2. ✅ Hetzner CX33 · есть: HEL1 (Хельсинки), NBG1 (Нюрнберг)", text)
        self.assertIn("3. ❔ OVH VPS-1 (2027) · WAW (Варшава) — нет в каталоге", text)
        self.assertIn("⚠️ OVH: нет связи", text)
        self.assertIn("раз в 5 мин", text)
        self.assertEqual(stock.view_text({}, {}, [], None).count("пока ничего"), 2)
        cfg = {"stock_watch": [{"p": "hetzner", "plan": "cx43", "loc": "fsn1", "for": "srv"},
                               {"p": "hetzner", "plan": "cx33", "loc": "fsn1"}]}
        text = stock.view_text(cfg, {"hetzner|cx43|fsn1|srv": ["fsn1"]}, [], None)
        new_part, up_part = text.split("Апгрейд текущего сервера")
        self.assertIn("2. ⚪ Hetzner CX33", new_part)
        self.assertIn("1. srv → ✅ Hetzner CX43 · FSN1 (Фалькенштайн) — можно заказать", up_part)
        self.assertIn("не удалось проверить", stock.view_text(CFG, {}, [], None))
        self.assertEqual(stock.interval_min({"stock_interval_min": 1}), 5)

    def test_settle(self):
        k = "hetzner|cx33|*"
        old = {k: ["fsn1", "nbg1"]}
        res, miss = stock.settle(old, {k: ["nbg1"]}, {})  # fsn1 пропала один раз — держим
        self.assertEqual(res, {k: ["fsn1", "nbg1"]})
        self.assertEqual(miss, {k: {"fsn1": 1}})
        self.assertEqual(stock.changes({"stock_watch": [{"p": "hetzner", "plan": "cx33", "loc": "*"}]}, old, res), [])
        res2, miss2 = stock.settle(res, {k: ["nbg1"]}, miss)  # вторая проверка подряд — закончилась
        self.assertEqual((res2, miss2), ({k: ["nbg1"]}, {}))
        res3, miss3 = stock.settle(res, {k: ["fsn1", "nbg1"]}, miss)  # вернулась — счётчик сброшен, без 🟢
        self.assertEqual((res3, miss3), ({k: ["fsn1", "nbg1"]}, {}))
        res4, _m = stock.settle({k: ["fsn1"]}, {k: None}, {})  # пропал из каталога — тоже ждём второй проверки
        self.assertEqual(res4, {k: ["fsn1"]})
        self.assertEqual(stock.settle({}, {k: ["fsn1"]}, {})[0], {k: ["fsn1"]})  # появление — сразу
        other = {"ovh|x|*": {"GRA": 1}}  # запись, которую сейчас не проверили (API не ответил), — счётчик прежний
        self.assertEqual(stock.settle(old, {k: ["nbg1"]}, other)[1], {**other, k: {"fsn1": 1}})

    def test_upgrade_options(self):
        server = {"name": "srv", "location": {"name": "fsn1"},
                  "server_type": {"name": "cx23", "cores": 2, "memory": 4.0, "disk": 40, "architecture": "x86"}}
        opts = stock.upgrade_options(server, TYPES)
        # cx22 снят с продажи, cax21 — другая архитектура, cpx11 не больше по ядрам и памяти
        self.assertEqual([(o["name"], o["available"]) for o in opts], [("cx33", False), ("cx43", True)])
        text = stock.upgrade_text(server, opts)
        self.assertIn("Сейчас: CX23 (2 vCPU, 4 ГБ RAM, 40 ГБ диск), FSN1 (Фалькенштайн)", text)
        self.assertIn("❌ CX33 — 4 vCPU, 8 ГБ RAM, 80 ГБ диск, 7.00 € в месяц", text)
        self.assertIn("✅ CX43", text)
        server["server_type"]["disk"] = 100  # диск увеличивали — меньший диск не подходит
        self.assertEqual([o["name"] for o in stock.upgrade_options(server, TYPES)], ["cx43"])
        self.assertIn("Больших тарифов", stock.upgrade_text(server, []))


class OvhUpgradeTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_vps_list(self):
        routes = {"/auth/time": 1_800_000_000, "/vps/vps-x.vps.ovh.net/datacenter": {"name": "uk1", "longName": "London"},
                  "/vps/vps-x.vps.ovh.net/serviceInfos": {"serviceId": 5},
                  "/services/5": {"billing": {"plan": {"code": "vps-2025-model1.LZ"}}},
                  "/order/upgrade/vps/": billing.ApiError("нет прав"),
                  "/vps/vps-x.vps.ovh.net": {"displayName": "vps-x", "model": {"name": "vps-2025-model1"},
                                             "zone": "Region OpenStack: os-uk1"},
                  "/vps": ["vps-x.vps.ovh.net"]}
        client = billing.Ovh({"endpoint": "ovh-ca", "app_key": "a", "app_secret": "b", "consumer_key": "c"},
                             FakeHttp(routes))
        self.assertEqual(stock.ovh_vps_list(client), [{"name": "vps-x.vps.ovh.net", "display": "vps-x",
                                                       "plan": "vps-2025-model1.LZ", "dc": "UK", "upgrades": None}])
        routes["/order/upgrade/vps/"] = [{"planCode": "vps-2025-model3"}, {"planCode": "vps-2025-model2"}]
        self.assertEqual(stock.ovh_vps_list(client)[0]["upgrades"], ["vps-2025-model3", "vps-2025-model2"])

    def test_upgrade_plans_and_text(self):
        cat = [{"plan": f"vps-2025-model{n}", "name": f"VPS-{n}"} for n in (1, 2, 3)]
        vps = {"name": "x", "display": "vps-x", "plan": "vps-2025-model1.LZ", "dc": "UK", "upgrades": None}
        self.assertEqual(stock.ovh_upgrade_plans(vps, cat), ["vps-2025-model2", "vps-2025-model3"])
        vps["upgrades"] = ["vps-2025-model3.LZ", "vps-2025-model1", "option-x", "vps-2025-model2"]
        self.assertEqual(stock.ovh_upgrade_plans(vps, []), ["vps-2025-model2", "vps-2025-model3"])
        self.assertEqual(stock.ovh_upgrade_plans({"plan": "?", "upgrades": None}, cat), [])
        text = stock.ovh_upgrade_text(vps, [("vps-2025-model2", True), ("vps-2025-model3", None)], False)
        self.assertIn("Сейчас: VPS-1 (2025), UK (Лондон)", text)
        self.assertIn("✅ VPS-2 (2025)", text)
        self.assertIn("⚪ VPS-3 (2025)", text)
        self.assertNotIn("каталога", text)
        self.assertEqual(stock.ovh_dc_code("os-waw1"), "WAW")
        self.assertIsNone(stock.ovh_dc_code(None))


if __name__ == "__main__":
    unittest.main()

"""Наличие тарифов у хостингов: можно ли сейчас заказать тариф в локации (кнопка «📦 Наличие тарифов», /stock).

Список наблюдения (`stock_watch` в settings.json, меняется из Telegram) — записи {"p": "hetzner"|"ovh",
"plan": "cx33", "loc": "fsn1"|"*"}; "*" — любая локация. Две части: тарифы для нового сервера и тарифы, на которые
можно перевести свой сервер Hetzner (апгрейд; у записи "for": имя сервера). Раз в stock_interval_min минут бот проверяет список
и пишет, когда тариф появился в локации или пропал отовсюду, где за ним следят.

Hetzner Cloud: GET /server_types — у каждого тарифа locations[] с полем available («ресурсы сейчас есть»,
с апреля 2026 вместо datacenters.server_types.available и available_for_migration — то есть это же годится
и для смены тарифа сервера). Нужен токен из billing.hetzner_token (права Read).
OVH: публичный GET /vps/order/rule/datacenter?ovhSubsidiary=…&planCode=… — по каждому датацентру
linuxStatus available / out-of-stock; ключи не нужны. Тарифы берём из публичного каталога
/order/catalog/public/vps. У Contabo API наличия нет.
"""
from __future__ import annotations

import html
import logging
import re
import time
import urllib.parse

import billing
from billing import ApiError, http_json, num
from i18n import N_, _

log = logging.getLogger("monitor_bot")
PROVIDERS = {"hetzner": "Hetzner", "ovh": "OVH"}
SUBSIDIARY = {"ovh-eu": "FR", "ovh-ca": "CA", "ovh-us": "US"}
# ovhSubsidiary самого аккаунта OVH (GET /me): ссылка на заказ ведёт на сайт этой страны — как в панели OVH и с теми же
# ценами. Регион API ovh-ca обслуживает и CA (канадские доллары), и WE (сайт /en/, доллары США).
ACCOUNT: dict[str, str] = {}
CACHE_SEC = 60          # список тарифов Hetzner и ответы OVH на время одной проверки и кнопок
CATALOG_SEC = 6 * 3600  # каталог тарифов OVH меняется редко
HETZNER_CITY = {"fsn1": N_('Фалькенштайн'), "nbg1": N_('Нюрнберг'), "hel1": N_('Хельсинки'), "ash": N_('Эшберн'),
                "hil": N_('Хиллсборо'), "sin": N_('Сингапур')}
OVH_CITY = {"GRA": N_('Гравлин'), "SBG": N_('Страсбург'), "RBX": N_('Рубе'), "BHS": N_('Монреаль'),
            "WAW": N_('Варшава'), "UK": N_('Лондон'), "DE": N_('Франкфурт'), "SGP": N_('Сингапур'),
            "SYD": N_('Сидней'), "YNM": N_('Мумбаи'),
            "EU-SOUTH-MIL": N_('Милан'), "EU-WEST-RBX": N_('Рубе'), "YYZ": N_('Торонто'), "US-EAST-VA": N_('Вирджиния'),
            "US-WEST-OR": N_('Орегон')}


def loc_list(loc: str) -> list[str]:
    """Локации записи: «fsn1,nbg1» — несколько (следим, появится ли хоть в одной), «*» — любая."""
    return [x for x in str(loc).split(",") if x]


def loc_name(provider: str, loc: str) -> str:
    """«FSN1 (Фалькенштайн)»; «*» — «любая локация»; несколько — через запятую."""
    if loc == "*":
        return _('любая локация')
    if "," in loc:
        return ", ".join(loc_name(provider, x) for x in loc_list(loc))
    if provider == "hetzner":
        city = HETZNER_CITY.get(loc.lower())
        return f"{loc.upper()} ({_(city)})" if city else loc.upper()
    city = OVH_CITY.get(loc.upper())
    return f"{loc.upper()} ({_(city)})" if city else loc.upper()


def plan_list(plan: str) -> list[str]:
    """Тарифы записи: «cx33,cx43» — несколько (апгрейд: следим, станет ли доступен хоть один)."""
    return [x for x in str(plan).split(",") if x]


def plan_name(provider: str, plan: str) -> str:
    """cx33 → CX33, vps-2027-model2 → VPS-2 (2027); несколько — через « / »."""
    if "," in plan:
        return " / ".join(plan_name(provider, x) for x in plan_list(plan))
    if provider == "ovh":
        m = re.fullmatch(r"vps-(\d{4})-model(\d+)", plan)
        return f"VPS-{m.group(2)} ({m.group(1)})" if m else plan
    return plan.upper()


def watch_list(cfg: dict) -> list[dict]:
    out = []
    for w in cfg.get("stock_watch") or []:
        if isinstance(w, dict) and w.get("p") in PROVIDERS and w.get("plan"):
            x = {"p": w["p"], "plan": str(w["plan"]), "loc": str(w.get("loc") or "*")}
            if w.get("for"):
                x["for"] = str(w["for"])
            out.append(x)
    return out


def key(w: dict) -> str:
    return f"{w['p']}|{w['plan']}|{w['loc']}" + (f"|{w['for']}" if w.get("for") else "")


# Каталог какой страны смотреть (кнопка «🌍 Каталог OVH»): страна → регион API, который её обслуживает
OVH_SUBSIDIARIES = {"CA": "ovh-ca", "GB": "ovh-eu", "FR": "ovh-eu", "DE": "ovh-eu", "PL": "ovh-eu",
                    "ES": "ovh-eu", "IT": "ovh-eu", "IE": "ovh-eu", "NL": "ovh-eu", "US": "ovh-us",
                    "QC": "ovh-ca", "WE": "ovh-ca", "ASIA": "ovh-ca", "AU": "ovh-ca", "SG": "ovh-ca", "IN": "ovh-ca"}


def ovh_endpoint(cfg: dict) -> tuple[str, str]:
    """(адрес API, ovhSubsidiary). Страна — stock_ovh_subsidiary (кнопкой или в config.yaml), иначе по endpoint
    из billing.ovh. API публичный, поэтому регион API берём по стране, а не по ключам."""
    ep = (((cfg.get("billing") or {}).get("ovh") or {}).get("endpoint")) or "ovh-eu"
    sub = str(cfg.get("stock_ovh_subsidiary") or SUBSIDIARY.get(ep, "FR")).upper()
    ep = OVH_SUBSIDIARIES.get(sub, ep)
    base = billing.OVH_ENDPOINTS.get(ep) or billing.OVH_ENDPOINTS["ovh-eu"]
    return base, sub


class Stock:
    """Запросы к API с коротким кэшем. http(method, url, headers) -> dict подменяется в тестах."""

    def __init__(self, http=http_json):
        self.http = http
        self.cache: dict[str, tuple[float, object]] = {}

    def _get(self, url: str, headers: dict, ttl: int = CACHE_SEC, force: bool = False):
        hit = self.cache.get(url)
        if hit and not force and time.time() - hit[0] < ttl:
            return hit[1]
        data = self.http("GET", url, headers)
        self.cache[url] = (time.time(), data)
        return data

    # ---------- Hetzner ----------

    def hetzner_types(self, cfg: dict, force: bool = False) -> list[dict]:
        tok = billing.configured(cfg)["hetzner"]
        if not tok:
            raise ApiError(_('нужен токен Hetzner (billing.hetzner_token в config.yaml, права Read)'))
        out, page = [], 1
        while page and page <= 5:
            d = self._get(f"{billing.HETZNER_API}/server_types?per_page=50&page={page}",
                          {"Authorization": f"Bearer {tok}"}, force=force) or {}
            out += d.get("server_types") or []
            page = ((d.get("meta") or {}).get("pagination") or {}).get("next_page")
        return out

    def hetzner_servers(self, cfg: dict) -> list[dict]:
        tok = billing.configured(cfg)["hetzner"]
        if not tok:
            raise ApiError(_('нужен токен Hetzner (billing.hetzner_token в config.yaml, права Read)'))
        d = self._get(f"{billing.HETZNER_API}/servers?per_page=50", {"Authorization": f"Bearer {tok}"}) or {}
        return d.get("servers") or []

    # ---------- OVH ----------

    def ovh_catalog(self, cfg: dict, force: bool = False) -> dict:
        base, sub = ovh_endpoint(cfg)
        return self._get(f"{base}/order/catalog/public/vps?ovhSubsidiary={urllib.parse.quote(sub)}", {},
                         ttl=CATALOG_SEC, force=force) or {}

    def ovh_plans(self, cfg: dict, force: bool = False) -> list[dict]:
        """[{"plan": "vps-2027-model1", "name": "VPS-1"}] — тарифы VPS последнего поколения из каталога."""
        return ovh_plan_list(self.ovh_catalog(cfg, force))

    def ovh_states(self, cfg: dict, plan: str, force: bool = False) -> dict[str, str]:
        """{"BHS": "ok", "GRA": "win", "UK": "none", …} — см. ovh_state."""
        base, sub = ovh_endpoint(cfg)
        q = urllib.parse.urlencode({"ovhSubsidiary": sub, "planCode": plan})
        return ovh_state(self._get(f"{base}/vps/order/rule/datacenter?{q}", {}, force=force) or {})

    def ovh_datacenters(self, cfg: dict, plan: str, force: bool = False) -> dict[str, bool]:
        """{"WAW": True, "UK": False, …} для тарифа: можно ли заказать с Linux."""
        return {k: v == "ok" for k, v in self.ovh_states(cfg, plan, force).items()}

    def ovh_vps(self, cfg: dict) -> list[dict]:
        """VPS аккаунта OVH для апгрейда; нужны ключи billing.ovh (права GET)."""
        conf = billing.configured(cfg)["ovh"]
        if not conf:
            raise ApiError(_('нужны ключи OVH (billing.ovh в config.yaml, права GET)'))
        hit = self.cache.get("ovh-vps")
        if hit and time.time() - hit[0] < CACHE_SEC:
            return hit[1]
        data = ovh_vps_list(billing.Ovh(conf, self.http))
        self.cache["ovh-vps"] = (time.time(), data)
        return data

    # ---------- Вместе ----------

    def locations(self, cfg: dict, provider: str, plan: str, force: bool = False) -> dict[str, bool] | None:
        """Где тариф есть в каталоге: {локация: можно заказать}; None — такого тарифа нет."""
        if provider == "hetzner":
            for t in self.hetzner_types(cfg, force):
                if t.get("name") == plan:
                    return hetzner_status(t)
            return None
        dcs = self.ovh_datacenters(cfg, plan, force)
        return dcs or None

    def upgrade_notes(self, cfg: dict, got: dict[str, list[str]]) -> dict[str, str]:
        """Цена к уведомлению «⬆️ можно перевести» для записей апгрейда Hetzner, где что-то появилось.
        Ошибка API — просто без цены."""
        out = {}
        for w in watch_list(cfg):
            k = key(w)
            if w["p"] != "hetzner" or not w.get("for") or k not in got:
                continue
            plans = got[k] if "," in w["plan"] else [w["plan"]]
            try:
                srv = next((s for s in self.hetzner_servers(cfg) if w["for"] in (str(s.get("name")), str(s.get("id")))),
                           None)
                if srv:
                    note = upgrade_price_note(srv, self.hetzner_types(cfg), plans)
                    if note:
                        out[k] = note
            except ApiError as e:
                log.warning("Цена апгрейда: %s", e)
        return out

    def ovh_account_subsidiary(self, cfg: dict) -> str | None:
        """Страна аккаунта OVH (ovhSubsidiary из GET /me) — нужны ключи billing.ovh; без них или при ошибке None."""
        conf = billing.configured(cfg)["ovh"]
        if not conf:
            return None
        hit = self.cache.get("ovh-me")
        if hit and time.time() - hit[0] < CATALOG_SEC:
            return hit[1]
        try:
            sub = str((billing.Ovh(conf, self.http).get("/me") or {}).get("ovhSubsidiary") or "").upper() or None
        except Exception as e:  # ссылка просто останется по стране каталога
            log.warning("OVH /me: %s", e)
            sub = None
        self.cache["ovh-me"] = (time.time(), sub)
        if sub:
            ACCOUNT["sub"] = sub
        return sub

    def check(self, cfg: dict, force: bool = False) -> tuple[dict[str, list | None], list[str]]:
        """По каждой записи списка: локации, где сейчас можно заказать (None — тариф не найден).
        Записи провайдера, который не ответил, пропускаются; ошибки — вторым значением."""
        res, errors, failed = {}, [], set()
        if any(w["p"] == "ovh" for w in watch_list(cfg)):
            self.ovh_account_subsidiary(cfg)
        for w in watch_list(cfg):
            if w["p"] in failed:
                continue
            try:
                if "," in w["plan"]:  # несколько тарифов: в списке — тарифы, доступные в локации записи
                    got, found = [], False
                    for plan in plan_list(w["plan"]):
                        locs = self.locations(cfg, w["p"], plan, force)
                        if locs is not None:
                            found = True
                            if available_in(locs, w["loc"]):
                                got.append(plan)
                    res[key(w)] = got if found else None
                    continue
                locs = self.locations(cfg, w["p"], w["plan"], force)
            except ApiError as e:
                errors.append(f"{PROVIDERS[w['p']]}: {e}")
                if w["p"] == "hetzner":  # один запрос на все тарифы — дальше будет та же ошибка
                    failed.add("hetzner")
                continue
            res[key(w)] = None if locs is None else available_in(locs, w["loc"])
        return res, errors


def hetzner_status(t: dict) -> dict[str, bool]:
    """{локация: можно заказать}. Локаций, где тариф не продаётся, в ответе нет; где снят с продажи
    (deprecation), — тоже не показываем: там его уже не закажешь, ждать нечего."""
    out = {}
    for loc in t.get("locations") or []:
        name = loc.get("name") or (loc.get("location") or {}).get("name")
        if name and not loc.get("deprecation"):
            out[name] = bool(loc.get("available"))
    return out


def ovh_state(d) -> dict[str, str]:
    """По каждому датацентру из правила заказа OVH: "ok" — можно заказать с Linux (linuxStatus), "win" — тариф
    здесь продаётся, но сейчас есть только с Windows (status или windowsStatus available), "none" — нет ничего.
    Правило перечисляет все датацентры OVH, а каталог тоже ставит тарифу все; где тариф не продаётся вовсе,
    там "none" — так же, как где он полностью распродан, API их не различает. Сайт OVH показывает тарифу
    только страны, где status available (то есть "ok" и "win")."""
    out = {}
    for dc in (d.get("datacenters") if isinstance(d, dict) else None) or []:
        code = dc.get("datacenter")
        if not code:
            continue
        linux = dc.get("linuxStatus") or dc.get("status")
        if linux == "available":
            out[str(code)] = "ok"
        elif "available" in (dc.get("status"), dc.get("windowsStatus")):
            out[str(code)] = "win"
        else:
            out[str(code)] = "none"
    return out


def ovh_status(d) -> dict[str, bool]:
    return {k: v == "ok" for k, v in ovh_state(d).items()}


def ovh_plan_list(catalog: dict) -> list[dict]:
    plans = {}
    for p in (catalog.get("plans") if isinstance(catalog, dict) else None) or []:
        m = re.fullmatch(r"vps-(\d{4})-model(\d+)", str(p.get("planCode") or ""))
        if m:
            plans[p["planCode"]] = (int(m.group(1)), int(m.group(2)), p.get("invoiceName") or "")
    if not plans:
        return []
    newest = max(y for y, _n, _i in plans.values())
    return [{"plan": code, "name": f"VPS-{n}"}
            for code, (y, n, _i) in sorted(plans.items(), key=lambda kv: kv[1][1]) if y == newest]


def available_in(locs: dict[str, bool], want: str) -> list[str]:
    if want == "*":
        return sorted(k for k, v in locs.items() if v)
    wanted = {x.lower() for x in loc_list(want)}
    return sorted(k for k, v in locs.items() if v and k.lower() in wanted)


def gained(cfg: dict, old: dict, new: dict) -> dict[str, list[str]]:
    """{ключ записи: что появилось (локации, у записи с несколькими тарифами — тарифы)}; первая проверка не в счёт."""
    out = {}
    for w in watch_list(cfg):
        k = key(w)
        if k in new and k in old:
            got = sorted(set(new[k] or []) - set(old[k] or []))
            if got:
                out[k] = got
    return out


def changes(cfg: dict, old: dict, new: dict, notes: dict[str, str] | None = None) -> list[str]:
    """Тексты уведомлений: тариф появился в новых локациях или пропал отовсюду, где за ним следят.
    Первая проверка записи (её нет в old) — без уведомления. notes — строка к уведомлению записи (цена апгрейда)."""
    out = []
    for w in watch_list(cfg):
        n_before = len(out)
        k = key(w)
        if k not in new or k not in old:
            continue
        was, now = set(old[k] or []), set(new[k] or [])
        name, prov = html.escape(plan_name(w["p"], w["plan"])), PROVIDERS[w["p"]]
        gained = sorted(now - was)
        if gained and "," in w["plan"]:  # несколько тарифов: в списке тарифы, а не локации
            plans = html.escape(", ".join(plan_name(w["p"], x) for x in gained))
            where = html.escape(loc_name(w["p"], w["loc"]))
            if w.get("for"):
                out.append(_('⬆️ <b>{p}</b>: сервер {srv} можно перевести на {plans} — ресурсы в {where} появились',
                             p=prov, srv=html.escape(w["for"]), plans=plans, where=where))
            else:
                out.append(_('🟢 <b>{p}</b>: можно заказать {plans} — {where}', p=prov, plans=plans, where=where))
        elif gained and w.get("for"):
            out.append(_('⬆️ <b>{p}</b>: сервер {srv} можно перевести на тариф {plan} — ресурсы в {locs} появились',
                         p=prov, srv=html.escape(w["for"]), plan=name,
                         locs=html.escape(", ".join(loc_name(w["p"], x) for x in gained))))
        elif gained:
            out.append(_('🟢 <b>{p}</b>: тариф {plan} можно заказать — {locs}', p=prov, plan=name,
                         locs=html.escape(", ".join(loc_name(w["p"], x) for x in gained))))
        elif was and not now:
            where = loc_name(w["p"], w["loc"])
            if new[k] is None:
                out.append(_('🔴 <b>{p}</b>: тариф {plan} пропал из каталога', p=prov, plan=name))
            elif w.get("for"):
                out.append(_('🔴 <b>{p}</b>: перейти на {plan} на сервере {srv} снова нельзя — ресурсы в {where} '
                             'закончились', p=prov, plan=name, srv=html.escape(w["for"]), where=html.escape(where)))
            else:
                out.append(_('🔴 <b>{p}</b>: тариф {plan} закончился ({where})', p=prov, plan=name,
                             where=html.escape(where)))
        if notes and notes.get(k) and gained and len(out) > n_before:
            out[-1] += "\n" + notes[k]
    return out


# Страница заказа: сайт OVH по стране каталога, конфигуратор сразу с нужным тарифом. Заказ — только там, бот не заказывает.
OVH_SITE = {"CA": "https://www.ovhcloud.com/en-ca", "GB": "https://www.ovhcloud.com/en-gb",
            "IE": "https://www.ovhcloud.com/en-ie", "FR": "https://www.ovhcloud.com/fr",
            "DE": "https://www.ovhcloud.com/de", "PL": "https://www.ovhcloud.com/pl",
            "ES": "https://www.ovhcloud.com/es-es", "IT": "https://www.ovhcloud.com/it",
            "NL": "https://www.ovhcloud.com/nl", "QC": "https://www.ovhcloud.com/fr-ca",
            "WE": "https://www.ovhcloud.com/en", "ASIA": "https://www.ovhcloud.com/asia",
            "AU": "https://www.ovhcloud.com/en-au", "SG": "https://www.ovhcloud.com/en-sg",
            "IN": "https://www.ovhcloud.com/en-in", "US": "https://us.ovhcloud.com",
            "WS": "https://www.ovhcloud.com/es"}
HETZNER_CONSOLE = "https://console.hetzner.com/projects"


def order_url(cfg: dict, w: dict) -> str:
    """Куда идти заказывать: OVH — конфигуратор VPS с тарифом, Hetzner — проекты в Console
    (там «Add server» или смена тарифа сервера; id проекта API не отдаёт)."""
    if w["p"] == "ovh":
        site = OVH_SITE.get(ACCOUNT.get("sub") or ovh_endpoint(cfg)[1], OVH_SITE["IE"])
        return f"{site}/vps/configurator/?{urllib.parse.urlencode({'planCode': w['plan']})}"
    return HETZNER_CONSOLE


def order_links(cfg: dict, old: dict, new: dict) -> list[tuple[str, str]]:
    """Кнопки к уведомлению «можно заказать»: (текст, ссылка) по записям, где появились новые локации.
    Апгрейд VPS OVH делается в панели, а не в конфигураторе, — для него кнопки нет."""
    out = []
    for w in watch_list(cfg):
        k = key(w)
        if k not in new or k not in old or not set(new[k] or []) - set(old[k] or []):
            continue
        _add_link(cfg, w, out)
    return out


def available_links(cfg: dict, state: dict) -> list[tuple[str, str]]:
    """Кнопки заказа на экран списка: по записям, где тариф сейчас можно заказать."""
    out = []
    for w in watch_list(cfg):
        if state.get(key(w)):
            _add_link(cfg, w, out)
    return out


def _add_link(cfg: dict, w: dict, out: list) -> None:
    if w["p"] == "ovh" and w.get("for"):  # апгрейд VPS OVH — в панели, не в конфигураторе
        return
    link = (_('🛒 {p} {plan}', p=PROVIDERS[w["p"]], plan=plan_name(w["p"], w["plan"])), order_url(cfg, w))
    if link not in out:
        out.append(link)


def status_line(w: dict, locs) -> str:
    name = html.escape(plan_name(w["p"], w["plan"]))
    where = html.escape(loc_name(w["p"], w["loc"]))
    prov = PROVIDERS[w["p"]]
    if locs is None:
        return _('❔ {p} {plan} · {where} — нет в каталоге', p=prov, plan=name, where=where)
    if locs == "?":
        return _('⚪ {p} {plan} · {where} — не удалось проверить', p=prov, plan=name, where=where)
    if locs:
        if "," in w["plan"]:
            return _('✅ {p} {plan} · {where} — есть: {plans}', p=prov, plan=name, where=where,
                     plans=html.escape(", ".join(plan_name(w["p"], x) for x in locs)))
        if w["loc"] == "*" or "," in w["loc"]:
            return _('✅ {p} {plan} · есть: {locs}', p=prov, plan=name,
                     locs=html.escape(", ".join(loc_name(w["p"], x) for x in locs)))
        return _('✅ {p} {plan} · {where} — можно заказать', p=prov, plan=name, where=where)
    return _('❌ {p} {plan} · {where} — нет в наличии', p=prov, plan=name, where=where)


def week_lines(cfg: dict, state: dict) -> list[str]:
    """Для недельного отчёта: что из списка «📦 Тарифов» сейчас можно заказать и чего ещё ждём."""
    items = watch_list(cfg)
    if not items:
        return []

    def label(w: dict) -> str:
        return (f"{w['for']} → " if w.get("for") else "") + f"{PROVIDERS[w['p']]} {plan_name(w['p'], w['plan'])}"
    ready, wait = [], []
    for w in items:
        got = state.get(key(w))
        if got:
            if "," in w["plan"]:  # у записи с несколькими тарифами в состоянии — тарифы
                what = [plan_name(w["p"], x) for x in got]
            else:
                what = [loc_name(w["p"], x) for x in got]
            ready.append(f"{label(w)} ({', '.join(what)})")
        else:
            wait.append(f"{label(w)} · {loc_name(w['p'], w['loc'])}")
    lines = [_('📦 Тарифы:')]
    if ready:
        lines.append("  " + _('✅ можно заказать: {items}', items=html.escape("; ".join(ready))))
    if wait:
        lines.append("  " + _('⏳ ждём: {items}', items=html.escape("; ".join(wait))))
    return lines


def view_text(cfg: dict, state: dict, errors: list[str], checked_at: str | None) -> str:
    lines = [_('📦 <b>Наличие тарифов</b>'),
             _('Бот проверяет список раз в {n} мин и пишет, когда тариф появился или закончился.',
               n=interval_min(cfg)), ""]
    items = list(enumerate(watch_list(cfg), 1))
    new = [(i, w) for i, w in items if not w.get("for")]
    up = [(i, w) for i, w in items if w.get("for")]
    lines.append(_('🆕 <b>Для нового сервера</b> — тариф можно заказать в локации:'))
    if not new:
        lines.append(_('пока ничего — кнопка «🆕 Новый сервер»'))
    for i, w in new:
        lines.append(f"{i}. " + status_line(w, state.get(key(w), "?")))
    lines += ["", _('⬆️ <b>Апгрейд текущего сервера</b> — можно перейти на тариф, не меняя локацию:')]
    if not up:
        lines.append(_('пока ничего — кнопка «⬆️ Апгрейд текущего»'))
    for i, w in up:
        lines.append(f"{i}. " + html.escape(w["for"]) + " → " + status_line(w, state.get(key(w), "?")))
    for e in errors:
        lines.append(_('⚠️ {e}', e=html.escape(e)))
    if checked_at:
        lines += ["", _('Проверено {t}. У Contabo API наличия нет.', t=checked_at)]
    return "\n".join(lines)


def interval_min(cfg: dict) -> int:
    return max(5, int(num(cfg.get("stock_interval_min")) or 5))


GONE_CHECKS = 2  # сколько проверок подряд локации (тарифа) нет, чтобы считать, что он закончился


def settle(old: dict, new: dict, miss: dict, need: int = GONE_CHECKS) -> tuple[dict, dict]:
    """Защита от дребезга при частых проверках: то, что было и пропало, держим как есть, пока его нет
    need проверок подряд, — короткий провал в ответе API не даёт 🔴 и следом снова 🟢. Появление — сразу.
    old — прошлый STATE.stock, new — ответ check(), miss — {ключ: {локация|тариф: проверок без неё}}.
    Возвращает (что записать в STATE.stock, новые счётчики; у записей, которые сейчас не проверены, — прежние)."""
    out, counts = dict(new), {k: v for k, v in miss.items() if k not in new}
    for k, now in new.items():
        was = set(old.get(k) or [])
        have = set(now or [])
        held = set()
        for item in was - have:
            n = (miss.get(k) or {}).get(item, 0) + 1
            if n < need:
                held.add(item)
                counts.setdefault(k, {})[item] = n
        if held:
            out[k] = sorted(have | held)
    return out, counts


# ---------- Смена тарифа своего сервера (Hetzner) ----------

def upgrade_options(server: dict, types: list[dict]) -> list[dict]:
    """Тарифы, на которые можно перейти в той же локации: та же архитектура, больше ядер или памяти, диск не
    меньше (смена тарифа без увеличения диска требует диск не меньше нынешнего), не сняты с продажи.
    [{"name", "cores", "memory", "disk", "available", "price"}], по цене."""
    cur = server.get("server_type") or {}
    loc = billing._location(server)
    out = []
    for t in types:
        if t.get("name") == cur.get("name") or t.get("architecture") != cur.get("architecture"):
            continue
        if num(t.get("disk")) < num(cur.get("disk")):
            continue
        if num(t.get("cores")) <= num(cur.get("cores")) and num(t.get("memory")) <= num(cur.get("memory")):
            continue
        st = hetzner_status(t)
        if loc not in st:  # нет в этой локации или снят с продажи
            continue
        out.append({"name": t["name"], "cores": t.get("cores"), "memory": t.get("memory"), "disk": t.get("disk"),
                    "available": st[loc], "price": billing._price(t.get("prices"), loc, "price_monthly")})
    return sorted(out, key=lambda x: (x["price"], x["name"]))


def upgrade_price_note(server: dict, types: list[dict], plans: list[str], currency: str = "EUR") -> str:
    """«💶 CX33: 12.49 € в месяц (+5.00 € к нынешнему CX23)» по каждому тарифу — к уведомлению об апгрейде."""
    cur = server.get("server_type") or {}
    loc = billing._location(server)
    by_name = {t.get("name"): t for t in types}
    now = billing._price((by_name.get(cur.get("name")) or cur).get("prices"), loc, "price_monthly")
    lines = []
    for plan in plans:
        t = by_name.get(plan)
        if not t:
            continue
        price = billing._price(t.get("prices"), loc, "price_monthly")
        if not price:
            continue
        diff = price - now
        lines.append(_('💶 {t}: {price} в месяц ({sign}{diff} к нынешнему {cur})', t=html.escape(plan.upper()),
                       price=billing.money(price, currency), sign="+" if diff >= 0 else "−",
                       diff=billing.money(abs(diff), currency), cur=html.escape(str(cur.get("name") or "?").upper()))
                     if now else _('💶 {t}: {price} в месяц', t=html.escape(plan.upper()),
                                   price=billing.money(price, currency)))
    return "\n".join(lines)


def upgrade_text(server: dict, opts: list[dict], currency: str = "EUR") -> str:
    cur = server.get("server_type") or {}
    loc = billing._location(server) or "?"
    lines = [_('⬆️ <b>Апгрейд текущего сервера · {name}</b>', name=html.escape(server.get("name") or "?")),
             _('Сейчас: {t} ({c} vCPU, {m:g} ГБ RAM, {d} ГБ диск), {loc}', t=html.escape(str(cur.get("name") or "?").upper()),
               c=cur.get("cores") or "?", m=num(cur.get("memory")), d=cur.get("disk") or "?",
               loc=html.escape(loc_name("hetzner", loc))), ""]
    if not opts:
        lines.append(_('Больших тарифов в этой локации нет.'))
    for o in opts:
        lines.append(_('{mark} {t} — {c} vCPU, {m:g} ГБ RAM, {d} ГБ диск, {price} в месяц',
                       mark="✅" if o["available"] else "❌", t=html.escape(o["name"].upper()), c=o["cores"],
                       m=num(o["memory"]), d=o["disk"], price=billing.money(o["price"], currency)))
    lines += ["", _('✅ — можно перейти сейчас, ❌ — в этой локации нет ресурсов. Нажмите тариф, чтобы следить: '
                    'бот напишет, когда на него можно будет перейти. Сам тариф бот не меняет — переход делается в '
                    'Hetzner Console (Rescale).')]
    return "\n".join(lines)


# ---------- Апгрейд VPS OVH ----------

def ovh_plan_code(code) -> tuple[int, int] | None:
    """«vps-2025-model2» (и с суффиксами вроде «.LZ») → (2025, 2)."""
    m = re.search(r"vps-(\d{4})-model(\d+)", str(code or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def ovh_dc_code(raw) -> str | None:
    """Датацентр VPS в код из правил заказа: «uk1», «os-waw1», «Region OpenStack: os-gra2» → UK, WAW, GRA."""
    m = re.search(r"(?:os-)?([a-z]+(?:-[a-z]+)*?)-?\d*$", str(raw or "").strip().lower())
    return m.group(1).upper() if m and m.group(1) else None


def ovh_vps_list(client, get_upgrades=True) -> list[dict]:
    """VPS аккаунта: [{"name", "display", "plan", "dc", "upgrades": [planCode…] | None}].
    upgrades — из /order/upgrade/vps/{имя} (нужно право GET /order/*); None — права нет, берём каталог."""
    out = []
    for name in client.get("/vps") or []:
        q = urllib.parse.quote(str(name), safe="")
        vps = client.get(f"/vps/{q}") or {}
        dc = None
        try:
            d = client.get(f"/vps/{q}/datacenter") or {}
            dc = ovh_dc_code(d.get("name") or d.get("longName"))
        except ApiError:
            pass
        dc = dc or ovh_dc_code(vps.get("zone"))
        plan = (vps.get("model") or {}).get("name") or ""
        try:
            info = client.get(f"/vps/{q}/serviceInfos") or {}
            if info.get("serviceId"):
                svc = client.get(f"/services/{int(info['serviceId'])}") or {}
                plan = ((svc.get("billing") or {}).get("plan") or {}).get("code") or plan
        except ApiError:
            pass
        ups = None
        if get_upgrades:
            try:
                r = client.get(f"/order/upgrade/vps/{q}") or []
                ups = [str(x.get("planCode") if isinstance(x, dict) else x) for x in r]
            except ApiError:
                ups = None
        out.append({"name": str(name), "display": str(vps.get("displayName") or name), "plan": plan, "dc": dc,
                    "upgrades": ups})
    return out


def ovh_upgrade_plans(vps: dict, catalog_plans: list[dict]) -> list[str]:
    """Тарифы VPS побольше: из ответа OVH об апгрейдах, иначе из каталога — то же поколение, модель старше."""
    cur = ovh_plan_code(vps.get("plan"))
    if vps.get("upgrades") is not None:
        codes = {}
        for c in vps["upgrades"]:
            p = ovh_plan_code(c)
            if p and (not cur or p != cur):
                codes[f"vps-{p[0]}-model{p[1]}"] = p
        return [c for c, _p in sorted(codes.items(), key=lambda kv: kv[1])]
    if not cur:
        return []
    out = []
    for x in catalog_plans:
        p = ovh_plan_code(x["plan"])
        if p and p[0] == cur[0] and p[1] > cur[1]:
            out.append(x["plan"])
    return out


def ovh_upgrade_text(vps: dict, opts: list[tuple[str, bool | None]], from_catalog: bool) -> str:
    cur = ovh_plan_code(vps.get("plan"))
    lines = [_('⬆️ <b>Апгрейд текущего сервера · {name}</b>', name=html.escape(vps["display"])),
             _('Сейчас: {t}, {loc}', t=html.escape(plan_name("ovh", f"vps-{cur[0]}-model{cur[1]}") if cur
                                                   else (vps.get("plan") or "?")),
               loc=html.escape(loc_name("ovh", vps["dc"]) if vps.get("dc") else "?")), ""]
    if not opts:
        lines.append(_('Больших тарифов в этой локации нет.'))
    for plan, ok in opts:
        mark = "✅" if ok else ("❌" if ok is False else "⚪")
        lines.append(f"{mark} {html.escape(plan_name('ovh', plan))}")
    lines += ["", _('✅ — тариф сейчас есть в датацентре сервера, ❌ — нет в наличии. Нажмите тариф, чтобы следить. '
                    'Сам тариф бот не меняет — апгрейд делается в панели OVH.')]
    if from_catalog:
        lines.append(_('Список тарифов взят из каталога OVH (у ключа нет права GET /order/*): какие из них OVH '
                       'действительно предложит для апгрейда, видно в панели.'))
    return "\n".join(lines)

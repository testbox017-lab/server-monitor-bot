"""Оплата серверов: тариф, цена в месяц, сколько набежало, дата следующего списания (кнопка «💰 Оплата», /billing).

Hetzner Cloud API (токен проекта только на чтение) и OVH API (ключи приложения с правами только GET).
Ключи лежат в config.yaml, раздел billing, и из Telegram не меняются. Бот только читает: ничего не оплачивает
и не меняет. Ответ кэшируется на CACHE_SEC, чтобы не дёргать API на каждое нажатие.

У Hetzner Cloud API нет счетов, поэтому сумма «с начала месяца» считается по почасовой цене (так Hetzner и
списывает: почасово, но не больше месячной цены), а счёт приходит в начале следующего месяца.
У OVH есть срок продления услуги и выставленные счета: показываем дату списания и последний счёт.
У Contabo и других провайдеров без API счетов цена, срок и дата оплаты вписываются в config.yaml
(billing.manual), а дата следующего списания считается от даты оплаты.
"""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import html
import http.client
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import i18n
from i18n import N_, _

HETZNER_API = "https://api.hetzner.cloud/v1"
OVH_ENDPOINTS = {"ovh-eu": "https://eu.api.ovh.com/1.0", "ovh-ca": "https://ca.api.ovh.com/1.0",
                 "ovh-us": "https://api.us.ovhcloud.com/1.0"}
OVH_TOKEN_PAGE = {"ovh-eu": "https://api.eu.ovhcloud.com/createToken/", "ovh-ca": "https://api.ca.ovhcloud.com/createToken/",
                  "ovh-us": "https://api.us.ovhcloud.com/createToken/"}
# Сервисный аккаунт (OAuth2 client credentials) — если старая страница ключей не пускает новый аккаунт
OVH_OAUTH = {"ovh-eu": "https://www.ovh.com/auth/oauth2/token", "ovh-ca": "https://ca.ovh.com/auth/oauth2/token",
             "ovh-us": "https://us.ovhcloud.com/auth/oauth2/token"}
OVH_RIGHTS = ("GET=/me", "GET=/me/%2A", "GET=/vps", "GET=/vps/%2A", "GET=/services/%2A")  # %2A = *: в конце ссылки звёздочку теряют
CACHE_SEC = 1800
TIMEOUT = 15
CURRENCY = {"EUR": "€", "USD": "$", "GBP": "£"}


class ApiError(Exception):
    """Ошибка API, текст уже для человека (без токенов и ключей)."""


def http_json(method: str, url: str, headers: dict, timeout: int = TIMEOUT, form: dict | None = None):
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    if data is not None:
        headers = {**headers, "Content-Type": "application/x-www-form-urlencoded"}
    req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": "monitor-bot", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ApiError(_('ключ не принят или у него нет прав (HTTP {status})', status=e.code)) from None
        raise ApiError(_('API ответил ошибкой HTTP {status}', status=e.code)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ApiError(_('нет связи с API: {e}', e=getattr(e, "reason", e))) from None
    except http.client.HTTPException as e:  # IncompleteRead и др.: ответ оборвался на середине
        raise ApiError(_('нет связи с API: {e}', e=repr(e))) from None
    except ValueError:
        raise ApiError(_('API прислал непонятный ответ')) from None


def num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def money(v: float, cur: str) -> str:
    sign = CURRENCY.get(cur or "", cur or "")
    return f"{v:.2f} {sign}".strip()


def fmt_date(d: dt.date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else "—"


def parse_date(s) -> dt.date | None:
    if not s:
        return None
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def gb(n) -> str:
    n = num(n)
    if n >= 1e12:
        return _('{v:.1f} ТБ', v=n / 1e12)
    return _('{v:.1f} ГБ', v=n / 1e9)


# ---------- Hetzner Cloud ----------

def _price(prices: list, location: str | None, kind: str) -> float:
    """Цена с НДС (gross) для локации; если локации нет в списке — первая."""
    for p in prices or []:
        if p.get("location") == location:
            return num((p.get(kind) or {}).get("gross"))
    return num(((prices or [{}])[0].get(kind) or {}).get("gross")) if prices else 0.0


def _location(obj: dict) -> str | None:
    """С июля 2026 у серверов и Primary IP поле location, раньше было datacenter.location."""
    loc = obj.get("location") or (obj.get("datacenter") or {}).get("location") or {}
    return loc.get("name") if isinstance(loc, dict) else loc


def hetzner_fetch(token: str, get=None) -> dict:
    """Серверы проекта, Primary IP, тома и цены. get(path) -> dict подменяется в тестах."""
    if get is None:
        def get(path):
            return http_json("GET", f"{HETZNER_API}/{path}", {"Authorization": f"Bearer {token}"})
    return {"servers": get("servers?per_page=50").get("servers") or [],
            "primary_ips": get("primary_ips?per_page=50").get("primary_ips") or [],
            "volumes": get("volumes?per_page=50").get("volumes") or [],
            "images": get("images?type=snapshot&per_page=50").get("images") or [],
            "pricing": get("pricing").get("pricing") or {}}


def hetzner_snapshots(data: dict) -> dict | None:
    """Снимки проекта: сколько, ГБ и цена в месяц (по image.price_per_gb_month). Нет снимков — None."""
    ims = [im for im in data.get("images") or [] if im.get("type", "snapshot") == "snapshot"]
    if not ims:
        return None
    pr = data.get("pricing") or {}
    size = sum(num(im.get("image_size")) for im in ims)
    per_gb = num(((pr.get("image") or {}).get("price_per_gb_month") or {}).get("gross"))
    return {"count": len(ims), "gb": size, "monthly": size * per_gb, "currency": pr.get("currency") or "EUR"}


def month_hours(now: float, created: str | None) -> tuple[int, int]:
    """(часов с начала месяца или с создания сервера, часов в месяце) по UTC — так считает Hetzner."""
    t = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    start = t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        c = dt.datetime.fromisoformat(str(created).replace("Z", "+00:00")) if created else None
    except ValueError:
        c = None
    if c and c.tzinfo and c > start:
        start = c
    days = calendar.monthrange(t.year, t.month)[1]
    return max(1, math.ceil((t - start).total_seconds() / 3600)), days * 24


def hetzner_summary(data: dict, now: float) -> list[dict]:
    pr = data.get("pricing") or {}
    cur = pr.get("currency") or "EUR"
    backup_pct = num((pr.get("server_backup") or {}).get("percentage")) / 100
    ip_prices = {p.get("type"): p.get("prices") or [] for p in pr.get("primary_ips") or []}
    vol_gb = num(((pr.get("volume") or {}).get("price_per_gb_month") or {}).get("gross"))
    out = []
    for s in data.get("servers") or []:
        st = s.get("server_type") or {}
        loc = _location(s)
        monthly = _price(st.get("prices"), loc, "price_monthly")
        hourly = _price(st.get("prices"), loc, "price_hourly")
        ips = [ip for ip in data.get("primary_ips") or []
               if ip.get("assignee_id") == s.get("id") and ip.get("assignee_type") in ("server", None)]
        if not ips:  # assignee_type может быть "unassigned" у свободных; ищем и по public_net
            ids = {(s.get("public_net") or {}).get(k, {}).get("id") for k in ("ipv4", "ipv6")
                   if isinstance((s.get("public_net") or {}).get(k), dict)}
            ips = [ip for ip in data.get("primary_ips") or [] if ip.get("id") in ids - {None}]
        ip_m = sum(_price(ip_prices.get(ip.get("type")), _location(ip) or loc, "price_monthly") for ip in ips)
        ip_h = sum(_price(ip_prices.get(ip.get("type")), _location(ip) or loc, "price_hourly") for ip in ips)
        backups_on = bool(s.get("backup_window"))
        bk_m, bk_h = (monthly * backup_pct, hourly * backup_pct) if backups_on else (0.0, 0.0)
        vols = [v for v in data.get("volumes") or [] if v.get("server") == s.get("id")]
        vol_m = sum(num(v.get("size")) * vol_gb for v in vols)
        hours, hours_month = month_hours(now, s.get("created"))
        total_m = monthly + ip_m + bk_m + vol_m
        total_h = hourly + ip_h + bk_h + (vol_m / hours_month if hours_month else 0)
        out.append({
            "name": s.get("name") or str(s.get("id")), "type": (st.get("name") or "").upper(),
            "cores": st.get("cores"), "memory": st.get("memory"), "disk": st.get("disk"), "location": loc,
            "currency": cur, "server": monthly, "ipv4": ip_m, "backups": bk_m, "volumes": vol_m,
            "monthly": total_m, "so_far": min(total_m, total_h * hours), "hours": hours,
            "traffic_out": s.get("outgoing_traffic"), "traffic_incl": s.get("included_traffic"),
        })
    return out


def next_month_first(now: float) -> dt.date:
    d = dt.datetime.fromtimestamp(now, dt.timezone.utc).date()
    return dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def hetzner_text(items: list[dict], now: float) -> list[str]:
    if not items:
        return [_('<b>Hetzner</b>: в проекте токена нет серверов')]
    lines = []
    for x in items:
        cur = x["currency"]
        spec = ", ".join(v for v in (
            _('{n} vCPU', n=x['cores']) if x.get("cores") else "",
            _('{n:g} ГБ RAM', n=num(x['memory'])) if x.get("memory") else "",
            _('{n} ГБ диск', n=x['disk']) if x.get("disk") else "",
            x.get("location") or "") if v)
        parts = [_('сервер {v}', v=f"{x['server']:.2f}")]
        if x["ipv4"]:
            parts.append(_('IP {v}', v=f"{x['ipv4']:.2f}"))
        if x["backups"]:
            parts.append(_('бэкапы {v}', v=f"{x['backups']:.2f}"))
        if x["volumes"]:
            parts.append(_('диски {v}', v=f"{x['volumes']:.2f}"))
        lines += [f"<b>Hetzner</b> · {html.escape(x['name'])}",
                  _('Тариф: {t} ({spec})', t=html.escape(x['type']), spec=html.escape(spec)),
                  _('Цена: {m} в месяц', m=money(x['monthly'], cur))
                  + (f" ({', '.join(parts)})" if len(parts) > 1 else ""),
                  _('С начала месяца: {v} ({h} ч)', v=money(x['so_far'], cur), h=x['hours']),
                  _('Счёт за месяц Hetzner выставит в начале следующего, ≈ {d}', d=fmt_date(next_month_first(now)))]
        if x.get("traffic_incl"):
            lines.append(_('Трафик наружу: {used} из {incl}', used=gb(x.get('traffic_out')), incl=gb(x['traffic_incl'])))
        lines.append("")
    return lines


def snapshots_line(snap: dict) -> str:
    return _('📸 Снимки Hetzner: {n} шт., {size} ≈ {m} в месяц', n=snap["count"], size=_('{v:.1f} ГБ', v=snap["gb"]),
             m=money(snap["monthly"], snap["currency"]))


# ---------- OVH ----------

class Ovh:
    """Мини-клиент OVH API (как официальная библиотека python-ovh): ключи приложения с подписью запросов
    или сервисный аккаунт (client_id/client_secret, OAuth2 client credentials, токен на час)."""

    def __init__(self, conf: dict, http=http_json):
        ep = conf.get("endpoint") or "ovh-eu"
        self.base = OVH_ENDPOINTS.get(ep)
        if not self.base:
            raise ApiError(_('неизвестный endpoint OVH: {e}', e=conf.get("endpoint")))
        self.oauth_url = OVH_OAUTH[ep]
        self.ak, self.as_, self.ck = (str(conf.get(k) or "") for k in ("app_key", "app_secret", "consumer_key"))
        self.client_id, self.client_secret = (str(conf.get(k) or "") for k in ("client_id", "client_secret"))
        self.http = http
        self.delta: int | None = None
        self.token: tuple[str, float] | None = None

    def bearer(self) -> str:
        if not self.token or self.token[1] <= time.time():
            r = self.http("POST", self.oauth_url, {}, form={"grant_type": "client_credentials", "scope": "all",
                                                            "client_id": self.client_id,
                                                            "client_secret": self.client_secret})
            if not isinstance(r, dict) or not r.get("access_token"):
                raise ApiError(_('OVH не выдал токен сервисного аккаунта'))
            self.token = (str(r["access_token"]), time.time() + max(60, int(num(r.get("expires_in")) or 3600) - 60))
        return self.token[0]

    def sign(self, method: str, url: str, body: str, ts: int) -> str:
        raw = "+".join([self.as_, self.ck, method, url, body, str(ts)])
        return "$1$" + hashlib.sha1(raw.encode()).hexdigest()

    def get(self, path: str, params: dict | None = None):
        if self.client_id:
            url = f"{self.base}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
            return self.http("GET", url, {"Authorization": f"Bearer {self.bearer()}"})
        if self.delta is None:  # подпись проверяет время, поэтому сверяем часы с OVH
            self.delta = int(self.http("GET", f"{self.base}/auth/time", {})) - int(time.time())
        url = f"{self.base}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
        ts = int(time.time()) + self.delta
        return self.http("GET", url, {"X-Ovh-Application": self.ak, "X-Ovh-Consumer": self.ck,
                                      "X-Ovh-Timestamp": str(ts), "X-Ovh-Signature": self.sign("GET", url, "", ts)})


def ovh_fetch(client: Ovh, now: float) -> dict:
    vps = []
    for name in client.get("/vps") or []:
        q = urllib.parse.quote(str(name), safe="")
        info = client.get(f"/vps/{q}/serviceInfos") or {}
        item = {"name": name, "info": info, "vps": {}, "service": {}}
        try:
            item["vps"] = client.get(f"/vps/{q}") or {}
        except ApiError:
            pass
        if info.get("serviceId"):
            try:
                item["service"] = client.get(f"/services/{int(info['serviceId'])}") or {}
            except ApiError:  # нет права GET /services/* — покажем то, что есть
                pass
        vps.append(item)
    bills = []
    try:
        since = (dt.datetime.fromtimestamp(now, dt.timezone.utc) - dt.timedelta(days=100)).date().isoformat()
        ids = client.get("/me/bill", {"date.from": since}) or []
        for bid in sorted(ids, reverse=True)[:3]:
            bills.append(client.get(f"/me/bill/{urllib.parse.quote(str(bid), safe='')}") or {})
    except ApiError:
        pass
    debt = None
    try:
        debt = client.get("/me/debtAccount")
    except ApiError:
        pass
    return {"vps": vps, "bills": bills, "debt": debt, "balances": ovh_balances(client)}


def ovh_balances(client: Ovh) -> list[dict] | None:
    """Деньги на счёте OVH: кредитные балансы (/me/credit/balance: предоплата, ваучеры, бонусы) и OVH-счёт
    (/me/ovhAccount). [{"name", "type", "amount": {...}}]; None — API не ответил (нет прав и т.п.)."""
    out, ok = [], False
    try:
        for name in client.get("/me/credit/balance") or []:
            b = client.get(f"/me/credit/balance/{urllib.parse.quote(str(name), safe='')}") or {}
            out.append({"name": str(name), "type": str(b.get("type") or b.get("balanceName") or name),
                        "amount": b.get("amount") or {}})
        ok = True
    except ApiError:
        pass
    try:
        for acc in client.get("/me/ovhAccount") or []:
            a = client.get(f"/me/ovhAccount/{urllib.parse.quote(str(acc), safe='')}") or {}
            out.append({"name": str(acc), "type": "OVH_ACCOUNT", "amount": a.get("balance") or {}})
        ok = True
    except ApiError:
        pass
    return out if ok else None


BALANCE_TYPES = {"PREPAID_ACCOUNT": N_('предоплата'), "VOUCHER": N_('ваучер'), "BONUS": N_('бонус'),
                 "DEPOSIT": N_('депозит'), "OVH_ACCOUNT": N_('счёт OVH')}


def _price_text(p) -> str | None:
    if isinstance(p, dict):
        if p.get("text"):
            return str(p["text"])
        if p.get("value") is not None:
            return money(num(p["value"]), p.get("currencyCode") or "")
    return None


def period_text(iso: str | None) -> str:
    """P1M → «в месяц», P12M/P1Y → «в год», остальное как есть."""
    if iso in (None, "", "P1M"):
        return _('в месяц')
    if iso in ("P1Y", "P12M"):
        return _('в год')
    return _('за период {p}', p=iso)


def months(iso) -> int | None:
    """P1M → 1, P12M/P1Y → 12, число месяцев как есть; непонятное — None."""
    if isinstance(iso, int) and iso > 0:
        return iso
    m = re.fullmatch(r"P(\d+)([MY])", str(iso or ""))
    if not m:
        return None
    return int(m.group(1)) * (12 if m.group(2) == "Y" else 1)


def last_bill(data: dict) -> dict | None:
    bills = sorted((b for b in data.get("bills") or [] if b.get("date")), key=lambda b: b["date"], reverse=True)
    return bills[0] if bills else None


def ovh_items(data: dict, today: dt.date) -> list[dict]:
    """По каждому VPS: тариф, цена, как часто списывают и сколько, дата списания, автопродление."""
    out = []
    bill = last_bill(data)
    for v in data.get("vps") or []:
        info, svc, model = v["info"], v["service"], (v["vps"].get("model") or {})
        billing = svc.get("billing") or {}
        renew = (billing.get("renew") or {}).get("current") or {}
        pricing = billing.get("pricing") or {}
        price = pricing.get("price") if isinstance(pricing.get("price"), dict) else {}
        nxt = parse_date(billing.get("nextBillingDate") or renew.get("nextDate") or info.get("expiration"))
        mode = renew.get("mode")
        auto = (info.get("renew") or {}).get("automatic") if mode is None else mode == "automatic"
        per = months(pricing.get("duration")) or 1
        every = months(renew.get("period")) or months((info.get("renew") or {}).get("period"))
        bdate = parse_date(bill.get("date")) if bill else None
        # Между прошлым счётом и следующим списанием год — значит, платят раз в год, даже если API не сообщил
        # период или сообщил помесячный (у OVH поле period бывает 1 и при годовой оплате)
        if (not every or every <= per) and nxt and bdate and (nxt - bdate).days >= 300:
            every = 12
        charge = None
        if every and every > per and price.get("value") is not None:
            charge = money(num(price["value"]) * every / per, price.get("currencyCode") or "")
        if every and every > per and not charge and bill:
            charge = _price_text(bill.get("priceWithTax"))
        mval, mcur = None, ""  # цена в месяц числом — для итога «💰 Оплаты» в одной валюте
        if price.get("value") is not None:
            mval, mcur = num(price["value"]) / per, str(price.get("currencyCode") or "")
        elif every and bill and isinstance(bill.get("priceWithTax"), dict) and bill["priceWithTax"].get("value") is not None:
            mval, mcur = num(bill["priceWithTax"]["value"]) / every, str(bill["priceWithTax"].get("currencyCode") or "")
        out.append({"name": str(v["vps"].get("displayName") or v["name"]),
                    "monthly_value": mval, "cur": mcur,
                    "plan": (billing.get("plan") or {}).get("invoiceName") or model.get("offer") or model.get("name") or "",
                    "model": model, "price": _price_text(price), "per": pricing.get("duration"),
                    "every": every if every and every > per else None, "charge": charge, "next": nxt,
                    "days": (nxt - today).days if nxt else None, "auto": auto,
                    "expires": parse_date(info.get("expiration") or billing.get("expirationDate"))})
    return out


def ovh_text(data: dict, now: float, today: dt.date) -> list[str]:
    lines = []
    if not data.get("vps"):
        lines += [_('<b>OVH</b>: у аккаунта нет VPS'), ""]
    for x in ovh_items(data, today):
        model = x["model"]
        lines.append(f"<b>OVH</b> · {html.escape(x['name'])}")
        if x["plan"]:
            spec = ", ".join(s for s in (_('{n} vCPU', n=model['vcore']) if model.get("vcore") else "",
                                         _('{n:g} ГБ RAM', n=num(model['memory']) / 1024) if model.get("memory") else "",
                                         _('{n} ГБ диск', n=model['disk']) if model.get("disk") else "") if s)
            lines.append(_('Тариф: {t}', t=html.escape(str(x['plan']))) + (f" ({spec})" if spec else ""))
        if x["price"]:
            line = _('Цена: {p} {per}', p=html.escape(x['price']), per=period_text(x['per']))
            if x["every"] == 12:
                line += _(', оплата раз в год ≈ {a}', a=html.escape(x['charge'] or "?"))
            elif x["every"]:
                line += _(', оплата раз в {n} мес. ≈ {a}', n=x['every'], a=html.escape(x['charge'] or "?"))
            lines.append(line)
        paid = x["expires"] or x["next"]
        if paid and paid >= today:
            lines.append(_('✅ Оплачено до {d}', d=fmt_date(paid)))
        if x["next"]:
            lines.append(_('Следующее списание: {d} (через {n} дн.)', d=fmt_date(x['next']), n=max(0, x['days'])))
        if x["auto"] is True:
            lines.append(_('Автопродление: ✅ включено'))
        elif x["auto"] is False:
            lines.append(_('⚠️ Автопродление выключено: услуга закончится {d}, если не оплатить вручную',
                           d=fmt_date(x['expires'])))
        lines.append("")
    b = last_bill(data)
    if b:
        amount = _price_text(b.get("priceWithTax")) or "?"
        lines.append(_('Последний счёт OVH: {d} — {a}', d=fmt_date(parse_date(b["date"])), a=html.escape(amount)))
    bal = data.get("balances")
    if bal is not None:
        money_left = [b for b in bal if num((b.get("amount") or {}).get("value")) != 0]
        if money_left:
            lines.append(_('Остаток на счёте OVH: {list}', list=", ".join(
                html.escape(_price_text(b["amount"]) or "?") + " (" + html.escape(
                    _(BALANCE_TYPES[b["type"]]) if b["type"] in BALANCE_TYPES else b["type"]) + ")"
                for b in money_left)))
        else:
            lines.append(_('Остаток на счёте OVH: 0 — списания идут с привязанного способа оплаты'))
    debt = data.get("debt") or {}
    due = (debt.get("dueAmount") or {}) if isinstance(debt, dict) else {}
    if num(due.get("value")) > 0:
        lines.append(_('❗ Долг OVH: {a}', a=html.escape(_price_text(due) or "?")))
    if lines and lines[-1] != "":
        lines.append("")
    return lines


# ---------- Вручную: провайдеры без API счетов (Contabo и др.) ----------

def add_months(d: dt.date, n: int) -> dt.date:
    """Дата через n месяцев; 31-е в коротком месяце — последний день месяца."""
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def manual_entries(cfg: dict) -> list[dict]:
    """billing.manual из config.yaml: только записи-словари с ценой или датой оплаты."""
    items = (cfg.get("billing") or {}).get("manual") or []
    return [e for e in items if isinstance(e, dict) and (e.get("price") is not None or e.get("paid"))]


def manual_items(entries: list[dict], today: dt.date) -> list[dict]:
    """Тариф, цена в месяц, сумма за срок и дата следующего списания по данным из config.yaml.

    paid — дата последней оплаты (начало оплаченного срока), period — на сколько месяцев платят за раз.
    С автопродлением дата списания сама переходит на следующий срок, когда текущий закончился."""
    out = []
    for e in entries:
        name = str(e.get("name") or e.get("provider") or "?")
        provider = str(e.get("provider") or name)
        cur = str(e.get("currency") or "")
        per = max(1, int(num(e.get("period")) or 1))
        auto = bool(e.get("auto", True))
        price = num(e.get("price")) if e.get("price") is not None else None
        paid = parse_date(e.get("paid"))
        nxt, k = (add_months(paid, per), 1) if paid else (None, 0)
        while nxt and auto and nxt < today:  # от даты оплаты, а не от прошлого результата: 31-е не «сползает»
            k += 1
            nxt = add_months(paid, per * k)
        out.append({"name": name, "provider": provider, "plan": str(e.get("plan") or ""),
                    "monthly_value": price, "cur": cur,
                    "price": money(price, cur) if price is not None else None,
                    "every": per if per > 1 else None,
                    "charge": money(price * per, cur) if price is not None else None,
                    "next": nxt, "days": (nxt - today).days if nxt else None, "auto": auto})
    return out


def manual_text(entries: list[dict], today: dt.date) -> list[str]:
    lines = []
    for x in manual_items(entries, today):
        lines.append(f"<b>{html.escape(x['provider'])}</b> · {html.escape(x['name'])}")
        if x["plan"]:
            lines.append(_('Тариф: {t}', t=html.escape(x['plan'])))
        if x["price"]:
            line = _('Цена: {p} {per}', p=html.escape(x['price']), per=period_text("P1M"))
            if x["every"] == 12:
                line += _(', оплата раз в год ≈ {a}', a=html.escape(x['charge'] or "?"))
            elif x["every"]:
                line += _(', оплата раз в {n} мес. ≈ {a}', n=x['every'], a=html.escape(x['charge'] or "?"))
            lines.append(line)
        if x["next"] and x["next"] >= today:
            lines.append(_('✅ Оплачено до {d}', d=fmt_date(x['next'])))
            lines.append(_('Следующее списание: {d} (через {n} дн.)', d=fmt_date(x['next']), n=x['days']))
        elif x["next"]:
            lines.append(_('❗ Оплаченный срок закончился {d}', d=fmt_date(x['next'])))
        if x["auto"]:
            lines.append(_('Автопродление: ✅ включено'))
        elif x["next"] and x["next"] >= today:
            lines.append(_('⚠️ Автопродление выключено: услуга закончится {d}, если не оплатить вручную',
                           d=fmt_date(x['next'])))
        lines.append("")
    return lines


def manual_reminders(entries: list[dict], today: dt.date, days) -> list[str]:
    out = []
    for x in manual_items(entries, today):
        if x["days"] not in days:
            continue
        amount = x["charge"] or "?"
        if x["auto"]:
            out.append(_('💰 <b>{p}</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте '
                         'хватает денег.', p=html.escape(x['provider']), n=x['days'], d=fmt_date(x['next']),
                         a=html.escape(amount), name=html.escape(x['name'])))
        else:
            out.append(_('⚠️ <b>{p}</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление '
                         'выключено — оплатите вручную ≈ {a}', p=html.escape(x['provider']), n=x['days'],
                         d=fmt_date(x['next']), name=html.escape(x['name']), a=html.escape(amount)))
    return out


# ---------- Итог в одной валюте ----------

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
RATES_SEC = 12 * 3600
CUR_CODES = {"€": "EUR", "$": "USD", "£": "GBP"}
_rates: dict = {"at": 0.0, "rates": None, "day": ""}  # курсы ЕЦБ, обновляются не чаще RATES_SEC
RATES_FETCH = None  # fetch() -> str для ecb_rates; тесты ставят сюда заглушку, чтобы не ходить в сеть


def cur_code(c) -> str:
    c = str(c or "").strip()
    return CUR_CODES.get(c, c.upper())


def ecb_rates(fetch=None) -> tuple[dict, str]:
    """Курсы ЕЦБ на день: ({код: сколько единиц за 1 EUR}, «ГГГГ-ММ-ДД»). fetch() -> str подменяется в тестах."""
    if fetch is None:
        def fetch():
            req = urllib.request.Request(ECB_URL, headers={"User-Agent": "monitor-bot"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read().decode("utf-8", "replace")
    try:
        xml = fetch()
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException, ValueError) as e:
        raise ApiError(_('нет связи с API: {e}', e=getattr(e, "reason", e))) from None
    rates = {"EUR": 1.0}
    for cur, rate in re.findall(r"currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([0-9.]+)['\"]", xml or ""):
        if num(rate) > 0:
            rates[cur] = num(rate)
    if len(rates) < 2:
        raise ApiError(_('API прислал непонятный ответ'))
    m = re.search(r"time=['\"](\d{4}-\d\d-\d\d)['\"]", xml)
    return rates, m.group(1) if m else ""


def rates_for(cfg: dict, now: float, fetch=None) -> tuple[dict, str]:
    """Курсы за 1 EUR: ЕЦБ (кэш 12 ч), поверх — billing.rates из config.yaml. ЕЦБ не ответил — прошлые курсы
    или только свои. Вторым — дата курса ЕЦБ («» — его нет)."""
    if _rates["rates"] is None or now - _rates["at"] > RATES_SEC:
        try:
            r, day = ecb_rates(fetch or RATES_FETCH)
            _rates.update(at=now, rates=r, day=day)
        except ApiError:
            _rates["at"] = now - RATES_SEC + 1800  # попробуем снова через полчаса
    own = {cur_code(k): num(v) for k, v in ((cfg.get("billing") or {}).get("rates") or {}).items() if num(v) > 0}
    return {"EUR": 1.0, **(_rates["rates"] or {}), **own}, (_rates["day"] if _rates["rates"] else "")


TOTAL_CURRENCIES = ("EUR", "USD", "GBP")  # кнопка «💱» в «💰 Оплате» переключает по кругу


def target_currency(cfg: dict) -> str:
    """Валюта итога: выбранная кнопкой (billing_currency), иначе billing.currency из config.yaml, иначе EUR."""
    return cur_code(cfg.get("billing_currency") or (cfg.get("billing") or {}).get("currency") or "EUR")


def next_currency(cfg: dict) -> str:
    cur = target_currency(cfg)
    i = TOTAL_CURRENCIES.index(cur) if cur in TOTAL_CURRENCIES else -1
    return TOTAL_CURRENCIES[(i + 1) % len(TOTAL_CURRENCIES)]


def total_line(parts: list[tuple[str, float | None, str]], cfg: dict, now: float, fetch=None) -> str | None:
    """parts — [(сервер, цена в месяц, валюта)]. «Итого за все серверы: ≈ X в месяц, ≈ Y в год» в валюте
    billing.currency (EUR) по курсу ЕЦБ. Валюта без курса прибавляется отдельно. Меньше двух цен — None."""
    parts = [(n, num(v), cur_code(c)) for n, v, c in parts if v]
    if len(parts) < 2:
        return None
    target = target_currency(cfg)
    rates, day = rates_for(cfg, now, fetch)
    total, other, converted = 0.0, {}, False
    for _n, v, c in parts:
        if c == target or not c:
            total += v
        elif c in rates and target in rates:
            total += v / rates[c] * rates[target]
            converted = True
        else:
            other[c] = other.get(c, 0.0) + v

    def fmt(k: float) -> str:
        return " + ".join([money(total * k, target)] + [money(v * k, c) for c, v in other.items()])
    line = _('🧾 Итого за все серверы: ≈ {m} в месяц, ≈ {y} в год', m=fmt(1), y=fmt(12))
    if converted:
        line += " " + (_('(курс ЕЦБ на {d})', d=fmt_date(parse_date(day))) if day else _('(курс из config.yaml)'))
    return line


# ---------- Вместе ----------

def configured(cfg: dict) -> dict:
    """Что настроено: {"hetzner": token|None, "ovh": dict|None, "manual": [записи из billing.manual]}."""
    b = cfg.get("billing") or {}
    tok = str(b.get("hetzner_token") or "").strip()
    o = b.get("ovh") or {}
    has_ovh = (all(str(o.get(k) or "").strip() for k in ("app_key", "app_secret", "consumer_key"))
               or all(str(o.get(k) or "").strip() for k in ("client_id", "client_secret")))
    return {"hetzner": tok or None, "ovh": o if has_ovh else None, "manual": manual_entries(cfg)}


def ovh_token_url(endpoint: str | None = None) -> str:
    return OVH_TOKEN_PAGE.get(endpoint or "ovh-eu", OVH_TOKEN_PAGE["ovh-eu"]) + "?" + "&".join(OVH_RIGHTS)


def setup_text(cfg: dict) -> str:
    c = configured(cfg)
    lines = [_('💰 <b>Оплата серверов</b>'),
             _('Бот может показывать тариф, цену в месяц и дату следующего списания. Для этого нужны ключи '
               'API только на чтение: бот ничего не оплачивает и не меняет.'), ""]
    if not c["hetzner"]:
        lines += [_('<b>Hetzner</b>: Cloud Console → ваш проект → Security → API tokens → Generate API token, '
                    'права <b>Read</b>. Токен вписать в config.yaml:'),
                  "<code>billing:\n  hetzner_token: \"…\"</code>", ""]
    if not c["ovh"]:
        lines += [_('<b>OVH</b>: откройте ссылку, войдите в аккаунт OVH, срок (Validity) — Unlimited, права уже '
                    'заполнены (только GET). Полученные три ключа вписать в config.yaml:'),
                  f"<a href=\"{html.escape(ovh_token_url(((cfg.get('billing') or {}).get('ovh') or {}).get('endpoint')))}\">{_('создать ключи OVH')}</a>",
                  "<code>billing:\n  ovh:\n    endpoint: ovh-eu\n    app_key: \"…\"\n    app_secret: \"…\"\n"
                  "    consumer_key: \"…\"</code>",
                  _('Если страница не пускает (так бывает с новыми аккаунтами OVH), подойдёт сервисный аккаунт: '
                    'вместо трёх ключей <code>client_id</code> и <code>client_secret</code>, как его создать — '
                    'в README, раздел «Оплата серверов».'), ""]
    lines.append(_('После правки config.yaml: <code>sudo systemctl restart monitor-bot</code>'))
    return "\n".join(lines)


class Billing:
    """Собирает текст и помнит его CACHE_SEC секунд."""

    def __init__(self, hetzner=hetzner_fetch, ovh=None):
        self.hetzner = hetzner
        self.ovh = ovh or (lambda conf, now: ovh_fetch(Ovh(conf), now))
        self.cache: tuple[float, str, str] | None = None   # когда, язык, текст

    def text(self, cfg: dict, today: dt.date, force: bool = False, now: float | None = None, tz=None) -> str:
        now = now or time.time()
        if not force and self.cache and now - self.cache[0] < CACHE_SEC and self.cache[1] == i18n.lang():
            return self.cache[2]
        c = configured(cfg)
        if not c["hetzner"] and not c["ovh"] and not c["manual"]:
            return setup_text(cfg)
        lines = [_('💰 <b>Оплата серверов</b>'), ""]
        parts: list[tuple[str, float | None, str]] = []  # для итога в одной валюте
        if c["hetzner"]:
            try:
                data = self.hetzner(c["hetzner"])
                hz = hetzner_summary(data, now)
                parts += [(x["name"], x["monthly"], x["currency"]) for x in hz]
                lines += hetzner_text(hz, now)
                snap = hetzner_snapshots(data)
                if snap:
                    parts.append(("snapshots", snap["monthly"], snap["currency"]))
                    lines.insert(len(lines) - 1, snapshots_line(snap))
                lines.insert(len(lines) - 1, _('Остаток на счёте Hetzner API не показывает: счёт списывается со '
                                               'способа оплаты в аккаунте'))
            except ApiError as e:
                lines += [_('<b>Hetzner</b>: не удалось узнать: {e}', e=html.escape(str(e))), ""]
        if c["ovh"]:
            try:
                od = self.ovh(c["ovh"], now)
                parts += [(x["name"], x["monthly_value"], x["cur"]) for x in ovh_items(od, today)]
                lines += ovh_text(od, now, today)
            except ApiError as e:
                lines += [_('<b>OVH</b>: не удалось узнать: {e}', e=html.escape(str(e))), ""]
        if c["manual"]:
            parts += [(x["name"], x["monthly_value"], x["cur"]) for x in manual_items(c["manual"], today)]
            lines += manual_text(c["manual"], today)
        total = total_line(parts, cfg, now)
        if total:
            lines += [total, ""]
        missing = [n for n in ("hetzner", "ovh") if not c[n]]
        if missing:
            lines.append(_('Не настроено: {names} — как подключить: /billing setup',
                           names=", ".join(n.capitalize() if n == "hetzner" else n.upper() for n in missing)))
        lines.append(_('Hetzner: цены с НДС по данным API. OVH: цена тарифа из API, последний счёт — с НДС. Обновлено {t}',
                       t=dt.datetime.fromtimestamp(now, tz).strftime("%H:%M")))
        if c["manual"]:
            lines.insert(len(lines) - 1, _('{names}: цена и даты из config.yaml (API счетов у них нет)',
                                           names=", ".join(dict.fromkeys(x["provider"] for x in manual_items(c["manual"], today)))))
        text = "\n".join(lines).strip()
        self.cache = (now, i18n.lang(), text)
        return text

    def month_lines(self, cfg: dict, today: dt.date, now: float | None = None) -> list[str]:
        """Для отчёта за месяц: цена в месяц по каждому серверу и итог в одной валюте. Ничего не настроено — пусто."""
        now = now or time.time()
        c = configured(cfg)
        if not c["hetzner"] and not c["ovh"] and not c["manual"]:
            return []
        lines = [_('💰 <b>Оплата серверов в месяц</b>')]
        parts: list[tuple[str, str, float | None, str]] = []
        if c["hetzner"]:
            try:
                data = self.hetzner(c["hetzner"])
                parts += [("Hetzner", x["name"], x["monthly"], x["currency"]) for x in hetzner_summary(data, now)]
                snap = hetzner_snapshots(data)
                if snap:
                    parts.append(("Hetzner", _('снимки ({n} шт.)', n=snap["count"]), snap["monthly"], snap["currency"]))
            except ApiError as e:
                lines.append("  " + _('Hetzner: не удалось узнать: {e}', e=html.escape(str(e))))
        if c["ovh"]:
            try:
                parts += [("OVH", x["name"], x["monthly_value"], x["cur"]) for x in ovh_items(self.ovh(c["ovh"], now), today)]
            except ApiError as e:
                lines.append("  " + _('OVH: не удалось узнать: {e}', e=html.escape(str(e))))
        parts += [(x["provider"], x["name"], x["monthly_value"], x["cur"]) for x in manual_items(c["manual"], today)]
        for prov, name, v, cur in parts:
            if v:
                lines.append("  " + f"{html.escape(str(prov))} {html.escape(str(name))}: {money(v, cur)}")
        total = total_line([(n, v, cur) for _p, n, v, cur in parts], cfg, now)
        if total:
            lines.append(total)
        return lines if len(lines) > 1 else []

    def week_lines(self, cfg: dict, today: dt.date, now: float | None = None) -> list[str]:
        """Коротко для недельного отчёта: сколько набежало за месяц у Hetzner и ближайшее списание (OVH и записи
        billing.manual). Ничего не настроено — пусто. Ошибка API — строка об этом, отчёт всё равно уходит."""
        now = now or time.time()
        c = configured(cfg)
        if not c["hetzner"] and not c["ovh"] and not c["manual"]:
            return []
        lines = [_('💰 Оплата:')]
        if c["hetzner"]:
            try:
                for s in hetzner_summary(self.hetzner(c["hetzner"]), now):
                    lines.append("  " + _('Hetzner {name}: с начала месяца {so_far} из {monthly}',
                                          name=html.escape(s["name"]), so_far=money(s["so_far"], s["currency"]),
                                          monthly=money(s["monthly"], s["currency"])))
            except ApiError as e:
                lines.append("  " + _('Hetzner: не удалось узнать: {e}', e=html.escape(str(e))))
        items = [dict(x, provider=x.get("provider") or "OVH") for x in manual_items(c["manual"], today)] if c["manual"] else []
        if c["ovh"]:
            try:
                items += [dict(x, provider="OVH") for x in ovh_items(self.ovh(c["ovh"], now), today)]
            except ApiError as e:
                lines.append("  " + _('OVH: не удалось узнать: {e}', e=html.escape(str(e))))
        items = sorted((x for x in items if x.get("next") and (x.get("days") or 0) >= 0), key=lambda x: x["days"])
        if items:
            x = items[0]
            lines.append("  " + _('Ближайшее списание: {p} {name} — {d} (через {n} дн.), ≈ {a}',
                                  p=html.escape(str(x["provider"])), name=html.escape(str(x["name"])),
                                  d=fmt_date(x["next"]), n=x["days"],
                                  a=html.escape(str(x.get("charge") or x.get("price") or "?"))))
        return lines if len(lines) > 1 else []

    def reminders(self, cfg: dict, today: dt.date, days=(7, 1), now: float | None = None) -> list[str]:
        """Напоминания о списаниях, до которых осталось ровно столько дней (вызывается раз в день).

        Записи из billing.manual напоминаются и тогда, когда API OVH не ответил."""
        c = configured(cfg)
        if not days:
            return []
        out = manual_reminders(c["manual"], today, days)
        if not c["ovh"]:
            return out
        try:
            data = self.ovh(c["ovh"], now or time.time())
        except ApiError:
            if out:
                return out
            raise
        for x in ovh_items(data, today):
            if x["days"] not in days:
                continue
            amount = x["charge"] or x["price"] or "?"
            if x["auto"] is False:
                out.append(_('⚠️ <b>OVH</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление '
                             'выключено — оплатите вручную ≈ {a}', n=x['days'], d=fmt_date(x['next']),
                             name=html.escape(x['name']), a=html.escape(amount)))
            else:
                out.append(_('💰 <b>OVH</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте '
                             'хватает денег.', n=x['days'], d=fmt_date(x['next']), a=html.escape(amount),
                             name=html.escape(x['name'])))
        return out

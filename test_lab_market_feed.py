import json
from datetime import date

import httpx
from sqlalchemy import select

import lab_market_feed as market
from domain import today

pytest_plugins = ("test_erp",)
URL = "/api/lab/market/feed"
YARN = next(iter(market.YARNS))
FABRIC = next(iter(market.FABRICS))


def test_yarn_scope_units_and_date():
    def table(country, value, basis="Local spinner price against USD L/C, daily list"):
        return f"""<div id="{country}"><table><tr><td><strong>Cotton 30/1 carded</strong><small>Cotton</small></td>
        <td>{basis}</td><td class="num">{value}</td><td>other</td>
        <td>{date.fromisoformat(today()).strftime('%d %b %Y')}</td><td>ref</td></tr></table></div>"""

    correct = table("bangladesh", "US$3.35/kg")
    assert market.yarn_prices(table("china", "US$5/kg") + correct + table("india", "US$2/kg")) == {
        YARN: {"date": today(), "value": 3.35}
    }
    for invalid in ["US$4/yd", "US$-1/kg", "US$3 to 4/kg", "US$0/kg", "Tk300/kg"]:
        assert not market.yarn_prices(table("bangladesh", invalid))
    assert not market.yarn_prices(table("bangladesh", "US$3.35/kg", "BTMA ceiling"))


def test_fabric_listing_validation():
    offer = dict(url=market.URLS[FABRIC], priceCurrency="BDT", price="490", availability="https://schema.org/InStock")

    def page(fields, label="Price ৳490 per yard"):
        data = {"@type": "Product", "sku": FABRIC, "description": label, "offers": offer | fields}
        return '<script type="application/ld+json">' + json.dumps(data) + '</script>'

    assert market.fabric_price(page({}), FABRIC)[FABRIC]["value"] == 490
    for bad in [dict(priceCurrency="USD"), dict(availability="OutOfStock"), dict(priceValidUntil=today(-1)),
                dict(price="0"), dict(url="https://example.com")]:
        assert not market.fabric_price(page(bad), FABRIC)
    assert not market.fabric_price(page({}, "490 for a pack"), FABRIC)
    assert not market.fabric_price(page({}), list(market.FABRICS)[1])


def test_automatic_price_changes_cache_isolation_and_recovery(client, monkeypatch):
    client.cookies.clear()
    clock = market.learning.now()
    monkeypatch.setattr(market.learning, "now", lambda: clock)
    calls = []
    quotes = {YARN: {"date": today(-1), "value": 3.35}, FABRIC: {"date": today(), "value": 490}}

    def pull(key):
        calls.append(key)
        ident = YARN if key == "yarn" else key
        return {ident: quotes[ident]} if ident in quotes else {}

    monkeypatch.setattr(market, "fetch", pull)

    def poll():
        return client.get(URL).json()

    first = poll()
    assert len(first["prices"]) == 2 and not first["changes"]
    assert poll() == first and len(calls) == len(market.URLS)
    assert client.post(URL, json={"price": 1}).status_code in (405, 422)
    assert poll() == first
    clock += market.INTERVAL
    quotes[YARN] = {"date": today(), "value": 3.45}
    quotes[FABRIC] = {"date": today(), "value": 455}
    changed = poll()
    assert changed["seq"] == 2
    assert [(r["before"], r["value"]) for r in changed["changes"]] == [(490, 455), (3.35, 3.45)]
    assert [len(item["points"]) for item in changed["prices"]] == [2, 1]
    clock += market.INTERVAL
    assert poll()["seq"] == 2
    clock += market.INTERVAL
    quotes[YARN] = {"date": today(-2), "value": 9}
    del quotes[FABRIC]
    cache = poll()
    assert cache["seq"] == 2 and all(x["status"] == "cached" for x in cache["prices"])
    assert [p["points"][-1]["value"] for p in cache["prices"]] == [3.45, 455]
    clock += market.INTERVAL
    quotes[FABRIC] = {"date": today(), "value": 490}
    assert poll()["changes"][0]["id"] == 3
    with market.learning.engine().connect() as c:
        assert c.execute(select(market.feed)).one().attempt == clock


def test_feed_timeout(monkeypatch):
    def offline(*a, **kw):
        raise httpx.ConnectTimeout("offline")

    monkeypatch.setattr(market.httpx, "stream", offline)
    assert market.fetch(FABRIC) == {}

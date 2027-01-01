"""Shared, public Bangladesh price observations. Never read ERP or learner quotes."""
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from html import unescape

import httpx
from sqlalchemy import JSON, Column, Integer, Table, select
from sqlalchemy.exc import IntegrityError

import lab_learning as learning
from domain import today

ARISTA = "https://aristabd.com/tools/yarn-prices/"
FABRICS = {
    "fabric-remi-cotton": "Remi cotton",
    "green-stripe-remi-fabric": "Green stripe Remi",
    "beige-with-white-strip-remi-cotton": "Beige stripe Remi cotton",
}
YARNS = {
    "cotton 30/1 carded": "30/1 carded cotton",
    "cotton 20/1 carded": "20/1 carded cotton",
    "cotton 40/1 carded": "40/1 carded cotton",
    "cotton 30/1 combed": "30/1 combed cotton",
    "cotton 20/1 combed": "20/1 combed cotton",
    "cotton 40/1 combed": "40/1 combed cotton",
    "cotton 30/1 combed slub": "30/1 combed slub cotton",
    "cotton 30/1 combed, bci": "30/1 combed BCI cotton",
    "pc 65/35 (polyester/cotton) 30/1": "30/1 PC 65/35",
    "cvc 60/40 (cotton/polyester) 30/1": "30/1 CVC 60/40",
    "grey mélange 30/1 (1-15% viscose)": "30/1 grey mélange (1–15% viscose)",
    "viscose 100% 30/1": "30/1 viscose 100%",
}
URLS = {"yarn": ARISTA, **{key: "https://fabricologybd.com/products/" + key for key in FABRICS}}
INTERVAL = 900
feed = Table(
    "lab_market_feed", learning.meta,
    Column("id", Integer, primary_key=True),
    Column("attempt", Integer, nullable=False),
    Column("data", JSON, nullable=False),
)


def yarn_prices(html):
    # Arista also shows international prices, BTMA ceilings and deferred LC ranges.
    table = html.partition('id="bangladesh"')[2].partition("</table>")[0]
    prices = {}
    for row in table.split("<tr>")[1:]:
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)
        if len(cells) != 6:
            continue
        key = unescape(re.sub("<[^>]*>", "", cells[0].split("<small")[0])).strip().lower()
        if key not in YARNS or not cells[1].startswith("Local spinner price against USD L/C,"):
            continue
        match = re.fullmatch(r"US\$(\d{1,2}(?:\.\d{1,4})?)/kg", cells[2].strip())
        if not match or not 0 < Decimal(match[1]) < 100:
            continue
        try:
            published = datetime.strptime(cells[4].split("<")[0].strip(), "%d %b %Y").date().isoformat()
        except ValueError:
            continue
        if "2020-01-01" <= published <= today():
            if key in prices:
                raise ValueError("Ambiguous LC price")
            prices[key] = {"date": published, "value": float(match[1])}
    return prices


def fabric_price(html, key):
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        product = json.loads(block)
        if not isinstance(product, dict) or product.get("@type") != "Product" or product.get("sku") != key:
            continue
        offer = product["offers"]
        if (offer["url"] != URLS[key] or offer["priceCurrency"] != "BDT"
                or offer["availability"] != "https://schema.org/InStock"):
            continue
        if offer.get("priceValidUntil") and date.fromisoformat(offer["priceValidUntil"]).isoformat() < today():
            continue
        amount = str(offer["price"])
        if not re.fullmatch(r"\d{1,5}(?:\.\d{1,2})?", amount) or Decimal(amount) <= 0:
            continue
        # Confirm the selling unit and reject a listing converted to a cut length or pack.
        unit = re.search(r"(?:per yard price:\s*(\d+(?:\.\d+)?)\s*tk|৳\s*(\d+(?:\.\d+)?)\s*per yard)",
                         product["description"], re.I)
        if unit and Decimal(unit[1] or unit[2]) == Decimal(amount):
            return {key: {"date": today(), "value": float(amount)}}
    return {}


def fetch(key):
    try:
        with httpx.stream("GET", URLS[key], timeout=6, follow_redirects=False,
                          headers={"User-Agent": "MerchPilotLab/1.0 (+https://merchpilot-ashen.vercel.app/lab/market/)"}) as res:
            res.raise_for_status()
            body = bytearray()
            for chunk in res.iter_bytes():
                body.extend(chunk)
                if len(body) > 600000:
                    raise ValueError("Page exceeds size limit")
        page = body.decode("utf-8")
        result = yarn_prices(page) if key == "yarn" else fabric_price(page, key)
        if result:
            return result
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError):
        pass
    logging.getLogger(__name__).warning("No usable market price from %s", key)
    return {}


def update(previous, incoming, now):
    records = previous.get("records", {})
    changes = previous.get("changes", [])
    seq = previous.get("seq", 0)
    for key in (*YARNS, *FABRICS):
        item = records.setdefault(key, {"points": [], "checked": None})
        points = item["points"]
        point = incoming.get(key)
        last = points[-1] if points else None
        if not point or (last and point["date"] < last["date"]):
            continue
        if last and point["value"] != last["value"]:
            seq += 1
            changes.insert(0, {"id": seq, "key": key, "at": now, "before": last["value"], **point})
        if last and last["date"] == point["date"]:
            points.pop()
        item.update(checked=now, points=(points + [point])[-90:])
    return {"records": records, "changes": changes[:100], "seq": seq, "attempt": now}


def refresh():
    # Claim a refresh before going online. Other requests can read the last snapshot meanwhile.
    now = learning.now()
    engine = learning.engine()
    with engine.begin() as c:
        current = c.execute(select(feed).where(feed.c.id == 1)).mappings().first()
        if current and now - current["attempt"] < INTERVAL:
            return current["data"]
        if current:
            claimed = c.execute(feed.update().where(feed.c.id == 1, feed.c.attempt == current["attempt"])
                                .values(attempt=now))
            if not claimed.rowcount:
                return current["data"]
        else:
            try:
                with c.begin_nested():
                    c.execute(feed.insert().values(id=1, attempt=now, data={}))
            except IntegrityError:
                return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        incoming = {k: v for result in pool.map(fetch, URLS) for k, v in result.items()}
    snapshot = update(current["data"] if current else {}, incoming, now)
    with engine.begin() as c:
        c.execute(feed.update().where(feed.c.id == 1, feed.c.attempt == now).values(data=snapshot))
    return snapshot


def public_feed():
    snapshot = refresh()
    prices = []
    for key in (*YARNS, *FABRICS):
        item = snapshot.get("records", {}).get(key)
        if not item or not item["points"]:
            continue
        yarn = key in YARNS
        status = "cached" if item["checked"] != snapshot["attempt"] else "current"
        if status == "current" and yarn and item["points"][-1]["date"] < today(-8):
            status = "dated"
        prices.append({"key": key, "status": status, **item, "kind": "Yarn" if yarn else "Fabric",
                       "unit": "kg" if yarn else "yd", "currency": "USD" if yarn else "BDT",
                       "material": YARNS[key] + " · LC" if yarn else FABRICS[key] + " · retail",
                       "source": "Arista Fashion · Bangladesh" if yarn else "Fabricology · Bangladesh",
                       "url": ARISTA + "#bangladesh" if yarn else URLS[key]})
    return {"prices": prices, "changes": snapshot.get("changes", []), "seq": snapshot.get("seq", 0),
            "attempt": snapshot.get("attempt"), "expected": len(YARNS) + len(FABRICS)}

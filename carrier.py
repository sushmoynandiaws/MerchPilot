"""DCSA 2.2 pull connector; only server-configured HTTPS endpoints."""

import json
import os
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import JSON, Column, Integer, String, Table, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError

import merch
import store as db
from domain import Model, Short, now, require

events = Table(
    "carrier_events",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("scope", String, nullable=False),
    Column("event_id", String, nullable=False),
    Column("body", JSON, nullable=False),
    UniqueConstraint("scope", "event_id"),
)


class Request(Model):
    order: merch.Positive
    line: merch.Count = 0
    consignment: Short


def configuration(booking):
    from store import company_slug

    if company_slug.get():
        return None
    config = os.getenv("MERCH_CARRIER_PROVIDERS", "")
    if config:
        providers = json.loads(config)
        require(isinstance(providers, dict), "Configure a carrier provider object")
        name = booking["forwarder"].casefold()
        match = next(
            (
                v
                for k, v in providers.items()
                if isinstance(k, str) and k.casefold() == name
            ),
            None,
        )
        if not match:
            return None
        require(isinstance(match, dict), "Invalid carrier provider configuration")
        endpoint, token, header = (
            match.get("url"),
            match.get("token"),
            match.get("header", "Authorization"),
        )
    else:
        endpoint = os.getenv("MERCH_CARRIER_EVENTS_URL", "")
        token = os.getenv("MERCH_CARRIER_TOKEN", "")
        header = os.getenv("MERCH_CARRIER_AUTH_HEADER", "Authorization")
    if not endpoint or not token:
        return None
    require(
        isinstance(endpoint, str) and isinstance(token, str),
        "Invalid carrier configuration",
    )
    parsed = urlsplit(endpoint)
    require(
        parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment,
        "Configure an HTTPS carrier events URL",
    )
    require(
        header in ("Authorization", "API-Key", "X-API-Key", "Consumer-Key"),
        "Unsupported carrier authentication header",
    )
    require("\n" not in token and "\r" not in token, "Invalid carrier token")
    return endpoint, {
        header: ("Bearer " + token if header == "Authorization" else token),
        "Accept": "application/json",
        "API-Version": "2.2.0",
    }


def booking_scope(c, u, v):
    key, _, _, line = merch.context(c, u, merch.Scope(order=v.order, line=v.line))
    require(line, "Choose a PO line")
    booking = next(
        (
            r
            for r in merch.history(c, key)
            if r["kind"] == "Booking" and r["consignment"] == v.consignment
        ),
        None,
    )
    require(booking, "Choose an existing consignment")
    return key + ":" + v.consignment, booking


def normalize(raw, booking):
    if not isinstance(raw, dict):
        return None
    ref = booking["booking"]
    eq = booking.get("container", "")
    refs = raw.get("documentReferences")
    refs = refs if isinstance(refs, list) else []
    matches = (
        raw.get("carrierBookingReference") == ref
        or (eq and raw.get("equipmentReference") == eq)
        or any(
            isinstance(r, dict)
            and r.get("documentReferenceValue") == ref
            and r.get("documentReferenceType") == "BKG"
            for r in refs
        )
    )
    if not matches:
        return None
    eid = raw.get("eventID")
    at = raw.get("eventDateTime")
    category = raw.get("eventType")
    code = (
        raw.get("equipmentEventTypeCode")
        or raw.get("transportEventTypeCode")
        or raw.get("shipmentEventTypeCode")
    )
    if (
        not isinstance(eid, str)
        or not 1 <= len(eid) <= 180
        or not isinstance(at, str)
        or category not in ("SHIPMENT", "TRANSPORT", "EQUIPMENT")
        or not isinstance(code, str)
    ):
        return None
    try:
        stamp = datetime.fromisoformat(at)
        if not stamp.tzinfo:
            return None
    except ValueError:
        return None
    call = raw.get("transportCall")
    loc = (
        raw.get("eventLocation")
        or (call.get("location") if isinstance(call, dict) else {})
        or {}
    )
    if not isinstance(loc, dict):
        loc = {}
    cls = raw.get("eventClassifierCode")
    if cls not in ("ACT", "PLN", "EST"):
        cls = "Unknown"
    return {
        "event_id": eid,
        "type": category,
        "code": code[:30],
        "event_time": stamp.isoformat(),
        "classifier": cls,
        "location": str(loc.get("locationName") or loc.get("UNLocationCode") or "")[
            :120
        ],
        "booking": ref,
        "container": str(raw.get("equipmentReference") or "")[:30],
        "retrieved": now(),
        "source": "DCSA 2.2 carrier API",
        "provider": booking["forwarder"],
    }


def fetch(booking):
    config = configuration(booking)
    require(
        config,
        "Configure an authorized carrier API URL and token before live retrieval",
    )
    endpoint, headers = config
    query = {"carrierBookingReference": booking["booking"], "limit": 100}
    collected = []
    cursor = None
    seen = set()
    with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
        for _ in range(5):
            params = {**query, **({"cursor": cursor} if cursor else {})}
            try:
                r = client.get(endpoint, headers=headers, params=params)
                r.raise_for_status()
                require(
                    len(r.content) <= 2_000_000, "Carrier response exceeds size limit"
                )
                payload = r.json()
            except (httpx.HTTPError, ValueError):
                raise ValueError(
                    "Carrier request failed. Check configured credentials, endpoint and booking reference."
                ) from None
            require(isinstance(payload, list), "Expected DCSA event list")
            collected.extend(
                x for raw in payload[:100] if (x := normalize(raw, booking))
            )
            cursor = r.headers.get("Next-Page-Cursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
    return collected


def timeline(c, scope):
    return sorted(
        c.scalars(select(events.c.body).where(events.c.scope == scope)),
        key=lambda event: (
            datetime.fromisoformat(event["event_time"]),
            event["event_id"],
        ),
    )


def read(c, u, v):
    scope, booking = booking_scope(c, u, v)
    return {
        "configured": bool(configuration(booking)),
        "provider": booking["forwarder"],
        "booking": booking["booking"],
        "events": timeline(c, scope),
    }


def sync(c, u, v):
    u.edit()
    scope, booking = booking_scope(c, u, v)
    found = fetch(booking)
    existing = set(c.scalars(select(events.c.event_id).where(events.c.scope == scope)))
    inserted = 0
    for event in found:
        if event["event_id"] not in existing:
            try:
                with c.begin_nested():
                    c.execute(
                        events.insert().values(
                            scope=scope, event_id=event["event_id"], body=event
                        )
                    )
            except IntegrityError:
                if not c.scalar(
                    select(events.c.id).where(
                        events.c.scope == scope, events.c.event_id == event["event_id"]
                    )
                ):
                    raise
            else:
                inserted += 1
            existing.add(event["event_id"])
    return {
        "inserted": inserted,
        "matched": len(found),
        "events": read(c, u, v)["events"],
    }

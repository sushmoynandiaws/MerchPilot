"""Pre-order workflow, line milestones, exceptions and communication assistance."""

import json
import re
from datetime import date, datetime
from typing import Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, String, Table, UniqueConstraint, select

import gateway
import mail_sync
import store as db
from domain import DHAKA, Line, Model, Money, NewOrder, Qty, Short, factory_for, now, require, today
from extract import extract

inquiries = Table(
    "inquiries",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("version", Integer),
    Column("body", JSON),
)


class Inquiry(Model):
    id: int = 0
    version: int = 0
    buyer: Short
    style: Short
    color: Short
    spec: str = Field(max_length=1200)
    owner: Short
    qty: Qty | None = None
    price: Money | None = None
    currency: str = Field(pattern="^[A-Z]{3}$")
    delivery: date | None = None
    factory: str = Field(max_length=90, default="")
    quote: Money | None = None
    agreed: Money | None = None
    due: date
    stage: Literal["Inquiry", "Quotation", "Negotiation", "Sample", "Closed"]
    notes: str = Field(max_length=1000, default="")
    mail_id: int | None = None


class Conversion(Model):
    version: int
    ref: Short
    date: date
    proof: str = Field(min_length=1, max_length=3000)


def pipeline(c, u):
    u.allow(not u.masked)
    return [
        dict(r.body, id=r.id, version=r.version)
        for r in c.execute(select(inquiries).order_by(inquiries.c.id.desc()))
        if u.can_see(r.body["buyer"])
    ]


def get_inquiry(c, u, i, version):
    row = c.execute(select(inquiries).where(inquiries.c.id == i)).first()
    if not row:
        raise LookupError("Inquiry not found")
    u.allow(u.can_see(row.body["buyer"]))
    if row.version != version:
        raise RuntimeError("Inquiry changed. Refresh before saving.")
    require(row.body["stage"] != "Converted", "Order already created")
    return row.body


def update_inquiry(c, i, version, b):
    if (
        c.execute(
            inquiries.update()
            .where(inquiries.c.id == i, inquiries.c.version == version)
            .values(version=version + 1, body=b)
        ).rowcount
        != 1
    ):
        raise RuntimeError("Inquiry changed. Refresh before saving.")


def save_inquiry(c, u, v):
    u.edit()
    u.allow(u.can_see(v.buyer))
    old = get_inquiry(c, u, v.id, v.version) if v.id else {}
    require(not old or old["buyer"] == v.buyer, "Keep the original buyer")
    for kind, name in (("Buyer", v.buyer), ("Factory", v.factory)):
        if name:
            db.require_partner(c, kind, name, active=old.get(kind.lower()) != name)
    if v.stage in ("Quotation", "Negotiation", "Sample") or v.quote is not None:
        require(
            v.factory and v.quote is not None,
            "Choose a factory and enter its quotation",
        )
    if v.stage == "Closed":
        require(v.notes, "Record the reason for closing")
    data = v.model_dump(mode="json", exclude={"id", "version", "mail_id"})
    if old.get("selected_quotation") and all(
        old.get(k) == data.get(k) for k in ("factory", "quote", "currency")
    ):
        data.update(
            selected_quotation=old["selected_quotation"],
            quoted_delivery=old["quoted_delivery"],
        )
    timeline = old.get("history", [])
    timeline.append({**data, "at": now(), "by": u.actor})
    data.update(
        history=timeline, source=old.get("source", ""), source_id=old.get("source_id")
    )
    if v.id:
        require(not v.mail_id, "Mail can be attached at intake")
        update_inquiry(c, v.id, v.version, data)
        return v.id
    if v.mail_id:
        u.allow(u.full)
        data["source"] = mail_sync.claim(c, v.mail_id, u.actor)
        data["source_id"] = v.mail_id
    return c.execute(
        inquiries.insert().values(body=data, version=1)
    ).inserted_primary_key[0]


def convert(c, u, i, v):
    u.edit()
    b = get_inquiry(c, u, i, v.version)
    require(
        b["stage"] not in ("Inquiry", "Closed")
        and b.get("agreed") is not None
        and b.get("qty")
        and b.get("delivery")
        and b.get("factory"),
        "Complete quotation, agreed price, quantity and delivery before conversion",
    )
    line = Line(
        style=b["style"],
        color=b["color"],
        qty=b["qty"],
        price=b["agreed"],
        currency=b["currency"],
        delivery=b["delivery"],
    )
    o = NewOrder(
        ref=v.ref,
        buyer=b["buyer"],
        factory=b["factory"],
        owner=b["owner"],
        date=v.date,
        text=f"Inquiry IN-{i} • {b['spec']}\n{v.proof}",
        lines=[line],
    )
    oid = db.create(c, o, u.actor)
    # Preserve revision references when the inquiry becomes an order.
    from merch import inherit_inquiry

    inherit_inquiry(c, i, oid)
    b.update(stage="Converted", oid=oid)
    b["history"].append(
        {"stage": "Converted", "notes": v.ref, "by": u.actor, "at": now()}
    )
    if b.get("source_id"):
        c.execute(
            mail_sync.messages.update()
            .where(mail_sync.messages.c.id == b["source_id"])
            .values(order_id=oid)
        )
    update_inquiry(c, i, v.version, b)
    return oid


STEPS = {
    "Fabric approval": 35,
    "Sample submission": 28,
    "Buyer approval": 21,
    "Production start": 18,
    "Inspection": 3,
    "Shipment": 0,
}


templates = Table(
    "ta_templates",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("buyer", String, nullable=False, index=True),
    Column("name_key", String, nullable=False),
    Column("version", Integer, nullable=False),
    Column("body", JSON, nullable=False),
    UniqueConstraint("buyer", "name_key"),
)


class Template(Model):
    id: int = Field(default=0, ge=0)
    version: int = Field(default=0, ge=0)
    buyer: Short
    name: Short
    offsets: dict[str, int]


class TemplateApply(Model):
    oid: int = Field(gt=0)
    line: int = Field(ge=0)
    version: int = Field(gt=0)
    template: int = Field(ge=0)
    template_version: int = Field(default=0, ge=0)
    all_allocations: bool = True


def template_list(c, user):
    user.allow(not user.masked)
    return [
        {"id": row.id, "buyer": row.buyer, "version": row.version, **row.body}
        for row in c.execute(select(templates).order_by(templates.c.buyer, templates.c.name_key))
        if user.can_see(row.buyer)
    ]


def save_template(c, user, v):
    user.allow(user == "reviewer" and user.can_see(v.buyer))
    db.require_partner(c, "Buyer", v.buyer)
    require(set(v.offsets) == set(STEPS), "Enter an offset for every milestone")
    offsets = [v.offsets[stage] for stage in STEPS]
    require(
        365 >= offsets[0] and offsets == sorted(offsets, reverse=True) and offsets[-1] == 0,
        "Offsets must be within 365 calendar days, in sequence, with shipment at zero",
    )
    body = {"name": v.name, "offsets": v.offsets, "by": user.actor, "at": now()}
    values = {"name_key": v.name.casefold(), "version": v.version + 1, "body": body}
    require(not c.scalar(
        select(templates.c.id).where(
            templates.c.buyer == v.buyer, templates.c.name_key == values["name_key"],
            templates.c.id != v.id,
        )
    ), "This buyer already has a template with that name")
    if v.id:
        result = c.execute(templates.update().where(
            templates.c.id == v.id, templates.c.version == v.version,
            templates.c.buyer == v.buyer,
        ).values(**values))
        if result.rowcount != 1:
            raise RuntimeError("Template changed. Refresh before editing.")
        return v.id
    require(v.version == 0, "Choose a current template")
    return c.execute(templates.insert().values(buyer=v.buyer, **values)).inserted_primary_key[0]


def apply_template(c, user, v):
    user.edit()
    order = user.order(c, v.oid)
    require(v.line < len(order["lines"]), "Unknown PO line")
    snapshot = None
    if v.template:
        template = c.execute(select(templates).where(templates.c.id == v.template)).first()
        require(template and template.buyer == order["buyer"], "Select a template for this buyer")
        if template.version != v.template_version:
            raise RuntimeError("Template changed. Refresh before applying.")
        snapshot = {
            "id": template.id, "version": template.version,
            "name": template.body["name"], "offsets": template.body["offsets"],
        }
    row = db.read(c, v.oid, lock=True)
    if row.version != v.version:
        raise RuntimeError("Order changed. Refresh before applying.")
    line = row.body["lines"][v.line]
    group = line.get("allocation", {}).get("source_line")
    changes = []
    for i, item in enumerate(row.body["lines"]):
        if i != v.line and not (
            v.all_allocations and group is not None and
            item.get("allocation", {}).get("source_line") == group
        ):
            continue
        previous = item.get("plan", {})
        current = {k: val for k, val in previous.items() if k not in ("dates", "template")}
        if snapshot:
            current["template"] = snapshot
        if previous != current:
            changes.append((i, previous, current))
            item["plan"] = current
    if changes:
        c.execute(db.orders.update().where(
            db.orders.c.id == v.oid, db.orders.c.version == v.version,
        ).values(body=row.body, version=v.version + 1))
        # One order version records a single multi-factory template application.
        db.log(c, v.oid, v.version + 1, user.actor, "calendar",
               "Buyer T&A template applied" if snapshot else "Default T&A applied",
               {"plans": {str(i): old for i, old, _ in changes}},
               {"plans": {str(i): new for i, _, new in changes}}, v.line)


class Plan(Model):
    oid: int
    line: int = Field(ge=0)
    version: int
    owner: Short
    dates: dict[str, date]
    inspected: bool
    note: str = Field(max_length=300, default="")
    reset: bool = False


def plan(c, u, v):
    u.edit()
    order = u.order(c, v.oid)
    require(v.line < len(order["lines"]), "Unknown line")
    line = order["lines"][v.line]
    require(set(v.dates) == set(STEPS), "Supply every milestone date")
    dates = [v.dates[k] for k in STEPS]
    require(
        dates == sorted(dates) and dates[0].year >= 1900,
        "Milestone dates must be in sequence",
    )
    require(not (v.inspected and line.get("qc_hold")), "QC hold: final pass required")
    require(
        not v.inspected or (line["counts"]["Cutting"] and v.note),
        "Record production and inspection evidence first",
    )
    row = db.read(c, v.oid)
    l = row.body["lines"][v.line]
    previous = l.get("plan", {})
    saved = v.model_dump(mode="json", include={"owner", "dates", "inspected", "note"})
    if v.reset:
        saved.pop("dates")
    if previous.get("template"):
        saved["template"] = previous["template"]
    l["plan"] = saved
    if (
        c.execute(
            db.orders.update()
            .where(db.orders.c.id == v.oid, db.orders.c.version == v.version)
            .values(version=v.version + 1, body=row.body)
        ).rowcount
        != 1
    ):
        raise RuntimeError("Order changed. Refresh and retry.")
    db.log(
        c,
        v.oid,
        v.version + 1,
        u.actor,
        "calendar",
        "T&A plan updated",
        previous,
        saved,
        v.line,
    )


def calendar(orders):
    result = []
    for o in orders:
        for i, l in enumerate(o["lines"]):
            deadline = date.fromisoformat(l["target"])
            plan = l.get("plan", {})
            owner = plan.get("owner", o["owner"])
            sent = l["sample"] in ["Sent", "Received", "Approved"]
            approved = l["sample"] == "Approved" and (
                not (l.get("latestTech") or l.get("managedPP"))
                or l.get("releasedTech") == l.get("latestTech", 0)
            )
            if "ppStatus" in l:
                sent = l["ppStatus"] in ("Sent", "Received", "Approved", "Changes needed")
                approved = l["ppStatus"] == "Approved"
            template = plan.get("template", {})
            offsets = template.get("offsets", STEPS)
            done = [
                l["sample"] != "Awaiting fabric",
                sent,
                approved,
                l["counts"]["Cutting"] > 0,
                not l["qc_hold"] if "qc_hold" in l else plan.get("inspected", False),
                l["counts"]["Shipped"] > 0
                and l["counts"]["Shipped"] >= l["confirmed"].get("qty", 10**10),
            ]
            for stage, finished in zip(STEPS, done, strict=True):
                days = offsets[stage]
                due = (
                    plan.get("dates", {}).get(stage)
                    or date.fromordinal(max(1, deadline.toordinal() - days)).isoformat()
                )
                result.append(
                    {
                        "oid": o["id"],
                        "line": i,
                        "stage": stage,
                        "done": finished,
                        "due": due,
                        "owner": owner,
                        "manual": bool(plan.get("dates")),
                        "template": template.get("name", ""),
                        "note": plan.get("note", ""),
                        "latePlan": due > deadline.isoformat(),
                        "target": deadline.isoformat(),
                        "confirmed": bool(l["confirmed"].get("delivery")),
                    }
                )
    return result


def worklist(orders, inquiries=(), milestones=(), pending=()):
    entries = list(pending)
    for o in orders:
        for i, l in enumerate(o["lines"]):
            if "mailReview" in l:
                entries.append(dict(l["mailReview"], oid=o["id"], line=i))
            for issue in l["issues"]:
                entries.append(
                    {
                        **issue,
                        "oid": o["id"],
                        "line": i,
                        "since": issue.get("since", l["docs"][-1]["date"]),
                    }
                )
    for item in [*calendar(orders), *milestones]:
        if not item["done"] and (
            item["due"] <= today(3)
            or item["latePlan"]
            or item.get("status") == "Blocked"
        ):
            entries.append(
                {
                    **item,
                    "category": "Milestone",
                    "key": f"advanced-{item['advanced']}"
                    if item.get("advanced")
                    else "plan-" + item["stage"],
                    "title": item["stage"],
                    "next": "Confirm "
                    + item["stage"].lower()
                    + " status and expected completion.",
                    "since": item["due"],
                }
            )
    by_order = {o["id"]: o for o in orders}
    for e in entries:
        order = by_order[e["oid"]]
        line = order["lines"][e["line"]]
        e["factory"] = line.get("factory_master") or factory_for(order, line)
        e["id"] = f"{e['oid']}/{e['line']}/{e['key']}"
        e["wait"] = max(
            0, (date.fromisoformat(today()) - date.fromisoformat(e["since"])).days
        )
    for x in inquiries:
        if x["stage"] in ("Closed", "Converted"):
            continue
        since = datetime.fromisoformat(x["history"][-1]["at"]).astimezone(DHAKA).date()
        entries.append(
            {
                "id": f"IN-{x['id']}",
                "inquiry": x["id"],
                "category": "Inquiry",
                "title": f"{x['stage']} · {x['style']} · {x['color']}",
                "next": x["notes"] or f"Follow up with {x['buyer']} on {x['style']}",
                "buyer": x["buyer"],
                "owner": x["owner"],
                "due": x["due"],
                "since": since.isoformat(),
                "wait": max(0, (date.fromisoformat(today()) - since).days),
            }
        )
    for item in entries:
        due = item["due"]
        item["priority"] = (
            "Escalated"
            if due < today()
            else "Due today"
            if due == today()
            else "Due soon"
            if due <= today(3)
            else "Scheduled"
        )
    return sorted(entries, key=lambda x: x["due"])


def quality(orders, partners=None):
    rows = []
    seen = set()
    masters = {(m["kind"], m["name"]): m for m in (partners or [])}
    for o in orders:
        for i, l in enumerate(o["lines"]):
            key = tuple(
                s.casefold().strip()
                for s in (o["buyer"], o["ref"], l["style"], l["color"], factory_for(o, l))
            )
            flags = [
                {
                    "category": j["category"],
                    "detail": j["title"],
                    "key": j["key"],
                    "owner": j["owner"],
                    "due": j["due"],
                    "next": j["next"],
                    "overdue": bool(j["overdue"]),
                }
                for j in l["issues"]
                if j["category"] in ("Missing", "Conflict", "Approval")
            ]
            if "mailReview" in l:
                review = l["mailReview"]
                flags.append(
                    {
                        k: review[k]
                        for k in (
                            "category",
                            "key",
                            "owner",
                            "due",
                            "overdue",
                            "next",
                            "detail",
                            "mail",
                        )
                    }
                )
            if key in seen:
                flags.append(
                    {
                        "category": "Duplicate",
                        "detail": "Repeated PO line",
                        "next": "Compare style and colour on this PO.",
                    }
                )
            seen.add(key)
            signatures = set()
            for doc in l["docs"]:
                if doc.get("rejected"):
                    continue
                sig = (
                    doc["kind"],
                    doc["date"],
                    " ".join(doc["text"].casefold().split()),
                    json.dumps(doc["values"], sort_keys=True),
                )
                if sig in signatures:
                    flags.append(
                        {
                            "category": "Duplicate",
                            "detail": f"Repeated evidence #{doc['id']}",
                            "key": f"archive{doc['id']}",
                            "next": "Compare the evidence and reject the duplicate if it is unverified.",
                        }
                    )
                signatures.add(sig)
            if partners is not None:
                complete = l["counts"]["Shipped"] >= l["confirmed"].get(
                    "qty", l["buyer"]["qty"]
                )
                for k in ("Buyer", "Factory"):
                    name = o["buyer"] if k == "Buyer" else factory_for(o, l)
                    master = masters.get((k, name))
                    if master is None:
                        flags.append(
                            {
                                "category": "Master data",
                                "detail": f"{k} is missing from Partners",
                                "next": f"Review partner record for {name}.",
                            }
                        )
                    elif master["status"] == "Archived" and not complete:
                        flags.append(
                            {
                                "category": "Master data",
                                "detail": f"{k} archived on open PO",
                                "next": "Review existing commitments in Partners.",
                                "partner": master["id"],
                            }
                        )
            for flag in flags:
                flag.setdefault("owner", o["owner"])
                flag.setdefault("due", None)
                flag.setdefault("overdue", False)
            rows.append({"oid": o["id"], "line": i, "flags": flags})
    return rows


class Message(Model):
    text: str = Field(min_length=1, max_length=58000)
    mail_id: int | None = None
    mode: Literal["local", "cloud"] = "local"


def classify(text, fields, warnings, orders, tags=None):
    groups = {"Confirmed": [], "Requested": [], "Conditional": [], "Unverified": []}
    for line in re.split(r"[\r\n\f]+|(?<=[.!?])\s+", text):
        line = line.strip()
        if not line:
            continue
        if re.search(
            r"subject to|pending|depending on|provided that|conditional|if available|unless|provided |expect(?:ed)?\b|tentative",
            line,
            re.IGNORECASE,
        ):
            label = "Conditional"
        elif re.search(
            r"\?|^(?:confirm|approve)\b|\b(?:please|request(?:ed)?|would like|kindly|need|could you|can you|require)\b",
            line,
            re.IGNORECASE,
        ):
            label = "Requested"
        elif re.search(
            r"n['’]t\b|\b(no|not|never|unconfirmed|unapproved|cannot|awaiting|without|rejected|declined|cancelled|canceled|will|may(?!\s+\d)|might|would|if|yet|to be)\b",
            line,
            re.IGNORECASE,
        ):
            label = "Unverified"
        elif re.search(
            r"\b(confirm(?:ed)?|approv(?:e|ed)|agreed|accepted|received|completed|shipped|delivered)\b",
            line,
            re.IGNORECASE,
        ):
            label = "Confirmed"
        else:
            label = (tags or {}).get(line, "Unverified")
        if len(groups[label]) < 12:
            groups[label].append(line[:600])
    oid, line, reason = mail_sync.match(text, orders)
    missing = []
    if oid and line is not None:
        l = next(o for o in orders if o["id"] == oid)["lines"][line]
        for k, v in fields.items():
            prev = l["confirmed"].get(k)
            if prev is not None and prev != v["value"]:
                warnings.append(
                    f"{k} differs from approved value • {prev} → {v['value']}"
                )
        missing = [x["title"] for x in l["issues"] if x["category"] == "Missing"]
    else:
        missing = [k for k in ("ref", "qty", "price", "delivery") if k not in fields]
        if reason != "Unmatched":
            warnings.append(reason + ". Review the order manually.")
    warnings = list(dict.fromkeys(warnings))
    actions = []
    if warnings:
        actions.append(
            "Check discrepancies against the original PO and ask for clarification."
        )
    if groups["Conditional"]:
        actions.append("Record a target only. Obtain unconditional confirmation.")
    if missing:
        actions.append("Request the outstanding details from the merchandiser.")
    if groups["Requested"]:
        actions.append("Log the request and wait for explicit acceptance.")
    if groups["Confirmed"]:
        actions.append("Verify the wording and sender before linking evidence.")
    return {
        "groups": groups,
        "match": reason,
        "oid": oid,
        "line": line,
        "missing": missing,
        "warnings": warnings,
        "actions": actions or ["Verify the source before filing."],
    }


def assist(u, v):
    u.allow(not u.masked)
    cloud = v.mode == "cloud"
    if cloud or v.mail_id is not None:
        u.allow(u.full)
    if cloud:
        require(
            gateway.config()["documents"], "Cloud analysis is disabled in AI gateway."
        )
    with db.workspace_engine().connect() as c:
        orders = u.orders(c)
        saved = (
            mail_sync.get_item(c, v.mail_id, refresh=True)
            if v.mail_id is not None
            else None
        )
    text = saved["text"] if saved else v.text
    warnings = list(saved["warnings"]) if saved else []
    if saved and not cloud:
        data = saved
    else:
        data = extract(text, "communication" if cloud else "rules")
        mail_sync.screen_changes(text, data["fields"], warnings)
    result = {
        **classify(text, data["fields"], warnings, orders, data.get("tags")),
        "mode": data["mode"],
        "fields": data["fields"],
    }
    if saved:
        if saved.get("threadRef") and result["match"] == "Unmatched":
            result.update(
                oid=saved["matched"], line=saved["line"], match="Thread reference"
            )
        result["source"] = {
            "mail": saved["id"],
            "sender": saved["sender"],
            "status": saved["status"],
            "kind": saved["kind"],
            "linked": saved["linked"],
        }
    return result


def compose(order, item, use_ai):
    l = order["lines"][item["line"]]
    subject = f"Follow-up on {order['ref']} • {item['title']}"
    context = f"{order['ref']} / {l['style']} / {l['color']}"
    if "allocation" in l:
        context += " / " + factory_for(order, l)
    text = f"Dear {item['owner']},\n\nPlease share an update on {context}.\n\n{item['title']} — {item['next']}\nOur follow-up date is {item['due']}. Please confirm the current status and attach the supporting record. If anything is pending, please provide the expected completion date.\n\nThank you,\nMerchandising team"
    mode = "Local draft"
    if use_ai:
        require(
            gateway.config()["documents"],
            "Enable manual cloud processing in AI gateway first",
        )
        answer, mode = gateway.route(text, "draft")
        if answer:
            draft = answer["draft"]
            numbers = r"\d+(?:[.,/-]\d+)*"
            if (
                order["ref"] in draft
                and str(item["due"]) in draft
                and sorted(re.findall(numbers, text))
                == sorted(re.findall(numbers, draft))
            ):
                return {"subject": subject, "text": draft, "mode": mode}
            mode = "AI changed a reference, date or number • local draft"
        else:
            mode += " • local draft"
    return {
        "subject": subject,
        "text": text,
        "mode": mode,
    }


def conversation(items, cloud=False):
    tags = {}
    mode = "Local review"
    if cloud:
        require(gateway.config()["documents"], "Enable manual cloud processing first")
        # Only classifications are shared across turns, never extracted order values.
        context = "\n\n".join(m["text"] for m in items[-30:])
        response, provider = gateway.route(context[-10000:], "communication")
        tags = response.get("_tags", {})
        mode = provider if tags else provider + " · local review"
    timeline = []
    for m in items[-30:]:
        groups = classify(m["text"], {}, [], [], tags)["groups"]
        timeline.append(
            {
                k: m[k]
                for k in (
                    "id",
                    "sender",
                    "date",
                    "status",
                    "subject",
                    "kind",
                    "matched",
                )
            }
            | {
                "groups": groups,
                "values": {
                    k: v["value"] for k, v in m["fields"].items() if k != "condition"
                },
            }
        )
    return {
        "timeline": timeline,
        "mode": mode,
        "limited": len(items) > 30 or sum(len(m["text"]) + 2 for m in items) > 10000,
    }

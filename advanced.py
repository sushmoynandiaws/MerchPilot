"""Operational registers and authorized, evidence-grounded analytics."""

from datetime import date
from decimal import Decimal as D
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, Table, select

import gateway
import merch
import reports
import store as db
from domain import Action, Model, Short, now, require, today

records = Table(
    "advanced_records",
    db.meta,
    Column("revision", Integer, primary_key=True),
    Column("body", JSON, nullable=False),
)
Amount = merch.Amount
Positive = merch.Positive
Note = merch.Note
Stage = Literal["Cutting", "Sewing", "Finishing", "Packing", "Shipped"]


class Supplier(Model):
    kind: Literal["Supplier"]
    name: Short
    contact: Short
    category: Short
    terms: Note = ""


class OrderScope(Model):
    order: Positive
    line: merch.Count = 0


class Purchase(OrderScope):
    kind: Literal["Purchase order"]
    reference: Short
    supplier: Short
    item: Short
    unit: Literal["kg", "g", "m", "yd", "pcs", "set", "dozen", "roll"]
    quantity: Amount
    unit_price: Amount
    due: date


class Receipt(Model):
    kind: Literal["Goods receipt"]
    purchase: Positive
    reference: Short
    quantity: Amount
    received: date


class Reserve(OrderScope):
    kind: Literal["Stock reservation"]
    purchase: Positive
    quantity: Amount


class Issue(Model):
    kind: Literal["Material issue", "Release reservation"]
    reservation: Positive
    quantity: Amount
    event_date: date


class Milestone(OrderScope):
    kind: Literal["Milestone"]
    code: Short
    title: Short
    owner: Short
    start: date
    due: date
    predecessors: Note = ""


class MilestoneUpdate(OrderScope):
    kind: Literal["Milestone update"]
    milestone: Positive
    status: Literal["In progress", "Blocked", "Complete"]
    event_date: date
    notes: Short


class Daily(OrderScope):
    kind: Literal["Daily production"]
    stage: Stage
    event_date: date
    target: merch.Count
    actual: merch.Count
    notes: Note = ""


class Write(Model):
    version: merch.Count
    data: Annotated[
        Supplier
        | Purchase
        | Receipt
        | Reserve
        | Issue
        | Milestone
        | MilestoneUpdate
        | Daily,
        Field(discriminator="kind"),
    ]


class Query(Model):
    question: str = Field(min_length=1, max_length=400)
    ai: bool = False


forms = {}
for model in (
    Supplier,
    Purchase,
    Receipt,
    Reserve,
    Issue,
    Milestone,
    MilestoneUpdate,
    Daily,
):
    schema = model.model_json_schema()
    kind = schema["properties"]["kind"]
    for name in kind.get("enum", [kind.get("const")]):
        forms[name] = schema

PROC = {
    "Supplier",
    "Purchase order",
    "Goods receipt",
    "Stock reservation",
    "Material issue",
    "Release reservation",
}
SCHED = {"Milestone", "Milestone update", "Daily production"}


def all_rows(c):
    return list(c.scalars(select(records.c.body).order_by(records.c.revision)))


def by_id(rows, revision, kind):
    row = next(
        (r for r in rows if r["revision"] == revision and r["kind"] == kind), None
    )
    require(row, "Choose a current " + kind.lower())
    return row


def order_line(c, u, order, line):
    o = u.order(c, order)
    require(line < len(o["lines"]), "Unknown PO line")
    return o, o["lines"][line]


def stock_key(row):
    return (row["supplier"], row["item"], row["unit"])


def stock(rows):
    result = {}
    for purchase in (r for r in rows if r["kind"] == "Purchase order"):
        key = stock_key(purchase)
        item = result.setdefault(
            key,
            {
                "supplier": key[0],
                "item": key[1],
                "unit": key[2],
                "ordered": D(0),
                "received": D(0),
                "issued": D(0),
                "reserved": D(0),
            },
        )
        item["ordered"] += D(purchase["quantity"])
        item["received"] += sum(
            (
                D(r["quantity"])
                for r in rows
                if r["kind"] == "Goods receipt"
                and r["purchase"] == purchase["revision"]
            ),
            D(0),
        )
        for reservation in (
            r
            for r in rows
            if r["kind"] == "Stock reservation"
            and r["purchase"] == purchase["revision"]
        ):
            used = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] == "Material issue"
                    and r["reservation"] == reservation["revision"]
                ),
                D(0),
            )
            released = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] == "Release reservation"
                    and r["reservation"] == reservation["revision"]
                ),
                D(0),
            )
            item["issued"] += used
            item["reserved"] += D(reservation["quantity"]) - used - released
    for item in result.values():
        item["on_hand"] = item["received"] - item["issued"]
        item["available"] = item["on_hand"] - item["reserved"]
        item["incoming"] = item["ordered"] - item["received"]
    return result


def bom_need(c, order, line, item, unit):
    rows = merch.history(c, f"O{order}-{line}")
    o = db.record(db.read(c, order))
    values = o["lines"][line]["buyer"] | o["lines"][line]["confirmed"]
    bom = merch.current_bom(rows, values.get("qty"), values.get("currency"))
    require(
        bom, "Save a current BOM matching quantity, currency and the latest tech pack"
    )
    need = sum(
        (
            D(r["required"])
            for r in bom["requirements"]
            if r["item"] == item and r["unit"] == unit
        ),
        D(0),
    )
    require(need > 0, "Material and unit must match the current BOM")
    return need


def same_line(r, v):
    return r.get("order") == v.order and r.get("line") == v.line


def production_actuals(c, orders):
    result = {}
    for event in c.execute(
        select(db.events).where(
            db.events.c.oid.in_(orders), db.events.c.action == "production"
        )
    ):
        event_day = reports.local(event.at)
        for stage, count in event.after.items():
            key = (event.oid, event.line, stage, event_day)
            result[key] = result.get(key, 0) + count - event.before.get(stage, 0)
    return result


def save(c, u, body):
    u.edit()
    rows = all_rows(c)
    version = rows[-1]["revision"] if rows else 0
    if body.version != version:
        raise RuntimeError("Workspace changed. Refresh and retry.")
    v = body.data
    extra = {}
    if v.kind in PROC:
        u.allow(u.full)
        if isinstance(v, Supplier):
            require(
                not any(
                    r["kind"] == v.kind and r["name"].casefold() == v.name.casefold()
                    for r in rows
                ),
                "Supplier already exists",
            )
        elif isinstance(v, Purchase):
            _, line = order_line(c, u, v.order, v.line)
            require(
                v.quantity > 0 and v.unit_price > 0, "Enter positive quantity and price"
            )
            require(
                any(r["kind"] == "Supplier" and r["name"] == v.supplier for r in rows),
                "Choose a registered supplier",
            )
            require(
                not any(
                    r["kind"] == v.kind
                    and r["reference"].casefold() == v.reference.casefold()
                    for r in rows
                ),
                "Duplicate purchase reference",
            )
            need = bom_need(c, v.order, v.line, v.item, v.unit)
            prior = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] == v.kind
                    and same_line(r, v)
                    and r["item"] == v.item
                    and r["unit"] == v.unit
                ),
                D(0),
            )
            require(
                prior + v.quantity <= need, "Purchases exceed BOM material requirement"
            )
            currency = (line["buyer"] | line["confirmed"]).get("currency")
            require(currency, "Confirm order currency")
            extra = {
                "currency": currency,
                "amount": merch.money(v.quantity * v.unit_price),
                "required": str(need),
            }
        elif isinstance(v, Receipt):
            purchase = by_id(rows, v.purchase, "Purchase order")
            require(
                v.quantity > 0 and str(v.received) <= today(),
                "Check receipt quantity and date",
            )
            received = [
                r for r in rows if r["kind"] == v.kind and r["purchase"] == v.purchase
            ]
            require(
                not any(
                    r["reference"].casefold() == v.reference.casefold()
                    for r in received
                ),
                "Duplicate delivery note",
            )
            require(
                sum((D(r["quantity"]) for r in received), D(0)) + v.quantity
                <= D(purchase["quantity"]),
                "Receipt exceeds PO quantity",
            )
        elif isinstance(v, Reserve):
            purchase = by_id(rows, v.purchase, "Purchase order")
            order_line(c, u, v.order, v.line)
            need = bom_need(c, v.order, v.line, purchase["item"], purchase["unit"])
            used = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] == "Stock reservation"
                    and same_line(r, v)
                    and stock_key(by_id(rows, r["purchase"], "Purchase order"))[1:]
                    == stock_key(purchase)[1:]
                ),
                D(0),
            )
            released = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] == "Release reservation"
                    and same_line(by_id(rows, r["reservation"], "Stock reservation"), v)
                    and stock_key(
                        by_id(
                            rows,
                            by_id(rows, r["reservation"], "Stock reservation")[
                                "purchase"
                            ],
                            "Purchase order",
                        )
                    )[1:]
                    == stock_key(purchase)[1:]
                ),
                D(0),
            )
            require(
                v.quantity > 0 and used - released + v.quantity <= need,
                "Reservation exceeds BOM requirement",
            )
            require(
                stock(rows)[stock_key(purchase)]["available"] >= v.quantity,
                "Insufficient available stock",
            )
        else:
            reservation = by_id(rows, v.reservation, "Stock reservation")
            used = sum(
                (
                    D(r["quantity"])
                    for r in rows
                    if r["kind"] in ("Material issue", "Release reservation")
                    and r["reservation"] == v.reservation
                ),
                D(0),
            )
            require(
                v.quantity > 0
                and used + v.quantity <= D(reservation["quantity"])
                and str(v.event_date) <= today(),
                "Check reservation balance and event date",
            )
    else:
        o, line = order_line(c, u, v.order, v.line)
        line_rows = [r for r in rows if same_line(r, v)]
        if isinstance(v, Milestone):
            require(v.start <= v.due, "Milestone finish precedes start")
            require(
                not any(
                    r["kind"] == v.kind and r["code"].casefold() == v.code.casefold()
                    for r in line_rows
                ),
                "Duplicate milestone code",
            )
            deps = [x.strip() for x in v.predecessors.split(",") if x.strip()]
            require(len(deps) == len(set(deps)), "Duplicate dependencies")
            previous = {r["code"]: r for r in line_rows if r["kind"] == "Milestone"}
            require(
                all(k in previous and previous[k]["due"] <= str(v.start) for k in deps),
                "Predecessors must exist and finish before the milestone starts",
            )
            length = (v.due - v.start).days + 1
            extra = {
                "dependencies": deps,
                "duration": length,
                "path_days": length
                + max((previous[k]["path_days"] for k in deps), default=0),
            }
        elif isinstance(v, MilestoneUpdate):
            m = by_id(line_rows, v.milestone, "Milestone")
            require(str(v.event_date) <= today(), "Update date cannot be in the future")
            previous = next(
                (
                    r
                    for r in reversed(line_rows)
                    if r["kind"] == v.kind and r["milestone"] == v.milestone
                ),
                None,
            )
            require(
                not previous
                or (
                    previous["status"] != "Complete"
                    and previous["event_date"] <= str(v.event_date)
                ),
                "Milestone already completed or update predates previous event",
            )
            if v.status == "Complete":
                deps = {
                    r["code"]: r["revision"]
                    for r in line_rows
                    if r["kind"] == "Milestone"
                }
                complete = {
                    r["milestone"]
                    for r in line_rows
                    if r["kind"] == "Milestone update" and r["status"] == "Complete"
                }
                require(
                    all(deps[k] in complete for k in m["dependencies"]),
                    "Complete dependencies first",
                )
        else:
            require(
                v.target > 0 and (not v.actual or str(v.event_date) <= today()),
                "Enter target; future actual is not allowed",
            )
            planned = [
                r for r in line_rows if r["kind"] == v.kind and r["stage"] == v.stage
            ]
            require(
                not any(r["event_date"] == str(v.event_date) for r in planned),
                "Daily record already exists",
            )
            require(
                sum(r["actual"] for r in planned) + v.actual
                <= line["confirmed"].get("qty", 0),
                "Actual exceeds confirmed order quantity",
            )
            key = (v.order, v.line, v.stage, str(v.event_date))
            recorded = production_actuals(c, [v.order]).get(key, 0)
            if v.actual:
                require(
                    v.actual >= recorded, "Daily total is below recorded production"
                )
                if v.actual > recorded:
                    require(
                        str(v.event_date) == today(),
                        "Record current-day actuals or add a target only",
                    )
                    require(
                        v.stage != "Shipped", "Record dispatch in Shipment Management"
                    )
                    db.change(
                        c,
                        v.order,
                        Action(
                            action="production",
                            version=o["version"],
                            line=v.line,
                            stage=v.stage,
                            count=line["counts"][v.stage] + v.actual - recorded,
                            date=v.event_date,
                            reason="Daily production actual",
                        ),
                        u,
                    )
                    recorded = v.actual
            extra = {"variance": recorded - v.target, "posted_to_order": bool(v.actual)}
        extra.update(order_ref=o["ref"], buyer=o["buyer"], factory=o["factory"])
    record = {
        **v.model_dump(mode="json"),
        **extra,
        "revision": version + 1,
        "by": u.actor,
        "at": now(),
    }
    c.execute(records.insert().values(revision=version + 1, body=record))
    return record


def allowed_rows(c, u, rows):
    visible_orders = {o["id"] for o in u.orders(c)}
    return [
        r
        for r in rows
        if (r["kind"] in PROC and u.full)
        or (r["kind"] in SCHED and r.get("order") in visible_orders)
    ]


def schedule_summary(rows):
    milestones = [r for r in rows if r["kind"] == "Milestone"]
    results = []
    for m in milestones:
        last = next(
            (
                x
                for x in reversed(rows)
                if x["kind"] == "Milestone update" and x["milestone"] == m["revision"]
            ),
            {},
        )
        group = [
            x for x in milestones if (x["order"], x["line"]) == (m["order"], m["line"])
        ]
        # Walk back longest predecessor paths from the terminal longest path.
        end = max(group, key=lambda x: x["path_days"])
        path = {end["code"]}
        while end["dependencies"]:
            end = max(
                (x for x in group if x["code"] in end["dependencies"]),
                key=lambda x: x["path_days"],
            )
            path.add(end["code"])
        results.append(
            {
                **m,
                "status": last.get("status", "Planned"),
                "actual_date": last.get("event_date")
                if last.get("status") == "Complete"
                else None,
                "critical": m["code"] in path,
                "overdue": last.get("status") != "Complete" and m["due"] < today(),
            }
        )
    return results


def milestone_calendar(orders, rows):
    lines = {(o["id"], i): line for o in orders for i, line in enumerate(o["lines"])}
    return [
        {
            "oid": m["order"],
            "line": m["line"],
            "stage": m["title"],
            "advanced": m["revision"],
            "status": m["status"],
            "done": m["status"] == "Complete",
            "due": m["due"],
            "owner": m["owner"],
            "target": line["target"],
            "latePlan": m["due"] > line["target"],
            "confirmed": bool(line["confirmed"].get("delivery")),
            "manual": True,
        }
        for m in schedule_summary(
            [
                r
                for r in rows
                if (r.get("order"), r.get("line")) in lines
                and r["kind"] in ("Milestone", "Milestone update")
            ]
        )
        if (line := lines.get((m["order"], m["line"])))
    ]


def read(c, u):
    u.allow(not u.masked)
    rows = all_rows(c)
    visible = allowed_rows(c, u, rows)
    daily = [r for r in visible if r["kind"] == "Daily production"]
    actuals = production_actuals(c, {r["order"] for r in daily}) if daily else {}
    for row in daily:
        row["reported_actual"] = row["actual"]
        row["actual"] = actuals.get(
            (row["order"], row["line"], row["stage"], row["event_date"]), 0
        )
        row["variance"] = row["actual"] - row["target"]
    return {
        "version": rows[-1]["revision"] if rows else 0,
        "forms": forms,
        "rows": visible,
        "stock": [
            {k: str(v) if isinstance(v, D) else v for k, v in x.items()}
            for x in stock(rows).values()
        ]
        if u.full
        else [],
        "schedule": schedule_summary(visible),
    }


def bi(c, u):
    u.allow(not u.masked)
    entries = []
    scores = {}
    currencies = {}
    buyers = {}
    owners = {}
    for o in u.orders(c):
        for i, l in enumerate(o["lines"]):
            vals = l["buyer"] | l["confirmed"]
            qty = vals.get("qty") or 0
            due = l["target"]
            shipped = l["counts"]["Shipped"]
            rows = merch.history(c, f"O{o['id']}-{i}")
            inspections = [
                r for r in rows if r["kind"] == "Inspection" and r["stage"] == "Final"
            ]
            dispatches = [r for r in rows if r["kind"] == "Dispatch"]
            last_departure = max((r["departed"] for r in dispatches), default="")
            ontime = (
                bool(
                    due and last_departure and shipped >= qty and last_departure <= due
                )
                if dispatches and shipped >= qty
                else None
            )
            f = merch.finance_summary(rows, vals.get("currency"))
            finance = merch.finance_summaries(rows, vals.get("currency"))
            item = {
                "order": o["id"],
                "line": i,
                "reference": o["ref"],
                "buyer": o["buyer"],
                "owner": o["owner"],
                "factory": o["factory"],
                "style": l["style"],
                "qty": qty,
                "shipped": shipped,
                "due": due,
                "risk": bool(due and shipped < qty and due <= today(7)),
                "final_qc": "Hold"
                if l.get("qc_hold")
                else inspections[-1]["result"]
                if inspections
                else "Not recorded",
                "on_time": ontime,
                "finance": f,
                "finance_by_currency": finance,
                "production_hold": l["productionHold"],
                "shipment_hold": l["shipmentHold"],
            }
            entries.append(item)
            sc = scores.setdefault(
                o["factory"],
                {
                    "factory": o["factory"],
                    "lines": 0,
                    "due_risk": 0,
                    "qc_pass": 0,
                    "qc_count": 0,
                    "on_time": 0,
                    "dated_shipments": 0,
                },
            )
            sc["lines"] += 1
            sc["due_risk"] += int(item["risk"])
            sc["qc_count"] += int(bool(inspections))
            sc["qc_pass"] += int(item["final_qc"] == "Pass")
            if ontime is not None:
                sc["dated_shipments"] += 1
                sc["on_time"] += int(ontime)
            owner = owners.setdefault(
                o["owner"],
                {
                    "owner": o["owner"],
                    "lines": 0,
                    "delivery_risk": 0,
                    "shipped_lines": 0,
                },
            )
            owner["lines"] += 1
            owner["delivery_risk"] += int(item["risk"])
            owner["shipped_lines"] += int(qty > 0 and shipped >= qty)
            for f in finance.values():
                buyer = buyers.setdefault(
                    (o["buyer"], f["currency"]),
                    {
                        "buyer": o["buyer"],
                        "currency": f["currency"],
                        "lines": 0,
                        "delivery_risk": 0,
                        "sales": D(0),
                        "commission": D(0),
                        "receivable": D(0),
                        "invoiced_contribution": D(0),
                    },
                )
                buyer["lines"] += 1
                buyer["delivery_risk"] += int(item["risk"])
                for k in ("sales", "commission", "receivable", "invoiced_contribution"):
                    buyer[k] += D(f[k])
                a = currencies.setdefault(
                    f["currency"],
                    {
                        k: D(0)
                        for k in (
                            "sales",
                            "commission",
                            "expenses",
                            "receivable",
                            "payable",
                            "invoiced_contribution",
                        )
                    },
                )
                for k in a:
                    a[k] += D(f[k])
    return {
        "lines": entries,
        "factories": [
            {
                **r,
                "qc_pass_pct": round(100 * r["qc_pass"] / r["qc_count"], 1)
                if r["qc_count"]
                else None,
                "on_time_pct": round(100 * r["on_time"] / r["dated_shipments"], 1)
                if r["dated_shipments"]
                else None,
            }
            for r in scores.values()
        ],
        "buyers": [
            {k: merch.money(v) if isinstance(v, D) else v for k, v in a.items()}
            for a in buyers.values()
        ],
        "owners": list(owners.values()),
        "totals": {
            k: {x: merch.money(v) for x, v in a.items()} for k, a in currencies.items()
        },
        "schedule": schedule_summary(allowed_rows(c, u, all_rows(c))),
    }


def copilot(c, u, body):
    q = body.question.casefold()
    if any(
        x in q
        for x in (
            "delete ",
            "update database",
            "drop table",
            "create order",
            "send email",
            "মুছে ফেল",
        )
    ):
        return {
            "intent": "unsupported",
            "mode": "Read-only policy",
            "summary": "This Copilot reads evidence only; it cannot change records, send messages or execute arbitrary SQL.",
            "rows": [],
            "totals": {},
        }
    if any(
        x in q
        for x in (
            "profit",
            "finance",
            "payment",
            "receivable",
            "invoice",
            "লাভ",
            "বকেয়া",
            "টাকা",
            "পেমেন্ট",
        )
    ):
        intent = "finance"
    elif any(
        x in q for x in ("quality", "qc", "defect", "inspection", "কোয়ালিটি", "ত্রুটি")
    ):
        intent = "quality"
    elif any(x in q for x in ("factory", "supplier", "ফ্যাক্টরি", "কারখানা")):
        intent = "factory"
    elif any(
        x in q
        for x in ("delay", "risk", "late", "overdue", "deadline", "দেরি", "ঝুঁকি", "সময়")
    ):
        intent = "risk"
    elif any(x in q for x in ("ship", "delivery", "order", "অর্ডার", "শিপমেন্ট")):
        intent = "orders"
    else:
        intent = "unsupported"
    mode = "Local intent matching"
    if body.ai:
        require(gateway.config()["documents"], "Enable manual cloud processing first")
        output, provider = gateway.route(body.question, "copilot")
        if output and output.get("intent") in (
            "finance",
            "quality",
            "factory",
            "risk",
            "orders",
            "unsupported",
        ):
            intent = output["intent"]
            mode = provider + " / question classification only"
    facts = bi(c, u)
    if intent == "finance":
        rows = [
            {**{k: r[k] for k in ("order", "line", "reference", "buyer")}, "finance": f}
            for r in facts["lines"]
            for f in r["finance_by_currency"].values()
            if any(
                D(f[k])
                for k in ("receivable", "payable", "sales", "commission", "expenses")
            )
        ]
        summary = "Recorded invoices and settlements, separated by currency; no financial data is sent to a model."
    elif intent == "factory":
        rows = facts["factories"]
        summary = "Factory scorecard from visible orders and recorded final inspections/dated dispatches."
    elif intent == "quality":
        rows = [
            {
                k: r[k]
                for k in ("order", "line", "reference", "style", "factory", "final_qc")
            }
            for r in facts["lines"]
        ]
        summary = "Latest final inspection per line; unrecorded evidence is explicitly marked."
    elif intent == "risk":
        rows = [
            {
                k: r[k]
                for k in (
                    "order",
                    "line",
                    "reference",
                    "style",
                    "due",
                    "qty",
                    "shipped",
                    "risk",
                )
            }
            for r in facts["lines"]
            if r["risk"]
        ]
        summary = "Unshipped lines due within seven days or overdue; rule-based signal, not an ML forecast."
    elif intent == "orders":
        rows = [
            {
                k: r[k]
                for k in (
                    "order",
                    "line",
                    "reference",
                    "buyer",
                    "style",
                    "qty",
                    "shipped",
                    "due",
                )
            }
            for r in facts["lines"]
        ]
        summary = "Visible order-line status from the ERP."
    else:
        rows = []
        summary = "Ask about orders, delivery risk, QC, finance or factory performance. No arbitrary SQL or unsupported answer."
    return {
        "intent": intent,
        "mode": mode,
        "summary": summary,
        "rows": rows,
        "totals": facts["totals"] if intent == "finance" else {},
    }

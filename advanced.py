"""Operational registers and authorized, evidence-grounded analytics."""

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, Table, select

import finance_ops
import gateway
import ledger
import merch
import operations
import reports
import store as db
from domain import Action, Model, Short, now, require, today
from warehouse import DEFAULT_BIN, Warehouse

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


Bin = Annotated[
    str, Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,24}/[A-Z0-9][A-Z0-9_-]{0,24}$")
]


class Location(Model):
    kind: Literal["Warehouse bin"]
    location: Bin
    name: Short


class Receipt(Model):
    kind: Literal["Goods receipt"]
    purchase: Positive
    reference: Short
    quantity: Amount
    received: date
    lot: Short | None = None
    bin: Bin = DEFAULT_BIN
    expiry: date | None = None


class Transfer(Model):
    kind: Literal["Bin transfer"]
    receipt: Positive
    from_bin: Bin
    to_bin: Bin
    quantity: Amount
    reference: Short


class Adjustment(Model):
    kind: Literal["Stock adjustment"]
    receipt: Positive
    bin: Bin
    direction: Literal["Increase", "Decrease"]
    quantity: Amount
    reference: Short
    reason: Short


class MaterialReturn(Model):
    kind: Literal["Material return"]
    issue: Positive
    receipt: Positive
    bin: Bin
    quantity: Amount
    reference: Short
    reason: Short


class SupplierBill(Model):
    kind: Literal["Supplier bill"]
    receipt: Positive
    reference: Short
    quantity: Amount
    event_date: date
    due: date
    tax_code: Short | None = None


class SupplierCredit(Model):
    kind: Literal["Supplier credit note"]
    bill: Positive
    reference: Short
    amount: Amount
    event_date: date
    reason: Short


class SupplierPayment(Model):
    kind: Literal["Supplier payment"]
    bill: Positive
    reference: Short
    amount: Amount
    event_date: date
    method: Literal["Bank transfer", "Cash"]


class Reserve(OrderScope):
    kind: Literal["Stock reservation"]
    purchase: Positive
    quantity: Amount
    receipt: Positive | None = None
    bin: Bin | None = None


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
        | Location
        | Transfer
        | Adjustment
        | MaterialReturn
        | SupplierBill
        | SupplierCredit
        | SupplierPayment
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
    Location,
    Transfer,
    Adjustment,
    MaterialReturn,
    SupplierBill,
    SupplierCredit,
    SupplierPayment,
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
    "Warehouse bin",
    "Bin transfer",
    "Stock adjustment",
    "Material return",
    "Supplier bill",
    "Supplier credit note",
    "Supplier payment",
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


def stock(rows, warehouse=None):
    warehouse = warehouse if warehouse is not None else Warehouse(rows)
    result = {}
    purchases = {}
    for row in rows:
        kind = row["kind"]
        if kind == "Purchase order":
            key = stock_key(row)
            purchases[row["revision"]] = key
            item = result.setdefault(
                key,
                {
                    "supplier": key[0],
                    "item": key[1],
                    "unit": key[2],
                    **dict.fromkeys(
                        (
                            "ordered",
                            "received",
                            "issued",
                            "reserved",
                            "on_hand",
                            "available",
                            "expired",
                        ),
                        D(0),
                    ),
                },
            )
            item["ordered"] += D(row["quantity"])
        elif kind == "Goods receipt":
            result[purchases[row["purchase"]]]["received"] += D(row["quantity"])
        elif kind == "Material issue":
            for allocation in warehouse.issued[row["revision"]]:
                item = result[stock_key(warehouse.lots[allocation["receipt"]])]
                item["issued"] += D(allocation["quantity"])
        elif kind == "Material return":
            result[stock_key(warehouse.lots[row["receipt"]])]["issued"] -= D(
                row["quantity"]
            )
    for lot in warehouse.balances():
        item = result[stock_key(lot)]
        for key in ("on_hand", "available", "reserved"):
            item[key] += D(lot[key])
        if lot["expired"]:
            item["expired"] += D(lot["on_hand"])
    for item in result.values():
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


def material_commitment(rows, order, line, purchase):
    indexed = {r["revision"]: r for r in rows}
    committed = D(0)
    for row in rows:
        if row["kind"] == "Stock reservation":
            reservation, sign = row, 1
        elif row["kind"] == "Release reservation":
            reservation, sign = indexed[row["reservation"]], -1
        elif row["kind"] == "Material return":
            reservation, sign = indexed[indexed[row["issue"]]["reservation"]], -1
        else:
            continue
        source = indexed[reservation["purchase"]]
        if (
            reservation["order"] == order
            and reservation["line"] == line
            and source["item"] == purchase["item"]
            and source["unit"] == purchase["unit"]
        ):
            committed += sign * D(row["quantity"])
    return committed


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


def warehouse_action(c, user, v, rows, warehouse):
    if isinstance(v, Transfer):
        require(
            v.receipt in warehouse.lots
            and v.to_bin in warehouse.bins
            and v.to_bin != v.from_bin,
            "Choose a lot and two different registered bins",
        )
        require(
            v.quantity > 0 and v.quantity <= warehouse.free((v.receipt, v.from_bin)),
            "Only unreserved stock can be transferred",
        )
    else:
        user.allow(user == "reviewer")
    if isinstance(v, Adjustment):
        require(
            v.receipt in warehouse.lots and v.bin in warehouse.bins and v.quantity > 0,
            "Choose a lot, bin and positive adjustment quantity",
        )
        delta = v.quantity if v.direction == "Increase" else -v.quantity
        require(
            delta >= 0 or -delta <= warehouse.free((v.receipt, v.bin)),
            "Adjustment would consume reserved stock",
        )
        extra = {"delta": str(delta)}
    elif isinstance(v, MaterialReturn):
        by_id(rows, v.issue, "Material issue")
        original = sum(
            (
                D(a["quantity"])
                for a in warehouse.issued[v.issue]
                if a["receipt"] == v.receipt
            ),
            D(0),
        )
        returned = sum(
            (
                D(r["quantity"])
                for r in rows
                if r["kind"] == v.kind
                and r["issue"] == v.issue
                and r["receipt"] == v.receipt
            ),
            D(0),
        )
        require(
            v.quantity > 0
            and returned + v.quantity <= original
            and v.bin in warehouse.bins,
            "Return quantity exceeds this issued lot, or bin is invalid",
        )
        issue = by_id(rows, v.issue, "Material issue")
        reservation = by_id(rows, issue["reservation"], "Stock reservation")
        lot = warehouse.lots[v.receipt]
        remaining = ledger.wip_balance(
            ledger.entries(c, rows, warehouse),
            reservation["order"],
            reservation["line"],
            today(),
        )
        require(
            v.quantity * D(lot["unit_price"]) <= remaining[lot["currency"]],
            "Return exceeds remaining WIP. Review posted shipment costs.",
        )
        extra = {}
    elif isinstance(v, SupplierBill):
        receipt = by_id(rows, v.receipt, "Goods receipt")
        lot = warehouse.lots[v.receipt]
        billed = sum(
            (
                D(r["quantity"])
                for r in rows
                if r["kind"] == v.kind and r["receipt"] == v.receipt
            ),
            D(0),
        )
        require(
            v.quantity > 0 and billed + v.quantity <= D(receipt["quantity"]),
            "Bill quantity exceeds unbilled receipt",
        )
        require(
            receipt["received"] <= str(v.event_date) <= str(v.due),
            "Check bill date and due date",
        )
        extra = {
            "supplier": lot["supplier"],
            "currency": lot["currency"],
            "amount": str(v.quantity * D(lot["unit_price"])),
            **finance_ops.tax_fields(
                c,
                v.tax_code,
                v.quantity * D(lot["unit_price"]),
                lot["currency"],
                str(v.event_date),
                "input",
            ),
        }
    elif isinstance(v, (SupplierPayment, SupplierCredit)):
        bill = by_id(rows, v.bill, "Supplier bill")
        movements = [
            r
            for r in rows
            if r["kind"] in ("Supplier payment", "Supplier credit note")
            and r["bill"] == v.bill
        ]
        paid = sum((D(r.get("gross", r["amount"])) for r in movements), D(0))
        require(
            v.amount > 0 and str(v.event_date) >= bill["event_date"],
            "Enter a positive amount and a date on or after the bill",
        )
        extra = {"supplier": bill["supplier"], "currency": bill["currency"]}
        if isinstance(v, SupplierCredit):
            credits = [r for r in movements if r["kind"] == "Supplier credit note"]
            prior = sum((D(r["amount"]) for r in credits), D(0))
            require(
                prior + v.amount <= D(bill["amount"]),
                "Credit exceeds original net bill",
            )
            if bill.get("tax_code"):
                finance_ops.tax_open(
                    ledger.manual_rows(c), bill["currency"], str(v.event_date)
                )
                tax = (
                    D(bill["tax"]) * (prior + v.amount) / D(bill["amount"])
                ).quantize(
                    D(1).scaleb(-bill["tax_decimals"]), rounding="ROUND_HALF_UP"
                ) - sum((D(r["tax"]) for r in credits), D(0))
                extra.update(
                    tax_code=bill["tax_code"],
                    tax_direction="input",
                    tax=str(tax),
                    gross=str(v.amount + tax),
                )
        require(
            paid + D(extra.get("gross", v.amount))
            <= D(bill.get("gross", bill["amount"])),
            "Payment or credit exceeds outstanding supplier balance",
        )
    else:
        extra = {}
    require(
        not any(
            r["kind"] == v.kind
            and r.get("supplier") == extra.get("supplier")
            and r.get("reference", "").casefold() == v.reference.casefold()
            for r in rows
        ),
        "Reference already exists",
    )
    return {
        "event_date": today()
        if isinstance(v, (Transfer, Adjustment, MaterialReturn))
        else str(v.event_date),
        **extra,
    }


def supplier_balances(rows):
    paid = defaultdict(D)
    credited = defaultdict(D)
    for row in rows:
        if row["kind"] == "Supplier payment":
            paid[row["bill"]] += D(row["amount"])
        elif row["kind"] == "Supplier credit note":
            credited[row["bill"]] += D(row.get("gross", row["amount"]))
    return [
        {
            "bill": r["revision"],
            "receipt": r["receipt"],
            "supplier": r["supplier"],
            "reference": r["reference"],
            "currency": r["currency"],
            "due": r["due"],
            "amount": r.get("gross", r["amount"]),
            "paid": str(paid[r["revision"]]),
            "credited": str(credited[r["revision"]]),
            "balance": str(
                D(r.get("gross", r["amount"]))
                - paid[r["revision"]]
                - credited[r["revision"]]
            ),
        }
        for r in rows
        if r["kind"] == "Supplier bill"
    ]


def save(c, u, body):
    u.edit()
    v = body.data
    posted = (
        isinstance(
            v,
            (
                Receipt,
                Adjustment,
                MaterialReturn,
                SupplierBill,
                SupplierCredit,
                SupplierPayment,
            ),
        )
        or v.kind == "Material issue"
    )
    if posted:
        _, closed = ledger.lock(c)
        ledger.check_day(
            v.received
            if isinstance(v, Receipt)
            else today()
            if isinstance(v, (Adjustment, MaterialReturn))
            else v.event_date,
            closed,
        )
    rows = all_rows(c)
    version = rows[-1]["revision"] if rows else 0
    if body.version != version:
        raise RuntimeError("Workspace changed. Refresh and retry.")
    extra = {}
    if v.kind in PROC:
        u.allow(u.full)
        warehouse = Warehouse(rows) if not isinstance(v, (Supplier, Purchase)) else None
        if isinstance(v, Location):
            require(v.location not in warehouse.bins, "Bin already registered")
        elif isinstance(
            v,
            (
                Transfer,
                Adjustment,
                MaterialReturn,
                SupplierBill,
                SupplierCredit,
                SupplierPayment,
            ),
        ):
            extra = warehouse_action(c, u, v, rows, warehouse)
        elif isinstance(v, Supplier):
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
            require(v.bin in warehouse.bins, "Choose a registered bin")
            require(
                v.expiry is None or v.expiry >= v.received,
                "Expiry cannot precede receipt",
            )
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
            committed = material_commitment(rows, v.order, v.line, purchase)
            require(
                v.quantity > 0 and committed + v.quantity <= need,
                "Reservation exceeds BOM requirement",
            )
            extra = {
                "allocations": warehouse.allocate(
                    purchase, v.quantity, v.receipt, v.bin
                )
            }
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
            if v.kind == "Material issue":
                require(
                    str(v.event_date) == today(),
                    "Record warehouse issues on the current posting date",
                )
                purchase = by_id(rows, reservation["purchase"], "Purchase order")
                target_order, target_line = reservation["order"], reservation["line"]
                _, orderline = order_line(c, u, target_order, target_line)
                require(
                    orderline["counts"]["Shipped"]
                    < orderline["confirmed"].get("qty", 0),
                    "Cannot issue material to a fully shipped or unapproved order line",
                )
                need = bom_need(
                    c, target_order, target_line, purchase["item"], purchase["unit"]
                )
                require(
                    material_commitment(rows, target_order, target_line, purchase)
                    <= need,
                    "Release excess reservations before issuing against the revised BOM",
                )
            extra = {
                "allocations": warehouse.consume(
                    v.reservation, v.quantity, issue=v.kind == "Material issue"
                )
            }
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


def change_impact(c, u, order, line, quantity=None):
    require(0 <= line < len(order["lines"]), "Unknown line")
    l = order["lines"][line]
    original = l["docs"][0]["values"]
    base = original | l["confirmed"]
    if l["confirmed"].get("delivery"):
        base["before"] = l["confirmed"].get("before", False)
    proposed = dict(l["proposed"])
    if quantity is not None:
        require(1 <= quantity <= 10000000, "Quantity must be between 1 and 10,000,000")
        proposed["qty"] = quantity
    qty = proposed["qty"]
    delta = qty - base["qty"]
    target = date.fromisoformat(proposed["delivery"])
    if proposed.get("before") and target > date.min:
        target -= timedelta(days=1)
    oid = order["id"]
    rows = merch.history(c, f"O{oid}-{line}")
    bom = merch.current_bom(rows, base["qty"], base["currency"])
    cost = merch.find_kind(rows, "Costing")
    register = all_rows(c)
    purchases = {
        r["revision"]: r
        for r in register
        if u.full
        and r["kind"] == "Purchase order"
        and r["order"] == oid
        and r["line"] == line
    }
    received = defaultdict(D)
    for r in register:
        if r["kind"] == "Goods receipt" and r["purchase"] in purchases:
            received[r["purchase"]] += D(r["quantity"])
    risks = [
        f"{x['title']}. {x['detail']}"
        for x in l["issues"]
        if x["category"] == "Conflict"
    ]
    if qty < l["counts"]["Cutting"]:
        risks.append("Quantity falls below pieces already cut.")
    if sum(proposed.get("sizes", {}).values()) != qty:
        risks.append("Request a size breakdown matching the new quantity.")
    if proposed["currency"] != base["currency"]:
        risks.append(
            "Currency changed. Reprice the BOM and costing before comparing values."
        )
    if not bom:
        risks.append(
            "No current BOM for this baseline. Material estimates are unavailable."
        )
    if not cost or not bom or cost["bom"] != bom["revision"]:
        cost = None
        risks.append("Save costing for the current BOM to estimate total cost.")
    if delta or any(
        proposed.get(k) != base.get(k) for k in ("gsm", "sizes", "color", "currency")
    ):
        risks.append(
            "Review the tech pack, reservations, supplier commitments and costing before release."
        )
    gross = defaultdict(D)
    for r in bom["requirements"] if bom else ():
        gross[r["item"], r["unit"]] += D(r["gross"])
    materials = []
    for (item, unit), per_piece in gross.items():
        need = per_piece * qty
        row = dict(
            item=item, unit=unit, required=str(need), delta=str(per_piece * delta)
        )
        if u.full:
            ordered = sum(
                (
                    D(p["quantity"])
                    for p in purchases.values()
                    if (p["item"], p["unit"]) == (item, unit)
                ),
                D(0),
            )
            committed = material_commitment(register, oid, line, row)
            row.update(
                ordered=str(ordered), committed=str(committed), gap=str(need - ordered)
            )
        materials.append(row)
    if any(
        p["due"] > target.isoformat() and received[k] < D(p["quantity"])
        for k, p in purchases.items()
    ):
        risks.append(
            "An outstanding material purchase is due after the proposed delivery."
        )
    plan = operations.calendar([order]) + milestone_calendar([order], register)
    for step in plan:
        if (
            step["line"] == line
            and not step["done"]
            and step["manual"]
            and step["due"] > target.isoformat()
        ):
            risks.append(f"{step['stage']} is scheduled after the proposed delivery.")
    days = (target - date.fromisoformat(today())).days + 1
    left = max(0, qty - l["counts"]["Packing"])
    if days <= 0 and left:
        risks.append("The proposed delivery has passed with packing outstanding.")
    if any(
        r["kind"] in ("Booking", "Dispatch", "Financial invoice", "Proforma invoice")
        for r in rows
    ):
        risks.append(
            "Check existing shipment and commercial records. Signed documents stay unchanged."
        )
    return dict(
        version=order["version"],
        baseline=base,
        proposed=proposed,
        quantityDelta=delta,
        target=target.isoformat(),
        daysDelta=(target - date.fromisoformat(l["target"])).days,
        remaining=left,
        daily=(left + days - 1) // days if days > 0 else None,
        valueDelta=str(D(proposed["price"]) * qty - D(base["price"]) * base["qty"])
        if base["currency"] == proposed["currency"]
        else None,
        costDelta=merch.money(D(cost["unit_cost"]) * delta) if cost else None,
        materialDelta=merch.money(D(bom["materials_cost"]) * delta)
        if bom and all(D(m["rate"]) > 0 for m in bom["materials"])
        else None,
        materials=materials,
        risks=risks,
        revisions=[
            {k: r[k] for k in ("version", "actor", "at", "reason", "before", "after")}
            for r in db.history(c, oid)
            if r["action"] == "approve" and r["line"] == line
        ],
    )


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
    warehouse = Warehouse(rows) if u.full else None
    if warehouse:
        for r in visible:
            if r["kind"] == "Material issue":
                r["allocations"] = warehouse.issued[r["revision"]]
    return {
        "version": rows[-1]["revision"] if rows else 0,
        "forms": forms,
        "bins": sorted(warehouse.bins) if warehouse else [],
        "lots": warehouse.balances() if warehouse else [],
        "receipts": list(warehouse.lots.values()) if warehouse else [],
        "supplier_balances": supplier_balances(rows) if warehouse else [],
        "rows": visible,
        "stock": [
            {k: str(v) if isinstance(v, D) else v for k, v in x.items()}
            for x in stock(rows, warehouse).values()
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
    procurement = all_rows(c) if u.full else []
    warehouse = Warehouse(procurement) if u.full else None
    books = (
        ledger.report(c, procurement, warehouse, today(), detail=False)
        if warehouse
        else None
    )
    if books:
        for item in books["summary"]:
            value = sum(
                (
                    D(r["value"])
                    for r in warehouse.balances()
                    if r["currency"] == item["currency"]
                ),
                D(0),
            )
            item["warehouse_value"] = str(value)
            item["inventory_difference"] = str(D(item["inventory"]) - value)
    financial_rows = ledger.manual_rows(c) if books else []
    matched = {r["transaction"] for r in financial_rows if r["kind"] == "Bank match"}
    return {
        "finance_activity": {
            "unmatched_bank": sum(
                r["kind"] == "Bank transaction" and r["id"] not in matched
                for r in financial_rows
            ),
            "filed_tax_periods": sum(r["kind"] == "Tax filing" for r in financial_rows),
        }
        if books
        else None,
        "accounting": books["summary"] if books else [],
        "fx_summary": finance_ops.fx_conversion(
            ledger.entries(c, procurement, warehouse),
            financial_rows,
            "BDT",
            today(),
        )
        if books
        else None,
        "warehouse": warehouse.balances() if warehouse else [],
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
    u.allow(not u.masked and (not body.ai or u.full))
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
    elif re.search(
        r"\b(?:delay\w*|risks?|late|overdue|deadlines?)\b|দেরি|ঝুঁকি|বিলম্ব", q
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
        if output:
            if intent == "risk" and output["intent"] in ("orders", "unsupported"):
                mode = "Local delivery risk matching"
            else:
                intent = output["intent"]
                mode = provider + " / question classification only"
        else:
            mode = provider + " / local intent matching"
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

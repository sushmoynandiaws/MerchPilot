"""Operational registers and authorized, evidence-grounded analytics."""

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP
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
from domain import Action, Model, Short, factory_for, now, require, today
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


RollCode = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,36}$")]
FabricMeasure = Annotated[D, Field(gt=0, le=100000, decimal_places=3)]
FABRIC_UNITS = {"kg", "g", "m", "yd", "roll"}


class Purchase(OrderScope):
    kind: Literal["Purchase order"]
    reference: Short
    supplier: Short
    item: Short
    unit: Literal["kg", "g", "m", "yd", "pcs", "set", "dozen", "roll"]
    quantity: Amount
    unit_price: Amount
    due: date
    track_rolls: bool = False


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
    rejected_quantity: Amount | None = None
    lot: Short | None = None
    bin: Bin = DEFAULT_BIN
    expiry: date | None = None
    roll_id: RollCode | None = None
    barcode: RollCode | None = None
    shade_lot: RollCode | None = None
    length_m: FabricMeasure | None = None
    width_cm: FabricMeasure | None = None


class FabricQC(Model):
    kind: Literal["Fabric roll QC"]
    receipt: Positive
    event_date: date
    inspected_m: FabricMeasure
    yards_1_point: merch.Count = 0
    yards_2_points: merch.Count = 0
    yards_3_points: merch.Count = 0
    yards_4_points: merch.Count = 0
    max_points_per_100_sq_yd: Annotated[D, Field(ge=0, le=1000, decimal_places=2)]
    manual_hold: bool = False
    notes: Short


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
    shade_lot: RollCode | None = None
    roll_barcode: RollCode | None = None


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
        | FabricQC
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


CopilotIntent = Literal[
    "unsupported",
    "finance",
    "quality",
    "factory",
    "risk",
    "orders",
    "priority",
    "delivery_rank",
    "receivables",
    "impact",
    "forecast",
]
AnalyticsPeriod = Literal["7", "30", "90", "last-month"]


class Focus(Model):
    intent: CopilotIntent = "unsupported"
    ref: str = Field(default="", max_length=90)
    period: AnalyticsPeriod = "30"
    quantity: int | None = Field(default=None, gt=0, le=10000000)


class Query(Model):
    question: str = Field(min_length=1, max_length=400)
    ai: bool = False
    focus: Focus | None = None
    format: Literal["json", "pdf", "xlsx", "csv"] = "json"


forms = {}
for model in (
    Supplier,
    Purchase,
    Receipt,
    FabricQC,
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
    "Fabric roll QC",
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
                            "qc_unavailable",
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
        if lot["qc_status"] in ("Pending", "Hold"):
            item["qc_unavailable"] += D(lot["on_hand"])
    for item in result.values():
        item["incoming"] = item["ordered"] - item["received"]
    return result


def bom_need(c, order, line, item, unit, *, fabric=False):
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
    if fabric:
        require(
            unit in FABRIC_UNITS and all(
                r["category"] == "Fabric"
                for r in bom["materials"] if r["item"] == item and r["unit"] == unit
            ),
            "Roll tracking requires a fabric BOM item in kg, g, metres, yards or rolls",
        )
    return need


def material_commitments(rows, order, line, purchase):
    indexed = {r["revision"]: r for r in rows}
    committed = defaultdict(D)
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
            shade = reservation.get("shade_lot")
            committed[(source["supplier"], shade) if shade else None] += sign * D(row["quantity"])
    return committed


def roll_receipt(v, purchase, warehouse):
    fields = (v.roll_id, v.shade_lot, v.length_m, v.width_cm)
    if not (v.barcode or any(fields) or (purchase.get("track_rolls") and v.quantity > 0)):
        return {}
    require(
        all(fields) and v.quantity > 0 and purchase["unit"] in FABRIC_UNITS,
        "Enter a roll ID, shade lot, fabric length, width and positive received quantity",
    )
    barcode = v.barcode or v.roll_id
    codes = {v.roll_id.casefold(), barcode.casefold()}
    require(
        not any(
            codes.intersection({lot["roll_id"].casefold(), lot["barcode"].casefold()})
            for lot in warehouse.lots.values() if lot.get("roll_id")
        ),
        "Roll ID or barcode already exists",
    )
    if purchase["unit"] == "roll":
        require(v.quantity == 1, "Receive one roll per receipt line")
    if purchase["unit"] in ("m", "yd"):
        received_m = v.quantity * (D("0.9144") if purchase["unit"] == "yd" else 1)
        require(abs(received_m - v.length_m) <= D("0.01"), "Received length and measured roll length differ")
    return {"barcode": barcode, "shade_lot": v.shade_lot.upper()}


def inspect_roll(v, warehouse):
    lot = warehouse.lots.get(v.receipt)
    require(lot and lot.get("roll_id"), "Choose a registered fabric roll")
    previous = warehouse.roll_qc.get(v.receipt, {})
    require(
        lot["received"] <= str(v.event_date) <= today()
        and str(v.event_date) >= previous.get("event_date", lot["received"]),
        "Check inspection date against receipt and prior inspections",
    )
    length = D(lot["length_m"])
    require(v.inspected_m <= length, "Inspected length exceeds the measured roll length")
    grades = [v.yards_1_point, v.yards_2_points, v.yards_3_points, v.yards_4_points]
    require(
        sum(grades) <= (v.inspected_m / D("0.9144")).to_integral_value(rounding=ROUND_CEILING),
        "Each inspected linear yard can be counted once, at up to four points",
    )
    points = sum(grade * yards for grade, yards in enumerate(grades, 1))
    rate = D(points) * D("8361.2736") / (v.inspected_m * D(lot["width_cm"]))
    passed = not v.manual_hold and v.inspected_m == length and rate <= v.max_points_per_100_sq_yd
    return {
        "roll_id": lot["roll_id"], "shade_lot": lot["shade_lot"],
        "points": points,
        "points_per_100_sq_yd": str(rate.quantize(D("0.01"), rounding=ROUND_HALF_UP)),
        "result": "Pass" if passed else "Hold",
        "hold_reason": "" if passed else "Manual hold" if v.manual_hold else
            "Partial inspection" if v.inspected_m < length else "Four-point limit exceeded",
    }


def bom_stock(bom, rows, warehouse, order, line):
    lots = warehouse.balances() if warehouse else []
    availability = []
    matches = {}
    tracked = {
        (row["item"], row["unit"]) for row in rows
        if row["kind"] == "Purchase order" and row.get("track_rolls")
        and (row["order"], row["line"]) == (order, line)
    }
    for item in bom["requirements"]:
        key = item["item"], item["unit"]
        commitments = material_commitments(rows, order, line, item)
        shade = next((k for k, q in commitments.items() if k and q > 0), None)
        grouped = defaultdict(D)
        unavailable = D(0)
        for lot in lots:
            if (lot["item"], lot["unit"]) != key:
                continue
            group = lot["supplier"], lot.get("shade_lot")
            eligible = (not shade or shade == group) and (key not in tracked or bool(group[1]))
            if eligible:
                grouped[group] += D(lot["available"])
                if lot["qc_status"] in ("Hold", "Pending"):
                    unavailable += D(lot["on_hand"])
            matches[(lot["receipt"], lot["bin"])] = lot | {"allocatable": lot["available"] if eligible else "0"}
        roll_only = key in tracked or bool(shade) or any(group[1] for group in grouped)
        available = max(grouped.values(), default=D(0)) if roll_only else sum(grouped.values(), D(0))
        availability.append({
            "item": key[0], "unit": key[1], "required": item["required"],
            "available": str(available),
            "qc_unavailable": str(unavailable),
            "shade_lot": shade[1] if shade else None,
            "single_shade": roll_only,
        })
    return availability, list(matches.values())


def same_line(r, v):
    return r.get("order") == v.order and r.get("line") == v.line


def production_actuals(c, orders, since=None):
    result = {}
    query = select(db.events).where(
        db.events.c.oid.in_(orders), db.events.c.action == "production"
    )
    if since:
        query = query.where(db.events.c.at >= since)
    for event in c.execute(query):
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
        user.allow(user.permits("Finance"))
    if isinstance(v, Adjustment):
        require(
            v.receipt in warehouse.lots and v.bin in warehouse.bins and v.quantity > 0,
            "Choose a lot, bin and positive adjustment quantity",
        )
        delta = v.quantity if v.direction == "Increase" else -v.quantity
        require(
            delta < 0 or not warehouse.lots[v.receipt].get("roll_id"),
            "Receive extra fabric as a new roll so it can be inspected",
        )
        require(
            delta >= 0 or -delta <= warehouse.free((v.receipt, v.bin)),
            "Adjustment would consume reserved stock",
        )
        extra = {"delta": str(delta)}
    elif isinstance(v, MaterialReturn):
        from traceability import claims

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
            and returned + v.quantity + claims(c)[v.issue, v.receipt] <= original
            and v.bin in warehouse.bins,
            "Return exceeds unused issued material, includes fabric consumed by a cutting lay, or bin is invalid",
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
        require(v.receipt in warehouse.lots, "Supplier bills require accepted stock")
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
    v = body.data
    if isinstance(v, FabricQC):
        u.allow(u.permits("QA"))
    elif isinstance(v, (SupplierBill, SupplierCredit, SupplierPayment, Adjustment)):
        u.allow(u.permits("Finance"))
    else:
        u.edit()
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
    if v.kind in PROC:
        _, closed = ledger.lock(c)
    if posted:
        ledger.check_day(
            v.received
            if isinstance(v, Receipt)
            else today()
            if isinstance(v, (Adjustment, MaterialReturn))
            else v.event_date,
            closed,
        )
    if getattr(v, "order", None):
        db.read(c, v.order, lock=True)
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
            need = bom_need(c, v.order, v.line, v.item, v.unit, fabric=v.track_rolls)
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
            if v.track_rolls and v.unit == "roll":
                require(v.quantity == v.quantity.to_integral_value(), "Enter a whole number of rolls")
            currency = (line["buyer"] | line["confirmed"]).get("currency")
            require(currency, "Confirm order currency")
            extra = {
                "currency": currency,
                "amount": merch.money(v.quantity * v.unit_price),
                "required": str(need),
            }
        elif isinstance(v, FabricQC):
            extra = inspect_roll(v, warehouse)
        elif isinstance(v, Receipt):
            purchase = by_id(rows, v.purchase, "Purchase order")
            extra = roll_receipt(v, purchase, warehouse)
            if extra and not purchase.get("track_rolls"):
                bom_need(c, purchase["order"], purchase["line"], purchase["item"], purchase["unit"], fabric=True)
            require(v.bin in warehouse.bins, "Choose a registered bin")
            require(
                v.expiry is None or v.expiry >= v.received,
                "Expiry cannot precede receipt",
            )
            require(
                (v.quantity > 0 or (v.rejected_quantity or D(0)) > 0)
                and str(v.received) <= today(),
                "Check receipt quantity and date",
            )
            received = [
                r for r in rows if r["kind"] == v.kind and r["purchase"] == v.purchase
            ]
            require(
                not any(
                    r["reference"].casefold() == v.reference.casefold()
                    and not (v.roll_id and r.get("roll_id"))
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
            commitments = material_commitments(rows, v.order, v.line, purchase)
            require(
                v.quantity > 0 and sum(commitments.values()) + v.quantity <= need,
                "Reservation exceeds BOM requirement",
            )
            previous_shade = next((key for key, q in commitments.items() if key and q > 0), None)
            shade = v.shade_lot.upper() if v.shade_lot else None
            if previous_shade:
                require(
                    previous_shade[0] == purchase["supplier"] and (not shade or shade == previous_shade[1]),
                    "This factory allocation already has a different fabric shade lot committed",
                )
                shade = previous_shade[1]
            receipt = v.receipt
            if v.roll_barcode:
                by_barcode = next((lot["receipt"] for lot in warehouse.lots.values()
                                   if lot.get("barcode", "").casefold() == v.roll_barcode.casefold()), None)
                require(by_barcode and (receipt is None or receipt == by_barcode),
                        "Barcode does not match the selected receipt")
                receipt = by_barcode
            allocations = warehouse.allocate(purchase, v.quantity, receipt, v.bin, shade=shade)
            extra = {
                "receipt": receipt,
                "allocations": allocations,
                "shade_lot": warehouse.lots[allocations[0]["receipt"]].get("shade_lot"),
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
                    sum(material_commitments(rows, target_order, target_line, purchase).values()) <= need,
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
        extra.update(order_ref=o["ref"], buyer=o["buyer"], factory=factory_for(o, line))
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
    base = (
        original | {"qty": l["allocation"]["qty"], "sizes": l["allocation"]["sizes"]}
        if "allocation" in l else original
    ) | l["confirmed"]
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
            committed = sum(material_commitments(register, oid, line, row).values())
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
        "receipts": [
            lot | {"qc_status": warehouse.qc_status(lot["receipt"])}
            for lot in warehouse.lots.values()
        ] if warehouse else [],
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


def factory_capacity(c, u, profiles=None):
    u.allow(u.full)
    canonical = db.canonical_partners(db.partner_rows(c))

    def factory(name):
        return canonical.get(("Factory", name), {}).get("name", name)

    latest = {}
    for p in profiles if profiles is not None else merch.history(c, "Factories"):
        if p["kind"] == "Capacity":
            latest[factory(p["factory"]), p["start"], p["end"]] = p
    windows = [
        {
            **{k: p[k] for k in ("revision", "capacity", "booked", "expiry", "rating")},
            "factory": name,
            "start": start,
            "end": end,
            "load": 0,
            "lines": [],
            "overlap": any(
                other == name and (a, b) != (start, end) and a <= end and start <= b
                for other, a, b in latest
            ),
        }
        for (name, start, end), p in latest.items()
    ]
    uncovered = []
    stamp = today()
    for o in u.orders(c):
        for i, l in enumerate(o["lines"]):
            name = factory(factory_for(o, l))
            qty = l["confirmed"].get("qty")
            remaining = (qty or l["buyer"]["qty"]) - l["counts"]["Packing"]
            if remaining <= 0:
                continue
            planned = max(
                stamp,
                l.get("plan", {}).get("dates", {}).get("Inspection") or l["target"],
            )
            line = dict(
                order=o["id"],
                line=i,
                reference=o["ref"],
                factory=name,
                planned=planned,
                remaining=remaining,
                reason="No covering window" if qty else "Quantity awaiting approval",
            )
            matches = [
                w
                for w in windows
                if w["factory"] == name and w["start"] <= planned <= w["end"]
            ]
            if qty and len(matches) == 1:
                matches[0]["lines"].append(line)
                matches[0]["load"] += remaining
            else:
                if qty and len(matches) > 1:
                    line["reason"] = "Overlapping capacity windows"
                uncovered.append(line)
    for w in windows:
        w["available"] = w["capacity"] - w["booked"] - w["load"]
    return dict(
        windows=sorted(windows, key=lambda w: (w["end"], w["factory"], w["start"])),
        uncovered=uncovered,
        aliases={
            name: p["name"]
            for (kind, name), p in canonical.items()
            if kind == "Factory"
        },
    )


def supplier_performance(rows, period):
    start, end = (d.isoformat() for d in trend_window(period))
    purchases = {
        r["revision"]: r
        for r in rows
        if r["kind"] == "Purchase order" and start <= r["due"] <= end
    }
    receipts = defaultdict(list)
    for r in rows:
        if (
            r["kind"] == "Goods receipt"
            and r["purchase"] in purchases
            and r["received"] <= end
        ):
            receipts[r["purchase"]].append(r)
    scores = {}
    lines = []
    for key, p in purchases.items():
        qty = D(p["quantity"])
        delivered = sum((D(r["quantity"]) for r in receipts[key]), D(0))
        on_due = sum(
            (D(r["quantity"]) for r in receipts[key] if r["received"] <= p["due"]), D(0)
        )
        reject = sum((D(r.get("rejected_quantity") or 0) for r in receipts[key]), D(0))
        on_time = on_due >= qty
        state = (
            "On time in full"
            if on_time
            else "Late completion"
            if delivered >= qty
            else "Incomplete"
        )
        score = scores.setdefault(
            p["supplier"],
            dict(
                supplier=p["supplier"],
                due_lines=0,
                otif=0,
                late_completed=0,
                incomplete=0,
                receipts_with_quality=0,
                rejected_receipts=0,
                reported_receipts=0,
            ),
        )
        score["due_lines"] += 1
        score["otif"] += int(on_time)
        score["late_completed"] += int(state == "Late completion")
        score["incomplete"] += int(state == "Incomplete")
        score["reported_receipts"] += len(receipts[key])
        score["receipts_with_quality"] += sum(
            r.get("rejected_quantity") is not None for r in receipts[key]
        )
        score["rejected_receipts"] += sum(
            D(r.get("rejected_quantity") or 0) > 0 for r in receipts[key]
        )
        lines.append(
            dict(
                order=p["order"],
                line=p["line"],
                reference=p["reference"],
                supplier=p["supplier"],
                item=p["item"],
                unit=p["unit"],
                due=p["due"],
                ordered=str(qty),
                accepted_by_due=str(on_due),
                accepted=str(delivered),
                rejected=str(reject)
                if any(r.get("rejected_quantity") is not None for r in receipts[key])
                else None,
                unit_price=p["unit_price"],
                currency=p["currency"],
                status=state,
            )
        )
    for s in scores.values():
        s["otif_pct"] = round(s["otif"] * 100 / s["due_lines"], 1)
    return dict(
        start=start,
        end=end,
        scorecard=sorted(
            scores.values(), key=lambda s: (-s["otif_pct"], s["supplier"])
        ),
        evidence=sorted(
            lines, key=lambda row: (row["due"], row["supplier"], row["reference"])
        ),
    )


def delivery_predictions(c, orders, register=(), *, show_procurement=False):
    stamp = date.fromisoformat(today())
    start = stamp - timedelta(days=14)
    actuals = production_actuals(c, [o["id"] for o in orders], today(-15))
    milestones = defaultdict(list)
    for m in milestone_calendar(orders, register):
        if not m["done"]:
            milestones[m["oid"], m["line"]].append(m)
    procurement = defaultdict(list)
    if show_procurement:
        received = defaultdict(D)
        for r in register:
            if r["kind"] == "Goods receipt":
                received[r["purchase"]] += D(r["quantity"])
        for r in register:
            if r["kind"] == "Purchase order" and received[r["revision"]] < D(
                r["quantity"]
            ):
                procurement[r["order"], r["line"]].append(r["due"])
    result = []
    for o in orders:
        for i, l in enumerate(o["lines"]):
            oid = o["id"]
            qty = l["confirmed"].get("qty")
            shipped = l["counts"]["Shipped"]
            packed = l["counts"]["Packing"]
            due = l["target"]
            confirmed_due = bool(l["confirmed"].get("delivery"))
            rows = merch.history(c, f"O{oid}-{i}")
            active = {r["consignment"]: r for r in rows if r["kind"] == "Booking"}
            for r in rows:
                if r["kind"] in ("Cancel booking", "Dispatch"):
                    active.pop(r["consignment"], None)
            etds = [r["etd"] for r in active.values()]
            eta = {}
            for r in rows:
                if r["kind"] in ("Booking", "Tracking"):
                    eta[r["consignment"]] = r["eta"]
                elif r["kind"] in ("Delivery", "Cancel booking"):
                    eta.pop(r["consignment"], None)
            counts = [
                max(
                    0,
                    actuals.get(
                        (oid, i, "Packing", (start + timedelta(days=k)).isoformat()), 0
                    ),
                )
                for k in range(14)
            ]
            observed = sum(n > 0 for n in counts)
            rate = D(sum(counts)) / 14 if observed >= 3 else None
            packed_left = max(0, qty - packed) if qty is not None else None
            remaining = max(0, qty - shipped) if qty is not None else None
            booking_pieces = sum(r["quantity"] for r in active.values())
            blockers = []
            if remaining != 0:
                blockers = [
                    m["stage"]
                    for m in milestones[oid, i]
                    if m.get("status") == "Blocked"
                ]
                if l["shipmentHold"]:
                    blockers.insert(0, l["shipmentHold"])
                if not qty or not confirmed_due:
                    blockers.append("Quantity or shipment target awaits approval")
            notes = []
            future_milestones = [m["due"] for m in milestones[oid, i] if m["due"] > due]
            if future_milestones and remaining != 0:
                notes.append("Open T&A milestone extends beyond target")
            if packed_left and any(
                d > due or d < stamp.isoformat() for d in procurement[oid, i]
            ):
                notes.append("Open material purchase needs review")
            if remaining and etds and any(d < stamp.isoformat() for d in etds):
                notes.append("Booking ETD passed without recorded dispatch")
            expected = None
            finish = None
            if remaining == 0:
                status = "Shipped"
            elif blockers:
                status = "Blocked"
            elif packed_left and not rate:
                status = "Insufficient packing history"
            else:
                lead = (
                    int(
                        (D(packed_left or 0) / rate).to_integral_value(
                            rounding=ROUND_CEILING
                        )
                    )
                    if packed_left
                    else 0
                )
                try:
                    finish = (stamp + timedelta(days=lead)).isoformat()
                except OverflowError:
                    finish = None
                if finish is None:
                    status = "Insufficient packing pace"
                else:
                    expected = max(
                        [
                            finish,
                            *etds,
                            *future_milestones,
                            l.get("plan", {}).get("dates", {}).get("Shipment", due)
                            if l.get("plan", {}).get("dates")
                            else finish,
                        ]
                    )
                    status = (
                        "Likely late"
                        if expected > due
                        else "Watch"
                        if notes or booking_pieces < (remaining or 0)
                        else "On track"
                    )
            result.append(
                dict(
                    order=oid,
                    line=i,
                    reference=o["ref"],
                    style=l["style"],
                    color=l["color"],
                    factory=factory_for(o, l),
                    owner=o["owner"],
                    target=due,
                    confirmed_target=confirmed_due,
                    remaining=remaining,
                    packed_left=packed_left,
                    status=status,
                    packing_rate=merch.money(rate) if rate is not None else None,
                    packing_days_observed=observed,
                    projected_packed=finish,
                    projected_dispatch=expected,
                    booked_pieces=booking_pieces,
                    latest_consignment_eta=max(eta.values(), default=None),
                    notes=" · ".join(dict.fromkeys(blockers + notes)),
                )
            )
    return sorted(
        result,
        key=lambda r: (r["status"] == "Shipped", r["target"], r["order"], r["line"]),
    )


def bi(c, u, orders=None, *, accounting=True):
    u.allow(not u.masked)
    entries = []
    scores = {}
    currencies = {}
    buyers = {}
    owners = {}
    for o in u.orders(c) if orders is None else orders:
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
            last = max(
                dispatches, key=lambda r: (r["departed"], r["revision"]), default={}
            )
            last_departure = last.get("departed", "")
            target_at_dispatch = last.get("target_at_dispatch", due)
            completed_at_dispatch = last.get(
                "shipped_at_dispatch", shipped
            ) >= last.get("order_qty_at_dispatch", qty)
            ontime = (
                last_departure <= target_at_dispatch
                if last_departure and completed_at_dispatch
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
                "factory": factory_for(o, l),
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
                "departure": last_departure,
                "color": l["color"],
                "finance": f,
                "finance_by_currency": finance,
                "production_hold": l["productionHold"],
                "shipment_hold": l["shipmentHold"],
            }
            entries.append(item)
            sc = scores.setdefault(
                factory_for(o, l),
                {
                    "factory": factory_for(o, l),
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
    procurement = all_rows(c) if u.full and accounting else []
    warehouse = Warehouse(procurement) if u.full and accounting else None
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
        "schedule": schedule_summary(allowed_rows(c, u, all_rows(c)))
        if accounting
        else [],
    }


def trend_window(period):
    end = date.fromisoformat(today())
    if period == "last-month":
        end = end.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return end - timedelta(days=int(period) - 1), end


def analytics(c, u, period, factory="", buyer="", owner=""):
    orders = u.orders(c)
    options = {
        key: sorted({o[key] for o in orders}) for key in ("factory", "buyer", "owner")
    }
    filters = {"factory": factory, "buyer": buyer, "owner": owner}
    orders = [o for o in orders if all(not v or o[k] == v for k, v in filters.items())]
    facts = bi(c, u, orders, accounting=False)
    start, end = trend_window(period)
    days = {
        (start + timedelta(days=i)).isoformat(): {"packed": 0, "shipped": 0}
        for i in range((end - start).days + 1)
    }
    order_ids = [o["id"] for o in orders]
    for e in c.execute(
        select(db.events).where(
            db.events.c.oid.in_(order_ids), db.events.c.action == "production"
        )
    ):
        bucket = days.get(reports.local(e.at))
        if bucket:
            for stage, key in (("Packing", "packed"), ("Shipped", "shipped")):
                bucket[key] += e.after.get(stage, 0) - e.before.get(stage, 0)
    deliveries = delivery_rank(facts["lines"], start, end)
    receivables = receivable_rank(facts["lines"])
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "options": options,
        "filters": dict(period=period, **filters),
        "production": [{"date": day, **counts} for day, counts in days.items()],
        "deliveries": deliveries,
        "receivables": receivables,
        "risks": priority_lines(facts["lines"]),
    }


def priority_lines(lines):
    risk = [r for r in lines if r["risk"]]
    return sorted(
        risk,
        key=lambda r: (r["due"], -(r["qty"] - r["shipped"]), r["order"], r["line"]),
    )


def delivery_rank(lines, start, end):
    result = {}
    for row in lines:
        if (
            row["on_time"] is None
            or not start.isoformat() <= row["departure"] <= end.isoformat()
        ):
            continue
        entry = result.setdefault(
            row["factory"], {"factory": row["factory"], "completed": 0, "late": 0}
        )
        entry["completed"] += 1
        entry["late"] += int(not row["on_time"])
    return sorted(
        (
            {
                **r,
                "on_time_pct": round(
                    100 * (r["completed"] - r["late"]) / r["completed"], 1
                ),
            }
            for r in result.values()
        ),
        key=lambda r: (-r["late"], r["on_time_pct"], r["factory"]),
    )


def receivable_rank(lines):
    balances = defaultdict(lambda: [D(0), D(0)])
    for row in lines:
        for currency, finance in row["finance_by_currency"].items():
            totals = balances[currency, row["buyer"]]
            totals[0] += D(finance["receivable"])
            totals[1] += D(finance["overdue_receivable"])
    ordered = sorted(
        balances.items(), key=lambda item: (item[0][0], -item[1][0], item[0][1])
    )
    return [
        {
            "buyer": buyer,
            "currency": currency,
            "outstanding": merch.money(total),
            "overdue": merch.money(late),
        }
        for (currency, buyer), (total, late) in ordered
        if total > 0
    ]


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
    numeric = q.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    period = (
        "last-month"
        if re.search(r"last month|গত মাস", numeric)
        else next(
            (
                days
                for days in ("7", "30", "90")
                if re.search(rf"\b{days}\s*(?:days?|দিন)", numeric)
            ),
            "",
        )
    )
    if re.search(r"\b(quantity|pieces?|pcs)\b|পরিমাণ|পিস", numeric) and re.search(
        r"\b(if|increase|decrease|reduce|cost|impact|extra)\b|বাড়|বাড়|কমা|খরচ", numeric
    ):
        intent = "impact"
    elif ("factory" in numeric or "কারখানা" in numeric or "ফ্যাক্টরি" in numeric) and (
        period or re.search(r"most late|worst|দেরি|বিলম্ব", numeric)
    ):
        intent = "delivery_rank"
    elif re.search(r"\bunpaid\b|receivables?|outstanding|বকেয়া|বকেয়া|বাকি", numeric) and (
        "paid" not in numeric or "unpaid" in numeric
    ):
        intent = "receivables"
    elif re.search(r"\b(priority|priorities|urgent|top)\b|অগ্রাধিকার|জরুরি", numeric):
        intent = "priority"
    elif re.search(r"\b(?:forecast|predict|prediction)\b|পূর্বাভাস|কবে শিপ", numeric):
        intent = "forecast"
    mode = "Local intent matching"
    if body.ai:
        require(gateway.config()["documents"], "Enable manual cloud processing first")
        output, provider = gateway.route(body.question, "copilot")
        if output:
            if intent in (
                "impact",
                "delivery_rank",
                "receivables",
                "priority",
                "forecast",
            ) or (intent == "risk" and output["intent"] in ("orders", "unsupported")):
                mode = "Local intent matching"
            else:
                intent = output["intent"]
                mode = provider + " / question classification only"
        else:
            mode = provider + " / local intent matching"
    options = u.orders(c)
    ref = next(
        (
            o["ref"]
            for o in sorted(options, key=lambda o: -len(o["ref"]))
            if re.search(
                r"(?<![a-z0-9-])"
                + re.escape(o["ref"].casefold())
                + r"(?![a-z0-9]|-[a-z0-9])",
                numeric,
            )
        ),
        "",
    )
    po = re.search(r"\bpo[-#:\s]+([a-z0-9]+(?:-[a-z0-9]+)*)", numeric)
    if po and not ref and any(n.isdigit() for n in po[1]):
        ref = "PO-" + po[1]
    followup = bool(
        re.search(
            r"\b(what about|and|same|instead|that order|this order)\b|এটার|ওটার|এই অর্ডার|তাহলে|আর ",
            numeric,
        )
        or numeric.strip(" ?.").isdigit()
    )
    if not ref and body.focus and followup:
        ref = body.focus.ref
    if intent == "unsupported" and (followup or ref or period):
        intent = (
            body.focus.intent
            if body.focus and body.focus.intent != "unsupported"
            else "orders"
            if ref
            else "unsupported"
        )
    period = period or (body.focus.period if body.focus and followup else "30")
    start, end = trend_window(period)
    orders = [o for o in options if not ref or o["ref"].casefold() == ref.casefold()]
    facts = (
        bi(c, u, orders, accounting=False)
        if intent
        in (
            "priority",
            "delivery_rank",
            "receivables",
            "finance",
            "factory",
            "quality",
            "risk",
            "orders",
        )
        else {"totals": {}}
    )
    sources = []
    next_steps = []
    calculation = ""
    quantity = None
    if intent == "impact":
        numeric = numeric.replace(ref.casefold(), " ") if ref else numeric
        if po:
            numeric = numeric.replace(po[0], " ")
        delta = re.search(r"(\d[\d,]*)\s*(?:pcs|pieces?|পিস)", numeric)
        explicit = re.search(
            r"(?:quantity\s*(?:to|of|=)|\bto|পরিমাণ)\s*(\d[\d,]*)", numeric
        )
        amount = (
            explicit
            or delta
            or re.search(r"\b(\d[\d,]*)\s*(?:instead|হলে|\??$)", numeric)
        )
        rows = []
        if (
            ref
            and len(orders) == 1
            and (amount or (body.focus and body.focus.quantity))
        ):
            order = orders[0]
            for index, line in enumerate(order["lines"]):
                base = line["confirmed"].get("qty", line["docs"][0]["values"]["qty"])
                quantity = (
                    int(amount[1].replace(",", "")) if amount else body.focus.quantity
                )
                if delta and not explicit:
                    if re.search(r"decrease|reduce|less|কম", numeric):
                        quantity = base - quantity
                    elif re.search(r"increase|more|extra|বাড়|বাড়|\badd\b", numeric):
                        quantity = base + quantity
                require(
                    1 <= quantity <= 10000000,
                    "Scenario quantity must be between 1 and 10,000,000",
                )
                impact = change_impact(c, u, order, index, quantity)
                rows.append(
                    dict(
                        order=order["id"],
                        line=index,
                        reference=order["ref"],
                        style=line["style"],
                        baseline_quantity=base,
                        scenario_quantity=quantity,
                        change=impact["quantityDelta"],
                        currency=impact["baseline"]["currency"],
                        extra_material_cost=impact["materialDelta"],
                        extra_total_cost=impact["costDelta"],
                        order_value_change=impact["valueDelta"],
                    )
                )
                next_steps.extend(impact["risks"])
            calculation = "Cost change = quantity change × current unit cost. Material cost uses the current BOM including waste."
        summary = (
            "Quantity scenario at recorded rates."
            if rows
            else "This reference matches more than one visible order. Open the intended order's PO revisions to calculate the impact."
            if len(orders) > 1 and ref
            else "Enter a visible PO reference and a scenario, for example ‘Increase PO-7801 by 200 pieces’."
        )
        if len(rows) == 1:
            row = rows[0]
            summary = f"Quantity scenario for {row['reference']}: {row['baseline_quantity']:,} → {row['scenario_quantity']:,} pieces."
            if row["extra_total_cost"] is not None:
                summary += f" Estimated total cost change: {row['currency']} {D(row['extra_total_cost']):+,.2f}."
            else:
                summary += " Total cost estimate needs current costing."
    elif intent == "forecast":
        rows = [
            {
                k: r[k]
                for k in (
                    "order",
                    "line",
                    "reference",
                    "style",
                    "target",
                    "projected_dispatch",
                    "status",
                    "notes",
                )
            }
            for r in delivery_predictions(
                c, orders, all_rows(c), show_procurement=u.full
            )
            if ref or r["status"] != "Shipped"
        ]
        summary = "Projected dispatch from packing movements, open bookings, T&A and order holds."
        calculation = "Packing pace uses the last 14 completed calendar days and requires at least three days with recorded packing."
        next_steps = (
            ["Open Delivery prediction on the order to review timing and constraints."]
            if rows
            else []
        )
    elif intent == "priority":
        rows = [
            {
                k: r[k]
                for k in (
                    "order",
                    "line",
                    "reference",
                    "style",
                    "owner",
                    "due",
                    "qty",
                    "shipped",
                )
            }
            for r in priority_lines(facts["lines"])[:5]
        ]
        summary = (
            "Up to five incomplete lines due within seven days, including overdue work."
        )
        calculation = "Earliest delivery first. With the same date, greater unshipped quantity ranks first."
        next_steps = [
            "Review the earliest line and confirm the remaining quantity with its owner."
        ]
    elif intent == "delivery_rank":
        rows = delivery_rank(facts["lines"], start, end)
        sources = [
            r
            for r in facts["lines"]
            if r["on_time"] is not None
            and start.isoformat() <= r["departure"] <= end.isoformat()
        ]
        summary = f"Factory delivery performance for {start} to {end}, ranked by late completions."
        calculation = "On-time % = completions shipped by the recorded delivery target ÷ completions with a dated dispatch."
    elif intent == "receivables":
        rows = receivable_rank(facts["lines"])
        if "overdue" in numeric or "দেরি" in numeric:
            rows = sorted(
                (r for r in rows if D(r["overdue"]) > 0),
                key=lambda r: (r["currency"], -D(r["overdue"])),
            )
        sources = [
            r
            for r in facts["lines"]
            if any(D(f["receivable"]) > 0 for f in r["finance_by_currency"].values())
        ]
        summary = "Outstanding buyer balances ranked within each currency."
        calculation = "Outstanding = invoice balance after recorded settlements. Overdue uses the invoice due date."
        next_steps = [
            "Verify overdue balances in Commercial & Finance before following up."
        ]
    elif intent == "finance":
        rows = [
            {
                **{k: r[k] for k in ("order", "line", "reference", "buyer")},
                **{
                    k: f[k]
                    for k in (
                        "currency",
                        "sales",
                        "commission",
                        "expenses",
                        "receivable",
                        "payable",
                    )
                },
            }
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
        "calculation": calculation,
        "next_steps": list(dict.fromkeys(next_steps)),
        "sources": [
            {k: r[k] for k in ("order", "line", "reference")}
            for r in (sources or [r for r in rows if "order" in r])
        ],
        "focus": {
            "intent": intent,
            "ref": ref,
            "period": period,
            "quantity": quantity if len(rows) == 1 else None,
        },
        "rows": rows,
        "totals": facts["totals"] if intent == "finance" else {},
    }

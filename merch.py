"""Append-only merchandising records, scoped to one inquiry or PO line."""

import base64
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP
from decimal import Decimal as D
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, String, Table, UniqueConstraint, select

import file_store
import finance_ops
import ledger
import operations as ops
import store as db
from domain import Model, Short, factory_for, now, require, today

records = Table(
    "merchandising",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("scope", String(120)),
    Column("revision", Integer),
    Column("body", JSON),
    UniqueConstraint("scope", "revision"),
)

Amount = Annotated[D, Field(ge=0, le=10000000, decimal_places=6)]
Count = Annotated[int, Field(ge=0, le=10000000)]
Positive = Annotated[int, Field(gt=0, le=10000000)]
Note = Annotated[str, Field(max_length=500)]


class Material(Model):
    category: Literal["Fabric", "Yarn", "Trims", "Accessories", "Packaging", "Other"]
    item: Short
    supplier: Short
    unit: Literal["kg", "g", "m", "yd", "pcs", "set", "dozen", "roll"]
    consumption: Amount
    waste_pct: Amount = D(0)
    rate: Amount
    available: Amount = D(0)


class BOM(Model):
    kind: Literal["BOM"]
    materials: list[Material] = Field(min_length=1, max_length=150)


class Cost(Model):
    kind: Literal["Costing"]
    yarn: Amount = D(0)
    knitting: Amount = D(0)
    dyeing: Amount = D(0)
    printing: Amount = D(0)
    embroidery: Amount = D(0)
    trims: Amount = D(0)
    cm: Amount = D(0)
    washing: Amount = D(0)
    packaging: Amount = D(0)
    freight: Amount = D(0)
    overhead: Amount = D(0)
    commission_pct: Amount = D(0)
    margin_pct: Amount = D(0)
    offer: Amount = D(0)


class Profile(Model):
    kind: Literal["Capacity"]
    factory: Short
    specialization: Short
    certificates: Short
    expiry: date
    rating: int = Field(ge=1, le=5)
    start: date
    end: date
    capacity: Positive
    booked: Count = 0
    attachment: str = Field(default="", max_length=1500000)


class Quote(Model):
    kind: Literal["Quotation"]
    factory: Short
    price: Amount
    delivery: date
    notes: Note = ""


class Award(Model):
    kind: Literal["Select quote"]
    quotation: Positive


class QCPlan(Model):
    buyer: Short
    name: Short
    stage: Literal["Inline", "Final"]
    sample: Positive
    major_aql: Amount
    minor_aql: Amount
    accept_major: Count
    accept_minor: Count
    checklist: list[Short] = Field(default_factory=list, max_length=20)


qc_plans = Table(
    "buyer_qc_plans", db.meta,
    Column("id", Integer, primary_key=True),
    Column("buyer", String, nullable=False, index=True),
    Column("body", JSON, nullable=False),
)


def buyer_qc_plans(conn, buyer):
    current = {}
    for row in conn.execute(select(qc_plans).where(qc_plans.c.buyer == buyer).order_by(qc_plans.c.id)):
        current[(row.body["stage"], row.body["name"].casefold())] = {"id": row.id, **row.body}
    return list(current.values())


def save_qc_plan(conn, user, plan):
    user.allow(user.permits("QA") and user.can_see(plan.buyer))
    db.require_partner(conn, "Buyer", plan.buyer)
    check_sampling(plan)
    require(len(set(plan.checklist)) == len(plan.checklist), "Enter distinct checklist items")
    # Serialize published revisions with inspection and dispatch.
    ledger.lock(conn)
    ident = conn.execute(qc_plans.insert().values(buyer=plan.buyer, body=plan.model_dump(mode="json"))).inserted_primary_key[0]
    return {"id": ident}


class QC(Model):
    kind: Literal["Inspection"]
    stage: Literal["Inline", "Final"]
    plan: Short
    sample: Positive
    rejected: Count
    critical: Count = 0
    major: Count = 0
    minor: Count = 0
    major_aql: Amount
    minor_aql: Amount
    accept_major: Count
    accept_minor: Count
    measurement: Short
    target: Amount
    actual: Amount
    tolerance: Amount
    defects: Note = ""
    corrective_action: Note = ""
    responsible: Note = ""
    due: date | None = None
    photo: str = Field(default="", max_length=700000)
    template: Positive | None = None
    checks: dict[Short, bool] = Field(default_factory=dict, max_length=20)


class Booking(Model):
    kind: Literal["Booking"]
    consignment: Short
    quantity: Positive
    forwarder: Short
    mode: Literal["Sea", "Air", "Road"]
    vessel_flight: Short
    booking: Short
    container: Note = ""
    etd: date
    eta: date


class Update(Model):
    kind: Literal["Tracking"]
    consignment: Short
    location: Short
    status: Short
    eta: date
    container: Note = ""


class Document(Model):
    kind: Literal["Document"]
    consignment: Short
    document: Literal[
        "Commercial Invoice", "Packing List", "Bill of Lading", "Air Waybill", "Customs"
    ]
    reference: Short
    attachment: str = Field(default="", max_length=1500000)


class Dispatch(Model):
    kind: Literal["Dispatch"]
    consignment: Short
    departed: date


class CancelBooking(Model):
    kind: Literal["Cancel booking"]
    consignment: Short
    reason: Short


class Delivery(Model):
    kind: Literal["Delivery"]
    consignment: Short
    received: date
    confirmed_by: Short
    proof: Short


class Measurement(Model):
    point: Short
    size: Short
    unit: Literal["cm", "in"]
    target: Amount
    tolerance: Amount


class TechPack(Model):
    kind: Literal["Tech pack"]
    title: Short
    season: Short
    garment_type: Literal["Knit", "Woven", "Sweater", "Other"]
    fabric: Short
    gsm: Count
    colorway: Short
    sizes: Short
    construction: str = Field(min_length=1, max_length=2000)
    care: Note = ""
    measurements: list[Measurement] = Field(min_length=1, max_length=150)
    materials: list[Material] = Field(min_length=1, max_length=100)
    attachment: str = Field(default="", max_length=1500000)
    photo: str = Field(default="", max_length=700000)


class TechApproval(Model):
    kind: Literal["Approve tech pack"]
    tech_revision: Positive
    evidence: Short


class TechBOM(Model):
    kind: Literal["Generate BOM"]
    tech_revision: Positive


class SampleRequest(Model):
    kind: Literal["Sample request"]
    sample_type: Literal["Proto", "Fit", "Size Set", "PP", "TOP", "Shipment"]
    round: Positive
    tech_revision: Count = 0
    quantity: Positive
    factory: Short
    due: date
    notes: Note = ""


class SampleUpdate(Model):
    kind: Literal["Sample update"]
    sample_request: Positive
    status: Literal["Made", "Sent", "Received"]
    event_date: date
    courier: Note = ""
    tracking: Note = ""
    notes: Note = ""
    photo: str = Field(default="", max_length=700000)


class SampleDecision(Model):
    kind: Literal["Sample decision"]
    sample_request: Positive
    decision: Literal["Approved", "Changes needed"]
    event_date: date
    feedback: Short
    measurement_notes: Note = ""
    attachment: str = Field(default="", max_length=1500000)


class SampleRelease(Model):
    kind: Literal["Release production"]
    sample_request: Positive
    evidence: Short


class Proforma(Model):
    kind: Literal["Proforma invoice"]
    reference: Short
    issued: date
    valid_until: date
    quantity: Positive
    unit_price: Amount
    payment_terms: Short
    incoterm: Literal["FOB", "FCA", "CIF", "CFR", "EXW", "DAP", "Other"]
    notes: Note = ""


class LetterCredit(Model):
    kind: Literal["Letter of credit"]
    reference: Short
    lc_type: Literal["Master", "Transfer", "Back-to-back"]
    bank: Short
    credit_currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    goods_description: str = Field(default="", max_length=90)
    partial_shipments: Literal["Unspecified", "Allowed", "Prohibited"] = "Unspecified"
    issued: date
    expiry: date
    last_shipment: date
    amount: Amount
    attachment: str = Field(default="", max_length=1500000)


class LCAmendment(Model):
    kind: Literal["LC amendment"]
    lc_revision: Positive
    amendment_ref: Short
    credit_currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    goods_description: str = Field(default="", max_length=90)
    partial_shipments: Literal["Unspecified", "Allowed", "Prohibited"] = "Unspecified"
    issued: date
    expiry: date
    last_shipment: date
    amount: Amount
    reason: Short
    attachment: str = Field(default="", max_length=1500000)


class Invoice(Model):
    kind: Literal["Financial invoice"]
    invoice_type: Literal[
        "Buyer receivable",
        "Commission receivable",
        "Factory payable",
        "Expense payable",
    ]
    reference: Short
    party: Short
    issued: date
    due: date
    amount: Amount
    tax_code: Short | None = None
    consignment: str = Field(default="", max_length=90)
    notes: Note = ""
    attachment: str = Field(default="", max_length=1500000)


class Settlement(Model):
    kind: Literal["Settlement"]
    invoice_revision: Positive
    transaction_ref: Short
    event_date: date
    amount: Amount
    method: Literal["Bank transfer", "LC proceeds", "Cash", "Other"]
    notes: Note = ""


class FinanceCorrection(Model):
    kind: Literal["Void invoice", "Reverse settlement"]
    target_revision: Positive
    event_date: date
    reference: Short
    reason: Short


class Scope(Model):
    order: Count = 0
    inquiry: Count = 0
    line: Count = 0


class ProfitScenario(Scope):
    quantity: Positive | None = None
    price: Amount | None = None
    unit_cost: Amount | None = None
    commission_pct: Amount | None = None


class PrintRecord(Scope):
    revision: Positive


class Entry(Scope):
    revision: Count
    version: Positive
    data: Annotated[
        BOM
        | Cost
        | Profile
        | Quote
        | Award
        | QC
        | Booking
        | Update
        | Document
        | Dispatch
        | CancelBooking
        | Delivery
        | TechPack
        | TechApproval
        | TechBOM
        | SampleRequest
        | SampleUpdate
        | SampleDecision
        | SampleRelease
        | Proforma
        | LetterCredit
        | LCAmendment
        | Invoice
        | Settlement
        | FinanceCorrection,
        Field(discriminator="kind"),
    ]


forms = {
    kind: m.model_json_schema()
    for m in (
        BOM,
        Cost,
        Profile,
        Quote,
        Award,
        QC,
        Booking,
        Update,
        Document,
        Dispatch,
        CancelBooking,
        Delivery,
        TechPack,
        TechApproval,
        TechBOM,
        SampleRequest,
        SampleUpdate,
        SampleDecision,
        SampleRelease,
        Proforma,
        LetterCredit,
        LCAmendment,
        Invoice,
        Settlement,
        FinanceCorrection,
    )
    for field in [m.model_json_schema()["properties"]["kind"]]
    for kind in field.get("enum", [field.get("const")])
}
forms["Material"] = Material.model_json_schema()
forms["Measurement"] = Measurement.model_json_schema()


def context(c, u, s):
    u.allow(not u.masked)
    require(not (s.order and s.inquiry), "Choose one reference")
    if s.order:
        order = u.order(c, s.order)
        require(s.line < len(order["lines"]), "Unknown line")
        l = order["lines"][s.line]
        return f"O{s.order}-{s.line}", order["version"], l["buyer"] | l["confirmed"], l
    if s.inquiry:
        r = c.execute(
            select(ops.inquiries).where(ops.inquiries.c.id == s.inquiry)
        ).first()
        require(r is not None, "Unknown inquiry")
        u.allow(u.can_see(r.body["buyer"]))
        return f"I{s.inquiry}", r.version, r.body, None
    u.allow(u.full)
    return "Factories", 1, {}, None


def history(c, key):
    return list(
        c.scalars(
            select(records.c.body)
            .where(records.c.scope == key)
            .order_by(records.c.revision)
        )
    )


def money(x):
    return str(x.quantize(D(".0001"), rounding=ROUND_HALF_UP))


def current_bom(rows, qty, currency):
    bom = find_kind(rows, "BOM")
    pack = find_kind(rows, "Tech pack")
    if not bom or bom["quantity"] != qty or bom["currency"] != currency:
        return None
    if pack and (
        bom.get("tech_revision") != pack["revision"]
        or not any(
            r["kind"] == "Approve tech pack" and r["tech_revision"] == pack["revision"]
            for r in rows
        )
    ):
        return None
    return bom


def calculate(v, rows, qty, currency):
    require(qty and currency, "Confirm quantity and currency first")
    if isinstance(v, BOM):
        total = D(0)
        lines = []
        for m in v.materials:
            require(
                m.consumption and m.waste_pct <= 100, "Check consumption and wastage"
            )
            gross = m.consumption * (1 + D(m.waste_pct) / 100)
            total += gross * m.rate
            lines.append(
                {
                    "item": m.item,
                    "unit": m.unit,
                    "gross": str(gross),
                    "required": str(gross * qty),
                    "shortage": str(max(0, gross * qty - m.available)),
                    "unit_cost": money(gross * m.rate),
                }
            )
        return {
            "requirements": lines,
            "materials_cost": str(total),
            "quantity": qty,
            "currency": currency,
        }
    bom = current_bom(rows, qty, currency)
    require(bom, "Save a current BOM first")
    require(
        all(D(m["rate"]) > 0 for m in bom["materials"]),
        "Complete missing material rates",
    )
    return {"bom": bom["revision"], **cost_quote(v, D(bom["materials_cost"]), qty, currency)}


def cost_quote(v, materials, qty, currency):
    base = materials + sum(
        x
        for k, x in v.model_dump().items()
        if k not in ("kind", "commission_pct", "margin_pct", "offer")
    )
    require(
        v.margin_pct + v.commission_pct < 100 and base > 0,
        "Check total cost and percentages",
    )
    fob = base * 100 / (100 - v.margin_pct - v.commission_pct)
    profit = (v.offer or fob) * (100 - v.commission_pct) / 100 - base
    return {
        "currency": currency,
        "quantity": qty,
        "unit_cost": money(base),
        "minimum": money(base * 100 / (100 - v.commission_pct)),
        "FOB": money(fob),
        "unit_profit": money(profit),
        "total_profit": money(profit * qty),
        "total_cost": money(base * qty),
    }


def simulate_profit(c, u, scenario):
    scope, _, info, line = context(c, u, scenario)
    require(scenario.order or scenario.inquiry, "Choose an order line or inquiry")
    rows = history(c, scope)
    bom = current_bom(rows, info.get("qty"), info.get("currency"))
    cost = find_kind(rows, "Costing")
    require(
        bom and cost and cost["bom"] == bom["revision"],
        "Save an up-to-date BOM and costing first",
    )
    components = Cost.model_fields.keys() - {
        "kind",
        "commission_pct",
        "margin_pct",
        "offer",
    }
    base_cost = D(bom["materials_cost"]) + sum(D(cost[k]) for k in components)
    base_price = D(cost["offer"]) or D(cost["FOB"])
    if line and line["confirmed"].get("price"):
        base_price = D(line["confirmed"]["price"])
    base_commission = D(cost["commission_pct"])

    def totals(qty, price, unit_cost, commission):
        require(
            price > 0 and unit_cost > 0 and commission < 100,
            "Use positive price and cost, and commission below 100%",
        )
        revenue = price * qty
        net = revenue * (1 - commission / 100)
        total_cost = unit_cost * qty
        profit = net - total_cost
        return dict(
            quantity=qty,
            price=money(price),
            unit_cost=money(unit_cost),
            commission_pct=str(commission),
            revenue=money(revenue),
            commission=money(revenue - net),
            cost=money(total_cost),
            profit=money(profit),
            margin_pct=money(profit / revenue * 100),
            break_even=str(
                (unit_cost / (1 - commission / 100)).quantize(
                    D(".0001"), rounding=ROUND_CEILING
                )
            ),
        )

    baseline = totals(info["qty"], base_price, base_cost, base_commission)
    estimate = totals(
        scenario.quantity or info["qty"],
        base_price if scenario.price is None else scenario.price,
        base_cost if scenario.unit_cost is None else scenario.unit_cost,
        base_commission if scenario.commission_pct is None else scenario.commission_pct,
    )
    return dict(
        currency=cost["currency"],
        bom_revision=bom["revision"],
        cost_revision=cost["revision"],
        baseline=baseline,
        scenario=estimate,
        profit_change=money(D(estimate["profit"]) - D(baseline["profit"])),
    )


def check_sampling(v):
    require(
        0 < v.major_aql <= 100
        and 0 < v.minor_aql <= 100
        and max(v.accept_major, v.accept_minor) < v.sample,
        "Check AQL plan limits",
    )


def inspect(v, qty):
    require(
        qty and v.sample <= qty and v.rejected <= v.sample,
        "Check sample and rejection counts",
    )
    check_sampling(v)
    require(
        not (v.critical + v.major + v.minor or v.rejected) or v.defects,
        "Describe defects",
    )
    validate_photo(v.photo)
    measure = abs(v.actual - v.target) <= v.tolerance
    passed = (
        measure
        and all(v.checks.values())
        and not v.critical
        and v.major <= v.accept_major
        and v.minor <= v.accept_minor
        and v.rejected <= v.accept_major + v.accept_minor
    )
    require(
        passed or (v.corrective_action and v.responsible and v.due),
        "Failed inspection requires a CAP, owner and due date",
    )
    return {
        "result": "Pass" if passed else "Fail",
        "within_tolerance": measure,
        "rejection_pct": money(D(v.rejected) * 100 / v.sample),
    }


def validate_pdf(attachment):
    if attachment:
        require(
            attachment.startswith("data:application/pdf;base64,")
            and base64.b64decode(attachment.split(",")[1], validate=True).startswith(
                b"%PDF-"
            ),
            "Use a PDF document",
        )


def qc_terms(line):
    return {key: line["confirmed"].get(key) for key in ("qty", "sizes", "gsm", "color", "style")}


def shipping(v, rows, l, qty):
    group = [r for r in rows if r.get("consignment") == v.consignment]
    bookings = [r for r in rows if r["kind"] == "Booking"]
    sent = {r["consignment"] for r in rows if r["kind"] == "Dispatch"}
    cancelled = {r["consignment"] for r in rows if r["kind"] == "Cancel booking"}
    if isinstance(v, Booking):
        qty = l["confirmed"].get("qty", 0)
        require(not group and v.eta >= v.etd, "Duplicate consignment or invalid ETA")
        pending = sum(
            r["quantity"] for r in bookings if r["consignment"] not in sent | cancelled
        )
        require(
            qty and pending + v.quantity + l["counts"]["Shipped"] <= qty,
            "Bookings exceed remaining quantity",
        )
        return {}
    require(group and group[0]["kind"] == "Booking", "Choose a booked consignment")
    b = group[0]
    require(v.consignment not in cancelled, "Booking already cancelled")
    if isinstance(v, CancelBooking):
        require(
            v.consignment not in sent, "Dispatched consignments cannot be cancelled"
        )
    require(
        not any(r["kind"] == "Delivery" for r in group) or isinstance(v, Document),
        "Already delivered",
    )
    if isinstance(v, Document):
        validate_pdf(v.attachment)
    if isinstance(v, Update):
        departure = next(
            (r["departed"] for r in group if r["kind"] == "Dispatch"), b["etd"]
        )
        require(str(v.eta) >= departure, "ETA cannot precede departure")
    if isinstance(v, Dispatch):
        require(
            v.consignment not in sent and str(v.departed) <= today(),
            "Already dispatched or future departure",
        )
        require(not l["shipmentHold"], l["shipmentHold"])
        if "allocation" in l:
            final = next(
                (r for r in reversed(rows) if r["kind"] == "Inspection" and r["stage"] == "Final"),
                None,
            )
            require(final and final["result"] == "Pass", "Record a passing final inspection for this factory first")
        require(
            l["sample"] == "Approved"
            and l["counts"]["Shipped"] + b["quantity"]
            <= min(l["counts"]["Packing"], l["confirmed"].get("qty", 0)),
            "Approve sample and pack enough units first",
        )
        return {
            "quantity": b["quantity"],
            "target_at_dispatch": l["target"],
            "order_qty_at_dispatch": l["confirmed"]["qty"],
            "shipped_at_dispatch": l["counts"]["Shipped"] + b["quantity"],
        }
    if isinstance(v, Delivery):
        departure = next(
            (r["departed"] for r in group if r["kind"] == "Dispatch"), None
        )
        require(
            departure and departure <= str(v.received) <= today(),
            "Confirm delivery after dispatch",
        )
    return {}


def validate_photo(photo):
    if photo:
        require(
            photo.startswith("data:image/jpeg;base64,")
            and base64.b64decode(photo.split(",")[1], validate=True).startswith(
                b"\xff\xd8\xff"
            ),
            "Use a JPEG photo",
        )


def find_kind(rows, kind, revision=0):
    return next(
        (
            r
            for r in reversed(rows)
            if r["kind"] == kind and (not revision or r["revision"] == revision)
        ),
        None,
    )


def approved_tech(rows, revision=0):
    pack = find_kind(rows, "Tech pack")
    require(
        pack and (not revision or pack["revision"] == revision),
        "Choose the latest tech pack",
    )
    require(
        any(
            r["kind"] == "Approve tech pack" and r["tech_revision"] == pack["revision"]
            for r in rows
        ),
        "Latest tech pack must be approved",
    )
    return pack


def sample_events(rows, req):
    return [
        r
        for r in rows
        if r.get("sample_request") == req["revision"]
        and r["kind"] in ("Sample update", "Sample decision")
    ]


def corrected(rows, kind):
    return {r["target_revision"] for r in rows if r["kind"] == kind}


def scope_record(c, u, s, v, rows, info, line):
    extra = {}
    currency = info.get("currency")
    if isinstance(v, TechPack):
        require(
            v.gsm > 0
            and len({(m.point.casefold(), m.size.casefold()) for m in v.measurements})
            == len(v.measurements),
            "Enter positive GSM and unique measurement point/size pairs",
        )
        require(
            all(m.target > 0 and m.tolerance <= m.target for m in v.measurements),
            "Check measurement targets and tolerances",
        )
        require(
            all(m.consumption > 0 and m.waste_pct <= 100 for m in v.materials),
            "Check tech-pack material requirements",
        )
        validate_pdf(v.attachment)
        validate_photo(v.photo)
        previous = find_kind(rows, "Tech pack")
        extra = {
            "pack_version": (previous.get("pack_version", 0) if previous else 0) + 1
        }
    elif isinstance(v, TechApproval):
        u.allow(u == "reviewer")
        pack = find_kind(rows, "Tech pack")
        require(
            pack and pack["revision"] == v.tech_revision,
            "Only the latest tech pack can be approved",
        )
        require(
            not any(
                r["kind"] == "Approve tech pack"
                and r["tech_revision"] == v.tech_revision
                for r in rows
            ),
            "Tech pack already approved",
        )
        extra = {"pack_version": pack["pack_version"]}
    elif isinstance(v, SampleRequest):
        db.require_partner(c, "Factory", v.factory, active=not s.order)
        if line and "allocation" in line:
            require(v.factory == line["factory"], "Use the allocation's factory")
        latest_pack = find_kind(rows, "Tech pack")
        if latest_pack:
            require(
                v.tech_revision == latest_pack["revision"], "Use the latest tech pack"
            )
            if v.sample_type in ("PP", "TOP", "Shipment"):
                approved_tech(rows, v.tech_revision)
        else:
            require(v.tech_revision == 0, "Unknown tech pack")
        prior = next(
            (
                r
                for r in reversed(rows)
                if r["kind"] == "Sample request" and r["sample_type"] == v.sample_type
            ),
            None,
        )
        require(
            v.round == (prior["round"] + 1 if prior else 1), "Use the next sample round"
        )
        if prior:
            events = sample_events(rows, prior)
            require(
                events
                and events[-1]["kind"] == "Sample decision"
                and (
                    events[-1]["decision"] == "Changes needed"
                    or prior["tech_revision"] != v.tech_revision
                ),
                "Complete the previous round or use a revised tech pack first",
            )
    elif isinstance(v, (SampleUpdate, SampleDecision, SampleRelease)):
        req = find_kind(rows, "Sample request", v.sample_request)
        require(req, "Choose a sample request")
        latest = next(
            r
            for r in reversed(rows)
            if r["kind"] == "Sample request" and r["sample_type"] == req["sample_type"]
        )
        require(latest["revision"] == req["revision"], "Choose the latest sample round")
        events = sample_events(rows, req)
        last = events[-1] if events else None
        extra = {
            "sample_type": req["sample_type"],
            "sample_round": req["round"],
            "tech_revision": req["tech_revision"],
        }
        if isinstance(v, SampleUpdate):
            expected = (
                "Made"
                if not last
                else {"Made": "Sent", "Sent": "Received"}.get(last.get("status"))
            )
            require(v.status == expected, "Follow Made, Sent, Received in sequence")
            require(
                str(v.event_date) <= today()
                and (not last or str(v.event_date) >= last["event_date"]),
                "Check sample event date",
            )
            require(
                v.status != "Sent" or (v.courier and v.tracking),
                "Record courier and tracking for a sent sample",
            )
            validate_photo(v.photo)
        elif isinstance(v, SampleDecision):
            u.allow(u == "reviewer")
            require(
                last
                and last["kind"] == "Sample update"
                and last["status"] == "Received",
                "Receive the sample before recording a decision",
            )
            require(
                last["event_date"] <= str(v.event_date) <= today(),
                "Check sample decision date",
            )
            validate_pdf(v.attachment)
        else:
            u.allow(u == "reviewer")
            require(
                line and req["sample_type"] == "PP",
                "Release production from an approved PP sample on a PO line",
            )
            require(
                last
                and last["kind"] == "Sample decision"
                and last["decision"] == "Approved",
                "PP sample approval required",
            )
            require(
                req["factory"] == factory_for(u.order(c, s.order), line),
                "PP sample must match the order factory",
            )
            if find_kind(rows, "Tech pack"):
                require(req["tech_revision"], "Sample must match the current tech pack")
                approved_tech(rows, req["tech_revision"])
            require(
                not any(
                    r["kind"] == "Release production"
                    and r["sample_request"] == v.sample_request
                    for r in rows
                ),
                "Already released",
            )
            row = db.read(c, s.order)
            target = row.body["lines"][s.line]
            before = dict(target["counts"])
            target.update(
                sample="Approved",
                sampleDate=today(),
                releasedTech=req["tech_revision"],
                managedPP=True,
            )
            if (
                c.execute(
                    db.orders.update()
                    .where(db.orders.c.id == s.order, db.orders.c.version == s.version)
                    .values(body=row.body, version=s.version + 1)
                ).rowcount
                != 1
            ):
                raise RuntimeError("Order changed. Refresh before releasing.")
            db.log(
                c,
                s.order,
                s.version + 1,
                u.actor,
                "sample",
                "PP sample release: " + v.evidence,
                before,
                target["counts"],
                s.line,
            )
    elif isinstance(v, Proforma):
        require(
            currency
            and info.get("qty")
            and v.quantity <= info["qty"]
            and v.unit_price > 0,
            "Confirm order quantity, unit price and currency",
        )
        require(
            str(v.issued) <= today() and v.valid_until >= v.issued,
            "Check proforma dates",
        )
        require(
            not any(
                r["kind"] == v.kind
                and r["reference"].casefold() == v.reference.casefold()
                for r in rows
            ),
            "Duplicate proforma reference",
        )
        extra = {"currency": currency, "amount": money(v.unit_price * v.quantity)}
    elif isinstance(v, (LetterCredit, LCAmendment)):
        require(
            currency
            and v.amount > 0
            and str(v.issued) <= today()
            and v.issued <= v.last_shipment <= v.expiry,
            "Check L/C amount and dates",
        )
        validate_pdf(v.attachment)
        extra = {"currency": v.credit_currency or currency}
        if isinstance(v, LetterCredit):
            require(
                not any(
                    r["kind"] == v.kind
                    and r["reference"].casefold() == v.reference.casefold()
                    for r in rows
                ),
                "Duplicate L/C reference",
            )
        else:
            lc = find_kind(rows, "Letter of credit", v.lc_revision)
            require(
                lc and str(v.issued) >= lc["issued"],
                "Choose a current L/C",
            )
            latest = next(
                (
                    r
                    for r in reversed(rows)
                    if r["kind"] == v.kind and r["lc_revision"] == v.lc_revision
                ),
                lc,
            )
            require(
                str(v.issued) >= latest["issued"],
                "Amendment predates the previous revision",
            )
            require(
                not any(
                    r["kind"] == v.kind
                    and r["lc_revision"] == v.lc_revision
                    and r["amendment_ref"].casefold() == v.amendment_ref.casefold()
                    for r in rows
                ),
                "Duplicate amendment",
            )
            extra.update(
                reference=lc["reference"], lc_type=lc["lc_type"], bank=lc["bank"],
                currency=v.credit_currency or latest["currency"],
            )
    elif isinstance(v, Invoice):
        require(
            line and currency and v.amount > 0,
            "Choose a PO line with currency and enter amount",
        )
        require(str(v.issued) <= today() and v.due >= v.issued, "Check invoice dates")
        require(
            not any(
                r["kind"] == v.kind
                and r["invoice_type"] == v.invoice_type
                and r["reference"].casefold() == v.reference.casefold()
                for r in rows
            ),
            "Duplicate invoice reference",
        )
        order = u.order(c, s.order)
        if v.invoice_type in ("Buyer receivable", "Factory payable"):
            party = order["buyer"] if v.invoice_type == "Buyer receivable" else factory_for(order, line)
            require(
                v.party == party,
                "Use the order buyer or factory as the invoice party",
            )
        if v.consignment:
            require(
                any(
                    r["kind"] == "Booking" and r["consignment"] == v.consignment
                    for r in rows
                ),
                "Choose a booked consignment",
            )
        validate_pdf(v.attachment)
        extra = {
            "currency": currency,
            **finance_ops.tax_fields(
                c,
                v.tax_code,
                v.amount,
                currency,
                str(v.issued),
                "output" if v.invoice_type.endswith("receivable") else "input",
            ),
        }
    elif isinstance(v, FinanceCorrection):
        is_void = v.kind == "Void invoice"
        source = find_kind(
            rows, "Financial invoice" if is_void else "Settlement", v.target_revision
        )
        require(
            line and source and v.target_revision not in corrected(rows, v.kind),
            "Choose an active source entry on this order line",
        )
        require(
            not any(
                r["kind"] in ("Void invoice", "Reverse settlement")
                and r["reference"].casefold() == v.reference.casefold()
                for r in rows
            ),
            "Correction reference already exists",
        )
        cutoff = source["issued"] if is_void else source["event_date"]
        if is_void:
            payments = [
                r
                for r in rows
                if r["kind"] == "Settlement"
                and r["invoice_revision"] == v.target_revision
            ]
            require(
                all(
                    p["revision"] in corrected(rows, "Reverse settlement")
                    for p in payments
                ),
                "Reverse active settlements before voiding the invoice",
            )
            payment_ids = {p["revision"] for p in payments}
            cutoff = max(
                [
                    cutoff,
                    *(
                        r["event_date"]
                        for r in rows
                        if r["kind"] == "Reverse settlement"
                        and r["target_revision"] in payment_ids
                    ),
                ]
            )
        if is_void and source.get("tax_code"):
            finance_ops.tax_open(
                ledger.manual_rows(c), source["currency"], str(v.event_date)
            )
        require(
            str(v.event_date) >= cutoff,
            "Correction cannot precede the source or its settlement reversal",
        )
        extra = {"currency": source["currency"], "amount": source["amount"]}
    elif isinstance(v, Settlement):
        invoice = find_kind(rows, "Financial invoice", v.invoice_revision)
        require(
            line
            and invoice
            and v.invoice_revision not in corrected(rows, "Void invoice"),
            "Choose an active invoice on this order line",
        )
        require(
            invoice["issued"] <= str(v.event_date) <= today() and v.amount > 0,
            "Check payment amount and date",
        )
        payments = [
            r
            for r in rows
            if r["kind"] == "Settlement" and r["invoice_revision"] == v.invoice_revision
        ]
        require(
            not any(
                r["transaction_ref"].casefold() == v.transaction_ref.casefold()
                for r in payments
            ),
            "Duplicate transaction reference",
        )
        outstanding = D(invoice.get("gross", invoice["amount"])) - sum(
            (
                D(r["amount"])
                for r in payments
                if r["revision"] not in corrected(rows, "Reverse settlement")
            ),
            D(0),
        )
        require(v.amount <= outstanding, "Settlement exceeds outstanding amount")
        extra = {
            "currency": invoice["currency"],
            "invoice_type": invoice["invoice_type"],
            "remaining": money(outstanding - v.amount),
        }
    return extra


def finance_summaries(rows, currency):
    currencies = {r["currency"] for r in rows if r["kind"] == "Financial invoice"}
    if currency:
        currencies.add(currency)
    return {code: finance_summary(rows, code) for code in sorted(currencies)}


def finance_summary(rows, currency):
    invoices = [
        r
        for r in rows
        if r["kind"] == "Financial invoice"
        and r["currency"] == currency
        and r["revision"] not in corrected(rows, "Void invoice")
    ]
    payments = [
        r
        for r in rows
        if r["kind"] == "Settlement"
        and r["currency"] == currency
        and r["revision"] not in corrected(rows, "Reverse settlement")
    ]
    totals = {
        k: D(0)
        for k in (
            "sales",
            "commission",
            "expenses",
            "received",
            "paid",
            "receivable",
            "payable",
            "overdue_receivable",
            "overdue_payable",
        )
    }
    aging = {
        k: D(0)
        for k in ("current", "1-30 days", "31-60 days", "61-90 days", "90+ days")
    }
    outstanding_items = []
    for inv in invoices:
        amount = D(inv["amount"])
        paid = sum(
            (
                D(x["amount"])
                for x in payments
                if x["invoice_revision"] == inv["revision"]
            ),
            D(0),
        )
        balance = D(inv.get("gross", inv["amount"])) - paid
        typ = inv["invoice_type"]
        inbound = typ.endswith("receivable")
        totals[
            "sales"
            if typ == "Buyer receivable"
            else "commission"
            if inbound
            else "expenses"
        ] += amount
        totals["received" if inbound else "paid"] += paid
        side = "receivable" if inbound else "payable"
        totals[side] += balance
        days = (date.fromisoformat(today()) - date.fromisoformat(inv["due"])).days
        if days > 0:
            totals["overdue_" + side] += balance
        if inbound:
            bucket = (
                "current"
                if days <= 0
                else "1-30 days"
                if days <= 30
                else "31-60 days"
                if days <= 60
                else "61-90 days"
                if days <= 90
                else "90+ days"
            )
            aging[bucket] += balance
        if balance:
            outstanding_items.append(
                {
                    "reference": inv["reference"],
                    "party": inv["party"],
                    "type": typ,
                    "due": inv["due"],
                    "remaining": money(balance),
                    "days_overdue": max(0, days),
                }
            )
    plan = next(
        (
            r
            for r in reversed(rows)
            if r["kind"] == "Costing" and r["currency"] == currency
        ),
        None,
    )
    return {
        "currency": currency,
        **{k: money(v) for k, v in totals.items()},
        "invoiced_contribution": money(
            totals["sales"] + totals["commission"] - totals["expenses"]
        ),
        "planned_profit": plan["total_profit"] if plan else None,
        "aging": {k: money(v) for k, v in aging.items()},
        "outstanding_items": outstanding_items,
    }


def inherit_inquiry(c, inquiry, order):
    records_to_copy = history(c, f"I{inquiry}")
    for r in records_to_copy:
        c.execute(
            records.insert().values(
                scope=f"O{order}-0",
                revision=r["revision"],
                body={**r, "source_inquiry": inquiry},
            )
        )
    pack = find_kind(records_to_copy, "Tech pack")
    pp = any(
        r["kind"] == "Sample request" and r["sample_type"] == "PP"
        for r in records_to_copy
    )
    if pack or pp:
        body = db.read(c, order).body
        line = body["lines"][0]
        line.update(
            latestTech=pack["revision"] if pack else 0, managedPP=pp, ppOpened=today()
        )
        c.execute(db.orders.update().where(db.orders.c.id == order).values(body=body))


def invoice_pdf(row, account, info):
    from io import BytesIO
    from textwrap import wrap

    from reportlab.pdfgen.canvas import Canvas

    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(595, 842))
    pdf.setTitle("MerchPilot " + row["kind"])
    pdf.setFillColorRGB(0.08, 0.35, 0.3)
    pdf.rect(0, 742, 595, 100, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 22)
    pdf.drawString(40, 805, "MerchPilot")
    pdf.setFont("Helvetica", 13)
    pdf.drawString(40, 780, row["kind"].upper() + " - DRAFT FOR REVIEW")
    pdf.setFillColorRGB(0.1, 0.15, 0.2)
    details = {
        "Reference": row["reference"],
        "Buyer": account.get("buyer", ""),
        "Factory": account.get("factory", ""),
        "Style": info.get("style", ""),
        "Date": row["issued"],
        "Currency": row["currency"],
    }
    for key in (
        "invoice_type",
        "party",
        "due",
        "valid_until",
        "quantity",
        "unit_price",
        "incoterm",
        "payment_terms",
        "consignment",
        "tax_code",
        "tax",
        "notes",
    ):
        if row.get(key) is not None:
            details[key.replace("_", " ").title()] = row[key]
    y = 705
    pdf.setFont("Helvetica", 11)
    for key, value in details.items():
        for text in wrap(f"{key}: {value}", width=86) or [""]:
            pdf.drawString(40, y, text)
            y -= 18
    pdf.line(40, y, 555, y)
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(
        40, y - 28, f"Total: {row['currency']} {row.get('gross', row['amount'])}"
    )
    pdf.setFont("Helvetica", 10)
    pdf.drawString(
        40,
        45,
        "Internal draft. Verify all terms before issuing. No payment or delivery is implied.",
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def save(c, u, s):
    if isinstance(s.data, QC):
        if not u.permits("QA"):
            u.edit()
        ledger.lock(c)
    elif isinstance(s.data, (Proforma, LetterCredit, LCAmendment, Booking, Update, Document, Dispatch, CancelBooking, Delivery)):
        if not u.permits("Commercial"):
            u.edit()
            u.allow(not isinstance(s.data, (LetterCredit, LCAmendment, Dispatch, CancelBooking)))
    elif isinstance(s.data, (Invoice, Settlement, FinanceCorrection)):
        u.allow(u.permits("Finance"))
    else:
        u.edit()
    if isinstance(s.data, (Invoice, Settlement, FinanceCorrection, Dispatch)):
        _, closed = ledger.lock(c)
        ledger.check_day(
            s.data.issued
            if isinstance(s.data, Invoice)
            else s.data.departed
            if isinstance(s.data, Dispatch)
            else s.data.event_date,
            closed,
        )
    if s.order:
        db.read(c, s.order, lock=True)
    key, version, info, line = context(c, u, s)
    rows = history(c, key)
    if version != s.version or len(rows) != s.revision:
        raise RuntimeError("Record changed. Refresh before editing.")
    v = s.data
    extra = {}
    if isinstance(v, (Profile, Quote)):
        db.require_partner(c, "Factory", v.factory)
    if isinstance(v, Profile):
        u.allow(u.full and key == "Factories")
        require(v.end >= v.start and v.booked <= v.capacity, "Check dates and capacity")
        aliases = db.canonical_partners(db.partner_rows(c))
        require(
            not any(
                r["kind"] == "Capacity"
                and aliases.get(("Factory", r["factory"]), {}).get("name", r["factory"])
                == v.factory
                and (r["start"], r["end"]) != (str(v.start), str(v.end))
                and r["start"] <= str(v.end)
                and str(v.start) <= r["end"]
                for r in rows
            ),
            "Capacity windows for a factory cannot overlap. Use the original dates to revise the window.",
        )
        validate_pdf(v.attachment)
        extra = {"free": v.capacity - v.booked}
    else:
        require(info, "Select an order or inquiry")
        if s.inquiry:
            info = ops.get_inquiry(c, u, s.inquiry, version)
        qty = info.get("qty")
        if isinstance(v, TechBOM):
            pack = approved_tech(rows, v.tech_revision)
            v = BOM(kind="BOM", materials=pack["materials"])
            extra = {
                **calculate(v, rows, qty, info.get("currency")),
                "tech_revision": pack["revision"],
            }
        elif isinstance(
            v,
            (
                TechPack,
                TechApproval,
                SampleRequest,
                SampleUpdate,
                SampleDecision,
                SampleRelease,
                Proforma,
                LetterCredit,
                LCAmendment,
                Invoice,
                Settlement,
                FinanceCorrection,
            ),
        ):
            extra = scope_record(c, u, s, v, rows, info, line)
        elif isinstance(v, (BOM, Cost)):
            extra = calculate(v, rows, qty, info.get("currency"))
            if isinstance(v, BOM) and find_kind(rows, "Tech pack"):
                extra["tech_revision"] = approved_tech(rows)["revision"]
        elif isinstance(v, (Quote, Award)):
            require(s.inquiry and info["stage"] != "Closed", "Choose an open inquiry")
            if isinstance(v, Quote):
                require(v.price > 0, "Enter a positive price")
                extra = {"currency": info["currency"]}
            else:
                u.allow(u == "reviewer")
                q = next(
                    (
                        r
                        for r in rows
                        if r["revision"] == v.quotation and r["kind"] == "Quotation"
                    ),
                    None,
                )
                require(
                    q and q["currency"] == info["currency"],
                    "Choose a current quotation",
                )
                extra = {
                    "factory": q["factory"],
                    "quote": q["price"],
                    "selected_quotation": q["revision"],
                    "quoted_delivery": q["delivery"],
                    "stage": "Quotation",
                    "agreed": None,
                }
                require(
                    not any(
                        r["kind"] == "Select quote" and r["quotation"] == v.quotation
                        for r in rows
                    ),
                    "This quotation has already been selected",
                )
                db.require_partner(c, "Factory", q["factory"])
                info.update(extra)
                info["history"].append(
                    dict(extra, at=now(), by=u.actor, notes="Selected quotation")
                )
                ops.update_inquiry(c, s.inquiry, version, info)
        else:
            require(line, "Choose a PO line")
            row = db.read(c, s.order)
            target = row.body["lines"][s.line]
            before = dict(target["counts"])
            if isinstance(v, QC):
                plans = [plan for plan in buyer_qc_plans(c, row.body["buyer"]) if plan["stage"] == v.stage]
                applied = next((plan for plan in plans if plan["id"] == v.template), None)
                if plans or v.template:
                    require(applied, "Choose a current QC template for this buyer and inspection stage")
                    require(
                        set(v.checks) == set(applied["checklist"]),
                        "Complete every item in the buyer QC checklist",
                    )
                    v = v.model_copy(update={
                        "plan": applied["name"], "sample": applied["sample"],
                        "major_aql": D(applied["major_aql"]), "minor_aql": D(applied["minor_aql"]),
                        "accept_major": applied["accept_major"], "accept_minor": applied["accept_minor"],
                    })
                else:
                    require(not v.checks, "Select a buyer template to record checklist results")
                extra = inspect(v, qty) | {
                    "template_snapshot": applied,
                    "qc_terms": qc_terms(target),
                }
                if extra["result"] == "Fail":
                    target["qc_hold"] = True
                    target["qc_action"] = {
                        "owner": v.responsible,
                        "due": str(v.due),
                        "next": v.corrective_action,
                        "since": today(),
                    }
                    target["follow"].pop("qc", None)
                    if "plan" in target:
                        target["plan"]["inspected"] = False
                elif v.stage == "Final":
                    u.allow(u.permits("QA"))
                    target["qc_hold"] = False
                    target.pop("qc_action", None)
                    target["follow"].pop("qc", None)
                    target.get("issueSince", {}).pop("qc", None)
            else:
                extra = shipping(v, rows, line, qty)
                target["consignments"] = True
                if isinstance(v, Dispatch):
                    from export_docs import ensure_dispatch

                    extra["release_revision"] = ensure_dispatch(c, row.body, s.order, s.line, v)
                    target["counts"]["Shipped"] += extra["quantity"]
                    ledger.dispatch_cost(
                        c,
                        s.order,
                        s.line,
                        version + 1,
                        str(v.departed),
                        before["Shipped"],
                        target["counts"]["Shipped"],
                        target["confirmed"].get("qty"),
                        u.actor,
                    )
            if (
                c.execute(
                    db.orders.update()
                    .where(db.orders.c.id == s.order, db.orders.c.version == version)
                    .values(body=row.body, version=version + 1)
                ).rowcount
                != 1
            ):
                raise RuntimeError("Order changed. Refresh before editing.")
            db.log(
                c,
                s.order,
                version + 1,
                u.actor,
                "production" if isinstance(v, Dispatch) else v.kind,
                v.kind + " " + getattr(v, "consignment", extra.get("result", "")),
                before,
                target["counts"],
                s.line,
            )
    pp_event = isinstance(v, (SampleUpdate, SampleDecision)) and (
        (find_kind(rows, "Sample request", v.sample_request) or {}).get("sample_type") == "PP"
    )
    if line and (isinstance(v, TechPack) or isinstance(v, SampleRequest) and v.sample_type == "PP" or pp_event):
        row = db.read(c, s.order)
        target = row.body["lines"][s.line]
        previous = {
            k: target.get(k) for k in ("latestTech", "managedPP", "releasedTech", "ppStatus")
        }
        if pp_event:
            target["ppStatus"] = v.decision if isinstance(v, SampleDecision) else v.status
        else:
            target["ppOpened"] = today()
            target["ppStatus"] = "Requested"
            if isinstance(v, TechPack):
                target["latestTech"] = len(rows) + 1
            else:
                target["managedPP"] = True
                target.pop("releasedTech", None)
        if (
            c.execute(
                db.orders.update()
                .where(db.orders.c.id == s.order, db.orders.c.version == version)
                .values(body=row.body, version=version + 1)
            ).rowcount
            != 1
        ):
            raise RuntimeError("Order changed. Refresh before editing.")
        db.log(
            c,
            s.order,
            version + 1,
            u.actor,
            v.kind,
            "PP sample workflow updated",
            previous,
            {k: target.get(k) for k in previous},
            s.line,
        )
    body = dict(
        v.model_dump(mode="json"), **extra, revision=len(rows) + 1, by=u.actor, at=now()
    )
    body = file_store.store(body)
    c.execute(records.insert().values(scope=key, revision=len(rows) + 1, body=body))
    return body

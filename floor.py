"""Factory jobs, bundle scans, attendance and reviewed payroll."""

from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import Annotated, Literal

from pydantic import Field
from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.units import inch, mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import JSON, Column, Index, Integer, String, Table, select

import bundle_flow
import floor_sync
import industrial
import ledger
import shift_closing
import shift_ops
import store as db
import traceability
from domain import Action, Model, Money, Qty, Short, factory_for, now, require, today

records = Table(
    "factory_floor_records",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("kind", String, nullable=False),
    Column("scope", String, nullable=False),
    Column("body", JSON, nullable=False),
    Index("ix_factory_floor_kind_scope", "kind", "scope"),
)
ID = Annotated[int, Field(gt=0)]
LineIndex = Annotated[int, Field(ge=0)]
Minutes = Annotated[int, Field(ge=0, le=1440)]
STEPS = ("Cutting", "Sewing", "Bundle QC", "Finishing", "Packing")
PRODUCTION = Literal["Cutting", "Sewing", "Finishing", "Packing"]
BARCODE = floor_sync.BARCODE
LabelStock = Literal["standard", "50x30", "4x2"]
LABEL_SIZES = {"standard": (4 * inch, 2.5 * inch), "50x30": (50 * mm, 30 * mm), "4x2": (4 * inch, 2 * inch)}


class Allocation(Model):
    kind: Literal["Allocate line"]
    order: ID
    line: LineIndex
    work_line: Short
    size: Short
    quantity: Qty
    target: date


class Bundle(Model):
    kind: Literal["Create bundle"]
    allocation: ID
    quantity: Qty
    lay: ID | None = None


class Scan(Model):
    kind: Literal["Scan output"]
    barcode: str = Field(pattern=BARCODE)
    stage: PRODUCTION
    worker: ID
    minutes: Annotated[int, Field(gt=0, le=1440)]
    shift: ID | None = None
    completed_at: datetime | None = None


class Check(Model):
    kind: Literal["Bundle QC"]
    barcode: str = Field(pattern=BARCODE)
    result: Literal["Pass", "Hold"]
    note: Short


class Worker(Model):
    kind: Literal["Register operator"]
    factory: Short
    code: Short
    name: Short
    hourly: Money
    overtime_hourly: Money


class Rate(Model):
    kind: Literal["Revise pay rates"]
    worker: ID
    effective: date
    hourly: Money
    overtime_hourly: Money
    note: Short


class Attendance(Model):
    kind: Literal["Attendance"]
    worker: ID
    day: date
    status: Literal["Present", "Paid leave", "Absent"]
    regular: Minutes
    overtime: Minutes = 0
    note: Short


class Approve(Model):
    kind: Literal["Approve attendance"]
    attendance: ID


class Payroll(Model):
    kind: Literal["Post payroll"]
    worker: ID
    start: date
    end: date
    posting: date
    allowance: Money = Decimal(0)
    deduction: Money = Decimal(0)
    note: Short


class Settlement(Model):
    kind: Literal["Pay payroll", "Reverse payroll"]
    payroll: ID
    posting: date
    method: Literal["Bank", "Cash"] = "Bank"
    note: Short


class Write(Model):
    sync: floor_sync.Sync | None = None
    data: Annotated[
        Allocation
        | Bundle
        | Scan
        | Check
        | Worker
        | Rate
        | Attendance
        | Approve
        | Payroll
        | Settlement
        | traceability.Lay
        | shift_ops.Plan
        | shift_ops.Downtime
        | shift_ops.OpenRework
        | shift_ops.Repair
        | shift_closing.Count
        | shift_closing.Close
        | shift_closing.Reject
        | industrial.Bulletin
        | industrial.Skill
        | industrial.Move
        | bundle_flow.Split
        | bundle_flow.Merge,
        Field(discriminator="kind"),
    ]


def scope(order, line):
    return f"{order}/{line}"


def history(c, kind, key=None):
    query = select(records.c.id, records.c.body).where(records.c.kind == kind)
    if key is not None:
        query = query.where(records.c.scope == str(key))
    return [
        dict(body, id=ident) for ident, body in c.execute(query.order_by(records.c.id))
    ]


def groups(c, kinds, keys):
    result = defaultdict(list)
    if keys:
        query = (
            select(records.c.id, records.c.scope, records.c.body)
            .where(
                records.c.kind.in_(kinds),
                records.c.scope.in_(str(key) for key in keys),
            )
            .order_by(records.c.id)
        )
        for ident, key, body in c.execute(query):
            result[int(key)].append(dict(body, id=ident))
    return result


def get(c, kind, ident):
    row = c.scalar(
        select(records.c.body).where(records.c.kind == kind, records.c.id == ident)
    )
    if not row:
        raise LookupError(f"{kind} record not found")
    return dict(row, id=ident)


def append(c, user, kind, key, body):
    body = dict(body, kind=kind, by=user.actor, at=now())
    ident = c.execute(
        records.insert().values(kind=kind, scope=str(key), body=body)
    ).inserted_primary_key[0]
    return dict(body, id=ident)


def subject(c, user, order, line):
    po = user.order(c, order)
    if line >= len(po["lines"]):
        raise LookupError("Order line not found")
    item = po["lines"][line]
    return po, item, canonical_factory(c, factory_for(po, item))


def canonical_factory(c, name):
    aliases = db.canonical_partners(db.partner_rows(c))
    return aliases.get(("Factory", name), {}).get("name", name)


def can_plan(user):
    return user == "manager" or user == "reviewer" or user.department == "Production"


def can_hr(user):
    return (
        user == "manager"
        or (not user.buyers and user.department == "Production")
        or (user.full and user.permits("Finance"))
    )


def can_pay(user):
    return user.full and user.permits("Finance")


def bundle_state(bundle, events):
    done = set(bundle.get("done", []))
    done.update(row["stage"] for row in events if row["result"] == "Pass" and row["stage"] in STEPS)
    qc = next((row for row in reversed(events) if row["stage"] in ("Bundle QC", "Partial QC")), {})
    next_step = next((step for step in STEPS if step not in done), "")
    sewing = next((row for row in events if row["stage"] == "Sewing"), {})
    superseded = next((row["superseded_by"] for row in reversed(events) if "superseded_by" in row), [])
    last = max(
        (row["completed_at"] for row in events if row.get("completed_at")),
        default=None,
    )
    last = max(filter(None, (last, bundle.get("last_completion"))), default=None)
    return dict(
        bundle,
        barcode=f"MPB-{bundle['id']}",
        next=next_step,
        route=industrial.route_state(events, next_step),
        events=events,
        qc_hold=qc.get("result") == "Hold",
        rejected=any(row["result"] == "Rejected" for row in events),
        qc_revision=qc.get("id"),
        partial_hold=qc.get("stage") == "Partial QC" and qc.get("result") == "Hold",
        superseded_by=superseded,
        done=[step for step in STEPS if step in done],
        last_completion=last,
        sewing_shift=sewing.get("shift", bundle.get("sewing_shift")),
        rework=shift_ops.rework_state(events),
    )


def current_attendance(c, worker):
    return {row["day"]: row for row in history(c, "Attendance", worker)}


def approved_payroll(c, worker):
    return [
        row
        for row in history(c, "Payroll", worker)
        if not any(
            e["kind"] == "Reverse payroll" for e in events_for_payroll(c, row["id"])
        )
    ]


def rate_for(c, worker, day):
    rates = [
        row for row in history(c, "Pay rate", worker["id"]) if row["effective"] <= day
    ]
    return max(rates, key=lambda row: (row["effective"], row["id"]), default=worker)


def validate_rates(data):
    require(
        data.hourly > 0 and data.overtime_hourly >= data.hourly,
        "Check approved hourly and overtime rates",
    )


def payroll_totals(rows, allowance, deduction):
    def total(minutes, rate):
        amount = sum(Decimal(row[rate]) * row[minutes] for row in rows) / 60
        return Decimal(amount).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)

    basic = total("regular", "hourly")
    overtime = total("overtime", "overtime_hourly")
    gross = basic + overtime + allowance
    require(gross > 0 and deduction <= gross, "Check earnings and deductions")
    return {
        key: str(value)
        for key, value in (
            ("basic", basic),
            ("overtime_pay", overtime),
            ("gross", gross),
            ("net", gross - deduction),
        )
    }


def save(c, user, data, *, closed=None, temporary_labels=(), wip_at=None):
    if closed is None:
        _, closed = ledger.lock(c)
    body = data.model_dump(mode="json", exclude={"kind"})
    if isinstance(data, traceability.Lay):
        return traceability.save_lay(c, user, data)
    if isinstance(data, (industrial.Bulletin, industrial.Skill)):
        return industrial.save_register(c, user, data)
    if isinstance(data, (shift_ops.Plan, shift_ops.Downtime)):
        return shift_ops.save(c, user, data)
    if isinstance(data, (shift_closing.Count, shift_closing.Close)):
        return shift_closing.save(c, user, data)
    if isinstance(data, shift_closing.Reject):
        user.allow(user.permits("QA"))
        bundle, job, _, _ = bundle_context(c, user, int(data.barcode[4:]))
        route = bundle["route"]
        require(route and bundle["qc_hold"] and not bundle["rejected"],
                "Reject only an active QC-held station bundle")
        plan = shift_ops.for_scan(c, job, bundle["next"], data.shift, data.completed_at)
        require(plan.get("bulletin") == route["bulletin"], "Choose a shift using the bundle bulletin")
        require(
            not bundle["last_completion"] or data.completed_at >= datetime.fromisoformat(bundle["last_completion"]),
            "Reject time cannot precede the last operation",
        )
        return append(c, user, "Bundle event", bundle["id"], {
            **industrial.route_fields(route, bundle["next"], "Rejected"),
            "stage": "Partial QC", "result": "Rejected", "day": today(),
            "station_shift": plan["id"], "work_line": job["work_line"], "quantity": bundle["quantity"],
            "completed_at": data.completed_at.isoformat(timespec="minutes"), "note": data.note,
        })
    if isinstance(data, Allocation):
        user.allow(can_plan(user))
        po, item, factory = subject(c, user, data.order, data.line)
        require(not item["productionHold"], item["productionHold"])
        require(
            item.get("floor_managed") or not any(item["counts"].values()),
            "Start floor tracking before recording production on this allocation",
        )
        require(today() <= str(data.target), "Choose a target today or later")
        row = db.read(c, po["id"], lock=True)
        require(row.version == po["version"], "Order changed. Refresh first.")
        raw = row.body["lines"][data.line]
        reserved = raw.setdefault("floor_sizes", {})
        requested = reserved.get(data.size, 0) + data.quantity
        require(
            requested <= item["confirmed"].get("sizes", {}).get(data.size, 0),
            "Line allocation exceeds the approved pieces for this size",
        )
        reserved[data.size] = requested
        raw["floor_managed"] = True
        db.save_floor_allocation(c, row, po["id"], data.line, user.actor, body)
        return append(
            c,
            user,
            "Allocation",
            scope(data.order, data.line),
            body | {"factory": factory},
        )

    if isinstance(data, Bundle):
        user.allow(can_plan(user))
        job = get(c, "Allocation", data.allocation)
        _, item, _ = subject(c, user, job["order"], job["line"])
        require(not item["productionHold"], item["productionHold"])
        # Successor labels redistribute pieces already charged to this allocation.
        allocated = sum(row["quantity"] for row in history(c, "Bundle", job["id"]) if not row.get("parents"))
        require(
            allocated + data.quantity <= job["quantity"],
            "Bundle exceeds the allocated pieces",
        )
        traceability.check_bundle(c, job, data.quantity, data.lay)
        return append(c, user, "Bundle", job["id"], body)

    if isinstance(data, (bundle_flow.Split, bundle_flow.Merge)):
        bundle, job, _, _ = bundle_context(c, user, int(data.barcode[4:]))
        return bundle_flow.save(c, user, data, bundle, job, temporary_labels, wip_at=wip_at)

    if isinstance(data, (Scan, Check, shift_ops.OpenRework, shift_ops.Repair, industrial.Move)):
        qa = isinstance(data, (Check, shift_ops.OpenRework))
        user.allow(user.permits("QA") if qa else can_plan(user))
        ident = int(data.barcode[4:])
        bundle = bundle_state(
            get(c, "Bundle", ident), history(c, "Bundle event", ident)
        )
        job = get(c, "Allocation", bundle["allocation"])
        po, item, factory = subject(c, user, job["order"], job["line"])
        require(not bundle["superseded_by"], "This barcode has been replaced. Scan a successor barcode")
        require(not bundle["rejected"], "This bundle was rejected and cannot be processed")
        if isinstance(data, industrial.Move):
            return industrial.save_move(c, user, data, bundle, job, item, wip_at=wip_at)
        if isinstance(data, (shift_ops.OpenRework, shift_ops.Repair)):
            return shift_ops.save_rework(c, user, data, bundle, job, factory)
        stage = "Bundle QC" if isinstance(data, Check) else data.stage
        extra = {}
        if isinstance(data, Scan):
            require(bundle["next"] == stage, "Bundle is at a different stage or already recorded")
            require(not bundle["qc_hold"], "Bundle is on QC hold")
            plan = shift_ops.for_scan(c, job, stage, data.shift, data.completed_at)
            completed = data.completed_at
            if plan and plan.get("bulletin") and completed is None:
                completed = shift_ops.local_now().replace(second=0, microsecond=0)
                shift_ops.for_scan(c, job, stage, data.shift, completed)
                body["completed_at"] = completed.isoformat(timespec="minutes")
            extra = industrial.finalize(c, plan, bundle["route"], data.worker, completed)
            if completed is not None:
                require(not bundle["last_completion"] or datetime.fromisoformat(bundle["last_completion"]) <= completed,
                        "Completion time cannot precede an already recorded operation")
        else:
            require(bundle["partial_hold"] or (bundle["next"] not in ("Cutting", "Sewing") and (
                bundle["next"] == stage or bundle["qc_hold"] or data.result == "Hold"
            )), "Record sewing before bundle QC")
            if bundle["partial_hold"]:
                stage = "Partial QC"
            ticket = bundle["rework"]
            if ticket and ticket["status"] != "Cleared":
                require(ticket["status"] == "Awaiting QA", "Complete the rework before QA reinspection")
                extra = {"rework": ticket["id"], "rework_action": data.result,
                          "rework_shift": ticket["rework_shift"], "pieces": ticket["pieces"]}
            if bundle["route"]:
                extra.update(industrial.route_fields(bundle["route"], bundle["next"], "Carried", data.result == "Hold"))
                extra["wip_at"] = wip_at
        if bundle.get("lay") and (isinstance(data, Scan) or data.result == "Pass"):
            lay = get(c, "Cutting lay", bundle["lay"])
            require(not traceability.held_rolls(lay, traceability.roll_quality(c)),
                    "Bundle uses a QC-held fabric roll")
        require(
            isinstance(data, Check)
            and data.result == "Hold"
            or not item["productionHold"],
            item["productionHold"],
        )
        if isinstance(data, Scan):
            worker = get(c, "Worker", data.worker)
            require(
                canonical_factory(c, worker["factory"]) == factory,
                "Choose an operator from the order factory",
            )
            db.change(
                c,
                po["id"],
                Action(
                    action="production",
                    version=po["version"],
                    line=job["line"],
                    stage=stage,
                    count=item["counts"][stage] + bundle["quantity"],
                    reason=f"{bundle['barcode']} / {job['work_line']}",
                ),
                user,
                from_floor=True,
            )
        return append(
            c,
            user,
            "Bundle event",
            bundle["id"],
            body
            | extra
            | {
                "stage": stage,
                "result": data.result if isinstance(data, Check) else "Pass",
                "day": today(),
                "quantity": bundle["quantity"],
                "work_line": job["work_line"],
            },
        )

    if isinstance(data, Worker):
        user.allow(user == "manager")
        db.require_partner(c, "Factory", data.factory)
        validate_rates(data)
        key = data.code.casefold()
        require(not history(c, "Worker", key), "Operator code already in use")
        return append(c, user, "Worker", key, body)

    if isinstance(data, Rate):
        user.allow(user == "manager")
        get(c, "Worker", data.worker)
        validate_rates(data)
        require(today() <= str(data.effective), "Use today or a future effective date")
        return append(c, user, "Pay rate", data.worker, body)

    if isinstance(data, Attendance):
        user.allow(can_hr(user))
        get(c, "Worker", data.worker)
        require(str(data.day) <= today(), "Attendance cannot be in the future")
        require(
            data.regular + data.overtime <= 1440
            and (
                data.regular + data.overtime > 0
                if data.status == "Present"
                else (
                    not data.overtime
                    and (bool(data.regular) == (data.status == "Paid leave"))
                )
            ),
            "Check attendance status and paid minutes",
        )
        require(
            not any(
                row["start"] <= str(data.day) <= row["end"]
                for row in approved_payroll(c, data.worker)
            ),
            "Attendance belongs to posted payroll",
        )
        return append(c, user, "Attendance", data.worker, body | {"approved": False})

    if isinstance(data, Approve):
        user.allow(user == "manager")
        draft = get(c, "Attendance", data.attendance)
        worker = get(c, "Worker", draft["worker"])
        previous = current_attendance(c, worker["id"])[draft["day"]]
        require(
            previous["id"] == draft["id"] and not draft["approved"],
            "Choose the current unapproved attendance",
        )
        rate = rate_for(c, worker, draft["day"])
        return append(
            c,
            user,
            "Attendance",
            worker["id"],
            {
                **{
                    key: draft[key]
                    for key in (
                        "worker",
                        "day",
                        "status",
                        "regular",
                        "overtime",
                        "note",
                    )
                },
                "approved": True,
                "source": draft["id"],
                "hourly": rate["hourly"],
                "overtime_hourly": rate["overtime_hourly"],
            },
        )

    user.allow(can_pay(user))
    ledger.check_day(data.posting, closed)
    if isinstance(data, Payroll):
        worker = get(c, "Worker", data.worker)
        require(
            data.start <= data.end <= data.posting
            and (data.end - data.start).days < 32,
            "Choose a pay period of up to 32 days ending by the posting date",
        )
        require(
            not any(
                row["start"] <= str(data.end) and str(data.start) <= row["end"]
                for row in approved_payroll(c, data.worker)
            ),
            "Pay period overlaps posted payroll",
        )
        rows = [
            row
            for day, row in current_attendance(c, data.worker).items()
            if str(data.start) <= day <= str(data.end)
        ]
        require(
            rows and all(row["approved"] for row in rows),
            "Review and approve attendance for the pay period",
        )
        saved = append(
            c,
            user,
            "Payroll",
            data.worker,
            body
            | {
                **payroll_totals(rows, data.allowance, data.deduction),
                "attendance": [row["id"] for row in rows],
                "regular_minutes": sum(row["regular"] for row in rows),
                "overtime_minutes": sum(row["overtime"] for row in rows),
                "days": dict(Counter(row["status"] for row in rows)),
                "operator": worker["code"],
                "currency": "BDT",
            },
        )
    else:
        pay = get(c, "Payroll", data.payroll)
        require(
            not events_for_payroll(c, pay["id"]),
            "Payroll has already been settled or reversed",
        )
        require(
            str(data.posting) >= pay["posting"], "Date precedes the payroll posting"
        )
        require(
            data.kind != "Pay payroll" or Decimal(pay["net"]) > 0,
            "There is no net payroll balance",
        )
        saved = append(c, user, data.kind, pay["id"], body)
    c.execute(ledger.state.update().values(revision=ledger.state.c.revision + 1))
    return saved


def events_for_payroll(c, payroll):
    return [
        dict(body, id=ident)
        for ident, body in c.execute(
            select(records.c.id, records.c.body)
            .where(
                records.c.kind.in_(("Pay payroll", "Reverse payroll")),
                records.c.scope == str(payroll),
            )
            .order_by(records.c.id)
        )
    ]


def postings(c):
    payroll = history(c, "Payroll")
    events = groups(
        c, ("Pay payroll", "Reverse payroll"), [pay["id"] for pay in payroll]
    )
    for pay in payroll:
        lines = [{"account": "5500", "debit": pay["gross"], "credit": "0"}]
        for account, value in (("2030", pay["net"]), ("2040", pay["deduction"])):
            if Decimal(value):
                lines.append({"account": account, "debit": "0", "credit": value})
        entry = {
            "source": f"PAY/{pay['id']}",
            "reference": f"PAY-{pay['id']}",
            "date": pay["posting"],
            "currency": "BDT",
            "memo": "Payroll accrual",
            "order": None,
            "line": None,
            "lines": lines,
        }
        yield entry
        for event in events[pay["id"]]:
            source = f"PAY/{pay['id']}/{event['id']}"
            if event["kind"] == "Pay payroll":
                yield ledger.pair(
                    source,
                    event["posting"],
                    "BDT",
                    pay["net"],
                    "2030",
                    "1000" if event["method"] == "Bank" else "1010",
                    f"PAY-{pay['id']}",
                    "Payroll settlement",
                )
            else:
                yield dict(
                    entry,
                    source=source,
                    date=event["posting"],
                    memo="Payroll reversal",
                    lines=[
                        dict(line, debit=line["credit"], credit=line["debit"])
                        for line in lines
                    ],
                )


def view(c, user, order, line, month):
    sensitive = user == "manager" or can_pay(user)
    po, item, factory = subject(c, user, order, line) if order else (None, {}, "")
    aliases = db.canonical_partners(db.partner_rows(c))
    workers = [
        dict(
            row,
            factory=aliases.get(("Factory", row["factory"]), {}).get(
                "name", row["factory"]
            ),
        )
        for row in history(c, "Worker")
    ]
    roster = [row for row in workers if row["factory"] == factory or can_hr(user)]
    result = {
        "access": {
            "plan": can_plan(user),
            "qualify": industrial.can_qualify(user),
            "approve_bulletin": user == "manager" or user.permits("QA"),
            "qa": user.permits("QA"),
            "hr": can_hr(user),
            "manager": user == "manager",
            "sync_review": floor_sync.can_review(user),
            "close_shift": shift_closing.can_close(user),
            "finance": can_pay(user),
        },
        "managed": bool(item.get("floor_managed")),
        "allocations": [],
        "output": [],
        "workers": [
            {key: row[key] for key in ("id", "code", "name", "factory")}
            for row in roster
        ],
        "attendance": [],
        "payroll": [],
    }
    if po:
        result["bulletins"] = [industrial.bulletin_state(c, po, item, stage)
                               for stage in STEPS if stage != "Bundle QC"]
        result["skills"] = list(industrial.qualifications(c, [
            row["id"] for row in roster if row["factory"] == factory
        ]).values())
        plans = [plan for plan in shift_ops.active_plans(c, [order]) if plan["line"] == line]
        stamp = shift_ops.local_now().isoformat(timespec="minutes")
        monthly = [plan for plan in plans if plan["start"][:7] <= month <= plan["end"][:7]]
        result["shifts"] = shift_ops.summaries(c, monthly)
        result["shift_closing"] = shift_closing.views(c, monthly)
        result["scan_shifts"] = [
            {field: plan[field] for field in ("id", "name", "start", "end", "work_line", "stage")}
            | {"bulletin": plan.get("bulletin"), "stations": plan.get("stations", [])}
            for plan in plans if plan["start"] <= stamp and (
                plan["start"][:7] <= month <= plan["end"][:7] or plan["end"][:10] >= stamp[:10]
            )
        ]
        output = Counter()
        minutes = Counter()
        jobs = history(c, "Allocation", scope(order, line))
        lays = traceability.lays(c, order, line)
        quality = traceability.roll_quality(c) if lays else {}
        lay_by_id = {lay["id"]: lay for lay in lays}
        result["lays"] = [dict(lay, held_rolls=traceability.held_rolls(lay, quality)) for lay in lays]
        by_job = groups(c, ("Bundle",), [job["id"] for job in jobs])
        events = groups(
            c, ("Bundle event",), [b["id"] for batch in by_job.values() for b in batch]
        )
        for job in jobs:
            bundles = [
                bundle_state(bundle, events[bundle["id"]])
                for bundle in by_job[job["id"]]
            ]
            for bundle in bundles:
                if bundle.get("lay"):
                    lay = lay_by_id[bundle["lay"]]
                    bundle.update(lay_reference=lay["reference"], shade_lot=lay["shade_lot"],
                                  held_rolls=traceability.held_rolls(lay, quality))
                for event in bundle["events"]:
                    if event.get("worker") and event["day"].startswith(month):
                        key = event["worker"], event["work_line"], event["stage"]
                        output[key] += event["quantity"]
                        minutes[key] += event["minutes"]
            result["allocations"].append(dict(job, bundles=bundles))
        result["output"] = [
            {
                "worker": worker,
                "line": work_line,
                "stage": stage,
                "pieces": pieces,
                "minutes": minutes[worker, work_line, stage],
                "pieces_per_hour": round(
                    pieces * 60 / minutes[worker, work_line, stage], 1
                ),
            }
            for (worker, work_line, stage), pieces in sorted(output.items())
        ]
    if can_hr(user):
        attendance = {}
        for row in history(c, "Attendance"):
            if row["day"].startswith(month):
                attendance[row["worker"], row["day"]] = row
        result["attendance"] = [
            {
                key: value
                for key, value in row.items()
                if sensitive or key not in ("hourly", "overtime_hourly")
            }
            for row in attendance.values()
        ]
    if sensitive:
        payroll = [
            row
            for row in history(c, "Payroll")
            if row["start"][:7] <= month <= row["end"][:7]
        ]
        events = groups(
            c, ("Pay payroll", "Reverse payroll"), [pay["id"] for pay in payroll]
        )
        result["payroll"] = [dict(pay, events=events[pay["id"]]) for pay in payroll]
    return result


def bundle_context(c, user, ident):
    bundle = bundle_state(get(c, "Bundle", ident), history(c, "Bundle event", ident))
    job = get(c, "Allocation", bundle["allocation"])
    po, _, factory = subject(c, user, job["order"], job["line"])
    return bundle, job, po, factory


def label(c, user, ident, stock):
    bundle, job, po, factory = bundle_context(c, user, ident)
    require(not bundle["superseded_by"], "Print the successor barcode for this bundle")
    lay = get(c, "Cutting lay", bundle["lay"]) if bundle.get("lay") else None
    barcode = f"MPB-{ident}"
    buffer = BytesIO()
    width, height = LABEL_SIZES[stock]
    pdf = Canvas(buffer, pagesize=(width, height))
    pdf.setTitle(barcode)
    pdf.setViewerPreference("PrintScaling", "None")
    margin = 3 * mm
    for offset, value in enumerate((
        po["ref"], f"{lay['reference']} / {lay['shade_lot']}" if lay else factory,
        f"{job['work_line']} / {job['size']} / {bundle['quantity']} pcs",
    )):
        font = "Helvetica-Bold" if offset == 0 else "Helvetica"
        size = 9 if offset == 0 else 8
        pdf.setFont(font, size)
        if stringWidth(value, font, size) > width - 2 * margin:
            while stringWidth(value + "...", font, size) > width - 2 * margin:
                value = value[:-1]
            value += "..."
        pdf.drawString(margin, height - (13 + 10 * offset), value)
    module = (2 if stock == "50x30" else 3) * inch / 203
    code = Code128(barcode, barWidth=module, barHeight=height - 57,
                   lquiet=10 * module, rquiet=10 * module)
    code.drawOn(pdf, (width - code.width) / 2, 17)
    pdf.setFont("Helvetica", 8)
    pdf.drawCentredString(width / 2, 7, barcode + (" / QC HOLD" if bundle["qc_hold"] else ""))
    pdf.showPage()
    pdf.save()
    return barcode, buffer.getvalue()

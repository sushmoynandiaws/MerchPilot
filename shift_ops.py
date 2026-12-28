"""Shift plans and production metrics shared by Factory floor and Reports."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import select

import line_balance
from domain import DHAKA, Model, Qty, Short, require

ID = Annotated[int, Field(gt=0)]
Stage = Literal["Cutting", "Sewing", "Finishing", "Packing"]


SMV = Annotated[Decimal, Field(gt=0, le=1440, decimal_places=3)]
Operators = Annotated[int, Field(gt=0, le=2000)]


class Station(Model):
    name: Short
    operators: Operators
    smv: SMV


class Plan(Model):
    kind: Literal["Plan shift"]
    order: ID
    line: Annotated[int, Field(ge=0)]
    work_line: Short
    stage: Stage
    name: Short
    start: datetime
    end: datetime
    break_minutes: Annotated[int, Field(ge=0, le=1439)]
    operators: Operators
    smv: SMV
    stations: list[Station] = Field(default_factory=list, max_length=40)
    break_start: datetime | None = None
    target_efficiency: Annotated[Decimal, Field(gt=0, le=150, decimal_places=2)] = (
        Decimal(100)
    )
    replace: ID | None = None


class Downtime(Model):
    kind: Literal["Log downtime"]
    shift: ID
    start: datetime
    end: datetime
    reason: Literal["Machine", "Material", "Power", "Changeover", "Quality", "Other"]
    note: Short
    station: Short | None = None


class OpenRework(Model):
    kind: Literal["Open rework"]
    barcode: str = Field(pattern=r"^MPB-[1-9][0-9]{0,11}$")
    defect: Short
    pieces: Qty
    note: Short


class Repair(Model):
    kind: Literal["Complete rework"]
    barcode: str = Field(pattern=r"^MPB-[1-9][0-9]{0,11}$")
    worker: ID
    minutes: Annotated[int, Field(gt=0, le=1440)]
    note: Short


def local_now():
    return datetime.now(DHAKA).replace(tzinfo=None)


def interval(start, end):
    require(
        all(
            value.tzinfo is None and not value.second and not value.microsecond
            for value in (start, end)
        ),
        "Enter local Dhaka date and time to the minute",
    )
    minutes = int((end - start).total_seconds() / 60)
    require(
        0 < minutes <= 1440, "Enter a period of up to 24 hours with end after start"
    )
    return (
        minutes,
        start.isoformat(timespec="minutes"),
        end.isoformat(timespec="minutes"),
    )


def active_plans(c, order_ids=None):
    import floor

    query = select(floor.records.c.id, floor.records.c.body).where(
        floor.records.c.kind == "Shift plan"
    )
    if order_ids is not None:
        query = query.where(floor.records.c.body["order"].as_integer().in_(order_ids))
    rows = [
        dict(body, id=ident)
        for ident, body in c.execute(query.order_by(floor.records.c.id))
    ]
    replaced = {row["replace"] for row in rows if row.get("replace")}
    return [row for row in rows if row["id"] not in replaced]


def save(c, user, data):
    import floor

    user.allow(floor.can_plan(user))
    duration, start, end = interval(data.start, data.end)
    body = data.model_dump(mode="json", exclude={"kind"}) | {"start": start, "end": end}
    if isinstance(data, Plan):
        _, _, factory = floor.subject(c, user, data.order, data.line)
        key = floor.scope(data.order, data.line)
        jobs = floor.history(c, "Allocation", key)
        name = next(
            (
                job["work_line"]
                for job in jobs
                if job["work_line"].casefold() == data.work_line.casefold()
            ),
            None,
        )
        require(name, "Choose a production line already allocated to this PO")
        require(
            data.break_minutes < duration,
            "Break minutes must be shorter than the shift",
        )
        if data.break_start is not None:
            pause_end = data.break_start + timedelta(minutes=data.break_minutes)
            _, pause, _ = interval(data.break_start, pause_end)
            require(
                data.start <= data.break_start < pause_end <= data.end,
                "The planned break must fall inside the shift",
            )
            body["break_start"] = pause
        if data.stations:
            require(
                len({station.name.casefold() for station in data.stations})
                == len(data.stations),
                "Station names must be unique within the shift",
            )
            require(
                sum(station.operators for station in data.stations) == data.operators,
                "Station operators must add up to planned operators",
            )
            require(
                sum(station.smv for station in data.stations) == data.smv,
                "Station SMVs must add up to the shift SMV",
            )
        plans = active_plans(c)
        if data.replace:
            old = next((row for row in plans if row["id"] == data.replace), None)
            require(
                old and (old["order"], old["line"]) == (data.order, data.line),
                "Choose the current plan on this PO line",
            )
            require(
                not floor.history(c, "Shift downtime", data.replace)
                and not scan_events(c, [data.replace]),
                "Shift plans with recorded activity are locked",
            )
        require(
            not any(
                row["id"] != data.replace
                and row["stage"] == data.stage
                and row["work_line"].casefold() == name.casefold()
                and floor.canonical_factory(c, row["factory"]) == factory
                and row["start"] < end
                and start < row["end"]
                for row in plans
            ),
            "This factory line and operation already have an overlapping shift",
        )
        return floor.append(
            c,
            user,
            "Shift plan",
            key,
            body
            | {
                "work_line": name,
                "factory": factory,
                "minutes": duration,
            },
        )

    plan = floor.get(c, "Shift plan", data.shift)
    floor.subject(c, user, plan["order"], plan["line"])
    require(
        any(row["id"] == data.shift for row in active_plans(c, [plan["order"]])),
        "Choose the current shift plan",
    )
    require(
        plan["start"] <= start < end <= plan["end"] and data.end <= local_now(),
        "Downtime must have ended and fall inside the chosen shift",
    )
    if data.station:
        require(
            any(
                station["name"] == data.station for station in plan.get("stations", [])
            ),
            "Choose a station in this shift",
        )
    if plan.get("break_start"):
        pause = datetime.fromisoformat(plan["break_start"])
        require(
            data.end <= pause
            or data.start >= pause + timedelta(minutes=plan["break_minutes"]),
            "Downtime cannot overlap the scheduled break",
        )
    previous = floor.history(c, "Shift downtime", data.shift)
    require(
        not any(row["start"] < end and start < row["end"] for row in previous),
        "Downtime overlaps an existing stop",
    )
    require(
        sum(row["minutes"] for row in previous) + duration
        <= plan["minutes"] - plan["break_minutes"],
        "Downtime exceeds the shift's available minutes",
    )
    return floor.append(
        c, user, "Shift downtime", data.shift, body | {"minutes": duration}
    )


def for_scan(c, job, stage, shift, completed_at):
    when = local_now()
    stamp = when.isoformat(timespec="minutes")
    options = [
        row
        for row in active_plans(c, [job["order"]])
        if row["line"] == job["line"]
        and row["work_line"].casefold() == job["work_line"].casefold()
        and row["stage"] == stage
        and row["start"] <= stamp
    ]
    if shift is not None:
        plan = next((row for row in options if row["id"] == shift), None)
        require(plan, "Choose a started shift for this PO, line and operation")
        if completed_at is not None:
            _, completed, _ = interval(
                completed_at, completed_at + timedelta(minutes=1)
            )
            require(
                plan["start"] <= completed < plan["end"] and completed_at <= when,
                "Completion must be in the selected shift and no later than now",
            )
    else:
        require(completed_at is None, "Select a shift to record the completion time")
        require(
            not any(row["end"][:10] >= stamp[:10] for row in options),
            "Select a shift for the planned production operation",
        )


def scan_events(c, shifts, *, rework=False):
    import floor

    if not shifts:
        return []
    table = floor.records
    key = "rework_shift" if rework else "shift"
    query = (
        select(table.c.body)
        .where(
            table.c.kind == "Bundle event", table.c.body[key].as_integer().in_(shifts)
        )
        .order_by(table.c.id)
    )
    return list(c.scalars(query))


def rework_state(events):
    ticket = None
    for row in events:
        if row.get("rework_action") == "Open":
            ticket = dict(row, status="Awaiting repair")
        elif ticket and row.get("rework") == ticket["id"]:
            ticket["status"] = {
                "Repair": "Awaiting QA",
                "Pass": "Cleared",
                "Hold": "Awaiting repair",
            }[row["rework_action"]]
    return ticket


def save_rework(c, user, data, bundle, job, factory):
    import floor

    ticket = bundle["rework"]
    if isinstance(data, OpenRework):
        user.allow(user.permits("QA"))
        require(
            bundle["qc_hold"] and (not ticket or ticket["status"] == "Cleared"),
            "Open rework only for a held bundle without an active ticket",
        )
        require(
            data.pieces <= bundle["quantity"],
            "Rework pieces exceed the bundle quantity",
        )
        sewing = next(
            (event for event in bundle["events"] if event["stage"] == "Sewing"), {}
        )
        extra = {
            "rework_action": "Open",
            "rework_shift": sewing.get("shift"),
            "pieces": data.pieces,
        }
    else:
        user.allow(floor.can_plan(user))
        require(
            ticket and ticket["status"] == "Awaiting repair",
            "Choose a rework ticket awaiting repair",
        )
        worker = floor.get(c, "Worker", data.worker)
        require(
            floor.canonical_factory(c, worker["factory"]) == factory,
            "Choose an operator from this factory",
        )
        extra = {
            "rework_action": "Repair",
            "rework": ticket["id"],
            "rework_shift": ticket["rework_shift"],
            "repair_worker": data.worker,
            "repair_minutes": data.minutes,
        }
    return floor.append(
        c,
        user,
        "Bundle event",
        bundle["id"],
        {
            **data.model_dump(mode="json", exclude={"kind", "worker", "minutes"}),
            **extra,
            "stage": "Rework",
            "result": extra["rework_action"],
            "day": local_now().date().isoformat(),
            "work_line": job["work_line"],
        },
    )


def summaries(c, plans):
    import floor

    ids = [plan["id"] for plan in plans]
    stops = floor.groups(c, ("Shift downtime",), ids)
    actual = Counter()
    minutes = Counter()
    scans = defaultdict(list)
    for event in scan_events(c, ids):
        scans[event["shift"]].append(event)
        actual[event["shift"]] += event["quantity"]
        minutes[event["shift"]] += event["minutes"]
    rework_pieces = Counter()
    repair_minutes = Counter()
    cleared = Counter()
    for event in scan_events(c, ids, rework=True):
        ident = event["rework_shift"]
        if event["rework_action"] == "Open":
            rework_pieces[ident] += event["pieces"]
        elif event["rework_action"] == "Repair":
            repair_minutes[ident] += event["repair_minutes"]
        elif event["rework_action"] == "Pass":
            cleared[ident] += event["pieces"]
    rows = []
    when = local_now()
    stamp = when.isoformat(timespec="minutes")
    for plan in plans:
        ident = plan["id"]
        smv = Decimal(plan["smv"])
        run = plan["minutes"] - plan["break_minutes"]
        stopped = sum(row["minutes"] for row in stops[ident])
        capacity, balance = line_balance.balance(plan, stops[ident])
        hours, unallocated = line_balance.slots(
            plan, stops[ident], scans[ident], capacity, when
        )
        shortfall = min(
            (
                row
                for row in hours
                if row["variance"] is not None and row["variance"] < 0
            ),
            key=lambda row: row["variance"],
            default=None,
        )
        earned = actual[ident] * smv
        rows.append(
            dict(
                plan,
                started=plan["start"] <= stamp,
                target=int(run * capacity),
                adjusted_target=int((run - stopped) * capacity),
                actual=actual[ident],
                variance=actual[ident] - int(run * capacity),
                work_minutes=minutes[ident],
                earned_minutes=str(earned),
                efficiency=round(float(earned * 100 / minutes[ident]), 2)
                if minutes[ident]
                else None,
                downtime_minutes=stopped,
                downtime=stops[ident],
                balance=balance,
                hours=hours,
                unallocated=unallocated,
                shortfall=shortfall,
                rework_pieces=rework_pieces[ident],
                cleared_pieces=cleared[ident],
                rework_minutes=repair_minutes[ident],
            )
        )
    return rows


def report(c, orders, start, end, *, hourly=False):
    by_id = {order["id"]: order for order in orders}
    plans = [
        plan for plan in active_plans(c, by_id) if start <= plan["start"][:10] <= end
    ]
    rows = []
    links = []
    for shift in summaries(c, plans):
        identity = {
            "PO": by_id[shift["order"]]["ref"],
            "Factory": shift["factory"],
            "Line": shift["work_line"],
            "Operation": shift["stage"],
            "Shift": shift["name"],
        }
        link = (shift["order"], shift["line"])
        if hourly:
            for hour in shift["hours"]:
                rows.append(
                    identity
                    | {
                        "Start (Dhaka)": hour["start"].replace("T", " "),
                        "End (Dhaka)": hour["end"].replace("T", " "),
                        "Target": hour["target"],
                        "Adjusted target": hour["adjusted_target"],
                        "Actual": hour["actual"],
                        "Variance": hour["variance"]
                        if hour["variance"] is not None
                        else "",
                        "Downtime min": hour["downtime_minutes"],
                        "Downtime reasons": hour["downtime_reasons"],
                        "Status": hour["status"],
                    }
                )
                links.append(link)
            if shift["unallocated"]:
                rows.append(
                    identity
                    | {
                        "Start (Dhaka)": "",
                        "End (Dhaka)": "",
                        "Target": "",
                        "Adjusted target": "",
                        "Actual": shift["unallocated"],
                        "Variance": "",
                        "Downtime min": "",
                        "Downtime reasons": "",
                        "Status": "Completion hour unavailable",
                    }
                )
                links.append(link)
            continue
        balance = shift["balance"]
        suggestion = balance["suggestion"]
        gap = shift["shortfall"]
        rows.append(
            identity
            | {
                "Start (Dhaka)": shift["start"].replace("T", " "),
                "End (Dhaka)": shift["end"].replace("T", " "),
                "SMV": shift["smv"],
                "Target": shift["target"],
                "Adjusted target": shift["adjusted_target"],
                "Actual": shift["actual"],
                "Variance": shift["variance"],
                "Earned min": shift["earned_minutes"],
                "Work min": shift["work_minutes"],
                "Efficiency %": shift["efficiency"]
                if shift["efficiency"] is not None
                else "",
                "Downtime min": shift["downtime_minutes"],
                "Rework pcs": shift["rework_pieces"],
                "Rework cleared": shift["cleared_pieces"],
                "Rework min": shift["rework_minutes"],
                "Downtime reasons": ", ".join(
                    dict.fromkeys(stop["reason"] for stop in shift["downtime"])
                ),
                "Capacity bottleneck": ", ".join(balance["bottlenecks"]),
                "Line balance %": balance["efficiency"]
                if balance["efficiency"] is not None
                else "",
                "Suggested move": (suggestion["from"] + " → " + suggestion["to"])
                if suggestion
                else "",
                "Largest hourly shortfall": (
                    f"{gap['start'].replace('T', ' ')} ({-gap['variance']} pcs)"
                    if gap
                    else ""
                ),
            }
        )
        links.append(link)
    return rows, links

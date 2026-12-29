"""Versioned operation standards, qualifications and bundle station movement."""

import json
from collections import Counter
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import select

from domain import Model, Short, require
from floor_sync import Barcode

ID = Annotated[int, Field(gt=0)]
Stage = Literal["Cutting", "Sewing", "Finishing", "Packing"]
SMV = Annotated[Decimal, Field(gt=0, le=1440, decimal_places=3)]
OperationCode = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,32}$")]


class Operation(Model):
    code: OperationCode
    name: Short
    machine: Short
    smv: SMV


class Bulletin(Model):
    kind: Literal["Draft bulletin", "Approve bulletin"]
    order: ID
    line: Annotated[int, Field(ge=0)]
    stage: Stage
    expected: ID | None = None
    operations: list[Operation] = Field(default_factory=list, max_length=40)


class Skill(Model):
    kind: Literal["Record operator skill"]
    worker: ID
    code: OperationCode
    machine: Short
    level: Literal["In training", "Qualified", "Trainer", "Revoked"]
    evidence: Short


class Move(Model):
    kind: Literal["Release to stations", "Complete station", "Cancel station release"]
    barcode: Barcode
    shift: ID
    code: OperationCode | None = None
    worker: ID | None = None
    completed_at: datetime | None = None


def bulletin_scope(po, item, stage):
    return json.dumps(
        [po["buyer"], item["style"].casefold(), stage], ensure_ascii=False
    )


def bulletin_state(c, po, item, stage):
    import floor

    rows = floor.history(c, "Operation bulletin", bulletin_scope(po, item, stage))
    latest = rows[-1] if rows else None
    versions = [row for row in reversed(rows) if row["status"] == "Approved"]
    return {
        "stage": stage,
        "latest": latest,
        "approved": versions[0] if versions else None,
        "versions": versions,
    }


def can_qualify(user):
    return not user.buyers and (user == "manager" or user.department == "Production")


def save_register(c, user, data):
    import floor

    if isinstance(data, Skill):
        user.allow(can_qualify(user))
        floor.get(c, "Worker", data.worker)
        body = data.model_dump(exclude={"kind"})
        body["code"] = data.code.upper()
        return floor.append(c, user, "Operator skill", data.worker, body)

    po, item, _ = floor.subject(c, user, data.order, data.line)
    latest = bulletin_state(c, po, item, data.stage)["latest"]
    if data.kind == "Draft bulletin":
        user.allow(floor.can_plan(user))
        operations = [
            op.model_dump(mode="json") | {"code": op.code.upper()}
            for op in data.operations
        ]
        require(operations, "Add at least one operation")
        require(
            len({op["code"] for op in operations}) == len(operations),
            "Operation codes must be unique",
        )
        require(
            len({op["name"].casefold() for op in operations}) == len(operations),
            "Station names must be unique",
        )
        require(
            sum(Decimal(op["smv"]) for op in operations) <= 1440,
            "Total SMV must be at most 1440",
        )
        status = "Draft"
    else:
        user.allow(user == "manager" or user.permits("QA"))
        require(latest and latest["status"] == "Draft", "Choose a draft to approve")
        require(
            not data.operations, "Approve the saved draft without changing operations"
        )
        operations = latest["operations"]
        status = "Approved"
    require(
        data.expected == (latest["id"] if latest else None),
        "Bulletin changed. Refresh first",
    )
    return floor.append(
        c,
        user,
        "Operation bulletin",
        bulletin_scope(po, item, data.stage),
        {
            "stage": data.stage,
            "style": item["style"],
            "status": status,
            "revision": latest["revision"]
            if status == "Approved"
            else (latest["revision"] + 1 if latest else 1),
            "source_order": data.order,
            "source_line": data.line,
            "previous": data.expected,
            "operations": operations,
        },
    )


def qualifications(c, worker_ids):
    import floor

    rows = floor.groups(c, ("Operator skill",), worker_ids)
    return {
        (ident, row["code"], row["machine"].casefold()): row
        for ident, records in rows.items()
        for row in records
    }


def qualified(skills, worker, operation):
    row = skills.get((worker, operation["code"], operation["machine"].casefold()))
    return bool(row and row["level"] in ("Qualified", "Trainer"))


def staffing(c, data, po, item, factory, plans, start, end):
    import floor

    state = bulletin_state(c, po, item, data.stage)
    approved = next(
        (row for row in state["versions"] if row["id"] == data.bulletin), None
    )
    require(
        approved and approved["id"] == data.bulletin,
        "Choose the approved bulletin for this buyer, style and stage",
    )
    operations = approved["operations"]
    require(
        set(data.staffing) == {op["code"] for op in operations},
        "Assign operators to every bulletin station",
    )
    workers = [worker for assigned in data.staffing.values() for worker in assigned]
    require(
        len(set(workers)) == len(workers) <= 2000,
        "Assign each operator to at most one station",
    )
    skills = qualifications(c, workers)
    stations = []
    for operation in operations:
        assigned = data.staffing[operation["code"]]
        require(assigned, "Assign at least one operator to every station")
        for worker in assigned:
            person = floor.get(c, "Worker", worker)
            require(
                floor.canonical_factory(c, person["factory"]) == factory,
                "Choose operators from this factory",
            )
            require(
                qualified(skills, worker, operation),
                f"Operator is not qualified for {operation['name']}",
            )
        stations.append(operation | {"operators": len(assigned), "workers": assigned})
    reserved = set(workers)
    require(
        not any(
            plan["id"] != data.replace
            and plan["start"] < end
            and start < plan["end"]
            and any(
                reserved.intersection(station.get("workers", []))
                for station in plan.get("stations", [])
            )
            for plan in plans
        ),
        "An operator is already assigned to an overlapping shift",
    )
    return {
        "stations": stations,
        "operators": len(workers),
        "smv": str(sum(Decimal(station["smv"]) for station in stations)),
        "bulletin_revision": approved["revision"],
    }


def route_fields(route, stage, action, held=False):
    return {
        "route_origin": route["origin"],
        "route_stage": stage,
        "route_action": action,
        "bulletin": route["bulletin"],
        "next_index": route["next_index"],
        "completed_at": route["last_completion"],
        "route_held": held,
    }


def route_state(events, stage):
    rows = [event for event in events if event.get("route_stage") == stage]
    if not rows or rows[-1]["route_action"] in ("Cancelled", "Output", "Retired", "Rejected"):
        return None
    latest = rows[-1]
    return {
        "origin": latest["route_origin"],
        "bulletin": latest["bulletin"],
        "next_index": latest["next_index"],
        "last_completion": latest.get("completed_at"),
    }


def save_move(c, user, data, bundle, job, item, *, wip_at=None):
    import floor
    import shift_ops
    import traceability

    stage = bundle["next"]
    require(
        stage in ("Cutting", "Sewing", "Finishing", "Packing"),
        "Bundle is not at a production stage",
    )
    plan = shift_ops.for_scan(c, job, stage, data.shift, data.completed_at)
    require(plan.get("bulletin"), "Choose a shift linked to an operation bulletin")
    route = bundle["route"]
    if data.kind == "Release to stations":
        require(
            not route and not data.code and not data.worker and not data.completed_at,
            "Bundle already has station WIP or invalid release fields",
        )
        origin, index, action = plan["id"], 0, "Released"
    else:
        require(
            route and route["bulletin"] == plan["bulletin"],
            "Use the same bulletin revision to continue this bundle",
        )
        origin, index = route["origin"], route["next_index"]
        if data.kind == "Complete station":
            require(index < len(plan["stations"]), "All stations are already complete")
            operation = plan["stations"][index]
            require(
                data.code and data.code.upper() == operation["code"],
                "Complete the next station in bulletin order",
            )
            require(
                data.worker in operation["workers"]
                and qualified(qualifications(c, [data.worker]), data.worker, operation),
                "Choose a qualified operator assigned to this station",
            )
            completed_at = data.completed_at or shift_ops.local_now().replace(
                second=0, microsecond=0
            )
            shift_ops.for_scan(c, job, stage, plan["id"], completed_at)
            require(
                not bundle["last_completion"]
                or completed_at >= datetime.fromisoformat(bundle["last_completion"]),
                "Completion time cannot precede the previous station",
            )
            index += 1
            action = "Completed"
        else:
            require(
                not index
                and not bundle["qc_hold"]
                and route["origin"] == plan["id"]
                and not data.code
                and not data.worker
                and not data.completed_at,
                "Only an unstarted, unheld release can be cancelled on its original shift",
            )
            action = "Cancelled"
    if action != "Cancelled":
        require(not bundle["qc_hold"], "Bundle is on QC hold")
        require(not item["productionHold"], item["productionHold"])
        if bundle.get("lay"):
            lay = floor.get(c, "Cutting lay", bundle["lay"])
            require(
                not traceability.held_rolls(lay, traceability.roll_quality(c)),
                "Bundle uses a QC-held fabric roll",
            )
    return floor.append(
        c,
        user,
        "Bundle event",
        bundle["id"],
        {
            "stage": "Station WIP",
            "result": action,
            "day": floor.today(),
            "work_line": job["work_line"],
            "quantity": bundle["quantity"],
            "bulletin": plan["bulletin"],
            "route_stage": stage,
            "route_action": action,
            "route_origin": origin,
            "next_index": index,
            "station_shift": plan["id"],
            "station_code": data.code.upper() if data.code else None,
            "station_worker": data.worker,
            "wip_at": wip_at,
            "completed_at": completed_at.isoformat(timespec="minutes")
            if action == "Completed"
            else None,
        },
    )


def finalize(c, plan, route, worker, completed):
    if not route and not (plan and plan.get("bulletin")):
        return {}
    require(
        plan
        and route
        and plan.get("bulletin") == route["bulletin"]
        and route["next_index"] == len(plan["stations"]),
        "Complete all bulletin stations before recording output",
    )
    finish = plan["stations"][-1]
    require(
        worker in finish["workers"]
        and qualified(qualifications(c, [worker]), worker, finish),
        "Choose a qualified operator assigned to the last station",
    )
    require(
        completed and completed >= datetime.fromisoformat(route["last_completion"]),
        "Enter the output completion time at or after the last station",
    )
    return {
        "route_stage": plan["stage"],
        "route_action": "Output",
        "route_origin": route["origin"],
        "bulletin": route["bulletin"],
        "next_index": route["next_index"],
    }


def has_station_activity(c, shift):
    import floor

    table = floor.records
    return (
        c.scalar(
            select(table.c.id)
            .where(
                table.c.kind == "Bundle event",
                table.c.body["station_shift"].as_integer() == shift,
            )
            .limit(1)
        )
        is not None
    )


def wip(c, ids):
    import floor

    if not ids:
        return Counter(), Counter(), Counter(), set()
    table = floor.records
    rows = c.execute(
        select(table.c.scope, table.c.body)
        .where(
            table.c.kind == "Bundle event",
            table.c.body["route_origin"].as_integer().in_(ids)
            | table.c.body["station_shift"].as_integer().in_(ids),
        )
        .order_by(table.c.id)
    )
    latest = {}
    completed = Counter()
    activity = set()
    for bundle, row in rows:
        latest[bundle, row["route_stage"]] = row
        activity.update((row["route_origin"], row.get("station_shift")))
        if row["route_action"] == "Completed":
            completed[row["station_shift"], row["station_code"]] += row["quantity"]
    pending = Counter()
    held = Counter()
    for row in latest.values():
        if row["route_action"] in ("Released", "Completed", "Carried"):
            key = row["route_origin"], row["next_index"]
            pending[key] += row["quantity"]
            if row.get("route_held"):
                held[key] += row["quantity"]
    return pending, held, completed, activity


def report_rows(shift, identity):
    return [
        identity
        | {
            "Bulletin revision": shift["bulletin_revision"],
            "Station": station["name"],
            "Operation code": station["code"],
            "Machine": station["machine"],
            "SMV": station["smv"],
            "Assigned operators": station["operators"],
            "Capacity pcs/hour": station["pieces_per_hour"],
            "WIP pcs": station["wip"],
            "QC hold pcs": station["held_wip"],
            "Station completions": station["completed"],
            "Line stop min": station["downtime_minutes"],
            "Bottleneck": "Capacity"
            if station["name"] in shift["balance"]["bottlenecks"]
            else "",
        }
        for station in shift["balance"]["stations"]
    ] + [
        identity
        | {
            "Bulletin revision": shift["bulletin_revision"],
            "Station": "Ready for output",
            "Operation code": "",
            "Machine": "",
            "SMV": "",
            "Assigned operators": "",
            "Capacity pcs/hour": "",
            "WIP pcs": shift["ready_for_output"],
            "QC hold pcs": shift["held_ready"],
            "Station completions": "",
            "Line stop min": "",
            "Bottleneck": "",
        }
    ]

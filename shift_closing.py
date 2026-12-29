"""Reconcile physical shift counts against the station movement ledger."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field

import shift_ops
from domain import DHAKA, Model, Short, require
from floor_sync import Barcode

Pieces = Annotated[int, Field(strict=True, ge=0)]
RECORD = "Shift closing"
MOVEMENTS = {"Released": "received", "Cancelled": "returned",
             "Output": "transferred", "Rejected": "rejected"}
FIELDS = {
    "opening": "Opening WIP", "received": "Received", "transferred": "Transferred out",
    "returned": "Returned", "rejected": "Rejected", "closing": "Closing WIP",
    "held": "Closing QC hold",
}


class Counts(Model):
    opening: Pieces
    received: Pieces
    transferred: Pieces
    returned: Pieces
    rejected: Pieces
    closing: Pieces
    held: Pieces


class Count(Model):
    kind: Literal["Record shift count"]
    shift: shift_ops.ID
    revision: Pieces
    observed: Counts
    note: Short


class Close(Model):
    kind: Literal["Close shift"]
    shift: shift_ops.ID
    revision: Pieces
    expected: dict[str, int] = Field(max_length=7)
    note: Short


class Reject(Model):
    kind: Literal["Reject held bundle"]
    barcode: Barcode
    shift: shift_ops.ID
    completed_at: datetime
    note: Short


def can_close(user):
    return user == "manager" or user == "reviewer"


def balance(counts):
    return (counts["opening"] + counts["received"] - counts["transferred"]
            - counts["returned"] - counts["rejected"])


def event_time(event, plans):
    action = event["route_action"]
    if action in ("Completed", "Output", "Rejected") and event.get("completed_at"):
        return datetime.fromisoformat(event["completed_at"])
    when = (datetime.fromisoformat(event["wip_at"]) if event.get("wip_at") else
            datetime.fromisoformat(event["at"]).astimezone(DHAKA).replace(tzinfo=None))
    if action in ("Released", "Cancelled") and (plan := plans.get(event.get("station_shift"))):
        # Releases and returns without a scan time are credited inside their assigned shift.
        start = datetime.fromisoformat(plan["start"])
        end = datetime.fromisoformat(plan["end"])
        return min(max(when, start), end - timedelta(microseconds=1))
    return when


def snapshot(plan, events):
    start, end = (datetime.fromisoformat(plan[field]) for field in ("start", "end"))
    totals = dict.fromkeys(FIELDS, 0)
    before = Counter()
    latest = {}
    for ident, event, when in events:
        if when >= end:
            continue
        action = event["route_action"]
        if action in MOVEMENTS:
            target = before if when < start else totals
            target[MOVEMENTS[action]] += event["quantity"]
        latest[ident] = event
    totals["opening"] = before["received"] - before["transferred"] - before["returned"] - before["rejected"]
    totals["closing"] = balance(totals)
    totals["held"] = sum(
        row["quantity"] for row in latest.values()
        if row["route_action"] in ("Released", "Completed", "Carried") and row.get("route_held")
    )
    return totals


def line_events(c, plans):
    import floor

    keys = {floor.scope(plan["order"], plan["line"]) for plan in plans}
    jobs = [job for key in keys for job in floor.history(c, "Allocation", key)]
    bundles = floor.groups(c, ("Bundle",), [job["id"] for job in jobs])
    events = floor.groups(c, ("Bundle event",), [row["id"] for group in bundles.values() for row in group])
    shifts = {plan["id"]: plan for plan in shift_ops.active_plans(c, {plan["order"] for plan in plans})}
    result = defaultdict(list)
    for job in jobs:
        for bundle in bundles[job["id"]]:
            for event in events[bundle["id"]]:
                if event.get("route_action"):
                    key = job["order"], job["line"], job["work_line"].casefold(), event["route_stage"]
                    result[key].append((bundle["id"], event, event_time(event, shifts)))
    return result


def review(plan, events, entries):
    key = plan["order"], plan["line"], plan["work_line"].casefold(), plan["stage"]
    expected = snapshot(plan, events[key])
    current = entries[-1] if entries else None
    if current:
        observed = current["observed"]
        differences = {field: observed[field] - expected[field] for field in FIELDS}
        variance = any(differences.values()) or balance(observed) != observed["closing"]
        if current.get("closed"):
            status = ("Needs recheck" if expected != current["expected"] else
                      "Closed with variance" if current["variance"] else "Closed")
        else:
            status = "Needs review" if variance else "Count recorded"
    else:
        observed, differences, variance = None, {}, False
        status = "Awaiting count"
    return {
        "expected": expected, "observed": observed, "differences": differences,
        "variance": variance, "status": status, "revision": current["id"] if current else 0,
        "last": current, "ended": datetime.fromisoformat(plan["end"]) <= shift_ops.local_now(),
    }


def views(c, plans):
    import floor

    plans = [plan for plan in plans if plan.get("bulletin")]
    if not plans:
        return {}
    entries = floor.groups(c, (RECORD,), [plan["id"] for plan in plans])
    events = line_events(c, plans)
    return {plan["id"]: review(plan, events, entries[plan["id"]]) for plan in plans}


def save(c, user, data):
    import floor

    user.allow(can_close(user) if isinstance(data, Close) else floor.can_plan(user))
    plan = floor.get(c, "Shift plan", data.shift)
    floor.subject(c, user, plan["order"], plan["line"])
    require(plan.get("bulletin"), "Use a bulletin-linked shift with station movement tracking")
    require(
        any(row["id"] == data.shift for row in shift_ops.active_plans(c, [plan["order"]])),
        "Choose the current shift plan",
    )
    state = views(c, [plan])[data.shift]
    require(state["ended"], "Record closing counts after the shift ends")
    if state["revision"] != data.revision:
        raise RuntimeError("The closing count changed. Refresh the shift before continuing.")
    require(state["status"] not in ("Closed", "Closed with variance"), "This shift is already closed")
    body = {"note": data.note, "expected": state["expected"]}
    if isinstance(data, Count):
        observed = data.observed.model_dump()
        require(observed["held"] <= observed["closing"], "Held pieces cannot exceed physical closing WIP")
        body["observed"] = observed
    else:
        require(state["observed"] is not None, "Record the physical count before closing the shift")
        require(state["status"] != "Needs recheck", "Record an updated count before closing again")
        if data.expected != state["expected"]:
            raise RuntimeError("Movement totals changed during review. Refresh the shift and review again.")
        body.update(closed=True, observed=state["observed"], variance=state["variance"],
                    count_revision=state["revision"])
    return floor.append(c, user, RECORD, data.shift, body)


def report(c, orders, start, end):
    by_id = {order["id"]: order for order in orders}
    plans = [
        plan for plan in shift_ops.active_plans(c, by_id)
        if plan.get("bulletin") and start <= plan["start"][:10] <= end
    ]
    states = views(c, plans)
    rows = []
    links = []
    for plan in plans:
        state = states[plan["id"]]
        last = state["last"] or {}
        identity = {
            "PO": by_id[plan["order"]]["ref"], "Factory": plan["factory"], "Line": plan["work_line"],
            "Operation": plan["stage"], "Shift": plan["name"], "Shift end (Dhaka)": plan["end"].replace("T", " "),
            "Status": state["status"] if state["ended"] else "In progress",
        }
        for field, label in FIELDS.items():
            rows.append(identity | {
                "Measure": label, "System": state["expected"][field],
                "Counted": state["observed"][field] if state["observed"] else "",
                "Variance": state["differences"].get(field, ""),
                "Recorded by": last.get("by", ""), "Note": last.get("note", ""),
            })
            links.append((plan["order"], plan["line"]))
        if state["observed"] and (gap := state["observed"]["closing"] - balance(state["observed"])):
            rows.append(identity | {
                "Measure": "Physical count balance", "System": 0, "Counted": gap, "Variance": gap,
                "Recorded by": last["by"], "Note": last["note"],
            })
            links.append((plan["order"], plan["line"]))
    return rows, links

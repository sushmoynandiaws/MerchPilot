"""Per-account receipts and optimistic checks for replaying floor operations."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import UUID4, Field
from sqlalchemy import String, cast, select

from domain import Model, Short, require

OFFICIAL = r"MPB-[1-9][0-9]{0,11}"
TEMPORARY = r"9[0-9]{23}"
BARCODE = rf"^(?:{OFFICIAL}|{TEMPORARY})$"
Barcode = Annotated[str, Field(pattern=BARCODE)]

KINDS = {
    "Scan output",
    "Release to stations",
    "Complete station",
    "Cancel station release",
    "Bundle QC",
    "Split bundle",
    "Merge bundles",
}


class Basis(Model):
    event: Annotated[int, Field(ge=0)] | None = None
    request: UUID4 | None = None


class Sync(Model):
    request: UUID4
    login: Short
    temporary_labels: bool = False
    occurred_at: datetime | None = None
    basis: dict[Barcode, Basis] = Field(min_length=1, max_length=2)


class Decision(Model):
    action: Literal["Keep recorded state", "Apply pending action"]
    note: Short
    events: dict[Barcode, Annotated[int, Field(ge=0)]] = Field(min_length=1, max_length=2)


CONFLICT = "Floor sync conflict"
DECISION = "Floor sync decision"


def needs_qa(data):
    return data.kind == "Bundle QC" or (
        data.kind == "Split bundle" and data.hold_remainder
    )


def can_review(user):
    return user == "manager" or user == "reviewer" or user.permits("QA")


def can_apply(user, data):
    import floor

    return user.permits("QA") if needs_qa(data) else floor.can_plan(user)


def receipt(c, user, request: UUID):
    import floor

    rows = floor.history(c, "Floor sync receipt", f"{user.login}/{request}")
    return rows[0] if rows else None


def temporary_code(request, index):
    serial = int(request.hex[:18], 16)
    return f"9{serial:022d}{index}"


def resolve(c, barcode):
    import floor

    if barcode.startswith("MPB-"):
        return barcode
    rows = floor.history(c, "Floor barcode alias", barcode)
    if not rows:
        raise LookupError("Temporary label has not synced in this workspace")
    return rows[0]["barcode"]


def checkpoint(c, user, barcode):
    import floor

    bundle, _, _, _ = floor.bundle_context(c, user, int(barcode[4:]))
    return last_event(bundle)["id"]


def last_event(bundle):
    return bundle["events"][-1] if bundle["events"] else {"id": 0}


def submit(c, user, body):
    import floor
    import ledger
    import shift_ops

    sync, data = body.sync, body.data
    if sync is None:
        if hasattr(data, "barcode"):
            codes = {"barcode": resolve(c, data.barcode)}
            if data.kind == "Merge bundles":
                codes["other"] = resolve(c, data.other)
            data = data.model_copy(update=codes)
        return floor.save(c, user, data), False, False
    user.allow(sync.login == user.login)
    require(data.kind in KINDS, "This floor operation requires an online session")
    user.allow(can_apply(user, data))
    when = sync.occurred_at
    if when is not None:
        require(
            data.kind in ("Bundle QC", "Split bundle", "Merge bundles", "Release to stations", "Cancel station release")
            and when.tzinfo is None and not when.second and not when.microsecond
            and when <= shift_ops.local_now(),
            "Use the device's local Dhaka scan time no later than now",
        )
    barcodes = {data.barcode}
    if data.kind == "Merge bundles":
        barcodes.add(data.other)
    require(
        barcodes == sync.basis.keys(),
        "Supply the scanned state of each affected barcode",
    )
    _, closed = ledger.lock(c)
    official = {barcode: resolve(c, barcode) for barcode in barcodes}
    contexts = {
        barcode: floor.bundle_context(c, user, int(code[4:]))
        for barcode, code in official.items()
    }
    job = contexts[data.barcode][1]
    scope = floor.scope(job["order"], job["line"])
    require(
        all(other["id"] == job["id"] for _, other, _, _ in contexts.values()),
        "Choose bundles from the same allocation",
    )
    request = body.model_dump(mode="json")
    saved = receipt(c, user, sync.request)
    if saved:
        require_same_request(request, saved["request_body"])
        return saved["result"], True, False

    require(
        not sync.temporary_labels or data.kind in ("Split bundle", "Merge bundles"),
        "Only split and merge produce temporary labels",
    )

    key = f"{sync.login}/{sync.request}"
    conflicts = floor.history(c, CONFLICT, key)
    if conflicts:
        conflict = conflicts[0]
        require_same_request(request, conflict["request_body"])
        return pending(conflict["id"], conflict["detail"]), True, True

    expected_events = {}
    for barcode, base in sync.basis.items():
        require(
            (base.event is None) != (base.request is None),
            "Supply one scanned state reference for each barcode",
        )
        expected = base.event
        if base.request:
            parent = receipt(c, user, base.request)
            if not parent or barcode not in parent["events"]:
                raise RuntimeError(
                    f"An earlier operation for {barcode} is pending or missing"
                )
            expected = parent["events"][barcode]
        expected_events[barcode] = expected
    changed = [
        barcode for barcode, (bundle, _, _, _) in contexts.items()
        if last_event(bundle)["id"] != expected_events[barcode]
    ]
    if changed:
        detail = f"{', '.join(sorted(changed))} changed since it was scanned. Supervisor review required."
        conflict = floor.append(c, user, CONFLICT, key, {
            "order_line": scope,
            "request_body": request,
            "expected_events": expected_events,
            "detail": detail,
        })
        return pending(conflict["id"], detail), False, True

    return save_operation(c, user, body, official, closed), False, False


def require_same_request(request, original):
    # Receipts from before temporary labels omit this optional flag.
    original["sync"].setdefault("temporary_labels", False)
    original["sync"].setdefault("occurred_at", None)
    if request != original:
        raise RuntimeError("This sync request already belongs to a different operation")


def pending(ident, detail):
    return {"conflict_id": ident, "detail": detail}


def save_operation(c, user, body, official, closed):
    import floor

    sync, data = body.sync, body.data
    labels = []
    if sync.temporary_labels:
        labels = [
            temporary_code(sync.request, index)
            for index in range(1, 3 if data.kind == "Split bundle" else 2)
        ]
        if any(floor.history(c, "Floor barcode alias", label) for label in labels):
            raise RuntimeError("This temporary label is already assigned")
    codes = {"barcode": official[data.barcode]}
    if data.kind == "Merge bundles":
        codes["other"] = official[data.other]
    saved = floor.save(
        c, user, data.model_copy(update=codes), closed=closed, temporary_labels=labels,
        wip_at=sync.occurred_at.isoformat(timespec="minutes") if sync.occurred_at else None,
    )
    events = {}
    for barcode, code in official.items():
        events[barcode] = events[code] = checkpoint(c, user, code)
    for temporary, replacement in zip(
        labels, saved.get("replacements", []) if labels else [], strict=True
    ):
        code = replacement["barcode"]
        floor.append(c, user, "Floor barcode alias", temporary, {"barcode": code})
        events[temporary] = events[code] = checkpoint(c, user, code)
    save_receipt(c, user, body, saved, events)
    return saved


def save_receipt(c, user, body, result, events):
    import floor

    floor.append(
        c,
        user,
        "Floor sync receipt",
        f"{body.sync.login}/{body.sync.request}",
        {
            "request_body": body.model_dump(mode="json"),
            "result": result,
            "events": events,
        },
    )


def review_state(c, user, conflict):
    import floor

    body = floor.Write.model_validate(conflict["request_body"])
    bundles = {}
    for barcode in body.sync.basis:
        code = resolve(c, barcode)
        bundle, _, _, _ = floor.bundle_context(c, user, int(code[4:]))
        bundles[barcode] = {
            field: bundle[field]
            for field in ("barcode", "quantity", "qc_hold", "next", "route", "superseded_by", "rejected")
        } | {"event": last_event(bundle)}
    return body, bundles


def list_conflicts(c, user, order, line):
    import floor

    user.allow(can_review(user))
    floor.subject(c, user, order, line)
    records = floor.records
    decision = records.alias()
    resolved = select(decision.c.id).where(
        decision.c.kind == DECISION, decision.c.scope == cast(records.c.id, String)
    ).exists()
    query = select(records.c.id, records.c.body).where(
        records.c.kind == CONFLICT,
        records.c.body["order_line"].as_string() == floor.scope(order, line),
        ~resolved,
    ).order_by(records.c.id).limit(100)
    result = []
    for ident, conflict in c.execute(query):
        body, bundles = review_state(c, user, conflict)
        result.append({
            "id": ident,
            "by": conflict["by"],
            "at": conflict["at"],
            "data": conflict["request_body"]["data"],
            "expected": conflict["expected_events"],
            "bundles": bundles,
            "can_keep": user == "manager" or user == "reviewer" or needs_qa(body.data),
            "can_apply": can_apply(user, body.data) and not any(
                bundle["superseded_by"] or bundle["rejected"] for bundle in bundles.values()
            ),
        })
    return result


def decide(c, user, ident, decision):
    import floor
    import ledger

    user.allow(can_review(user))
    _, closed = ledger.lock(c)
    conflict = floor.get(c, CONFLICT, ident)
    body, bundles = review_state(c, user, conflict)
    user.allow(user == "manager" or user == "reviewer" or needs_qa(body.data))
    request = decision.model_dump(mode="json")
    decided = floor.history(c, DECISION, ident)
    if decided:
        if decided[0]["decision"] != request:
            raise RuntimeError("This conflict was already resolved. Refresh the review queue.")
        return decided[0]
    if decision.events != {code: bundle["event"]["id"] for code, bundle in bundles.items()}:
        raise RuntimeError("The bundle changed during review. Refresh the queue and review again.")

    if decision.action == "Apply pending action":
        user.allow(can_apply(user, body.data))
        result = save_operation(
            c, user, body, {code: bundle["barcode"] for code, bundle in bundles.items()}, closed
        )
    else:
        result = {"kind": CONFLICT, "id": ident, "sync_discarded": True}
        save_receipt(c, user, body, result, {})
    return floor.append(c, user, DECISION, ident, {"decision": request, "result": result})

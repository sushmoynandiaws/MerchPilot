"""Bundle lineage changes preserve recorded output and retire original labels."""

from typing import Literal

from domain import Model, Qty, Short, require
from floor_sync import Barcode


class Split(Model):
    kind: Literal["Split bundle"]
    barcode: Barcode
    moving_pieces: Qty
    hold_remainder: bool = False
    note: Short


class Merge(Model):
    kind: Literal["Merge bundles"]
    barcode: Barcode
    other: Barcode
    note: Short


def eligible(bundle):
    return (
        not bundle["superseded_by"]
        and not bundle["rejected"]
        and bundle["next"]
        and not bundle["qc_hold"]
        and (not bundle["rework"] or bundle["rework"]["status"] == "Cleared")
    )


def checkpoint(bundle):
    route = bundle["route"]
    if route:
        route = route["origin"], route["bulletin"], route["next_index"]
    return (
        bundle["allocation"],
        bundle.get("lay"),
        bundle["next"],
        bundle["sewing_shift"],
        route,
    )


def save(c, user, data, bundle, job, temporary_labels=(), *, wip_at=None):
    import floor
    import industrial
    import traceability

    require(eligible(bundle), "Choose an active, unheld bundle before packing")
    if bundle.get("lay"):
        lay = floor.get(c, "Cutting lay", bundle["lay"])
        require(
            not traceability.held_rolls(lay, traceability.roll_quality(c)),
            "Bundle uses a QC-held fabric roll",
        )
    source = [bundle]
    if isinstance(data, Split):
        user.allow(user.permits("QA") if data.hold_remainder else floor.can_plan(user))
        require(
            data.moving_pieces < bundle["quantity"],
            "Leave at least one piece in the remainder",
        )
        portions = [
            (data.moving_pieces, False),
            (bundle["quantity"] - data.moving_pieces, data.hold_remainder),
        ]
    else:
        user.allow(floor.can_plan(user))
        require(data.other != data.barcode, "Select a different bundle")
        other, _, _, _ = floor.bundle_context(c, user, int(data.other[4:]))
        require(
            eligible(other) and checkpoint(other) == checkpoint(bundle),
            "Merge unheld bundles from the same allocation, cutting lay and checkpoint",
        )
        source.append(other)
        portions = [(bundle["quantity"] + other["quantity"], False)]

    latest = max(source, key=lambda row: row["last_completion"] or "")
    inherited = {
        "allocation": job["id"],
        "lay": bundle.get("lay"),
        "parents": [row["id"] for row in source],
        "done": bundle["done"],
        "last_completion": latest["last_completion"],
        "sewing_shift": bundle["sewing_shift"],
    }
    route = bundle["route"]
    if route:
        latest_route = max(
            source, key=lambda row: row["route"]["last_completion"] or ""
        )["route"]
        route = route | {"last_completion": latest_route["last_completion"]}
    replacements = []
    for index, (quantity, held) in enumerate(portions):
        alias = (
            {"temporary_barcode": temporary_labels[index]} if temporary_labels else {}
        )
        child = floor.append(
            c, user, "Bundle", job["id"], inherited | {"quantity": quantity} | alias
        )
        child_id = child["id"]
        if route:
            floor.append(
                c,
                user,
                "Bundle event",
                child_id,
                {
                    "stage": "Station WIP",
                    "result": "Carried",
                    "day": floor.today(),
                    "quantity": quantity,
                    "note": data.note,
                    "wip_at": wip_at,
                    **industrial.route_fields(route, bundle["next"], "Carried", held),
                },
            )
        if held:
            floor.append(
                c,
                user,
                "Bundle event",
                child_id,
                {
                    "stage": "Partial QC",
                    "result": "Hold",
                    "day": floor.today(),
                    "quantity": quantity,
                    "note": data.note,
                },
            )
        replacements.append(
            {
                "id": child_id,
                "barcode": f"MPB-{child_id}",
                "quantity": quantity,
                "qc_hold": held,
                **alias,
            }
        )
    ids = [child["id"] for child in replacements]
    for previous in source:
        previous_route = previous["route"]
        fields = (
            industrial.route_fields(previous_route, previous["next"], "Retired")
            if previous_route
            else {}
        )
        floor.append(
            c,
            user,
            "Bundle event",
            previous["id"],
            {
                "stage": "Bundle lineage",
                "result": data.kind,
                "day": floor.today(),
                "note": data.note,
                "superseded_by": ids,
                "wip_at": wip_at,
                **fields,
            },
        )
    return {"kind": data.kind, "id": bundle["id"], "replacements": replacements}

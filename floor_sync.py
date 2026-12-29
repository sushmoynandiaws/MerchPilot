"""Per-account receipts and optimistic checks for replaying floor operations."""

from typing import Annotated
from uuid import UUID

from pydantic import UUID4, Field

from domain import Model, Short, require

Barcode = Annotated[str, Field(pattern=r"^MPB-[1-9][0-9]{0,11}$")]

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
    basis: dict[Barcode, Basis] = Field(min_length=1, max_length=2)


def receipt(c, user, request: UUID):
    import floor

    rows = floor.history(c, "Floor sync receipt", f"{user.login}/{request}")
    return rows[0] if rows else None


def checkpoint(c, user, barcode):
    import floor

    bundle, _, _, _ = floor.bundle_context(c, user, int(barcode[4:]))
    return bundle["events"][-1]["id"] if bundle["events"] else 0


def submit(c, user, body):
    import floor
    import ledger

    sync, data = body.sync, body.data
    if sync is None:
        return floor.save(c, user, data), False
    user.allow(sync.login == user.login)
    require(data.kind in KINDS, "This floor operation requires an online session")
    barcodes = {data.barcode}
    if data.kind == "Merge bundles":
        barcodes.add(data.other)
    require(
        barcodes == sync.basis.keys(),
        "Supply the scanned state of each affected barcode",
    )
    _, closed = ledger.lock(c)
    current = {barcode: checkpoint(c, user, barcode) for barcode in barcodes}
    request = body.model_dump(mode="json")
    saved = receipt(c, user, sync.request)
    if saved:
        if request != saved["request_body"]:
            raise RuntimeError(
                "This sync request already belongs to a different operation"
            )
        return saved["result"], True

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
        if current[barcode] != expected:
            raise RuntimeError(
                f"{barcode} changed since it was scanned. Review the latest bundle before recording again"
            )

    saved = floor.save(c, user, data, closed=closed)
    floor.append(
        c,
        user,
        "Floor sync receipt",
        f"{user.login}/{sync.request}",
        {
            "request_body": request,
            "result": saved,
            "events": {barcode: checkpoint(c, user, barcode) for barcode in barcodes},
        },
    )
    return saved, False

"""Per-account receipts and optimistic checks for replaying floor operations."""

from typing import Annotated
from uuid import UUID

from pydantic import UUID4, Field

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
    basis: dict[Barcode, Basis] = Field(min_length=1, max_length=2)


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
    return bundle["events"][-1]["id"] if bundle["events"] else 0


def submit(c, user, body):
    import floor
    import ledger

    sync, data = body.sync, body.data
    if sync is None:
        if hasattr(data, "barcode"):
            codes = {"barcode": resolve(c, data.barcode)}
            if data.kind == "Merge bundles":
                codes["other"] = resolve(c, data.other)
            data = data.model_copy(update=codes)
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
    official = {barcode: resolve(c, barcode) for barcode in barcodes}
    current = {barcode: checkpoint(c, user, code) for barcode, code in official.items()}
    request = body.model_dump(mode="json")
    saved = receipt(c, user, sync.request)
    if saved:
        original = saved["request_body"]
        # Receipts from before temporary labels omit this optional flag.
        original["sync"].setdefault("temporary_labels", False)
        if request != original:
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

    labels = []
    if sync.temporary_labels:
        require(
            data.kind in ("Split bundle", "Merge bundles"),
            "Only split and merge produce temporary labels",
        )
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
        c, user, data.model_copy(update=codes), closed=closed, temporary_labels=labels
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
    floor.append(
        c,
        user,
        "Floor sync receipt",
        f"{user.login}/{sync.request}",
        {
            "request_body": request,
            "result": saved,
            "events": events,
        },
    )
    return saved, False

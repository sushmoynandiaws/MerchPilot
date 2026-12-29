"""Trace issued fabric through cutting lays and packed cartons."""

from collections import Counter, defaultdict
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import select

from domain import Model, Qty, Short, require
from warehouse import Warehouse


class RollInput(Model):
    issue: Annotated[int, Field(gt=0)]
    receipt: Annotated[int, Field(gt=0)]
    metres: Annotated[Decimal, Field(gt=0, le=100000, decimal_places=3)]
    quantity: Annotated[Decimal, Field(gt=0, le=100000, decimal_places=6)] | None = None


class Lay(Model):
    kind: Literal["Cutting lay"]
    order: Annotated[int, Field(gt=0)]
    line: Annotated[int, Field(ge=0)]
    reference: Short
    sizes: dict[Short, Qty] = Field(min_length=1, max_length=30)
    rolls: list[RollInput] = Field(min_length=1, max_length=100)


class CartonBundle(Model):
    carton: Annotated[int, Field(strict=True, ge=1, le=100000)]
    bundle: Annotated[int, Field(strict=True, gt=0)]
    pieces: Qty


def claims(c, *, length=False):
    import floor

    claimed = Counter()
    for lay in floor.history(c, "Cutting lay"):
        for roll in lay["rolls"]:
            key = roll["receipt"] if length else (roll["issue"], roll["receipt"])
            claimed[key] += Decimal(
                roll["metres"] if length else roll.get("quantity", roll["metres"])
            )
    return claimed


def inputs(c, order, line):
    import advanced

    procurement = advanced.all_rows(c)
    warehouse = Warehouse(procurement)
    reservations = {
        row["revision"]
        for row in procurement
        if row["kind"] == "Stock reservation"
        and (row["order"], row["line"]) == (order, line)
    }
    remaining = Counter()
    for row in procurement:
        if row["kind"] == "Material issue" and row["reservation"] in reservations:
            for allocation in warehouse.issued[row["revision"]]:
                lot = warehouse.lots[allocation["receipt"]]
                if lot.get("roll_id"):
                    remaining[row["revision"], lot["receipt"]] += Decimal(
                        allocation["quantity"]
                    )
        elif row["kind"] == "Material return":
            key = row["issue"], row["receipt"]
            if key in remaining:
                remaining[key] -= Decimal(row["quantity"])
    remaining.subtract(claims(c))
    length_used = claims(c, length=True)
    return [
        {
            "issue": issue,
            "receipt": receipt,
            **{
                field: warehouse.lots[receipt][field]
                for field in (
                    "roll_id",
                    "barcode",
                    "shade_lot",
                    "supplier",
                    "item",
                    "unit",
                )
            },
            "remaining": str(metres),
            "qc_status": warehouse.qc_status(receipt),
            "remaining_metres": str(
                Decimal(warehouse.lots[receipt]["length_m"]) - length_used[receipt]
            ),
        }
        for (issue, receipt), metres in remaining.items()
        if metres > 0
    ]


def lays(c, order, line):
    import floor

    return floor.history(c, "Cutting lay", floor.scope(order, line))


def roll_quality(c):
    import advanced

    rows = c.scalars(
        select(advanced.records.c.body)
        .where(
            advanced.records.c.body["kind"].as_string() == "Fabric roll QC",
        )
        .order_by(advanced.records.c.revision)
    )
    return {row["receipt"]: (row["result"], row["revision"]) for row in rows}


def save_lay(c, user, data):
    import export_docs
    import floor
    import merch
    import store as db

    user.allow(floor.can_plan(user))
    po, line, _ = floor.subject(c, user, data.order, data.line)
    row = db.read(c, data.order, lock=True)
    require(
        row.version == po["version"], "Order changed. Refresh before recording the lay"
    )
    require(not line["productionHold"], line["productionHold"])
    current = lays(c, data.order, data.line)
    if not current:
        rows = merch.history(c, f"O{data.order}-{data.line}")
        jobs = floor.history(c, "Allocation", floor.scope(data.order, data.line))
        require(
            not any(line["counts"].values())
            and not floor.groups(c, ("Bundle",), [job["id"] for job in jobs])
            and not export_docs.active_packs(rows),
            "Start traceability before creating bundles, recording production or packing this allocation",
        )
    require(
        not any(
            row["reference"].casefold() == data.reference.casefold() for row in current
        ),
        "Cutting lay reference is already used on this allocation",
    )
    totals = Counter()
    for lay in current:
        totals.update(lay["sizes"])
    totals.update(data.sizes)
    require(
        all(
            qty <= line["confirmed"].get("sizes", {}).get(size, 0)
            for size, qty in totals.items()
        ),
        "Cutting lays exceed the approved pieces by size",
    )
    available = {
        (roll["issue"], roll["receipt"]): roll
        for roll in inputs(c, data.order, data.line)
    }
    sources = []
    length = Counter()
    for roll in data.rolls:
        source = available.pop((roll.issue, roll.receipt), None)
        require(
            source and source["qc_status"] == "Pass",
            "Select passing roll issues from this allocation and enter their available metres once",
        )
        quantity = roll.metres if source["unit"] == "m" else roll.quantity
        length[roll.receipt] += roll.metres
        require(
            quantity
            and quantity <= Decimal(source["remaining"])
            and length[roll.receipt] <= Decimal(source["remaining_metres"]),
            "Usage exceeds the issued stock quantity or the roll's measured length",
        )
        if source["unit"] == "yd":
            require(
                abs(roll.metres - quantity * Decimal("0.9144")) <= Decimal(".01"),
                "Issued yards must agree with the measured metres",
            )
        sources.append(
            {
                **{
                    key: source[key]
                    for key in (
                        "issue",
                        "receipt",
                        "roll_id",
                        "barcode",
                        "shade_lot",
                        "supplier",
                        "item",
                        "unit",
                    )
                },
                "metres": str(roll.metres),
                "quantity": str(quantity),
            }
        )
    require(
        len({(r["supplier"], r["item"], r["shade_lot"]) for r in sources}) == 1,
        "A cutting lay must use one fabric and supplier shade lot",
    )
    row.body["lines"][data.line]["lay_sizes"] = dict(totals)
    db.save_floor_allocation(
        c,
        row,
        po["id"],
        data.line,
        user.actor,
        {
            "work_line": data.reference,
            "sizes": data.sizes,
        },
        event="cutting lay",
    )
    return floor.append(
        c,
        user,
        data.kind,
        floor.scope(po["id"], data.line),
        {
            "order": po["id"],
            "line": data.line,
            "reference": data.reference,
            "sizes": data.sizes,
            "rolls": sources,
            "shade_lot": sources[0]["shade_lot"],
        },
    )


def check_bundle(c, job, pieces, lay_id):
    import floor

    current = lays(c, job["order"], job["line"])
    if not current and lay_id is None:
        return
    lay = next((row for row in current if row["id"] == lay_id), None)
    require(lay, "Choose a cutting lay from this factory allocation")
    require(
        not held_rolls(lay, roll_quality(c)),
        "The cutting lay contains a QC-held fabric roll",
    )
    jobs = floor.history(c, "Allocation", floor.scope(job["order"], job["line"]))
    by_job = floor.groups(
        c, ("Bundle",), [row["id"] for row in jobs if row["size"] == job["size"]]
    )
    used = sum(
        bundle["quantity"]
        for rows in by_job.values()
        for bundle in rows
        if bundle.get("lay") == lay_id and not bundle.get("parents")
    )
    require(
        used + pieces <= lay["sizes"].get(job["size"], 0),
        "Bundle exceeds this cutting lay's pieces for the size",
    )


def held_rolls(lay, quality):
    return [
        roll["roll_id"]
        for roll in lay["rolls"]
        if quality.get(roll["receipt"], ("Pending", 0))[0] != "Pass"
    ]


def bundle_index(c, order, line):
    import floor

    jobs = floor.history(c, "Allocation", floor.scope(order, line))
    by_job = floor.groups(c, ("Bundle",), [job["id"] for job in jobs])
    events = floor.groups(
        c,
        ("Bundle event",),
        [bundle["id"] for group in by_job.values() for bundle in group],
    )
    return {
        bundle["id"]: dict(
            floor.bundle_state(bundle, events[bundle["id"]]), size=job["size"]
        )
        for job in jobs
        for bundle in by_job[job["id"]]
    }


def pack_links(c, order, line, cartons, links, other_packs):
    current = lays(c, order, line)
    if not current and not links:
        return
    require(current and links, "Assign a traced bundle to every carton")
    bundles = bundle_index(c, order, line)
    quality = roll_quality(c)
    by_lay = {lay["id"]: lay for lay in current}
    pieces = defaultdict(Counter)
    committed = Counter()
    for pack in other_packs:
        for link in pack.get("bundle_links", []):
            committed[link["bundle"]] += link["pieces"]
    seen = set()
    for link in links:
        require(
            (link.carton, link.bundle) not in seen,
            "Combine duplicate entries for this carton and bundle",
        )
        seen.add((link.carton, link.bundle))
        bundle = bundles.get(link.bundle)
        require(
            bundle and not bundle["superseded_by"] and not bundle["rejected"]
            and bundle.get("lay") in by_lay and not bundle["next"],
            "Choose a packed, traced bundle from this allocation",
        )
        require(
            not bundle["qc_hold"] and not held_rolls(by_lay[bundle["lay"]], quality),
            f"Carton {link.carton} includes a QC-held bundle or roll",
        )
        pieces[link.carton][bundle["size"]] += link.pieces
        committed[link.bundle] += link.pieces
        require(
            committed[link.bundle] <= bundle["quantity"],
            "Bundle pieces are already assigned to cartons",
        )
    require(
        len(pieces) == max(carton.last for carton in cartons),
        "Link bundle pieces to every carton",
    )
    for carton in cartons:
        for number in range(carton.first, carton.last + 1):
            require(
                pieces.get(number) == carton.sizes,
                f"Carton {number} bundle pieces must match its packing sizes",
            )


def pack_status(c, order, line, pack):
    current = lays(c, order, line)
    links = pack.get("bundle_links", []) if pack else []
    if not current or not links:
        return {"required": bool(current), "cartons": [], "evidence": {}}
    by_lay = {lay["id"]: lay for lay in current}
    bundles = bundle_index(c, order, line)
    quality = roll_quality(c)
    cartons = defaultdict(list)
    evidence = {"rolls": {}, "bundles": {}}
    for link in links:
        bundle = bundles[link["bundle"]]
        lay = by_lay[bundle["lay"]]
        hold = held_rolls(lay, quality)
        evidence["bundles"][str(bundle["id"])] = bundle["qc_revision"]
        for roll in lay["rolls"]:
            evidence["rolls"][str(roll["receipt"])] = quality.get(
                roll["receipt"], ("Pending", 0)
            )[1]
        cartons[link["carton"]].append(
            {
                **link,
                "barcode": bundle["barcode"],
                "size": bundle["size"],
                "lay": lay["reference"],
                "shade_lot": lay["shade_lot"],
                "rolls": [roll["roll_id"] for roll in lay["rolls"]],
                "roll_barcodes": [roll["barcode"] for roll in lay["rolls"]],
                "held_rolls": hold,
                "bundle_hold": bundle["qc_hold"],
            }
        )
    return {
        "required": True,
        "evidence": evidence,
        "cartons": [
            {
                "number": number,
                "held": any(b["held_rolls"] or b["bundle_hold"] for b in items),
                "bundles": items,
            }
            for number, items in sorted(cartons.items())
        ],
    }


def impact(c, user, query):
    import export_docs
    import floor
    import merch
    import store as db

    term = query.casefold()
    scopes = set()
    for lay in floor.history(c, "Cutting lay"):
        if any(
            term
            in (
                roll["roll_id"].casefold(),
                roll["barcode"].casefold(),
                roll["shade_lot"].casefold(),
            )
            for roll in lay["rolls"]
        ):
            scopes.add((lay["order"], lay["line"]))
    results = []
    for order, line in sorted(scopes):
        if not user.can_see(db.read(c, order).body["buyer"]):
            continue
        po, _, factory = floor.subject(c, user, order, line)
        rows = merch.history(c, f"O{order}-{line}")
        for consignment, pack in export_docs.active_packs(rows).items():
            trace = pack_status(c, order, line, pack)
            for carton in trace["cartons"]:
                matching = [
                    item
                    for item in carton["bundles"]
                    if term
                    in {
                        value.casefold()
                        for value in (
                            item["shade_lot"],
                            *item["rolls"],
                            *item["roll_barcodes"],
                        )
                    }
                ]
                if matching:
                    results.append(
                        {
                            "order": order,
                            "line": line,
                            "po": po["ref"],
                            "factory": factory,
                            "booking": pack["booking_revision"],
                            "consignment": consignment,
                            "dispatched": any(
                                row["kind"] == "Dispatch"
                                and row["consignment"] == consignment
                                for row in rows
                            ),
                            "number": carton["number"],
                            "held": carton["held"],
                            "bundles": matching,
                        }
                    )
    return results

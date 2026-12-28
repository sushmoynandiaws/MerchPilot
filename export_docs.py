"""Export documents attached to an order line's booked consignment."""

from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import func, select

import ledger
import merch
import reports
import store as db
from domain import Model, Qty, Short, factory_for, now, require, today

PACK = "Export document pack"
UD = "UD reference"
Weight = Annotated[Decimal, Field(gt=0, le=10000, decimal_places=3)]


class Cartons(Model):
    first: Annotated[int, Field(strict=True, ge=1, le=100000)]
    last: Annotated[int, Field(strict=True, ge=1, le=100000)]
    sizes: dict[Short, Qty] = Field(min_length=1, max_length=30)
    net_kg: Weight
    gross_kg: Weight
    marks: str = Field(default="", max_length=90)
    dimensions_cm: str = Field(default="", max_length=40)


class Pack(Model):
    kind: Literal["Export document pack"]
    invoice_number: Short
    issued: date
    exporter: Short
    exporter_address: Annotated[str, Field(min_length=1, max_length=240)]
    buyer_address: Annotated[str, Field(min_length=1, max_length=240)]
    description: Short
    origin: Short
    destination: Short
    trade_term: Short
    hs_code: str = Field(default="", max_length=25)
    contract_reference: str = Field(default="", max_length=90)
    credit: str = Field(default="", pattern=r"^(?:[0-9]{1,2}/[1-9][0-9]{0,8})?$")
    cartons: list[Cartons] = Field(min_length=1, max_length=200)


class UDReference(Model):
    kind: Literal["UD reference"]
    authority: Literal["BGMEA", "BKMEA"]
    state: Literal["Submitted", "Approved", "Returned"]
    application: Short
    approval: str = Field(default="", max_length=90)
    event_date: date
    evidence: Short


class Scope(Model):
    order: merch.Positive
    line: merch.Count
    booking: merch.Positive


class Entry(Scope):
    version: merch.Positive
    revision: merch.Positive
    data: Annotated[Pack | UDReference, Field(discriminator="kind")]


class Download(Scope):
    document: Literal["Packing list", "Commercial invoice", "UD worksheet"]


def line_rows(c, order, n_lines):
    scopes = {f"O{order}-{index}": index for index in range(n_lines)}
    grouped = [[] for _ in scopes]
    for scope, body in c.execute(
        select(merch.records.c.scope, merch.records.c.body)
        .where(merch.records.c.scope.in_(scopes))
        .order_by(merch.records.c.revision)
    ):
        grouped[scopes[scope]].append(body)
    return grouped


def context(c, user, scope):
    user.allow(not user.masked)
    order = user.order(c, scope.order)
    require(scope.line < len(order["lines"]), "Unknown order line")
    lines = line_rows(c, scope.order, len(order["lines"]))
    rows = lines[scope.line]
    booking = merch.find_kind(rows, "Booking", scope.booking)
    require(booking, "Choose a booked consignment for this factory")
    group = [r for r in rows if r.get("consignment") == booking["consignment"]]
    return order, order["lines"][scope.line], lines, rows, booking, group


def credits(lines):
    result = {}
    for index, rows in enumerate(lines):
        for row in rows:
            if row["kind"] == "Letter of credit" and row["lc_type"] in (
                "Master",
                "Transfer",
            ):
                result[f"{index}/{row['revision']}"] = row
            if row["kind"] == "LC amendment":
                key = f"{index}/{row['lc_revision']}"
                if key in result:
                    terms = dict(row)
                    if not terms.get("goods_description"):
                        terms.pop("goods_description", None)
                    if terms.get("partial_shipments", "Unspecified") == "Unspecified":
                        terms.pop("partial_shipments", None)
                    result[key] = result[key] | terms
    return result


def approved_terms(line):
    terms = line["confirmed"]
    require(
        all(k in terms for k in ("qty", "price", "pack", "currency", "sizes"))
        and Decimal(terms["price"]) > 0,
        "Approve quantity, sizes, unit price, packaging and currency before preparing export documents",
    )
    return {k: terms[k] for k in ("price", "pack", "currency")}


def active_packs(rows):
    cancelled = {r["consignment"] for r in rows if r["kind"] == "Cancel booking"}
    return {
        r["consignment"]: r
        for r in rows
        if r["kind"] == PACK and r["consignment"] not in cancelled
    }


def money(value):
    return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def carton_totals(cartons):
    sizes = Counter()
    net = gross = Decimal(0)
    end = 0
    for carton in sorted(cartons, key=lambda row: row.first):
        require(
            end + 1 == carton.first <= carton.last,
            "Number cartons consecutively from 1 without gaps or overlaps",
        )
        require(
            carton.gross_kg >= carton.net_kg, "Gross weight cannot be below net weight"
        )
        count = carton.last - carton.first + 1
        for size, quantity in carton.sizes.items():
            sizes[size] += count * quantity
        net += count * carton.net_kg
        gross += count * carton.gross_kg
        end = carton.last
    return sizes, end, str(net), str(gross)


def check(pack, booking, group, lines, credit_options, line, line_index):
    issues = []
    if merch.find_kind(group, "Cancel booking"):
        return [{"code": "cancelled", "message": "This consignment was cancelled."}]
    if not pack:
        return [
            {
                "code": "missing",
                "message": "Save the packing list and commercial invoice details.",
            }
        ]
    dispatch = merch.find_kind(group, "Dispatch")
    shipment_day = dispatch["departed"] if dispatch else booking["etd"]
    if not dispatch:
        terms = line["confirmed"]
        if pack["terms"] != {k: terms.get(k) for k in pack["terms"]} or any(
            count > terms.get("sizes", {}).get(size, 0)
            for size, count in pack["sizes"].items()
        ):
            issues.append(
                {
                    "code": "stale_pack",
                    "message": "The PO approval changed. Review and save the documents again.",
                }
            )
    transport_kind = {"Sea": "Bill of Lading", "Air": "Air Waybill"}.get(
        booking["mode"]
    )
    transport_on_file = any(
        r["kind"] == "Document" and r["document"] == transport_kind for r in group
    )
    credit = credit_options.get(pack["credit"])
    if pack["credit"] and not credit:
        issues.append(
            {"code": "missing_lc", "message": "The selected export L/C is unavailable."}
        )
    if credit:
        if credit["currency"] != pack["terms"]["currency"]:
            issues.append(
                {
                    "code": "currency",
                    "message": "Commercial invoice and L/C currencies differ.",
                }
            )
        if shipment_day < credit["issued"] and not credit.get("amendment_ref"):
            issues.append(
                {
                    "code": "pre_issue",
                    "message": "Shipment date precedes L/C issue date.",
                }
            )
        if shipment_day > credit["last_shipment"]:
            issues.append(
                {
                    "code": "last_shipment",
                    "message": "Shipment date exceeds the L/C last shipment date.",
                }
            )
        if pack["issued"] > credit["expiry"] or shipment_day > credit["expiry"]:
            issues.append(
                {
                    "code": "expiry",
                    "message": "Invoice or shipment date exceeds L/C expiry.",
                }
            )
        if today() > credit["expiry"]:
            issues.append(
                {
                    "code": "presentation",
                    "message": "L/C expiry has passed. Verify presentation date with the bank.",
                }
            )
        lc_goods = credit.get("goods_description")
        if lc_goods and " ".join(lc_goods.casefold().split()) != " ".join(
            pack["description"].casefold().split()
        ):
            issues.append(
                {
                    "code": "description",
                    "message": "Invoice description and the recorded L/C goods wording differ. Review the wording.",
                }
            )
        if (
            credit.get("partial_shipments") == "Prohibited"
            and pack["quantity"] < line.get("poBuyer", line["buyer"])["qty"]
        ):
            issues.append(
                {
                    "code": "partial",
                    "message": "The L/C prohibits partial shipments. Review this consignment against the credit's shipment terms.",
                }
            )
        used = Decimal(pack["total"])
        for index, rows in enumerate(lines):
            for other in active_packs(rows).values():
                if (
                    other["credit"] == pack["credit"]
                    and not (
                        index == line_index
                        and other["consignment"] == booking["consignment"]
                    )
                    and other["terms"]["currency"] == credit["currency"]
                ):
                    used += Decimal(other["total"])
        if credit["currency"] == pack["terms"]["currency"] and used > Decimal(
            credit["amount"]
        ):
            issues.append(
                {
                    "code": "amount",
                    "message": f"Linked invoice drafts total {money(used)} {credit['currency']}, above the recorded L/C amount.",
                }
            )
        if dispatch and booking["mode"] in ("Sea", "Air") and not transport_on_file:
            issues.append(
                {
                    "code": "transport",
                    "message": "Attach the transport document for this dispatched consignment.",
                }
            )
        if credit["revision"] != pack.get("lc_checked_revision"):
            issues.append(
                {
                    "code": "lc_revision",
                    "message": "L/C amended since this document pack was saved. Review the current terms.",
                }
            )
    return issues


def view(c, user, scope):
    order, line, lines, rows, booking, group = context(c, user, scope)
    pack = merch.find_kind(group, PACK)
    credit_options = credits(lines)
    return {
        "version": order["version"],
        "revision": len(rows),
        "po": order["ref"],
        "buyer": order["buyer"],
        "factory": factory_for(order, line),
        "style": line["style"],
        "colour": line["color"],
        "sizes": line["confirmed"].get("sizes", {}),
        "booking": booking,
        "dispatch": merch.find_kind(group, "Dispatch"),
        "cancelled": bool(merch.find_kind(group, "Cancel booking")),
        "pack": pack,
        "ud": merch.find_kind(group, UD),
        "ud_history": [row for row in group if row["kind"] == UD],
        "credits": [
            {
                k: v
                for k, v in credit.items()
                if k in ("reference", "currency", "amount", "last_shipment", "expiry")
            }
            | {"key": key}
            for key, credit in credit_options.items()
        ],
        "discrepancies": check(
            pack, booking, group, lines, credit_options, line, scope.line
        ),
    }


def save(c, user, scope):
    user.edit()
    user.order(c, scope.order)
    ledger.lock(c)
    db.read(c, scope.order, lock=True)
    order, line, lines, rows, booking, group = context(c, user, scope)
    if scope.version != order["version"] or scope.revision != len(rows):
        raise RuntimeError("Shipment records changed. Refresh before editing.")
    require(
        not merch.find_kind(group, "Cancel booking"),
        "Cancelled consignments cannot be edited",
    )
    data = scope.data
    extra = {}
    if isinstance(data, Pack):
        require(str(data.issued) <= today(), "Invoice date cannot be in the future")
        dispatch = merch.find_kind(group, "Dispatch")
        last_pack = merch.find_kind(group, PACK)
        terms = last_pack["terms"] if dispatch and last_pack else approved_terms(line)
        sizes, count, net, gross = carton_totals(data.cartons)
        require(
            sum(sizes.values()) == booking["quantity"],
            "Carton pieces must equal the booked quantity",
        )
        if dispatch and last_pack:
            require(
                sizes == last_pack["sizes"],
                "Dispatched carton sizes must match the dispatch record",
            )
        else:
            allocated = Counter(sizes)
            for other in active_packs(rows).values():
                if other["consignment"] != booking["consignment"]:
                    allocated.update(other["sizes"])
            require(
                all(
                    n <= line["confirmed"]["sizes"].get(size, 0)
                    for size, n in allocated.items()
                ),
                "Packing across active consignments exceeds the approved allocation for a size",
            )
        ref = data.invoice_number.lower()
        for existing_scope, existing in c.execute(
            select(merch.records.c.scope, merch.records.c.body).where(
                merch.records.c.body["kind"].as_string() == PACK,
                func.lower(merch.records.c.body["invoice_number"].as_string()) == ref,
            )
        ):
            require(
                existing_scope == f"O{scope.order}-{scope.line}"
                and existing["consignment"] == booking["consignment"],
                "That commercial invoice number belongs to another consignment",
            )
        options = credits(lines)
        credit = options.get(data.credit)
        require(
            not data.credit or credit, "Select an active export L/C from this Buyer PO"
        )
        unit = Decimal(terms["price"])
        packaging = Decimal(terms["pack"])
        quantity = booking["quantity"]
        bom = merch.current_bom(rows, line["confirmed"].get("qty"), terms["currency"])
        extra = {
            "terms": terms,
            "quantity": quantity,
            "sizes": dict(sizes),
            "carton_count": count,
            "net_kg": net,
            "gross_kg": gross,
            "goods_amount": money(unit * quantity),
            "packaging_amount": money(packaging * quantity),
            "total": money((unit + packaging) * quantity),
            "lc_reference": credit["reference"] if credit else "",
            "lc_checked_revision": credit["revision"] if credit else None,
            "bom_revision": bom["revision"] if bom else None,
            "consumption": [
                {
                    "item": item["item"],
                    "unit": item["unit"],
                    "supplier": material["supplier"],
                    "required": str(Decimal(item["gross"]) * quantity),
                }
                for item, material in zip(
                    bom["requirements"], bom["materials"], strict=True
                )
            ]
            if bom
            else [],
        }
    else:
        user.allow(user == "reviewer")
        pack = merch.find_kind(group, PACK)
        require(
            pack and (pack["lc_reference"] or pack["contract_reference"]),
            "Save the pack with its export L/C or sales contract reference first",
        )
        require(
            str(data.event_date) <= today(), "UD event date cannot be in the future"
        )
        previous = merch.find_kind(group, UD)
        if previous and previous["state"] == "Submitted":
            require(
                data.state in ("Approved", "Returned")
                and (data.authority, data.application)
                == (previous["authority"], previous["application"])
                and str(data.event_date) >= previous["event_date"],
                "Use the submitted application reference and a date on or after submission",
            )
            extra["pack_revision"] = previous["pack_revision"]
        else:
            require(
                data.state == "Submitted"
                and (not previous or previous["state"] == "Returned"),
                "Record submission first. An approved UD reference is retained.",
            )
            require(
                not previous or str(data.event_date) >= previous["event_date"],
                "Resubmission cannot predate the returned application",
            )
            extra["pack_revision"] = pack["revision"]
        require(
            bool(data.approval) == (data.state == "Approved"),
            "Enter a UD number only for an approved application",
        )

    record = {
        **data.model_dump(mode="json"),
        **extra,
        "consignment": booking["consignment"],
        "booking_revision": booking["revision"],
        "revision": len(rows) + 1,
        "by": user.actor,
        "at": now(),
    }
    c.execute(
        merch.records.insert().values(
            scope=f"O{scope.order}-{scope.line}",
            revision=record["revision"],
            body=record,
        )
    )
    return record


def ensure_dispatch(rows, line, consignment):
    group = [r for r in rows if r.get("consignment") == consignment]
    pack = merch.find_kind(group, PACK)
    if pack:
        require(
            pack["terms"] == approved_terms(line),
            "Refresh the export documents against the approved PO before dispatch",
        )
        totals = Counter()
        for current in active_packs(rows).values():
            totals.update(current["sizes"])
        require(
            all(
                q <= line["confirmed"]["sizes"].get(size, 0)
                for size, q in totals.items()
            ),
            "Resolve carton quantities against the approved sizes before dispatch",
        )


def download(c, user, scope):
    order, line, _, _, booking, group = context(c, user, scope)
    pack = merch.find_kind(group, PACK)
    require(
        pack and not merch.find_kind(group, "Cancel booking"),
        "Choose saved documents for an active consignment",
    )
    dispatch = merch.find_kind(group, "Dispatch")
    shipment_date = dispatch["departed"] if dispatch else booking["etd"]
    common = {
        "Buyer PO": order["ref"],
        "Consignment": booking["consignment"],
        "Factory": factory_for(order, line),
        "Style / colour": line["style"] + " / " + line["color"],
        "Exporter": pack["exporter"],
        "Exporter address": pack["exporter_address"],
        "Buyer": order["buyer"],
        "Buyer address": pack["buyer_address"],
        "Invoice no.": pack["invoice_number"],
        "Invoice date": pack["issued"],
        "Dispatch date" if dispatch else "Planned shipment": shipment_date,
        "Transport": f"{booking['mode']} / {booking['forwarder']} / {booking['vessel_flight']}",
        "Destination": pack["destination"],
        "Cartons": pack["carton_count"],
        "Net kg": pack["net_kg"],
        "Gross kg": pack["gross_kg"],
    }
    if scope.document == "Packing list":
        details = [
            {
                "Carton range": str(row["first"])
                if row["first"] == row["last"]
                else f"{row['first']}–{row['last']}",
                "Sizes per carton": ", ".join(
                    f"{k}: {v}" for k, v in row["sizes"].items()
                ),
                "Total pieces": sum(row["sizes"].values())
                * (row["last"] - row["first"] + 1),
                "Net kg / carton": row["net_kg"],
                "Gross kg / carton": row["gross_kg"],
                "Marks": row["marks"],
                "Dimensions cm": row["dimensions_cm"],
            }
            for row in sorted(pack["cartons"], key=lambda row: row["first"])
        ]
        return reports.export(
            details,
            "Packing list — draft for review",
            "pdf",
            details=common | {"Total pieces": pack["quantity"]},
        ), "pdf"
    if scope.document == "Commercial invoice":
        details = [
            {
                "Goods": pack["description"],
                "HS code": pack["hs_code"],
                "Pieces": pack["quantity"],
                "Unit price": pack["terms"]["price"],
                "Goods value": pack["goods_amount"],
                "Packaging": pack["packaging_amount"],
                "Invoice total": pack["total"],
            }
        ]
        common.update(
            {
                "Currency": pack["terms"]["currency"],
                "Country of origin": pack["origin"],
                "Trade term": pack["trade_term"],
                "Export L/C": pack["lc_reference"],
                "Sales contract": pack["contract_reference"],
            }
        )
        return reports.export(
            details, "Commercial invoice — draft for review", "pdf", details=common
        ), "pdf"
    ud = merch.find_kind(group, UD) or {}
    common.update(
        {
            "Export L/C": pack["lc_reference"],
            "Sales contract": pack["contract_reference"],
            "Currency": pack["terms"]["currency"],
            "Invoice total": pack["total"],
            "Export pieces": pack["quantity"],
            "BOM revision": pack["bom_revision"] or "Pending",
            "UD authority": ud.get("authority", ""),
            "UD status": ud.get("state", "Draft"),
            "Application reference": ud.get("application", ""),
            "UD number": ud.get("approval", ""),
            "Reference date": ud.get("event_date", ""),
            "Reference evidence": ud.get("evidence", ""),
            "Export pack revision": pack["revision"],
            "UD application pack revision": ud.get("pack_revision", ""),
        }
    )
    rows = [
        common
        | {
            "Material": m["item"],
            "Supplier": m["supplier"],
            "Unit": m["unit"],
            "Estimated requirement": m["required"],
        }
        for m in pack["consumption"]
    ] or [
        common
        | {
            "Material": "Add a current BOM and regenerate the pack",
            "Supplier": "",
            "Unit": "",
            "Estimated requirement": "",
        }
    ]
    return reports.export(
        rows, "UD preparation worksheet — portal submission required", "xlsx"
    ), "xlsx"

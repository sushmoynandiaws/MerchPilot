"""Export documents attached to an order line's booked consignment."""

from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import Boolean, Column, String, Table, func, select

import ledger
import merch
import reports
import store as db
import traceability
from domain import Model, Qty, Short, factory_for, now, require, today

PACK = "Export document pack"
UD = "UD reference"
RELEASE = "Shipment release"
policies = Table(
    "buyer_shipment_policies", db.meta,
    Column("buyer", String, primary_key=True),
    Column("require_lc", Boolean, nullable=False),
    Column("require_ud", Boolean, nullable=False),
)


class Policy(Model):
    buyer: Short
    require_lc: bool = False
    require_ud: bool = False


def policy(conn, buyer):
    values = conn.execute(select(policies).where(policies.c.buyer == buyer)).mappings().first()
    return dict(values) if values else Policy(buyer=buyer).model_dump()


def save_policy(conn, user, body):
    user.allow(user.permits("Commercial") and user.can_see(body.buyer))
    db.require_partner(conn, "Buyer", body.buyer)
    ledger.lock(conn)
    values = body.model_dump()
    updated = conn.execute(policies.update().where(policies.c.buyer == body.buyer).values(**values))
    if not updated.rowcount:
        conn.execute(policies.insert().values(**values))
    return values


class Release(Model):
    kind: Literal["Shipment release"]
    note: Short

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
    bundle_links: list[traceability.CartonBundle] = Field(default_factory=list, max_length=10000)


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
    data: Annotated[Pack | UDReference | Release, Field(discriminator="kind")]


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


def check(pack, booking, group, lines, credit_options, line, line_index, shipment_day=None):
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
    shipment_day = shipment_day or (dispatch["departed"] if dispatch else booking["etd"])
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


def release_state(conn, order, oid, line_index, lines, booking, group, shipment_day=None):
    line = order["lines"][line_index]
    rows = lines[line_index]
    rules = policy(conn, order["buyer"])
    pack = merch.find_kind(group, PACK)
    options = credits(lines)
    credit = options.get(pack["credit"]) if pack else None
    approval = merch.find_kind(group, UD)
    final = next(
        (row for row in reversed(rows) if row["kind"] == "Inspection" and row["stage"] == "Final"),
        None,
    )
    qc_ok = bool(final and final["result"] == "Pass" and not line.get("qc_hold")
                 and final.get("qc_terms", merch.qc_terms(line)) == merch.qc_terms(line))
    if qc_ok:
        plans = [plan for plan in merch.buyer_qc_plans(conn, order["buyer"]) if plan["stage"] == "Final"]
        qc_ok = not plans or final.get("template") in {plan["id"] for plan in plans}
    discrepancies = check(pack, booking, group, lines, options, line, line_index, shipment_day)
    document_ok = bool(pack and not any(d["code"] in ("stale_pack", "missing", "cancelled") for d in discrepancies))
    proforma = merch.find_kind(rows, "Proforma invoice")
    terms = proforma["payment_terms"].casefold().replace("/", "") if proforma else ""
    lc_required = rules["require_lc"] or bool(pack and pack["credit"]) or terms in (
        "lc", "letter of credit",
    )
    ud_required = rules["require_ud"]
    checks = [
        {"label": "Final QC pass", "ok": qc_ok},
        {"label": "Packing list and commercial invoice", "ok": document_ok},
        {"label": "Approved sample and packed quantity", "ok": (
            line["sample"] == "Approved"
            and line["counts"]["Shipped"] + booking["quantity"]
            <= min(line["counts"]["Packing"], line["confirmed"].get("qty", 0))
        )},
    ]
    if lc_required:
        checks.append({"label": "Export L/C discrepancy check", "ok": bool(credit and not discrepancies)})
    if ud_required:
        checks.append({"label": "Approved UD reference for this export pack", "ok": bool(
            pack and approval and approval["state"] == "Approved"
            and approval["pack_revision"] == pack["revision"]
        )})
    evidence = {
        "pack": pack["revision"] if pack else None,
        "qc": final["revision"] if final else None,
        "credit": credit["revision"] if credit else None,
        "ud": approval["revision"] if ud_required and approval else None,
        "rules": rules,
        "terms": line["confirmed"],
        "requires_lc": lc_required,
    }
    trace = traceability.pack_status(conn, oid, line_index, pack)
    if trace["required"]:
        held = [str(carton["number"]) for carton in trace["cartons"] if carton["held"]]
        label = "Carton traceability and QC"
        if held:
            label += " — hold on cartons " + ", ".join(held[:15])
        checks.append({"label": label, "ok": bool(trace["cartons"]) and not held})
        evidence["trace"] = trace["evidence"]
    signed = merch.find_kind(group, RELEASE)
    return checks, evidence, signed, trace


def view(c, user, scope):
    order, line, lines, rows, booking, group = context(c, user, scope)
    pack = merch.find_kind(group, PACK)
    credit_options = credits(lines)
    checklist, evidence, signed, trace = release_state(c, order, scope.order, scope.line, lines, booking, group)
    dispatched = merch.find_kind(group, "Dispatch")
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
        "dispatch": dispatched,
        "checklist": checklist,
        "trace": trace,
        "policy": evidence["rules"],
        "release": signed,
        "released": bool(dispatched and dispatched.get("release_revision")) or bool(
            signed and signed["evidence"] == evidence and all(row["ok"] for row in checklist)
        ),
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
    if not user.permits("Commercial"):
        user.edit()
        user.allow(isinstance(scope.data, Pack))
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
    if isinstance(data, Release):
        require(not merch.find_kind(group, "Dispatch"), "Shipment has already been dispatched")
        checklist, evidence, _, _ = release_state(c, order, scope.order, scope.line, lines, booking, group)
        require(all(row["ok"] for row in checklist), incomplete_message(checklist))
        extra = {"evidence": evidence}
    elif isinstance(data, Pack):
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
            require(
                [row.model_dump() for row in data.bundle_links] == last_pack.get("bundle_links", []),
                "Bundle links on dispatched cartons are locked",
            )
            if last_pack.get("bundle_links"):
                require([row.model_dump(mode="json") for row in data.cartons] == last_pack["cartons"],
                        "Dispatched traceable carton rows are locked")
        else:
            allocated = Counter(sizes)
            others = [other for other in active_packs(rows).values() if other["consignment"] != booking["consignment"]]
            for other in others:
                allocated.update(other["sizes"])
            require(
                all(
                    n <= line["confirmed"]["sizes"].get(size, 0)
                    for size, n in allocated.items()
                ),
                "Packing across active consignments exceeds the approved allocation for a size",
            )
            traceability.pack_links(c, scope.order, scope.line, data.cartons, data.bundle_links, others)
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
        pack = merch.find_kind(group, PACK)
        require(
            pack and (pack["lc_reference"] or pack["contract_reference"]),
            "Save the pack with its export L/C or sales contract reference first",
        )
        require(
            str(data.event_date) <= today(), "UD event date cannot be in the future"
        )
        previous = merch.find_kind(group, UD)
        if previous and previous["state"] == "Submitted" and previous["pack_revision"] == pack["revision"]:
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
                and (not previous or previous["state"] == "Returned" or previous["pack_revision"] != pack["revision"]),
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


def incomplete_message(checklist):
    pending = ", ".join(row["label"] for row in checklist if not row["ok"])
    return "Complete shipment release checklist: " + pending


def ensure_dispatch(conn, order, oid, line_index, dispatch):
    lines = line_rows(conn, oid, len(order["lines"]))
    rows = lines[line_index]
    group = [row for row in rows if row.get("consignment") == dispatch.consignment]
    booking = merch.find_kind(group, "Booking")
    checks, evidence, signed, _ = release_state(
        conn, order, oid, line_index, lines, booking, group, str(dispatch.departed)
    )
    require(all(row["ok"] for row in checks), incomplete_message(checks))
    require(signed and signed["evidence"] == evidence,
            "Commercial must sign off the current shipment release checklist")
    sizes = order["lines"][line_index]["confirmed"]["sizes"]
    totals = Counter()
    for pack in active_packs(rows).values():
        totals.update(pack["sizes"])
    require(all(qty <= sizes.get(size, 0) for size, qty in totals.items()),
            "Resolve carton quantities against the approved sizes before dispatch")
    return signed["revision"]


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

"""Validate workbooks against the current order book before any commit."""

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from io import BytesIO
from zipfile import ZipFile

from fastapi import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import JSON, Column, Integer, Table, or_, select

import store as db
from domain import Line, NewOrder, now, require, today

HEAD = [
    "Buyer",
    "PO",
    "Factory",
    "Owner",
    "Style",
    "Colour",
    "Quantity",
    "Unit price",
    "Currency",
    "Delivery",
    "Sizes",
    "Packaging",
    "GSM",
    "Line total",
]
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
batches = Table(
    "excel_import_batches",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("body", JSON, nullable=False),
)


def recent_batches(c, u):
    items = []
    for row in c.execute(select(batches).order_by(batches.c.id.desc()).limit(150)):
        body = row.body
        if u.full or (
            body["login"] == u.login
            and all(u.can_see(o["buyer"]) for o in body["created"])
        ):
            items.append(
                {k: v for k, v in body.items() if k != "login"} | {"id": row.id}
            )
        if len(items) == 30:
            break
    return items


def workbook(sheets, *, formulas=None):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        sheet = wb.create_sheet(title[:31])
        if not rows:
            rows = [{"Status": "No records in this period"}]
        sheet.append(list(rows[0]))
        for item in rows:
            sheet.append([item.get(key) for key in rows[0]])
        widths = [14] * len(rows[0])
        for i, row in enumerate(sheet.rows):
            for j, cell in enumerate(row):
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                if not i:
                    cell.fill = PatternFill("solid", fgColor="10493F")
                    cell.font = Font(color="FFFFFF", bold=True)
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                widths[j] = max(widths[j], min(65, len(str(cell.value)) + 4))
        for j, w in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(j)].width = w
        sheet.row_dimensions[1].height = 26
        sheet.auto_filter.ref = sheet.dimensions
        sheet.freeze_panes = "C2"
        for address, expression in (formulas or {}).get(title, {}).items():
            sheet[address] = expression
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()


def download(sheets, name, *, formulas=None):
    return Response(
        workbook(sheets, formulas=formulas),
        media_type=MIME,
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )


def template():
    if os.getenv("SEED_DEMO") != "1":
        return download({"Orders": [dict.fromkeys(HEAD)]}, "MerchPilot-template")
    sample = [
        "Northline",
        "PO-TEST-01",
        "Delta Knits",
        "Noor Rahman",
        "Classic polo",
        "Navy",
        1000,
        4.65,
        "USD",
        today(45),
        "S:250, M:500, L:250",
        0.1,
        210,
        4750,
    ]
    return download(
        {
            "Orders": [dict.fromkeys(HEAD)],
            "Example only": [dict(zip(HEAD, sample, strict=True))],
        },
        "MerchPilot-template",
    )


def rows(raw, *, attachment=False):
    require(len(raw) <= 3000000, "Maximum file size is 3 MB")
    try:
        with ZipFile(BytesIO(raw)) as z:
            files = z.infolist()
            require(
                len(files) <= 300
                and sum(x.file_size for x in files) <= 16000000
                and not any(x.filename.endswith("vbaProject.bin") for x in files),
                "Use a small workbook without macros",
            )
        wb = load_workbook(
            BytesIO(raw), read_only=True, data_only=False, keep_links=False
        )
        try:
            if attachment:
                return attachment_text(wb)
            sheet = wb.worksheets[0]
            sheet.reset_dimensions()
            data = []
            for i, row in enumerate(sheet.rows, 1):
                require(
                    i <= 1001 and len(row) <= 30,
                    "Use at most 1,000 rows and the template columns",
                )
                if any(c.data_type in ("f", "e") for c in row):
                    raise ValueError(
                        f"Row {i} contains a formula or an Excel error. Paste values only."
                    )
                vals = [
                    str(c.value if c.value is not None else "").strip()
                    if not isinstance(c.value, datetime)
                    else c.value.date().isoformat()
                    for c in row
                ]
                if i == 1:
                    require(
                        vals[: len(HEAD)] == HEAD and not any(vals[len(HEAD) :]),
                        "Use the exact template headers in the first worksheet",
                    )
                elif any(vals):
                    require(
                        not any(vals[len(HEAD) :]) and max(map(len, vals)) < 1000,
                        f"Unexpected or oversized cell on row {i}",
                    )
                    data.append(
                        (
                            i,
                            dict(
                                zip(
                                    HEAD,
                                    (vals + [""] * len(HEAD))[: len(HEAD)],
                                    strict=True,
                                )
                            ),
                        )
                    )
            require(data, "Add at least one order line on the first sheet")
            return data
        finally:
            wb.close()
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(
            "Cannot read workbook. Use a plain, unencrypted .xlsx file."
        ) from e


def parse_sizes(raw):
    values = {}
    for piece in raw.split(","):
        name, n = piece.split(":")
        name = name.strip()
        require(name not in values, "Repeated size")
        values[name] = int(n)
    return values


def inspect(
    c, u, raw, commit=False, preview=None, strict=False, filename="Workbook.xlsx"
):
    u.allow(not u.masked)
    if commit:
        u.edit()
    data = rows(raw)
    masters = db.partner_rows(c)
    partners = {(r["kind"], r["name"]): r for r in masters}
    canonical = db.canonical_partners(masters)

    def resolved(kind, name):
        return canonical.get((kind, name), {}).get("name", name)

    def key(r):
        return (
            resolved("Buyer", r["Buyer"]).casefold(),
            r["PO"].casefold(),
            r["Style"].casefold(),
            r["Colour"].casefold(),
        )

    buyer_names = defaultdict(list)
    for p in masters:
        if p["kind"] == "Buyer" and u.can_see(p["name"]):
            buyer_names[resolved("Buyer", p["name"]).casefold()].append(
                p["name"].casefold()
            )
    pairs = sorted(
        {
            (name, key(r)[1])
            for _, r in data
            for name in buyer_names[key(r)[0]]
            if u.can_see(r["Buyer"])
        }
    )
    existing = {}
    for offset in range(0, len(pairs), 300):
        references = defaultdict(list)
        for buyer_key, po_key in pairs[offset : offset + 300]:
            references[buyer_key].append(po_key)
        query = select(db.orders).where(
            or_(
                *(
                    (db.orders.c.buyer_key == buyer_key) & db.orders.c.po_key.in_(refs)
                    for buyer_key, refs in references.items()
                )
            )
        )
        for order in u.orders(c, query):
            existing[
                (resolved("Buyer", order["buyer"]).casefold(), order["ref"].casefold())
            ] = order

    count = Counter(key(r) for i, r in data)
    grouped = defaultdict(list)
    blocked = set()
    results = []
    for i, r in data:
        group = key(r)[:2]
        old = existing.get(group) if u.can_see(r["Buyer"]) else None
        buyer = resolved("Buyer", r["Buyer"])
        factory = resolved("Factory", r["Factory"])
        errors = []
        missing = [k for k in HEAD[:10] if not r[k]]
        if max(len(r[k]) for k in ("PO", "Owner", "Buyer", "Factory")) > 90:
            errors.append("PO, buyer, factory and owner must fit 90 characters")
        if missing:
            errors.append("Missing " + ", ".join(missing))
        if count[key(r)] > 1:
            errors.append("Duplicate PO / style / colour")
        if not u.can_see(r["Buyer"]) or ("Buyer", r["Buyer"]) not in partners:
            errors.append("Unknown or unassigned buyer")
        if ("Factory", r["Factory"]) not in partners:
            errors.append("Unknown factory")
        if not old:
            if not u.can_see(buyer):
                errors.append("Merged buyer is outside your assignment for new orders")
            for kind in ("Buyer", "Factory"):
                partner = canonical.get((kind, r[kind]))
                if partner and partner["status"] == "Archived":
                    errors.append(kind + " is archived")
        try:
            line = Line(
                style=r["Style"],
                color=r["Colour"],
                qty=int(r["Quantity"]),
                price=r["Unit price"],
                currency=r["Currency"],
                delivery=date.fromisoformat(r["Delivery"]),
                sizes=parse_sizes(r["Sizes"]) if r["Sizes"] else None,
                pack=r["Packaging"] or None,
                gsm=int(r["GSM"]) if r["GSM"] else None,
            )
            if line.sizes and sum(line.sizes.values()) != line.qty:
                errors.append("Size total differs from quantity")
            if r["Line total"]:
                from decimal import Decimal, InvalidOperation

                try:
                    total = Decimal(r["Line total"])
                except InvalidOperation:
                    total = None
                if (
                    line.pack is None
                    or total is None
                    or not total.is_finite()
                    or total != line.qty * (line.price + line.pack)
                ):
                    errors.append("Check total = quantity × (price + packaging)")
            if old:
                match = next(
                    (
                        l
                        for l in old["lines"]
                        if l["style"].casefold() == line.style.casefold()
                        and l["color"].casefold() == line.color.casefold()
                    ),
                    None,
                )
                if not match:
                    errors.append("Line absent on existing PO")
                else:
                    for k, value in line.clean().items():
                        prev = match.get("poBuyer", match["buyer"]).get(k)
                        if k not in ("style", "before") and value != prev:
                            errors.append(f"{k} • ERP {prev} → sheet {value}")
                    if match["buyer"].get("before"):
                        errors.append("Buyer deadline is strictly before this date")
                if (
                    resolved("Factory", old["factory"]) != factory
                    or old["owner"] != r["Owner"]
                ):
                    errors.append("Factory or owner differs")
            elif not errors:
                items = grouped[group]
                if items and (items[0][0]["Factory"], items[0][0]["Owner"]) != (
                    factory,
                    r["Owner"],
                ):
                    errors.append("Factory or owner differs within PO")
                items.append((r | {"Buyer": buyer, "Factory": factory}, line))
        except ValidationError as exc:
            errors.append("Check " + str(exc.errors()[0]["loc"][0]))
        except (ValueError, OverflowError):
            errors.append("Check quantity, sizes, weight or ISO delivery date")
        if len(grouped.get(group, [])) > 40:
            errors.append("Maximum 40 lines per PO")
        if errors:
            blocked.add(group)
        results.append(
            {
                "Row": i,
                "PO": r["PO"][:100],
                "Buyer": r["Buyer"][:100],
                "Style": r["Style"][:100],
                "Order ID": old["id"] if old else None,
                "Status": "Exception" if errors else "Matched" if old else "Ready",
                "Details": " | ".join(errors)
                or ("Already recorded" if old else "New order line")
                + (
                    f" · Partner {buyer} / {factory}"
                    if (buyer, factory) != (r["Buyer"], r["Factory"])
                    and u.can_see(buyer)
                    else ""
                ),
            }
        )
    ready = []
    for (_, r), entry in zip(data, results, strict=True):
        if key(r)[:2] in blocked and entry["Status"] == "Ready":
            entry.update(Status="Blocked", Details="Another line on this PO has errors")
    for key_id, items in grouped.items():
        if key_id in blocked:
            continue
        r = items[0][0]
        order = NewOrder(
            ref=r["PO"],
            buyer=r["Buyer"],
            factory=r["Factory"],
            owner=r["Owner"],
            date=today(),
            text="Reviewed Excel import • " + r["PO"],
            lines=[line for _, line in items],
        )
        ready.append(order)
    exceptions = sum(r["Status"] in ("Exception", "Blocked") for r in results)
    digest = hashlib.sha256(raw).hexdigest()
    fingerprint = hashlib.sha256(
        (digest + json.dumps(results, sort_keys=True)).encode()
    ).hexdigest()
    result = {
        "rows": results,
        "orders": len(ready),
        "exceptions": exceptions,
        "preview": fingerprint,
    }
    if commit:
        if preview is not None and preview != fingerprint:
            raise RuntimeError(
                "Workbook or ERP records changed. Check the workbook again before importing."
            )
        require(
            not strict or not exceptions,
            "Resolve workbook exceptions before importing in all-or-nothing mode",
        )
        require(ready, "No new valid orders. Refresh the preview.")
        partner_ids = {
            partners[(kind, name)]["id"]
            for order in ready
            for kind, name in (("Buyer", order.buyer), ("Factory", order.factory))
        }
        c.execute(
            select(db.partners.c.id)
            .where(db.partners.c.id.in_(partner_ids))
            .order_by(db.partners.c.id)
            .with_for_update()
        ).all()
        locked_masters = db.partner_rows(c)
        current = db.canonical_partners(locked_masters)
        if any(
            current[(kind, r[kind])]["name"] != resolved(kind, r[kind])
            for _, r in data
            for kind in ("Buyer", "Factory")
            if (kind, r[kind]) in current
        ):
            raise RuntimeError(
                "Partner links changed. Check the workbook again before importing."
            )
        batch = {
            "digest": digest,
            "file": filename,
            "checked": len(results),
            "exceptions": exceptions,
            "login": u.login,
            "by": u.actor,
            "at": now(),
            "created": [],
        }
        bid = c.execute(batches.insert().values(body=batch)).inserted_primary_key[0]
        created = {}
        for order in ready:
            order.text = f"Excel batch #{bid} · {order.ref}"
            oid = db.create(c, order, u.actor, masters=locked_masters)
            batch["created"].append(
                {
                    "id": oid,
                    "ref": order.ref,
                    "buyer": order.buyer,
                    "lines": len(order.lines),
                }
            )
            created[(order.buyer.casefold(), order.ref.casefold())] = oid
        c.execute(batches.update().where(batches.c.id == bid).values(body=batch))
        for (_, raw_row), entry in zip(data, results, strict=True):
            if entry["Status"] == "Ready":
                entry.update(
                    Status="Imported",
                    Details=f"Imported in batch #{bid}",
                    **{"Order ID": created[key(raw_row)[:2]]},
                )
        result.update(batch=bid, created=batch["created"])
    return result


def attachment_text(wb):
    """Flatten value-only sheets without trusting formulas or external links."""
    sections = []
    require(len(wb.worksheets) <= 10, "Use up to 10 sheets")
    for sheet in wb.worksheets:
        if sheet.sheet_state != "visible":
            continue
        sheet.reset_dimensions()
        lines = []
        headers = []
        for index, row in enumerate(sheet.rows, 1):
            require(
                index <= 1001 and len(row) <= 30, "Use up to 1000 rows and 30 columns"
            )
            require(
                not any(c.data_type in ("f", "e") for c in row),
                "Paste Excel formulas as values first",
            )
            cells = [
                str(c.value if c.value is not None else "").strip()
                if not isinstance(c.value, datetime)
                else c.value.date().isoformat()
                for c in row
            ]
            if not any(cells):
                continue
            if (
                not headers
                and any(
                    x.lower()
                    in ("quantity", "qty", "po", "po number", "style", "unit price")
                    for x in cells
                )
                and all(not re.search(r"\d", x) for x in cells)
            ):
                headers = cells
                continue
            if not headers:
                lines.append(": ".join(cells) if len(cells) == 2 else " | ".join(cells))
                continue
            data = {k.lower(): v for k, v in zip(headers, cells) if k}
            parts = []
            for j, value in enumerate(cells):
                if not value:
                    continue
                label = headers[j] if j < len(headers) else ""
                key = label.lower()
                if key in ("qty", "quantity") and value.replace(",", "").isdigit():
                    value += " pcs"
                elif key == "gsm" and value.isdigit():
                    value += " GSM"
                elif key in ("price", "unit price") and data.get("currency"):
                    value = data["currency"] + " " + value
                parts.append(f"{label}: {value}" if label else value)
            lines.append(" | ".join(parts))
        if lines:
            sections.append(f"Sheet {sheet.title}\n" + "\n".join(lines))
    require(
        sections and sum(map(len, sections)) <= 55000, "Use a smaller nonempty workbook"
    )
    return "\f".join(sections)

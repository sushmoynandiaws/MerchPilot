"""Validate workbooks against the current order book before any commit."""

import os
from collections import Counter, defaultdict
from datetime import date, datetime
from io import BytesIO
from zipfile import ZipFile

from fastapi import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError

import store as db
from domain import Line, NewOrder, require, today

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


def workbook(sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        sheet = wb.create_sheet(title[:31])
        if not rows:
            rows = [{"Status": "No records in this period"}]
        sheet.append(list(rows[0]))
        for item in rows:
            sheet.append(list(item.values()))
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
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()


def download(sheets, name):
    return Response(
        workbook(sheets),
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


def rows(raw):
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


def inspect(c, u, raw, commit=False):
    u.allow(not u.masked)
    if commit:
        u.edit()
    data = rows(raw)
    partners = {(p.kind, p.name) for p in c.execute(db.partners.select())}
    existing = {(o["buyer"].casefold(), o["ref"].casefold()): o for o in u.orders(c)}

    def key(r):
        return tuple(r[k].casefold() for k in ("Buyer", "PO", "Style", "Colour"))

    count = Counter(key(r) for i, r in data)
    grouped = defaultdict(list)
    blocked = set()
    results = []
    for i, r in data:
        group = key(r)[:2]
        old = existing.get(group)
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
                        prev = match["buyer"].get(k)
                        if k not in ("style", "before") and value != prev:
                            errors.append(f"{k} • ERP {prev} → sheet {value}")
                    if match["buyer"].get("before"):
                        errors.append("Buyer deadline is strictly before this date")
                if old["factory"] != r["Factory"] or old["owner"] != r["Owner"]:
                    errors.append("Factory or owner differs")
            elif not errors:
                items = grouped[group]
                if items and (items[0][0]["Factory"], items[0][0]["Owner"]) != (
                    r["Factory"],
                    r["Owner"],
                ):
                    errors.append("Factory or owner differs within PO")
                items.append((r, line))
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
                "Status": "Exception" if errors else "Matched" if old else "Ready",
                "Details": " | ".join(errors)
                or ("Already recorded" if old else "New order line"),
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
    if commit:
        require(ready, "No new valid orders. Refresh the preview.")
        for order in ready:
            db.create(c, order, u.actor)
    return {
        "rows": results,
        "orders": len(ready),
        "exceptions": sum(r["Status"] in ("Exception", "Blocked") for r in results),
    }

import re
from datetime import datetime
from html import escape
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from domain import DHAKA


def local(at):
    return datetime.fromisoformat(at).astimezone(DHAKA).isoformat()[:10]


def rows(orders, events, start, end):
    last = {}
    latest = {}
    for e in events:
        if start <= local(e["at"]) <= end:
            last.setdefault(e["oid"], []).append(e)
            if e["action"] == "approve":
                latest[(e["oid"], e["line"])] = e
    result = []
    for o in orders:
        for idx, l in enumerate(o["lines"]):
            a = l["confirmed"]
            b = l["buyer"]
            issues = l["issues"]
            if not issues and not any(e["line"] == idx for e in last.get(o["id"], [])):
                continue
            decision = latest.get((o["id"], idx))
            result.append(
                {
                    "Order": o["code"] + " / " + o["ref"],
                    "Buyer / factory": o["buyer"] + " / " + o["factory"],
                    "Line": l["style"] + " / " + l["color"],
                    "Requested": b["qty"],
                    "Supplier": l["supplier"].get("qty", "-"),
                    "Approved": a.get("qty", "-"),
                    "Packed": l["counts"]["Packing"],
                    "Shipped": l["counts"]["Shipped"],
                    "Delivery": a.get("delivery", "Pending"),
                    "Open issues / owner / due / next step": "\n".join(
                        f"{i['title']} | {i['owner']} | {i['due']} | {i['next']}"
                        for i in issues
                    )
                    or "Clear",
                    "Reviewed by / Dhaka time": decision["actor"]
                    + " · "
                    + datetime.fromisoformat(decision["at"])
                    .astimezone(DHAKA)
                    .strftime("%d %b %H:%M")
                    if decision
                    else "-",
                }
            )
    return result


def export(data, title, fmt):
    buf = BytesIO()
    keys = list(data[0])
    if fmt == "xlsx":
        wb = Workbook()
        s = wb.active
        s.title = "Order report"
        s.append([title])
        s.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(keys))
        s.append(keys)
        for r in data:
            s.append(
                [
                    re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", "", v)
                    if isinstance(v, str)
                    else v
                    for v in r.values()
                ]
            )
        for i, row in enumerate(s.rows, 1):
            for c in row:
                if i <= 2:
                    c.fill = PatternFill("solid", fgColor="123F37")
                    c.font = Font(bold=True, color="FFFFFF")
                if isinstance(c.value, str):
                    c.data_type = "s"
                c.alignment = Alignment(vertical="center", wrap_text=True)
            s.row_dimensions[i].height = min(
                400, 36 + 20 * max(str(c.value).count("\n") for c in row)
            )
        for j, w in enumerate([23, 28, 23, 13, 13, 13, 11, 11, 16, 72, 24], 1):
            s.column_dimensions[get_column_letter(j)].width = w
        s.freeze_panes = "B3"
        s.auto_filter.ref = f"A2:K{s.max_row}"
        wb.save(buf)
    else:
        doc = SimpleDocTemplate(
            buf,
            pagesize=landscape(A4),
            leftMargin=24,
            rightMargin=24,
            topMargin=32,
            bottomMargin=32,
        )
        styles = getSampleStyleSheet()

        def para(v, head=False):
            t = escape(str(v)).replace("\n", "<br/>")
            return Paragraph(
                f'<font size="8" color="{"white" if head else "#183730"}">{t}</font>',
                styles["Normal"],
            )

        table = Table(
            [[para(k, True) for k in keys]]
            + [[para(v) for v in r.values()] for r in data],
            colWidths=[68, 76, 70, 54, 46, 50, 43, 46, 64, 182, 80],
            repeatRows=1,
            splitInRow=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#123F37")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#EDF6F2")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        doc.build(
            [
                Paragraph(title, styles["Heading2"]),
                Paragraph(
                    "Current values for active lines and open issues. Quantities in pieces.",
                    styles["Normal"],
                ),
                Spacer(1, 12),
                table,
            ]
        )
    return buf.getvalue()

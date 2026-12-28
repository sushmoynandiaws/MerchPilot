import csv
import re
from collections import defaultdict
from datetime import datetime
from html import escape
from io import BytesIO, StringIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from domain import DHAKA, LABEL, factory_for


def local(at):
    return datetime.fromisoformat(at).astimezone(DHAKA).isoformat()[:10]


def partner_label(order, kind):
    master = order.get(kind + "_master")
    return f"{master} (recorded as {order[kind]})" if master else order[kind]


def buyer_factory(order, line):
    name = factory_for(order, line)
    master = line.get("factory_master") if "factory" in line else order.get("factory_master")
    return partner_label(order, "buyer") + " / " + (
        f"{master} (recorded as {name})" if master else name
    )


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
            issues = l["issues"] + ([l["mailReview"]] if "mailReview" in l else [])
            if "allocation" not in l and not issues and not any(e["line"] == idx for e in last.get(o["id"], [])):
                continue
            decision = latest.get((o["id"], idx))
            result.append(
                {
                    "Order": o["code"] + " / " + o["ref"],
                    "Buyer / factory": buyer_factory(o, l),
                    "Line": l["style"] + " / " + l["color"],
                    "Buyer PO qty": (
                        l["poBuyer"]["qty"] if idx == l["allocation"]["source_line"] else "-"
                    ) if "allocation" in l else b["qty"],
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


def actions(orders, tasks):
    by_id = {o["id"]: o for o in orders}
    result, links = [], []
    for t in tasks:
        order = by_id.get(t.get("oid"))
        result.append(
            {
                "Reference": order["ref"] if order else t["id"],
                "Line": t["line"] + 1 if order else "—",
                "Factory": t.get("factory", "—"),
                "Action": t["title"],
                "Owner": t["owner"],
                "Due": t["due"],
                "Priority": t["priority"],
                "Email": t.get("tracking", "—"),
                "Next step": t["next"],
            }
        )
        links.append((t.get("oid"), t.get("line")))
    return result, links


def dataset(view, orders, events, start, end, checks=(), milestones=()):
    if view == "Monitoring":
        result = rows(orders, events, start, end)
        lookup = {
            (o["code"] + " / " + o["ref"], l["style"] + " / " + l["color"], buyer_factory(o, l)): (
                o["id"],
                i,
            )
            for o in orders
            for i, l in enumerate(o["lines"])
        }
        return result, [lookup[(r["Order"], r["Line"], r["Buyer / factory"])] for r in result]
    by_id = {o["id"]: o for o in orders}
    result, links = [], []
    if view == "PO revisions":
        for e in events:
            if e["action"] != "approve" or not start <= local(e["at"]) <= end:
                continue
            order = by_id[e["oid"]]
            line = order["lines"][e["line"]]
            for k, label in LABEL.items():
                old, new = e["before"].get(k), e["after"].get(k)
                if old == new:
                    continue
                sources = e["after"].get("_sources", {}).get(k, {})
                result.append(
                    {
                        "PO": order["ref"],
                        "Style / colour": line["style"] + " / " + line["color"],
                        "Version": e["version"],
                        "Date": local(e["at"]),
                        "Field": label,
                        "Before": str(old) if old is not None else "—",
                        "Approved": str(new),
                        "Evidence": ", ".join(
                            f"{side} #{n}" for side, n in sources.items()
                        )
                        or "See history",
                        "Reviewer": e["actor"],
                        "Reason": e["reason"],
                    }
                )
                links.append((e["oid"], e["line"]))
    elif view == "Production movements":
        quantities = defaultdict(lambda: defaultdict(int))
        for event in events:
            day = local(event["at"])
            if event["action"] == "production" and start <= day <= end:
                for stage, n in event["after"].items():
                    quantities[(day, event["oid"], event["line"])][stage] += n - event[
                        "before"
                    ].get(stage, 0)
        for (day, oid, i), stages in sorted(quantities.items()):
            l = by_id[oid]["lines"][i]
            result.append(
                {
                    "Date": day,
                    "Order": by_id[oid]["code"],
                    "PO": by_id[oid]["ref"],
                    "Style / colour": l["style"] + " / " + l["color"],
                    **{
                        k: stages[k]
                        for k in (
                            "Cutting",
                            "Sewing",
                            "Finishing",
                            "Packing",
                            "Shipped",
                        )
                    },
                }
            )
            links.append((oid, i))
    elif view == "Data exceptions":
        for check in checks:
            o = by_id[check["oid"]]
            l = o["lines"][check["line"]]
            for f in check["flags"]:
                result.append(
                    {
                        "Order": o["code"],
                        "PO": o["ref"],
                        "Style / colour": l["style"] + " / " + l["color"],
                        "Category": f["category"],
                        "Exception": f["detail"],
                        "Owner": f["owner"],
                        "Due": f["due"] or "—",
                        "Overdue": "Yes" if f["overdue"] else "No",
                        "Next action": f["next"],
                    }
                )
                links.append((o["id"], check["line"]))
    else:
        for m in sorted(milestones, key=lambda r: (r["due"], r["oid"], r["line"])):
            if not start <= m["due"] <= end:
                continue
            o = by_id[m["oid"]]
            result.append(
                {
                    "Order": o["code"],
                    "PO": o["ref"],
                    "Line": m["line"] + 1,
                    "Milestone": m["stage"],
                    "Due": m["due"],
                    "Owner": m["owner"],
                    "Status": "Complete" if m["done"] else m.get("status", "Open"),
                    "Outside target": "Yes" if m["latePlan"] else "No",
                    "Delivery target": m["target"],
                    "Buyer template": m.get("template") or "—",
                }
            )
            links.append((o["id"], m["line"]))
    for row, (oid, index) in zip(result, links, strict=True):
        order = by_id[oid]
        row["Buyer / factory"] = buyer_factory(order, order["lines"][index])
    return result, links


def export(data, title, fmt, *, details=None):
    buf = BytesIO()
    keys = list(data[0])
    if fmt == "csv":
        out = StringIO()
        writer = csv.writer(out)
        writer.writerow(keys)
        for row in data:
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and re.match(r"^[\s]*[=+@-]", v)
                    else v
                    for v in row.values()
                ]
            )
        return out.getvalue().encode("utf-8-sig")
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
        for j, w in enumerate(
            [
                min(62, max(13, len(k) + 4, max(len(str(r[k])) for r in data) + 2))
                for k in keys
            ],
            1,
        ):
            s.column_dimensions[get_column_letter(j)].width = w
        s.freeze_panes = "B3"
        s.auto_filter.ref = f"A2:{get_column_letter(len(keys))}{s.max_row}"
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

        weights = [
            min(52, max(11, int(len(k) * 0.75), max(len(str(row[k])) for row in data)))
            for k in keys
        ]
        table = Table(
            [[para(k, True) for k in keys]]
            + [[para(v) for v in r.values()] for r in data],
            colWidths=[792 * w / sum(weights) for w in weights],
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
                Paragraph(escape(title), styles["Heading2"]),
                *(
                    [para(f"{label} · {value}") for label, value in details.items() if value != ""]
                    if details else
                    [Paragraph("Quantities are shown in pieces where applicable.", styles["Normal"])]
                ),
                Spacer(1, 12),
                table,
            ]
        )
    return buf.getvalue()

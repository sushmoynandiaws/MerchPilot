"""Stateless training quotes and learner-owned revisions, separate from company orders."""
import re
import secrets
from decimal import Decimal as D
from io import BytesIO
from typing import Annotated, Literal
from zipfile import ZipFile

from fastapi import APIRouter, Body, HTTPException, Request
from openpyxl import load_workbook
from pydantic import Field, ValidationError, model_validator
from sqlalchemy import JSON, Column, ForeignKey, Integer, String, Table, func, select

import extract
import lab
import lab_learning as learning
import merch
import office
import vault
from domain import Model, require
from lab_styles import STYLES, neighbours

router = APIRouter(prefix="/api/lab/studio")
private = APIRouter(prefix=learning.PATH + "/studio")
revisions = Table(
    "lab_studio_revisions", learning.meta,
    Column("learner", ForeignKey(learning.accounts.c.id, ondelete="CASCADE"), primary_key=True),
    Column("reference", String(40), primary_key=True),
    Column("number", Integer, primary_key=True),
    Column("created", Integer, nullable=False),
    Column("data", JSON, nullable=False),
    Column("token", String(64), unique=True),
    Column("expires", Integer),
)
Amount = Annotated[D, Field(ge=0, le=100000, decimal_places=6)]
Positive = Annotated[D, Field(gt=0, le=10000, decimal_places=6)]
Reference = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./ -]{0,39}$")]
Upload = Annotated[bytes, Body(media_type="application/octet-stream", max_length=1000000)]


class Sheet(Model):
    template: str
    reference: Reference
    quantity: merch.Positive
    net: Positive
    spec: Amount
    marker: lab.Percent
    waste: lab.Percent
    source: Literal["A", "B"]
    rate_a: Positive
    moq_a: Amount
    rate_b: Positive
    moq_b: Amount
    trims: Amount
    pack: Amount
    smv: Positive
    cpm: Positive
    efficiency: lab.Percent
    finish: Amount
    setup: Amount
    overhead: Amount
    freight: Amount
    commission: lab.Percent
    margin: lab.Percent

    @model_validator(mode="after")
    def ranges(self):
        require(self.template in STYLES, "Choose a Studio template.")
        kind = STYLES[self.template]["basis"]
        require((kind == "yarn" and self.spec == 0) or (kind != "yarn" and 1 <= self.spec <= 2000),
                "Check the material GSM or usable width.")
        require(self.marker >= 1 if kind == "woven" else self.marker == 100, "Check marker efficiency.")
        require(self.efficiency >= 1, "Efficiency must be between 1 and 100%.")
        require(self.commission + self.margin < 100, "Margin and commission must total less than 100%.")
        require(self.net <= (10000 if kind == "yarn" else 100), "Check net consumption and units.")
        return self


def price(sheet):
    style = STYLES[sheet.template]
    basis = style["basis"]
    if basis == "knit":
        net = sheet.net * sheet.spec / 1000
    elif basis == "woven":
        net = sheet.net * 10000 / (sheet.spec * sheet.marker)
    else:
        net = sheet.net / 1000
    gross = net * (1 + sheet.waste / 100)
    needed = gross * sheet.quantity
    cm = sheet.smv * sheet.cpm * 100 / sheet.efficiency
    setup = sheet.setup / sheet.quantity
    cost = merch.Cost(kind="Costing", trims=sheet.trims, packaging=sheet.pack,
                      printing=sheet.finish, overhead=sheet.overhead, freight=sheet.freight,
                      commission_pct=sheet.commission, margin_pct=sheet.margin)
    sources = {}
    for source, rate, moq in (("A", sheet.rate_a, sheet.moq_a), ("B", sheet.rate_b, sheet.moq_b)):
        booking = max(moq, needed)
        fabric = booking * rate / sheet.quantity
        # Keep the calculated recurring CM decimal at full precision until quoting.
        quote = merch.cost_quote(cost, fabric + setup + cm, sheet.quantity, "USD")
        require(0 < D(quote["FOB"]) <= 1000000, "Check the unit cost, units and selling percentages.")
        sources[source] = {**quote, "booked": merch.money(booking), "extra": merch.money(booking - needed),
                           "fabric": merch.money(fabric)}
    return {"sources": sources, "gross": merch.money(gross), "needed": merch.money(needed),
            "cm": merch.money(cm), "setup": merch.money(setup), "unit": "m" if basis == "woven" else "kg"}


@router.get("")
def catalog():
    return list(STYLES.values())


@router.post("/price")
def calculate(sheet: Sheet, request: Request):
    lab.allow_request(request, "studio-price", 240)
    return price(sheet)


class Brief(Model):
    text: Annotated[str, Field(min_length=3, max_length=3000)]


def suggest(text):
    require(3 <= len(text) <= 20000, "Use a short, readable tech pack (up to 20,000 characters).")
    text = text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    fields = {
        "quantity": r"(?<![\d.,-])(\d+(?:,\d{3})*)\s*(?:pcs|pieces|units|পিস)\b",
        "gsm": r"(?<![\d.,-])(\d{2,4})\s*(?:gsm|জিএসএম)\b",
        "width": r"(?:usable\s+)?width\s*[:=]?\s*(\d+(?:\.\d+)?)\s*cm\b",
        "area": r"(?:panel\s+)?area\s*[:=]?\s*(\d+(?:\.\d+)?)\s*m(?:2|²)\b",
        "grams": r"(?:yarn|weight)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*g\b",
        "smv": r"\bsmv\s*[:=]?\s*(\d+(?:\.\d+)?)(?!\d|\.\d)",
        "waste": r"(?:waste|wastage)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%",
        "margin": r"margin\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%",
        "commission": r"commission\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%",
        "kg": r"(?:USD|\$)\s*(\d+(?:\.\d+)?)\s*/\s*kg\b",
        "m": r"(?:USD|\$)\s*(\d+(?:\.\d+)?)\s*/\s*m\b",
    }
    found, warnings = {}, []
    for key, pattern in fields.items():
        values = {v.replace(",", "") for v in re.findall(pattern, text, re.IGNORECASE)}
        if len(values) == 1 and len(next(iter(values))) <= 12:
            found[key] = values.pop()
        elif values:
            warnings.append(f"Check {key} manually. Conflicting or oversized values were ignored.")
    candidates = neighbours(text, int(found.get("gsm", 0)))
    require(candidates, "Name a garment and fabric, for example cotton crew neck T-shirt.")
    estimates = []
    for slug, _ in candidates:
        style = STYLES[slug]
        kind = style["basis"]
        mapping = {"quantity": "quantity", "smv": "smv", "waste": "waste", "commission": "commission",
                   "margin": "margin", "grams" if kind == "yarn" else "area": "net",
                   "m" if kind == "woven" else "kg": "rate_a"}
        if kind != "yarn":
            mapping["gsm" if kind == "knit" else "width"] = "spec"
        changes = {v: found[k] for k, v in mapping.items() if k in found}
        try:
            sheet = Sheet(**(style["defaults"] | changes))
            result = price(sheet)
        except ValueError:
            continue
        estimates.append({"sheet": sheet.model_dump(mode="json"), "used": list(changes),
                          "unapplied": sorted(found.keys() - mapping.keys()), "price": result["sources"]["A"]["FOB"]})
    require(estimates, "Check the measurements, units and percentages in the brief.")
    return {"estimates": estimates, "warnings": warnings}


@router.post("/suggest")
def ai(brief: Brief, request: Request):
    lab.allow_request(request, "studio-match", 30)
    return suggest(brief.text)


@router.post("/tech-pack")
def tech_pack(raw: Upload, request: Request):
    lab.allow_request(request, "studio-pack", 12)
    return suggest(extract.pdf_text(raw))


INPUTS = {
    "template": "Style code", "reference": "Buyer-visible reference", "quantity": "Quantity (pcs)",
    "net": "Panel area (m²) or yarn (g)", "spec": "GSM or width (cm), zero for yarn",
    "marker": "Marker efficiency (%)", "waste": "Waste add-on (%)", "source": "Supplier A or B",
    "rate_a": "A rate", "moq_a": "A minimum", "rate_b": "B rate", "moq_b": "B minimum",
    "trims": "Trims / pc", "pack": "Packaging / pc", "smv": "SMV (min)", "cpm": "USD / attended minute",
    "efficiency": "Line efficiency (%)", "finish": "Finishing / pc", "setup": "Setup / order",
    "overhead": "Overhead / pc", "freight": "Seller transport / pc", "commission": "Commission (%)",
    "margin": "Target margin (%)",
}


def workbook(s):
    t = STYLES[s.template]
    data = price(s)
    src = data["sources"][s.source]
    raw = s.model_dump()
    rows = [{"Field": k, "Value": raw[k], "Description": label} for k, label in INPUTS.items()]
    refs = {k: f"Inputs!B{i}" for i, k in enumerate(INPUTS, 2)}
    unit = data["unit"]
    gross = {"knit": "{net}*{spec}/1000", "woven": "{net}*10000/({spec}*{marker})", "yarn": "{net}/1000"}[t["basis"]]
    lines = [
        (f"Gross {unit}/pc", gross + "*(1+{waste}/100)", data["gross"]),
        (f"Required {unit}", "B2*{quantity}", data["needed"]),
        (f"Booked {unit}", 'MAX(B3,IF({source}="A",{moq_a},{moq_b}))', src["booked"]),
        ("Material / pc", 'B4*IF({source}="A",{rate_a},{rate_b})/{quantity}', src["fabric"]),
        ("CM / pc", "{smv}*{cpm}*100/{efficiency}", data["cm"]),
        ("Setup / pc", "{setup}/{quantity}", data["setup"]),
        ("Unit cost", "SUM(B5:B7)+{trims}+{pack}+{finish}+{overhead}+{freight}", src["unit_cost"]),
        ("Break-even", "B8*100/(100-{commission})", src["minimum"]),
        ("FOB / pc", "B8*100/(100-{commission}-{margin})", src["FOB"]),
        ("Total cost", "B8*{quantity}", src["total_cost"]),
        ("Target profit", "(B10*(1-{commission}/100)-B8)*{quantity}", src["total_profit"]),
    ]
    formulas = {f"B{i}": "=" + line[1].format(**refs) for i, line in enumerate(lines, 2)}
    details = {"Style": t["title"], "Material": t["fabric"], "Method": t["basis"], "Purchase unit": unit,
               "Trim kit": t["trim"], "Finish": t["finish"], "Currency": "USD",
               "Workbook": "Private training data. Share a buyer link instead of this workbook.",
               "Import": "Edit values in Inputs only. Keep the template code and headers. The Studio recalculates costs."}
    return office.download({
        "Inputs": rows,
        "Costing": [{"Cost item": label, "Live": None, "At export": D(value)} for label, _, value in lines],
        "Guide": [{"MerchPilot Lab": k, "Details": v} for k, v in details.items()],
    }, "MerchPilot-Studio-" + s.template, formulas={"Costing": formulas})


@router.post("/export")
def export(sheet: Sheet, request: Request):
    lab.allow_request(request, "studio-export", 30)
    return workbook(sheet)


def import_sheet(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            members = archive.infolist()
            require(len(members) <= 50 and sum(f.file_size for f in members) <= 3000000
                    and not any(f.filename.lower().endswith(".bin") or "externallinks/" in f.filename.lower()
                                for f in members), "Use a small Studio workbook without macros or external links.")
        book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        try:
            require("Inputs" in book.sheetnames, "Export a Studio workbook and edit its Inputs sheet.")
            tab = book["Inputs"]
            tab.reset_dimensions()
            data = {}
            for i, row in enumerate(tab.rows):
                require(i <= len(INPUTS) and 2 <= len(row) <= 3 and
                        not any(c.data_type in ("f", "e", "b", "d") for c in row),
                        "Inputs must contain plain text or numbers only.")
                key, value = row[0].value, row[1].value
                if not i:
                    require((key, value) == ("Field", "Value"), "Keep the Studio Inputs headers.")
                    continue
                require(key in INPUTS and key not in data and value is not None and len(str(value)) <= 40,
                        "Check duplicate, blank or unexpected input fields.")
                data[key] = value
            require(data.keys() == INPUTS.keys(), "The Inputs sheet is incomplete.")
            return Sheet(**data)
        finally:
            book.close()
    except ValidationError as exc:
        raise ValueError(f"Check Studio input: {exc.errors()[0]['loc'] or 'cost settings'}") from None
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Unreadable workbook. Use an unencrypted Studio .xlsx export.") from exc


@router.post("/import")
def upload(raw: Upload, request: Request):
    lab.allow_request(request, "studio-import", 20)
    sheet = import_sheet(raw)
    return {"sheet": sheet.model_dump(mode="json"), "price": price(sheet)["sources"][sheet.source]["FOB"]}


class Save(Model):
    owner: learning.Handle
    sheet: Sheet
    version: learning.Version
    note: Annotated[str, Field(max_length=120)] = ""


class Share(Model):
    owner: learning.Handle
    reference: Reference
    number: Annotated[int, Field(gt=0, le=100)]
    days: Literal[1, 7, 30] = 7


class Link(Model):
    token: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


def owner_id(c, request, owner):
    account = learning.locked_account(c, request)
    if account["handle"] != owner:
        raise HTTPException(409, "Lab account changed. Reload the Studio.")
    return account["id"]


def buyer_view(row):
    sheet = row.data["sheet"]
    offer = row.data["result"]["sources"][sheet["source"]]
    return {"reference": row.reference, "number": row.number, "title": row.data["title"],
            "fabric": row.data["fabric"], "quantity": sheet["quantity"], "FOB": offer["FOB"],
            "value": str(D(offer["FOB"]) * sheet["quantity"]), "expires": row.expires}


@private.get("")
def library(request: Request):
    with learning.engine().connect() as c:
        account = learning.signed_in(c, request)
        entries = c.execute(select(revisions).where(revisions.c.learner == account["id"])
                            .order_by(revisions.c.created.desc(), revisions.c.number.desc()))
        return {"owner": account["handle"], "entries": [
            {**row.data, "number": row.number, "created": row.created,
             "expires": row.expires if row.expires and row.expires > learning.now() else None}
            for row in entries
        ]}


@private.post("/save")
def save(body: Save, request: Request):
    lab.allow_request(request, "studio-save", 30)
    sheet = body.sheet
    style = STYLES[sheet.template]
    snapshot = {"sheet": sheet.model_dump(mode="json"), "result": price(sheet), "note": body.note,
                "title": style["title"], "fabric": style["fabric"]}
    with learning.engine().begin() as c:
        ident = owner_id(c, request, body.owner)
        mine = revisions.c.learner == ident
        current = c.scalar(select(func.max(revisions.c.number)).where(mine, revisions.c.reference == sheet.reference))
        if body.version != (current or 0):
            raise HTTPException(409, "A newer revision exists. Refresh history before saving.")
        require(c.scalar(select(func.count()).select_from(revisions).where(mine)) < 100,
                "Lab limit reached. Export your worksheet or remove an old revision series.")
        c.execute(revisions.insert().values(learner=ident, reference=sheet.reference, number=body.version + 1,
                                            data=snapshot, created=learning.now()))
    return {"number": body.version + 1}


@private.post("/{action}")
def manage_link(action: Literal["share", "revoke", "remove"], body: Share, request: Request):
    lab.allow_request(request, "studio-manage", 30)
    with learning.engine().begin() as c:
        ident = owner_id(c, request, body.owner)
        series = (revisions.c.learner == ident) & (revisions.c.reference == body.reference)
        scope = series & (revisions.c.number == body.number)
        row = c.execute(select(revisions).where(scope)).first()
        if not row:
            raise HTTPException(404, "Revision unavailable.")
        if action == "remove":
            if c.scalar(select(func.max(revisions.c.number)).where(series)) != body.number:
                raise HTTPException(409, "Refresh history before removing the series.")
            c.execute(revisions.delete().where(series))
            return {"removed": True}
        if action == "revoke":
            c.execute(revisions.update().where(scope).values(token=None, expires=None))
            return {"revoked": True}
        token = secrets.token_urlsafe(32)
        expires = learning.now() + body.days * 86400
        c.execute(revisions.update().where(scope).values(token=vault.fingerprint(token), expires=expires))
        return {"token": token, "expires": expires}


@router.post("/buyer")
def public_quote(body: Link, request: Request):
    lab.allow_request(request, "studio-quote", 90)
    with learning.engine().connect() as c:
        row = c.execute(select(revisions).where(revisions.c.token == vault.fingerprint(body.token),
                                                revisions.c.expires > learning.now())).first()
        if not row:
            raise HTTPException(404, "This quote has expired or was withdrawn.")
        return buyer_view(row)

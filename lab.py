"""Stateless training cases and downloads using synthetic apparel data."""

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal as D
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

import merch
import office
from domain import Model, require

router = APIRouter(prefix="/api/lab")
REVISION = "tshirt-v1"
FabricUnit = Literal["kg/pc", "g/pc", "kg/dozen"]
PositiveAmount = Annotated[D, Field(gt=0, le=10000, decimal_places=6)]
Percent = Annotated[D, Field(ge=0, le=100, decimal_places=4)]


class Fabric(Model):
    net: PositiveAmount
    unit: FabricUnit
    waste: Percent
    rate: PositiveAmount


class Trim(Model):
    net: PositiveAmount
    rate: PositiveAmount


class Sheet(Model):
    quantity: merch.Positive
    body: Fabric
    rib: Fabric
    label: Trim
    packaging: Trim
    cm: merch.Amount
    printing: merch.Amount
    overhead: merch.Amount
    seller_cost: merch.Amount
    commission: Percent
    margin: Percent
    offer: PositiveAmount


class Answers(Model):
    fabric: merch.Amount
    order_fabric: Annotated[D, Field(ge=0, le=10**16, decimal_places=6)]
    unit_cost: Annotated[D, Field(ge=0, le=10**16, decimal_places=6)]
    fob: Annotated[D, Field(ge=0, le=10**19, decimal_places=6)]


class Attempt(Model):
    revision: Literal["tshirt-v1"]
    sheet: Sheet
    answers: Answers


STARTER = Sheet(
    quantity=1200,
    body=Fabric(net=D("2.88"), unit="kg/dozen", waste=D("5"), rate=D("4.20")),
    rib=Fabric(net=D("18"), unit="g/pc", waste=D("5"), rate=D("5.00")),
    label=Trim(net=D("2"), rate=D("0.035")),
    packaging=Trim(net=D("1"), rate=D("0.07")),
    cm=D("0.60"), printing=D("0.12"), overhead=D("0.15"), seller_cost=D("0.06"),
    commission=D("3"), margin=D("12"), offer=D("2.50"),
)

CHECKS = (
    ("fabric", "Body fabric (kg/pc)", ".0001", "Net body fabric kg/pc-এ এনে একবার wastage যোগ করো।"),
    ("order_fabric", "Order body fabric (kg)", ".01", "Gross body fabric kg/pc-এর সঙ্গে অর্ডারের পিস সংখ্যা গুণ করো।"),
    ("unit_cost", "Total cost (USD/pc)", ".0001", "চারটি BOM row-এর সঙ্গে CM, print, overhead ও seller-side cost যোগ করো।"),
    ("fob", "Target FOB (USD/pc)", ".0001", "Commission আর target margin-কে দশমিকে এনে ১ থেকে বাদ দাও। Unit cost-কে সেই ফল দিয়ে ভাগ করো।"),
)

_rate_lock = Lock()
_window = -1
_hits = Counter()


def allow_request(request, action, limit):
    global _window
    minute = int(monotonic() // 60)
    key = request.client.host if request.client else "", action
    with _rate_lock:
        if minute != _window:
            _hits.clear()
            _window = minute
        if _hits[key] >= limit or (key not in _hits and len(_hits) >= 4096):
            raise HTTPException(429, "Too many attempts. Try again in a minute.", headers={"Retry-After": "60"})
        _hits[key] += 1


def rounded(value, precision):
    return str(value.quantize(D(precision), rounding=ROUND_HALF_UP))


def normalize_fabric(fabric):
    return (fabric.net / {"kg/pc": 1, "g/pc": 1000, "kg/dozen": 12}[fabric.unit]).quantize(
        D(".000001"), rounding=ROUND_HALF_UP
    )


def evaluate(attempt):
    sheet = attempt.sheet
    inputs = (
        ("Body fabric", "Fabric", "kg", normalize_fabric(sheet.body), sheet.body.waste, sheet.body.rate),
        ("Collar rib", "Fabric", "kg", normalize_fabric(sheet.rib), sheet.rib.waste, sheet.rib.rate),
        ("Labels", "Trims", "pcs", sheet.label.net, D(0), sheet.label.rate),
        ("Polybag", "Packaging", "pcs", sheet.packaging.net, D(0), sheet.packaging.rate),
    )
    bom = merch.BOM(kind="BOM", materials=[
        merch.Material(
            item=name, category=category, unit=unit, consumption=net,
            waste_pct=waste, rate=rate, available=D(0), supplier="Training supplier",
        )
        for name, category, unit, net, waste, rate in inputs
    ])
    materials = merch.calculate(bom, [], sheet.quantity, "USD")
    cost = merch.Cost(
        kind="Costing", cm=sheet.cm, printing=sheet.printing, overhead=sheet.overhead,
        freight=sheet.seller_cost, commission_pct=sheet.commission, margin_pct=sheet.margin, offer=sheet.offer,
    )
    quote = merch.cost_quote(cost, D(materials["materials_cost"]), sheet.quantity, "USD")
    unit_cost = D(materials["materials_cost"]) + sheet.cm + sheet.printing + sheet.overhead + sheet.seller_cost
    quote["offer_margin_pct"] = rounded((1 - sheet.commission / 100 - unit_cost / sheet.offer) * 100, ".01")
    lines = [
        {"name": name, "unit": unit, "net": net, "waste": waste, "rate": rate,
         "gross": D(row["gross"]), "required": D(row["required"]), "unit_cost": D(row["unit_cost"])}
        for (name, _, unit, net, waste, rate), row in zip(inputs, materials["requirements"], strict=True)
    ]
    expected = {"fabric": lines[0]["gross"], "order_fabric": lines[0]["required"],
                "unit_cost": D(quote["unit_cost"]), "fob": D(quote["FOB"])}
    notes = []
    for key, label, precision, hint in CHECKS:
        answer = getattr(attempt.answers, key)
        correct = rounded(answer, precision) == rounded(expected[key], precision)
        if not correct and key == "fabric" and sheet.body.unit == "kg/dozen":
            if rounded(answer, precision) == rounded(expected[key] * 12, precision):
                hint = "তোমার উত্তরটি kg/dozen-এ এসেছে। kg/pc পেতে ১২ দিয়ে ভাগ করো।"
        if not correct and key == "fob" and attempt.answers.unit_cost:
            from_answer = attempt.answers.unit_cost / (1 - (sheet.commission + sheet.margin) / 100)
            if rounded(answer, precision) == rounded(from_answer, precision):
                hint = "তোমার unit cost ধরে pricing rule ঠিক আছে। আগে cost-এর row-গুলো মিলিয়ে দেখো।"
        notes.append({"key": key, "label": label, "answer": str(answer),
                      "expected": rounded(expected[key], precision), "correct": correct, "hint": hint})
    return {"quote": quote, "materials": lines, "feedback": notes, "correct": sum(row["correct"] for row in notes)}


def export(attempt, result):
    sheet = attempt.sheet
    columns = []
    for line in result["materials"]:
        columns.append({
            "Line": line["name"], "Net per pc": line["net"], "Buy unit": line["unit"], "Waste %": line["waste"],
            "Rate USD": line["rate"], "Order requirement": line["required"], "USD per pc": line["unit_cost"],
            "Excel USD per pc": None,
        })
    for name, amount in (("CM", sheet.cm), ("Printing", sheet.printing),
                         ("Overhead", sheet.overhead), ("Seller-side cost", sheet.seller_cost)):
        columns.append(dict.fromkeys(columns[0]) | {"Line": name, "USD per pc": amount, "Rate USD": amount})
    quote = result["quote"]
    for label, key in (("Unit cost", "unit_cost"), ("Break-even", "minimum"), ("Target FOB", "FOB"),
                       ("Profit at offer", "unit_profit")):
        columns.append(dict.fromkeys(columns[0]) | {"Line": label, "USD per pc": D(quote[key])})
    settings = {
        "Case": "MerchPilot Lab · Training scenario · LAB-PO-7801",
        "Revision": REVISION, "Order pieces": sheet.quantity, "Currency": "USD",
        "Body source net": sheet.body.net, "Body source unit": sheet.body.unit,
        "Rib source net": sheet.rib.net, "Rib source unit": sheet.rib.unit,
        "Commission % of selling price": sheet.commission, "Margin % of selling price": sheet.margin,
        "Buyer offer USD/pc": sheet.offer, "Waste basis": "Add-on to net consumption",
        "Terms": "FOB Chattogram · fictional training case",
    }
    positions = {key: i for i, key in enumerate(settings, start=2)}
    commission = "Assumptions!B" + str(positions["Commission % of selling price"])
    margin = "Assumptions!B" + str(positions["Margin % of selling price"])
    offer = "Assumptions!B" + str(positions["Buyer offer USD/pc"])
    formulas = {
        **{f"H{i}": f"=B{i}*(1+D{i}/100)*E{i}" for i in range(2, 6)},
        **{f"H{i}": f"=E{i}" for i in range(6, 10)},
        "H10": "=SUM(H2:H9)", "H11": f"=H10/(1-{commission}/100)",
        "H12": f"=H10/(1-({commission}+{margin})/100)",
        "H13": f"={offer}*(1-{commission}/100)-H10",
    }
    return office.download({
        "Cost Sheet": columns,
        "Assumptions": [{"Setting": key, "Value": value} for key, value in settings.items()],
        "Feedback": [
            {"Measure": row["label"], "Your answer": D(row["answer"]), "Expected": D(row["expected"]),
             "Result": "Correct" if row["correct"] else "Review", "Check": row["hint"]}
            for row in result["feedback"]
        ],
    }, "MerchPilot-Lab-Tshirt-Costing", formulas={"Cost Sheet": formulas})


@router.get("/tshirt")
def tshirt():
    return {"revision": REVISION, "sheet": STARTER}


@router.post("/tshirt/{action}")
def check(attempt: Attempt, action: Literal["check", "export"], request: Request):
    allow_request(request, action, 120 if action == "check" else 30)
    require(attempt.sheet.commission + attempt.sheet.margin < 100, "Commission plus margin must be below 100%.")
    result = evaluate(attempt)
    return export(attempt, result) if action == "export" else result

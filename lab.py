"""Stateless training cases and downloads using synthetic apparel data."""

from collections import Counter
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal as D
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

import merch
import office
import lab_pilot
from domain import Model, require
from lab_content import CAPSTONE, DRILLS, FIELDS, STYLES, STYLE_INPUTS, activity

router = APIRouter(prefix="/api/lab")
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
    extras: dict[str, Trim] = Field(default_factory=dict, max_length=2)
    cm: merch.Amount
    printing: merch.Amount
    overhead: merch.Amount
    seller_cost: merch.Amount
    setup: merch.Amount = D(0)
    commission: Percent
    margin: Percent
    offer: PositiveAmount


Answer = Annotated[D, Field(ge=0, le=10**19, decimal_places=6)]
AnswerKey = Literal["fabric", "order_fabric", "unit_cost", "fob", "net_fabric", "trim_cost",
                    "setup_cost", "break_even", "material_cost"]


class Negotiation(Model):
    decision: Literal["accept", "counteroffer", "revise", "clarify"]
    basis: Literal["margin", "spec", "quantity"]
    price: Annotated[D, Field(gt=0, le=10000, decimal_places=2)] | None = None
    note: Annotated[str, Field(min_length=1, max_length=240)]


class Attempt(Model):
    revision: Literal["tshirt-v1", "polo-v1", "hoodie-v1"]
    variant: Annotated[int, Field(strict=True, ge=0, le=19)] = 0
    sheet: Sheet
    answers: dict[AnswerKey, Answer] = Field(min_length=1, max_length=5)
    negotiation: Negotiation | None = None


STARTER = Sheet(
    quantity=1200,
    body=Fabric(net=D("2.88"), unit="kg/dozen", waste=D("5"), rate=D("4.20")),
    rib=Fabric(net=D("18"), unit="g/pc", waste=D("5"), rate=D("5.00")),
    label=Trim(net=D("2"), rate=D("0.035")),
    packaging=Trim(net=D("1"), rate=D("0.07")),
    cm=D("0.60"), printing=D("0.12"), overhead=D("0.15"), seller_cost=D("0.06"),
    commission=D("3"), margin=D("12"), offer=D("2.50"),
)

def training_sheet(info, variant):
    sheet = Sheet.model_validate(STARTER.model_dump() | STYLE_INPUTS[info["style_id"]])
    if variant:
        step = {"g/pc": D(5), "kg/dozen": D(".12"), "kg/pc": D(".01")}[sheet.body.unit]
        sheet.body.net += step * variant
        sheet.body.rate += D(".03") * variant
        sheet.body.waste += D(".25") * variant
        sheet.quantity += 50 * variant
        sheet.setup += 5 * variant
        sheet.offer += D(".01") * variant
        for trim in sheet.extras.values():
            trim.rate += D(".005") * variant
    return sheet


def get_activity(slug):
    if slug not in STYLES and slug not in DRILLS and slug != CAPSTONE:
        raise HTTPException(404, "Training case unavailable.")
    return activity(slug)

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


def evaluate(attempt, info):
    sheet = attempt.sheet
    inputs = (
        ("Body fabric", "Fabric", "kg", normalize_fabric(sheet.body), sheet.body.waste, sheet.body.rate),
        (info["secondary"], "Fabric", "kg", normalize_fabric(sheet.rib), sheet.rib.waste, sheet.rib.rate),
        ("Labels", "Trims", "pcs", sheet.label.net, D(0), sheet.label.rate),
        (info["packaging"], "Packaging", "pcs", sheet.packaging.net, D(0), sheet.packaging.rate),
        *((name, "Trims", "pcs", sheet.extras[key].net, D(0), sheet.extras[key].rate)
          for key, name in info["trims"].items()),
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
    material_cost = D(materials["materials_cost"])
    setup_cost = sheet.setup / sheet.quantity
    quote = merch.cost_quote(cost, material_cost + setup_cost, sheet.quantity, "USD")
    unit_cost = material_cost + setup_cost + sheet.cm + sheet.printing + sheet.overhead + sheet.seller_cost
    quote["offer_margin_pct"] = rounded((1 - sheet.commission / 100 - unit_cost / sheet.offer) * 100, ".01")
    lines = [
        {"name": name, "unit": unit, "net": net, "waste": waste, "rate": rate,
         "gross": D(row["gross"]), "required": D(row["required"]), "unit_cost": D(row["unit_cost"])}
        for (name, _, unit, net, waste, rate), row in zip(inputs, materials["requirements"], strict=True)
    ]
    expected = {
        "fabric": lines[0]["gross"], "order_fabric": lines[0]["required"], "net_fabric": lines[0]["net"],
        "unit_cost": unit_cost, "fob": D(quote["FOB"]), "break_even": D(quote["minimum"]),
        "setup_cost": setup_cost, "material_cost": material_cost,
    }
    if sheet.extras:
        expected["trim_cost"] = lines[4]["unit_cost"]
    notes = []
    for field in info["fields"]:
        key = field["key"]
        label, unit, precision, hint = FIELDS[key]
        answer = attempt.answers[key]
        correct = rounded(answer, precision) == rounded(expected[key], precision)
        if not correct and key == "fabric" and sheet.body.unit == "kg/dozen":
            if rounded(answer, precision) == rounded(expected[key] * 12, precision):
                hint = "তোমার উত্তরটি kg/dozen-এ এসেছে। kg/pc পেতে ১২ দিয়ে ভাগ করো।"
        if not correct and key == "fob" and attempt.answers.get("unit_cost"):
            from_answer = attempt.answers["unit_cost"] / (1 - (sheet.commission + sheet.margin) / 100)
            if rounded(answer, precision) == rounded(from_answer, precision):
                hint = "তোমার unit cost ধরে pricing rule ঠিক আছে। আগে cost-এর row-গুলো মিলিয়ে দেখো।"
        notes.append({"key": key, "label": f"{label} ({unit})", "answer": str(answer),
                      "expected": rounded(expected[key], precision), "correct": correct, "hint": hint})
    result = {"quote": quote, "materials": lines, "feedback": notes, "correct": sum(row["correct"] for row in notes)}
    if attempt.negotiation:
        result["negotiation"] = review_negotiation(sheet, unit_cost, attempt.negotiation, notes)
    return result


def review_negotiation(sheet, unit_cost, proposal, notes):
    factor = 1 - (sheet.commission + sheet.margin) / 100
    decisions = {
        "accept": ("Accept buyer target", "margin"),
        "counteroffer": ("Counteroffer at full specification", "margin"),
        "revise": ("Revise scope subject to buyer approval", "spec"),
        "clarify": ("Clarify confirmed quantity and MOQ", "quantity"),
    }
    decision, reason = decisions[proposal.decision]
    price = sheet.offer if proposal.decision == "accept" else proposal.price
    revised_cost = unit_cost - (sheet.printing + sheet.setup / sheet.quantity) if proposal.decision == "revise" else unit_cost
    floor = (revised_cost / factor).quantize(D(".01"), rounding=ROUND_CEILING)
    if price is None:
        accepted = proposal.decision == "clarify"
        margin = None
        response = "Confirmed quantity ও MOQ আগে মেলাও। Buyer scope নিশ্চিত করলে quote পাঠাও।"
    else:
        accepted = price >= floor
        margin = rounded((1 - sheet.commission / 100 - revised_cost / price) * 100, ".01")
        if not accepted:
            response = "এই quote-এ target margin পাওয়া যাবে না। দাম বা scope আবার দেখো।"
        elif proposal.decision == "revise":
            response = "Print বাদ দিলে quote margin পূরণ করে। Buyer-এর লিখিত অনুমোদন ছাড়া scope পরিবর্তন করা যাবে না।"
        else:
            response = "Full specification-এর quote margin পূরণ করে। Buyer দামটি review করবে।"
        response += f" এই quote {sheet.quantity} পিস ধরে। কম quantity supplier MOQ-এর নিচে।"
    if proposal.basis != reason:
        response += " সিদ্ধান্তের সঙ্গে মিলিয়ে primary reason আবার বেছে নাও।"
    weights = {"material_cost": 25, "fabric": 15, "order_fabric": 10, "unit_cost": 20, "fob": 10}
    rubric = [{"label": row["label"], "earned": weights[row["key"]] if row["correct"] else 0,
               "max": weights[row["key"]]} for row in notes]
    rubric.extend([
        {"label": "Negotiation decision", "earned": 10 if accepted else 0, "max": 10},
        {"label": "Reason matches decision", "earned": 10 if accepted and proposal.basis == reason else 0, "max": 10},
    ])
    return {
        "decision": decision, "basis": proposal.basis, "note": proposal.note, "response": response,
        "buyer_offer": str(sheet.offer), "proposed_offer": str(price) if price is not None else None,
        "original_cost": rounded(unit_cost, ".0001"), "proposed_cost": rounded(revised_cost, ".0001"),
        "min_quote": str(floor), "proposal_margin": margin, "rubric": rubric,
        "score": sum(row["earned"] for row in rubric),
    }


def export(attempt, result, info):
    sheet = attempt.sheet
    columns = []
    for line in result["materials"]:
        columns.append({
            "Line": line["name"], "Net per pc": line["net"], "Buy unit": line["unit"], "Waste %": line["waste"],
            "Rate USD": line["rate"], "Order requirement": line["required"], "USD per pc": line["unit_cost"],
            "Excel USD per pc": None,
        })
    material_end = len(columns) + 1
    if sheet.setup:
        columns.append(dict.fromkeys(columns[0]) | {
            "Line": "One-time setup", "Rate USD": sheet.setup,
            "USD per pc": D(rounded(sheet.setup / sheet.quantity, ".0001")),
        })
    for name, amount in (("CM", sheet.cm), ("Printing", sheet.printing),
                         ("Overhead", sheet.overhead), ("Seller-side cost", sheet.seller_cost)):
        columns.append(dict.fromkeys(columns[0]) | {"Line": name, "USD per pc": amount, "Rate USD": amount})
    cost_row = len(columns) + 2
    quote = result["quote"]
    for label, key in (("Unit cost", "unit_cost"), ("Break-even", "minimum"), ("Target FOB", "FOB"),
                       ("Profit at offer", "unit_profit")):
        columns.append(dict.fromkeys(columns[0]) | {"Line": label, "USD per pc": D(quote[key])})
    settings = {
        "Case": f"MerchPilot Lab · {info['title']} · {info['po']}",
        "Revision": attempt.revision, "Variant": attempt.variant, "Order pieces": sheet.quantity, "Currency": "USD",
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
        **{f"H{i}": f"=B{i}*(1+D{i}/100)*E{i}" for i in range(2, material_end + 1)},
        **{f"H{i}": f"=E{i}" for i in range(material_end + 1, cost_row)},
        f"H{cost_row}": f"=SUM(H2:H{cost_row - 1})",
        f"H{cost_row + 1}": f"=H{cost_row}/(1-{commission}/100)",
        f"H{cost_row + 2}": f"=H{cost_row}/(1-({commission}+{margin})/100)",
        f"H{cost_row + 3}": f"={offer}*(1-{commission}/100)-H{cost_row}",
    }
    if sheet.setup:
        setup_row = material_end + 1
        formulas[f"H{setup_row}"] = f"=E{setup_row}/Assumptions!B{positions['Order pieces']}"
    sheets = {
        "Cost Sheet": columns,
        "Assumptions": [{"Setting": key, "Value": value} for key, value in settings.items()],
        "Feedback": [
            {"Measure": row["label"], "Your answer": D(row["answer"]), "Expected": D(row["expected"]),
             "Result": "Correct" if row["correct"] else "Review", "Check": row["hint"]}
            for row in result["feedback"]
        ],
    }
    if negotiation := result.get("negotiation"):
        sheets["Comparison"] = [
            {"Measure": "Unit cost (USD)", "Buyer scenario": D(negotiation["original_cost"]), "Proposal": D(negotiation["proposed_cost"])},
            {"Measure": "Offer (USD/pc)", "Buyer scenario": sheet.offer,
             "Proposal": D(negotiation["proposed_offer"]) if negotiation["proposed_offer"] is not None else ""},
            {"Measure": "Margin %", "Buyer scenario": D(quote["offer_margin_pct"]),
             "Proposal": D(negotiation["proposal_margin"]) if negotiation["proposal_margin"] is not None else ""},
        ]
        sheets["Negotiation"] = [{"Item": name, "Value": value} for name, value in (
            ("Decision", negotiation["decision"]), ("Reason", negotiation["basis"]), ("Learner note", negotiation["note"]),
            ("Buyer response", negotiation["response"]), ("Practice score / 100", negotiation["score"]),
        )]
        sheets["Rubric"] = negotiation["rubric"]
    filename = {"tshirt": "Tshirt", "polo": "Polo", "hoodie": "Hoodie", CAPSTONE: "Buyer-Negotiation"}.get(
        info["slug"], info["slug"]
    )
    return office.download(sheets, f"MerchPilot-Lab-{filename}-Costing", formulas={"Cost Sheet": formulas})


@router.get("/catalog")
def catalog():
    return [activity(slug) for slug in (*STYLES, *DRILLS, CAPSTONE)]


@router.get("/{slug}")
def brief(slug: str, variant: Annotated[int, Query(ge=0, le=19)] = 0):
    info = get_activity(slug)
    return {"revision": f"{info['style_id']}-v1", "variant": variant, "sheet": training_sheet(info, variant)}


def grade(slug, attempt):
    info = get_activity(slug)
    require(attempt.revision == f"{info['style_id']}-v1", "Reload this training case revision.")
    require(attempt.sheet.commission + attempt.sheet.margin < 100, "Commission plus margin must be below 100%.")
    require(attempt.sheet.extras.keys() == info["trims"].keys(), "Use the BOM rows for this case.")
    require(attempt.answers.keys() == {field["key"] for field in info["fields"]}, "Answer the fields in this activity.")
    if info["kind"] != "case":
        require(attempt.sheet == training_sheet(info, attempt.variant), "This exercise uses the supplied case inputs.")
    require(bool(attempt.negotiation) == (slug == CAPSTONE), "Complete the decision for the negotiation case only.")
    if attempt.negotiation:
        proposal = attempt.negotiation
        require(
            (proposal.decision in ("counteroffer", "revise")) == (proposal.price is not None),
            "Enter a proposed price for a counteroffer or revised scope only.",
        )
    return evaluate(attempt, info), info


@router.post("/{slug}/{action}")
def check(slug: str, attempt: Attempt, action: Literal["check", "export"], request: Request):
    allow_request(request, action, 120 if action == "check" else 30)
    result, info = grade(slug, attempt)
    if action == "export":
        return export(attempt, result, info)
    lab_pilot.record_check(request, slug, attempt.variant, result)
    return result

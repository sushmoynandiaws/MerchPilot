"""Server-owned scoring for the size-weighted sourcing assessment."""

from decimal import ROUND_HALF_UP, Decimal as D
from secrets import randbelow
from typing import Literal

from domain import Model
from lab import Answer

REVISION = "sourcing-v1"
PASS_MARK = 80


class Answers(Model):
    net: Answer
    gross: Answer
    order_kg: Answer
    supplier: Literal["A", "B"]
    unit_cost: Answer
    fob: Answer


def new_brief():
    variant = randbelow(40)
    quantity = 800 + 40 * variant
    low_qty = (quantity * (3 + variant % 3)) // 10
    top_qty = (quantity * 2) // 10
    return {
        "sizes": [
            {"size": "S", "pieces": low_qty, "grams": 186 + variant},
            {"size": "M", "pieces": quantity - low_qty - top_qty, "grams": 215 + variant},
            {"size": "L", "pieces": top_qty, "grams": 252 + variant},
        ],
        "waste": 5 + variant % 4,
        "suppliers": [
            {"name": "A", "rate": str(D("4.25") + D(".03") * variant), "moq": 260 if variant % 2 else 90},
            {"name": "B", "rate": str(D("4.85") + D(".025") * variant), "moq": 140},
        ],
        "other": "1.18", "setup": 48 + variant * 2,
        "commission": 3, "margin": 12 + variant % 3,
    }


def grade(brief, answers, revision):
    if revision != REVISION:
        raise LookupError("Assessment revision unavailable.")
    pieces = sum(size["pieces"] for size in brief["sizes"])
    net = sum(size["pieces"] * size["grams"] for size in brief["sizes"]) / D(1000 * pieces)
    gross = net * (1 + D(brief["waste"]) / 100)
    required = gross * pieces
    vendor = min(brief["suppliers"], key=lambda supplier: (
        max(required, D(supplier["moq"])) * D(supplier["rate"]), supplier["name"],
    ))
    material = max(required, D(vendor["moq"])) * D(vendor["rate"])
    unit_cost = (material + brief["setup"]) / pieces + D(brief["other"])
    fob = unit_cost / (1 - D(brief["commission"] + brief["margin"]) / 100)

    def matches(value, expected, precision):
        step = D(precision)
        return value.quantize(step, rounding=ROUND_HALF_UP) == expected.quantize(step, rounding=ROUND_HALF_UP)

    marks = [
        ("Weighted net fabric", 15, matches(answers.net, net, ".0001"), True),
        ("Gross fabric with waste", 10, matches(answers.gross, gross, ".0001"), False),
        ("Full order requirement", 20, matches(answers.order_kg, required, ".01"), True),
        ("Supplier with lowest purchase cost", 15, answers.supplier == vendor["name"], False),
        ("Unit cost with MOQ and setup", 20, matches(answers.unit_cost, unit_cost, ".0001"), False),
        ("FOB with commission and margin", 20, matches(answers.fob, fob, ".0001"), True),
    ]
    rubric = [
        {"skill": label, "earned": points if correct else 0, "max": points, "critical": critical}
        for label, points, correct, critical in marks
    ]
    total = sum(row["earned"] for row in rubric)
    return {
        "score": total,
        "passed": total >= PASS_MARK and all(correct for _, _, correct, critical in marks if critical),
        "rubric": rubric,
    }

"""Public, stateless calculator worksheets. Only the bundled catalog defines formulas."""
import ast
import math
import operator
import re
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from string import ascii_uppercase
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont, shapeStr
from reportlab.pdfgen.canvas import Canvas

import lab
import office
from domain import Model, require
from lab_calculator_content import CATALOG

router = APIRouter(prefix="/api/lab/calculators")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
FUNCTIONS = {"sqrt": lambda x: Fraction(str(math.sqrt(x))), "ceil": math.ceil, "floor": math.floor, "max": max}
LETTERS = re.compile(r"\b[A-Z]\b")
NUMBER = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,6})?")


class Worksheet(Model):
    values: Annotated[list[Annotated[str, Field(max_length=15)]], Field(min_length=1, max_length=6)]


def evaluate(node, values):
    # Fractions keep whole-carton boundaries exact, including decimal inputs.
    if isinstance(node, ast.Name):
        return values[node.id]
    if isinstance(node, ast.Constant):
        return Fraction(str(node.value))
    if isinstance(node, ast.BinOp):
        return OPS[type(node.op)](evaluate(node.left, values), evaluate(node.right, values))
    if isinstance(node, ast.Call):
        return Fraction(FUNCTIONS[node.func.id](*(evaluate(arg, values) for arg in node.args)))
    raise ValueError("Invalid catalog expression")


def fmt(n, digits=10):
    value = Decimal(n.numerator) / Decimal(n.denominator)
    result = value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return format(result.normalize(), "f") if result else "0"


def validate_rule(rule, scope):
    for part in rule.split(",") if rule else []:
        parts = re.split("(<[=]?)", part)
        for i in range(0, len(parts) - 2, 2):
            a, op, b = parts[i:i+3]
            if b not in scope or (a != "0" and a not in scope):
                continue
            left = 0 if a == "0" else scope[a]
            require(left < scope[b] if op == "<" else left <= scope[b],
                    f"Check the inputs / মান যাচাই করো · {part}")


def solve(tool, inputs):
    require(len(inputs) == len(tool["inputs"]), "Check the number of inputs")
    scope = {}
    for key, field, raw in zip(ascii_uppercase, tool["inputs"], inputs):
        flags = field[4] if len(field) > 4 else ""
        require(NUMBER.fullmatch(raw), f"{key} · Use up to 8 whole and 6 decimal digits / সর্বোচ্চ ৮ পূর্ণ ও ৬ দশমিক ঘর")
        n = Fraction(raw)
        require(n or "z" in flags, f"{key} > 0")
        require("n" not in flags or n.denominator == 1, f"{key} · Whole numbers only / পূর্ণসংখ্যা দাও")
        require("p" not in flags or n <= 100, f"{key} ≤ 100%")
        require("l" not in flags or n < 100, f"{key} < 100%")
        scope[key] = n
    validate_rule(tool["rule"], scope)
    results = []
    for i, (_, _, unit, expression) in enumerate(tool["steps"]):
        key = ascii_uppercase[len(scope)]
        working = LETTERS.sub(lambda m: fmt(scope[m[0]]), expression)
        n = evaluate(ast.parse(expression, mode="eval").body, scope)
        scope[key] = n
        validate_rule(tool["rule"], scope)
        digits = tool["digits"] if i == len(tool["steps"]) - 1 else 10
        value = fmt(n, digits)
        require(abs(n) < 10**12 and (not n or value != "0"),
                "Use values within display precision / প্রদর্শনসীমার মধ্যে মান দাও")
        results.append({"key": key, "value": value, "working": working})
    return results


@lru_cache(maxsize=1)
def catalog_data():
    items = []
    for tool in CATALOG.values():
        values = [str(f[3]) for f in tool["inputs"]]
        example = solve(tool, values)
        # Vary one field at a time, skipping impossible exercises and repeated answers.
        seen = {example[-1]["value"]}
        exercises = []
        for factor in (1.1, 0.9, 1.25, 0.75, 1.5, 2, 0.5, 3, 4, 5):
            for i, field in enumerate(tool["inputs"]):
                delta = field[3] * factor
                changed = round(delta) if len(field) > 4 and "n" in field[4] else round(delta, 5)
                attempt = values.copy()
                attempt[i] = str(changed)
                try:
                    result = solve(tool, attempt)[-1]["value"]
                except ValueError:
                    continue
                if result not in seen:
                    seen.add(result)
                    exercises.append(attempt)
            if len(exercises) >= 6:
                break
        items.append({**tool, "example": example, "exercises": exercises[:6]})
    return items


@router.get("")
def catalog():
    return catalog_data()


def workbook(tool, inputs, results):
    rows, formulas = [], {}
    for key, field, value in zip(ascii_uppercase, tool["inputs"], inputs):
        rows.append({"Ref": key, "Input or step": field[0], "বাংলা": field[1], "Unit": field[2],
                     "Value": Decimal(value), "Formula": "Input", "Original result": None})
    for step, result in zip(tool["steps"], results):
        rows.append({"Ref": result["key"], "Input or step": step[0], "বাংলা": step[1], "Unit": step[2],
                     "Value": None, "Formula": step[3], "Original result": Decimal(result["value"])})
        expr = LETTERS.sub(lambda m: "E" + str(ascii_uppercase.index(m[0]) + 2), step[3])
        expr = re.sub(r"(ceil|floor)\(([^()]+)\)", lambda m:
                      ("ROUNDUP" if m[1] == "ceil" else "ROUNDDOWN") + "(" + m[2] + ",0)", expr)
        formulas[f"E{len(rows)+1}"] = "=" + expr.upper()
    guide = [{"MerchPilot Lab": label, "Details": text} for label, text in
             [("Calculator", tool["title"][0]), ("হিসাব", tool["title"][1]), ("Method", tool["note"][0]),
              ("পদ্ধতি", tool["note"][1]), ("Rule", tool["rule"] or "Use valid inputs"),
              ("Practice", f"Change input cells in column E. Round the final result to {tool['digits']} decimal places.")]]
    return office.download({"Calculator": rows, "Guide": guide}, "MerchPilot-" + tool["slug"],
                           formulas={"Calculator": formulas})


_pdf_lock = Lock()


def pdf(tool, inputs, results):
    stream = BytesIO()
    c = Canvas(stream, pagesize=A4)
    c.setTitle("MerchPilot Lab - " + tool["title"][0])
    ink, muted, accent = "#132E2B", "#496562", "#076650"
    if "LabBangla" not in pdfmetrics.getRegisteredFontNames():
        path = Path(__file__).parent / "public/about/media/bengali.ttf"
        pdfmetrics.registerFont(TTFont("LabBangla", str(path)))

    def text(x, y, s, size=11, color=ink, font="Helvetica", width=500):
        if font == "LabBangla" and not re.search("[\u0980-\u09ff]", s):
            font = "Helvetica"
            s = s.replace("√Ne", "sqrt(Ne)")
        if font == "LabBangla":
            s = shapeStr(s, font, size)
        c.setFillColor(color)
        c.setFont(font, min(size, size * width / max(1, pdfmetrics.stringWidth(s, font, size))))
        c.drawString(x, y, s)

    text(42, 791, "MERCHPILOT   /   LAB                                          TEXTILE CALCULATORS", 11, accent, "Helvetica-Bold")
    text(42, 750, tool["title"][0], 24, ink, "Helvetica-Bold")
    text(42, 725, tool["title"][1], 15, accent, "LabBangla")
    y = 697
    for note, font in zip(tool["note"], ("Helvetica", "LabBangla")):
        line = ""
        for word in note.split():
            candidate = (line + " " + word).strip()
            if pdfmetrics.stringWidth(candidate, font, 11) > 498:
                text(42, y, line, 11, muted, font)
                line, y = word, y - 16
            else:
                line = candidate
        text(42, y, line, 11, muted, font)
        y -= 21
    y -= 14
    text(42, y, "INPUTS", 10, accent, "Helvetica-Bold")
    for key, field, raw in zip(ascii_uppercase, tool["inputs"], inputs):
        y -= 25
        text(42, y, key, 11, accent, "Helvetica-Bold")
        text(68, y, field[0], width=165)
        text(238, y, field[1], font="LabBangla", width=165)
        text(410, y, raw + " " + field[2], 11, ink, "LabBangla", width=138)
    y -= 39
    text(42, y, "WORKING    /    Full precision is retained between steps.", 10, accent, "Helvetica-Bold")
    for step, r in zip(tool["steps"], results):
        y -= 26
        text(42, y, r["key"] + "    " + step[0], 12, ink, "Helvetica-Bold", 240)
        text(292, y, step[1], 12, accent, "LabBangla", 245)
        y -= 19
        text(68, y, step[3] + "   =   " + r["working"] + "   =   " + r["value"] + " " + step[2],
             11, muted, "LabBangla", 480)
        y -= 10
    c.setFillColor(accent)
    c.roundRect(42, y - 82, 508, 60, 9, stroke=0, fill=1)
    text(60, y - 45, tool["steps"][-1][0], 11, "#FFFFFF", "Helvetica-Bold")
    text(60, y - 68, results[-1]["value"] + " " + tool["steps"][-1][2], 17, "#FFFFFF", "LabBangla")
    text(42, 40, "MerchPilot Lab    /    Training worksheet                                        1 of 1", 10, muted)
    c.showPage()
    c.save()
    return Response(stream.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="MerchPilot-{tool["slug"]}.pdf"'})


@router.post("/{slug}/{action}")
def calculate(slug: str, action: Literal["solve", "xlsx", "pdf"], body: Worksheet, request: Request):
    if slug not in CATALOG:
        raise HTTPException(404, "Unknown calculator")
    lab.allow_request(request, "calculator-" + action, 180 if action == "solve" else 30)
    tool = CATALOG[slug]
    results = solve(tool, body.values)
    if action == "xlsx":
        return workbook(tool, body.values, results)
    if action == "pdf":
        # ReportLab keeps font subset state across canvases.
        with _pdf_lock:
            return pdf(tool, body.values, results)
    return results

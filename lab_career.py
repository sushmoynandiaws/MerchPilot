"""Fictional hiring exercises. Only opt-in, anonymous score summaries are persisted."""
import re
import secrets
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from openpyxl import load_workbook
from pydantic import Field
from sqlalchemy import JSON, Column, ForeignKey, Integer, String, Table, select

import lab
import lab_calculators as calculators
import lab_cv
import lab_learning as learning
import office
import vault
from domain import Model, require

router = APIRouter(prefix="/api/lab/career")
router.include_router(lab_cv.router)
private = APIRouter(prefix=learning.PATH + "/career")
portfolios = Table(
    "lab_skill_links", learning.meta,
    Column("learner", ForeignKey(learning.accounts.c.id, ondelete="CASCADE"), primary_key=True),
    Column("token", String(64), nullable=False, unique=True),
    Column("expires", Integer, nullable=False),
    Column("summary", JSON, nullable=False),
)


@router.get("/numbers")
@lru_cache(maxsize=1)
def numbers():
    bank = []
    for tool in calculators.catalog_data():
        for index, values in enumerate(tool["exercises"][:5]):
            inputs = " · ".join(f"{field[0]} {value} {field[2]}" for field, value in zip(tool["inputs"], values))
            result = calculators.solve(tool, values)
            answer = "\n".join(f"{step[0]} = {r['working']} = {r['value']} {step[2]}"
                               for step, r in zip(tool["steps"], result))
            bank.append({"id": f"math-{tool['slug']}-{index}", "topic": tool["group"][0],
                         "prompt": f"{inputs}. How would you calculate {tool['title'][0]}?",
                         "answer": tool["note"][0] + "\n" + answer,
                         "link": "/lab/calculators/#" + tool["slug"]})
    return bank


Variant = Annotated[int, Field(strict=True, ge=0, le=9999)]
Cell = Annotated[str, Field(min_length=1, max_length=70)]
HEADERS = ("Size", "Ordered", "Packed")


class Submission(Model):
    variant: Variant
    answers: Annotated[list[Cell], Field(min_length=10, max_length=10)]


def rows(v):
    base = 100 + 10 * (v % 18)
    short = 10 + 5 * (v // 18 % 7)
    return [("S", base, base), ("M", base * 2, base * 2 - short),
            ("L", base * 2, base * 2 - 10), ("XL", base, base)]


def exercise(v):
    sizes = rows(v)
    total, packed = (sum(row[i] for row in sizes) for i in (1, 2))
    hold = 12 + v % 20
    rate = 420 + v % 65
    carton = 18 + v % 9
    po = f"LAB-HR-{v:04d}"
    brief = [
        (f"Buyer revision 2 · {po} · The size table replaces the original PO for {total - 100} pcs. "
        "Navy is approved. Black needs another sample. Delivery by 20 March is requested."),
        (f"Factory reply · We confirm {total - 100} pcs at USD {rate/100:.2f} per piece. "
        "We aim to finish by 15 March, subject to fabric availability."),
        (f"QC log · {hold} packed pieces are on hold. All other packed units pass inspection. "
        f"Cartons hold {carton} pieces each. Any partial shipment needs written buyer clearance."),
    ]
    tasks = []
    key = []

    def add(skill, question, expected, why, choices=(), critical=False):
        options = list(choices)
        if choices:
            shift = (v * 3 + len(tasks)) % len(choices)
            options = options[shift:] + options[:shift]
        tasks.append({"skill": skill, "question": question, "options": options, "critical": critical})
        key.append((expected, why))

    add("Excel", "B6 · Total ordered. Use SUM on the four sizes.", "=SUM(B2:B5)", f"Ordered total = {total} pcs.")
    add("Excel", "C6 · Total packed. Use SUM on the four sizes.", "=SUM(C2:C5)", f"Packed total = {packed} pcs.")
    add("Excel", "D6 · Subtract packed from ordered using the two total cells.", "=B6-C6",
        f"Unpacked = {total} − {packed} = {total - packed} pcs.")
    add("Order control", "Which quantity should you report as confirmed?", "Flag the mismatch",
        "Keep revision 2 as the request. Obtain a revised factory confirmation before reporting a match.",
        ["Flag the mismatch", "The revised quantity", "The original quantity"], True)
    add("Order control", "Which colour can proceed beyond sample approval?", "Navy only",
        "Only navy has approval. Keep the black revision open.", ["Navy only", "Both colours", "Black only"])
    add("Communication", "How should the 15 March date appear in your report?", "Conditional production target",
        "Fabric availability is pending. A production target does not confirm delivery.",
        ["Confirmed delivery", "Conditional production target", "Buyer deadline"])
    good = packed - hold
    add("Dispatch", "How many packed pieces have passed QC?", str(good), f"{packed} − {hold} = {good} pcs.")
    add("Dispatch", "How many completely full cartons could those passed units fill?", str(good // carton),
        f"Take the whole part of {good} ÷ {carton}. The remainder is {good % carton} pcs.")
    add("Commercial", "Invoice value of all passed pieces at the quoted rate, in USD. Enter numbers only.",
        f"{good * rate / 100:.2f}", f"{good} × USD {rate/100:.2f}. This is a draft value, not shipment authority.")
    add("Dispatch", "Your forwarder requests immediate collection. What is the next step?", "Isolate the hold and request clearance",
        "Keep held units out. Reconcile the shortage and get written partial shipment approval before release.",
        ["Ship all packed stock", "Send passed pieces now", "Isolate the hold and request clearance"], True)
    return {"variant": v, "po": po, "brief": brief, "rows": sizes, "tasks": tasks}, key


@router.get("/assessment")
def new_assessment():
    return exercise(secrets.randbelow(10000))[0]


def grade(body):
    case, key = exercise(body.variant)
    marks = []
    for i, ((expected, explanation), task, answer) in enumerate(zip(key, case["tasks"], body.answers)):
        if i < 3:
            formula = re.sub(r"[ \t]", "", answer).upper()
            correct = formula.replace("$", "") == expected and bool(re.fullmatch(
                r"=SUM\(\$?[BC]\$?2:\$?[BC]\$?5\)" if i < 2 else r"=\$?B\$?6-\$?C\$?6", formula))
        elif task["options"]:
            require(answer in task["options"], "Select an answer from the current case.")
            correct = answer == expected
        else:
            require(re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", answer), "Enter a number with up to two decimals.")
            correct = Decimal(answer) == Decimal(expected)
        marks.append({**task, "correct": correct, "expected": expected, "why": explanation})
    score = sum(10 for m in marks if m["correct"])
    passed = score >= 80 and all(m["correct"] for m in marks if m["critical"])
    return {"score": score, "passed": passed, "marks": marks}


@router.post("/grade")
def check(body: Submission, request: Request):
    lab.allow_request(request, "career-test", 30)
    return grade(body)


@router.get("/workbook")
def workbook(variant: int = Query(ge=0, le=9999)):
    case, _ = exercise(variant)
    sheet = [dict(zip(HEADERS, row)) | {"Unpacked": ""} for row in case["rows"]]
    sheet.append({"Size": "Totals"})
    return office.download({"Packing": sheet, "Instructions": [
        {"Case": case["po"], "Task": task["question"]} for task in case["tasks"][:3]
    ]}, case["po"])


@router.post("/excel")
def read_excel(raw: lab_cv.File, request: Request, variant: int = Query(ge=0, le=9999)):
    lab.allow_request(request, "career-excel", 12)
    try:
        lab_cv.check_archive(raw)
        book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
        try:
            tab = book["Packing"]
            values = list(tab.iter_rows(max_row=6, max_col=4, values_only=True))
            require(book["Instructions"]["A2"].value == f"LAB-HR-{variant:04d}"
                    and values[0][:3] == HEADERS and [r[:3] for r in values[1:5]] == rows(variant),
                    "Download the current workbook and keep its original rows.")
            formulas = values[5][1:]
            require(all(isinstance(f, str) and len(f) <= 70 and re.fullmatch(r"=[A-Za-z0-9$:() +*/.\-]+", f)
                        for f in formulas), "Enter formulas in B6, C6 and D6. Do not paste values.")
            return {"formulas": formulas}
        finally:
            book.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Open a valid Career Lab .xlsx workbook.") from exc


class Publish(Model):
    owner: learning.Handle
    submission: Submission


class Revoke(Model):
    owner: learning.Handle


class Link(Model):
    token: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


def owner_id(c, request, owner):
    user = learning.locked_account(c, request)
    if user["handle"] != owner:
        raise HTTPException(409, "Lab account changed. Reload before sharing.")
    return user["id"]


@private.get("")
def status(request: Request):
    with learning.engine().connect() as c:
        user = learning.signed_in(c, request)
        expires = c.scalar(select(portfolios.c.expires).where(portfolios.c.learner == user["id"],
                                                               portfolios.c.expires > learning.now()))
        return {"owner": user["handle"], "expires": expires}


@private.post("/share")
def publish(body: Publish, request: Request):
    lab.allow_request(request, "career-publish", 12)
    with learning.engine().begin() as c:
        ident = owner_id(c, request, body.owner)
        result = grade(body.submission)
        require(result["passed"], "Pass the practical test before sharing.")
        skills = {}
        for m in result["marks"]:
            group = skills.setdefault(m["skill"], {"earned": 0, "max": 0})
            group["max"] += 10
            group["earned"] += 10 if m["correct"] else 0
        token = secrets.token_urlsafe(32)
        expires = learning.now() + 7 * 86400
        c.execute(portfolios.delete().where(portfolios.c.learner == ident))
        c.execute(portfolios.insert().values(learner=ident, token=vault.fingerprint(token), expires=expires,
                                            summary={"score": result["score"], "skills": skills}))
    return {"token": token, "expires": expires}


@private.post("/revoke")
def revoke(body: Revoke, request: Request):
    with learning.engine().begin() as c:
        c.execute(portfolios.delete().where(portfolios.c.learner == owner_id(c, request, body.owner)))
    return {"ok": True}


@router.post("/portfolio")
def portfolio(body: Link, request: Request):
    lab.allow_request(request, "career-public", 60)
    with learning.engine().connect() as c:
        row = c.execute(select(portfolios).where(portfolios.c.token == vault.fingerprint(body.token),
                                                  portfolios.c.expires > learning.now())).first()
        if not row:
            raise HTTPException(404, "This skill report has expired or been revoked.")
        return {**row.summary, "expires": row.expires}

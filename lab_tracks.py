"""Public expanded cases and isolated learner progress for the same exercises."""

from decimal import Decimal as D
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field, TypeAdapter, ValidationError

import lab
import lab_institute
import lab_learning as learning
import office
from domain import Model, require
from lab_track_content import SIMULATIONS, TRACKS, costing

router = APIRouter(prefix="/api/lab/tracks")
learner_router = APIRouter(prefix=learning.PATH + "/tracks")
Variant = Annotated[int, Field(strict=True, ge=0, le=9)]
TextAnswer = Annotated[str, Field(max_length=110)]
numeric_answer = TypeAdapter(lab.Answer)


class TrackAttempt(Model):
    revision: Annotated[str, Field(max_length=24)]
    variant: Variant
    answers: dict[str, TextAnswer] = Field(max_length=5)


class SaveTrack(TrackAttempt):
    version: learning.Version


def track(slug):
    if slug not in TRACKS:
        raise LookupError("Expanded training activity unavailable.")
    title, kind = TRACKS[slug]
    return {"slug": slug, "title": title, "kind": kind, "revision": slug + "-v1"}


def material(slug, variant):
    info = track(slug)
    if info["kind"] == "costing":
        notes, specs, fields = costing(slug, variant)
        facts = [{"label": label, "value": f"{amount} {unit}"} for label, amount, unit in specs.values()]
    else:
        require(variant == 0, "This simulation uses one order scenario.")
        notes, spec, fields = SIMULATIONS[slug]
        facts = [{"label": label, "value": value} for label, value in spec]
        specs = {}
    return info | {"notes": notes, "facts": facts, "variant": variant}, specs, fields


def validate_attempt(body, info, fields, *, check):
    require(body.revision == info["revision"], "Reload the current training revision.")
    by_key = {field["key"]: field for field in fields}
    require(body.answers.keys() <= by_key.keys(), "Use only the answer fields for this case.")
    if check:
        require(body.answers.keys() == by_key.keys() and all(body.answers.values()), "Complete every case answer.")
    numbers = {}
    for key, value in body.answers.items():
        if value == "" and not check:
            continue
        field = by_key[key]
        if "options" in field:
            require(value in field["options"], "Choose one of the supplied decisions.")
        else:
            try:
                numbers[key] = numeric_answer.validate_python(value)
            except ValidationError:
                raise ValueError("Enter a valid non-negative numeric answer.") from None
            if field["precision"] == "1":
                require(numbers[key] == numbers[key].to_integral_value(), "Use whole pieces or cones.")
    return numbers


def grade(body, info, fields):
    numbers = validate_attempt(body, info, fields, check=True)
    feedback = []
    for row in fields:
        value = body.answers[row["key"]]
        if "options" in row:
            expected = row["expected"]
            correct = value == expected
            explanation = row["reason"]
        else:
            expected = lab.rounded(row["expected"], row["precision"])
            correct = lab.rounded(numbers[row["key"]], row["precision"]) == expected
            explanation = {
                "marker": "Divide the net panel area by usable width × marker efficiency.",
                "order": "Use the adjusted marker length for every piece and apply cutting or spreading loss once.",
                "cut": "Divide delivery quantity by the expected good-piece rate. Round up to a whole piece.",
                "wash": "Round up the number of wash batches and allocate the total wash bill over delivered pieces.",
                "required": "Convert g to kg and divide the order net requirement by the yarn recovery rate.",
                "cones": "Use the larger of gross yarn requirement and MOQ, then round up to full cones.",
                "allocated": "Multiply the number of whole cones by the weight per cone.",
                "cost": "Include all purchased material and processing costs. Allocate them over delivered pieces.",
                "fob": "Divide unit cost by 1 minus the selling-price commission and the target margin.",
            }[row["key"]]
        feedback.append({"label": row["label"], "answer": value, "expected": expected,
                         "correct": correct, "explanation": explanation})
    return {"correct": sum(row["correct"] for row in feedback), "total": len(feedback), "feedback": feedback}


def cost_sheet(specs, fields, result):
    assumptions = [{"Input": label, "Value": amount, "Unit": unit} for label, amount, unit in specs.values()]
    positions = {key: f"Assumptions!B{i}" for i, key in enumerate(specs, 2)}
    rows = [{
        "Measure": row["label"], "Calculation": None, "Rounded result": D(feedback["expected"]),
        "Unit": row["unit"], "Learner answer": D(feedback["answer"]), "Correct": feedback["correct"],
    } for row, feedback in zip(fields, result["feedback"])]
    formulas = {f"B{i}": row["formula"].format(**positions) for i, row in enumerate(fields, 2)}
    return {"Cost Sheet": rows, "Assumptions": assumptions}, {"Cost Sheet": formulas}


def workbook(info, specs, fields, result):
    sheets, formulas = cost_sheet(specs, fields, result)
    return office.download(sheets | {
        "Case": [{"Measure": key, "Value": value} for key, value in (
            ("Case", "MerchPilot Lab · " + info["title"]), ("Revision", info["revision"]),
            ("Practice set", info["variant"] + 1), ("Basis", info["notes"]),
        )],
    }, "MerchPilot-Lab-" + info["title"].replace(" ", "-") + "-Costing", formulas=formulas)


@router.get("")
def catalog():
    return [track(slug) for slug in TRACKS]


@router.get("/{slug}")
def brief(slug: str, variant: Annotated[int, Query(ge=0, le=9)] = 0):
    info, _, fields = material(slug, variant)
    return info | {"fields": [
        {key: field[key] for key in ("key", "label", "unit", "precision", "options") if key in field} for field in fields
    ]}


@router.post("/{slug}/{action}")
def check(slug: str, action: Literal["check", "export"], body: TrackAttempt, request: Request):
    lab.allow_request(request, "expanded-" + action, 100 if action == "check" else 30)
    info, specs, fields = material(slug, body.variant)
    result = grade(body, info, fields)
    if action == "export":
        require(info["kind"] == "costing", "Excel export is available for costing activities.")
        return workbook(info, specs, fields, result)
    return result


@learner_router.get("/{slug}")
def saved(slug: str, request: Request):
    track(slug)
    return learning.get_saved_practice(slug, request)


@learner_router.post("/{slug}/{action}")
def sync(slug: str, action: Literal["save", "check"], body: SaveTrack, request: Request):
    lab.allow_request(request, "expanded-progress", 100)
    info, _, fields = material(slug, body.variant)
    if action == "check":
        result = grade(body, info, fields)
    else:
        validate_attempt(body, info, fields, check=False)
        result = None
    with learning.engine().begin() as c:
        ident = learning.locked_account(c, request)["id"]
        draft = body.model_dump(mode="json", exclude={"version"})
        version = learning.persist_practice(c, ident, slug, body.version, draft, result, len(fields))
        if result and result["correct"] == result["total"]:
            lab_institute.record_completion(c, ident, slug)
    return {"version": version, "result": result}

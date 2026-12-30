"""Replay and export one fictional Lab PO without writing to the ERP."""

from decimal import Decimal as D
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import Field, ValidationError

import lab
import lab_learning as learning
import lab_tracks
import office
import reports
from domain import Model, require
from lab_journey_content import (
    APPROVED_FOB, BALANCE_APPROVAL_STEP, BALANCE_QUANTITY, BALANCE_SHIPMENT_STEP, COST_BASIS, COST_FIELDS,
    COST_INPUTS, ORDER_QUANTITY, PARTIAL_QUANTITY, PARTIAL_SHIPMENT_STEP, PO, PREVIOUS_REVISION,
    REINSPECTION_STEP, REVISION, REWORK_STEP, SLUG, STAGES, TITLE,
)

router = APIRouter(prefix="/api/lab/journey")
learner_router = APIRouter(prefix=learning.PATH + "/journey")
Answers = Annotated[dict[str, Annotated[str, Field(max_length=100)]], Field(max_length=5)]
ExportKind = Literal["excel", "decisions", "daily"]


class History(Model):
    revision: Literal[PREVIOUS_REVISION, REVISION] = REVISION
    steps: Annotated[list[Answers], Field(max_length=len(STAGES))] = Field(default_factory=list)


class GuestStep(History):
    answers: Answers


class LearnerVersion(Model):
    version: learning.Version


class LearnerStep(LearnerVersion):
    answers: Answers


def grade(stage, answers):
    fields = stage["fields"]
    require(answers.keys() == {field["key"] for field in fields}, "Submit all fields in the active PO step.")
    feedback = []
    for field in fields:
        value = answers[field["key"]]
        if "options" in field:
            require(value in field["options"], "Choose one of the available decisions.")
            expected = field["expected"]
            correct = value == expected
        else:
            expected = lab.rounded(D(field["expected"]), field["precision"])
            try:
                correct = lab_tracks.numeric_answer.validate_python(value) == D(expected)
            except ValidationError:
                correct = False
        feedback.append({
            "label": field["label"], "answer": value, "expected": expected,
            "correct": correct, "hint": field["hint"],
        })
    return feedback


def checked_steps(history):
    # The first six decisions are unchanged, so a v1 journey can continue at rework.
    if history.revision == PREVIOUS_REVISION:
        require(len(history.steps) <= PARTIAL_SHIPMENT_STEP, "The earlier journey revision ends at partial shipment.")
    for stage, answers in zip(STAGES, history.steps):
        require(all(field["correct"] for field in grade(stage, answers)), "Saved journey history contains an unverified decision.")
    return history.steps


def shipment_state(completed):
    partial = PARTIAL_QUANTITY if completed >= PARTIAL_SHIPMENT_STEP else 0
    balance = BALANCE_QUANTITY if completed >= BALANCE_SHIPMENT_STEP else 0
    shipped = partial + balance
    return {
        "partial": partial, "balance": balance, "shipped": shipped,
        "open": ORDER_QUANTITY - shipped, "invoiced": shipped * APPROVED_FOB,
        "held": BALANCE_QUANTITY if 5 <= completed < REINSPECTION_STEP else 0,
        "closed": completed == len(STAGES),
    }


def state_report(completed):
    if not completed:
        return []
    shipment = shipment_state(completed)
    rows = [
        {"Item": "PO and order quantity", "Status": f"{PO} · {ORDER_QUANTITY:,} pcs · Woven shirt",
         "Evidence / action": "E02 · issued buyer PO"},
        {"Item": "Original buyer request", "Status": "12 Mar 2027 · requested handover", "Evidence / action": "E02 · retain original request"},
    ]
    if completed >= 2:
        rows.append({"Item": "Cost and quote", "Status": "Cost USD 5.9408/pc · target FOB USD 6.9891/pc",
                     "Evidence / action": "E03 · USD 7.00 counteroffer" + (" accepted under E05" if completed >= 3 else " awaiting buyer acceptance")})
    if completed >= 3:
        rows.append({"Item": "Sample and approved price", "Status": "V2 approved · USD 7.00 FOB/pc",
                     "Evidence / action": "E05 · V1 superseded"})
    if completed >= 4:
        rows.append({"Item": "T&A milestones", "Status": "Cutting 09 Mar · inspection 14 Mar · handover forecast 15 Mar",
                     "Evidence / action": "E05–E06 · forecast recorded separately from the buyer request"})
    if completed >= 5:
        if completed >= REINSPECTION_STEP:
            rows.append({"Item": "QA disposition", "Status": "C-020 passed reinspection · 0 pcs on QA hold",
                         "Evidence / action": "E11–E12 · rework verified and all 60 pcs QA-cleared"})
        elif completed >= REWORK_STEP:
            rows.append({"Item": "QA disposition", "Status": "C-020 reworked · 60 pcs remain on QA hold",
                         "Evidence / action": "E11 · independent reinspection pending"})
        else:
            rows.append({"Item": "QA disposition", "Status": "1,140 pcs cleared · C-020 (60 pcs) on hold",
                         "Evidence / action": "E07 · QA to reinspect C-020 by 18 Mar"})
    if shipment["partial"]:
        rows.append({"Item": "Partial shipment", "Status": f"16 Mar · 19 cartons · {shipment['partial']:,} pcs shipped · "
                     f"invoice USD {shipment['partial'] * APPROVED_FOB:,.2f}", "Evidence / action": "E08–E10"})
        if shipment["balance"]:
            rows.append({"Item": "Balance shipment", "Status": f"19 Mar · C-020 · {shipment['balance']:,} pcs shipped · "
                         f"invoice USD {shipment['balance'] * APPROVED_FOB:,.2f}", "Evidence / action": "E13–E15"})
        elif completed >= BALANCE_APPROVAL_STEP:
            rows.append({"Item": "Balance shipment", "Status": "60 pcs approved for 19 Mar · handover pending",
                         "Evidence / action": "E13 · separate buyer approval for C-020"})
        elif completed >= REINSPECTION_STEP:
            rows.append({"Item": "Balance shipment", "Status": "60 pcs QA-cleared · buyer approval pending",
                         "Evidence / action": "E12 · no balance handover recorded"})
        rows.append({"Item": "Shipment totals", "Status": f"{shipment['shipped']:,} pcs shipped · {shipment['open']:,} pcs open · "
                     f"{shipment['held']:,} pcs on QA hold · USD {shipment['invoiced']:,.2f} invoiced",
                     "Evidence / action": "Reconciled against E02 and verified handovers"})
    else:
        rows.append({"Item": "Shipment", "Status": "0 pcs dispatched",
                     "Evidence / action": "Partial approval pending" if completed == 5 else "Release gates still open"})
    if shipment["closed"]:
        rows.append({"Item": "PO status", "Status": "Closed on 20 Mar 2027 · zero open balance",
                     "Evidence / action": "E16 · buyer receipt and two-invoice reconciliation confirmed"})
    elif shipment["balance"]:
        rows.append({"Item": "PO status", "Status": "Open · final reconciliation pending",
                     "Evidence / action": "Obtain receipt confirmation and reconcile both invoices before close"})
    else:
        rows.append({"Item": "PO status", "Status": "Open",
                     "Evidence / action": "Close follows final shipment and reconciliation"})
    rows.append({"Item": "Next action", "Status": STAGES[completed - 1]["next"], "Evidence / action": STAGES[completed - 1]["date"]})
    return rows


def decision_log(steps):
    return [{
        "Date": stage["date"], "PO": PO, "Step": stage["title"],
        "Evidence": ", ".join(item["ref"] for item in stage["evidence"]),
        "Decision": stage["action"],
        "Learner inputs": " | ".join(f"{field['label']} = {answers[field['key']]}" for field in stage["fields"]),
        "Follow-up": stage["next"],
    } for stage, answers in zip(STAGES, steps)]


def archived_evidence(steps):
    return [item for stage in STAGES[:len(steps)] for item in stage["evidence"]]


def view(steps, *, version=0, feedback=()):
    count = len(steps)
    current = None
    if count < len(STAGES):
        stage = STAGES[count]
        current = {key: stage[key] for key in ("title", "date", "prompt", "evidence")} | {
            "facts": stage.get("facts", []),
            "fields": [{key: value for key, value in field.items() if key in (
                "key", "label", "options", "unit", "precision",
            )} for field in stage["fields"]],
        }
    return {
        "po": PO, "revision": REVISION, "version": version, "steps": steps,
        "stages": [stage["title"] for stage in STAGES], "current": current,
        "decisions": decision_log(steps), "report": state_report(count), "evidence": archived_evidence(steps),
        "feedback": [{"label": row["label"], "hint": row["hint"], "correct": row["correct"]} for row in feedback],
    }


def advance(steps, answers):
    require(len(steps) < len(STAGES), "This journey is complete. Start a new run to practice again.")
    feedback = grade(STAGES[len(steps)], answers)
    return (steps + [answers] if all(field["correct"] for field in feedback) else steps), feedback


def attachment(steps, kind):
    require(steps, "Verify the buyer PO before exporting.")
    filename = f"MerchPilot-Lab-{PO}"
    log = decision_log(steps)
    report = state_report(len(steps))
    if kind == "excel":
        require(len(steps) >= 2, "Complete costing before exporting Excel.")
        measured = {"feedback": grade(STAGES[1], steps[1])[:len(COST_FIELDS)]}
        sheets, formulas = lab_tracks.cost_sheet(COST_INPUTS, COST_FIELDS, measured)
        sheets.update({
            "Case": [
                {"Item": "Name", "Value": TITLE}, {"Item": "PO", "Value": PO},
                {"Item": "Revision", "Value": REVISION}, {"Item": "Cost basis", "Value": COST_BASIS},
                {"Item": "Simulation date", "Value": STAGES[len(steps) - 1]["date"]},
            ],
            "Decision Log": log, "Daily Report": report,
            "Evidence": [{"Reference": item["ref"], "Date": item["date"], "From": item["sender"],
                          "Subject": item["subject"], "Message": item["body"]} for item in archived_evidence(steps)],
        })
        if len(steps) >= PARTIAL_SHIPMENT_STEP:
            shipment = shipment_state(len(steps))
            sheets["Shipment"] = [
                {"Measure": "Order quantity (pcs)", "Value": ORDER_QUANTITY},
                {"Measure": "Shipped quantity (pcs)", "Value": shipment["shipped"]},
                {"Measure": "Approved FOB (USD/pc)", "Value": APPROVED_FOB},
                {"Measure": "Invoice total (USD)", "Value": shipment["invoiced"]},
                {"Measure": "Open shipment balance (pcs)", "Value": shipment["open"]},
                {"Measure": "QA hold (pcs)", "Value": shipment["held"]},
                {"Measure": "PO status", "Value": "Closed" if shipment["closed"] else "Open"},
                {"Measure": "Partial shipment quantity · E08–E10 (pcs)", "Value": shipment["partial"]},
                {"Measure": "Partial invoice (USD)", "Value": shipment["partial"] * APPROVED_FOB},
                {"Measure": "Balance shipment quantity · E13–E15 (pcs)", "Value": shipment["balance"]},
                {"Measure": "Balance invoice (USD)", "Value": shipment["balance"] * APPROVED_FOB},
            ]
            formulas["Shipment"] = {"B3": "=SUM(B9,B11)", "B5": "=SUM(B10,B12)", "B6": "=B2-B3",
                                    "B10": "=B9*B4", "B12": "=B11*B4"}
        return office.download(sheets, filename + "-Costing", formulas=formulas)
    if kind == "decisions":
        return Response(reports.export(log, TITLE, "csv"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}-Decision-Log.csv"'})
    title = f"Daily Report | Training | {PO} | {STAGES[len(steps) - 1]['date']}"
    return Response(reports.export(report, title, "pdf"), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}-Daily-Report.pdf"'})


@router.post("/resume")
def guest_resume(body: History, request: Request):
    lab.allow_request(request, "journey-resume", 120)
    return view(checked_steps(body))


@router.post("/step")
def guest_step(body: GuestStep, request: Request):
    lab.allow_request(request, "journey-step", 120)
    steps, feedback = advance(checked_steps(body), body.answers)
    return view(steps, feedback=feedback)


@router.post("/export/{kind}")
def guest_export(kind: ExportKind, body: History, request: Request):
    lab.allow_request(request, "journey-export", 30)
    return attachment(checked_steps(body), kind)


def learner_history(c, ident):
    row = learning.practice_row(c, ident, SLUG)
    if not row:
        return [], 0
    stored = row["draft"]
    return checked_steps(History(revision=stored["revision"], steps=stored["steps"])), row["version"]


def store_progress(c, ident, steps, version, *, reset=False):
    draft = {"revision": REVISION, "variant": 0, "steps": steps}
    return learning.persist_practice(c, ident, SLUG, version, draft, None if reset else {"correct": len(steps)}, len(STAGES))


@learner_router.get("")
def signed_resume(request: Request):
    with learning.engine().connect() as c:
        steps, version = learner_history(c, learning.signed_in(c, request)["id"])
    return view(steps, version=version)


@learner_router.post("/step")
def signed_step(body: LearnerStep, request: Request):
    lab.allow_request(request, "journey-step", 120)
    with learning.engine().begin() as c:
        ident = learning.locked_account(c, request)["id"]
        previous, version = learner_history(c, ident)
        learning.expect_version(version, body.version)
        steps, feedback = advance(previous, body.answers)
        if len(steps) > len(previous):
            version = store_progress(c, ident, steps, version)
    return view(steps, version=version, feedback=feedback)


@learner_router.post("/reset")
def signed_reset(body: LearnerVersion, request: Request):
    lab.allow_request(request, "journey-reset", 20)
    with learning.engine().begin() as c:
        ident = learning.locked_account(c, request)["id"]
        _, version = learner_history(c, ident)
        learning.expect_version(version, body.version)
        return view([], version=store_progress(c, ident, [], version, reset=True))


@learner_router.post("/export/{kind}")
def signed_export(kind: ExportKind, request: Request):
    lab.allow_request(request, "journey-export", 30)
    with learning.engine().connect() as c:
        steps, _ = learner_history(c, learning.signed_in(c, request)["id"])
    return attachment(steps, kind)

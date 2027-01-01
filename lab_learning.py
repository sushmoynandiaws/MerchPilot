"""Learner accounts, private progress and consent-based mentor review."""

import os
import secrets
from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, SecretStr, ValidationError
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, MetaData, String, Table, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema

import lab
import lab_assessment as assessment
import store as db
import vault
from domain import Model, require
from lab_journey_content import SLUG as JOURNEY, STAGES as JOURNEY_STAGES, TITLE as JOURNEY_TITLE
from lab_track_content import TRACKS

PATH = "/api/lab/learning"
SCHEMA = "merchpilot_lab_learning"
COOKIE = "merchpilot-lab-learner"
TTL = 14 * 86400
router = APIRouter(prefix=PATH)
meta = MetaData()
accounts = Table(
    "lab_learners", meta,
    Column("id", Integer, primary_key=True),
    Column("handle", String(32), nullable=False, unique=True),
    Column("password", JSON, nullable=False),
    Column("mentor", Boolean, nullable=False, default=False),
)
sessions = Table(
    "lab_learner_sessions", meta,
    Column("token", String(44), primary_key=True),
    Column("learner", ForeignKey(accounts.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("expires", Integer, nullable=False),
)
practice = Table(
    "lab_practice_progress", meta,
    Column("learner", ForeignKey(accounts.c.id, ondelete="CASCADE"), primary_key=True),
    Column("slug", String(40), primary_key=True),
    Column("version", Integer, nullable=False),
    Column("draft", JSON, nullable=False),
    Column("best", JSON(none_as_null=True)),
)
assessments = Table(
    "lab_assessments", meta,
    Column("id", Integer, primary_key=True),
    Column("learner", ForeignKey(accounts.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("revision", String(40), nullable=False),
    Column("version", Integer, nullable=False, default=0),
    Column("brief", JSON, nullable=False),
    Column("answers", JSON, nullable=False),
    Column("result", JSON(none_as_null=True)),
    Column("submitted", Integer),
    Column("review_requested", Integer),
    Column("mentor_feedback", JSON(none_as_null=True)),
)

Handle = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{3,31}$")]
Password = Annotated[SecretStr, Field(min_length=12, max_length=160)]
Version = Annotated[int, Field(strict=True, ge=0)]


class Credentials(Model):
    handle: Handle
    password: Password


class VerifyPassword(Model):
    password: Password


class MentorAccess(Model):
    handle: Handle
    enabled: bool


class ProposalDraft(Model):
    decision: Literal["", "accept", "counteroffer", "revise", "clarify"]
    basis: Literal["", "margin", "spec", "quantity"]
    price: lab.Answer | Literal[""] | None
    note: Annotated[str, Field(max_length=240)]


class PracticeDraft(Model):
    revision: str = Field(max_length=16)
    variant: Annotated[int, Field(strict=True, ge=0, le=19)]
    sheet: lab.Sheet
    answers: dict[lab.AnswerKey, lab.Answer | Literal[""]] = Field(min_length=1, max_length=5)
    negotiation: ProposalDraft | None = None


class SavePractice(Model):
    version: Version
    draft: PracticeDraft


class PartialAnswers(Model):
    net: lab.Answer | None = None
    gross: lab.Answer | None = None
    order_kg: lab.Answer | None = None
    supplier: Literal["A", "B"] | None = None
    unit_cost: lab.Answer | None = None
    fob: lab.Answer | None = None


class SaveAssessment(Model):
    version: Version
    answers: PartialAnswers


class SubmitAssessment(Model):
    version: Version
    answers: assessment.Answers


class MentorFeedback(Model):
    note: Annotated[str, Field(min_length=3, max_length=1200)]


def engine():
    base = db.engine
    return base.execution_options(schema_translate_map={None: SCHEMA}) if base.dialect.name == "postgresql" else base


def init():
    with engine().begin() as c:
        if c.dialect.name == "postgresql":
            c.execute(text("SELECT pg_advisory_xact_lock(413506720)"))
            c.execute(CreateSchema(SCHEMA, if_not_exists=True))
        meta.create_all(c)


def now():
    return int(time())


def session_key(request):
    token = request.cookies.get(COOKIE, "")
    return vault.fingerprint(token) if len(token) == 43 else ""


def profile(row):
    return {"handle": row["handle"], "mentor": row["mentor"]}


def signed_in(c, request):
    user = c.execute(
        select(accounts).join(sessions).where(sessions.c.token == session_key(request), sessions.c.expires > now())
    ).mappings().first()
    if not user:
        raise HTTPException(401, "Sign in to your Lab learner account.")
    return user


def locked_account(c, request):
    user = signed_in(c, request)
    c.execute(accounts.update().where(accounts.c.id == user["id"]).values(mentor=accounts.c.mentor))
    return signed_in(c, request)


def cookie(response, token):
    response.set_cookie(
        COOKIE, token, path=PATH, secure=os.getenv("HTTPS_ONLY") == "1", httponly=True,
        samesite="strict", max_age=TTL if token else 0,
    )


@router.get("/session")
def session(request: Request):
    with engine().connect() as c:
        return profile(signed_in(c, request))


@router.post("/account/{action}")
def authenticate(action: Literal["register", "login"], body: Credentials, request: Request, response: Response):
    lab.allow_request(request, "learner-" + action, 8 if action == "register" else 15)
    password = body.password.get_secret_value()
    with engine().begin() as c:
        if action == "register":
            try:
                ident = c.execute(accounts.insert().values(
                    handle=body.handle, password=vault.password_record(password),
                )).inserted_primary_key[0]
            except IntegrityError:
                raise HTTPException(409, "That Lab username is already in use.") from None
        else:
            row = c.execute(select(accounts).where(accounts.c.handle == body.handle)).mappings().first()
            record = row["password"] if row else {"salt": "00" * 16, "hash": "00" * 64}
            if not vault.check({body.handle: record}, body.handle, password) or not row:
                raise HTTPException(401, "Lab username or password is incorrect.")
            ident = row["id"]
            locked = c.execute(accounts.update().where(accounts.c.id == ident).values(mentor=accounts.c.mentor))
            if not locked.rowcount:
                raise HTTPException(401, "Lab username or password is incorrect.")
        row = c.execute(select(accounts).where(accounts.c.id == ident)).mappings().one()
        c.execute(sessions.delete().where(sessions.c.learner == ident, sessions.c.expires <= now()))
        c.execute(sessions.delete().where(sessions.c.token == session_key(request)))
        token = secrets.token_urlsafe(32)
        c.execute(sessions.insert().values(token=vault.fingerprint(token), learner=ident, expires=now() + TTL))
    cookie(response, token)
    return profile(row)


@router.post("/logout")
def logout(request: Request, response: Response):
    with engine().begin() as c:
        c.execute(sessions.delete().where(sessions.c.token == session_key(request)))
    cookie(response, "")
    return {"ok": True}


@router.post("/delete-account")
def delete_account(body: VerifyPassword, request: Request, response: Response):
    from lab_institute import forget_learner
    from lab_studio import revisions
    from lab_career import portfolios
    from lab_market import observations

    lab.allow_request(request, "learner-delete", 8)
    with engine().begin() as c:
        user = locked_account(c, request)
        if not vault.check({user["handle"]: user["password"]}, user["handle"], body.password.get_secret_value()):
            raise HTTPException(403, "Enter your current Lab password to delete your account.")
        forget_learner(c, user["id"])
        for table in (observations, portfolios, revisions, assessments, practice, sessions):
            c.execute(table.delete().where(table.c.learner == user["id"]))
        c.execute(accounts.delete().where(accounts.c.id == user["id"]))
    cookie(response, "")
    return {"ok": True}


def practice_row(c, ident, slug):
    return c.execute(select(practice).where(practice.c.learner == ident, practice.c.slug == slug)).mappings().first()


@router.get("/practice/{slug}")
def get_practice(slug: str, request: Request):
    lab.get_activity(slug)
    return get_saved_practice(slug, request)


def get_saved_practice(slug, request):
    with engine().connect() as c:
        row = practice_row(c, signed_in(c, request)["id"], slug)
    return {"version": row["version"], "draft": row["draft"]} if row else {"version": 0, "draft": None}


def expect_version(current, incoming):
    if current != incoming:
        raise HTTPException(409, "Progress changed on another device. Reload the saved version before editing.")


def persist_practice(c, ident, slug, version, draft, result, total):
    row = practice_row(c, ident, slug)
    expect_version(row["version"] if row else 0, version)
    updated = {"version": version + 1, "draft": draft}
    if result:
        best = row["best"] if row else None
        if not best or best["revision"] != draft["revision"] or result["correct"] >= best["correct"]:
            updated["best"] = {
                "correct": result["correct"], "total": total, "revision": draft["revision"],
                "scenario": draft["variant"] + 1, "at": now(),
            }
    if row:
        c.execute(practice.update().where(practice.c.learner == ident, practice.c.slug == slug).values(**updated))
    else:
        c.execute(practice.insert().values(learner=ident, slug=slug, **updated))
    return updated["version"]


@router.post("/practice/{slug}/{action}")
def save_practice(slug: str, action: Literal["save", "check"], body: SavePractice, request: Request):
    lab.allow_request(request, "learner-practice", 120)
    info = lab.get_activity(slug)
    draft = body.draft
    require(draft.revision == f"{info['style_id']}-v1", "Reload the current practice revision.")
    require(draft.answers.keys() == {field["key"] for field in info["fields"]}, "Use the practice answer fields.")
    require(draft.sheet.extras.keys() == info["trims"].keys(), "Use the practice BOM rows.")
    result = None
    if action == "check":
        data = draft.model_dump()
        if draft.negotiation and draft.negotiation.decision not in ("counteroffer", "revise"):
            data["negotiation"]["price"] = None
        try:
            attempt = lab.Attempt.model_validate(data)
        except ValidationError:
            raise HTTPException(422, "Complete all calculation fields and any required proposal fields.") from None
        result, _ = lab.grade(slug, attempt)
    with engine().begin() as c:
        ident = locked_account(c, request)["id"]
        version = persist_practice(c, ident, slug, body.version, draft.model_dump(mode="json"), result, len(info["fields"]))
    return {"version": version, "result": result}


def assessment_view(row):
    return {key: row[key] for key in (
        "id", "revision", "version", "brief", "answers", "result", "submitted", "review_requested", "mentor_feedback",
    )}


def learner_attempt(c, ident, learner):
    row = c.execute(select(assessments).where(assessments.c.id == ident, assessments.c.learner == learner)).mappings().first()
    if not row:
        raise LookupError("Assessment unavailable.")
    return row


@router.get("/progress")
def progress_report(request: Request):
    with engine().connect() as c:
        ident = signed_in(c, request)["id"]
        attempts = c.execute(select(assessments).where(assessments.c.learner == ident)
                             .order_by(assessments.c.id.desc()).limit(30)).mappings()
        evidence = [
            {"id": row["id"], "revision": row["revision"], "submitted": row["submitted"], "result": row["result"],
             "review_requested": row["review_requested"], "mentor_feedback": row["mentor_feedback"]}
            for row in attempts
        ]
        rows = c.execute(select(practice).where(practice.c.learner == ident).order_by(practice.c.slug)).mappings()
        return {
            "practice": [
                {"slug": row["slug"], "best": row["best"]} | (
                    {"title": JOURNEY_TITLE, "journey": True,
                     "best": row["best"] | {"total": len(JOURNEY_STAGES)} if row["best"] else None} if row["slug"] == JOURNEY
                    else {"title": TRACKS[row["slug"]][0], "expanded": True} if row["slug"] in TRACKS
                    else {"title": lab.get_activity(row["slug"])["title"]}
                ) for row in rows
            ],
            "assessments": evidence,
        }


@router.post("/assessment")
def start_assessment(request: Request):
    lab.allow_request(request, "learner-assessment", 40)
    with engine().begin() as c:
        learner = locked_account(c, request)["id"]
        ident = c.scalar(select(assessments.c.id).where(assessments.c.learner == learner, assessments.c.submitted.is_(None)))
        if ident is None:
            ident = c.execute(assessments.insert().values(
                learner=learner, revision=assessment.REVISION, brief=assessment.new_brief(), answers={},
            )).inserted_primary_key[0]
        return assessment_view(learner_attempt(c, ident, learner))


@router.get("/assessment/{ident}")
def get_assessment(ident: int, request: Request):
    with engine().connect() as c:
        return assessment_view(learner_attempt(c, ident, signed_in(c, request)["id"]))


def update_assessment(request, ident, body, submitting):
    lab.allow_request(request, "learner-assessment", 40)
    with engine().begin() as c:
        learner = locked_account(c, request)["id"]
        row = learner_attempt(c, ident, learner)
        if row["submitted"]:
            if submitting:
                return assessment_view(row)
            raise HTTPException(409, "This assessment has already been submitted.")
        expect_version(row["version"], body.version)
        updated = {"answers": body.answers.model_dump(mode="json", exclude_none=True), "version": row["version"] + 1}
        if submitting:
            updated.update(result=assessment.grade(row["brief"], body.answers, row["revision"]), submitted=now())
        c.execute(assessments.update().where(assessments.c.id == ident).values(**updated))
        return assessment_view(learner_attempt(c, ident, learner))


@router.post("/assessment/{ident}/save")
def save_assessment(ident: int, body: SaveAssessment, request: Request):
    return update_assessment(request, ident, body, False)


@router.post("/assessment/{ident}/submit")
def submit_assessment(ident: int, body: SubmitAssessment, request: Request):
    return update_assessment(request, ident, body, True)


@router.post("/assessment/{ident}/review")
def request_review(ident: int, request: Request):
    with engine().begin() as c:
        learner = locked_account(c, request)["id"]
        row = learner_attempt(c, ident, learner)
        require(row["submitted"], "Submit the assessment before requesting mentor feedback.")
        if not row["review_requested"]:
            c.execute(assessments.update().where(assessments.c.id == ident).values(review_requested=now()))
        return assessment_view(learner_attempt(c, ident, learner))


@router.get("/mentor")
def review_queue(request: Request):
    with engine().connect() as c:
        user = signed_in(c, request)
        if not user["mentor"]:
            raise PermissionError("Lab mentor access is required.")
        rows = c.execute(select(assessments).where(
            assessments.c.review_requested.is_not(None), assessments.c.mentor_feedback.is_(None),
            assessments.c.learner != user["id"],
        ).order_by(assessments.c.review_requested).limit(25)).mappings()
        return [assessment_view(row) for row in rows]


@router.post("/mentor/{ident}")
def post_feedback(ident: int, body: MentorFeedback, request: Request):
    lab.allow_request(request, "learner-mentor", 30)
    with engine().begin() as c:
        user = locked_account(c, request)
        if not user["mentor"]:
            raise PermissionError("Lab mentor access is required.")
        result = c.execute(assessments.update().where(
            assessments.c.id == ident, assessments.c.learner != user["id"],
            assessments.c.review_requested.is_not(None), assessments.c.mentor_feedback.is_(None),
        ).values(mentor_feedback={"note": body.note, "at": now()}))
        if not result.rowcount:
            raise LookupError("Review is unavailable or a mentor has already responded.")
    return {"ok": True}


def mentors():
    with engine().connect() as c:
        return c.scalars(select(accounts.c.handle).where(accounts.c.mentor).order_by(accounts.c.handle)).all()


def set_mentor(body):
    with engine().begin() as c:
        result = c.execute(accounts.update().where(accounts.c.handle == body.handle).values(mentor=body.enabled))
        if not result.rowcount:
            raise LookupError("Lab learner account not found.")

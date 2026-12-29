"""Invite-only Lab cohorts and aggregate, account-free practice metrics."""

import hashlib
import re
import secrets
from collections import Counter
from statistics import median
from time import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, MetaData, String, Table, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema

import store as db
from domain import Model, require
from lab_content import CAPSTONE, DRILLS, STYLES, activity

SCHEMA = "merchpilot_lab_pilot"
router = APIRouter(prefix="/api/lab/pilot")
meta = MetaData()
cohorts = Table(
    "lab_pilot_cohorts", meta,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("seats", Integer, nullable=False),
    Column("ends_at", Integer, nullable=False),
    Column("closed", Boolean, nullable=False),
)
seats = Table(
    "lab_pilot_seats", meta,
    Column("invite", String(64), primary_key=True),
    Column("cohort", ForeignKey(cohorts.c.id), nullable=False, index=True),
    Column("member", String(64), unique=True),
    Column("feedback", JSON(none_as_null=True)),
    Column("pricing", JSON(none_as_null=True)),
)
progress = Table(
    "lab_pilot_progress", meta,
    Column("member", ForeignKey(seats.c.member), primary_key=True),
    Column("activity", String(40), primary_key=True),
    Column("started", Integer, nullable=False),
    Column("first_check", Integer),
    Column("first_variant", Integer),
    Column("first_critical", Boolean),
    Column("retry_critical", Boolean),
    Column("completed", Boolean, nullable=False),
)
CRITICAL = {"fabric", "order_fabric", "net_fabric", "unit_cost", "break_even", "fob"}
Price = Annotated[int, Field(strict=True, ge=0, le=100000)]


class NewCohort(Model):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    seats: Annotated[int, Field(strict=True, ge=1, le=25)] = 20
    days: Annotated[int, Field(strict=True, ge=1, le=60)] = 14


class Issue(Model):
    count: Annotated[int, Field(strict=True, ge=1, le=25)]


class Join(Model):
    code: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{24}$")]
    consent: Literal[True]


class Start(Model):
    activity: Annotated[str, Field(max_length=40)]


class Feedback(Model):
    rating: Annotated[int, Field(strict=True, ge=1, le=5)]
    blocker: Literal["None", "Units and conversions", "Costing concepts", "Hints and feedback", "Mobile and navigation", "Excel export", "Other"]
    note: Annotated[str, Field(max_length=280)] = ""

    @field_validator("note")
    @classmethod
    def omit_contact(cls, value):
        if re.search(r"\b[^\s@]+@[^\s@]+\.\w+|(?<!\w)(?:\+?\d[ -]?){8,15}(?!\w)", value):
            raise ValueError("Remove email addresses and phone numbers from anonymous feedback.")
        return value


class Pricing(Model):
    preference: Literal["Free only", "Monthly", "One-time pack", "Institute cohort", "Undecided"]
    priority: Literal["Repeat practice", "Reviewer feedback", "Team access", "None"]
    monthly: Price | None = None
    pack: Price | None = None
    cohort: Price | None = None
    cv: Price | None = None


def engine():
    base = db.engine
    return base.execution_options(schema_translate_map={None: SCHEMA}) if base.dialect.name == "postgresql" else base


def init():
    with engine().begin() as c:
        if c.dialect.name == "postgresql":
            c.execute(text("SELECT pg_advisory_xact_lock(413506719)"))
            c.execute(CreateSchema(SCHEMA, if_not_exists=True))
        meta.create_all(c)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def member_token(request):
    raw = request.headers.get("x-lab-pilot", "")
    try:
        token = UUID(raw)
    except ValueError:
        raise HTTPException(401, "Join the closed pilot with an invite code.") from None
    if token.version != 4 or raw != str(token):
        raise HTTPException(401, "Join the closed pilot with an invite code.")
    return digest(raw)


def open_cohort(c, ident, *, lock=False):
    query = (cohorts.c.id == ident, ~cohorts.c.closed, cohorts.c.ends_at > int(time()))
    if lock:
        c.execute(cohorts.update().where(*query).values(closed=cohorts.c.closed))
    return c.execute(select(cohorts).where(*query)).mappings().first()


def membership(c, member, *, lock=False):
    seat = c.execute(select(seats).where(seats.c.member == member)).mappings().first()
    if not seat:
        raise HTTPException(401, "Join the closed pilot with an invite code.")
    cohort = open_cohort(c, seat["cohort"], lock=lock)
    if not cohort:
        raise HTTPException(410, "This pilot cohort is closed.")
    return seat, cohort


def status(seat, cohort):
    return {
        "name": cohort["name"], "ends_at": cohort["ends_at"],
        "feedback_sent": seat["feedback"] is not None, "pricing_sent": seat["pricing"] is not None,
    }


@router.post("/join")
def join(body: Join, request: Request):
    from lab import allow_request

    allow_request(request, "pilot-join", 15)
    member = member_token(request)
    invite = digest(body.code)
    with engine().begin() as c:
        ident = c.scalar(select(seats.c.cohort).where(seats.c.invite == invite))
        if ident is None:
            raise HTTPException(404, "Invite code not found.")
        cohort = open_cohort(c, ident, lock=True)
        if not cohort:
            raise HTTPException(410, "This pilot cohort is closed.")
        seat = c.execute(select(seats).where(seats.c.invite == invite)).mappings().one()
        if seat["member"] == member:
            return status(seat, cohort)
        if seat["member"] or c.scalar(select(seats.c.invite).where(seats.c.member == member)):
            raise HTTPException(409, "This invite or browser pilot seat is already in use.")
        try:
            c.execute(seats.update().where(seats.c.invite == invite).values(member=member))
        except IntegrityError:
            raise HTTPException(409, "This invite or browser pilot seat is already in use.") from None
        return status(seat, cohort)


@router.get("/status")
def pilot_status(request: Request):
    with engine().connect() as c:
        return status(*membership(c, member_token(request)))


def activity_row(c, member, slug):
    key = (progress.c.member == member, progress.c.activity == slug)
    row = c.execute(select(progress).where(*key)).mappings().first()
    if row is None:
        c.execute(progress.insert().values(member=member, activity=slug, started=int(time()), completed=False))
    return key, row


@router.post("/start")
def start(body: Start, request: Request):
    from lab import allow_request

    allow_request(request, "pilot-start", 120)
    require(body.activity in STYLES or body.activity in DRILLS or body.activity == CAPSTONE, "Unknown Lab activity")
    with engine().begin() as c:
        member = member_token(request)
        membership(c, member, lock=True)
        activity_row(c, member, body.activity)
    return {"ok": True}


def record_check(request, slug, variant, result):
    if not request.headers.get("x-lab-pilot"):
        return
    member = member_token(request)
    with engine().begin() as c:
        membership(c, member, lock=True)
        key, row = activity_row(c, member, slug)
        row = row or {}
        checks = [item for item in result["feedback"] if item["key"] in CRITICAL]
        critical = any(not item["correct"] for item in checks) if checks else None
        changes = {}
        if row.get("first_check") is None:
            changes.update(first_check=int(time()), first_variant=variant, first_critical=critical)
        elif variant != row["first_variant"] and row["retry_critical"] is None and critical is not None:
            changes["retry_critical"] = critical
        if result["correct"] == len(result["feedback"]) and result.get("negotiation", {}).get("score", 100) >= 90:
            changes["completed"] = True
        if changes:
            c.execute(progress.update().where(*key).values(**changes))


def submit(request, column, payload):
    from lab import allow_request

    allow_request(request, "pilot-" + column, 30)
    with engine().begin() as c:
        member = member_token(request)
        _, cohort = membership(c, member, lock=True)
        c.execute(seats.update().where(seats.c.member == member).values({column: payload}))
        seat = c.execute(select(seats).where(seats.c.member == member)).mappings().one()
        return status(seat, cohort)


@router.post("/feedback")
def feedback(body: Feedback, request: Request):
    return submit(request, "feedback", body.model_dump())


@router.post("/pricing")
def pricing(body: Pricing, request: Request):
    return submit(request, "pricing", body.model_dump())


def create(body):
    with engine().begin() as c:
        return c.execute(cohorts.insert().values(
            name=body.name, seats=body.seats, ends_at=int(time()) + body.days * 86400, closed=False,
        )).inserted_primary_key[0]


def list_cohorts():
    with engine().connect() as c:
        return [dict(row) for row in c.execute(select(cohorts).order_by(cohorts.c.id.desc())).mappings()]


def issue(ident, count):
    with engine().begin() as c:
        cohort = open_cohort(c, ident, lock=True)
        require(cohort, "Choose an open pilot cohort.")
        issued = c.scalar(select(func.count()).select_from(seats).where(seats.c.cohort == ident))
        require(issued + count <= cohort["seats"], "Invite count exceeds the cohort seat limit.")
        codes = [secrets.token_urlsafe(18) for _ in range(count)]
        c.execute(seats.insert(), [{"cohort": ident, "invite": digest(code)} for code in codes])
        return codes


def close(ident):
    with engine().begin() as c:
        result = c.execute(cohorts.update().where(cohorts.c.id == ident).values(closed=True))
        if not result.rowcount:
            raise LookupError("Pilot cohort not found.")


def results(ident):
    with engine().connect() as c:
        cohort = c.execute(select(cohorts).where(cohorts.c.id == ident)).mappings().first()
        if not cohort:
            raise LookupError("Pilot cohort not found.")
        invited = c.execute(select(seats).where(seats.c.cohort == ident)).mappings().all()
        members = [row for row in invited if row["member"]]
        rows = c.execute(select(progress).where(progress.c.member.in_(row["member"] for row in members))).mappings().all()
    starts, checks = {}, {}
    for row in rows:
        member = row["member"]
        starts[member] = min(starts.get(member, row["started"]), row["started"])
        if row["first_check"] is not None:
            checks[member] = min(checks.get(member, row["first_check"]), row["first_check"])
    elapsed = [stamp - starts[member] for member, stamp in checks.items()]
    guided = {row["member"] for row in rows if row["activity"] in STYLES}
    finished = {row["member"] for row in rows if row["activity"] in STYLES and row["completed"]}
    pairs = [row for row in rows if row["first_critical"] is not None and row["retry_critical"] is not None]
    before = sum(row["first_critical"] for row in pairs)
    after = sum(row["retry_critical"] for row in pairs)
    surveys = [row["pricing"] for row in members if row["pricing"] is not None]
    comments = [row["feedback"] for row in members if row["feedback"] is not None]
    amounts = {}
    for field in ("monthly", "pack", "cohort", "cv"):
        responses = [row[field] for row in surveys if row[field] is not None]
        amounts[field] = {"n": len(responses), "median": median(responses) if responses else None}
    # Results never include invite hashes, membership tokens, exact activity timestamps or practice inputs.
    return {
        "cohort": dict(cohort), "invited": len(invited), "joined": len(members),
        "started": len(starts), "valid_outputs": len(checks), "median_first_output": median(elapsed) if elapsed else None,
        "guided_started": len(guided), "guided_completed": len(finished),
        "critical_retry": {"pairs": len(pairs), "first_errors": before, "retry_errors": after,
                           "reduction_pct": round((before - after) / before * 100, 1) if before else None},
        "activities": [
            {"title": activity(slug)["title"], "kind": activity(slug)["kind"],
             "started": len(group), "completed": sum(row["completed"] for row in group)}
            for slug in dict.fromkeys(row["activity"] for row in rows)
            for group in ([row for row in rows if row["activity"] == slug],)
        ],
        "comments": comments, "rating": round(sum(row["rating"] for row in comments) / len(comments), 1) if comments else None,
        "pricing": {
            "responses": len(surveys), "preferences": dict(Counter(row["preference"] for row in surveys)),
            "priorities": dict(Counter(row["priority"] for row in surveys)), "amounts": amounts,
        },
    }

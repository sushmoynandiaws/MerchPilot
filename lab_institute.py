"""Institute cohorts and invite-only reporting in the Lab learner schema."""

import secrets
from collections import Counter
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, String, Table, func, select

import lab
import lab_learning as learning
import vault
from domain import Model, require
from lab_track_content import TRACKS

router = APIRouter(prefix=learning.PATH + "/institute")
cohorts = Table(
    "lab_institute_cohorts", learning.meta,
    Column("id", Integer, primary_key=True),
    Column("institute", String(80), nullable=False),
    Column("name", String(80), nullable=False),
    Column("coordinator", ForeignKey(learning.accounts.c.id, ondelete="SET NULL"), index=True),
    Column("capacity", Integer, nullable=False),
    Column("ends_at", Integer, nullable=False),
    Column("closed", Boolean, nullable=False, default=False),
)
seats = Table(
    "lab_institute_seats", learning.meta,
    Column("code", String(44), primary_key=True),
    Column("cohort", ForeignKey(cohorts.c.id), nullable=False, index=True),
    Column("learner", ForeignKey(learning.accounts.c.id, ondelete="CASCADE"), index=True),
    Column("completed", JSON, nullable=False, default=dict),
)


class NewCohort(Model):
    institute: Annotated[str, Field(min_length=2, max_length=80)]
    name: Annotated[str, Field(min_length=2, max_length=80)]
    coordinator: learning.Handle
    capacity: Annotated[int, Field(strict=True, ge=1, le=100)] = 30
    days: Annotated[int, Field(strict=True, ge=1, le=180)] = 30


class InviteBatch(Model):
    count: Annotated[int, Field(strict=True, ge=1, le=100)]


class Enrollment(Model):
    code: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{24}$")]
    share_completion: bool


def open_condition():
    return ~cohorts.c.closed, cohorts.c.ends_at > learning.now()


def describe(row):
    return {key: row[key] for key in ("id", "institute", "name", "capacity", "ends_at", "closed")} | {
        "open": not row["closed"] and row["ends_at"] > learning.now(),
    }


def lookup(c, ident, coordinator=None):
    query = select(cohorts).where(cohorts.c.id == ident)
    if coordinator is not None:
        query = query.where(cohorts.c.coordinator == coordinator)
    row = c.execute(query).mappings().first()
    if not row:
        raise LookupError("Institute cohort unavailable.")
    return row


def lock_open(c, ident, coordinator=None):
    filters = [cohorts.c.id == ident, *open_condition()]
    if coordinator is not None:
        filters.append(cohorts.c.coordinator == coordinator)
    return c.execute(cohorts.update().where(*filters).values(closed=cohorts.c.closed)).rowcount > 0


def create(body):
    with learning.engine().begin() as c:
        coordinator = c.scalar(select(learning.accounts.c.id).where(learning.accounts.c.handle == body.coordinator))
        if coordinator is None:
            raise LookupError("Coordinator must have a Lab learner account first.")
        return c.execute(cohorts.insert().values(
            institute=body.institute, name=body.name, coordinator=coordinator,
            capacity=body.capacity, ends_at=learning.now() + body.days * 86400,
        )).inserted_primary_key[0]


def close(ident):
    with learning.engine().begin() as c:
        if not c.execute(cohorts.update().where(cohorts.c.id == ident).values(closed=True)).rowcount:
            raise LookupError("Institute cohort unavailable.")


def managed(c, coordinator=None):
    query = select(cohorts).order_by(cohorts.c.id.desc())
    if coordinator is not None:
        query = query.where(cohorts.c.coordinator == coordinator)
    return [describe(row) for row in c.execute(query).mappings()]


def report(c, ident, coordinator=None):
    cohort = lookup(c, ident, coordinator)
    rows = c.execute(select(seats.c.learner, seats.c.completed).where(seats.c.cohort == ident)).mappings().all()
    enrolled = [row["completed"] for row in rows if row["learner"] is not None]
    totals = Counter(slug for completed in enrolled for slug in completed)
    return describe(cohort) | {
        "invited": len(rows), "joined": len(enrolled),
        "finished": sum(len(completed) == len(TRACKS) for completed in enrolled),
        "tracks": [{"slug": slug, "title": title, "completed": totals[slug]} for slug, (title, _) in TRACKS.items()],
    }


def issue(c, ident, count, coordinator=None):
    cohort = lookup(c, ident, coordinator)
    if not lock_open(c, ident, coordinator):
        raise HTTPException(410, "Institute enrollment is closed.")
    issued = c.scalar(select(func.count()).select_from(seats).where(seats.c.cohort == ident))
    require(issued + count <= cohort["capacity"], "Invite count exceeds available seats.")
    codes = [secrets.token_urlsafe(18) for _ in range(count)]
    c.execute(seats.insert(), [{"code": vault.fingerprint(code), "cohort": ident} for code in codes])
    return {"codes": codes}


@router.get("")
def index(request: Request):
    with learning.engine().connect() as c:
        learner = learning.signed_in(c, request)["id"]
        rows = c.execute(select(cohorts, seats.c.completed).join(seats).where(seats.c.learner == learner)).mappings()
        return {"enrolled": [describe(row) | {"completed": list(row["completed"])} for row in rows],
                "managed": managed(c, learner)}


@router.post("/join")
def join(body: Enrollment, request: Request):
    lab.allow_request(request, "institute-join", 15)
    require(body.share_completion, "Agree to share cohort completion counts before joining.")
    with learning.engine().begin() as c:
        learner = learning.locked_account(c, request)["id"]
        key = vault.fingerprint(body.code)
        ident = c.scalar(select(seats.c.cohort).where(seats.c.code == key))
        if ident is None:
            raise LookupError("Invite code unavailable.")
        cohort = lookup(c, ident)
        if not lock_open(c, ident):
            raise HTTPException(410, "Institute enrollment is closed.")
        if cohort["coordinator"] == learner:
            raise PermissionError("Use a learner account that is not coordinating this cohort.")
        existing = c.scalar(select(seats.c.code).where(seats.c.cohort == ident, seats.c.learner == learner))
        if existing == key:
            return describe(cohort)
        if existing or not c.execute(seats.update().where(
            seats.c.code == key, seats.c.learner.is_(None),
        ).values(learner=learner)).rowcount:
            raise HTTPException(409, "The invite or your seat in this cohort is already in use.")
    return describe(cohort)


@router.get("/{ident}/report")
def coordinator_report(ident: int, request: Request):
    with learning.engine().connect() as c:
        return report(c, ident, learning.signed_in(c, request)["id"])


@router.post("/{ident}/invites")
def coordinator_invites(ident: int, body: InviteBatch, request: Request):
    with learning.engine().begin() as c:
        return issue(c, ident, body.count, learning.locked_account(c, request)["id"])


def record_completion(c, learner, slug):
    ids = c.scalars(select(seats.c.cohort).join(cohorts).where(
        seats.c.learner == learner, *open_condition(),
    ).order_by(seats.c.cohort)).all()
    for ident in ids:
        if not lock_open(c, ident):
            continue
        key = (seats.c.cohort == ident, seats.c.learner == learner)
        completed = c.scalar(select(seats.c.completed).where(*key))
        if slug not in completed:
            c.execute(seats.update().where(*key).values(completed=completed | {slug: learning.now()}))


def forget_learner(c, ident):
    c.execute(cohorts.update().where(cohorts.c.coordinator == ident).values(coordinator=None))
    c.execute(seats.delete().where(seats.c.learner == ident))

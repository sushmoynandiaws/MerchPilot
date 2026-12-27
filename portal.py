"""Restricted external buyer/factory accounts and review queue."""

import secrets
import time
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, SecretStr
from sqlalchemy import JSON, Column, Integer, String, Table, select

import access
import file_store
import merch
import store as db
import vault
from domain import Action, Model, Short, now, require, today

accounts = Table(
    "portal_accounts",
    db.meta,
    Column("login", String, primary_key=True),
    Column("info", JSON, nullable=False),
    Column("credential", JSON, nullable=False),
)
submissions = Table(
    "portal_submissions",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("body", JSON, nullable=False),
    Column("status", String, nullable=False),
)


class Account(Model):
    login: str = Field(pattern=r"^[a-z][a-z0-9._-]{2,39}$")
    partner: Short
    role: Literal["Buyer", "Factory"]
    name: Short
    active: bool = True
    version: int = 0
    password: SecretStr | None = None


class Login(Model):
    login: str = Field(pattern=r"^[a-z][a-z0-9._-]{2,39}$")
    password: SecretStr


class Submission(Model):
    order: merch.Positive
    line: merch.Count = 0
    kind: Literal["Sample approval", "Production update", "QC evidence"]
    sample_request: merch.Count = 0
    decision: Literal["Approved", "Changes needed"] | None = None
    stage: Literal["Cutting", "Sewing", "Finishing", "Packing"] | None = None
    count: merch.Count = 0
    event_date: date
    notes: str = Field(min_length=1, max_length=500)
    photo: str = Field(default="", max_length=700000)


class Review(Model):
    id: merch.Positive
    decision: Literal["Accept", "Reject"]
    reason: Short


def account_list(c):
    return list(c.scalars(select(accounts.c.info).order_by(accounts.c.login)))


def save_account(c, v):
    require(
        v.login not in ("assistant", "reviewer", "manager")
        and not c.scalar(
            select(access.employees.c.login).where(access.employees.c.login == v.login)
        ),
        "Choose a separate portal login",
    )
    require(
        c.scalar(
            select(db.partners.c.id).where(
                db.partners.c.kind == v.role, db.partners.c.name == v.partner
            )
        ),
        "Choose a registered buyer or factory",
    )
    row = c.execute(select(accounts).where(accounts.c.login == v.login)).first()
    if (row.info["version"] if row else 0) != v.version:
        raise RuntimeError("Portal account changed. Refresh.")
    info = {**v.model_dump(exclude={"password"}), "version": v.version + 1}
    if v.password:
        pw = v.password.get_secret_value()
        require(
            12 <= len(pw) <= 160 and pw.strip() == pw,
            "Use a strong password of 12-160 characters",
        )
        salt = secrets.token_hex(16)
        cred = {"salt": salt, "hash": vault.digest(pw, salt)}
    else:
        require(row, "New portal account needs a password")
        cred = row.credential
    if row:
        c.execute(
            accounts.update()
            .where(accounts.c.login == v.login)
            .values(info=info, credential=cred)
        )
    else:
        c.execute(accounts.insert().values(login=v.login, info=info, credential=cred))
    return info


def authenticate(request, body):
    key = ("portal:" + (request.client.host if request.client else "local"), body.login)
    moment = time.monotonic()
    with vault.mutex:
        if len(access.attempts) > 5000:
            for k in list(access.attempts):
                if not access.attempts[k] or moment - access.attempts[k][-1] > 300:
                    access.attempts.pop(k)
        recent = [t for t in access.attempts.get(key, []) if moment - t < 300]
        if len(recent) >= 8:
            raise HTTPException(429, "Too many attempts. Retry in five minutes.")
        access.attempts[key] = recent + [moment]
        with db.engine.connect() as c:
            row = c.execute(
                select(accounts).where(accounts.c.login == body.login)
            ).first()
        pw = body.password.get_secret_value()
        if (
            len(pw) <= 160
            and row
            and row.info["active"]
            and vault.check({body.login: row.credential}, body.login, pw)
        ):
            access.attempts.pop(key, None)
            return row.info
    raise HTTPException(403, "Invalid portal credentials")


def signed_in(request):
    p = request.session.get("portal")
    if not p:
        return None
    with db.engine.connect() as c:
        row = c.execute(
            select(accounts).where(accounts.c.login == p.get("login"))
        ).first()
    if row and row.info["active"] and row.info["version"] == p.get("version"):
        request.state.actor = "Portal " + row.info["login"]
        return row.info
    return None


def owns(info, o):
    return o[info["role"].lower()] == info["partner"]


def scoped(c, info, oid, line):
    o = db.record(db.read(c, oid))
    if not owns(info, o):
        raise PermissionError("Order outside your portal")
    require(line < len(o["lines"]), "Unknown order line")
    return o, o["lines"][line]


def public_order(c, info, o):
    lines = []
    for i, l in enumerate(o["lines"]):
        rows = merch.history(c, f"O{o['id']}-{i}")
        samples = []
        for r in (x for x in rows if x["kind"] == "Sample request"):
            events = merch.sample_events(rows, r)
            last = events[-1] if events else {}
            samples.append(
                {
                    "revision": r["revision"],
                    "type": r["sample_type"],
                    "round": r["round"],
                    "due": r["due"],
                    "status": last.get("decision", last.get("status", "Requested")),
                    "photo": next(
                        (
                            file_store.links(e)["photo"]
                            for e in reversed(events)
                            if e.get("photo")
                        ),
                        "",
                    ),
                    "ready_for_buyer": last.get("status") == "Received"
                    and "decision" not in last,
                }
            )
        approvals = [
            r for r in rows if r["kind"] == "Inspection" and r["stage"] == "Final"
        ]
        shipments = [
            {k: r.get(k) for k in ("consignment", "quantity", "etd", "eta")}
            for r in rows
            if r["kind"] == "Booking"
        ]
        for b in shipments:
            g = [r for r in rows if r.get("consignment") == b["consignment"]]
            b["eta"] = next(r["eta"] for r in reversed(g) if r.get("eta"))
            b["status"] = (
                "Cancelled"
                if any(r["kind"] == "Cancel booking" for r in g)
                else "Delivered"
                if any(r["kind"] == "Delivery" for r in g)
                else "Dispatched"
                if any(r["kind"] == "Dispatch" for r in g)
                else "Booked"
            )
        values = l["buyer"] | l["confirmed"]
        lines.append(
            {
                "line": i,
                "style": l["style"],
                "color": l["color"],
                "quantity": values.get("qty"),
                "delivery": l["target"],
                "sample": l["sample"],
                "counts": l["counts"],
                "samples": samples,
                "quality": "Hold"
                if l.get("qc_hold")
                else approvals[-1]["result"]
                if approvals
                else "Not recorded",
                "quality_report": {
                    k: approvals[-1].get(k)
                    for k in (
                        "result",
                        "sample",
                        "rejected",
                        "critical",
                        "major",
                        "minor",
                        "rejection_pct",
                        "within_tolerance",
                        "measurement",
                        "target",
                        "actual",
                        "tolerance",
                    )
                }
                if approvals
                else None,
                "shipments": shipments,
            }
        )
    return {"id": o["id"], "reference": o["ref"], "lines": lines}


def data(c, info):
    result = []
    for row in c.execute(select(db.orders).order_by(db.orders.c.id)):
        o = db.record(row)
        if owns(info, o):
            result.append(public_order(c, info, o))
    own = [
        {
            "id": r.id,
            "status": r.status,
            **{k: v for k, v in r.body.items() if k not in ("photo", "account")},
        }
        for r in c.execute(select(submissions).order_by(submissions.c.id.desc()))
        if r.body["account"] == info["login"]
        and any(o["id"] == r.body["order"] for o in result)
    ]
    return {"account": info, "orders": result, "submissions": own}


def submit(c, info, v):
    o, l = scoped(c, info, v.order, v.line)
    require(str(v.event_date) <= today(), "Event date cannot be in the future")
    if v.kind == "Sample approval":
        if info["role"] != "Buyer":
            raise PermissionError("Only the assigned buyer may submit sample decisions")
        rows = merch.history(c, f"O{v.order}-{v.line}")
        r = merch.find_kind(rows, "Sample request", v.sample_request)
        require(r and v.decision, "Choose a sample round and decision")
        latest = next(
            x
            for x in reversed(rows)
            if x["kind"] == "Sample request" and x["sample_type"] == r["sample_type"]
        )
        events = merch.sample_events(rows, r)
        require(
            latest["revision"] == r["revision"]
            and events
            and events[-1].get("status") == "Received",
            "Sample must be received and current",
        )
        require(
            events[-1]["event_date"] <= str(v.event_date), "Decision predates receipt"
        )
    else:
        if info["role"] != "Factory":
            raise PermissionError(
                "Only assigned factory can submit production or QC evidence"
            )
        if v.kind == "Production update":
            require(
                v.stage and v.count > l["counts"].get(v.stage, 0),
                "Record a greater cumulative production count",
            )
            require(
                v.count <= l["confirmed"].get("qty", 0),
                "Count exceeds confirmed PO quantity",
            )
        else:
            require(v.photo, "QC evidence requires a photograph")
            merch.validate_photo(v.photo)
    if v.photo:
        merch.validate_photo(v.photo)
    body = {
        **v.model_dump(mode="json"),
        "account": info["login"],
        "partner": info["partner"],
        "ref": o["ref"],
        "at": now(),
    }
    duplicate = any(
        r.body["account"] == info["login"]
        and r.status == "Pending"
        and all(
            r.body.get(k) == body.get(k)
            for k in (
                "order",
                "line",
                "kind",
                "sample_request",
                "stage",
                "count",
                "event_date",
                "decision",
            )
        )
        for r in c.execute(select(submissions))
    )
    require(not duplicate, "Equivalent submission already awaiting review")
    return c.execute(
        submissions.insert().values(body=file_store.store(body), status="Pending")
    ).inserted_primary_key[0]


def queue(c, u):
    ids = {o["id"] for o in u.orders(c)}
    return [
        {"id": r.id, "status": r.status, **file_store.links(r.body)}
        for r in c.execute(select(submissions).order_by(submissions.c.id.desc()))
        if r.body["order"] in ids
    ]


def review(c, u, v):
    u.allow(u == "reviewer" and not u.masked)
    row = c.execute(select(submissions).where(submissions.c.id == v.id)).first()
    require(row and row.status == "Pending", "Submission already reviewed or not found")
    body = dict(row.body)
    o = u.order(c, body["order"])
    # Revalidate partner assignment at review, not just submission.
    a = c.execute(select(accounts).where(accounts.c.login == body["account"])).first()
    require(
        a
        and a.info["active"]
        and a.info["partner"] == body["partner"]
        and owns(a.info, o),
        "Portal assignment changed",
    )
    require(
        (body["kind"] == "Sample approval") == (a.info["role"] == "Buyer"),
        "Portal role no longer permits this submission",
    )
    if v.decision == "Accept":
        if body["kind"] == "Sample approval":
            scope = merch.Scope(order=body["order"], line=body["line"])
            key, version, _, _ = merch.context(c, u, scope)
            entry = merch.Entry(
                order=body["order"],
                line=body["line"],
                version=version,
                revision=len(merch.history(c, key)),
                data=merch.SampleDecision(
                    kind="Sample decision",
                    sample_request=body["sample_request"],
                    decision=body["decision"],
                    event_date=body["event_date"],
                    feedback=(body["notes"] + " / portal " + body["account"])[:90],
                ),
            )
            merch.save(c, u, entry)
        elif body["kind"] == "Production update":
            db.change(
                c,
                body["order"],
                Action(
                    action="production",
                    line=body["line"],
                    version=o["version"],
                    stage=body["stage"],
                    count=body["count"],
                    date=body["event_date"],
                    reason=v.reason,
                ),
                u,
            )
        # QC evidence remains evidence, never a fabricated AQL inspection/pass.
    body.update(reviewer=u.actor, reviewed=now(), reason=v.reason)
    if (
        c.execute(
            submissions.update()
            .where(submissions.c.id == v.id, submissions.c.status == "Pending")
            .values(
                body=body, status="Accepted" if v.decision == "Accept" else "Rejected"
            )
        ).rowcount
        != 1
    ):
        raise RuntimeError("Submission changed. Refresh.")
    return {"ok": True}

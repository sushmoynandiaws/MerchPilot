import hashlib
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from threading import Event, Thread
from typing import Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

import access
import advanced
import carrier
import demo
import digest
import export_docs
import file_store
import finance_ops
import floor
import floor_sync
import shift_closing
import gateway
import lab
import lab_calculators
import lab_career
import lab_market
import lab_institute
import lab_journey
import lab_learning
import lab_pilot
import lab_studio
import lab_tracks
import ledger
import mail_sync as mail
import merch
import office
import operations as ops
import portal
import reports
import saas
import shift_ops
import store as db
import traceability
import vault
from domain import (
    LABEL,
    ROLES,
    STAGES,
    Action,
    FactorySplit,
    Model,
    NewOrder,
    Partner,
    PartnerMerge,
    PartnerUpdate,
    now,
    require,
    role_names,
    today,
)
from extract import extract, extract_upload, pdf_text
from warehouse import Warehouse, roll_label


@asynccontextmanager
async def life(app):
    if os.getenv("MERCH_PRODUCTION"):
        if (
            os.getenv("SEED_DEMO") != "0"
            or os.getenv("HTTPS_ONLY") != "1"
            or len(os.getenv("SESSION_SECRET", "")) < 32
            or not os.getenv("ERP_VAULT_KEY")
            or db.engine.dialect.name != "postgresql"
            or not os.getenv("ERP_HOSTS")
            or "*" in os.getenv("ERP_HOSTS", "")
        ):
            raise RuntimeError("Incomplete production environment")
        vault.cipher()
    db.init()
    saas.init()
    lab_pilot.init()
    lab_learning.init()
    if (
        not passwords
        and not vault.read("access")
        and (os.getenv("SEED_DEMO") != "1" or db.engine.dialect.name != "sqlite")
    ):
        raise RuntimeError("Protected workspace requires credentials. See DEPLOY.md.")
    if (
        not passwords
        and not vault.read("access")
        and (vault.read("account") or gateway.config()["items"] or vault.read("locked"))
    ):
        raise RuntimeError("Protected database. Restore ERP_PASSWORDS before starting.")
    if passwords:
        vault.save("locked", True)
    stop = Event()
    worker = Thread(target=mail.poll, args=(stop,), daemon=True)
    scheduler = Thread(target=digest.poll, args=(stop,), daemon=True)
    jobs = [worker, scheduler] if os.getenv("ERP_RUN_JOBS", "1") == "1" else []
    for job in jobs:
        job.start()
    try:
        with db.public_demo(mail.demo_batch):
            demo.init()
            yield
    finally:
        stop.set()
        for job in jobs:
            job.join(timeout=2)
        db.engine.dispose()


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None)
app.include_router(lab_calculators.router)
app.include_router(lab_career.router)
app.include_router(lab_career.private)
app.include_router(lab_market.private)
app.include_router(lab_market.router)
app.include_router(lab_studio.router)
app.include_router(lab_studio.private)
app.include_router(lab_journey.router)
app.include_router(lab_journey.learner_router)
app.include_router(lab_institute.router)
app.include_router(lab_tracks.learner_router)
app.include_router(lab_tracks.router)
app.include_router(lab_learning.router)
app.include_router(lab_pilot.router)
app.include_router(lab.router)
passwords = json.loads(os.getenv("ERP_PASSWORDS") or "{}")
if not isinstance(passwords, dict) or (
    passwords
    and (
        set(passwords) != set(ROLES)
        or any(not isinstance(v, str) or len(v) < 12 for v in passwords.values())
    )
):
    raise RuntimeError("Set one password of at least 12 characters for each role")
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=os.getenv("ERP_HOSTS", "localhost,127.0.0.1,testserver").split(","),
)


@app.middleware("http")
async def guard(request, call_next):
    training = request.url.path.startswith("/api/lab/")
    if request.url.path.rstrip("/") == "/internal/scheduled":
        # Neon strips client-supplied x-neon-* headers at its native ingress.
        ident = request.headers.get("x-neon-trigger-invocation-id")
        if (
            request.method != "POST"
            or not ident
            or os.getenv("NEON_BRANCH_ID") != "br-small-rice-bs9vohjl"
        ):
            return Response(status_code=403)
        event = await request.json()
        trigger = event.get("trigger", {})
        if (
            event.get("version") != 1
            or event.get("invocation_id") != ident
            or trigger.get("name") != "merchpilot-mail"
            or trigger.get("type") != "schedule"
        ):
            return Response(status_code=403)
        # Native cron deliveries can use an internal Host. Only normalize it
        # after verifying the Neon-only header, branch and schedule above.
        request.scope["headers"] = [
            (k, v) for k, v in request.scope["headers"] if k.lower() != b"host"
        ] + [(b"host", os.environ["ERP_HOSTS"].split(",")[0].encode())]
        return await call_next(request)
    if request.method == "POST":
        if (
            request.headers.get("x-merchpilot", request.headers.get("x-merchtrack"))
            != "1"
        ):
            return JSONResponse({"detail": "Missing request header"}, 403)
        studio_file = request.url.path in ("/api/lab/studio/import", "/api/lab/studio/tech-pack")
        career_file = request.url.path in ("/api/lab/career/import", "/api/lab/career/excel")
        career_export = request.url.path in ("/api/lab/career/pdf", "/api/lab/career/docx")
        limit = 1_000_000 if studio_file or career_file else 65536 if career_export else 4096 if training else 3200000
        if (
            not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > limit
        ):
            if studio_file:
                return JSONResponse({"detail": "Studio files must be at most 1 MB."}, 413)
            if career_file or career_export:
                return JSONResponse({"detail": "Use a file under 1 MB or a CV under 64 KB."}, 413)
            if training:
                return JSONResponse({"detail": "Use a costing sheet under 4 KB."}, 413)
            return JSONResponse({"detail": "Upload limit is 3 MB"}, 413)
    r = await call_next(request)
    path = request.url.path
    download = (
        request.method == "GET"
        and "attachment" in r.headers.get("Content-Disposition", "").lower()
    )
    if not training and not request.scope.get("mp_demo") and path.startswith("/api/") and (
        request.method == "POST"
        or path
        in ("/api/staff", "/api/sessions", "/api/security/review", "/api/system-health")
        or download
        or path.endswith(("/events", "/template", "/download", "/callback"))
        or path.startswith("/api/mail/")
        and path.split("/")[-1].isdigit()
    ):
        event = getattr(
            request.state,
            "event",
            "Download " + path
            if download
            else path
            if request.scope.get("route") and r.status_code != 404
            else "Unknown API request",
        )
        access.audit(getattr(request.state, "actor", "Guest"), event, r.status_code)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    first = e.errors()[0]
    return JSONResponse({"detail": str(first["loc"][-1]) + ": " + first["msg"]}, 422)


@app.exception_handler(IntegrityError)
async def duplicate(req, e):
    path = req.url.path
    detail = (
        "This company URL is already registered" if path == "/api/saas/admin/invite"
        else "This transaction reference is already assigned to an invoice"
        if path.startswith("/api/saas/billing/invoices/")
        else "Duplicate PO reference for this buyer or duplicate partner"
    )
    return JSONResponse({"detail": detail}, 409)


@app.exception_handler(ValueError)
@app.exception_handler(PermissionError)
@app.exception_handler(LookupError)
@app.exception_handler(RuntimeError)
async def problem(req, e):
    return JSONResponse(
        {"detail": str(e)},
        403
        if isinstance(e, PermissionError)
        else 404
        if isinstance(e, LookupError)
        else 409
        if isinstance(e, RuntimeError)
        else 422,
    )


def role(request: Request):
    session(request)
    u = getattr(request.state, "user", None)
    if not u:
        raise HTTPException(401, "Please sign in again")
    if u.specialist and request.method == "POST":
        path = request.url.path
        allowed = {
            "/api/otp", "/api/sessions/revoke", "/api/report", "/api/merch/read",
            "/api/merch/save", "/api/export-docs/read", "/api/export-docs/download",
            "/api/carrier/read", "/api/copilot", "/api/assistant",
        }
        department_paths = {
            "QA": {"/api/qc-templates", "/api/advanced", "/api/factory-floor"},
            "Commercial": {"/api/export-docs/save", "/api/shipment-policy"},
            "Finance": {"/api/finance-ops", "/api/ledger", "/api/merch/print", "/api/advanced", "/api/factory-floor"},
        }
        sync_review = u.department == "QA" and re.fullmatch(
            r"/api/factory-floor/sync-review/[0-9]+", path
        )
        u.allow(path in allowed or path in department_paths[u.department] or sync_review)
    return u


current_user = Depends(role)
source_text = Form("")
source_file = File(None)


class Login(Model):
    role: str = Field(max_length=40, pattern=r"^[a-z][a-z0-9._-]*$")
    password: str = Field(default="", max_length=160)
    code: str = Field(default="", max_length=6)


@app.get("/api/health")
def health(response: Response):
    if release := os.getenv("MERCH_RELEASE"):
        response.headers["X-MerchPilot-Release"] = release
    return {"ok": True}


def demo_session(request):
    role = request.session.get("demo_role")
    result = {"role": None, "users": role_names(), "demo": True, "public_demo": True}
    request.state.user = None
    if role in ROLES:
        user = access.User(role)
        request.state.user = user
        result.update(role=role, login=role, masked=False, full=True, department=user.department, otp=False)
    return result


@app.get("/api/session")
def session(request: Request):
    if request.scope.get("mp_demo"):
        return demo_session(request)
    company = request.scope.get("mp_company")
    access_data = vault.read("access", {})
    epoch = access_data.get("epoch", "env" if passwords else "demo")
    result = {"role": None, "users": role_names(), "demo": epoch == "demo"}
    if request.url.path == "/api/session" and db.demo_engine is not None:
        result["public_demo_available"] = True
    if company:
        result["company"] = company
    elif saas.enabled():
        result["company_admin"] = epoch != "demo"
    request.state.user = None
    if request.session.get("epoch") == epoch and access.session_valid(
        request.session.get("login", ""), request.session.get("sid")
    ):
        profile = access.profile(request.session.get("login", ""))
        if profile:
            u, version, _ = profile
            otp = access.otp_info(u.login)
            if version == request.session.get("version") and request.session.get(
                "otp"
            ) == otp.get("epoch", 0):
                request.state.user = u
                request.state.actor = u.actor
                result.update(
                    role=str(u),
                    login=u.login,
                    masked=u.masked,
                    full=u.full,
                    department=u.department,
                    otp=bool(otp.get("active")),
                )
                result["users"][str(u)] = u.name
    if request.url.path == "/api/session" and not result["role"] and not result["demo"]:
        result["sign_in_roles"] = access.sign_in_roles()
    return result


@app.post("/api/login")
def login(request: Request, body: Login):
    if request.scope.get("mp_demo"):
        if body.role not in ROLES or body.password or body.code:
            raise HTTPException(403, "Choose a public demo role")
        ident = demo.start(request.session.get("demo_id"))
        if not ident:
            raise HTTPException(503, "Public demo is at capacity. Try again shortly.")
        request.session.clear()
        request.session.update(demo_id=ident, demo_role=body.role)
        return demo_session(request)
    request.state.actor = body.role
    a = vault.read("access", {})
    u, version, otp = access.authenticate(
        request, body.role, body.password, body.code, a, passwords
    )
    sid = access.start_session(u, request.session.get("sid"))
    request.session.clear()
    request.session.update(
        sid=sid,
        epoch=a.get("epoch", "env" if passwords else "demo"),
        login=u.login,
        version=version,
        otp=otp,
    )
    return session(request)


@app.post("/api/logout")
def logout(request: Request):
    if request.scope.get("mp_demo"):
        demo.end(request.session.get("demo_id"))
        request.session.clear()
        return demo_session(request)
    session(request)
    if request.state.user and request.session.get("sid"):
        access.revoke_session(
            request.state.user, vault.fingerprint(request.session["sid"])
        )
    request.session.clear()
    return session(request)


@app.get("/api/sessions")
def active_sessions(request: Request, user=current_user):
    return access.active_sessions(user, request.session["sid"])


@app.post("/api/sessions/revoke")
def revoke_session(body: dict[str, str], request: Request, user=current_user):
    identity = body.get("key", "")
    require(0 < len(identity) <= 100, "Choose a session")
    current = identity == vault.fingerprint(request.session["sid"])
    access.revoke_session(user, identity)
    if current:
        request.session.clear()
    request.state.event = "Revoked workspace session"
    return {"current": current}


@app.get("/api/staff")
def staff(user=current_user):
    user.allow(user == "manager")
    return access.staff()


@app.post("/api/staff")
def employee(body: access.Employee, request: Request, authorized=current_user):
    admin(request)
    request.state.event = f"Staff {body.login} • {body.department} • {'active' if body.active else 'disabled'} • {', '.join(body.buyers) or 'all buyers'}"
    access.save_employee(body)
    return {"ok": True}


@app.get("/api/activity")
def activity(q: str = "", offset: int = 0, user=current_user):
    user.allow(user == "manager")
    return access.history(q[:90], offset)


@app.post("/api/otp")
def otp(body: access.TwoFactor, request: Request, user=current_user):
    user.allow(not session(request)["demo"])
    request.state.event = (
        "Authenticator • "
        + body.action
        + (" " + body.employee if body.action == "reset" else "")
    )
    return access.two_factor(user, body)


def workspace(c, user, orders, masters=None):
    if masters is None:
        masters = [] if user.masked else db.partner_rows(c)
    pipeline = [] if user.masked else ops.pipeline(c, user)
    outbox = (
        []
        if user.masked
        else [
            (
                r.id,
                r.status,
                bool(
                    r.status == "Sent"
                    and r.acted
                    and digest.reminder_due(r.acted) <= datetime.now(UTC)
                ),
            )
            for r in c.execute(
                select(
                    digest.outbox.c.id,
                    digest.outbox.c.status,
                    digest.outbox.c.buyer,
                    digest.outbox.c.info["acted"].as_string().label("acted"),
                ).order_by(digest.outbox.c.id)
            )
            if digest.visible(user, r)
        ]
    )
    ids = {o["id"] for o in orders}
    scopes = {f"O{o['id']}-{i}" for o in orders for i in range(len(o["lines"]))}
    workspace_rows = advanced.all_rows(c)
    milestones = advanced.milestone_calendar(orders, workspace_rows)
    register_versions = [
        r["revision"]
        for r in workspace_rows
        if (r["kind"] in advanced.PROC and user.full) or r.get("order") in ids
        or r["kind"] == "Fabric roll QC"
    ]
    merch_versions = []
    carrier_versions = []
    portal_versions = []
    if not user.masked:
        scopes.update(f"I{x['id']}" for x in pipeline)
        if user.full:
            scopes.add("Factories")
        for key, revision in c.execute(
            select(merch.records.c.scope, func.max(merch.records.c.revision))
            .group_by(merch.records.c.scope)
            .order_by(merch.records.c.scope)
        ):
            if key in scopes:
                merch_versions.append((key, revision))
        for key, revision in c.execute(
            select(carrier.events.c.scope, func.max(carrier.events.c.id))
            .group_by(carrier.events.c.scope)
            .order_by(carrier.events.c.scope)
        ):
            if key.split(":", 1)[0] in scopes:
                carrier_versions.append((key, revision))
        portal_versions = [
            (r.id, r.status)
            for r in c.execute(
                select(portal.submissions.c.id, portal.submissions.c.status)
                .where(portal.submissions.c.body["order"].as_integer().in_(ids))
                .order_by(portal.submissions.c.id)
            )
        ]
        if user == "manager":
            portal_versions.extend(
                sorted((a["login"], a["version"]) for a in portal.account_list(c))
            )
    versions = [
        today(),
        c.scalar(select(vault.config.c.value).where(vault.config.c.name == "schedule"))
        if user == "manager"
        else None,
        [
            (p["id"], p["version"])
            for p in masters
            if not user.masked and (p["kind"] == "Factory" or user.can_see(p["name"]))
        ],
        user.login,
        str(user),
        user.masked,
        user.buyers,
        [(o["id"], o["version"]) for o in orders],
        [(x["id"], x["version"]) for x in pipeline],
        outbox,
        merch_versions,
        carrier_versions,
        register_versions,
        portal_versions,
        [
            tuple(r)
            for r in c.execute(
                select(mail.messages.c.id, mail.messages.c.acted)
                .where(mail.messages.c.status == "Pending")
                .order_by(mail.messages.c.id)
            )
        ]
        if user.full
        else [],
        ledger.settings(c)[0] if user.full else 0,
        c.scalar(select(func.max(floor.records.c.id))) or 0,
    ]
    alerts = {
        "login": user.login,
        "today": today(),
        "revision": hashlib.sha256(json.dumps(versions).encode()).hexdigest(),
        "deadlines": sum(
            not x["done"]
            and (x["due"] <= today() or x["latePlan"] or x.get("status") == "Blocked")
            for x in [*ops.calendar(orders), *milestones]
        ),
        "approval": sum(status == "Pending" for _, status, _ in outbox)
        if user == "manager"
        else 0,
        "inquiries": sum(
            x["stage"] not in ("Converted", "Closed") and x["due"] <= today()
            for x in pipeline
        ),
    }
    return alerts, pipeline, milestones


@app.get("/api/data")
def data(user=current_user):
    with db.workspace_engine().connect() as c:
        orders = user.orders(c)
        ids = [o["id"] for o in orders]
        masters = [] if user.masked else db.partner_rows(c)
        partners = [
            p for p in masters if p["kind"] == "Factory" or user.can_see(p["name"])
        ]
        if user.masked:
            partners = []
        elif not user.full:
            for p in partners:
                if p["kind"] == "Factory":
                    p["contact"] = ""
        logs = c.execute(
            select(db.events)
            .where(db.events.c.action == "production", db.events.c.oid.in_(ids))
            .order_by(db.events.c.id)
        ).mappings()
        changes = [
            {
                "id": e["oid"],
                "date": reports.local(e["at"]),
                "values": {k: e["after"][k] - e["before"][k] for k in STAGES},
            }
            for e in logs
        ]
        if user.full:
            mail.review_mail(c, orders)
        alerts, pipeline, milestones = workspace(c, user, orders, masters)
        db.show_canonical_partners(orders, masters, user)
        signals = (
            digest.signals(*digest.followups(c, user, orders, pipeline, milestones))
            if not user.masked
            else {}
        )
        sources = {x["oid"]: x["id"] for x in pipeline if x.get("oid")}
        for o in orders:
            if o["id"] in sources:
                o["inquiry"] = sources[o["id"]]
        return {
            **alerts,
            "signals": signals,
            "overdueActions": signals.get("escalated", 0),
            "orders": orders,
            "masked": user.masked,
            "partners": partners,
            "importBatches": office.recent_batches(c, user) if not user.masked else [],
            "labels": {
                k: v
                for k, v in LABEL.items()
                if not user.masked or k not in {"price", "pack", "currency"}
            },
            "stages": STAGES,
            "changes": changes,
            "role": user,
        }


@app.get("/api/orders/{oid}/events")
def history(oid: int, user=current_user):
    with db.workspace_engine().connect() as c:
        user.allow(not user.masked)
        user.order(c, oid)
        return db.history(c, oid)


@app.get("/api/orders/{oid}/revisions/{line}")
def revisions(oid: int, line: int, quantity: int | None = None, user=current_user):
    user.allow(not user.masked)
    with db.workspace_engine().connect() as c:
        return advanced.change_impact(c, user, user.order(c, oid), line, quantity)


@app.post("/api/partners")
def add(body: Partner, request: Request, user=current_user):
    if user == "manager":
        raise PermissionError("Read only")
    user.allow(user.full)
    with db.workspace_engine().begin() as c:
        partner = db.save_partner(c, body, user.actor)
    request.state.event = f"Created {partner['kind']} partner #{partner['id']}"
    return partner


@app.post("/api/partners/{pid}")
def update_partner(pid: int, body: PartnerUpdate, request: Request, user=current_user):
    user.allow(user.full and user in ("reviewer", "manager"))
    with db.workspace_engine().begin() as c:
        partner = db.save_partner(c, body, user.actor, pid)
    request.state.event = f"Partner #{pid} revised"
    return partner


@app.post("/api/partners/{pid}/merge/{action}")
def merge_partner(
    pid: int,
    action: Literal["preview", "commit"],
    body: PartnerMerge,
    request: Request,
    user=current_user,
):
    user.allow(user.full and user in ("reviewer", "manager"))
    with db.workspace_engine().begin() as c:
        result = db.merge_partner(c, pid, body, user.actor, commit=action == "commit")
    if action == "commit":
        request.state.event = f"Partner merged into #{body.target} from #{pid}"
    return result


@app.get("/api/partners/{pid}/history")
def partner_history(pid: int, user=current_user):
    user.allow(user.full)
    with db.workspace_engine().connect() as c:
        return list(
            c.scalars(
                select(db.partner_events.c.body)
                .where(
                    (db.partner_events.c.partner == pid)
                    | (
                        db.partner_events.c.body["after"]["merged_into"].as_integer()
                        == pid
                    )
                )
                .order_by(db.partner_events.c.id.desc())
            )
        )


@app.post("/api/orders")
def create(body: NewOrder, user=current_user):
    if user == "manager":
        raise PermissionError("Read only")
    user.allow(
        not user.masked and user.can_see(body.buyer) and (not body.mail_id or user.full)
    )
    with db.workspace_engine().begin() as c:
        if body.mail_id:
            body.text = mail.claim(c, body.mail_id, user.actor)
        oid = db.create(c, body, user.actor)
        if body.mail_id:
            c.execute(
                mail.messages.update()
                .where(mail.messages.c.id == body.mail_id)
                .values(order_id=oid)
            )
        return {"id": oid}


@app.post("/api/orders/{oid}/factory-split")
def factory_split(oid: int, body: FactorySplit, request: Request, user=current_user):
    user.allow(user == "reviewer" and not user.masked)
    request.state.event = f"Order {oid} factory split"
    with db.workspace_engine().begin() as c:
        user.order(c, oid)
        db.split_order(c, oid, body, user.actor)
    return {"ok": True}


@app.post("/api/orders/{oid}")
def change(oid: int, body: Action, request: Request, user=current_user):
    request.state.event = f"Order {oid} • {body.action} • line {body.line + 1}"
    user.allow(
        (not user.masked or body.action == "production")
        and (not body.mail_id or user.full)
    )
    with db.workspace_engine().begin() as c:
        user.order(c, oid)
        if body.mail_id:
            require(body.action == "document", "Only link mail as evidence")
            body.text = mail.claim(c, body.mail_id, user.actor, oid)
        db.change(c, oid, body, user)
    return {"ok": True}


@app.post("/api/extract")
def parse(
    text: str = source_text, file: UploadFile | None = source_file, user=current_user
):
    if user == "manager":
        raise PermissionError("Read only")
    user.allow(not user.masked)
    if not user.full:
        result = extract(pdf_text(file.file.read(3000001)) if file else text, "rules")
    else:
        result = extract_upload(file.file.read(5000001)) if file else extract(text)
    mail.screen_changes(
        result["text"], result["fields"], result.setdefault("warnings", [])
    )
    return result


class Report(Model):
    ids: list[int]
    end: date
    days: Literal[1, 7, 30] = 1
    start: date | None = None
    view: Literal[
        "Monitoring",
        "Production movements",
        "Shift performance",
        "Hourly production",
        "Station WIP",
        "Shift closing",
        "Data exceptions",
        "Milestones",
        "PO revisions",
        "Follow-ups",
    ] = "Monitoring"
    format: Literal["json", "pdf", "xlsx", "csv"]
    preview: str | None = None


@app.post("/api/report")
def report(q: Report, request: Request, user=current_user):
    user.allow(not user.masked)
    request.state.event = f"Report {q.view} • {q.format} • {q.end}"
    first = q.start or date.fromordinal(max(1, q.end.toordinal() - q.days + 1))
    require(
        first <= q.end and (q.end - first).days <= 366,
        "Choose a date range of up to 367 days",
    )
    start = first.isoformat()
    end = q.end.isoformat()
    with db.workspace_engine().connect() as c:
        orders = user.orders(
            c,
            select(db.orders).where(db.orders.c.id.in_(q.ids)),
            details=q.view != "Production movements",
        )
        masters = db.partner_rows(c)
        db.show_canonical_partners(orders, masters, user)
        ids = [o["id"] for o in orders]
        activity = select(db.events).where(db.events.c.oid.in_(ids))
        if q.view == "Production movements":
            activity = activity.where(db.events.c.action == "production")
        events = (
            c.execute(activity.order_by(db.events.c.id)).mappings()
            if q.view in ("Monitoring", "Production movements", "PO revisions")
            else ()
        )
        if user.full and q.view in ("Monitoring", "Data exceptions", "Follow-ups"):
            mail.review_mail(c, orders)
        checks = ops.quality(orders, masters) if q.view == "Data exceptions" else []
        milestones = (
            (
                ops.calendar(orders)
                + advanced.milestone_calendar(orders, advanced.all_rows(c))
            )
            if q.view == "Milestones"
            else []
        )
        if q.view in ("Shift performance", "Hourly production", "Station WIP"):
            result, links = shift_ops.report(
                c, orders, start, end, hourly=q.view == "Hourly production", station_wip=q.view == "Station WIP"
            )
        elif q.view == "Shift closing":
            result, links = shift_closing.report(c, orders, start, end)
        elif q.view == "Follow-ups":
            tasks, _ = digest.followups(
                c,
                user,
                orders,
                [],
                advanced.milestone_calendar(orders, advanced.all_rows(c)),
            )
            result, links = reports.actions(orders, tasks)
        else:
            result, links = reports.dataset(
                q.view, orders, events, start, end, checks, milestones
            )
    label = f"{q.view}   /   " if q.view != "Monitoring" else ""
    period = (
        "Open order actions"
        if q.view == "Follow-ups"
        else "Current exceptions"
        if q.view == "Data exceptions"
        else f"{start} to {end}"
    )
    title = f"MerchPilot   /   {label}{period}   /   Asia/Dhaka"
    fingerprint = hashlib.sha256(
        json.dumps([title, result, links], sort_keys=True).encode()
    ).hexdigest()
    if q.format == "json":
        return {"title": title, "rows": result, "links": links, "preview": fingerprint}
    if q.preview and q.preview != fingerprint:
        raise RuntimeError("Report changed. Refresh the preview before exporting.")
    if not result:
        raise ValueError("No report rows in this period")
    mime = (
        "application/pdf"
        if q.format == "pdf"
        else "text/csv"
        if q.format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return Response(
        reports.export(result, title, q.format),
        media_type=mime,
        headers={
            "Content-Disposition": f"attachment; filename=MerchPilot-{end}.{q.format}"
        },
    )


def admin(request: Request):
    if role(request) != "manager" or session(request)["demo"]:
        raise PermissionError("Protect the workspace and sign in as Manager first")
    return True


manager = Depends(admin)


def lab_manager(request: Request):
    if db.company_slug.get() or request.scope.get("mp_demo"):
        raise PermissionError("Use the platform Manager workspace to administer the Lab.")
    return admin(request)


pilot_manager = Depends(lab_manager)


@app.get("/api/admin/lab-institutes")
def institute_list(authorized=pilot_manager):
    with lab_learning.engine().connect() as c:
        return lab_institute.managed(c)


@app.post("/api/admin/lab-institutes")
def institute_create(body: lab_institute.NewCohort, request: Request, authorized=pilot_manager):
    ident = lab_institute.create(body)
    request.state.event = f"Created Lab institute cohort #{ident}"
    return {"id": ident}


@app.get("/api/admin/lab-institutes/{ident}")
def institute_report(ident: int, authorized=pilot_manager):
    with lab_learning.engine().connect() as c:
        return lab_institute.report(c, ident)


@app.post("/api/admin/lab-institutes/{ident}/invites")
def institute_invites(ident: int, body: lab_institute.InviteBatch, request: Request, authorized=pilot_manager):
    with lab_learning.engine().begin() as c:
        result = lab_institute.issue(c, ident, body.count)
    request.state.event = f"Issued Lab institute invites for cohort #{ident}"
    return result


@app.post("/api/admin/lab-institutes/{ident}/close")
def institute_close(ident: int, request: Request, authorized=pilot_manager):
    lab_institute.close(ident)
    request.state.event = f"Closed Lab institute cohort #{ident}"
    return {"ok": True}


@app.get("/api/admin/lab-mentors")
def lab_mentors(authorized=pilot_manager):
    return lab_learning.mentors()


@app.post("/api/admin/lab-mentors")
def change_lab_mentor(body: lab_learning.MentorAccess, request: Request, authorized=pilot_manager):
    lab_learning.set_mentor(body)
    request.state.event = "Updated Lab mentor access"
    return {"ok": True}


@app.get("/api/admin/lab-pilot")
def pilot_cohorts(authorized=pilot_manager):
    return lab_pilot.list_cohorts()


@app.post("/api/admin/lab-pilot")
def pilot_create(body: lab_pilot.NewCohort, request: Request, authorized=pilot_manager):
    ident = lab_pilot.create(body)
    request.state.event = f"Created Lab pilot cohort #{ident}"
    return {"id": ident}


@app.get("/api/admin/lab-pilot/{ident}")
def pilot_results(ident: int, authorized=pilot_manager):
    return lab_pilot.results(ident)


@app.post("/api/admin/lab-pilot/{ident}/invites")
def pilot_invites(ident: int, body: lab_pilot.Issue, request: Request, authorized=pilot_manager):
    codes = lab_pilot.issue(ident, body.count)
    request.state.event = f"Issued {len(codes)} Lab pilot invites for cohort #{ident}"
    return {"codes": codes}


@app.post("/api/admin/lab-pilot/{ident}/close")
def pilot_close(ident: int, request: Request, authorized=pilot_manager):
    lab_pilot.close(ident)
    request.state.event = f"Closed Lab pilot cohort #{ident}"
    return {"ok": True}


@app.post("/api/secure")
def secure(body: dict[str, str], request: Request, user=current_user):
    if not session(request)["demo"] or user != "manager":
        raise PermissionError("Only the demo manager can set up access")
    vault.protect(body)
    access.revoke_session(user, vault.fingerprint(request.session["sid"]))
    request.session.clear()
    return {"ok": True}


@app.get("/api/security/review")
def security_review(user=current_user):
    user.allow(user == "manager")
    return {"login": access.login_review()}


@app.get("/api/system-health")
def system_health(user=current_user):
    user.allow(user == "manager")
    return digest.system_health()


@app.get("/api/gateway")
def routes(user=current_user, days: int = 1):
    user.allow(user.full)
    require(days in (1, 7, 30, 90), "Choose a supported activity range")
    return gateway.public(days, user == "manager")


@app.get("/api/gateway/models/{identity}")
def route_models(identity: str, authorized=manager):
    return gateway.saved_models(identity)


@app.post("/api/gateway/benchmark")
def benchmark(body: gateway.Benchmark, authorized=manager):
    return gateway.benchmark(body)


@app.post("/api/gateway/models")
def catalog(body: gateway.Credentials, authorized=manager):
    return gateway.models(body)


@app.post("/api/gateway/add")
def add_route(body: gateway.Credentials, authorized=manager):
    gateway.add(body)
    return gateway.public(manager=True)


@app.post("/api/gateway/edit")
def edit_route(body: gateway.RouteOp, authorized=manager):
    gateway.edit(body)
    return gateway.public(manager=True)


@app.post("/api/gateway/policy")
def policy(body: gateway.Policy, authorized=manager):
    gateway.set_policy(body)
    return gateway.public(manager=True)


class Trial(Model):
    text: str = Field(min_length=1, max_length=10000)
    mode: Literal["rules", "sandbox", "backup"]


@app.post("/api/gateway/test")
def test_route(body: Trial, request: Request, user=current_user):
    user.allow(user.full)
    if body.mode != "rules":
        admin(request)
    return extract(
        body.text, "rules" if body.mode == "rules" else "sandbox", body.mode == "backup"
    )


@app.get("/api/mail/pending")
def pending(user=current_user):
    if not user.full:
        return 0
    with db.workspace_engine().connect() as c:
        return c.scalar(
            select(func.count())
            .select_from(mail.messages)
            .where(mail.messages.c.status == "Pending")
        )


@app.get("/api/alerts")
def alerts(user=current_user):
    with db.workspace_engine().connect() as c:
        orders = user.orders(c)
        result, _, _ = workspace(c, user, orders)
    return {**result, "pending": pending(user)}


@app.get("/api/mail")
def inbox(
    user=current_user,
    offset: int = 0,
    status: Literal["Pending", "Linked", "Dismissed"] = "Pending",
    q: str = "",
):
    user.allow(user.full)
    table = mail.messages
    columns = [col for col in table.c if col.name != "payload"]
    query = select(*columns).where(table.c.status == status)
    term = q.strip()[:120]
    if term:
        query = query.where(
            table.c.info["subject"].as_string().icontains(term, autoescape=True)
            | table.c.info["sender"].as_string().icontains(term, autoescape=True)
        )
    with db.workspace_engine().connect() as c:
        matches = (
            c.scalar(select(func.count()).select_from(query.subquery()))
            if term
            else None
        )
        counts = dict(
            c.execute(
                select(table.c.status, func.count()).group_by(table.c.status)
            ).all()
        )
        items = c.execute(
            query.order_by(table.c.id.desc()).limit(25).offset(max(offset, 0))
        ).all()
    return {
        "items": [mail.summary(row) for row in items],
        "counts": counts,
        "matches": matches if matches is not None else counts.get(status, 0),
        "account": mail.public_account(),
        "syncMinutes": 30 if os.getenv("NEON_BRANCH_ID") else 5,
        "lastScheduledCheck": vault.read("lastScheduledCheck"),
        "hosts": mail.HOSTS,
        "google": mail.google_ready(),
        "cloud": gateway.config()["mail"],
        "manualCloud": gateway.config()["documents"],
    }


@app.post("/api/mail/demo")
def sample_mail(request: Request, user=current_user):
    if not session(request)["demo"]:
        raise PermissionError("Samples are available in demo mode only")
    if user == "manager":
        raise PermissionError("Use the reporting assistant or merchandiser role")
    return {"added": mail.demo_batch()}


@app.post("/api/mail/connect")
def connect_mail(body: mail.Connection, authorized=manager):
    mail.connect(body)
    return mail.public_account()


@app.post("/api/mail/sync")
def sync_mail(authorized=manager):
    result = mail.sync(True)
    require(result, "Connect or resume the mailbox first")
    if result["error"]:
        raise ValueError(result["error"])
    return result


@app.post("/api/mail/control/{action}")
def control(action: Literal["pause", "resume", "disconnect"], authorized=manager):
    with vault.exclusive_job("mailbox"):
        a = vault.read("account")
        require(a, "No connected mailbox")
        a["paused"] = action == "pause"
        a["next"] = 0
        vault.save("account", None if action == "disconnect" else a)
    return mail.public_account()


# The callback query can contain a single-use code. Do not include it in access logs.
class CallbackFilter(logging.Filter):
    def filter(self, record):
        return "/api/google/callback" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(CallbackFilter())


@app.post("/api/google/start")
def google_start(request: Request, body: mail.Folder, authorized=manager):
    slug = db.company_slug.get()
    state = (slug + "." if slug else "") + secrets.token_urlsafe()
    public = os.getenv("ERP_PUBLIC_ORIGIN", "").rstrip("/")
    callback = (
        public + "/api/google/callback"
        if public
        else str(request.url_for("google_return"))
    )
    request.session["connect"] = [state, callback, body.folder, time.time()]
    return {"url": mail.oauth_url(state, callback)}


@app.get("/api/google/callback")
def google_return(
    request: Request, state: str = "", code: str = "", authorized=manager
):
    item = request.session.pop("connect", None)
    success = False
    if (
        item
        and state.isascii()
        and secrets.compare_digest(state, item[0])
        and time.time() - item[3] < 600
        and code
    ):
        try:
            mail.google_connect(code, item[1], item[2])
            success = True
        except ValueError:
            pass
    slug = db.company_slug.get()
    home = "/?company=" + slug if slug else "/"
    return RedirectResponse(home + "#Mailbox/" + ("connected" if success else "failed"), 303)


@app.get("/api/mail/{mid}")
def message(mid: int, user=current_user):
    user.allow(user.full)
    with db.workspace_engine().connect() as c:
        item = mail.get_item(c, mid, refresh=True)
        item["conversation"] = ops.conversation(mail.thread_items(c, item))
        item["inquiry"] = c.scalar(
            select(ops.inquiries.c.id)
            .where(ops.inquiries.c.body["source_id"].as_integer() == mid)
            .limit(1)
        )
        return item


@app.post("/api/mail/{mid}/analyse-thread")
def analyse_thread(mid: int, user=current_user):
    user.allow(user.full)
    with db.workspace_engine().connect() as c:
        items = mail.thread_items(c, mail.get_item(c, mid))
    require(items, "No active messages")
    return ops.conversation(items, True)


@app.post("/api/mail/{mid}/ocr/{part}")
def scan_mail(mid: int, part: int, user=current_user):
    user.edit()
    user.allow(user.full)
    require(gateway.config()["documents"], "Enable manual cloud processing first")
    mail.read_scan(mid, part)
    return {"ok": True}


@app.post("/api/mail/{mid}/{decision}")
def dismiss(mid: int, decision: Literal["dismiss", "restore"], user=current_user):
    if user == "manager":
        raise PermissionError("Read only")
    user.allow(user.full)
    t = mail.messages
    with db.workspace_engine().begin() as c:
        if decision == "dismiss":
            mail.claim(c, mid, user.actor, status="Dismissed")
        elif (
            c.execute(
                t.update()
                .where(t.c.id == mid, t.c.status == "Dismissed")
                .values(status="Pending", actor=user.actor, acted=now())
            ).rowcount
            != 1
        ):
            raise RuntimeError("Message status changed")
    return {"ok": True}


@app.post("/api/qc-templates")
def qc_template(body: merch.QCPlan, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        saved = merch.save_qc_plan(c, user, body)
    request.state.event = "Buyer QC template " + str(saved["id"])
    return saved


@app.post("/api/merch/read")
def merch_read(body: merch.Scope, user=current_user):
    with db.workspace_engine().connect() as c:
        key, version, info, _line = merch.context(c, user, body)
        rows = merch.history(c, key)
        bom = merch.current_bom(rows, info.get("qty"), info.get("currency"))
        cost = merch.find_kind(rows, "Costing")
        procurement = advanced.all_rows(c) if body.order and user.full else []
        warehouse = Warehouse(procurement) if procurement else None
        purchases = {
            r["revision"]
            for r in procurement
            if r["kind"] == "Purchase order"
            and r["order"] == body.order
            and r["line"] == body.line
        }
        receipts = {
            r["revision"]
            for r in procurement
            if r["kind"] == "Goods receipt" and r["purchase"] in purchases
        }
        vendor_bills = [
            bill
            for bill in advanced.supplier_balances(procurement)
            if bill["receipt"] in receipts
        ]
        availability, lots = (
            advanced.bom_stock(bom, procurement, warehouse, body.order, body.line)
            if bom and body.order and user.full else ([], [])
        )
        carrier_status = {}
        for booking in (r for r in rows if r["kind"] == "Booking"):
            events = carrier.timeline(c, key + ":" + booking["consignment"])
            actual = [event for event in events if event["classifier"] == "ACT"]
            if actual:
                carrier_status[booking["consignment"]] = actual[-1]
        capacity = (
            advanced.factory_capacity(c, user)
            if body.inquiry
            and user.full
            and any(r["kind"] == "Quotation" for r in rows)
            else {}
        )
        return {
            "current_bom": bom["revision"] if bom else None,
            "current_cost": cost["revision"]
            if cost and bom and cost["bom"] == bom["revision"]
            else None,
            "availability": availability,
            "lots": lots,
            "supplier_bills": vendor_bills,
            "carrier": carrier_status,
            "finance_by_currency": merch.finance_summaries(rows, info.get("currency")),
            "forms": merch.forms,
            "qc_templates": merch.buyer_qc_plans(c, user.order(c, body.order)["buyer"]) if body.order else [],
            "version": version,
            "rows": [file_store.links(r) for r in rows],
            "finance": merch.finance_summary(rows, info.get("currency")),
            "profiles": [file_store.links(r) for r in merch.history(c, "Factories")]
            if body.inquiry and user.full
            else [],
            "capacity": capacity.get("windows", []),
            "factory_aliases": capacity.get("aliases", {}),
        }


@app.post("/api/shipment-policy")
def shipment_policy(body: export_docs.Policy, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        saved = export_docs.save_policy(c, user, body)
    request.state.event = "Shipment policy / " + body.buyer
    return saved


@app.post("/api/export-docs/read")
def export_docs_read(body: export_docs.Scope, user=current_user):
    with db.workspace_engine().connect() as c:
        return export_docs.view(c, user, body)


@app.post("/api/export-docs/save")
def export_docs_save(body: export_docs.Entry, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        record = export_docs.save(c, user, body)
    request.state.event = f"{body.data.kind} / PO {body.order} / booking {body.booking}"
    return record


@app.post("/api/export-docs/download")
def export_docs_download(body: export_docs.Download, request: Request, user=current_user):
    with db.workspace_engine().connect() as c:
        content, extension = export_docs.download(c, user, body)
    request.state.event = f"{body.document} download / PO {body.order} / booking {body.booking}"
    mime = "application/pdf" if extension == "pdf" else office.MIME
    filename = body.document.lower().replace(" ", "-")
    return Response(
        content, media_type=mime,
        headers={"Content-Disposition": f"attachment; filename={filename}-{body.order}-{body.booking}.{extension}"},
    )


@app.post("/api/merch/simulate")
def profit_scenario(body: merch.ProfitScenario, user=current_user):
    with db.workspace_engine().connect() as c:
        return merch.simulate_profit(c, user, body)


@app.post("/api/merch/save")
def merch_save(body: merch.Entry, request: Request, user=current_user):
    if request.scope.get("mp_demo") and body.data.kind != "Inspection":
        raise HTTPException(403, "The public demo supports garment QC inspections.")
    with db.workspace_engine().begin() as c:
        result = file_store.links(merch.save(c, user, body))
        request.state.event = f"{body.data.kind} / PO {body.order} / IN {body.inquiry} / line {body.line + 1}"
        return result


@app.post("/api/merch/print")
def merch_print(body: merch.PrintRecord, user=current_user):
    with db.workspace_engine().connect() as c:
        key, _, info, _line = merch.context(c, user, body)
        row = next(
            (
                r
                for r in merch.history(c, key)
                if r["revision"] == body.revision
                and r["kind"] in ("Proforma invoice", "Financial invoice")
            ),
            None,
        )
        require(
            row
            and row["revision"]
            not in merch.corrected(merch.history(c, key), "Void invoice"),
            "Choose an active printable invoice",
        )
        account = user.order(c, body.order) if body.order else info
        content = merch.invoice_pdf(row, account, info)
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=MerchPilot-invoice-{body.revision}.pdf"
        },
    )


@app.get("/api/warehouse/roll-label/{receipt}")
def warehouse_roll_label(receipt: int, user=current_user):
    user.allow(user.full and not user.masked)
    with db.workspace_engine().connect() as c:
        lot = Warehouse(advanced.all_rows(c)).lots.get(receipt)
    require(lot and lot.get("roll_id"), "Choose a registered fabric roll")
    return Response(
        roll_label(lot), media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={lot['roll_id']}.pdf"},
    )


@app.get("/api/advanced")
def advanced_read(user=current_user):
    with db.workspace_engine().connect() as c:
        return advanced.read(c, user)


@app.post("/api/advanced")
def advanced_write(body: advanced.Write, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        row = advanced.save(c, user, body)
        request.state.event = "Advanced / " + row["kind"]
        return row


@app.get("/api/ledger")
def ledger_read(user=current_user, end: date | None = None, start: date | None = None):
    user.allow(user.full and (not user.specialist or user.permits("Finance")))
    as_of = str(end) if end else today()
    require(
        as_of <= today() and (start is None or str(start) <= as_of),
        "Check report date range",
    )
    with db.workspace_engine().connect() as c:
        rows = advanced.all_rows(c)
        return ledger.report(
            c, rows, Warehouse(rows), as_of, str(start) if start else None
        )


@app.get("/api/factory-floor")
def factory_floor_read(order: int = 0, line: int = 0, month: date | None = None, user=current_user):
    require(order >= 0 and line >= 0, "Choose an order line")
    with db.workspace_engine().connect() as c:
        return floor.view(c, user, order, line, (str(month) if month else today())[:7])


@app.post("/api/factory-floor")
def factory_floor_write(body: floor.Write, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        saved, replay, conflict = floor_sync.submit(c, user, body)
        if not replay:
            kind, ident = ("Offline conflict", saved["conflict_id"]) if conflict else (saved["kind"], saved["id"])
            request.state.event = f"Factory floor / {kind} / #{ident}"
    return JSONResponse(saved, status_code=409) if conflict else saved


@app.get("/api/factory-floor/sync-review")
def factory_floor_conflicts(order: int, line: int = 0, user=current_user):
    require(order > 0 and line >= 0, "Choose an order line")
    with db.workspace_engine().connect() as c:
        return {"conflicts": floor_sync.list_conflicts(c, user, order, line)}


@app.post("/api/factory-floor/sync-review/{ident}")
def factory_floor_decision(ident: int, body: floor_sync.Decision, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        result = floor_sync.decide(c, user, ident, body)
        request.state.event = f"Factory floor / {body.action} / conflict #{ident}"
        return result


@app.get("/api/factory-floor/bundles/{barcode}")
def factory_floor_find_bundle(barcode: str, user=current_user):
    require(re.fullmatch(floor.BARCODE, barcode), "Enter a MerchPilot bundle barcode")
    with db.workspace_engine().connect() as c:
        official = floor_sync.resolve(c, barcode)
        bundle, job, _, _ = floor.bundle_context(c, user, int(official[4:]))
    result = {"order": job["order"], "line": job["line"]}
    if bundle["superseded_by"]:
        result["superseded_by"] = bundle["superseded_by"]
    if official != barcode:
        result["barcode"] = official
    return result


@app.get("/api/factory-floor/rolls")
def cutting_rolls(order: int, line: int = 0, user=current_user):
    with db.workspace_engine().connect() as c:
        floor.subject(c, user, order, line)
        return {"rolls": traceability.inputs(c, order, line)}


@app.get("/api/factory-floor/impact")
def fabric_impact(query: str, user=current_user):
    require(0 < len(query.strip()) <= 90, "Enter a roll ID, barcode or shade lot")
    with db.workspace_engine().connect() as c:
        return {"cartons": traceability.impact(c, user, query.strip())}


@app.get("/api/factory-floor/labels/{ident}")
def factory_floor_label(
    ident: int, stock: floor.LabelStock = "standard", preview: bool = False, user=current_user
):
    with db.workspace_engine().connect() as c:
        code, pdf = floor.label(c, user, ident, stock)
    disposition = "inline" if preview else "attachment"
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'{disposition}; filename="{code}.pdf"',
        "Cache-Control": "private, no-store",
    })


@app.post("/api/ledger")
def ledger_write(body: ledger.Write, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        posted = ledger.save(c, user, body.data)
        request.state.event = f"Ledger / {posted['kind']} / #{posted['id']}"
        return posted


@app.get("/api/finance-ops")
def finance_tools(
    user=current_user,
    base: finance_ops.Currency = "BDT",
    currency: finance_ops.Currency = "BDT",
    start: date | None = None,
    end: date | None = None,
):
    user.allow(user.full and (not user.specialist or user.permits("Finance")))
    last = str(end) if end else today()
    first = str(start) if start else last[:8] + "01"
    require(first <= last <= today(), "Check financial report dates")
    with db.workspace_engine().connect() as c:
        return finance_ops.view(c, base, first, last, currency)


@app.post("/api/finance-ops")
def finance_action(body: finance_ops.Write, request: Request, user=current_user):
    user.allow(user.full and (user == "manager" or user.permits("Finance")))
    data = body.data
    imported = (
        finance_ops.import_bank(data)
        if isinstance(data, (finance_ops.BankImport, finance_ops.BankSync))
        else None
    )
    with db.workspace_engine().begin() as c:
        result = finance_ops.save(c, user, data, imported)
    request.state.event = f"Finance / {data.kind}"
    return result


@app.get("/api/bi")
def bi_read(user=current_user):
    with db.workspace_engine().connect() as c:
        return advanced.bi(c, user)


def evidence_file(rows, title, fmt):
    require(rows, "No evidence to export")
    content = reports.export(rows, title, fmt)
    mime = {
        "csv": "text/csv",
        "pdf": "application/pdf",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    return Response(
        content,
        media_type=mime[fmt],
        headers={"Content-Disposition": f'attachment; filename="{title}.{fmt}"'},
    )


@app.get("/api/planning/{view}")
def planning(
    view: Literal["capacity", "suppliers", "delivery"],
    period: advanced.AnalyticsPeriod = "30",
    order: int | None = None,
    line: int | None = None,
    format: Literal["json", "csv", "xlsx", "pdf"] = "json",
    user=current_user,
):
    user.allow(not user.masked and (view == "delivery" or user.full))
    with db.workspace_engine().connect() as c:
        if view == "capacity":
            data = advanced.factory_capacity(c, user)
            rows = [
                {k: v for k, v in w.items() if k != "lines"} for w in data["windows"]
            ]
        elif view == "suppliers":
            data = advanced.supplier_performance(advanced.all_rows(c), period)
            rows = data["evidence"]
        else:
            orders = [user.order(c, order)] if order is not None else user.orders(c)
            if line is not None:
                require(
                    order is not None and 0 <= line < len(orders[0]["lines"]),
                    "Choose a visible order line",
                )
            rows = advanced.delivery_predictions(
                c, orders, advanced.all_rows(c), show_procurement=user.full
            )
            if line is not None:
                rows = [r for r in rows if r["line"] == line]
            data = {"predictions": rows}
    return (
        evidence_file(rows, "MerchPilot-" + view, format) if format != "json" else data
    )


@app.get("/api/bi/trends")
def bi_trends(
    period: advanced.AnalyticsPeriod = "30",
    factory: str = "",
    buyer: str = "",
    owner: str = "",
    view: Literal["production", "deliveries", "receivables"] = "production",
    format: Literal["json", "csv", "xlsx", "pdf"] = "json",
    user=current_user,
):
    user.allow(not user.masked)
    with db.workspace_engine().connect() as c:
        result = advanced.analytics(c, user, period, factory, buyer, owner)
    if format != "json":
        return evidence_file(result[view], f"MerchPilot-{view}-{result['end']}", format)
    return result


@app.post("/api/copilot")
def copilot_query(body: advanced.Query, user=current_user):
    with db.workspace_engine().connect() as c:
        result = advanced.copilot(c, user, body)
    if body.format != "json":
        return evidence_file(result["rows"], "MerchPilot-Copilot", body.format)
    return result


@app.get("/api/company")
def company_info(request: Request, user=current_user):
    if company := request.scope.get("mp_company"):
        return company | {"isolated_company": True}
    return {
        "slug": os.getenv("MERCH_COMPANY_SLUG", "default"),
        "name": os.getenv("MERCH_COMPANY_NAME", "MerchPilot"),
        "isolated_company": bool(os.getenv("MERCH_COMPANY_SLUG")),
    }


def platform_admin(request: Request):
    if db.company_slug.get() or not saas.enabled():
        raise HTTPException(403, "Open the platform workspace as Manager")
    admin(request)
    return request.state.user


def company_billing(request: Request):
    if not db.company_slug.get():
        raise HTTPException(403, "Open your company workspace")
    admin(request)
    return request.state.user


@app.get("/api/saas/admin")
def saas_admin(_=Depends(platform_admin)):
    return saas.admin_view()


@app.post("/api/saas/admin/invite")
def saas_invite(body: saas.Invite, _=Depends(platform_admin)):
    return saas.invite(body)


@app.post("/api/saas/admin/reissue/{slug}")
def saas_reissue(slug: str, _=Depends(platform_admin)):
    return saas.reissue(slug)


@app.post("/api/saas/admin/settings")
def saas_settings(body: saas.Settings, _=Depends(platform_admin)):
    saas.configure(body)
    return {"ok": True}


@app.post("/api/saas/admin/invoices/{ident}")
def saas_payment_decision(ident: int, body: saas.PaymentDecision, user=Depends(platform_admin)):
    saas.decide(ident, body, user.actor)
    return {"ok": True}


@app.post("/api/saas/activate")
def saas_activate(body: saas.Activate, request: Request):
    if db.company_slug.get() or not saas.enabled():
        raise HTTPException(404, "Company activation unavailable")
    return saas.activate(body)


@app.get("/api/saas/billing")
def saas_billing(_=Depends(company_billing)):
    return saas.customer_view(db.company_slug.get())


@app.post("/api/saas/billing/invoices")
def saas_invoice(_=Depends(company_billing)):
    return saas.issue(db.company_slug.get())


@app.get("/api/saas/billing/invoices/{ident}/pdf")
def saas_invoice_pdf(ident: int, _=Depends(company_billing)):
    number, pdf = saas.invoice_pdf(db.company_slug.get(), ident)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={number}.pdf"},
    )


@app.post("/api/saas/billing/invoices/{ident}")
def saas_submit(ident: int, body: saas.Payment, user=Depends(company_billing)):
    saas.submit(db.company_slug.get(), ident, body, user.actor)
    return {"ok": True}


@app.get("/api/portal/admin")
def portal_admin(request: Request, user=current_user):
    admin(request)
    with db.workspace_engine().connect() as c:
        return portal.account_list(c)


@app.post("/api/portal/admin")
def portal_account(body: portal.Account, request: Request, user=current_user):
    admin(request)
    with vault.mutex, db.workspace_engine().begin() as c:
        result = portal.save_account(c, body)
    request.state.event = "Portal account " + body.login
    return result


@app.post("/api/portal/login")
def portal_login(body: portal.Login, request: Request):
    request.state.actor = "Portal " + body.login
    info = portal.authenticate(request, body)
    request.session.clear()
    request.session["portal"] = {"login": info["login"], "version": info["version"]}
    return {"account": info}


@app.post("/api/portal/logout")
def portal_logout(request: Request):
    request.session.clear()
    return {"ok": True}


def external_user(request: Request):
    info = portal.signed_in(request)
    if not info:
        raise HTTPException(401, "Sign in to the partner portal")
    return info


portal_user = Depends(external_user)


@app.get("/api/portal/data")
def portal_data(info=portal_user):
    with db.workspace_engine().connect() as c:
        return portal.data(c, info)


@app.post("/api/portal/submit")
def portal_submit(body: portal.Submission, info=portal_user):
    with db.workspace_engine().begin() as c:
        return {"id": portal.submit(c, info, body)}


@app.get("/api/portal/review")
def portal_queue(user=current_user):
    user.allow(not user.masked)
    with db.workspace_engine().connect() as c:
        return portal.queue(c, user)


@app.post("/api/portal/review")
def portal_review(body: portal.Review, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        result = portal.review(c, user, body)
    request.state.event = f"Portal {body.decision} #{body.id}"
    return result


@app.post("/api/carrier/read")
def carrier_read(body: carrier.Request, user=current_user):
    with db.workspace_engine().connect() as c:
        return carrier.read(c, user, body)


@app.post("/api/carrier/sync")
def carrier_sync(body: carrier.Request, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        result = carrier.sync(c, user, body)
    request.state.event = f"Carrier sync PO {body.order} line {body.line + 1}"
    return result


@app.get("/api/work")
def work(user=current_user):
    with db.workspace_engine().connect() as c:
        orders = user.orders(c)
        masters = [] if user.masked else db.partner_rows(c)
        if user.full:
            mail.review_mail(c, orders)
        alerts, pipeline, milestones = workspace(c, user, orders, masters)
        result = {
            "calendar": [*ops.calendar(orders), *milestones],
            "revision": alerts["revision"],
        }
        if not user.masked:
            tasks, letters = digest.followups(c, user, orders, pipeline, milestones)
            result.update(
                inquiries=pipeline,
                quality=ops.quality(orders, masters),
                tasks=tasks,
                letters=letters,
                reports=digest.listing(c, user, "reports"),
                smtp=digest.configured(),
                schedule=vault.read("schedule", digest.default_schedule)
                if user == "manager"
                else None,
                cloud=user.full and gateway.config()["documents"],
            )
        return result


@app.post("/api/inquiries")
def intake(body: ops.Inquiry, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        i = ops.save_inquiry(c, user, body)
        request.state.event = f"Inquiry {i} • {body.stage}"
        return {"id": i}


@app.post("/api/inquiries/{i}/convert")
def conversion(i: int, body: ops.Conversion, user=current_user):
    with db.workspace_engine().begin() as c:
        return {"id": ops.convert(c, user, i, body)}


@app.get("/api/ta-templates")
def ta_templates(user=current_user):
    with db.workspace_engine().connect() as c:
        return {"templates": ops.template_list(c, user), "defaults": ops.STEPS}


@app.post("/api/ta-templates")
def save_ta_template(body: ops.Template, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        template = ops.save_template(c, user, body)
    request.state.event = f"Saved buyer T&A template {template}"
    return {"id": template}


@app.post("/api/ta-templates/apply")
def apply_ta_template(body: ops.TemplateApply, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        ops.apply_template(c, user, body)
    request.state.event = f"Applied buyer T&A template / PO {body.oid} / line {body.line + 1}"
    return {"ok": True}


@app.post("/api/plan")
def save_plan(body: ops.Plan, request: Request, user=current_user):
    with db.workspace_engine().begin() as c:
        ops.plan(c, user, body)
    request.state.event = f"T&A • order {body.oid} • line {body.line + 1}"
    return {"ok": True}


@app.post("/api/assistant")
def analyze(body: ops.Message, user=current_user):
    return ops.assist(user, body)


@app.post("/api/draft")
def draft(body: digest.Draft, user=current_user):
    with db.workspace_engine().connect() as c:
        return digest.draft(c, user, body)


@app.post("/api/letters")
def letter(body: digest.Letter, user=current_user):
    with db.workspace_engine().begin() as c:
        digest.queue(c, user, body)
    return {"ok": True}


@app.post("/api/outbox/{rid}")
def decide(rid: int, body: digest.Decision, request: Request, user=current_user):
    if body.action == "send":
        admin(request)
    if body.action.startswith("confirm "):
        admin(request)
    request.state.event = f"Outbox {rid} • {body.action}"
    return digest.decide(user, rid, body)


@app.get("/api/schedule")
def schedule_state(user=current_user):
    user.allow(user == "manager")
    return digest.schedule_state()


@app.post("/api/schedule")
def schedule(body: digest.Schedule, user=current_user):
    user.allow(user == "manager")
    if body.recipient:
        digest.address(body.recipient)
    vault.save("schedule", body.model_dump())
    return {"ok": True}


@app.get("/api/briefing")
def daily_briefing(format: Literal["json", "xlsx"] = "json", user=current_user):
    user.allow(not user.masked)
    with db.workspace_engine().connect() as c:
        orders = user.orders(c)
        if user.full:
            mail.review_mail(c, orders)
        register = advanced.all_rows(c)
        milestones = advanced.milestone_calendar(orders, register)
        tasks, letters = digest.followups(
            c, user, orders, ops.pipeline(c, user), milestones
        )
        forecasts = advanced.delivery_predictions(
            c, orders, register, show_procurement=user.full
        )
        result = digest.briefing(orders, tasks, letters, forecasts)
    if format == "xlsx":
        return office.download(
            {
                "Daily priorities": reports.actions(orders, result["priorities"])[0],
                "Shipment watch": result["shipments"],
                "Email to review": result["email"],
            },
            f"MerchPilot-briefing-{result['date']}",
        )
    return result


@app.post("/api/brief/{days}")
def brief(days: int, user=current_user):
    user.allow(user.full)
    require(days in (1, 7), "Choose daily or weekly")
    digest.generate(days, user)
    return {"ok": True}


@app.get("/api/brief/{rid}/download")
def brief_download(rid: int, user=current_user):
    with db.workspace_engine().connect() as c:
        return office.download(
            digest.book(c, user, rid), f"MerchPilot-monitoring-{rid}"
        )


@app.get("/api/excel/template")
def template(user=current_user):
    user.allow(not user.masked)
    return office.template()


@app.post("/api/excel/{action}")
def excel(
    action: Literal["preview", "exceptions", "import"],
    request: Request,
    file: UploadFile,
    user=current_user,
    preview: str | None = Form(None),
    strict: bool = Form(False),
):
    raw = file.file.read(3000001)
    filename = (
        (file.filename or "Workbook.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:160]
    )
    with db.workspace_engine().begin() as c:
        result = office.inspect(
            c, user, raw, action == "import", preview, strict, filename
        )
    if action == "exceptions":
        return office.download(
            {
                "Exceptions": [
                    r for r in result["rows"] if r["Status"] in ("Exception", "Blocked")
                ]
            },
            "MerchPilot-exceptions",
        )
    if action == "import":
        request.state.event = (
            f"Excel batch #{result['batch']} • {result['orders']} new orders"
        )
    return result


app.add_middleware(
    saas.CompanyScope,
    secret_key=os.getenv("SESSION_SECRET") or secrets.token_hex(32),
    session_cookie=os.getenv("ERP_SESSION_COOKIE", "session"),
    same_site="lax",
    max_age=28800,
    https_only=os.getenv("HTTPS_ONLY") == "1",
)

if os.path.isdir("dist"):
    app.mount("/", StaticFiles(directory="dist", html=True))

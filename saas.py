"""Platform onboarding and subscription records. ERP tables live in company schemas."""

import hmac
import os
import re
import secrets
from datetime import date, timedelta
from urllib.parse import parse_qs

from anyio import to_thread
from pydantic import Field, SecretStr
from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    select,
)
from sqlalchemy.schema import CreateSchema
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import JSONResponse

import demo
import store as db
import vault
from domain import Model, Short, now, require, today

SLUG = r"[a-z][a-z0-9-]{1,39}"
TERM_DAYS = 30
TRIAL_DAYS = 14
meta = MetaData()
companies = Table(
    "saas_companies",
    meta,
    Column("slug", String(40), primary_key=True),
    Column("name", String, nullable=False),
    Column("email", String, nullable=False),
    Column("created", String, nullable=False),
    Column("invite_hash", String),
    Column("invite_until", String, nullable=False),
    Column("active_until", String),
    Column("plan", String, nullable=False),
)
invoices = Table(
    "saas_invoices",
    meta,
    Column("id", Integer, primary_key=True),
    Column("company", ForeignKey("saas_companies.slug"), nullable=False, index=True),
    Column("amount", Integer, nullable=False),
    Column("reference", String, unique=True),
    Column("status", String, nullable=False),
    Column("info", JSON, nullable=False),
)
settings = Table(
    "saas_settings",
    meta,
    Column("name", String, primary_key=True),
    Column("value", JSON, nullable=False),
)


class Invite(Model):
    slug: str = Field(pattern=f"^{SLUG}$")
    name: Short
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")


class Activate(Model):
    slug: str = Field(pattern=f"^{SLUG}$")
    token: SecretStr = Field(min_length=32, max_length=80)
    password: SecretStr = Field(min_length=12, max_length=160)


class Settings(Model):
    # Whole BDT. Blank initial settings disable invoice creation.
    price: int = Field(gt=0, le=1000000)
    payee: Short
    instructions: str = Field(min_length=3, max_length=600)


class Payment(Model):
    reference: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{3,79}$")


class PaymentDecision(Model):
    decision: str = Field(pattern=r"^(confirm|reject|void)$")
    note: Short


def enabled():
    return not os.getenv("MERCH_COMPANY_SLUG") and (
        db.engine.dialect.name == "postgresql" or bool(os.getenv("MERCH_COMPANY_DIR"))
    )


def init():
    if not enabled():
        return
    with db.engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            from sqlalchemy import text

            conn.execute(text("SELECT pg_advisory_xact_lock(413506712)"))
        meta.create_all(conn)
        if not conn.scalar(select(settings.c.name).where(settings.c.name == "billing")):
            conn.execute(settings.insert().values(name="billing", value={}))
        for slug in conn.scalars(
            select(companies.c.slug).where(companies.c.active_until.is_not(None))
        ).all():
            if conn.dialect.name == "postgresql":
                db.meta.create_all(
                    conn.execution_options(
                        schema_translate_map={None: db.company_schema(slug)}
                    )
                )
            else:
                db.meta.create_all(db.company_engine(db.engine, slug))


def company(conn, slug, *, lock=False):
    if lock:
        # SQLite has no SELECT FOR UPDATE. The same statement serializes writers on both engines.
        conn.execute(
            companies.update()
            .where(companies.c.slug == slug)
            .values(plan=companies.c.plan)
        )
    return (
        conn.execute(select(companies).where(companies.c.slug == slug))
        .mappings()
        .first()
    )


def public_info(row):
    end = row["active_until"]
    return {
        "slug": row["slug"],
        "name": row["name"],
        "plan": row["plan"],
        "active_until": end,
        "status": (
            "Invite pending"
            if end is None
            else "Expired"
            if end <= today()
            else "Trial"
            if row["plan"] == "Trial"
            else "Active"
        ),
    }


def open_companies():
    if not enabled():
        return []
    with db.engine.connect() as conn:
        return list(
            conn.scalars(
                select(companies.c.slug)
                .where(companies.c.active_until > today())
                .order_by(companies.c.slug)
            )
        )


def invite(body):
    token = secrets.token_urlsafe(32)
    with db.engine.begin() as conn:
        conn.execute(
            companies.insert().values(
                **body.model_dump(),
                created=now(),
                invite_hash=vault.fingerprint(token),
                invite_until=(
                    date.fromisoformat(today()) + timedelta(days=3)
                ).isoformat(),
                plan="Trial",
            )
        )
    return invite_link(body.slug, token)


def invite_link(slug, token):
    return {"slug": slug, "link": f"/?company={slug}&activate=1#invite={token}"}


def reissue(slug):
    token = secrets.token_urlsafe(32)
    with db.engine.begin() as conn:
        found = company(conn, slug, lock=True)
        require(
            found and found["active_until"] is None,
            "Only pending invites can be replaced",
        )
        conn.execute(
            companies.update()
            .where(companies.c.slug == slug)
            .values(
                invite_hash=vault.fingerprint(token),
                invite_until=(
                    date.fromisoformat(today()) + timedelta(days=3)
                ).isoformat(),
            )
        )
    return invite_link(slug, token)


def activate(body):
    password = body.password.get_secret_value()
    token = body.token.get_secret_value()
    require(password.strip() == password, "Use a password without surrounding spaces")
    with db.engine.begin() as conn:
        row = company(conn, body.slug, lock=True)
        require(
            row
            and row["invite_hash"]
            and row["invite_until"] > today()
            and secrets.compare_digest(row["invite_hash"], vault.fingerprint(token)),
            "This company invite is invalid, expired or used",
        )
        info = {
            "epoch": secrets.token_hex(16),
            "manager": vault.password_record(password),
        }
        values = {"name": "access", "value": info}
        if conn.dialect.name == "postgresql":
            schema = db.company_schema(body.slug)
            conn.execute(CreateSchema(schema))
            tenant = conn.execution_options(schema_translate_map={None: schema})
            db.meta.create_all(tenant)
            tenant.execute(vault.config.insert().values(**values))
            # Engine-wide runtime translation is still isolated from registry access.
            conn.execution_options(schema_translate_map={None: None})
        else:
            with db.company_engine(db.engine, body.slug).begin() as tenant:
                db.meta.create_all(tenant)
                tenant.execute(vault.config.insert().values(**values))
        conn.execute(
            companies.update()
            .where(companies.c.slug == body.slug)
            .values(
                invite_hash=None,
                active_until=(
                    date.fromisoformat(today()) + timedelta(days=TRIAL_DAYS)
                ).isoformat(),
            )
        )
    return {"url": f"/?company={body.slug}&login=1"}


def billing_settings(conn):
    return (
        conn.scalar(select(settings.c.value).where(settings.c.name == "billing")) or {}
    )


def configure(body):
    require(body.instructions.strip(), "Enter bank transfer instructions")
    with db.engine.begin() as conn:
        conn.execute(
            settings.update()
            .where(settings.c.name == "billing")
            .values(value=body.model_dump())
        )


def listing(conn, slug=None):
    q = select(invoices).order_by(invoices.c.id.desc())
    if slug:
        q = q.where(invoices.c.company == slug)
    return [
        {**dict(row), "number": f"MP-{row['id']:06d}", "currency": "BDT"}
        for row in conn.execute(q).mappings()
    ]


def admin_view():
    with db.engine.connect() as conn:
        return {
            "companies": [
                public_info(row) | {"email": row["email"], "created": row["created"]}
                for row in conn.execute(
                    select(companies).order_by(companies.c.created.desc())
                ).mappings()
            ],
            "billing": billing_settings(conn),
            "invoices": listing(conn),
        }


def customer_view(slug):
    with db.engine.connect() as conn:
        row = company(conn, slug)
        return {
            "company": public_info(row),
            "plans": [
                {"name": "Trial", "days": TRIAL_DAYS, "price": 0},
                {
                    "name": "Standard",
                    "days": TERM_DAYS,
                    "price": billing_settings(conn).get("price"),
                },
            ],
            "invoices": listing(conn, slug),
        }


def issue(slug):
    with db.engine.begin() as conn:
        row = company(conn, slug, lock=True)
        require(
            row and row["active_until"],
            "Activate the company before requesting an invoice",
        )
        current = conn.scalar(
            select(invoices.c.id).where(
                invoices.c.company == slug,
                invoices.c.status.in_(("Open", "Submitted")),
            )
        )
        if current is not None:
            return {"id": current}
        cfg = billing_settings(conn)
        require(cfg, "Contact MerchPilot to set up Standard billing")
        new = conn.scalar(
            invoices.insert()
            .values(
                company=slug,
                amount=cfg["price"],
                status="Open",
                info={
                    "name": row["name"],
                    "email": row["email"],
                    "payee": cfg["payee"],
                    "instructions": cfg["instructions"],
                    "issued": today(),
                    "due": (
                        date.fromisoformat(today()) + timedelta(days=7)
                    ).isoformat(),
                    "history": [],
                },
            )
            .returning(invoices.c.id)
        )
    return {"id": new}


def invoice_pdf(slug, ident):
    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    with db.engine.connect() as conn:
        invoice = (
            conn.execute(
                select(invoices).where(
                    invoices.c.company == slug,
                    invoices.c.id == ident,
                )
            )
            .mappings()
            .first()
        )
    if not invoice:
        raise LookupError("Invoice not found")
    data = invoice["info"]
    number = f"MP-{ident:06d}"
    styles = getSampleStyleSheet()
    lines = [
        ("Billed to", data["name"] + " / " + data["email"]),
        ("Plan", f"MerchPilot Standard / {TERM_DAYS} days"),
        ("Amount", f"BDT {invoice['amount']:,}.00"),
        ("Issued", data["issued"]),
        ("Due", data["due"]),
        ("Status", invoice["status"]),
        ("Payee", data["payee"]),
    ]
    if invoice["reference"]:
        lines.append(("Bank reference", invoice["reference"]))
    if invoice["status"] == "Open":
        lines.append(("Transfer instructions", data["instructions"]))
    if "period_start" in data:
        lines.append(("Coverage", data["period_start"] + " to " + data["period_end"]))
    output = BytesIO()
    elements = [
        Paragraph("MerchPilot subscription invoice " + number, styles["Title"]),
        Spacer(1, 20),
    ]
    elements.extend(
        Paragraph(
            f"<b>{title}</b> {escape(value).replace(chr(10), '<br/>')}",
            styles["BodyText"],
        )
        for title, value in lines
    )
    SimpleDocTemplate(output, title=number).build(elements)
    return number, output.getvalue()


def submit(slug, ident, body, actor):
    with db.engine.begin() as conn:
        company(conn, slug, lock=True)
        row = (
            conn.execute(
                select(invoices).where(
                    invoices.c.id == ident,
                    invoices.c.company == slug,
                )
            )
            .mappings()
            .first()
        )
        require(row, "Invoice not found")
        ref = body.reference.upper()
        if row["status"] == "Submitted" and row["reference"] == ref:
            return
        require(row["status"] == "Open", "Select an open invoice")
        record(conn, row, "Submitted", actor, reference=ref)


def record(conn, row, status, actor, *, reference, note="", info=None):
    source = row["info"] if info is None else info
    history = [
        *source["history"],
        {
            "status": status,
            "reference": row["reference"] if reference is None else reference,
            "at": now(),
            "actor": actor,
            "note": note,
        },
    ]
    conn.execute(
        invoices.update()
        .where(invoices.c.id == row["id"])
        .values(
            reference=reference,
            status=status,
            info=source | {"history": history},
        )
    )


def decide(ident, body, actor):
    with db.engine.begin() as conn:
        slug = conn.scalar(select(invoices.c.company).where(invoices.c.id == ident))
        require(slug, "Invoice not found")
        owner = company(conn, slug, lock=True)
        row = (
            conn.execute(select(invoices).where(invoices.c.id == ident))
            .mappings()
            .one()
        )
        if body.decision == "confirm":
            if row["status"] == "Paid":
                return
            require(row["status"] == "Submitted", "Verify a submitted transfer first")
            start = max(
                date.fromisoformat(owner["active_until"]), date.fromisoformat(today())
            )
            end = (start + timedelta(days=TERM_DAYS)).isoformat()
            conn.execute(
                companies.update()
                .where(companies.c.slug == slug)
                .values(
                    plan="Standard",
                    active_until=end,
                )
            )
            record(
                conn,
                row,
                "Paid",
                actor,
                reference=row["reference"],
                note=body.note,
                info=row["info"]
                | {"period_start": start.isoformat(), "period_end": end},
            )
        elif body.decision == "reject":
            require(row["status"] == "Submitted", "Select a submitted payment")
            record(conn, row, "Open", actor, reference=None, note=body.note)
        else:
            require(
                row["status"] == "Open", "Only an unpaid open invoice can be voided"
            )
            record(conn, row, "Void", actor, reference=None, note=body.note)


def lookup(slug):
    if not enabled():
        return None
    with db.engine.connect() as conn:
        row = company(conn, slug)
        return public_info(row) if row and row["active_until"] else None


class CompanyScope:
    """Route each tenant API request to a validated schema and its own cookie."""

    def __init__(self, app, **options):
        self.app = app
        self.options = options
        self.default = SessionMiddleware(app, **options)

    def session(self, slug, app=None, **overrides):
        options = self.options | {
            "session_cookie": self.options["session_cookie"] + "-" + slug,
            "secret_key": hmac.digest(
                self.options["secret_key"].encode(),
                ("merchpilot/session/" + slug).encode(),
                "sha256",
            ).hex(),
        }
        return SessionMiddleware(app or self.app, **(options | overrides))

    async def demo_app(self, scope, receive, send):
        await demo.route(self.app, scope, receive, send)

    async def public_demo(self, scope, receive, send):
        path = "/api/" + scope["path"].removeprefix("/api/demo/")
        if db.demo_engine is None:
            return await JSONResponse({"detail": "Public demo unavailable"}, 404)(scope, receive, send)
        async def auth_cookie(message):
            # A late response from the previous session must not undo logout.
            if message["type"] == "http.response.start" and path not in ("/api/login", "/api/logout"):
                message = message | {"headers": [
                    (key, value) for key, value in message.get("headers", ())
                    if key.lower() != b"set-cookie"
                ]}
            await send(message)

        token = db.company_slug.set(db.PUBLIC_DEMO)
        try:
            scoped = scope | {"path": path, "mp_demo": True}
            await self.session(db.PUBLIC_DEMO, self.demo_app, max_age=None)(
                scoped, receive, auth_cookie
            )
        finally:
            db.company_slug.reset(token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.default(scope, receive, send)
        path = scope["path"]
        if path.startswith("/api/lab/"):
            return await self.app(scope, receive, send)
        if path.startswith("/api/demo/lab/"):
            return await JSONResponse({"detail": "Use /api/lab/ for training."}, 404)(scope, receive, send)
        if path.startswith("/api/demo/"):
            return await self.public_demo(scope, receive, send)
        match = re.fullmatch(rf"/api/company/({SLUG})/(.+)", path)
        if match:
            slug, route = match.groups()
            if route.startswith("lab/"):
                return await JSONResponse({"detail": "Use /api/lab/ for training."}, 404)(scope, receive, send)
            path = "/api/" + route
        elif path == "/api/google/callback":
            state = parse_qs(scope["query_string"].decode("ascii", "replace")).get(
                "state", [""]
            )[0]
            slug = state.split(".", 1)[0] if "." in state else ""
        else:
            return await self.default(scope, receive, send)
        if not slug and not match:
            return await self.default(scope, receive, send)
        data = (
            await to_thread.run_sync(lookup, slug) if re.fullmatch(SLUG, slug) else None
        )
        if not data:
            return await JSONResponse(
                {"detail": "Workspace unavailable. Check the company link."}, 404
            )(scope, receive, send)
        if (
            data["status"] == "Expired"
            and path
            not in (
                "/api/session",
                "/api/login",
                "/api/logout",
            )
            and not path.startswith("/api/saas/billing")
        ):
            return await JSONResponse(
                {"detail": "Subscription expired. Open Company Workspace to renew."},
                402,
            )(scope, receive, send)
        scope = scope | {"path": path, "mp_company": data}
        token = db.company_slug.set(slug)
        try:
            await self.session(slug)(scope, receive, send)
        finally:
            db.company_slug.reset(token)

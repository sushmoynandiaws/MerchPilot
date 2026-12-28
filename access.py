"""Workspace identities, buyer boundaries and activity records."""

import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Literal

import pyotp
from fastapi import HTTPException
from pydantic import Field, SecretStr
from sqlalchemy import JSON, Column, Integer, String, Table, case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import store as db
import vault
from domain import ROLES, Model, Short, now, require, role_names

employees = Table(
    "employees",
    db.meta,
    Column("login", String, primary_key=True),
    Column("info", JSON),
    Column("credential", JSON),
)
sessions = Table(
    "workspace_sessions",
    db.meta,
    Column("key", String, primary_key=True),
    Column("login", String, index=True, nullable=False),
    Column("created", String, nullable=False),
    Column("expires", Integer, index=True, nullable=False),
)
journal = Table(
    "activity",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("at", String),
    Column("actor", String),
    Column("event", String),
    Column("status", Integer),
)
roles = {
    "Reporting": "assistant",
    "Merchandising": "reviewer",
    "Production": "assistant",
    "QA": "assistant",
    "Commercial": "assistant",
    "Finance": "assistant",
}
login_limits = Table(
    "login_limits",
    db.meta,
    Column("key", String, primary_key=True),
    Column("expires", Integer, index=True, nullable=False),
    Column("attempts", Integer, nullable=False),
)


def reserve_login(request, login, realm):
    host = request.client.host if request.client else "local"
    key = vault.fingerprint(f"{realm}|{host}|{login}")
    with vault.mutex, db.workspace_engine().begin() as c:
        stamp = int(time.time())
        expired = login_limits.c.expires <= stamp
        insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
        stmt = insert(login_limits).values(key=key, expires=stamp + 300, attempts=1)
        granted = c.execute(
            stmt.on_conflict_do_update(
                index_elements=[login_limits.c.key],
                set_={
                    "attempts": case((expired, 1), else_=login_limits.c.attempts + 1),
                    "expires": case(
                        (expired, stamp + 300), else_=login_limits.c.expires
                    ),
                },
                where=expired | (login_limits.c.attempts < 8),
            ).returning(login_limits.c.key)
        ).scalar_one_or_none()
        if secrets.randbelow(100) == 0:
            c.execute(login_limits.delete().where(expired))
    if granted is None:
        raise HTTPException(429, "Too many attempts. Retry in five minutes.")
    return key


def clear_login(key):
    with vault.mutex, db.workspace_engine().begin() as c:
        c.execute(login_limits.delete().where(login_limits.c.key == key))


def login_review():
    start = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
    with db.workspace_engine().connect() as c:
        rows = (
            c.execute(
                select(
                    journal.c.actor,
                    func.count().filter(journal.c.status == 403).label("failed"),
                    func.count().filter(journal.c.status == 429).label("limited"),
                    func.max(journal.c.at).label("last"),
                )
                .where(
                    journal.c.at >= start,
                    journal.c.event.in_(("/api/login", "/api/portal/login")),
                    journal.c.status.in_((403, 429)),
                )
                .group_by(journal.c.actor)
                .order_by(func.max(journal.c.at).desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
    return [dict(r, needs_review=r["failed"] >= 5 or r["limited"] > 0) for r in rows]


def start_session(user, previous=None):
    token = secrets.token_urlsafe(32)
    stamp = int(time.time())
    with db.workspace_engine().begin() as c:
        c.execute(sessions.delete().where(sessions.c.expires <= stamp))
        if previous:
            c.execute(
                sessions.delete().where(sessions.c.key == vault.fingerprint(previous))
            )
        c.execute(
            sessions.insert().values(
                key=vault.fingerprint(token),
                login=user.login,
                created=now(),
                expires=stamp + 28800,
            )
        )
    return token


def session_valid(login, token):
    if not token:
        return False
    with db.workspace_engine().connect() as c:
        return bool(
            c.scalar(
                select(sessions.c.key).where(
                    sessions.c.key == vault.fingerprint(token),
                    sessions.c.login == login,
                    sessions.c.expires > int(time.time()),
                )
            )
        )


def active_sessions(user, token):
    with db.workspace_engine().connect() as c:
        rows = c.execute(
            select(sessions)
            .where(
                sessions.c.login == user.login, sessions.c.expires > int(time.time())
            )
            .order_by(sessions.c.created.desc())
        )
        return [
            dict(r._mapping, current=r.key == vault.fingerprint(token)) for r in rows
        ]


def revoke_session(user, key):
    with db.workspace_engine().begin() as c:
        return c.execute(
            sessions.delete().where(
                sessions.c.key == key, sessions.c.login == user.login
            )
        ).rowcount


def audit(actor, event, status=200):
    with db.workspace_engine().begin() as c:
        c.execute(
            journal.insert().values(
                at=now(), actor=actor, event=event[:300], status=status
            )
        )


def history(q, offset):
    with db.workspace_engine().connect() as c:
        stmt = select(journal)
        if q:
            stmt = stmt.where(
                journal.c.event.icontains(q, autoescape=True)
                | journal.c.actor.icontains(q, autoescape=True)
            )
        return (
            c.execute(
                stmt.order_by(journal.c.id.desc()).limit(100).offset(max(offset, 0))
            )
            .mappings()
            .all()
        )


class User(str):
    def __new__(cls, role, info=None):
        u = super().__new__(cls, role)
        info = info or {}
        u.login = info.get("login", role)
        u.name = info.get("name", role_names()[role])
        u.actor = f"{u.name} ({u.login})" if info else u.name
        u.buyers = info.get("buyers", [])
        u.department = info.get(
            "department", "Management" if role == "manager" else "Workspace"
        )
        u.masked = u.department == "Production"
        u.full = not u.buyers and not u.masked
        return u

    def can_see(self, buyer):
        return not self.buyers or buyer in self.buyers

    def allow(self, condition):
        if not condition:
            raise PermissionError("Access restricted by role or buyer assignment")

    @property
    def specialist(self):
        return self.department in ("QA", "Commercial", "Finance")

    def permits(self, department):
        return self.department == department or (
            self.department == "Workspace" and self == "reviewer"
        )

    def edit(self):
        self.allow(self != "manager" and not self.masked and not self.specialist)

    def order(self, c, oid):
        row = db.read(c, oid)
        self.allow(self.can_see(row.body["buyer"]))
        return db.record(row)

    def orders(self, c, query=None, details=True):
        items = []
        query = select(db.orders) if query is None else query
        for r in c.execute(query.order_by(db.orders.c.id)):
            if not self.can_see(r.body["buyer"]):
                continue
            o = (
                db.record(r)
                if details or self.masked
                else dict(r.body, id=r.id, code=f"GC-{r.id:03d}")
            )
            if self.masked:
                for line in o["lines"]:
                    for key in ("buyer", "supplier", "confirmed", "proposed", "poBuyer"):
                        if key not in line:
                            continue
                        line[key] = {
                            k: v
                            for k, v in line[key].items()
                            if k
                            in ("qty", "color", "delivery", "before", "sizes", "gsm")
                        }
                    line.update(
                        docs=[],
                        follow={},
                        tasks=[],
                        issues=[],
                        eligible=[],
                        links={},
                        total=None,
                    )
                    for field in ("question", "issueSince", "qc_action"):
                        line.pop(field, None)
                    if "plan" in line:
                        line["plan"]["note"] = ""
            items.append(o)
        return items


class Employee(Model):
    login: str = Field(pattern=r"^[a-z][a-z0-9._-]{2,39}$")
    name: Short
    department: Literal["Reporting", "Merchandising", "Production", "QA", "Commercial", "Finance"]
    buyers: list[Short] = Field(max_length=300)
    active: bool = True
    password: SecretStr | None = None
    version: int = 0


def staff():
    with db.workspace_engine().connect() as c:
        return list(c.scalars(select(employees.c.info).order_by(employees.c.login)))


def save_employee(body):
    require(body.login not in ROLES, "Choose an individual login")
    with vault.mutex, db.workspace_engine().begin() as c:
        row = c.execute(
            select(employees).where(employees.c.login == body.login)
        ).first()
        if (row.info["version"] if row else 0) != body.version:
            raise RuntimeError("Account changed. Refresh and retry.")
        if body.buyers:
            names = set(
                c.scalars(
                    select(db.partners.c.name).where(db.partners.c.kind == "Buyer")
                )
            )
            require(set(body.buyers) <= names, "Choose registered buyers")
        info = body.model_dump(exclude={"password"})
        info["version"] += 1
        if body.password:
            pw = body.password.get_secret_value()
            require(
                pw == pw.strip() and 12 <= len(pw) <= 160,
                "Use 12–160 characters without surrounding spaces",
            )
            cred = vault.password_record(pw)
        else:
            require(row, "A new employee needs a password")
            cred = row.credential
        if row:
            c.execute(
                employees.update()
                .where(employees.c.login == body.login)
                .values(info=info, credential=cred)
            )
        else:
            c.execute(
                employees.insert().values(login=body.login, info=info, credential=cred)
            )


def shared_staff_logins(conn):
    return not db.company_slug.get() and conn.scalar(
        select(employees.c.login).limit(1)
    ) is None


def sign_in_roles():
    with db.workspace_engine().connect() as conn:
        return list(ROLES) if shared_staff_logins(conn) else ["manager"]


def profile(login):
    with db.workspace_engine().connect() as c:
        if login in ROLES:
            if login != "manager" and not shared_staff_logins(c):
                return None
            info = {"name": "Company Manager"} if db.company_slug.get() else None
            return User(login, info), 0, None
        r = c.execute(select(employees).where(employees.c.login == login)).first()
        if r and r.info["active"]:
            return (
                User(roles[r.info["department"]], r.info),
                r.info["version"],
                r.credential,
            )


def otp_info(login):
    return vault.read("otp." + login, {})


def authenticate(request, login, password, code, access, passwords):
    demo = not access and not passwords
    key = None if demo else reserve_login(request, login, "workspace")
    found = profile(login)
    if found:
        u, version, cred = found
        if cred:
            valid = vault.check({login: cred}, login, password)
        elif access:
            valid = vault.check(access, login, password)
        else:
            valid = demo or secrets.compare_digest(
                passwords[login].encode(), password.encode()
            )
        if valid:
            otp_key = "otp." + login
            otp = otp_info(login)
            if not demo and (otp.get("active") or otp.get("epoch")):
                with vault.locked_setting(otp_key) as (conn, otp):
                    if otp.get("active"):
                        counter = int(time.time()) // 30
                        if (
                            not verify(otp["active"], code)
                            or otp.get("last", 0) >= counter
                        ):
                            raise HTTPException(403, "Enter a fresh authenticator code")
                        otp["last"] = counter
                        conn.execute(
                            vault.config.update()
                            .where(vault.config.c.name == otp_key)
                            .values(value=otp)
                        )
            if key:
                clear_login(key)
            return u, version, otp.get("epoch", 0)
    raise HTTPException(403, "Invalid credentials or inactive account")


def verify(token, code):
    return bool(
        re.fullmatch(r"[0-9]{6}", code) and pyotp.TOTP(vault.unlock(token)).verify(code)
    )


class TwoFactor(Model):
    action: Literal["begin", "confirm", "disable", "reset"]
    code: str = ""
    employee: str = ""


def two_factor(u, body):
    who = u.login
    if body.action == "reset":
        u.allow(
            u == "manager"
            and body.employee not in ROLES
            and any(e["login"] == body.employee for e in staff())
        )
        who = body.employee
    key = "otp." + who
    with vault.locked_setting(key) as (conn, otp):
        updated = {"epoch": secrets.token_hex(10)}
        if body.action == "begin":
            require(not otp.get("active"), "Two-factor authentication already enabled")
            secret = pyotp.random_base32()
            otp.update(pending=vault.seal(secret), expires=time.time() + 600)
            conn.execute(
                vault.config.update()
                .where(vault.config.c.name == key)
                .values(value=otp)
            )
            return {"secret": secret}
        if body.action == "confirm":
            require(
                otp.get("expires", 0) > time.time()
                and verify(otp["pending"], body.code),
                "Invalid code or expired setup",
            )
            updated["active"] = otp["pending"]
        if body.action == "disable":
            require(
                otp.get("active") and verify(otp["active"], body.code),
                "Supply the current authenticator code",
            )
        conn.execute(
            vault.config.update()
            .where(vault.config.c.name == key)
            .values(value=updated)
        )
        return {"ok": True}

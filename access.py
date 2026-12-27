"""Workspace identities, buyer boundaries and activity records."""

import re
import secrets
import time
from typing import Literal

import pyotp
from fastapi import HTTPException
from pydantic import Field, SecretStr
from sqlalchemy import JSON, Column, Integer, String, Table, select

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
}
attempts = {}


def start_session(user, previous=None):
    token = secrets.token_urlsafe(32)
    stamp = int(time.time())
    with db.engine.begin() as c:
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
    with db.engine.connect() as c:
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
    with db.engine.connect() as c:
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
    with db.engine.begin() as c:
        return c.execute(
            sessions.delete().where(
                sessions.c.key == key, sessions.c.login == user.login
            )
        ).rowcount


def audit(actor, event, status=200):
    with db.engine.begin() as c:
        c.execute(
            journal.insert().values(
                at=now(), actor=actor, event=event[:300], status=status
            )
        )


def history(q, offset):
    with db.engine.connect() as c:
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

    def edit(self):
        self.allow(self != "manager" and not self.masked)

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
                    for key in ("buyer", "supplier", "confirmed", "proposed"):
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
    department: Literal["Reporting", "Merchandising", "Production"]
    buyers: list[Short] = Field(max_length=300)
    active: bool = True
    password: SecretStr | None = None
    version: int = 0


def staff():
    with db.engine.connect() as c:
        return list(c.scalars(select(employees.c.info).order_by(employees.c.login)))


def save_employee(body):
    require(body.login not in ROLES, "Choose an individual login")
    with vault.mutex, db.engine.begin() as c:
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
            salt = secrets.token_hex(16)
            cred = {"salt": salt, "hash": vault.digest(pw, salt)}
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


def profile(login):
    with db.engine.connect() as c:
        if login in ROLES:
            if login != "manager" and c.scalar(select(employees.c.login).limit(1)):
                return None
            return User(login), 0, None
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
    key = (request.client.host if request.client else "local", login)
    moment = time.monotonic()
    if not demo:
        with vault.mutex:
            if len(attempts) > 5000:
                for k in list(attempts):
                    if not attempts[k] or moment - attempts[k][-1] > 300:
                        attempts.pop(k)
            recent = [t for t in attempts.get(key, []) if moment - t < 300]
            if len(recent) >= 8:
                raise HTTPException(429, "Too many attempts. Retry in five minutes.")
            attempts[key] = recent + [moment]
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
            with vault.mutex:
                otp = otp_info(login)
                if otp.get("active"):
                    counter = int(time.time()) // 30
                    if not verify(otp["active"], code) or otp.get("last", 0) >= counter:
                        raise HTTPException(403, "Enter a fresh authenticator code")
                    otp["last"] = counter
                    vault.save("otp." + login, otp)
                attempts.pop(key, None)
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
    with vault.mutex:
        key = "otp." + who
        otp = otp_info(who)
        updated = {"epoch": secrets.token_hex(10)}
        if body.action == "begin":
            require(not otp.get("active"), "Two-factor authentication already enabled")
            secret = pyotp.random_base32()
            otp.update(pending=vault.seal(secret), expires=time.time() + 600)
            vault.save(key, otp)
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
        vault.save(key, updated)
        return {"ok": True}

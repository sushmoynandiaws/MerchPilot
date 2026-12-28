"""Single-workspace configuration. Credentials are encrypted separately from the database."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import JSON, Column, Integer, String, Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import store
from domain import ROLES, require

config = Table(
    "settings",
    store.meta,
    Column("name", String, primary_key=True),
    Column("value", JSON, nullable=False),
)
leases = Table(
    "job_leases",
    store.meta,
    Column("name", String, primary_key=True),
    Column("owner", String, nullable=False),
    Column("until", Integer, nullable=False),
)
mutex = RLock()


@contextmanager
def exclusive_job(name, required=True):
    owner = secrets.token_hex(16)
    start = int(time.time())
    with store.workspace_engine().begin() as c:
        insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
        c.execute(
            insert(leases).values(name=name, owner="", until=0).on_conflict_do_nothing()
        )
        claimed = (
            c.execute(
                leases.update()
                .where(leases.c.name == name, leases.c.until <= start)
                .values(owner=owner, until=start + 1800)
            ).rowcount
            == 1
        )
    if not claimed and required:
        raise RuntimeError("Another mailbox operation is running. Try again shortly.")
    try:
        yield claimed
    finally:
        if claimed:
            with store.workspace_engine().begin() as c:
                c.execute(
                    leases.update()
                    .where(leases.c.name == name, leases.c.owner == owner)
                    .values(owner="", until=0)
                )


def read(name, default=None):
    with store.workspace_engine().connect() as c:
        v = c.scalar(select(config.c.value).where(config.c.name == name))
    return default if v is None else v


def save(name, value):
    with mutex, store.workspace_engine().begin() as c:
        insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
        stmt = insert(config).values(name=name, value=value)
        c.execute(
            stmt.on_conflict_do_update(
                index_elements=["name"], set_={"value": stmt.excluded.value}
            )
        )


@contextmanager
def locked_setting(name):
    with mutex, store.workspace_engine().begin() as conn:
        insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
        conn.execute(
            insert(config).values(name=name, value={}).on_conflict_do_nothing()
        )
        query = select(config.c.value).where(config.c.name == name).with_for_update()
        yield conn, conn.scalar(query)


def cipher():
    key = os.getenv("ERP_VAULT_KEY")
    if not key:
        path = Path(os.getenv("ERP_KEY_FILE", ".private/merchtrack.key"))
        if not path.exists():
            if read("routes", {}).get("items") or read("account"):
                raise RuntimeError(
                    "Restore the original vault key before reconnecting."
                )
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with os.fdopen(
                os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
            ) as f:
                f.write(Fernet.generate_key())
        key = path.read_bytes().strip()
    if slug := store.company_slug.get():
        raw = key.encode() if isinstance(key, str) else key
        key = base64.urlsafe_b64encode(hmac.digest(
            raw, ("merchpilot/vault/" + slug).encode(), "sha256"
        ))
    try:
        return Fernet(key)
    except ValueError:
        raise RuntimeError("Invalid vault configuration.") from None


def seal(value):
    with mutex:
        return cipher().encrypt(json.dumps(value).encode()).decode()


def unlock(value):
    try:
        return json.loads(cipher().decrypt(value.encode()))
    except InvalidToken:
        raise RuntimeError("Vault locked. Check the original encryption key.") from None


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=2**15,
        r=8,
        p=2,
        maxmem=128 * 1024 * 1024,
    ).hex()


def password_record(password):
    salt = secrets.token_hex(16)
    return {"salt": salt, "hash": digest(password, salt)}


def protect(values):
    require(
        set(values) == set(ROLES)
        and all(12 <= len(v) <= 160 and v.strip() == v for v in values.values())
        and len(set(values.values())) == 3,
        "Use three different passwords, each 12 to 160 characters.",
    )
    with mutex:
        if read("access"):
            raise RuntimeError("Workspace already protected")
        cipher()
        data = {"epoch": secrets.token_hex(16)}
        for name, pw in values.items():
            data[name] = password_record(pw)
        save("access", data)


def check(access, user, password):
    row = access[user]
    return secrets.compare_digest(row["hash"], digest(password, row["salt"]))


def fingerprint(value):
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode()

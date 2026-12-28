"""Short-lived SQLite snapshots for public demo browsers."""

import re
import secrets
import time
import zlib
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from anyio import to_thread
from sqlalchemy import (
    Column,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    func,
    select,
    text,
)
from starlette.responses import JSONResponse

import store as db

IDLE_SECONDS = 30 * 60
MAX_SESSIONS = 1000
MAX_BYTES = 3 * 1024 * 1024
MAX_COMPRESSED_BYTES = 256 * 1024
meta = MetaData()
sessions = Table(
    "public_demo_sessions",
    meta,
    Column("id", String(48), primary_key=True),
    Column("expires", Integer, nullable=False, index=True),
    Column("revision", Integer, nullable=False, default=0),
    Column("snapshot", LargeBinary),
)
READ_POSTS = {
    "/api/report",
    "/api/merch/read",
    "/api/merch/print",
    "/api/export-docs/read",
    "/api/export-docs/download",
    "/api/carrier/read",
    "/api/copilot",
}
WRITE_POST = re.compile(
    r"/api/(?:orders(?:/\d+(?:/factory-split)?)?|mail/\d+/(?:dismiss|restore)|merch/save|brief/[17])"
)
SESSION_PATHS = {"/api/login", "/api/session", "/api/logout"}


def init():
    if db.demo_engine is None:
        return
    with db.engine.begin() as conn:
        lock_registry(conn)
        meta.create_all(conn)
        purge(conn)


def lock_registry(conn):
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(413506714)"))


def purge(conn):
    conn.execute(sessions.delete().where(sessions.c.expires <= int(time.time())))


def cleanup():
    if db.demo_engine is not None:
        with db.engine.begin() as conn:
            purge(conn)


def start(previous=None):
    stamp = int(time.time())
    with db.engine.begin() as conn:
        if (
            previous
            and conn.execute(
                sessions.update()
                .where(
                    sessions.c.id == previous,
                    sessions.c.expires > stamp,
                )
                .values(expires=stamp + IDLE_SECONDS)
            ).rowcount
        ):
            return previous
        lock_registry(conn)
        purge(conn)
        if conn.scalar(select(func.count()).select_from(sessions)) >= MAX_SESSIONS:
            return None
        ident = secrets.token_urlsafe(32)
        conn.execute(
            sessions.insert().values(id=ident, expires=stamp + IDLE_SECONDS, revision=0)
        )
        return ident


def end(ident):
    if ident:
        with db.engine.begin() as conn:
            conn.execute(sessions.delete().where(sessions.c.id == ident))


def load(ident, with_snapshot):
    if not ident:
        return None
    stamp = int(time.time())
    cols = [sessions.c.revision, sessions.c.expires]
    if with_snapshot:
        cols.append(sessions.c.snapshot)
    with db.engine.connect() as conn:
        return conn.execute(
            select(*cols).where(
                sessions.c.id == ident,
                sessions.c.expires > stamp,
            )
        ).first()


def persist(ident, revision, path):
    if path.stat().st_size > MAX_BYTES:
        return 413
    snapshot = zlib.compress(path.read_bytes(), level=1)
    if len(snapshot) > MAX_COMPRESSED_BYTES:
        return 413
    stamp = int(time.time())
    with db.engine.begin() as conn:
        saved = conn.execute(
            sessions.update()
            .where(
                sessions.c.id == ident,
                sessions.c.revision == revision,
                sessions.c.expires > stamp,
            )
            .values(
                snapshot=snapshot, revision=revision + 1, expires=stamp + IDLE_SECONDS
            )
        )
        if saved.rowcount:
            return 200
        expires = conn.scalar(select(sessions.c.expires).where(sessions.c.id == ident))
        return 409 if expires and expires > stamp else 401


@contextmanager
def workspace(snapshot, writable):
    if not snapshot and not writable:
        yield None
        return
    with TemporaryDirectory(prefix="merchpilot-session-") as folder:
        path = Path(folder, "demo.db")
        path.write_bytes(
            zlib.decompress(snapshot)
            if snapshot
            else Path(db.demo_engine.url.database).read_bytes()
        )
        engine = db.database_engine("sqlite:///" + path.as_posix())
        if not writable:
            db.read_only(engine)
        token = db.demo_request_engine.set(engine)
        try:
            yield path
        finally:
            db.demo_request_engine.reset(token)
            engine.dispose()


async def route(app, scope, receive, send):
    path, method = scope["path"], scope["method"]
    if path in ("/api/login", "/api/logout"):
        return await app(scope, receive, send)
    writable = method == "POST" and bool(WRITE_POST.fullmatch(path))
    if method not in ("GET", "HEAD") and not writable and path not in READ_POSTS:
        return await JSONResponse(
            {"detail": "This action is unavailable in the public demo."}, 403
        )(scope, receive, send)
    session = scope["session"]
    ident = session.get("demo_id")
    row = await to_thread.run_sync(load, ident, path != "/api/session")
    if row is None:
        session.clear()
        if path == "/api/session":
            return await app(scope, receive, send)
        return await JSONResponse(
            {"detail": "Start a fresh demo session to continue."}, 401
        )(scope, receive, send)
    if path == "/api/session":
        return await app(scope, receive, send)

    rejected = False
    with workspace(row.snapshot, writable) as file:

        async def save_response(message):
            nonlocal rejected
            if (
                writable
                and message["type"] == "http.response.start"
                and 200 <= message["status"] < 300
            ):
                status = await to_thread.run_sync(persist, ident, row.revision, file)
                if status != 200:
                    rejected = True
                    detail = {
                        401: "This demo session has ended.",
                        409: "Another demo change was saved first. Refresh and retry.",
                        413: "This demo is full. Start a fresh demo to continue.",
                    }[status]
                    await JSONResponse({"detail": detail}, status)(scope, receive, send)
            if not rejected:
                await send(message)

        return await app(scope, receive, save_response)

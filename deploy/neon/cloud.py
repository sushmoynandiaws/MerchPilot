"""Neon ASGI entrypoint. Keep server-only configuration out of the web build."""

import os
import socket
import ssl

env = os.environ
host = env["NEON_BRANCH_ID"] + "-merchapi" + env["NEON_FUNCTION_HOST_SUFFIX"]
web = "merchpilot-ashen.vercel.app"
if not env.get("DATABASE_URL") or not env.get("AWS_ENDPOINT_URL_S3"):
    raise RuntimeError("Missing Neon database or storage binding")
env.update(
    MERCH_PRODUCTION="1",
    SEED_DEMO="0",
    HTTPS_ONLY="1",
    ERP_RUN_JOBS="0",
    ERP_SESSION_COOKIE="__Host-merchpilot",
    ERP_HOSTS=host + "," + web,
    ERP_PUBLIC_ORIGIN="https://" + web,
    MERCH_COMPANY_NAME="MerchPilot",
    ERP_BUCKET="merchpilot-files",
)
from sqlalchemy import text

import file_store
from app import app, db, digest, mail, manager, now, vault


@app.post("/internal/scheduled")
def scheduled():
    # One transaction lock across all serverless instances. Never send a draft.
    with db.engine.begin() as c:
        if not c.scalar(text("select pg_try_advisory_xact_lock(413506711)")):
            return {"busy": True}
        reports_ok = digest.run_tick()
        try:
            result = mail.sync()
        except Exception:
            digest.heartbeat("scheduled", reports_ok, False)
            raise
        digest.heartbeat(
            "scheduled", reports_ok, not bool(result.get("error")) if result else None
        )
        vault.save("lastScheduledCheck", now())
    return {"ok": reports_ok, "checked": bool(result)}


@app.post("/api/storage/check")
def check_storage(authorized=manager):
    file_store.check()
    return {"ok": True}


@app.post("/api/mail/connectivity")
def mail_check(authorized=manager):
    # Only test the TLS handshake. No credentials or mail are sent.
    results = {}
    for service, port in (("imap", 993), ("smtp", 465)):
        host = f"{service}.gmail.com"
        try:
            with (
                socket.create_connection((host, port), timeout=6) as sock,
                ssl.create_default_context().wrap_socket(sock, server_hostname=host),
            ):
                results[service] = True
        except OSError:
            results[service] = False
    return results

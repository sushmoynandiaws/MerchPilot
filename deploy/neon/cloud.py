"""Neon ASGI entrypoint. Keep server-only configuration out of the web build."""

import logging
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
    MERCH_PUBLIC_DEMO="1",
    HTTPS_ONLY="1",
    ERP_RUN_JOBS="0",
    ERP_SESSION_COOKIE="__Host-merchpilot",
    ERP_HOSTS=host + "," + web,
    ERP_PUBLIC_ORIGIN="https://" + web,
    MERCH_COMPANY_NAME="MerchPilot",
    ERP_BUCKET="merchpilot-files",
)
from sqlalchemy import text

import demo
import file_store
import lab_market_feed
from app import app, db, digest, mail, manager, now, saas, vault


@app.post("/internal/scheduled")
def scheduled():
    demo.cleanup()
    primary = scheduled_workspace()
    for slug in saas.open_companies():
        token = db.company_slug.set(slug)
        try:
            scheduled_workspace()
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Scheduled company sync failed for %s", slug)
        finally:
            db.company_slug.reset(token)
    try:
        lab_market_feed.refresh()
    except Exception:
        logging.getLogger(__name__).exception("Lab market refresh failed")
    return primary


def scheduled_workspace():
    # Use the same lock on every function instance for a given workspace.
    with db.workspace_engine().begin() as c:
        slug = db.company_slug.get()
        lock_id = (
            c.scalar(text("select hashtext(:workspace)"), {"workspace": slug})
            if slug else 413506711
        )
        if not c.scalar(text("select pg_try_advisory_xact_lock(:key)"), {"key": lock_id}):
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

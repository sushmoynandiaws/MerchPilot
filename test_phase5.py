import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import select

import access
import backup_workspace
import digest
import gateway
import store
import vault
from test_automation import creds, login, protect

pytest_plugins = ("test_automation",)


def test_shared_sign_in_limit_and_review(c):
    protect(c)
    data = {"role": "blocked-user", "password": "test-only-invalid"}
    for _ in range(8):
        assert c.post("/api/login", json=data).status_code == 403
    assert c.post("/api/login", json=data).status_code == 429
    events = c.get("/api/security/review").raise_for_status().json()["login"]
    row = next(x for x in events if x["actor"] == "blocked-user")
    assert row["failed"] == 8 and row["limited"] == 1 and row["needs_review"]
    assert "test-only-invalid" not in str(events)
    with store.engine.begin() as conn:
        assert conn.scalar(select(access.login_limits.c.attempts)) == 8
        conn.execute(access.login_limits.update().values(expires=0))
    assert c.post("/api/login", json=data).status_code == 403
    assert login(c, "assistant", creds["assistant"]).is_success
    assert c.get("/api/security/review").status_code == 403
    assert c.get("/api/system-health").status_code == 403


def test_limit_counts_parallel_workers(c):
    request = SimpleNamespace(client=SimpleNamespace(host="test-worker"))

    def attempt(_):
        try:
            access.reserve_login(request, "parallel-login", "portal")
            return 200
        except access.HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=4) as workers:
        outcomes = list(workers.map(attempt, range(12)))
    assert outcomes.count(200) == 8 and outcomes.count(429) == 4


def test_parallel_sign_ins_can_use_a_code_once(c, monkeypatch):
    protect(c)
    access_data = vault.read("access")
    vault.save("otp.manager", {"active": "synthetic-test-state", "epoch": "phase5"})
    monkeypatch.setattr(access, "verify", lambda token, code: code == "123456")
    request = SimpleNamespace(client=SimpleNamespace(host="test-otp-workers"))

    def attempt(_):
        try:
            access.authenticate(
                request, "manager", creds["manager"], "123456", access_data, {}
            )
            return 200
        except access.HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(attempt, range(2)))
    assert sorted(outcomes) == [200, 403]


def test_health_and_download_audit(c, monkeypatch):
    login(c, "manager")
    monkeypatch.setenv("ERP_RUN_JOBS", "0")
    assert (
        c.get("/api/system-health").json()["worker_status"] == "Waiting for first check"
    )
    vault.save(
        "automationHeartbeat",
        dict(at=(datetime.now(UTC) - timedelta(minutes=80)).isoformat()),
    )
    assert c.get("/api/system-health").json()["worker_status"] == "Stale"
    digest.heartbeat("scheduled", False, True)
    assert c.get("/api/system-health").json()["worker_status"] == "Needs attention"
    digest.heartbeat("scheduled", True, True)
    assert c.get("/api/system-health").json()["worker_status"] == "Current"
    assert c.get("/api/briefing?format=xlsx").content.startswith(b"PK")
    assert any(
        x["event"] == "Download /api/briefing"
        for x in c.get("/api/activity", params={"q": "download"}).json()
    )


def test_gateway_monitoring_aggregates_workflows(c, monkeypatch):
    def result(*args):
        text, purpose, skip, trace, _ = args
        if text == "Synthetic fallback":
            trace.extend([{"result": "Error"}, {"result": "OK"}])
            return {"draft": "private response"}, "Gemini / test · backup"
        return {}, "Rolling 24-hour attempt budget reached"

    monkeypatch.setattr(gateway, "_route", result)
    gateway.route("Synthetic fallback", "draft")
    gateway.route("Synthetic quota example", "draft")
    gateway.route("Synthetic quota example", "benchmark")
    response = c.get("/api/gateway").raise_for_status()
    stats = response.json()["monitoring"]["rows"]
    assert len(stats) == 1 and stats[0]["requests"] == 2
    assert (
        stats[0]["fallback"] == stats[0]["limited"] == 1 and stats[0]["attempts"] == 2
    )
    assert stats[0]["p95_ms"] >= 0
    assert "Synthetic" not in response.text and "private response" not in response.text


def test_online_backup_restores_committed_data(tmp_path):
    db = tmp_path / "open.db"
    with closing(sqlite3.connect(db)) as source:
        source.execute("PRAGMA journal_mode=WAL")
        source.execute("CREATE TABLE orders(id int)")
        source.execute("CREATE TABLE settings(name text)")
        source.execute("INSERT INTO orders VALUES (542)")
        source.commit()
        copy = backup_workspace.backup(db, tmp_path / "private")
        source.execute("INSERT INTO orders VALUES (921)")
        source.commit()
    backup_workspace.verify(copy)
    with closing(backup_workspace.read_only(copy)) as restored:
        assert restored.execute("SELECT id FROM orders").fetchall() == [(542,)]

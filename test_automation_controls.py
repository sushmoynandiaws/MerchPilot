"""Regressions for shared automation state and explicit review."""

import os

import digest
import gateway
import vault
from test_automation import creds, login, protect

pytest_plugins = ("test_automation",)


def test_revoking_a_session_invalidates_its_cookie(c):
    protect(c)
    cookie = os.getenv("ERP_SESSION_COOKIE", "session")
    first = c.cookies.get(cookie)
    c.cookies.clear()
    assert login(c, "manager", creds["manager"]).is_success
    second = c.cookies.get(cookie)

    rows = c.get("/api/sessions").json()
    assert len(rows) == 2 and sum(r["current"] for r in rows) == 1
    key = next(r["key"] for r in rows if not r["current"])
    login(c, "assistant", creds["assistant"])
    assert c.post("/api/sessions/revoke", json={"key": key}).is_success
    c.cookies.clear()
    c.cookies.set(cookie, first)
    assert c.get("/api/data").is_success

    # Logging in another user in the same browser revokes its old session.
    c.cookies.clear()
    c.cookies.set(cookie, second)
    assert c.get("/api/data").status_code == 401
    c.cookies.clear()
    assert login(c, "manager", creds["manager"]).is_success
    assert c.post("/api/sessions/revoke", json={"key": key}).is_success
    assert c.get("/api/data").is_success
    c.cookies.clear()
    c.cookies.set(cookie, first)
    assert c.get("/api/data").status_code == 401


def test_mailbox_search_and_shared_lease(c):
    assert c.post("/api/mail/demo", json={}).is_success
    results = c.get("/api/mail", params={"q": "revised quantity"}).json()
    assert len(results["items"]) == 1
    assert "revised quantity" in results["items"][0]["subject"].lower()
    assert c.get("/api/mail", params={"q": "match-nothing"}).json()["items"] == []
    protect(c)
    with vault.exclusive_job("mailbox"):
        assert c.post("/api/mail/sync").status_code == 409
        assert c.post("/api/mail/control/pause").status_code == 409
    assert c.post("/api/mail/sync").status_code == 422


def test_gateway_attempt_budget_applies_across_routes(c):
    protect(c)
    route = {
        "id": "synthetic-1",
        "label": "Test",
        "provider": "OpenAI",
        "model": "test",
        "daily_attempts": 1,
    }
    trace = []
    assert gateway.start_call(route, "Sandbox", trace, False)[0]
    assert not gateway.start_call(
        route | {"id": "synthetic-2"}, "Sandbox", trace, False
    )[0]
    assert trace[-1]["result"] == "Attempt budget reached"
    assert gateway.start_call(route, "ping", trace, True)[0]
    assert c.get("/api/gateway").json()["attemptsLast24Hours"] == 1


def test_uncertain_delivery_requires_reconciliation(c, monkeypatch):
    protect(c)
    login(c, "assistant", creds["assistant"])
    item = c.get("/api/work").json()["tasks"][0]["id"]
    draft = c.post("/api/draft", json={"item": item}).json()
    draft.pop("mode")
    payload = {**draft, "item": item, "recipient": "test@example.test"}
    assert c.post("/api/letters", json=payload).is_success
    assert c.post("/api/letters", json=payload).status_code == 422

    login(c, "manager", creds["manager"])
    calls = []

    def uncertain(info, sheets):
        calls.append(info["recipient"])
        raise TimeoutError("Simulated disconnect after submission")

    monkeypatch.setattr(digest, "configured", lambda: True)
    monkeypatch.setattr(digest, "send", uncertain)
    row = c.get("/api/work").json()["letters"][0]
    url = f"/api/outbox/{row['id']}"
    assert c.post(
        url, json={"action": "approve", "recipient": payload["recipient"]}
    ).is_success
    for _ in range(2):
        assert (
            c.post(
                url, json={"action": "send", "recipient": payload["recipient"]}
            ).status_code
            == 422
        )
    assert c.get("/api/work").json()["letters"][0]["status"] == "Check delivery"
    assert c.post(url, json={"action": "confirm delivered"}).status_code == 422
    assert c.post(
        url, json={"action": "confirm delivered", "reason": "Verified in mail log"}
    ).is_success
    assert (
        c.get("/api/work").json()["letters"][0]["resolution"] == "Verified in mail log"
    )
    assert calls == [payload["recipient"]]

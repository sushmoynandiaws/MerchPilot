import base64
import io
import json
from email.message import EmailMessage

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine, select

import app
import gateway
import mail_sync as mail
import store
import vault
from extract import extract, grounded

creds = {
    "assistant": "sample-assistant-abc",
    "reviewer": "sample-reviewer-abc",
    "manager": "sample-manager-abc",
}


@pytest.fixture()
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(
        store, "engine", create_engine("sqlite:///" + str(tmp_path / "db"))
    )
    monkeypatch.setattr(app, "passwords", {})
    monkeypatch.setenv("ERP_VAULT_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SEED_DEMO", "1")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    with TestClient(app.app, headers={"x-merchpilot": "1"}) as client:
        login(client, "assistant")
        yield client


def login(c, role, password=""):
    return c.post("/api/login", json={"role": role, "password": password})


def protect(c):
    login(c, "manager")
    assert c.post("/api/secure", json=creds).is_success
    assert c.get("/api/data").status_code == 401
    assert login(c, "manager", creds["manager"]).is_success


def test_access(c):
    assert c.post("/api/secure", json=creds).status_code == 403
    login(c, "manager")
    assert (
        c.post(
            "/api/mail/connect",
            json={
                "provider": "Gmail",
                "email": "a@example.com",
                "password": "secret",
                "folder": "Orders",
            },
        ).status_code
        == 403
    )
    protect(c)
    assert login(c, "reviewer").status_code == 403
    assert c.post("/api/mail/demo", json={}).status_code == 403
    assert creds["manager"] not in str(vault.read("access"))
    login(c, "assistant", creds["assistant"])
    assert c.post("/api/mail/sync").status_code == 403
    assert (
        c.post(
            "/api/gateway/policy", json={"documents": True, "mail": True}
        ).status_code
        == 403
    )


def test_sample_staging_and_link(c):
    assert c.post("/api/mail/demo", json={}).json()["added"] == 3
    assert c.post("/api/mail/demo", json={}).json()["added"] == 0
    rows = c.get("/api/mail").json()["items"]
    assert len(rows) == 3 and rows[0]["matched"] == 1
    assert c.get("/api/mail/pending").json() == 3
    assert rows[0]["kind"] == "Supplier" and rows[2]["kind"] == "Buyer"
    mid = rows[0]["id"]
    a = c.get("/api/mail/" + str(mid)).json()
    assert a["fields"]["qty"]["value"] == 1200
    assert any(x["match"] == "Unmatched" for x in rows)
    o = c.get("/api/data").json()["orders"][0]
    body = {
        "version": o["version"] - 1,
        "action": "document",
        "mail_id": mid,
        "text": "forged source",
        "kind": "Supplier",
        "values": {"qty": 1200},
    }
    assert c.post("/api/orders/1", json=body).status_code == 409
    assert c.get("/api/mail").json()["counts"]["Pending"] == 3
    body["version"] += 1
    assert c.post("/api/orders/1", json=body).is_success
    assert c.post("/api/orders/1", json=body).status_code == 409
    line = c.get("/api/data").json()["orders"][0]["lines"][0]
    assert line["confirmed"]["qty"] == 1000 and line["supplier"]["qty"] == 1200
    assert (
        "1,200" in line["docs"][-1]["text"] and "forged" not in line["docs"][-1]["text"]
    )
    assert (
        c.post("/api/mail/1/dismiss").is_success
        and c.post("/api/mail/1/restore").is_success
    )
    assert c.get("/api/mail?status=Linked").json()["items"][0]["linked"] == 1


def test_ambiguous():
    orders = [
        {
            "id": n,
            "ref": f"PO-{n}",
            "code": f"GC-{n}",
            "lines": [{"color": "Blue"}, {"color": "Green"}],
        }
        for n in [1, 2]
    ]
    assert mail.match("PO-10", orders)[0] is None
    assert mail.match("PO-1 and PO-2", orders)[0] is None
    assert mail.match("PO-2", orders)[:2] == (2, None)
    assert mail.match("PO-1 Blue", orders)[:2] == (1, 0)


def test_gateway(c, monkeypatch):
    protect(c)
    called = []
    key = "synthetic-credential-000"

    def request(provider, secret, payload=None):
        called.append(provider)
        if not payload:
            return {"data": [{"id": "models/demo"}]}
        if payload["model"] == "bad":
            raise httpx.ConnectError("masked error")
        if payload["messages"][-1]["content"] == "Run connection test.":
            answer = {"ok": True}
        elif provider == "OpenAI":
            raise httpx.ReadTimeout("timeout")
        else:
            answer = {"qty": {"value": 1500, "page": 1, "quote": "1,500 pieces"}}
        return {
            "choices": [{"message": {"content": json.dumps(answer)}}],
            "usage": {"total_tokens": 7},
        }

    monkeypatch.setattr(gateway, "request", request)
    body = {"provider": "OpenAI", "model": "demo", "secret": key}
    assert c.post("/api/gateway/models", json=body).json() == ["demo"]
    for p in ["OpenAI", "Gemini"]:
        r = c.post("/api/gateway/add", json=body | {"provider": p})
        assert r.is_success and key not in r.text and "fingerprint" not in r.text
    assert c.post("/api/gateway/add", json=body).status_code == 422
    assert key not in str(vault.read("routes"))
    called.clear()
    assert extract("1,500 pieces", "mail")["mode"] == "Local rules"
    assert not called
    c.post("/api/gateway/policy", json={"documents": True, "mail": False})
    assert "backup" in extract("1,500 pieces")["mode"] and called == [
        "OpenAI",
        "Gemini",
    ]
    called.clear()
    assert "backup" in extract("1,500 pieces")["mode"] and called == ["Gemini"]
    identity = r.json()["items"][1]["id"]
    called.clear()
    assert (
        "backup"
        in c.post(
            "/api/gateway/test", json={"text": "1,500 pieces", "mode": "backup"}
        ).json()["mode"]
    )
    assert called == ["Gemini"]
    assert (
        c.post(
            "/api/gateway/edit",
            json={"id": identity, "action": "model", "model": "bad"},
        ).status_code
        == 422
    )
    items = c.post(
        "/api/gateway/edit", json={"id": identity, "action": "promote"}
    ).json()["items"]
    assert items[0]["model"] == "demo" and items[0]["id"] == identity
    assert key not in c.get("/api/gateway").text
    assert "1,500 pieces" not in c.get("/api/gateway").text


def test_grounded():
    assert not grounded(
        "100 pieces", {"qty": {"value": 999, "quote": "100 pieces", "page": 1}}
    )
    assert not grounded(
        "100 pieces", {"qty": {"value": 999, "quote": "999 pieces", "page": 1}}
    )
    assert not grounded(
        "100 pieces", {"qty": {"value": 100, "quote": "100 pieces", "page": 2}}
    )


def sample():
    m = EmailMessage()
    m["From"] = "orders@example.test"
    m["Message-ID"] = "<123@example.test>"
    m["Subject"] = "PO-7801"
    m["Date"] = "Tue, 15 Dec 2026 00:00:00 +0000"
    m.set_content(
        "<div>Increase from 1,000 to 1,200 pieces.</div><script>evil</script>",
        subtype="html",
    )
    b = io.BytesIO()
    cv = Canvas(b)
    cv.drawString(20, 500, "Cotton 210 GSM")
    cv.save()
    m.add_attachment(
        b.getvalue(), maintype="application", subtype="pdf", filename="order.pdf"
    )
    return m.as_bytes()


def test_imap(c, monkeypatch):
    protect(c)
    data = sample()
    traces = []

    class IMAP:
        def __init__(self, host, port, ssl_context, timeout):
            assert (
                host == "imap.gmail.com" and port == 993 and ssl_context.check_hostname
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, email, pw):
            assert pw == "unique-secret"

        def select(self, name, readonly):
            assert readonly and name == '"Orders"'
            return "OK", []

        def response(self, name):
            return "OK", [b"10"]

        def uid(self, op, *args):
            traces.append(op)
            if op == "search":
                return "OK", [b"23"]
            assert "BODY.PEEK" in args[-1]
            return "OK", [(b"x", data)]

    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", IMAP)
    r = c.post(
        "/api/mail/connect",
        json={
            "provider": "Gmail",
            "folder": "Orders",
            "email": "a@b.test",
            "password": "unique-secret",
        },
    )
    assert r.is_success and "unique-secret" not in r.text + str(vault.read("account"))
    assert c.post("/api/mail/sync", json={}).json()["added"] == 1
    assert (
        c.post("/api/mail/sync", json={}).json()["added"] == 0
        and traces.count("fetch") == 1
    )
    m = c.get("/api/mail/1").json()
    assert (
        "evil" not in m["text"]
        and m["fields"]["gsm"]["value"] == 210
        and m["files"] == ["order.pdf"]
    )
    with store.engine.connect() as conn:
        assert "210 GSM" not in str(conn.scalar(select(mail.messages.c.payload)))
    c.post("/api/mail/control/pause", json={})
    assert c.post("/api/mail/sync", json={}).status_code == 422
    assert not c.post("/api/mail/control/disconnect", json={}).json()


def test_google(c, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    protect(c)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test")
    monkeypatch.setattr(
        mail, "token", lambda **k: {"access_token": "a", "refresh_token": "r"}
    )

    def fake(access, path, **params):
        assert access == "a"
        if path == "/messages":
            assert params["labelIds"] == "Label_1"
        return {
            "/profile": {"emailAddress": "a@b.test"},
            "/labels": {"labels": [{"name": "Orders", "id": "Label_1"}]},
            "/messages": {"messages": [{"id": "abc"}]},
            "/messages/abc": {"raw": base64.urlsafe_b64encode(sample()).decode()},
        }[path]

    monkeypatch.setattr(mail, "google_get", fake)
    r = c.post("/api/google/start", json={"folder": "Orders"})
    q = parse_qs(urlsplit(r.json()["url"]).query)
    assert q["scope"][0].endswith("gmail.readonly")
    assert (
        c.get(
            "/api/google/callback?code=fixture&state=" + q["state"][0],
            follow_redirects=False,
        ).status_code
        == 303
    )
    assert c.post("/api/mail/sync", json={}).json()["added"] == 1
    assert c.post("/api/mail/sync", json={}).json()["added"] == 0


def test_mail_screening_avoids_guessing(c):
    m = EmailMessage()
    m["From"] = "buyer2@example.test"
    m["Subject"] = "PO-7801"
    m.set_content(
        "Please confirm 1,000 pieces or 1,200 pieces at USD 4.65 excluding packaging. "
        "Ship before 2027-02-15 or 2027-02-18, subject to fabric availability."
    )
    assert mail.ingest(m.as_bytes(), "test@example.test", "one")
    detail = c.get("/api/mail/1").json()
    assert detail["kind"] is None and detail["matched"] == 1
    assert not {"qty", "delivery", "before", "pack"}.intersection(detail["fields"])
    assert detail["fields"]["price"]["value"] == "4.65"
    for alert in [
        "Packaging excluded",
        "request",
        "Conditional",
        "Multiple quantities",
        "Multiple dates",
        "Contact does not match",
    ]:
        assert any(alert in warning for warning in detail["warnings"])


def test_oauth_state_mismatch_does_not_connect(c, monkeypatch):
    protect(c)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "unused")
    assert c.post("/api/google/start", json={"folder": "Orders"}).is_success
    monkeypatch.setattr(
        mail, "token", lambda **kwargs: pytest.fail("unexpected token exchange")
    )
    c.get("/api/google/callback?code=fixture&state=wrong", follow_redirects=False)
    assert vault.read("account") is None

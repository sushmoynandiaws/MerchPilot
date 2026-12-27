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


def test_evidence_must_match_the_source_field(c):
    quote = "S:200, M:400. Total 600 pieces at USD 5.20"
    assert not grounded(
        quote,
        {
            "qty": {"value": 200, "page": 1, "quote": quote},
            "sizes": {"value": {"M": 200, "S": 400}, "page": 1, "quote": quote},
        },
    )
    text = "PO-9654: 1,200 pcs or 1,300 pcs. USD 5.20 excluding packaging."
    result = c.post("/api/extract", data={"text": text}).json()
    assert (
        "qty" not in result["fields"] and result["fields"]["ref"]["value"] == "PO-9654"
    )
    assert any("Multiple quantities" in w for w in result["warnings"])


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


def test_gateway_benchmark(c, monkeypatch):
    calls = []
    key = "synthetic-private-credential"

    def model(provider, token, payload=None):
        calls.append(provider)
        assert key == token
        if not payload:
            return {"data": [{"id": "models/alpha"}, {"id": key}]}
        if "response_format" in payload:
            return {"choices": [{"message": {"content": '{"ok":true}'}}]}
        if provider == "OpenAI":
            raise httpx.ReadTimeout("upstream")
        return {
            "model": "beta-1",
            "choices": [{"message": {"content": "Ready"}}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 2},
        }

    monkeypatch.setattr(gateway, "request", model)
    test = "/api/gateway/benchmark"
    prompt = {"text": "private test prompt"}
    assert c.post(test, json=prompt).status_code == 403
    protect(c)
    for provider, m in (("OpenAI", "alpha"), ("Gemini", "beta")):
        saved = c.post(
            "/api/gateway/add", json={"model": m, "provider": provider, "secret": key}
        )
        assert saved.is_success and key not in saved.text
    first = saved.json()["items"][0]
    assert first["masked"].endswith(key[-4:])
    assert c.get("/api/gateway/models/" + first["id"]).json() == ["alpha"]
    assert not saved.json()["totals"]
    calls.clear()
    data = c.post(test, json=prompt).json()
    assert data["reply"] == "Ready" and calls == ["OpenAI", "Gemini"]
    assert [r["result"] for r in data["attempts"]] == ["Unavailable", "OK"]
    assert data["attempts"][1]["tokens"] == 6
    calls.clear()
    assert c.post(test, json=prompt).json()["attempts"][0]["skipped"]
    assert c.post(test, json=prompt | {"skip": True}).json()["reply"] == "Ready"
    assert calls == ["Gemini", "Gemini"]
    status = c.get("/api/gateway?days=7")
    assert key not in status.text and prompt["text"] not in status.text
    assert status.json()["items"][0]["cooldown"] > 0
    assert sum(t["attempts"] for t in status.json()["totals"]) == 4
    assert sum(t["messages"] for t in status.json()["totals"]) == 3
    assert (
        next(t for t in status.json()["totals"] if t["model"] == "beta-1")["tokens"]
        == 18
    )
    assert c.get("/api/gateway?days=5").status_code == 422
    assert (
        c.post("/api/gateway/edit", json={"action": "ping", "id": first["id"]}).json()[
            "items"
        ][0]["cooldown"]
        == 0
    )
    login(c, "assistant", creds["assistant"])
    assert "masked" not in c.get("/api/gateway").json()["items"][0]
    assert c.get("/api/gateway/models/" + first["id"]).status_code == 403
    assert c.post(test, json=prompt).status_code == 403


def test_custom_gateway(c, monkeypatch):
    protect(c)
    data = {
        "provider": "OpenAI",
        "secret": "fictional-credential",
        "model": "alpha",
        "base": "https://model.example.com",
    }
    cred = gateway.Credentials(**data)
    assert gateway.endpoint(cred) == "https://model.example.com/v1"
    monkeypatch.setattr(
        gateway.socket,
        "getaddrinfo",
        lambda *a, **kw: [(0, 0, 0, "", ("127.0.0.1", 443))],
    )
    for base in (
        "http://api.example.com",
        "https://a:b@host.example",
        "https://example.com?key=s",
        "https://api.example.com:81",
        data["base"],
    ):
        assert (
            c.post("/api/gateway/models", json=data | {"base": base}).status_code == 422
        )
    calls = []

    def request(provider, key, payload=None):
        calls.append(provider)
        if not payload:
            return {"data": [{"id": "alpha"}]}
        return {"choices": [{"message": {"content": '{"ok":true}'}}]}

    monkeypatch.setattr(gateway, "request", request)
    assert c.post("/api/gateway/models", json=data).json() == ["alpha"]
    assert c.post("/api/gateway/add", json=data).is_success
    assert calls == ["https://model.example.com/v1"] * 2


def test_image_and_scanned_pdf_ocr(c, monkeypatch):
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    png = io.BytesIO()
    Image.new("RGB", (40, 20), color="white").save(png, format="PNG")
    png_bytes = png.getvalue()

    # Policy off -> clear 422
    r = c.post("/api/extract", files={"file": ("shot.png", png_bytes, "image/png")})
    assert r.status_code == 422 and "Manual Cloud Analysis" in r.json()["detail"]

    # Bad file type -> 422
    r_bad = c.post("/api/extract", files={"file": ("note.txt", b"hello", "text/plain")})
    assert r_bad.status_code == 422

    # Configure Gemini route + enable documents policy
    protect(c)
    seen = []

    def fake_request(provider, key, payload=None):
        if not payload:
            return {"data": [{"id": "models/gemini-2.5-flash"}]}
        content = payload["messages"][-1]["content"]
        if content == "Run connection test.":
            return {"choices": [{"message": {"content": '{"ok":true}'}}]}
        seen.append(content)
        ocr = {
            "text": "PO: PO-7801\nConfirmed 1,200 pcs\nSizes S:200, M:400, L:400, XL:200\nDelivery 2027-03-25",
            "fields": {
                "qty": {"value": 1200, "page": 1, "quote": "Confirmed 1,200 pcs"},
                "sizes": {
                    "value": {"S": 200, "M": 400, "L": 400, "XL": 200},
                    "page": 1,
                    "quote": "Sizes S:200, M:400, L:400, XL:200",
                },
                # Ungrounded hallucination must be dropped by grounded()
                "price": {"value": 9.99, "page": 1, "quote": "Confirmed 1,200 pcs"},
            },
        }
        return {"choices": [{"message": {"content": json.dumps(ocr)}}]}

    monkeypatch.setattr(gateway, "request", fake_request)
    assert c.post(
        "/api/gateway/add",
        json={
            "provider": "Gemini",
            "model": "gemini-2.5-flash",
            "secret": "fake-key-12345",
        },
    ).is_success
    assert c.post(
        "/api/gateway/policy", json={"documents": True, "mail": False}
    ).is_success
    login(c, "assistant", creds["assistant"])

    # 1. PNG screenshot OCR
    res = c.post("/api/extract", files={"file": ("shot.png", png_bytes, "image/png")})
    assert res.is_success
    body = res.json()
    assert "OCR" in body["mode"]
    assert body["fields"]["qty"]["value"] == 1200
    assert body["fields"]["sizes"]["value"] == {"S": 200, "M": 400, "L": 400, "XL": 200}
    assert body["fields"]["delivery"]["value"] == "2027-03-25"
    assert "price" not in body["fields"]
    assert isinstance(seen[-1], list) and seen[-1][1]["type"] == "image_url"

    # 2. Scanned PDF (image-only PDF, zero selectable text)
    pdf = io.BytesIO()
    cv = Canvas(pdf)
    cv.drawImage(ImageReader(io.BytesIO(png_bytes)), 10, 10, width=40, height=20)
    cv.showPage()
    cv.save()
    res_pdf = c.post(
        "/api/extract", files={"file": ("scan.pdf", pdf.getvalue(), "application/pdf")}
    )
    assert res_pdf.is_success
    assert res_pdf.json()["fields"]["qty"]["value"] == 1200
    assert len(seen) == 2

    # Do not silently treat the first four scans as the whole PO.
    scans = io.BytesIO()
    cv = Canvas(scans)
    for _ in range(5):
        cv.drawImage(ImageReader(io.BytesIO(png_bytes)), 10, 10, width=40, height=20)
        cv.showPage()
    cv.save()
    response = c.post(
        "/api/extract",
        files={"file": ("long.pdf", scans.getvalue(), "application/pdf")},
    )
    assert response.status_code == 422 and "4" in response.json()["detail"]
    assert len(seen) == 2

import io
import json
from email.message import EmailMessage
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image
from sqlalchemy import select

import digest
import gateway
import mail_sync as mail
import store
import vault
from domain import today
from test_automation import login, protect, creds

pytest_plugins = ("test_automation",)


def incoming(n, text, sender="buyer1", parent=None, file=None, subject="PO-7801"):
    m = EmailMessage()
    m["From"] = sender + "@example.test"
    m["Message-ID"] = f"<msg{n}@example.test>"
    m["Subject"] = subject
    m["Date"] = format_datetime(datetime.now(UTC) - timedelta(minutes=60 - n))
    if parent:
        m["In-Reply-To"] = f"<msg{parent}@example.test>"
    m.set_content(text)
    if file:
        m.add_attachment(
            file[1], maintype="application", subtype="octet-stream", filename=file[0]
        )
    return m.as_bytes()


def add(n, *args, **kwargs):
    assert mail.ingest(incoming(n, *args, **kwargs), "workspace@example.test", str(n))


def letter(c, n):
    r = c.post("/api/draft", json={"item": f"mail/{n}"})
    assert r.is_success, r.text
    return {k: v for k, v in r.json().items() if k not in ("mail", "mode")}


def test_thread_to_orders_followups_and_reports(c):
    add(1, "We request 1,000 pieces.")
    add(2, "Please increase to 1,200 pieces.", parent=1, subject="Re: Revision")
    add(3, "We confirm 1,000 pieces.", "factory1")
    assert not mail.ingest(
        incoming(3, "We confirm 1,000 pieces.", "factory1"),
        "workspace@example.test",
        "3",
    )
    m = c.get("/api/mail/2").json()
    assert [x["id"] for x in m["conversation"]["timeline"]] == [1, 2]
    assert m["matched"] == 1 and m["kind"] == "Buyer"
    d = c.get("/api/data").json()
    line = d["orders"][0]["lines"][0]
    assert line["confirmed"]["qty"] == 1000
    review = line["mailReview"]
    assert "200 pcs gap" in review["detail"] and review["ids"] == [1, 2, 3]
    tasks = c.get("/api/work").json()["tasks"]
    assert [t["mail"] for t in tasks if t.get("mail")] == [3]
    for view in ("Monitoring", "Data exceptions"):
        report = c.post(
            "/api/report",
            json={
                "ids": [1],
                "days": 1,
                "end": today(),
                "format": "json",
                "view": view,
            },
        )
        assert "200 pcs gap" in report.text
    assert c.post("/api/brief/1", json={}).is_success
    rid = c.get("/api/work").json()["reports"][0]["id"]
    book = load_workbook(io.BytesIO(c.get(f"/api/brief/{rid}/download").content))
    assert any(
        "200 pcs gap" in str(x.value) for row in book["Data exceptions"] for x in row
    )
    for mid in (1, 2, 3):
        assert c.post(f"/api/mail/{mid}/dismiss").is_success
    after = c.get("/api/data").json()
    assert after["revision"] != d["revision"]
    assert "mailReview" not in after["orders"][0]["lines"][0]
    assert not any(t.get("mail") for t in c.get("/api/work").json()["tasks"])
    assert c.post("/api/mail/3/restore").is_success
    assert c.get("/api/data").json()["orders"][0]["lines"][0]["mailReview"]["mail"] == 3


def test_smart_reply_stale_and_review(c, monkeypatch):
    protect(c)
    login(c, "assistant", creds["assistant"])
    add(1, "Please confirm 1,200 pieces.")
    body = letter(c, 1)
    assert (
        body["recipient"] == "buyer1@example.test" and body["subject"] == "Re: PO-7801"
    )
    assert (
        c.post(
            "/api/letters", json=body | {"recipient": "other@example.test"}
        ).status_code
        == 422
    )
    assert c.post("/api/letters", json=body).is_success
    assert c.post("/api/letters", json=body).status_code == 422
    add(2, "We now require 1,500 pieces.", parent=1)
    login(c, "manager", creds["manager"])
    approve = {"action": "approve", "recipient": body["recipient"]}
    assert c.post("/api/outbox/1", json=approve).status_code == 422
    login(c, "assistant", creds["assistant"])
    body = letter(c, 2)
    assert c.post("/api/letters", json=body).is_success
    login(c, "manager", creds["manager"])
    assert c.post("/api/outbox/2", json=approve).is_success
    add(3, "Please hold.", parent=2)
    monkeypatch.setattr(digest, "configured", lambda: True)
    monkeypatch.setattr(digest, "send", lambda *a: pytest.fail("No stale send"))
    assert c.post("/api/outbox/2", json=approve | {"action": "send"}).status_code == 422
    row = c.get("/api/work").json()["letters"][0]
    assert (
        row["inReplyTo"] == "<msg2@example.test>"
        and "<msg1@example.test>" in row["references"]
    )


def test_mail_attachments(c, monkeypatch):
    wb = Workbook()
    wb.active.append(["PO", "Quantity", "GSM", "Delivery"])
    wb.active.append(["PO-7801", 1200, 210, "2027-03-25"])
    b = io.BytesIO()
    wb.save(b)
    add(1, "Attached.", file=("po.xlsx", b.getvalue()))
    m = c.get("/api/mail/1").json()
    assert m["fields"]["qty"]["value"] == 1200 and m["fields"]["gsm"]["value"] == 210
    wb.active["B2"] = "=10+1"
    b = io.BytesIO()
    wb.save(b)
    add(2, "Attached.", file=("bad.xlsx", b.getvalue()))
    assert "formula" in str(c.get("/api/mail/2").json()["warnings"])
    img = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(img, format="PNG")
    add(3, "See attached.", file=("photo.png", img.getvalue()))
    path = "/api/mail/3/ocr/1"
    assert c.post(path).status_code == 422
    route = dict(
        id="scan",
        label="test",
        model="test",
        provider="Gemini",
        base=gateway.BASES["Gemini"],
        key=vault.seal("demo1234"),
    )
    monkeypatch.setattr(
        gateway, "config", lambda: {"mail": False, "documents": True, "items": [route]}
    )

    def provider(*args):
        answer = {"text": "1,450 pieces", "fields": {}}
        return {"choices": [{"message": {"content": json.dumps(answer)}}]}

    monkeypatch.setattr(gateway, "request", provider)
    r = c.post(path)
    assert r.is_success, r.text
    assert c.post(path).status_code == 422
    assert c.get("/api/mail/3").json()["fields"]["qty"]["value"] == 1450
    with store.engine.connect() as conn:
        assert not conn.scalar(select(mail.scans.c.mail))


def test_revised_mail_supersedes_old_suggestions(c):
    add(1, "Please change to 1,100 pieces.")
    add(2, "Please change to 1,300 pieces.", parent=1)
    o = c.get("/api/data").json()["orders"][0]
    response = c.post(
        "/api/orders/1",
        json={
            "version": o["version"],
            "action": "document",
            "mail_id": 2,
            "text": "See mail",
            "kind": "Buyer",
            "values": {"qty": 1300},
        },
    )
    assert response.is_success, response.text
    line = c.get("/api/data").json()["orders"][0]["lines"][0]
    assert line["buyer"]["qty"] == 1300
    assert not any(row["buyer"] == 1100 for row in line["mailReview"]["comparisons"])


def test_sender_isolation_and_cloud_review(c, monkeypatch):
    add(1, "We request 1,500 pieces. Private buyer note.")
    add(2, "We confirm 1,100 pieces.", "factory1", parent=1)
    assert c.post("/api/mail/2/analyse-thread").status_code == 422
    model = dict(
        id="review",
        label="mock",
        model="test",
        provider="Gemini",
        base=gateway.BASES["Gemini"],
        key=vault.seal("sample-key"),
    )
    monkeypatch.setattr(
        gateway, "config", lambda: {"mail": False, "documents": True, "items": [model]}
    )
    prompts = []

    def provider(_, key, payload):
        prompts.append(payload["messages"][-1]["content"])
        return {"choices": [{"message": {"content": json.dumps(answer)}}]}

    monkeypatch.setattr(gateway, "request", provider)
    answer = {
        "statements": [
            {"label": "Requested", "quote": "We request 1,500 pieces."},
            {"label": "Confirmed", "quote": "Imaginary."},
        ]
    }
    result = c.post("/api/mail/2/analyse-thread").json()
    assert "Gemini" in result["mode"] and "Imaginary" not in str(result)
    assert "buyer note" in prompts[-1]
    answer = {"draft": "PO-7801: we agree to ship 9999 units."}
    reply = c.post("/api/draft", json={"item": "mail/2", "ai": True}).json()
    assert "buyer note" not in prompts[-1] and "1,500" not in prompts[-1]
    assert "1,100" in reply["text"] and "9999" not in reply["text"]
    answer = {
        "draft": "Please verify the quantity for PO-7801. Your message mentions 1,100 pieces."
    }
    reply = c.post("/api/draft", json={"item": "mail/2", "ai": True}).json()
    assert reply["text"] == answer["draft"]

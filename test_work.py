import io
import json

import pyotp
from openpyxl import load_workbook

import digest
import gateway
import office
import vault
from domain import today
from test_automation import creds, login, protect

pytest_plugins = ("test_automation",)


def work(c):
    r = c.get("/api/work")
    assert r.status_code == 200, r.text[:200]
    return r.json()


def test_inquiry_mail_and_conversion(c):
    c.post("/api/mail/demo", json={})
    body = {
        "buyer": "Northline",
        "owner": "Lia",
        "style": "Shirt",
        "color": "Ink",
        "qty": 450,
        "currency": "USD",
        "spec": "Pocket",
        "stage": "Inquiry",
        "due": today(),
        "mail_id": 2,
    }
    r = c.post("/api/inquiries", json=body)
    assert r.is_success, r.text
    assert c.post("/api/inquiries", json=body).status_code == 409
    i = r.json()["id"]
    w = work(c)
    assert w["revision"] == c.get("/api/alerts").json()["revision"]
    assert any(t.get("inquiry") == i and t["owner"] == "Lia" for t in w["tasks"])
    url = f"/api/inquiries/{i}/convert"
    po = {"ref": "TEST-0001", "version": 1, "date": today(), "proof": "Signed by buyer"}
    assert c.post(url, json=po).status_code == 422
    body.update(
        id=i,
        mail_id=None,
        version=1,
        stage="Quotation",
        factory="Delta Knits",
        agreed="4.25",
        quote="3.25",
        delivery=today(40),
    )
    assert c.post("/api/inquiries", json=body).is_success
    assert c.post("/api/inquiries", json=body).status_code == 409
    po["version"] = 2
    result = c.post(url, json=po)
    assert result.is_success, result.text
    assert c.get("/api/mail/2").json()["linked"] == result.json()["id"]
    assert not c.post(url, json=po).is_success
    after = work(c)
    assert len(after["inquiries"][0]["history"]) == 3
    assert after["revision"] != w["revision"]
    assert not any(t.get("inquiry") == i for t in after["tasks"])
    data = c.get("/api/data").json()
    assert data["revision"] == after["revision"]
    assert (
        next(o for o in data["orders"] if o["id"] == result.json()["id"])["inquiry"]
        == i
    )


def test_calendar_and_quality(c):
    w = work(c)
    assert len(w["calendar"]) == 72
    assert any(v["category"] == "Conflict" for v in w["quality"][0]["flags"])
    dates = {x["stage"]: x["due"] for x in w["calendar"] if x["oid"] == 1}
    version = c.get("/api/data").json()["orders"][0]["version"]
    payload = {
        "oid": 1,
        "version": version,
        "line": 0,
        "dates": dates,
        "owner": "Sadia",
        "inspected": False,
    }
    assert (
        c.post(
            "/api/plan",
            json={**payload, "dates": {**dates, "Inspection": "2098-09-10"}},
        ).status_code
        == 422
    )
    assert c.post("/api/plan", json=payload).is_success
    assert c.post("/api/plan", json=payload).status_code == 409
    assert work(c)["calendar"][0]["owner"] == "Sadia"
    assert c.get("/api/orders/1/events").json()[0]["action"] == "calendar"


def test_excel_preview_and_commit(c):
    t = c.get("/api/excel/template")
    wb = load_workbook(io.BytesIO(t.content))
    row = list(next(wb.worksheets[1].iter_rows(min_row=2, values_only=True)))

    def file(rows):
        return {
            "file": (
                "import.xlsx",
                office.workbook(
                    {"POs": [dict(zip(office.HEAD, r, strict=True)) for r in rows]}
                ),
            )
        }

    def change(**values):
        return [values.get(k, v) for k, v in zip(office.HEAD, row, strict=True)]

    rows = [
        row,
        change(PO="BAD", Sizes="L:99"),
        change(PO="BAD", Colour="Sage"),
        change(PO="DUP"),
        change(PO="DUP"),
        change(PO="MISS", Style=""),
        change(PO="PO-7801"),
        change(PO="TOTAL", **{"Line total": 30}),
    ]
    before = len(c.get("/api/data").json()["orders"])
    preview = c.post("/api/excel/preview", files=file(rows))
    assert preview.is_success, preview.text
    assert preview.json()["orders"] == 1 and preview.json()["exceptions"] == 7
    assert "ERP" in preview.json()["rows"][6]["Details"]
    assert len(c.get("/api/data").json()["orders"]) == before
    issues = c.post("/api/excel/exceptions", files=file(rows))
    assert load_workbook(io.BytesIO(issues.content)).active.max_row == 8
    assert c.post("/api/excel/import", files=file(rows)).is_success
    assert c.post("/api/excel/import", files=file(rows)).status_code == 422
    assert len(c.get("/api/data").json()["orders"]) == before + 1
    assert (
        c.post("/api/excel/preview", files=file([row])).json()["rows"][0]["Status"]
        == "Matched"
    )


def test_assistant_and_draft(c, monkeypatch):
    text = "PO-7801. We confirm 3,000 pieces. Delivery is subject to yarn. Please send sizes."
    v = c.post("/api/assistant", json={"text": text}).json()
    assert (
        v["groups"]["Confirmed"]
        and v["groups"]["Conditional"]
        and v["groups"]["Requested"]
    )
    assert v["oid"] == 1 and any("differs" in x for x in v["warnings"])
    item = work(c)["tasks"][0]["id"]
    assert c.post("/api/draft", json={"item": item, "ai": True}).status_code == 422
    monkeypatch.setattr(
        gateway,
        "config",
        lambda: {
            "documents": True,
            "items": [
                {
                    "id": "sample",
                    "model": "test",
                    "provider": "OpenAI",
                    "base": gateway.BASES["OpenAI"],
                    "key": vault.seal("fixture-secret"),
                    "label": "sample",
                }
            ],
        },
    )
    original = c.post("/api/draft", json={"item": item}).json()["text"]
    rewrite = "Dear team,\n" + original.split("\n", 1)[1]

    def respond(*args):
        return {"choices": [{"message": {"content": json.dumps({"draft": rewrite})}}]}

    monkeypatch.setattr(gateway, "request", respond)
    assert (
        c.post("/api/draft", json={"item": item, "ai": True})
        .json()["text"]
        .startswith("Dear team")
    )
    rewrite += " Please ship 999999 pieces."
    rejected = c.post("/api/draft", json={"item": item, "ai": True}).json()
    assert rejected["text"] == original and "local draft" in rejected["mode"]


def test_approval_and_one_delivery(c, monkeypatch):
    protect(c)
    login(c, "assistant", creds["assistant"])
    item = work(c)["tasks"][0]["id"]
    draft = c.post("/api/draft", json={"item": item}).json()
    draft.pop("mode")
    recipient = "someone@example.test"
    assert (
        c.post(
            "/api/letters",
            json={
                **draft,
                "recipient": recipient,
                "item": item,
                "version": draft["version"] - 1,
            },
        ).status_code
        == 422
    )
    assert c.post(
        "/api/letters", json={**draft, "recipient": recipient, "item": item}
    ).is_success
    rid = work(c)["letters"][0]["id"]
    url = f"/api/outbox/{rid}"
    ok = {"action": "approve", "recipient": recipient}
    assert c.post(url, json=ok).status_code == 403
    login(c, "manager", creds["manager"])
    sent = []
    monkeypatch.setattr(
        digest, "send", lambda info, sheets: sent.append(info["recipient"])
    )
    monkeypatch.setattr(digest, "configured", lambda: True)
    send = {**ok, "action": "send"}
    assert c.post(url, json=send).status_code == 422
    assert c.post(url, json=ok).is_success
    assert (
        c.post(url, json={**send, "recipient": "wrong@example.test"}).status_code == 422
    )
    assert c.post(url, json=send).is_success
    assert c.post(url, json=send).status_code == 422
    assert sent == [recipient]


def test_scheduled_reports(c):
    cfg = {"daily": True, "weekly": False, "weekday": 2, "time": "00:00"}
    assert c.post("/api/schedule", json=cfg).status_code == 403
    login(c, "manager")
    assert c.post("/api/schedule", json=cfg).is_success
    digest.tick()
    digest.tick()
    assert len(work(c)["reports"]) == 1
    assert c.post("/api/brief/7", json={}).is_success
    r = work(c)["reports"][0]
    url = "/api/brief/" + str(r["id"]) + "/download"
    wb = load_workbook(io.BytesIO(c.get(url).content))
    assert (
        len(wb.worksheets) == 8
        and "Daily priorities" in wb.sheetnames
        and {"Follow-ups", "PO revisions"} <= set(wb.sheetnames)
        and "Data exceptions" in wb.sheetnames
        and r["status"] == "Pending"
        and "Previous" in r["text"]
    )
    assert c.get("/api/activity?q=download").json()[0]["event"].endswith("download")


def test_staff_buyer_isolation_and_otp(c):
    protect(c)
    employee = {
        "login": "jamal",
        "name": "Jamal",
        "password": "unique-testing-1212",
        "buyers": ["Northline"],
        "department": "Reporting",
    }
    assert c.post("/api/staff", json=employee).is_success
    assert login(c, "assistant", creds["assistant"]).status_code == 403
    assert login(c, "jamal", employee["password"]).is_success
    assert all(x["buyer"] == "Northline" for x in c.get("/api/data").json()["orders"])
    assert (
        c.post(
            "/api/copilot", json={"question": "Which orders?", "ai": True}
        ).status_code
        == 403
    )
    assert (
        c.post("/api/assistant", json={"text": "PO-1", "mode": "cloud"}).status_code
        == 403
    )
    assert c.get("/api/orders/1/revisions/0").is_success
    for path in [
        "orders/2/events",
        "orders/2/revisions/0",
        "mail",
        "gateway",
        "staff",
        "activity",
    ]:
        assert c.get("/api/" + path).status_code == 403
    assert (
        c.post(
            "/api/orders/2",
            json={
                "version": 1,
                "action": "task",
                "owner": "Jamal",
                "reason": "Check",
                "due": today(),
            },
        ).status_code
        == 403
    )
    secret = c.post("/api/otp", json={"action": "begin"}).json()["secret"]
    assert c.post(
        "/api/otp", json={"action": "confirm", "code": pyotp.TOTP(secret).now()}
    ).is_success
    assert c.get("/api/data").status_code == 401
    assert login(c, "jamal", employee["password"]).status_code == 403
    a = {
        "role": "jamal",
        "password": employee["password"],
        "code": pyotp.TOTP(secret).now(),
    }
    assert c.post("/api/login", json=a).is_success
    assert c.post("/api/login", json=a).status_code == 403
    login(c, "manager", creds["manager"])
    assert secret not in c.get("/api/activity").text
    assert c.post("/api/otp", json={"action": "reset", "employee": "jamal"}).is_success
    assert c.post(
        "/api/staff", json={**employee, "department": "Production", "version": 1}
    ).is_success
    login(c, "jamal", employee["password"])
    r = c.get("/api/data").json()
    assert r["masked"] and r["partners"] == []
    assert '"price"' not in c.get("/api/data").text
    assert set(work(c)) == {"calendar", "revision"}
    assert c.get("/api/orders/1/revisions/0").status_code == 403
    assert "qc_action" not in str(r) and "issueSince" not in str(r)
    assert (
        c.post(
            "/api/report",
            json={"ids": [1], "days": 1, "end": today(), "format": "xlsx"},
        ).status_code
        == 403
    )


def test_scoped_ai_tags(c, monkeypatch):
    model = {
        "id": "classifier",
        "model": "test",
        "provider": "OpenAI",
        "base": gateway.BASES["OpenAI"],
        "key": vault.seal("fixture-secret"),
        "label": "test",
    }
    monkeypatch.setattr(
        gateway, "config", lambda: {"documents": True, "items": [model]}
    )
    answer = '{"statements":[{"label":"Requested","quote":"Send the artwork."},{"label":"Confirmed","quote":"subject to yarn."},{"label":"Confirmed","quote":"Invented statement."}]}'
    monkeypatch.setattr(
        gateway, "request", lambda *a: {"choices": [{"message": {"content": answer}}]}
    )
    result = c.post(
        "/api/assistant",
        json={"text": "Send the artwork. Delivery subject to yarn.", "mode": "cloud"},
    ).json()
    assert result["groups"]["Requested"] == ["Send the artwork."]
    assert result["groups"]["Confirmed"] == []
    assert result["groups"]["Conditional"] == ["Delivery subject to yarn."]
    assert "_tags" not in result["fields"]


def test_negative_and_future_statements(c):
    text = (
        "We confirm 1,000 pieces. The sample hasn't been approved. "
        "It isn’t confirmed. We will confirm tomorrow. Confirm the revised price. "
        "The navy sample is approved but the black sample is not approved."
    )
    result = c.post("/api/assistant", json={"text": text, "mode": "local"}).json()
    assert result["groups"]["Confirmed"] == ["We confirm 1,000 pieces."]
    assert "Confirm the revised price." in result["groups"]["Requested"]


def test_ai_review_boundaries(c, monkeypatch):
    c.post("/api/mail/demo", json={})
    saved = c.get("/api/mail/3").json()
    model = dict(
        id="one",
        model="test",
        provider="OpenAI",
        base=gateway.BASES["OpenAI"],
        key=vault.seal("fixture-secret"),
        label="test",
    )
    monkeypatch.setattr(
        gateway, "config", lambda: {"documents": True, "mail": False, "items": [model]}
    )
    seen = []

    def fake(provider, key, payload):
        seen.append(payload["messages"][-1]["content"])
        return {"choices": [{"message": {"content": json.dumps(reply)}}]}

    monkeypatch.setattr(gateway, "request", fake)
    reply = {}
    c.post("/api/assistant", json={"text": "Keep this local."}).raise_for_status()
    body = {"text": "Do not send this placeholder", "mail_id": 3}
    c.post("/api/assistant", json=body).raise_for_status()
    assert not seen
    reply = {
        "statements": [{"label": "Requested", "quote": "All other terms unchanged."}]
    }
    review = c.post("/api/assistant", json={**body, "mode": "cloud"}).json()
    assert seen == [saved["text"]]
    assert review["source"]["mail"] == 3 and "OpenAI" in review["mode"]
    assert review["groups"]["Requested"] == ["All other terms unchanged."]
    assert c.get("/api/mail/3").json() == saved
    reply = {"intent": "orders"}
    assert (
        c.post("/api/copilot", json={"question": "Show latest orders"}).json()["intent"]
        == "orders"
    )
    question = "কোন অর্ডারের ডেলিভারি দেরি হতে পারে?"
    result = c.post("/api/copilot", json={"question": question, "ai": True}).json()
    assert result["intent"] == "risk" and seen[-1] == question
    reply = {}
    assert (
        "OpenAI"
        in c.post("/api/assistant", json={"text": "Thanks!", "mode": "cloud"}).json()[
            "mode"
        ]
    )
    assert gateway.public()["items"][0]["cooldown"] == 0

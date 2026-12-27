from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

import digest
import mail_sync
import store
from domain import today
from test_automation import login, protect, creds
from test_mail_review import incoming
from test_merch import post
from test_advanced import write

pytest_plugins = ("test_automation",)


def test_change_projection_and_evidence(c):
    path = "/api/orders/1/revisions/0"
    post(
        c,
        {
            "kind": "BOM",
            "materials": [
                {
                    "category": "Fabric",
                    "item": "Cotton",
                    "supplier": "Mill",
                    "unit": "kg",
                    "consumption": "0.5",
                    "rate": "4",
                    "waste_pct": 10,
                }
            ],
        },
        order=1,
    )
    post(c, {"kind": "Costing", "cm": "0.25"}, order=1)
    write(c, dict(kind="Supplier", name="Mill", contact="Local", category="Fabric"))
    write(
        c,
        dict(
            kind="Purchase order",
            order=1,
            line=0,
            reference="MAT1",
            supplier="Mill",
            item="Cotton",
            unit="kg",
            quantity=500,
            unit_price=4,
            due=today(7),
        ),
    )
    before = c.get("/api/data").json()
    r = c.get(path).json()
    assert r["quantityDelta"] == 200 and Decimal(r["valueDelta"]) == 930
    assert Decimal(r["materialDelta"]) == 440 and Decimal(r["costDelta"]) == 490
    assert Decimal(r["materials"][0]["gap"]) == 160
    assert any("purchase" in s for s in r["risks"])
    assert c.get(path + "?quantity=1500").json()["quantityDelta"] == 500
    assert c.get(path + "?quantity=0").status_code == 422
    assert before["revision"] == c.get("/api/data").json()["revision"]
    response = c.post(
        "/api/orders/1",
        json=dict(
            action="document",
            kind="Supplier",
            text="1,200 pcs confirmed",
            version=r["version"],
            values={"qty": 1200},
        ),
    )
    assert response.is_success, response.text
    v = c.get(path).json()["version"]
    body = dict(
        version=v, action="approve", fields=["qty"], reason="Reconciled with factory"
    )
    assert c.post("/api/orders/1", json=body).status_code == 403
    login(c, "reviewer")
    assert c.post("/api/orders/1", json=body | {"reason": " "}).status_code == 422
    assert c.post("/api/orders/1", json=body).is_success
    assert c.post("/api/orders/1", json=body).status_code == 409
    after = c.get(path).json()
    event = after["revisions"][0]
    assert event["after"]["_sources"]["qty"] == {"Buyer": 3, "Supplier": 4}
    assert event["before"]["qty"] == 1000 and event["after"]["sizes"]["M"] == 720
    assert after["quantityDelta"] == 0 and not after["materials"]
    assert c.post("/api/merch/read", json={"order": 1}).json()["current_bom"] is None
    report = {"view": "PO revisions", "ids": [1], "end": today()}
    for fmt in ("json", "xlsx", "csv", "pdf"):
        res = c.post("/api/report", json=report | {"format": fmt})
        assert res.is_success and res.content
        if fmt == "json":
            assert "Supplier #4" in res.text and "Reconciled with factory" in res.text


def test_reminder_delivery_reply_and_approval_race(c, monkeypatch):
    protect(c)
    login(c, "assistant", creds["assistant"])

    def work():
        return c.get("/api/work").json()

    key = "1/0/qty"
    draft = c.post("/api/draft", json={"item": key}).json()
    draft.pop("mode")
    recipient = "buyer1@example.test"
    letter = draft | dict(item=key, recipient=recipient)
    assert c.post("/api/letters", json=letter).is_success
    login(c, "manager", creds["manager"])
    monkeypatch.setattr(digest, "configured", lambda: True)
    monkeypatch.setattr(digest, "send", lambda *args: None)
    approve = dict(action="approve", recipient=recipient)
    assert c.post("/api/outbox/1", json=approve).is_success
    assert c.post("/api/outbox/1", json=approve | dict(action="send")).is_success
    login(c, "assistant", creds["assistant"])
    reminder = letter | dict(reminder_for=1)
    assert work()["letters"][0]["tracking"] == "Awaiting reply"
    assert c.post("/api/letters", json=reminder).status_code == 422
    with store.engine.begin() as conn:
        info = conn.scalar(select(digest.outbox.c.info))
        info["acted"] = (datetime.now(UTC) - timedelta(hours=49)).isoformat()
        conn.execute(digest.outbox.update().values(info=info))

    def reply(n, sender):
        raw = incoming(n, "Review requested", sender, parent=1).replace(
            b"<msg1@example.test>", info["messageId"].encode()
        )
        assert mail_sync.ingest(raw, "workspace@example.test", str(n))

    reply(5, "stranger")
    assert work()["letters"][0]["tracking"] == "Reminder due"
    assert c.get("/api/data").json()["signals"]["reminders"] == 1
    assert (
        c.post(
            "/api/letters", json=reminder | dict(recipient="other@example.test")
        ).status_code
        == 422
    )
    assert c.post("/api/letters", json=reminder).is_success
    assert c.post("/api/letters", json=reminder).status_code == 422
    login(c, "manager", creds["manager"])
    assert c.post("/api/outbox/2", json=approve).is_success
    reply(6, "buyer1")
    assert c.get("/api/data").json()["signals"]["replies"] == 1
    assert (
        c.post("/api/outbox/2", json=approve | dict(action="send")).status_code == 422
    )
    assert c.post("/api/outbox/2", json={"action": "dismiss"}).is_success
    assert work()["letters"][1]["reply"] == 2
    assert c.get("/api/data").json()["signals"]["replies"] == 1


def test_escalations_clear_and_duplicate_tasks(c):
    def order():
        return c.get("/api/data").json()["orders"][0]

    def change(**updates):
        return c.post("/api/orders/1", json=dict(version=order()["version"], **updates))

    task = dict(
        action="task", owner="Nila", due=today(-1), reason="Confirm red buttons"
    )
    assert change(**task).is_success
    assert change(**(task | dict(reason="confirm  RED buttons"))).status_code == 422
    assert change(**(task | dict(reason="Measure cuffs", due=today(3)))).is_success
    login(c, "manager")
    tasks = c.get("/api/work").json()["tasks"]
    assert [(x["next"], x["priority"]) for x in tasks if x["owner"] == "Nila"] == [
        ("Confirm red buttons", "Escalated"),
        ("Measure cuffs", "Due soon"),
    ]
    report = dict(view="Follow-ups", ids=[1], format="json", end=today())
    assert "Confirm red buttons" in c.post("/api/report", json=report).text
    login(c, "assistant")
    assert change(
        action="complete", doc=len(order()["lines"][0]["tasks"]) - 1, reason="Verified"
    ).is_success
    assert "Confirm red buttons" not in c.post("/api/report", json=report).text

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine

import app
import store
from domain import STAGES, Action, NewOrder, apply, new_order, snapshot, timeline, today
from extract import extract


def purchase(**kw):
    item = {
        "style": "Shirt",
        "color": "Navy",
        "qty": 1850,
        "sizes": {"M": 1850},
        "price": "4.65",
        "currency": "USD",
        "pack": 0,
        "gsm": 210,
        "delivery": "2027-03-25",
    }
    return {
        "ref": "DE 2387-AF-026",
        "buyer": "Northline",
        "factory": "Delta Knits",
        "owner": "Noor",
        "date": today(-100),
        "lines": [item | kw],
    }


def make(**kw):
    return new_order(NewOrder(**purchase(**kw)), "Noor")


def act(o, action, **kw):
    apply(
        o,
        Action(action=action, version=1, **({"reason": "Checked evidence"} | kw)),
        "Arif",
    )


def add(o, src="Supplier", **kw):
    act(o, "document", kind=src, values=kw, text=str(kw))


def snap(o):
    return snapshot(o["lines"][0])


def errors(o):
    return {v["key"]: v for v in snap(o)["issues"]}


def agree(o):
    a = o["lines"][0]["docs"][0]["values"]
    add(o, qty=a["qty"], delivery=a["delivery"])
    act(o, "approve", fields=snap(o)["eligible"])


def test_01_conditional():
    o = make()
    add(o, delivery="2027-01-15", condition="Subject to yarn availability")
    assert (
        "availability" in errors(o)["delivery"]["detail"]
        and "delivery" not in snap(o)["supplier"]
    )


def test_02_colour_and_09_dependencies():
    p = purchase()
    p["lines"].append(p["lines"][0] | {"color": "Black"})
    o = new_order(NewOrder(**p), "Noor")
    agree(o)
    for n in (0, 1):
        act(o, "sample", line=n, stage="Fabric approved")
        with pytest.raises(ValueError):
            act(o, "sample", line=n, stage="Approved")
        for s in [
            "Sample made",
            "Sent",
            "Received",
            "Approved" if not n else "Changes needed",
        ]:
            act(o, "sample", stage=s, line=n)
    act(o, "production", stage="Cutting", count=1)
    with pytest.raises(ValueError):
        act(o, "production", stage="Cutting", line=1, count=1)
    act(o, "sample", stage="Revised sample", line=1)
    act(o, "sample", stage="Sent", line=1)


def test_03_missing_cost():
    o = make(price="5.20", pack=None)
    agree(o)
    assert (
        "pack" in errors(o)
        and snap(o)["total"] is None
        and snap(o)["buyer"]["price"] == "5.20"
    )


def test_04_before():
    o = make(before=True, delivery="2027-03-20")
    assert "delivery" not in snap(o)["supplier"]
    add(o, delivery="2027-03-20")
    assert "delivery" in errors(o)
    add(o, delivery="2027-03-19")
    assert (
        "delivery" in snap(o)["eligible"]
        and snap(o)["proposed"]["delivery"] == "2027-03-19"
    )


def test_05_and_18():
    o = make(qty=1000, sizes={"M": 1000})
    agree(o)
    add(o, "Buyer", qty=1200, sizes={"M": 1200})
    assert "200 pcs short" in errors(o)["qty"]["detail"]
    with pytest.raises(ValueError):
        act(o, "approve", fields=["qty"])
    add(o, qty=1200)
    act(o, "approve", fields=["qty"])
    l = o["lines"][0]
    assert (
        l["confirmed"]["qty"] == 1200
        and l["docs"][0]["values"]["qty"] == 1000
        and len(l["docs"]) == 4
    )


def test_06_counts():
    o = make(qty=2000, sizes={"S": 2000})
    agree(o)
    o["lines"][0]["sample"] = "Approved"
    for k, v in zip(STAGES, [2000, 800]):
        act(o, "production", stage=k, count=v)
    n = o["lines"][0]["counts"]["Sewing"]
    assert n / 2000 == 0.4 and 2000 - n == 1200
    for k, v in [("Cutting", 2001), ("Sewing", 800), ("Packing", 1)]:
        with pytest.raises(ValueError):
            act(o, "production", stage=k, count=v)


def test_07_received():
    o = make()
    for s in ["Fabric approved", "Sample made", "Sent"]:
        act(o, "sample", date=today(-4), stage=s)
    act(o, "sample", stage="Received")
    assert o["lines"][0]["sample"] == "Received"
    with pytest.raises(ValueError):
        act(o, "production", stage="Cutting", count=1)


def test_08_sizes():
    o = make(sizes=None)
    assert "sizes" in errors(o) and snap(o)["buyer"]["color"] == "Navy"


def test_11_archive():
    o = make()
    add(o, qty=1850)
    assert "archive2" in errors(o)
    act(o, "archive", doc=2)
    assert "archive2" not in errors(o) and not o["lines"][0]["confirmed"]


def test_12_task_chain():
    o = make()
    for j in range(3):
        act(o, "task", owner="N", due=today(), depends=j)
    for n in [3, 2]:
        with pytest.raises(ValueError):
            act(o, "complete", doc=n)
    for n in [1, 2, 3]:
        act(o, "complete", doc=n)
    assert all(t["done"] for t in o["lines"][0]["tasks"])


def test_13_14_15_fields():
    o = make()
    add(o, ref="DE 2387-FA-026", gsm=201, price="4.56", qty=1580, delivery="2027-03-26")
    assert {"ref", "gsm", "price", "qty", "delivery"} <= errors(o).keys()
    assert not snap(o)["eligible"]


def test_16_size_total():
    o = make(qty=950, sizes={"S": 150, "M": 250, "L": 300, "XL": 200})
    msg = errors(o)["sizes"]["detail"]
    assert all(v in msg for v in ["900", "950", "50 pcs"])


def test_17_ordering():
    o = make()
    for n in [12, 5, 18, 9]:
        act(
            o,
            "document",
            kind="Buyer",
            date=today(n - 20),
            values={"qty": n},
            text=str(n),
        )
    assert [d["values"]["qty"] for d in timeline(o["lines"][0])][1:] == [5, 9, 12, 18]
    assert snap(o)["buyer"]["qty"] == 18


def test_19_dates():
    o = make()
    agree(o)
    add(o, delivery="2027-03-28")
    assert (
        "delivery" in errors(o)
        and o["lines"][0]["confirmed"]["delivery"] == "2027-03-25"
    )


@pytest.mark.parametrize(
    "kw",
    [{"price": -1}, {"qty": 0}, {"currency": None}, {"qty": 1.2}, {"sizes": {"S": -3}}],
)
def test_boundary(kw):
    with pytest.raises(ValueError):
        make(**kw)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        store, "engine", create_engine("sqlite:///" + str(tmp_path / "test.db"))
    )
    monkeypatch.setattr(app, "passwords", {})
    monkeypatch.setenv("SEED_DEMO", "1")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    with TestClient(app.app, headers={"x-merchpilot": "1"}) as c:
        assert c.get("/api/data").status_code == 401
        sign(c, "assistant")
        yield c
    store.engine.dispose()


def sign(c, role):
    assert c.post("/api/login", json={"role": role}).status_code == 200


def test_permissions_duplicates_stale(client):
    c = client
    oid = c.post("/api/orders", json=purchase()).json()["id"]
    url = f"/api/orders/{oid}"
    assert c.post("/api/orders", json=purchase()).status_code == 409
    change = {
        "version": 1,
        "action": "document",
        "kind": "Supplier",
        "values": {"qty": 1850, "delivery": "2027-03-25"},
        "text": "Confirmed",
    }
    assert c.post(url, json=change).is_success
    assert c.post(url, json=change).status_code == 409
    assert c.post(url, json=change | {"version": 2}).status_code == 422
    a = {
        "version": 2,
        "action": "approve",
        "fields": ["qty", "delivery"],
        "reason": "OK",
    }
    assert c.post(url, json=a).status_code == 403
    assert (
        c.post(
            url,
            json={
                "version": 2,
                "action": "sample",
                "stage": "Fabric approved",
                "reason": "ok",
            },
        ).status_code
        == 403
    )
    sign(c, "reviewer")
    assert c.post(url, json=a).is_success
    assert c.post(url, json=a).status_code == 409
    assert c.post(url, json=a | {"version": 3}).status_code == 422
    last = c.get(url + "/events").json()[0]
    assert (
        last["after"]["qty"] == 1850
        and last["before"] == {}
        and last["actor"] == "Arif Hasan"
    )
    sign(c, "manager")
    assert c.post(url, json=change).status_code == 403
    assert c.post("/api/orders", json=purchase()).status_code == 403


def test_report_exports(client):
    c = client
    p = purchase()
    p["lines"][0]["style"] = "=1+2"
    oid = c.post("/api/orders", json=p).json()["id"]

    def report(fmt):
        return c.post(
            "/api/report",
            json={"ids": [1, 3, oid], "end": today(), "days": 7, "format": fmt},
        )

    data = report("json").json()["rows"]
    assert (
        len(data) == 3 and data[0]["Requested"] == 1200 and data[0]["Approved"] == 1000
    )
    xl = load_workbook(io.BytesIO(report("xlsx").content)).active
    assert xl.max_row == len(data) + 2 and xl["C5"].data_type == "s"
    assert (
        "GC-003" in PdfReader(io.BytesIO(report("pdf").content)).pages[0].extract_text()
    )


def test_email_and_pdf(client):
    msg = "We confirm 1,200 pieces at USD 5.20 before 2027-03-25 subject to yarn."
    hints = extract(msg)["fields"]
    assert (
        hints["qty"]["value"] == 1200
        and hints["before"]["value"]
        and hints["condition"]["quote"] == msg
    )
    for visible in [True, False]:
        b = io.BytesIO()
        canvas = Canvas(b)
        if visible:
            canvas.drawString(20, 500, msg)
        canvas.showPage()
        canvas.save()
        res = client.post(
            "/api/extract",
            files={"file": ("demo.pdf", b.getvalue(), "application/pdf")},
        )
        if visible:
            assert res.json()["fields"]["qty"]["page"] == 1
        else:
            assert res.status_code == 422


def test_reject_and_clarify(client):
    c = client
    sign(c, "reviewer")
    url = "/api/orders/1"
    v = c.get("/api/data").json()["orders"][0]["version"]
    assert c.post(
        url, json={"action": "reject", "version": v, "doc": 3, "reason": "Retracted"}
    ).is_success
    assert c.post(
        url, json={"action": "clarify", "version": v + 1, "reason": "Check buyer"}
    ).is_success
    line = c.get("/api/data").json()["orders"][0]["lines"][0]
    assert (
        line["buyer"]["qty"] == 1000
        and line["docs"][2]["rejected"]
        and not line["eligible"]
    )


def test_revision_holds_and_issue_age(monkeypatch):
    import domain

    o = make()
    agree(o)
    l = o["lines"][0]
    l["sample"] = "Approved"
    act(o, "production", stage="Cutting", count=30)
    add(o, "Buyer", qty=1900, sizes={"M": 1900})
    with pytest.raises(ValueError, match="production changes"):
        act(o, "production", stage="Cutting", count=40)
    first = today()
    monkeypatch.setattr(domain, "today", lambda: today(2))
    act(o, "document", kind="Note", text="Waiting on factory")
    issue = next(x for x in domain.view(o)["lines"][0]["issues"] if x["key"] == "qty")
    assert issue["due"] == first and issue["overdue"]
    add(o, qty=1900)
    assert snap(o)["productionHold"]
    act(o, "approve", fields=["qty"])
    act(o, "production", stage="Cutting", count=40)
    assert not snap(o)["productionHold"]
    add(o, "Buyer", delivery="2027-03-26")
    assert snap(o)["shipmentHold"] and not snap(o)["productionHold"]


def test_before_target_follows_confirmation():
    o = make(before=True)
    assert snap(o)["target"] == "2027-03-24"
    add(o, delivery="2027-03-21", qty=1850)
    act(o, "approve", fields=["delivery"])
    assert snap(o)["target"] == "2027-03-21"

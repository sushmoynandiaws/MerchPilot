import os
import subprocess
import sys

import httpx

import carrier
import tenants
from domain import today
from test_automation import creds, login, protect
from test_merch import post

pytest_plugins = ("test_automation",)


def write(c, data, status=200):
    version = c.get("/api/advanced").json()["version"]
    r = c.post("/api/advanced", json={"version": version, "data": data})
    assert r.status_code == status, r.text[:400]
    return r.json()


def test_procurement_and_ta(c):
    order = c.get("/api/data").json()["orders"][1]
    oid = order["id"]
    post(
        c,
        {
            "kind": "BOM",
            "materials": [
                {
                    "category": "Fabric",
                    "item": "Jersey",
                    "supplier": "Mill",
                    "unit": "kg",
                    "consumption": "0.5",
                    "rate": "4",
                }
            ],
        },
        order=oid,
    )
    write(
        c,
        {
            "kind": "Supplier",
            "name": "Mill",
            "contact": "Local vendor",
            "category": "Fabric",
        },
    )
    po = write(
        c,
        {
            "kind": "Purchase order",
            "order": oid,
            "line": 0,
            "reference": "PO-M1",
            "supplier": "Mill",
            "item": "Jersey",
            "unit": "kg",
            "quantity": "50",
            "unit_price": "4",
            "due": today(10),
        },
    )
    write(
        c,
        {
            "kind": "Goods receipt",
            "purchase": po["revision"],
            "reference": "GRN-1",
            "quantity": "30",
            "received": today(),
        },
    )
    write(
        c,
        {
            "kind": "Goods receipt",
            "purchase": po["revision"],
            "reference": "GRN-2",
            "quantity": "21",
            "received": today(),
        },
        422,
    )
    reserve = write(
        c,
        {
            "kind": "Stock reservation",
            "order": oid,
            "line": 0,
            "purchase": po["revision"],
            "quantity": "20",
        },
    )
    write(
        c,
        {
            "kind": "Stock reservation",
            "order": oid,
            "line": 0,
            "purchase": po["revision"],
            "quantity": "11",
        },
        422,
    )
    write(
        c,
        {
            "kind": "Material issue",
            "reservation": reserve["revision"],
            "quantity": "10",
            "event_date": today(),
        },
    )
    write(
        c,
        {
            "kind": "Release reservation",
            "reservation": reserve["revision"],
            "quantity": "5",
            "event_date": today(),
        },
    )
    stock = c.get("/api/advanced").json()["stock"][0]
    avail = c.post("/api/merch/read", json={"order": oid}).json()["availability"]
    assert len(avail) == 1 and float(avail[0]["available"]) == 15
    assert (
        float(stock["on_hand"]),
        float(stock["reserved"]),
        float(stock["available"]),
    ) == (20, 5, 15)
    revision = c.get("/api/data").json()["revision"]
    m1 = write(
        c,
        {
            "kind": "Milestone",
            "order": oid,
            "line": 0,
            "code": "fabric",
            "title": "Fabric approval",
            "owner": "Lia",
            "start": today(),
            "due": today(2),
        },
    )
    work = c.get("/api/work").json()
    assert work["revision"] != revision
    assert any(r.get("advanced") == m1["revision"] for r in work["calendar"])
    assert any(r.get("advanced") == m1["revision"] for r in work["tasks"])
    m2 = write(
        c,
        {
            "kind": "Milestone",
            "order": oid,
            "line": 0,
            "code": "pp",
            "title": "PP sample",
            "owner": "Lia",
            "start": today(2),
            "due": today(4),
            "predecessors": "fabric",
        },
    )
    write(
        c,
        {
            "kind": "Milestone update",
            "order": oid,
            "line": 0,
            "milestone": m2["revision"],
            "status": "Complete",
            "event_date": today(),
            "notes": "Done",
        },
        422,
    )
    write(
        c,
        {
            "kind": "Milestone update",
            "order": oid,
            "line": 0,
            "milestone": m1["revision"],
            "status": "Complete",
            "event_date": today(),
            "notes": "Done",
        },
    )
    write(
        c,
        {
            "kind": "Daily production",
            "order": oid,
            "line": 0,
            "stage": "Sewing",
            "event_date": today(),
            "target": 200,
            "actual": 168,
        },
    )
    fresh = next(r for r in c.get("/api/data").json()["orders"] if r["id"] == oid)
    assert (
        fresh["lines"][0]["counts"]["Sewing"]
        == order["lines"][0]["counts"]["Sewing"] + 80
    )
    daily = next(
        r
        for r in c.get("/api/advanced").json()["rows"]
        if r["kind"] == "Daily production"
    )
    assert daily["actual"] == 168 and daily["variance"] == -32
    assert next(
        r
        for r in c.get("/api/work").json()["calendar"]
        if r.get("advanced") == m1["revision"]
    )["done"]
    result = c.get("/api/bi").json()
    assert any(r["order"] == oid for r in result["lines"])
    assert all(r["critical"] for r in result["schedule"])
    answer = c.post("/api/copilot", json={"question": "Which orders at risk?"}).json()
    assert answer["intent"] == "risk" and answer["mode"] == "Local intent matching"
    assert (
        c.post("/api/copilot", json={"question": "Please delete orders"}).json()[
            "intent"
        ]
        == "unsupported"
    )
    assert c.get("/api/data").is_success


def test_portal_boundary_and_review(c):
    orders = c.get("/api/data").json()["orders"]
    order = orders[1]
    # Provision protected demo accounts, not real external accounts.
    protect(c)
    partner = {
        "login": "buyer-test",
        "role": "Buyer",
        "partner": order["buyer"],
        "name": "Buyer contact",
        "password": "dummy-buyer-12345",
    }
    r = c.post("/api/portal/admin", json=partner)
    assert r.is_success, r.text
    factory = {
        "login": "factory-test",
        "role": "Factory",
        "partner": order["factory"],
        "name": "Factory contact",
        "password": "dummy-factory-12345",
    }
    r = c.post("/api/portal/admin", json=factory)
    assert r.is_success, r.text
    assert (
        c.post(
            "/api/portal/login", json={"login": "buyer-test", "password": "wrong"}
        ).status_code
        == 403
    )
    assert c.post(
        "/api/portal/login",
        json={"login": "buyer-test", "password": partner["password"]},
    ).is_success
    assert c.get("/api/data").status_code == 401
    visible = c.get("/api/portal/data").json()["orders"]
    assert all(
        next(o for o in orders if o["id"] == r["id"])["buyer"] == order["buyer"]
        for r in visible
    )
    assert all("buyer" not in r and "factory" not in r for r in visible)
    assert "price" not in str(visible)
    request = {
        "order": order["id"],
        "line": 0,
        "kind": "Production update",
        "stage": "Cutting",
        "count": 1,
        "event_date": today(),
        "notes": "Factory update",
    }
    assert c.post("/api/portal/submit", json=request).status_code == 403
    assert c.post(
        "/api/portal/login",
        json={"login": "factory-test", "password": factory["password"]},
    ).is_success
    assert c.get("/api/portal/admin").status_code == 401
    foreign = next(o for o in orders if o["factory"] != order["factory"])
    assert (
        c.post(
            "/api/portal/submit", json={**request, "order": foreign["id"]}
        ).status_code
        == 403
    )
    qc = {
        "order": order["id"],
        "line": 0,
        "kind": "QC evidence",
        "event_date": today(),
        "notes": "Factory defect evidence",
        "photo": "data:image/jpeg;base64,/9j/",
    }
    submitted = c.post("/api/portal/submit", json=qc)
    assert submitted.is_success, submitted.text
    assert c.get("/api/portal/data").json()["submissions"][0]["status"] == "Pending"
    login(c, "reviewer", creds["reviewer"])
    reviewed = c.post(
        "/api/portal/review",
        json={
            "id": submitted.json()["id"],
            "decision": "Accept",
            "reason": "Evidence reviewed",
        },
    )
    assert reviewed.is_success, reviewed.text
    assert c.get("/api/portal/review").json()[0]["status"] == "Accepted"


def test_carrier_mock_dedup(c, monkeypatch):
    oid = c.get("/api/data").json()["orders"][1]["id"]
    post(
        c,
        {
            "kind": "Booking",
            "quantity": 20,
            "consignment": "TRACK1",
            "forwarder": "Carrier",
            "mode": "Sea",
            "vessel_flight": "SS",
            "booking": "REF123",
            "container": "CONT123",
            "etd": today(),
            "eta": today(10),
        },
        order=oid,
    )
    params = {"order": oid, "line": 0, "consignment": "TRACK1"}
    monkeypatch.delenv("MERCH_CARRIER_EVENTS_URL", raising=False)
    assert c.post("/api/carrier/read", json=params).json()["configured"] is False
    assert c.post("/api/carrier/sync", json=params).status_code == 422
    monkeypatch.setenv("MERCH_CARRIER_EVENTS_URL", "https://carrier.example/events")
    monkeypatch.setenv("MERCH_CARRIER_TOKEN", "fake-token")

    def mock(request):
        assert request.url.params["carrierBookingReference"] == "REF123"
        assert request.headers["Authorization"] == "Bearer fake-token"
        event = {
            "eventID": "e1",
            "eventType": "EQUIPMENT",
            "eventDateTime": "2026-12-25T15:00:00Z",
            "equipmentReference": "CONT123",
            "equipmentEventTypeCode": "LOAD",
            "eventClassifierCode": "ACT",
            "eventLocation": {"locationName": "Port"},
        }
        return httpx.Response(
            200,
            json=[event, {**event, "eventID": "bad", "equipmentReference": "Other"}],
        )

    original = httpx.Client
    monkeypatch.setattr(
        carrier.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(mock), **kwargs),
    )
    answer = c.post("/api/carrier/sync", json=params)
    assert answer.is_success, answer.text
    assert answer.json()["inserted"] == 1 and answer.json()["matched"] == 1
    record = c.post("/api/merch/read", json={"order": oid}).json()
    assert record["carrier"]["TRACK1"]["code"] == "LOAD"
    assert not any(r["kind"] == "Dispatch" for r in record["rows"])
    assert c.post("/api/carrier/sync", json=params).json()["inserted"] == 0
    monkeypatch.setenv(
        "MERCH_CARRIER_PROVIDERS",
        '{"Carrier":{"url":"https://carrier.example/events","token":"fake-token"},"Other":{"url":"https://other.example/events","token":"other-token"}}',
    )
    assert (
        carrier.configuration({"forwarder": "Carrier"})[0]
        == "https://carrier.example/events"
    )
    assert (
        carrier.configuration({"forwarder": "Other"})[0]
        == "https://other.example/events"
    )
    assert carrier.configuration({"forwarder": "Unconfigured"}) is None
    assert c.post("/api/carrier/sync", json=params).json()["inserted"] == 0


def test_tenant_isolation(tmp_path):
    pw = {
        "assistant": "sample-a-123456",
        "reviewer": "sample-r-123456",
        "manager": "sample-m-123456",
    }
    a, ac = tenants.create(tmp_path, "alpha", "Alpha", pw)
    b, bc = tenants.create(tmp_path, "beta", "Beta", pw)
    ea = tenants.workspace_env(a, ac)
    eb = tenants.workspace_env(b, bc)
    assert all(
        ea[k] != eb[k]
        for k in (
            "DATABASE_URL",
            "SESSION_SECRET",
            "ERP_SESSION_COOKIE",
            "ERP_VAULT_KEY",
        )
    )
    script = """import app, vault, store, os
from sqlalchemy import select
store.init()
vault.protect({"assistant":"sample-a-123456","reviewer":"sample-r-123456","manager":"sample-m-123456"})
with store.engine.begin() as c:
    c.execute(store.partners.insert().values(name=os.environ["MERCH_COMPANY_NAME"],kind="Buyer",contact=""))
    print(c.scalar(select(store.partners.c.name)))
store.engine.dispose()
"""
    for env, name in ((ea, "Alpha"), (eb, "Beta")):
        proc = subprocess.run(
            [sys.executable, "-c", script],
            env={
                **os.environ,
                **env,
                "ERP_PASSWORDS": "{}",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
            capture_output=True,
            text=True,
            check=True,
        )
        assert name in proc.stdout
    import sqlite3
    from contextlib import closing

    for folder, name in ((a, "Alpha"), (b, "Beta")):
        with closing(sqlite3.connect(folder / "workspace.db")) as c:
            assert c.execute("SELECT name FROM partners").fetchall() == [(name,)]


def test_portal_buyer_approval_and_factory_progress(c):
    orders = c.get("/api/data").json()["orders"]
    target = None
    for o in orders:
        for idx, l in enumerate(o["lines"]):
            if l["sample"] != "Approved":
                continue
            stages = ["Cutting", "Sewing", "Finishing", "Packing"]
            for i, stage in enumerate(stages):
                limit = (
                    l["confirmed"].get("qty", 0)
                    if i == 0
                    else l["counts"][stages[i - 1]]
                )
                if l["counts"][stage] < limit:
                    target = (o, idx, stage, l["counts"][stage] + 1)
                    break
            if target:
                break
        if target:
            break
    assert target
    o, idx, stage, count = target
    scope = {"order": o["id"], "line": idx}
    req = post(
        c,
        {
            "kind": "Sample request",
            "sample_type": "Fit",
            "round": 1,
            "quantity": 2,
            "factory": o["factory"],
            "due": today(10),
        },
        **scope,
    )
    event = {
        "kind": "Sample update",
        "sample_request": req["revision"],
        "event_date": today(),
    }
    post(c, {**event, "status": "Made"}, **scope)
    post(
        c, {**event, "status": "Sent", "courier": "Courier", "tracking": "ABC"}, **scope
    )
    post(c, {**event, "status": "Received"}, **scope)
    protect(c)
    for role, slug in (("Buyer", "buyer-app"), ("Factory", "factory-app")):
        result = c.post(
            "/api/portal/admin",
            json={
                "login": slug,
                "role": role,
                "partner": o[role.lower()],
                "name": slug,
                "password": "demo-portal-password",
            },
        )
        assert result.is_success, result.text
    assert c.post(
        "/api/portal/login",
        json={"login": "buyer-app", "password": "demo-portal-password"},
    ).is_success
    decision = c.post(
        "/api/portal/submit",
        json={
            **scope,
            "kind": "Sample approval",
            "sample_request": req["revision"],
            "decision": "Approved",
            "event_date": today(),
            "notes": "Buyer signed fit",
        },
    )
    assert decision.is_success, decision.text
    assert c.post(
        "/api/portal/login",
        json={"login": "factory-app", "password": "demo-portal-password"},
    ).is_success
    progress = c.post(
        "/api/portal/submit",
        json={
            **scope,
            "kind": "Production update",
            "stage": stage,
            "count": count,
            "event_date": today(),
            "notes": "Verified daily production",
        },
    )
    assert progress.is_success, progress.text
    login(c, "reviewer", creds["reviewer"])
    for sub in (decision, progress):
        r = c.post(
            "/api/portal/review",
            json={
                "id": sub.json()["id"],
                "decision": "Accept",
                "reason": "Source evidence verified",
            },
        )
        assert r.is_success, r.text
    rows = c.post("/api/merch/read", json=scope).json()["rows"]
    assert (
        next(r for r in rows if r["kind"] == "Sample decision")["decision"]
        == "Approved"
    )
    actual = next(x for x in c.get("/api/data").json()["orders"] if x["id"] == o["id"])
    assert actual["lines"][idx]["counts"][stage] == count


def test_lot_warehouse_and_accounting(c):
    from decimal import Decimal

    order = c.get("/api/data").json()["orders"][1]
    oid = order["id"]
    post(
        c,
        {
            "kind": "BOM",
            "materials": [
                {
                    "category": "Fabric",
                    "item": "Knit",
                    "supplier": "Test Mill",
                    "unit": "kg",
                    "consumption": "0.5",
                    "rate": "4",
                }
            ],
        },
        order=oid,
    )
    write(
        c,
        {
            "kind": "Supplier",
            "name": "Test Mill",
            "contact": "Office",
            "category": "Fabric",
        },
    )
    write(c, {"kind": "Warehouse bin", "location": "MAIN/A01", "name": "Fabric rack"})
    po = write(
        c,
        {
            "kind": "Purchase order",
            "order": oid,
            "reference": "TEXT-1",
            "supplier": "Test Mill",
            "item": "Knit",
            "unit": "kg",
            "quantity": "50",
            "unit_price": "4",
            "due": today(9),
        },
    )
    receipt = write(
        c,
        {
            "kind": "Goods receipt",
            "purchase": po["revision"],
            "reference": "GR-1",
            "lot": "DYE-01",
            "bin": "MAIN/RECEIVING",
            "quantity": "30",
            "received": today(),
            "expiry": today(9),
        },
    )
    transfer = {
        "kind": "Bin transfer",
        "receipt": receipt["revision"],
        "from_bin": "MAIN/RECEIVING",
        "to_bin": "MAIN/A01",
        "quantity": "20",
        "reference": "MOVE-1",
    }
    write(c, transfer)
    reservation = write(
        c,
        {
            "kind": "Stock reservation",
            "purchase": po["revision"],
            "order": oid,
            "bin": "MAIN/A01",
            "receipt": receipt["revision"],
            "quantity": "15",
        },
    )
    write(
        c,
        transfer
        | {
            "from_bin": "MAIN/A01",
            "to_bin": "MAIN/RECEIVING",
            "quantity": "6",
            "reference": "MOVE-2",
        },
        422,
    )
    material_issue = write(
        c,
        {
            "kind": "Material issue",
            "reservation": reservation["revision"],
            "event_date": today(),
            "quantity": "5",
        },
    )
    write(
        c,
        {
            "kind": "Release reservation",
            "reservation": reservation["revision"],
            "event_date": today(),
            "quantity": "2",
        },
    )

    login(c, "reviewer")
    material_return = {
        "kind": "Material return",
        "issue": material_issue["revision"],
        "receipt": receipt["revision"],
        "bin": "MAIN/RECEIVING",
        "quantity": "2",
        "reference": "RETURN-1",
        "reason": "Unused material",
    }
    write(c, material_return)
    write(c, material_return | {"reference": "RETURN-2", "quantity": "4"}, 422)
    write(
        c,
        {
            "kind": "Stock adjustment",
            "receipt": receipt["revision"],
            "bin": "MAIN/A01",
            "direction": "Decrease",
            "quantity": "2",
            "reference": "COUNT-1",
            "reason": "Count correction",
        },
    )
    bill = write(
        c,
        {
            "kind": "Supplier bill",
            "receipt": receipt["revision"],
            "reference": "BILL-1",
            "quantity": "24",
            "event_date": today(),
            "due": today(30),
        },
    )
    write(
        c,
        {
            "kind": "Supplier bill",
            "receipt": receipt["revision"],
            "reference": "BILL-2",
            "quantity": "7",
            "event_date": today(),
            "due": today(30),
        },
        422,
    )
    payment = {
        "kind": "Supplier payment",
        "bill": bill["revision"],
        "reference": "PAY-1",
        "amount": "40",
        "event_date": today(),
        "method": "Bank transfer",
    }
    write(c, payment)
    write(c, payment | {"reference": "PAY-2", "amount": "60"}, 422)
    supplier = c.post("/api/merch/read", json={"order": oid}).json()
    assert Decimal(supplier["availability"][0]["available"]) == 17
    assert Decimal(supplier["supplier_bills"][0]["balance"]) == 56
    assert {r["bin"] for r in supplier["lots"]} == {"MAIN/A01", "MAIN/RECEIVING"}
    bi = c.get("/api/bi").json()["accounting"][0]
    assert Decimal(bi["inventory"]) == Decimal(bi["warehouse_value"]) == 100
    assert Decimal(bi["balance_check"]) == Decimal(bi["inventory_difference"]) == 0
    ledger = c.get("/api/ledger").json()
    assert {r["memo"] for r in ledger["journal"]} == {
        "Goods receipt",
        "Material issue",
        "Material return",
        "Stock adjustment",
        "Supplier bill",
        "Supplier payment",
    }
    assert sum(Decimal(r["debit"]) - Decimal(r["credit"]) for r in ledger["trial"]) == 0


def test_general_ledger_posting_and_close(c):
    from decimal import Decimal

    oid = c.get("/api/data").json()["orders"][1]["id"]
    order = c.get("/api/data").json()["orders"][1]
    invoice = {
        "kind": "Financial invoice",
        "invoice_type": "Buyer receivable",
        "reference": "GL-SALE",
        "party": order["buyer"],
        "issued": today(-2),
        "due": today(30),
        "amount": "100",
    }
    login(c, "reviewer")
    record = post(c, invoice, order=oid)
    login(c, "assistant")
    assert (
        c.post(
            "/api/ledger",
            json={
                "data": {"kind": "Close period", "through": today(-1), "memo": "Test"}
            },
        ).status_code
        == 403
    )
    login(c, "reviewer")
    post(
        c,
        {
            "kind": "Settlement",
            "invoice_revision": record["revision"],
            "transaction_ref": "CASH-1",
            "event_date": today(-1),
            "amount": "30",
            "method": "Cash",
        },
        order=oid,
    )
    journal = {
        "kind": "Journal",
        "date": today(-2),
        "currency": "USD",
        "reference": "START-1",
        "memo": "Opening funds",
        "lines": [
            {"account": "1000", "debit": "250"},
            {"account": "3100", "credit": "250"},
        ],
    }
    assert (
        c.post(
            "/api/ledger",
            json={
                "data": journal
                | {
                    "lines": [
                        {"account": "1000", "debit": "249"},
                        {"account": "3100", "credit": "250"},
                    ]
                }
            },
        ).status_code
        == 422
    )
    posted = c.post("/api/ledger", json={"data": journal})
    assert posted.is_success, posted.text
    login(c, "manager")
    locked = c.post(
        "/api/ledger",
        json={
            "data": {
                "kind": "Close period",
                "through": today(-1),
                "memo": "Close reviewed books",
            }
        },
    )
    assert locked.is_success
    login(c, "reviewer")
    post(c, invoice | {"reference": "BACKDATED"}, 422, order=oid)
    assert (
        c.post(
            "/api/ledger", json={"data": journal | {"reference": "BACKDATED-J"}}
        ).status_code
        == 422
    )
    reversal = {
        "kind": "Reverse journal",
        "date": today(),
        "journal": posted.json()["id"],
        "reference": "REV-1",
        "memo": "Fix opening entry",
    }
    assert c.post("/api/ledger", json={"data": reversal}).is_success
    assert (
        c.post(
            "/api/ledger", json={"data": reversal | {"reference": "REV-2"}}
        ).status_code
        == 422
    )
    report = c.get("/api/ledger").json()
    assert report["closed_through"] == today(-1)
    balances = {
        r["account"]: Decimal(r["debit"]) - Decimal(r["credit"])
        for r in report["trial"]
    }
    assert balances["1000"] == 0 and balances["1010"] == 30 and balances["1100"] == 70
    assert Decimal(report["summary"][0]["balance_check"]) == 0
    prior = c.get("/api/ledger", params={"end": today(-1)}).json()
    assert Decimal(prior["summary"][0]["assets"]) == 350


def test_commercial_reversal_reconciles_subledger_and_trial_balance(c):
    from decimal import Decimal

    order = c.get("/api/data").json()["orders"][1]
    scope = {"order": order["id"]}
    login(c, "reviewer")
    invoice = post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Buyer receivable",
            "reference": "CHECK-INV",
            "party": order["buyer"],
            "issued": today(-1),
            "due": today(4),
            "amount": "100",
        },
        **scope,
    )
    original_payment = {
        "kind": "Settlement",
        "invoice_revision": invoice["revision"],
        "transaction_ref": "CHECK-PAY",
        "event_date": today(-1),
        "amount": "80",
        "method": "Bank transfer",
    }
    paid = post(c, original_payment, **scope)
    void = {
        "kind": "Void invoice",
        "target_revision": invoice["revision"],
        "event_date": today(),
        "reference": "VOID-INV",
        "reason": "Duplicate invoice",
    }
    post(c, void, 422, **scope)
    reverse = {
        "kind": "Reverse settlement",
        "target_revision": paid["revision"],
        "event_date": today(),
        "reference": "REV-PAY",
        "reason": "Returned payment",
    }
    post(c, reverse, **scope)
    post(c, reverse | {"reference": "REV-AGAIN"}, 422, **scope)
    assert (
        Decimal(c.post("/api/merch/read", json=scope).json()["finance"]["receivable"])
        == 100
    )
    post(c, void, **scope)
    post(
        c,
        original_payment | {"transaction_ref": "NEW-PAY", "event_date": today()},
        422,
        **scope,
    )
    assert (
        c.post(
            "/api/merch/print", json=scope | {"revision": invoice["revision"]}
        ).status_code
        == 422
    )
    assert (
        Decimal(c.post("/api/merch/read", json=scope).json()["finance"]["receivable"])
        == 0
    )
    assert all(
        Decimal(r["debit"]) == Decimal(r["credit"]) == 0
        for r in c.get("/api/ledger").json()["trial"]
    )
    assert (
        Decimal(
            c.get("/api/ledger", params={"end": today(-1)}).json()["summary"][0][
                "assets"
            ]
        )
        == 100
    )

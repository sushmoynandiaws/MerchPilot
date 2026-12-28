import httpx

from domain import today
from test_advanced import write
from test_automation import login
from test_merch import post, release_docs

pytest_plugins = ("test_automation",)


def test_configured_read_only_bank_feed(c, monkeypatch):
    import finance_ops

    monkeypatch.setenv(
        "MERCH_BANK_FEEDS",
        '{"Test feed":{"url":"https://bank.example/statement","token":"fixture-token","currency":"BDT"}}',
    )
    login(c, "reviewer")

    def response(request):
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer fixture-token"
        return httpx.Response(
            200,
            json=[
                {
                    "transaction_id": "SYNC-1",
                    "date": today(),
                    "amount": "125",
                    "description": "Read-only sample",
                }
            ],
        )

    real = httpx.Client
    monkeypatch.setattr(
        finance_ops.httpx,
        "Client",
        lambda **kw: real(transport=httpx.MockTransport(response), **kw),
    )
    result = c.post(
        "/api/finance-ops", json={"data": {"kind": "Bank sync", "bank": "Test feed"}}
    )
    assert result.is_success and result.json()["imported"] == 1
    assert (
        c.post(
            "/api/finance-ops",
            json={"data": {"kind": "Bank sync", "bank": "Test feed"}},
        ).json()["skipped"]
        == 1
    )
    assert not c.get("/api/ledger").json()["journal"]


def test_fx_tax_bank_credit_and_dispatch_cost(c):
    from decimal import Decimal as D

    oid = c.get("/api/data").json()["orders"][1]["id"]
    order = c.get("/api/data").json()["orders"][1]
    current_day = today()

    def finance(data, status=200):
        response = c.post("/api/finance-ops", json={"data": data})
        assert response.status_code == status, response.text
        return response.json()

    login(c, "manager")
    finance(
        {
            "kind": "FX rate",
            "currency": "USD",
            "base": "BDT",
            "date": current_day,
            "rate": "120",
            "reference": "Test effective rate",
        }
    )
    finance(
        {
            "kind": "Tax rate",
            "code": "TEST",
            "date": current_day,
            "rate": "15",
            "reference": "Test rate",
        }
    )
    login(c, "reviewer")
    scope = {"order": oid}
    invoice = post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Buyer receivable",
            "reference": "TAX-SALE",
            "party": order["buyer"],
            "issued": current_day,
            "due": today(5),
            "amount": "200",
            "tax_code": "TEST",
        },
        **scope,
    )
    assert D(invoice["gross"]) == 230
    settlement = post(
        c,
        {
            "kind": "Settlement",
            "invoice_revision": invoice["revision"],
            "transaction_ref": "BANK-PAY",
            "event_date": current_day,
            "amount": "230",
            "method": "Bank transfer",
        },
        **scope,
    )
    assert D(settlement["remaining"]) == 0
    finance(
        {
            "kind": "FX exchange",
            "date": current_day,
            "sold": "USD",
            "bought": "BDT",
            "sold_amount": "10",
            "bought_amount": "1200",
            "reference": "FX-1",
        }
    )
    data = finance(
        {
            "kind": "Bank import",
            "bank": "Test USD",
            "currency": "USD",
            "csv": f"transaction_id,date,amount,description\nR1,{current_day},230,Invoice collection\nR2,{current_day},-10,FX sold",
        }
    )
    assert data["imported"] == 2
    assert (
        finance(
            {
                "kind": "Bank import",
                "bank": "Test USD",
                "currency": "USD",
                "csv": f"transaction_id,date,amount\nR1,{current_day},230",
            }
        )["skipped"]
        == 1
    )
    ops = c.get("/api/finance-ops?base=BDT&currency=USD").json()
    bank = next(r for r in ops["bank"] if r["transaction_id"] == "R1")
    source = next(
        r["source"] for r in ops["unmatched_books"] if r["reference"] == "BANK-PAY"
    )
    finance({"kind": "Bank match", "transaction": bank["id"], "source": source})
    finance({"kind": "Bank match", "transaction": bank["id"], "source": source}, 422)
    translated = c.get("/api/finance-ops?base=BDT&currency=USD").json()["fx"]
    assert (
        translated["complete"]
        and sum(D(r["net_debit"]) for r in translated["balances"]) == 0
    )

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
        **scope,
    )
    write(
        c,
        {"kind": "Supplier", "name": "Mill", "contact": "Office", "category": "Fabric"},
    )
    purchase = write(
        c,
        {
            "kind": "Purchase order",
            "order": oid,
            "reference": "COST-PO",
            "supplier": "Mill",
            "item": "Jersey",
            "unit": "kg",
            "quantity": "30",
            "unit_price": "4",
            "due": today(5),
        },
    )
    receipt = write(
        c,
        {
            "kind": "Goods receipt",
            "purchase": purchase["revision"],
            "reference": "COST-GRN",
            "quantity": "25",
            "received": current_day,
        },
    )
    bill = write(
        c,
        {
            "kind": "Supplier bill",
            "receipt": receipt["revision"],
            "reference": "COST-BILL",
            "quantity": "25",
            "event_date": current_day,
            "due": today(5),
            "tax_code": "TEST",
        },
    )
    credit = write(
        c,
        {
            "kind": "Supplier credit note",
            "bill": bill["revision"],
            "reference": "COST-CREDIT",
            "amount": "20",
            "event_date": current_day,
            "reason": "Price allowance",
        },
    )
    assert D(credit["gross"]) == 23
    supplier = c.get("/api/advanced").json()["supplier_balances"][0]
    assert D(supplier["balance"]) == 92
    assert c.get("/api/advanced").json()["lots"][0]["on_hand"] == "25"
    reserve = write(
        c,
        {
            "kind": "Stock reservation",
            "order": oid,
            "purchase": purchase["revision"],
            "quantity": "20",
        },
    )
    write(
        c,
        {
            "kind": "Material issue",
            "reservation": reserve["revision"],
            "quantity": "20",
            "event_date": current_day,
        },
    )
    fresh = next(r for r in c.get("/api/data").json()["orders"] if r["id"] == oid)
    r = c.post(
        f"/api/orders/{oid}",
        json={
            "action": "production",
            "stage": "Shipped",
            "line": 0,
            "count": 100,
            "version": fresh["version"],
        },
    )
    assert r.status_code == 422 and "shipment release checklist" in r.text
    post(c, {"kind": "Inspection", "stage": "Final", "plan": "Accounting shipment QA",
        "sample": 50, "rejected": 0, "major_aql": "2.5", "minor_aql": "4",
        "accept_major": 3, "accept_minor": 5, "measurement": "Chest",
        "target": 34, "actual": 34, "tolerance": 1}, **scope)
    post(
        c,
        {
            "kind": "Booking",
            "quantity": 200,
            "consignment": "GL-COST",
            "booking": "GL-COST",
            "forwarder": "Test carrier",
            "mode": "Sea",
            "vessel_flight": "V1",
            "etd": current_day,
            "eta": today(5),
        },
        **scope,
    )
    release_docs(c, oid, 0, "GL-COST")
    post(
        c,
        {"kind": "Dispatch", "consignment": "GL-COST", "departed": current_day},
        **scope,
    )
    summary = next(
        r for r in c.get("/api/bi").json()["accounting"] if r["currency"] == "USD"
    )
    assert D(summary["cogs"]) == 8 and D(summary["wip"]) == 72
    assert D(summary["inventory_difference"]) == 0
    for stage in ("Sewing", "Finishing", "Packing"):
        fresh = next(r for r in c.get("/api/data").json()["orders"] if r["id"] == oid)
        saved = c.post(
            f"/api/orders/{oid}",
            json={
                "action": "production",
                "stage": stage,
                "line": 0,
                "count": 2000,
                "version": fresh["version"],
            },
        )
        assert saved.is_success, saved.text
    post(
        c,
        {
            "kind": "Booking",
            "quantity": 1800,
            "consignment": "GL-FINAL",
            "booking": "GL-FINAL",
            "forwarder": "Test carrier",
            "mode": "Sea",
            "vessel_flight": "V2",
            "etd": current_day,
            "eta": today(5),
        },
        **scope,
    )
    release_docs(c, oid, 0, "GL-FINAL")
    post(
        c,
        {"kind": "Dispatch", "consignment": "GL-FINAL", "departed": current_day},
        **scope,
    )
    final = next(
        r for r in c.get("/api/bi").json()["accounting"] if r["currency"] == "USD"
    )
    assert D(final["cogs"]) == 80 and D(final["wip"]) == 0
    missing = c.get("/api/finance-ops?base=EUR&currency=USD").json()["fx"]
    assert not missing["complete"] and not missing["balances"]
    tax = c.get("/api/finance-ops?base=BDT&currency=USD").json()["tax"][0]
    assert D(tax["output"]) == 30 and D(tax["input"]) == 12 and D(tax["net_tax"]) == 18
    login(c, "manager")
    filing = finance(
        {
            "kind": "Tax filing",
            "start": current_day,
            "end": current_day,
            "currency": "USD",
            "reference": "ACK-TEST",
        }
    )
    assert D(filing["net_due"]) == 18
    login(c, "reviewer")
    finance(
        {
            "kind": "Tax payment",
            "filing": filing["id"],
            "date": current_day,
            "amount": "7",
            "reference": "REMIT-TEST",
        }
    )
    post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Buyer receivable",
            "reference": "POST-FILING",
            "party": order["buyer"],
            "issued": current_day,
            "due": today(5),
            "amount": "5",
            "tax_code": "TEST",
        },
        422,
        **scope,
    )
    assert (
        D(c.get("/api/finance-ops?currency=USD").json()["filings"][0]["balance"]) == 11
    )
    for trial in ("USD", "BDT"):
        assert (
            sum(
                D(r["debit"]) - D(r["credit"])
                for r in c.get("/api/ledger").json()["trial"]
                if r["currency"] == trial
            )
            == 0
        )

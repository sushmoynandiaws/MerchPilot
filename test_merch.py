from domain import today
from test_automation import login

pytest_plugins = ("test_automation",)


def post(c, data, status=200, **scope):
    view = c.post("/api/merch/read", json=scope).json()
    r = c.post(
        "/api/merch/save",
        json=dict(
            scope, revision=len(view["rows"]), version=view["version"], data=data
        ),
    )
    assert r.status_code == status, r.text[:300]
    return r.json()


def test_costing_sourcing(c):
    i = c.post(
        "/api/inquiries",
        json={
            "buyer": "Northline",
            "owner": "Lia",
            "style": "Top",
            "color": "Red",
            "qty": 100,
            "currency": "USD",
            "spec": "Pocket",
            "stage": "Inquiry",
            "due": today(),
        },
    ).json()["id"]
    post(
        c,
        {
            "kind": "Capacity",
            "factory": "Delta Knits",
            "specialization": "Tee",
            "certificates": "Audit",
            "expiry": today(90),
            "rating": 4,
            "start": today(),
            "end": today(30),
            "capacity": 500,
            "attachment": "data:application/pdf;base64,JVBERi0xLjQKJSVFT0Y=",
        },
    )
    post(
        c,
        {
            "kind": "Quotation",
            "factory": "Delta Knits",
            "price": 5,
            "delivery": today(20),
        },
        inquiry=i,
    )
    award = {"kind": "Select quote", "quotation": 1}
    post(c, award, 403, inquiry=i)
    login(c, "reviewer")
    post(c, award, inquiry=i)
    assert c.get("/api/work").json()["inquiries"][0]["factory"] == "Delta Knits"
    mat = {
        "category": "Fabric",
        "item": "Jersey",
        "supplier": "Mill",
        "unit": "kg",
        "consumption": "0.5",
        "waste_pct": 10,
        "rate": 4,
        "available": 35,
    }
    b = post(c, {"kind": "BOM", "materials": [mat]}, inquiry=i)
    assert float(b["requirements"][0]["shortage"]) == 20
    result = post(
        c,
        {"kind": "Costing", "cm": "1.8", "margin_pct": 15, "commission_pct": 5},
        inquiry=i,
    )
    assert result["FOB"] == "5.0000"
    assert result["yarn"] == "0"
    post(c, {"kind": "Costing", "margin_pct": 100}, 422, inquiry=i)
    login(c, "manager")
    post(c, {"kind": "Costing"}, 403, inquiry=i)


def test_hold_and_partial(c):
    qc = {
        "kind": "Inspection",
        "stage": "Final",
        "plan": "Buyer plan",
        "sample": 50,
        "rejected": 1,
        "critical": 1,
        "major_aql": 2.5,
        "minor_aql": 4,
        "accept_major": 3,
        "accept_minor": 5,
        "measurement": "Chest",
        "target": 34,
        "actual": 34,
        "tolerance": 1,
        "defects": "Hole",
        "corrective_action": "Replace",
        "responsible": "Lia",
        "due": today(),
    }
    assert post(c, qc, order=2)["result"] == "Fail"

    def legacy():
        view = c.post("/api/merch/read", json={"order": 2}).json()
        return c.post(
            "/api/orders/2",
            json={
                "action": "production",
                "stage": "Shipped",
                "version": view["version"],
                "count": 180,
            },
        )

    assert "QC hold" in legacy().text
    w = c.get("/api/work").json()
    hold = next(t for t in w["tasks"] if t.get("key") == "qc")
    assert hold["owner"] == "Lia" and hold["next"] == "Replace"
    plan = [x for x in w["calendar"] if x["oid"] == 2]
    assert not next(x["done"] for x in plan if x["stage"] == "Inspection")
    assert (
        "QC hold"
        in c.post(
            "/api/plan",
            json={
                "oid": 2,
                "line": 0,
                "version": 1,
                "owner": "Lia",
                "inspected": True,
                "note": "Manual override",
                "dates": {x["stage"]: x["due"] for x in plan},
            },
        ).text
    )
    for name in ["A", "B"]:
        post(
            c,
            {
                "kind": "Booking",
                "quantity": 90,
                "consignment": name,
                "forwarder": "Port",
                "mode": "Sea",
                "vessel_flight": "SS",
                "booking": name,
                "etd": today(),
                "eta": today(10),
            },
            order=2,
        )
    post(
        c,
        {
            "kind": "Tracking",
            "consignment": "A",
            "location": "Port",
            "status": "Delayed",
            "eta": today(-1),
        },
        422,
        order=2,
    )
    ship = {"kind": "Dispatch", "consignment": "A", "departed": today()}
    post(c, ship, 422, order=2)
    qc.update(critical=0, rejected=0)
    post(c, qc, 403, order=2)
    login(c, "reviewer")
    post(c, qc, order=2)
    w = c.get("/api/work").json()
    assert not any(t.get("key") == "qc" for t in w["tasks"])
    assert next(
        x["done"] for x in w["calendar"] if x["stage"] == "Inspection" and x["oid"] == 2
    )
    assert "Shipment Management" in legacy().text
    post(
        c,
        {"kind": "Cancel booking", "consignment": "B", "reason": "Rebooked route"},
        order=2,
    )
    post(c, {"kind": "Dispatch", "consignment": "B", "departed": today()}, 422, order=2)
    post(c, ship, order=2)
    post(c, ship, 422, order=2)
    replacement = next(
        r
        for r in c.post("/api/merch/read", json={"order": 2}).json()["rows"]
        if r["kind"] == "Booking" and r["consignment"] == "B"
    )
    post(
        c,
        {k: v for k, v in replacement.items() if k not in {"revision", "by", "at"}}
        | {"consignment": "C", "booking": "Replacement"},
        order=2,
    )
    post(c, dict(ship, consignment="C"), order=2)
    post(
        c,
        {
            "kind": "Delivery",
            "consignment": "A",
            "received": today(),
            "confirmed_by": "Buyer",
            "proof": "Signed",
        },
        order=2,
    )
    assert (
        c.get("/api/data").json()["orders"][1]["lines"][0]["counts"]["Shipped"] == 180
    )


def test_phase1_tech_samples_conversion(c):
    inquiry = {
        "buyer": "Northline",
        "owner": "Lia",
        "style": "Top",
        "color": "Red",
        "qty": 100,
        "currency": "USD",
        "spec": "Pocket",
        "stage": "Quotation",
        "factory": "Delta Knits",
        "due": today(),
        "delivery": today(30),
        "quote": "4.2",
        "agreed": "5",
    }
    r = c.post("/api/inquiries", json=inquiry)
    assert r.is_success, r.text
    i = r.json()["id"]
    scope = {"inquiry": i}
    pack = post(
        c,
        {
            "kind": "Tech pack",
            "title": "Polo",
            "season": "SS",
            "garment_type": "Knit",
            "fabric": "Cotton",
            "gsm": 180,
            "colorway": "Red",
            "sizes": "M,L",
            "construction": "Overlock seams",
            "care": "30 degrees",
            "measurements": [
                {
                    "point": "Chest",
                    "size": "M",
                    "unit": "cm",
                    "target": 50,
                    "tolerance": 1,
                }
            ],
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
    approval = {
        "kind": "Approve tech pack",
        "tech_revision": pack["revision"],
        "evidence": "Signed tech pack",
    }
    post(c, approval, 403, **scope)
    login(c, "reviewer")
    post(c, approval, **scope)
    bom = post(c, {"kind": "Generate BOM", "tech_revision": pack["revision"]}, **scope)
    assert bom["kind"] == "BOM" and bom["tech_revision"] == pack["revision"]
    assert float(bom["materials_cost"]) == 2
    req = post(
        c,
        {
            "kind": "Sample request",
            "sample_type": "PP",
            "round": 1,
            "tech_revision": pack["revision"],
            "quantity": 2,
            "factory": "Delta Knits",
            "due": today(5),
        },
        **scope,
    )
    event = {
        "kind": "Sample update",
        "sample_request": req["revision"],
        "event_date": today(),
    }
    post(c, {**event, "status": "Received"}, 422, **scope)
    post(c, {**event, "status": "Made"}, **scope)
    post(
        c,
        {**event, "status": "Sent", "courier": "DHL", "tracking": "SAMPLE-123"},
        **scope,
    )
    post(c, {**event, "status": "Received"}, **scope)
    post(
        c,
        {
            "kind": "Sample decision",
            "sample_request": req["revision"],
            "decision": "Approved",
            "event_date": today(),
            "feedback": "Buyer sign-off",
        },
        **scope,
    )
    pi = post(
        c,
        {
            "kind": "Proforma invoice",
            "reference": "PI-001",
            "issued": today(),
            "valid_until": today(10),
            "quantity": 100,
            "unit_price": "5",
            "payment_terms": "LC",
            "incoterm": "FOB",
        },
        **scope,
    )
    assert pi["amount"] == "500.0000"
    assert c.post(
        "/api/merch/print", json={**scope, "revision": pi["revision"]}
    ).content.startswith(b"%PDF-")
    ver = c.post("/api/merch/read", json=scope).json()["version"]
    converted = c.post(
        f"/api/inquiries/{i}/convert",
        json={"version": ver, "ref": "PHASE1-PO", "date": today(), "proof": "Signed"},
    )
    assert converted.is_success, converted.text
    o = converted.json()["id"]
    after = c.post("/api/merch/read", json={"order": o}).json()["rows"]
    assert after[-1]["source_inquiry"] == i and after[-1]["reference"] == "PI-001"
    post(
        c,
        {
            "kind": "Release production",
            "sample_request": req["revision"],
            "evidence": "PP approval verified",
        },
        order=o,
    )
    order = next(x for x in c.get("/api/data").json()["orders"] if x["id"] == o)
    assert order["lines"][0]["sample"] == "Approved"
    revise = {
        k: pack[k]
        for k in (
            "kind",
            "title",
            "season",
            "garment_type",
            "fabric",
            "gsm",
            "colorway",
            "sizes",
            "construction",
            "care",
            "measurements",
            "materials",
            "attachment",
            "photo",
        )
    }
    revise["gsm"] = 190
    v2 = post(c, revise, order=o)
    state = next(x for x in c.get("/api/data").json()["orders"] if x["id"] == o)[
        "lines"
    ][0]
    assert "current approved PP sample" in state["productionHold"]
    assert any(r["key"] == "pp" for r in state["issues"])
    assert c.post("/api/merch/read", json={"order": o}).json()["current_bom"] is None
    post(c, {"kind": "Costing", "cm": "1"}, 422, order=o)
    post(
        c,
        {
            "kind": "Approve tech pack",
            "tech_revision": v2["revision"],
            "evidence": "Revised approval",
        },
        order=o,
    )
    post(c, {"kind": "Generate BOM", "tech_revision": v2["revision"]}, order=o)
    assert post(c, {"kind": "Costing", "cm": "1"}, order=o)["unit_cost"] == "3.0000"
    view = c.post("/api/merch/read", json={"order": o}).json()
    assert view["current_bom"] and view["current_cost"]
    assert any(
        r.get("oid") == o and r.get("key") == "pp"
        for r in c.get("/api/work").json()["tasks"]
    )


def test_phase1_finance(c):
    order = c.get("/api/data").json()["orders"][1]
    scope = {"order": order["id"]}
    login(c, "reviewer")
    credit = post(
        c,
        {
            "kind": "Letter of credit",
            "reference": "LC-9",
            "lc_type": "Master",
            "bank": "Local bank",
            "issued": today(-5),
            "last_shipment": today(20),
            "expiry": today(30),
            "amount": "5000",
        },
        **scope,
    )
    amend = {
        "kind": "LC amendment",
        "lc_revision": credit["revision"],
        "amendment_ref": "A1",
        "issued": today(),
        "last_shipment": today(30),
        "expiry": today(40),
        "amount": "6000",
        "reason": "Shipment extension",
    }
    post(c, amend, **scope)
    post(c, amend, 422, **scope)
    invoice = {
        "kind": "Financial invoice",
        "invoice_type": "Buyer receivable",
        "reference": "INV-1",
        "party": order["buyer"],
        "issued": today(-10),
        "due": today(-1),
        "amount": "1000",
    }
    inv = post(c, invoice, **scope)
    post(c, invoice, 422, **scope)
    post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Factory payable",
            "reference": "F-1",
            "party": order["factory"],
            "issued": today(-2),
            "due": today(10),
            "amount": "600",
        },
        **scope,
    )
    settlement = {
        "kind": "Settlement",
        "invoice_revision": inv["revision"],
        "transaction_ref": "BANK-1",
        "event_date": today(),
        "amount": "250",
        "method": "Bank transfer",
    }
    post(c, settlement, **scope)
    post(c, {**settlement, "transaction_ref": "BANK-2", "amount": "751"}, 422, **scope)
    f = c.post("/api/merch/read", json=scope).json()["finance"]
    assert f["receivable"] == "750.0000" and f["overdue_receivable"] == "750.0000"
    assert f["aging"]["1-30 days"] == "750.0000"
    assert f["payable"] == "600.0000" and f["invoiced_contribution"] == "400.0000"
    pdf = c.post("/api/merch/print", json={**scope, "revision": inv["revision"]})
    assert (
        pdf.content.startswith(b"%PDF-")
        and pdf.headers["content-type"] == "application/pdf"
    )



def test_po_7801_factory_split(c):
    import mail_sync
    import portal
    import store

    def order():
        return next(
            o for o in c.get("/api/data").json()["orders"] if o["ref"] == "PO-7801"
        )

    oid = order()["id"]
    today_value = today()
    target = order()["lines"][0]["target"]
    alpha, beta = "Delta Knits", "Meghna Apparel"
    shares = [
        {"factory": alpha, "qty": 700, "sizes": {"S": 140, "M": 420, "L": 140}},
        {"factory": beta, "qty": 500, "sizes": {"S": 100, "M": 300, "L": 100}},
    ]
    payload = {
        "version": order()["version"],
        "line": 0,
        "reason": "Buyer revised PO to 1200. Assign 700 and 500.",
        "allocations": shares,
    }

    def split(data):
        return c.post(f"/api/orders/{oid}/factory-split", json=data)

    assert split(payload).status_code == 403
    login(c, "reviewer")
    wrong_size = shares[0] | {"sizes": {"S": 139, "M": 421, "L": 140}}
    assert split(payload | {"allocations": [wrong_size, shares[1]]}).status_code == 422
    assert split(payload).is_success
    assert split(payload).status_code == 409

    lines = order()["lines"]
    assert [line["buyer"]["qty"] for line in lines] == [700, 500]
    assert [line["supplier"].get("qty") for line in lines] == [None, None]
    assert all(line["poBuyer"]["qty"] == 1200 for line in lines)
    assert all(line["docs"][0]["values"]["qty"] == 1000 for line in lines)

    def change(index, action, **values):
        return c.post(
            f"/api/orders/{oid}",
            json={"action": action, "version": order()["version"], "line": index, **values},
        )

    def record(index, qty, kind="Supplier"):
        s = shares[index]["sizes"]
        res = change(index, "document", kind=kind,
                     values={"qty": qty, "delivery": target, **({"sizes": s} if qty == shares[index]["qty"] else {})},
                     text=f"Written confirmation of {qty} pcs")
        assert res.is_success, res.text

    record(0, 700)
    record(1, 400)
    w = c.get("/api/work").json()
    gap = next(t for t in w["tasks"] if (t.get("oid"), t.get("line"), t["key"]) == (oid, 1, "qty"))
    assert gap["factory"] == beta and "100 pcs short" in gap["detail"]
    assert order()["lines"][0]["supplier"]["qty"] == 700

    def approve(index):
        line = order()["lines"][index]
        res = change(index, "approve", fields=line["eligible"], reason="Verified factory commitment")
        assert res.is_success, res.text

    approve(0)
    record(1, 500)
    approve(1)
    assert not any(
        (task.get("oid"), task.get("line"), task["key"]) == (oid, 1, "qty")
        for task in c.get("/api/work").json()["tasks"]
    )

    with store.engine.connect() as db:
        o = order()
        match = mail_sync.source_match(
            "PO-7801 confirmed 500 pcs", "factory2@example.test", [o], store.partner_rows(db)
        )
        assert (match["kind"], match["line"]) == ("Supplier", 1)
        assert [line["line"] for line in portal.public_order(db, {"role": "Factory", "partner": beta}, o)["lines"]] == [1]

    for index, qty in enumerate((700, 500)):
        while order()["lines"][index]["sample"] != "Approved":
            stage = order()["lines"][index]["nextStages"][0]
            res = change(index, "sample", stage=stage, reason="Sample checked")
            assert res.is_success, res.text
        for stage in ("Cutting", "Sewing", "Finishing", "Packing"):
            res = change(index, "production", stage=stage, count=qty)
            assert res.is_success, res.text

    qc = {
        "kind": "Inspection", "stage": "Final", "plan": "Buyer plan",
        "sample": 50, "rejected": 1, "critical": 1, "major_aql": 2.5,
        "minor_aql": 4, "accept_major": 3, "accept_minor": 5,
        "measurement": "Chest", "target": 34, "actual": 34, "tolerance": 1,
        "defects": "Hole", "corrective_action": "Replace", "responsible": "Lia",
        "due": today_value,
    }
    passing = qc | {"critical": 0, "rejected": 0}
    assert post(c, qc, order=oid, line=1)["result"] == "Fail"
    assert post(c, passing, order=oid, line=0)["result"] == "Pass"
    for index, qty in enumerate((700, 500)):
        post(c, {
            "kind": "Booking", "quantity": qty, "consignment": f"PO-7801-{index}",
            "forwarder": "Test", "mode": "Sea", "vessel_flight": "Test",
            "booking": f"Booking-{index}", "etd": today_value, "eta": today(10),
        }, order=oid, line=index)

    def dispatch(index, status):
        return post(c, {"kind": "Dispatch", "consignment": f"PO-7801-{index}", "departed": today_value},
                    status, order=oid, line=index)

    dispatch(1, 422)
    dispatch(0, 200)
    assert [line["counts"]["Shipped"] for line in order()["lines"]] == [700, 0]

    def report(view, fmt="json"):
        res = c.post("/api/report", json={"ids": [oid], "end": today_value, "view": view, "format": fmt})
        assert res.is_success, res.text
        return res

    monitoring = report("Monitoring").json()
    assert monitoring["links"] == [[oid, 0], [oid, 1]]
    assert [row["Buyer PO qty"] for row in monitoring["rows"]] == [1200, "-"]
    assert [row["Shipped"] for row in monitoring["rows"]] == [700, 0]
    assert any(row["Factory"] == beta and row["Action"] == "QC hold" for row in report("Follow-ups").json()["rows"])
    assert "Meghna Apparel" in report("Monitoring", "csv").text

    post(c, passing, order=oid, line=1)
    dispatch(1, 200)
    assert sum(row["Shipped"] for row in report("Production movements").json()["rows"]) == 1200

    res = change(0, "document", kind="Buyer", text="Increase to 1300 pcs, update size M.",
                 values={"qty": 1300, "sizes": {"S": 240, "M": 820, "L": 240}})
    assert res.is_success, res.text
    assert all(
        line["poBuyer"]["qty"] == 1300 and any(issue["key"] == "allocation" for issue in line["issues"])
        for line in order()["lines"]
    )
    assert split(payload | {
        "version": order()["version"],
        "allocations": [shares[0], shares[1] | {"qty": 600, "sizes": {"S": 100, "M": 400, "L": 100}}],
    }).status_code == 422

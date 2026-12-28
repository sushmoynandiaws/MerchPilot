from decimal import Decimal

from domain import today
from test_advanced import write
from test_automation import login
from test_merch import post

pytest_plugins = ("test_automation",)


def test_po_7801_fabric_qc_and_shade_availability(c):
    def order():
        return next(
            o for o in c.get("/api/data").json()["orders"] if o["ref"] == "PO-7801"
        )

    def advanced():
        return c.get("/api/advanced").json()

    o = order()
    oid = o["id"]
    day = today()
    login(c, "reviewer")
    assert c.post(
        f"/api/orders/{oid}/factory-split",
        json={
            "version": o["version"],
            "line": 0,
            "reason": "Track fabrics by factory allocation",
            "allocations": [
                {
                    "factory": o["factory"],
                    "qty": 700,
                    "sizes": {"S": 140, "M": 420, "L": 140},
                },
                {
                    "factory": "Meghna Apparel",
                    "qty": 500,
                    "sizes": {"S": 100, "M": 300, "L": 100},
                },
            ],
        },
    ).is_success

    for index, qty in enumerate((700, 500)):
        o = order()
        response = c.post(
            f"/api/orders/{oid}",
            json={
                "line": index,
                "version": o["version"],
                "action": "document",
                "kind": "Supplier",
                "values": {
                    "qty": qty,
                    "delivery": o["lines"][index]["buyer"]["delivery"],
                },
                "text": f"Factory confirms {qty} pcs.",
            },
        )
        assert response.is_success, response.text
        o = order()
        response = c.post(
            f"/api/orders/{oid}",
            json={
                "line": index,
                "version": o["version"],
                "action": "approve",
                "fields": o["lines"][index]["eligible"],
                "reason": "Supplier confirmation verified",
            },
        )
        assert response.is_success, response.text
        post(
            c,
            {
                "kind": "BOM",
                "materials": [
                    {
                        "category": "Fabric",
                        "item": "Cotton rib",
                        "supplier": "QA Fabric",
                        "unit": "m",
                        "consumption": "0.6",
                        "rate": "1.25",
                    }
                ],
            },
            order=oid,
            line=index,
        )

    write(
        c,
        {
            "kind": "Supplier",
            "name": "QA Fabric",
            "contact": "Mill desk",
            "category": "Fabric",
        },
    )
    write(
        c,
        {
            "kind": "Warehouse bin",
            "location": "FABRIC/CUT",
            "name": "Fabric cutting store",
        },
    )

    def purchase(line, qty):
        return write(
            c,
            {
                "kind": "Purchase order",
                "order": oid,
                "line": line,
                "reference": f"PO-7801-FAB-{line}",
                "supplier": "QA Fabric",
                "item": "Cotton rib",
                "unit": "m",
                "quantity": qty,
                "unit_price": "1.25",
                "due": day,
                "track_rolls": True,
            },
        )["revision"]

    buy_a, buy_b = purchase(0, 300), purchase(1, 100)

    def roll(purchase, index, shade, status=200):
        return write(
            c,
            {
                "kind": "Goods receipt",
                "purchase": purchase,
                "reference": "DL-7801-FAB",
                "received": day,
                "quantity": "100",
                "lot": "Mill-01",
                "roll_id": "R7801-" + index,
                "barcode": "MP7801-" + index,
                "shade_lot": shade,
                "length_m": "100",
                "width_cm": "150",
            },
            status,
        )

    assert (
        "roll ID"
        in write(
            c,
            {
                "kind": "Goods receipt",
                "purchase": buy_a,
                "reference": "DL-MISSING",
                "received": day,
                "quantity": "1",
            },
            422,
        )["detail"]
    )
    a = roll(buy_a, "A", "org-01")["revision"]
    b = roll(buy_a, "B", "ORG-01")["revision"]
    pending = roll(buy_a, "P", "ORG-02")["revision"]
    good_b = roll(buy_b, "C", "ORG-02")["revision"]
    assert "already exists" in roll(buy_a, "A", "ORG-02", 422)["detail"]

    def reserve(line, barcode, quantity, status=200):
        return write(
            c,
            {
                "kind": "Stock reservation",
                "order": oid,
                "line": line,
                "purchase": (buy_a, buy_b)[line],
                "roll_barcode": barcode,
                "quantity": quantity,
            },
            status,
        )

    def inspect(receipt, grade4, *, manual_hold=False, status=200):
        return write(
            c,
            {
                "kind": "Fabric roll QC",
                "receipt": receipt,
                "event_date": day,
                "inspected_m": "100",
                "yards_4_points": grade4,
                "max_points_per_100_sq_yd": "40",
                "manual_hold": manual_hold,
                "notes": "Fabric review for PO-7801",
            },
            status,
        )

    assert all(
        row["available"] == "0" and row["qc_status"] == "Pending"
        for row in advanced()["lots"]
    )
    assert "Pending" in reserve(0, "MP7801-P", 20, 422)["detail"]
    assert "once" in inspect(a, 111, status=422)["detail"]
    assert inspect(a, 10)["points_per_100_sq_yd"] == "22.30"
    assert inspect(b, 40)["result"] == "Hold"
    assert inspect(good_b, 0)["result"] == "Pass"
    assert "Hold" in reserve(0, "MP7801-B", 20, 422)["detail"]
    alloc_a = reserve(0, "MP7801-A", 60)
    alloc_b = reserve(1, "MP7801-C", 40)
    assert (
        alloc_a["allocations"][0]["receipt"] == a and alloc_a["shade_lot"] == "ORG-01"
    )
    assert (
        alloc_b["allocations"][0]["receipt"] == good_b
        and alloc_b["shade_lot"] == "ORG-02"
    )
    assert reserve(0, "MP7801-C", 10, 422)["detail"]

    def bom(index):
        return c.post("/api/merch/read", json={"order": oid, "line": index}).json()

    for index, shade, available in ((0, "ORG-01", 40), (1, "ORG-02", 60)):
        state = bom(index)
        assert state["availability"][0]["shade_lot"] == shade
        assert Decimal(state["availability"][0]["available"]) == available
        assert (
            next(lot for lot in state["lots"] if lot["receipt"] == b)["allocatable"]
            == "0"
        )
    assert Decimal(advanced()["stock"][0]["qc_unavailable"]) == 200
    pdf = c.get(f"/api/warehouse/roll-label/{a}")
    assert pdf.is_success and pdf.content.startswith(b"%PDF")

    assert inspect(a, 0, manual_hold=True)["result"] == "Hold"
    assert Decimal(bom(0)["availability"][0]["available"]) == 0
    issue = {
        "kind": "Material issue",
        "reservation": alloc_a["revision"],
        "quantity": "10",
        "event_date": day,
    }
    assert "QC-held" in write(c, issue, 422)["detail"]
    write(c, issue | {"kind": "Release reservation", "quantity": "60"})
    assert inspect(a, 0)["result"] == "Pass"
    write(
        c,
        {
            "kind": "Bin transfer",
            "receipt": a,
            "from_bin": "MAIN/RECEIVING",
            "to_bin": "FABRIC/CUT",
            "quantity": 100,
            "reference": "MOVE-7801",
        },
    )
    assert reserve(0, "MP7801-A", 30)["allocations"][0]["bin"] == "FABRIC/CUT"
    rows = advanced()["lots"]
    assert (
        next(row for row in rows if row["receipt"] == pending)["qc_status"] == "Pending"
    )
    assert Decimal(next(row for row in rows if row["receipt"] == a)["available"]) == 70

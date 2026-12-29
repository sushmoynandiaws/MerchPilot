from domain import today
from test_advanced import write
from test_erp import sign
from test_floor import change, order, post, prepare
from test_merch import post as merchandising

pytest_plugins = ("test_erp",)


def stage_roll(c, purchase, name, shade):
    day = today()
    roll = write(
        c,
        {
            "kind": "Goods receipt",
            "purchase": purchase,
            "reference": "Delivery " + name,
            "received": day,
            "quantity": "100",
            "roll_id": name,
            "barcode": "BAR-" + name,
            "shade_lot": shade,
            "length_m": "100",
            "width_cm": "150",
        },
    )["revision"]
    inspect(c, roll)
    reserve = write(
        c,
        {
            "kind": "Stock reservation",
            "purchase": purchase,
            "order": 1,
            "line": 0,
            "roll_barcode": "BAR-" + name,
            "quantity": "80",
        },
    )["revision"]
    issue = write(
        c,
        {
            "kind": "Material issue",
            "reservation": reserve,
            "quantity": "80",
            "event_date": day,
        },
    )["revision"]
    return {"issue": issue, "receipt": roll, "metres": "70"}


def inspect(c, roll, hold=False):
    return write(
        c,
        {
            "kind": "Fabric roll QC",
            "receipt": roll,
            "event_date": today(),
            "inspected_m": "100",
            "max_points_per_100_sq_yd": "40",
            "manual_hold": hold,
            "notes": "Controlled fabric inspection",
        },
    )


def test_po_7801_roll_recall_carton_release_and_dispatch(client):
    c = client
    prepare(c)
    day = today()
    merchandising(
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
                },
            ],
        },
        order=1,
        line=0,
    )
    write(
        c,
        {
            "kind": "Supplier",
            "name": "QA Fabric",
            "contact": "QA",
            "category": "Fabric",
        },
    )
    purchase = write(
        c,
        {
            "kind": "Purchase order",
            "order": 1,
            "line": 0,
            "reference": "FAB-7801",
            "supplier": "QA Fabric",
            "item": "Cotton rib",
            "unit": "m",
            "quantity": 200,
            "unit_price": "1.25",
            "due": day,
            "track_rolls": True,
        },
    )["revision"]
    roll_a = stage_roll(c, purchase, "7801-A", "NAVY-01")
    roll_b = stage_roll(c, purchase, "7801-B", "NAVY-01")
    sign(c, "manager")
    worker = post(
        c,
        "Register operator",
        factory="Delta Knits",
        code="TR-01",
        name="Trace test",
        hourly="75",
        overtime_hourly="150",
    )["id"]
    sign(c, "reviewer")
    plan = {
        "order": 1,
        "line": 0,
        "work_line": "Line 04",
        "size": "M",
        "quantity": 300,
        "target": day,
    }
    job = post(c, "Allocate line", **plan)["id"]
    lay_data = {
        "order": 1,
        "line": 0,
        "reference": "LAY-A",
        "sizes": {"M": 100},
        "rolls": [roll_a],
    }
    post(c, "Cutting lay", 422, **(lay_data | {"rolls": [roll_a | {"metres": "81"}]}))
    lay_a = post(c, "Cutting lay", **lay_data)["id"]
    post(c, "Cutting lay", 422, **(lay_data | {"reference": "LAY-EXCESS"}))
    lay_b = post(
        c,
        "Cutting lay",
        **(lay_data | {"reference": "LAY-B", "sizes": {"M": 200}, "rolls": [roll_b]}),
    )["id"]
    assert len(c.get("/api/factory-floor/rolls?order=1&line=0").json()["rolls"]) == 2
    write(
        c,
        {
            "kind": "Material return",
            "issue": roll_a["issue"],
            "receipt": roll_a["receipt"],
            "bin": "MAIN/RECEIVING",
            "quantity": 11,
            "reference": "RET-1",
            "reason": "Return",
        },
        422,
    )
    post(c, "Create bundle", 422, allocation=job, quantity=100)
    post(c, "Create bundle", 422, allocation=job, quantity=101, lay=lay_a)
    a = post(c, "Create bundle", allocation=job, quantity=100, lay=lay_a)["id"]
    b = post(c, "Create bundle", allocation=job, quantity=200, lay=lay_b)["id"]
    one, two = post(c, "Split bundle", barcode=f"MPB-{a}", moving_pieces=60, note="Trace split")["replacements"]
    post(c, "Merge bundles", 422, barcode=one["barcode"], other=f"MPB-{b}", note="Different shade lot")
    post(c, "Create bundle", 422, allocation=job, quantity=1, lay=lay_a)
    a = post(c, "Merge bundles", barcode=one["barcode"], other=two["barcode"], note="Same lay")["replacements"][0]["id"]
    change(c, "production", 422, stage="Cutting", count=100)
    for bundle in (a, b):
        barcode = f"MPB-{bundle}"
        for stage in ("Cutting", "Sewing", "Finishing", "Packing"):
            if stage == "Finishing":
                post(c, "Bundle QC", barcode=barcode, result="Pass", note="Passed")
            post(
                c,
                "Scan output",
                barcode=barcode,
                stage=stage,
                worker=worker,
                minutes=25,
            )
    assert order(c)["lines"][0]["counts"]["Packing"] == 300
    merchandising(
        c,
        {
            "kind": "Inspection",
            "stage": "Final",
            "plan": "Final",
            "sample": 20,
            "rejected": 0,
            "measurement": "Chest",
            "target": 40,
            "actual": 40,
            "tolerance": 1,
            "major_aql": "2.5",
            "minor_aql": "4",
            "accept_major": 1,
            "accept_minor": 2,
        },
        order=1,
        line=0,
    )

    def book(name):
        row = merchandising(
            c,
            {
                "kind": "Booking",
                "quantity": 100,
                "consignment": name,
                "forwarder": "QA",
                "mode": "Sea",
                "vessel_flight": "Vessel",
                "booking": "BOOK-" + name,
                "etd": day,
                "eta": day,
            },
            order=1,
            line=0,
        )
        return {"order": 1, "line": 0, "booking": row["revision"]}

    def read(scope):
        return c.post("/api/export-docs/read", json=scope).json()

    def save(scope, data, status=200):
        state = read(scope)
        response = c.post(
            "/api/export-docs/save",
            json={
                **scope,
                "version": state["version"],
                "revision": state["revision"],
                "data": data,
            },
        )
        assert response.status_code == status, response.text
        return response.json()

    def dispatch(name, status):
        return merchandising(
            c,
            {"kind": "Dispatch", "consignment": name, "departed": day},
            status,
            order=1,
            line=0,
        )

    mixed, clean = book("MIXED-7801"), book("CLEAN-7801")
    pack = {
        "kind": "Export document pack",
        "invoice_number": "INV-MIXED",
        "issued": day,
        "exporter": "QA",
        "exporter_address": "Dhaka",
        "buyer_address": "London",
        "description": "Cotton polo",
        "origin": "Bangladesh",
        "destination": "UK",
        "trade_term": "FOB Chattogram",
        "contract_reference": "SC-7801",
        "cartons": [
            {
                "first": 1,
                "last": 2,
                "sizes": {"M": 50},
                "net_kg": "10",
                "gross_kg": "11",
            }
        ],
    }
    links = [
        {"carton": 1, "bundle": a, "pieces": 50},
        {"carton": 2, "bundle": b, "pieces": 50},
    ]
    save(mixed, pack, 422)
    save(mixed, pack | {"bundle_links": links[:1]}, 422)
    save(mixed, pack | {"bundle_links": links})
    clean_pack = pack | {
        "invoice_number": "INV-CLEAN",
        "bundle_links": [
            {"carton": 1, "bundle": b, "pieces": 50},
            {"carton": 2, "bundle": b, "pieces": 50},
        ],
    }
    save(
        clean,
        clean_pack | {"bundle_links": [link | {"bundle": a} for link in links]},
        422,
    )
    save(clean, clean_pack)
    release = {"kind": "Shipment release", "note": "Verified cartons"}
    save(mixed, release)
    inspect(c, roll_a["receipt"], hold=True)
    assert [carton["held"] for carton in read(mixed)["trace"]["cartons"]] == [
        True,
        False,
    ]
    assert "hold on cartons 1" in dispatch("MIXED-7801", 422)["detail"]
    result = c.get("/api/factory-floor/impact?query=BAR-7801-A").json()["cartons"]
    assert [
        (row["consignment"], row["number"], row["held"], row["dispatched"])
        for row in result
    ] == [
        ("MIXED-7801", 1, True, False),
    ]
    save(clean, release)
    dispatch("CLEAN-7801", 200)
    inspect(c, roll_a["receipt"])
    assert "sign off" in dispatch("MIXED-7801", 422)["detail"]
    save(mixed, release)
    dispatch("MIXED-7801", 200)
    post(c, "Bundle QC", barcode=f"MPB-{a}", result="Hold", note="Late defect report")
    result = c.get("/api/factory-floor/impact?query=7801-A").json()["cartons"]
    assert [(row["held"], row["dispatched"]) for row in result] == [(True, True)]
    save(mixed, pack | {"bundle_links": [link | {"bundle": b} for link in links]}, 422)
    assert [line["counts"]["Shipped"] for line in order(c)["lines"]] == [200, 0]

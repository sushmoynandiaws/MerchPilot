from decimal import Decimal
from io import BytesIO

from pypdf import PdfReader

from domain import today
from test_erp import sign

pytest_plugins = ("test_erp",)


def post(c, kind, expected_status=200, **data):
    response = c.post("/api/factory-floor", json={"data": {"kind": kind, **data}})
    assert response.status_code == expected_status, response.text
    return response.json()


def order(c):
    return next(o for o in c.get("/api/data").json()["orders"] if o["ref"] == "PO-7801")


def change(c, action, status=200, **values):
    current = order(c)
    response = c.post(
        "/api/orders/1",
        json={
            "version": current["version"],
            "line": 0,
            "action": action,
            **values,
        },
    )
    assert response.status_code == status, response.text


def prepare(c):
    sign(c, "reviewer")
    response = c.post(
        "/api/orders/1/factory-split",
        json={
            "version": order(c)["version"],
            "line": 0,
            "reason": "Split PO-7801 floor test",
            "allocations": [
                {
                    "factory": "Delta Knits",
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
    )
    assert response.is_success, response.text
    change(
        c,
        "document",
        kind="Supplier",
        values={
            "qty": 700,
            "delivery": order(c)["lines"][0]["buyer"]["delivery"],
        },
        text="Factory confirmed 700",
    )
    change(
        c,
        "approve",
        fields=order(c)["lines"][0]["eligible"],
        reason="Approved split terms",
    )
    while order(c)["lines"][0]["sample"] != "Approved":
        change(
            c,
            "sample",
            stage=order(c)["lines"][0]["nextStages"][0],
            reason="PP release",
        )


def test_floor_bundle_scans_sync_po_7801(client):
    c = client
    prepare(c)
    sign(c, "manager")
    worker = post(
        c,
        "Register operator",
        factory="Delta Knits",
        code="OP-01",
        name="Test operator",
        hourly="75",
        overtime_hourly="150",
    )
    foreign = post(
        c,
        "Register operator",
        factory="Meghna Apparel",
        code="OP-02",
        name="Other factory",
        hourly="75",
        overtime_hourly="150",
    )
    sign(c, "reviewer")
    plan = {
        "order": 1,
        "line": 0,
        "work_line": "Sewing 04",
        "size": "M",
        "quantity": 300,
        "target": today(),
    }
    allocation = post(c, "Allocate line", **plan)["id"]
    post(
        c, "Allocate line", 422, **(plan | {"work_line": "Sewing 05", "quantity": 121})
    )
    post(c, "Allocate line", **(plan | {"work_line": "Sewing 05", "quantity": 120}))
    bundle = post(c, "Create bundle", allocation=allocation, quantity=100)
    post(c, "Create bundle", 422, allocation=allocation, quantity=201)
    barcode = f"MPB-{bundle['id']}"
    label = c.get(f"/api/factory-floor/labels/{bundle['id']}")
    assert label.is_success and label.content.startswith(b"%PDF")
    assert barcode in label.headers["Content-Disposition"]
    assert c.get(f"/api/factory-floor/bundles/{barcode}").json() == {"order": 1, "line": 0}
    assert c.get("/api/factory-floor/bundles/INVALID").status_code == 422
    assert c.get("/api/factory-floor/bundles/MPB-999999").status_code == 404
    for stock, dimensions in (("50x30", (141.7323, 85.03937)), ("4x2", (288, 144))):
        preview = c.get(
            f"/api/factory-floor/labels/{bundle['id']}", params={"stock": stock, "preview": "true"}
        )
        assert preview.is_success
        assert preview.headers["Content-Disposition"] == f'inline; filename="{barcode}.pdf"'
        pdf = PdfReader(BytesIO(preview.content))
        page = pdf.pages[0]
        assert len(pdf.pages) == 1
        assert tuple(round(float(value), 3) for value in (page.mediabox.width, page.mediabox.height)) == tuple(
            round(value, 3) for value in dimensions
        )
        assert pdf.viewer_preferences["/PrintScaling"] == "/None"
        assert "PO-7801" in page.extract_text() and barcode in page.extract_text()
    setup = {"barcode": barcode, "worker": worker["id"], "minutes": 25}
    post(c, "Scan output", 422, stage="Sewing", **setup)
    post(c, "Scan output", 422, stage="Cutting", **(setup | {"worker": foreign["id"]}))
    change(c, "production", 422, stage="Cutting", count=100)
    for stage in ("Cutting", "Sewing"):
        post(c, "Scan output", stage=stage, **setup)
        post(c, "Scan output", 422, stage=stage, **setup)
    post(c, "Bundle QC", barcode=barcode, result="Hold", note="Replace faulty labels")
    post(c, "Scan output", 422, stage="Finishing", **setup)
    sign(c, "assistant")
    post(c, "Bundle QC", 403, barcode=barcode, result="Pass", note="Role check")
    sign(c, "reviewer")
    post(c, "Bundle QC", barcode=barcode, result="Pass", note="Corrected")
    for stage in ("Finishing", "Packing"):
        post(c, "Scan output", stage=stage, **setup)
    lines = order(c)["lines"]
    assert lines[0]["counts"] == dict(
        Cutting=100, Sewing=100, Finishing=100, Packing=100, Shipped=0
    )
    assert not any(lines[1]["counts"].values())
    report = c.get("/api/factory-floor", params={"order": 1, "line": 0}).json()
    assert sorted(
        (row["stage"], row["pieces_per_hour"]) for row in report["output"]
    ) == [(stage, 240.0) for stage in ("Cutting", "Finishing", "Packing", "Sewing")]
    assert not report["allocations"][0]["bundles"][0]["next"]


def test_payroll_approval_settlement_reversal_and_rate_privacy(client):
    c = client
    sign(c, "manager")
    worker = post(
        c,
        "Register operator",
        factory="Delta Knits",
        code="WD-01",
        name="Wage test",
        hourly="75",
        overtime_hourly="150",
    )["id"]
    draft = post(
        c,
        "Attendance",
        worker=worker,
        day=today(),
        status="Present",
        regular=480,
        overtime=60,
        note="Signed time card",
    )
    pay = {
        "worker": worker,
        "start": today(),
        "end": today(),
        "posting": today(),
        "allowance": "50",
        "deduction": "100",
        "note": "Reviewed register",
    }
    sign(c, "reviewer")
    post(c, "Post payroll", 422, **pay)
    post(c, "Approve attendance", 403, attendance=draft["id"])
    sign(c, "manager")
    post(c, "Approve attendance", attendance=draft["id"])
    sign(c, "assistant")
    assert not c.get("/api/factory-floor?order=1").json()["attendance"]
    post(c, "Post payroll", 403, **pay)
    sign(c, "reviewer")
    accrual = post(c, "Post payroll", **pay)
    assert [
        Decimal(accrual[key]) for key in ("basic", "overtime_pay", "gross", "net")
    ] == [600, 150, 800, 700]
    post(c, "Post payroll", 422, **pay)
    post(
        c,
        "Attendance",
        422,
        worker=worker,
        day=today(),
        status="Absent",
        regular=0,
        overtime=0,
        note="Blocked after accrual",
    )
    post(
        c,
        "Reverse payroll",
        payroll=accrual["id"],
        posting=today(),
        note="Correct draft",
    )
    replacement = post(c, "Post payroll", **pay)
    post(
        c,
        "Pay payroll",
        payroll=replacement["id"],
        posting=today(),
        note="Recorded bank payout",
    )
    post(
        c,
        "Pay payroll",
        422,
        payroll=replacement["id"],
        posting=today(),
        note="Duplicate",
    )
    post(
        c,
        "Reverse payroll",
        422,
        payroll=replacement["id"],
        posting=today(),
        note="Already paid",
    )
    report = c.get("/api/ledger").json()
    rows = [
        row
        for row in report["journal"]
        if row["reference"] == f"PAY-{replacement['id']}"
    ]
    assert {
        (row["account"], Decimal(row["debit"]), Decimal(row["credit"])) for row in rows
    } == {
        ("5500", 800, 0),
        ("2030", 0, 700),
        ("2040", 0, 100),
        ("2030", 700, 0),
        ("1000", 0, 700),
    }

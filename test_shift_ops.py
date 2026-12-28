from datetime import datetime
from io import BytesIO

from openpyxl import load_workbook

import shift_ops
from domain import today
from test_erp import sign
from test_floor import order, post, prepare

pytest_plugins = ("test_erp",)


def test_po_7801_shift_output_and_rework_feed_the_report(client, monkeypatch):
    c = client
    day = today()
    monkeypatch.setattr(
        shift_ops, "local_now", lambda: datetime.fromisoformat(day + "T18:00")
    )
    prepare(c)
    sign(c, "manager")
    worker = post(
        c,
        "Register operator",
        factory="Delta Knits",
        code="SHIFT-01",
        name="Shift operator",
        hourly="75",
        overtime_hourly="150",
    )["id"]
    sign(c, "reviewer")
    job = post(
        c,
        "Allocate line",
        order=1,
        line=0,
        work_line="Line 04",
        size="M",
        quantity=150,
        target=day,
    )
    plan = {
        "order": 1,
        "line": 0,
        "work_line": "Line 04",
        "stage": "Sewing",
        "name": "Shift A",
        "start": day + "T08:00",
        "end": day + "T16:00",
        "break_minutes": 30,
        "operators": 4,
        "smv": "2",
        "target_efficiency": "80",
    }
    attempt = post(c, "Plan shift", **plan)["id"]
    post(c, "Plan shift", 422, **(plan | {"name": "Overlapping shift"}))
    shift = post(c, "Plan shift", **(plan | {"replace": attempt}))["id"]
    bundle = post(c, "Create bundle", allocation=job["id"], quantity=100)["id"]
    barcode = f"MPB-{bundle}"
    post(c, "Scan output", barcode=barcode, stage="Cutting", worker=worker, minutes=20)
    post(
        c,
        "Scan output",
        422,
        barcode=barcode,
        stage="Sewing",
        worker=worker,
        minutes=200,
    )
    post(
        c,
        "Scan output",
        422,
        barcode=barcode,
        stage="Sewing",
        worker=worker,
        minutes=200,
        shift=attempt,
    )
    post(
        c,
        "Scan output",
        barcode=barcode,
        stage="Sewing",
        worker=worker,
        minutes=200,
        shift=shift,
    )
    post(
        c,
        "Scan output",
        422,
        barcode=barcode,
        stage="Sewing",
        worker=worker,
        minutes=200,
        shift=shift,
    )
    post(c, "Plan shift", 422, **(plan | {"replace": shift}))
    downtime = {
        "shift": shift,
        "start": day + "T10:00",
        "end": day + "T10:30",
        "reason": "Machine",
        "note": "Sewing machine service",
    }
    post(c, "Log downtime", **downtime)
    post(
        c,
        "Log downtime",
        422,
        **(downtime | {"start": day + "T10:20", "end": day + "T10:40"}),
    )
    post(
        c,
        "Log downtime",
        422,
        **(downtime | {"start": day + "T15:55", "end": day + "T16:05"}),
    )
    post(c, "Bundle QC", barcode=barcode, result="Hold", note="Skipped stitches")
    rework = {
        "barcode": barcode,
        "defect": "Skipped stitches",
        "pieces": 12,
        "note": "Repair seam",
    }
    sign(c, "assistant")
    post(c, "Open rework", 403, **rework)
    sign(c, "reviewer")
    post(c, "Open rework", 422, **(rework | {"pieces": 101}))
    post(c, "Open rework", **rework)
    post(c, "Open rework", 422, **rework)
    post(c, "Bundle QC", 422, barcode=barcode, result="Pass", note="Repair is pending")

    def repair(minutes):
        post(
            c,
            "Complete rework",
            barcode=barcode,
            worker=worker,
            minutes=minutes,
            note="Repaired seam",
        )

    repair(20)
    post(
        c,
        "Scan output",
        422,
        barcode=barcode,
        stage="Finishing",
        worker=worker,
        minutes=30,
    )
    post(
        c,
        "Bundle QC",
        barcode=barcode,
        result="Hold",
        note="One seam needs a second repair",
    )
    repair(10)
    post(c, "Bundle QC", barcode=barcode, result="Pass", note="Reinspected and cleared")
    for stage in ("Finishing", "Packing"):
        post(c, "Scan output", barcode=barcode, stage=stage, worker=worker, minutes=30)
    assert order(c)["lines"][0]["counts"] == {
        "Cutting": 100,
        "Sewing": 100,
        "Finishing": 100,
        "Packing": 100,
        "Shipped": 0,
    }
    floor = c.get("/api/factory-floor?order=1&line=0").json()
    assert len(floor["shifts"]) == 1
    outside_month = c.get("/api/factory-floor?order=1&line=0&month=2000-01-01").json()
    assert outside_month["shifts"] == []
    assert outside_month["scan_shifts"][0]["id"] == floor["shifts"][0]["id"]
    assert floor["allocations"][0]["bundles"][0]["rework"]["status"] == "Cleared"
    params = {"ids": [1], "end": day, "view": "Shift performance"}
    report = c.post("/api/report", json=params | {"format": "json"}).json()
    assert report["links"] == [[1, 0]]
    row = report["rows"][0]
    assert (row["Target"], row["Adjusted target"], row["Actual"], row["Variance"]) == (
        720,
        672,
        100,
        -620,
    )
    assert (
        row["Efficiency %"],
        row["Downtime min"],
        row["Rework pcs"],
        row["Rework cleared"],
        row["Rework min"],
    ) == (
        100.0,
        30,
        12,
        12,
        30,
    )
    assert row["Actual"] == floor["shifts"][0]["actual"]
    assert row["Downtime reasons"] == "Machine"
    sheet = c.post(
        "/api/report", json=params | {"format": "xlsx", "preview": report["preview"]}
    )
    assert sheet.is_success
    exported = list(load_workbook(BytesIO(sheet.content), read_only=True).active.values)
    assert dict(zip(exported[1], exported[2]))["Rework cleared"] == 12
    pdf = c.post(
        "/api/report", json=params | {"format": "pdf", "preview": report["preview"]}
    )
    assert pdf.is_success and pdf.content.startswith(b"%PDF")

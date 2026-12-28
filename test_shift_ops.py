from datetime import datetime
from io import BytesIO

from openpyxl import load_workbook

import line_balance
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
    plan |= {
        "break_start": day + "T12:00",
        "stations": [
            {"name": "Collar", "operators": 2, "smv": "0.5"},
            {"name": "Sleeve join", "operators": 2, "smv": "1.5"},
        ],
    }
    post(c, "Plan shift", 422, **(plan | {"operators": 3, "replace": attempt}))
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
    sewing = {
        "barcode": barcode,
        "stage": "Sewing",
        "worker": worker,
        "minutes": 200,
        "shift": shift,
    }
    post(c, "Scan output", 422, **sewing, completed_at=day + "T16:00")
    post(c, "Scan output", **sewing, completed_at=day + "T10:45")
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
        "station": "Sleeve join",
        "note": "Sewing machine service",
    }
    post(c, "Log downtime", 422, **(downtime | {"station": "Missing station"}))
    post(
        c,
        "Log downtime",
        422,
        **(downtime | {"start": day + "T12:10", "end": day + "T12:20"}),
    )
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
        480,
        448,
        100,
        -380,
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
    assert row["Capacity bottleneck"] == "Sleeve join"
    summary = floor["shifts"][0]
    assert summary["balance"]["efficiency"] == 66.67
    assert summary["balance"]["suggestion"] == {
        "from": "Collar",
        "to": "Sleeve join",
        "pieces_per_hour": 96,
    }
    hours = c.post(
        "/api/report", json=params | {"view": "Hourly production", "format": "json"}
    ).json()
    assert hours["links"] == [[1, 0]] * 8
    hourly = hours["rows"]
    assert sum(hour["Target"] for hour in hourly) == row["Target"]
    assert sum(hour["Adjusted target"] for hour in hourly) == row["Adjusted target"]
    assert sum(hour["Actual"] for hour in hourly) == row["Actual"]
    assert hourly[2]["Actual"] == summary["hours"][2]["actual"] == 100
    assert hourly[2]["Adjusted target"] == 32
    assert hourly[2]["Variance"] == 68
    assert hourly[2]["Downtime reasons"] == "Machine (Sleeve join)"
    assert hourly[4]["Target"] == 32
    assert summary["shortfall"]["variance"] == -64
    downloaded = c.post(
        "/api/report",
        json=params
        | {
            "view": "Hourly production",
            "format": "csv",
            "preview": hours["preview"],
        },
    )
    assert downloaded.is_success and b"Machine (Sleeve join)" in downloaded.content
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


def test_hourly_slots_reconcile_legacy_late_scans_and_overnight_rounding():
    plan = {
        "start": "2026-12-08T23:45",
        "end": "2026-12-09T01:15",
        "minutes": 90,
        "break_minutes": 10,
        "target_efficiency": "50",
        "operators": 1,
        "smv": "3",
    }
    rate, _ = line_balance.balance(plan, [])
    stops = [
        {
            "start": "2026-12-08T23:55",
            "end": "2026-12-09T00:05",
            "minutes": 10,
            "reason": "Power",
        }
    ]
    scans = [
        {"at": "2026-12-08T18:00:00+00:00", "quantity": 5},
        {"at": "2026-12-08T19:15:00+00:00", "quantity": 7},
    ]
    hours, unallocated = line_balance.slots(
        plan, stops, scans, rate, datetime(2026, 12, 9, 1, 10)
    )
    assert [hour["downtime_minutes"] for hour in hours] == [5, 5, 0]
    assert [hour["actual"] for hour in hours] == [0, 5, 0]
    assert [hour["status"] for hour in hours] == ["Closed", "Closed", "In progress"]
    assert hours[-1]["variance"] is None
    assert (
        sum(hour["target"] for hour in hours),
        sum(hour["adjusted_target"] for hour in hours),
    ) == (13, 11)
    assert unallocated == 7

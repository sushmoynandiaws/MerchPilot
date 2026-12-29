from datetime import datetime
from io import BytesIO
from uuid import uuid4

from openpyxl import load_workbook

import line_balance
import floor
import shift_ops
from domain import DHAKA, today
from test_erp import sign
from test_floor import order, post, prepare

pytest_plugins = ("test_erp",)


def test_po_7801_shift_close_reconciles_transfers_holds_rejects_and_late_movements(client, monkeypatch):
    c = client
    day = today()
    clock = [datetime.fromisoformat(day + "T08:30")]
    monkeypatch.setattr(shift_ops, "local_now", lambda: clock[0])
    monkeypatch.setattr(floor, "now", lambda: clock[0].replace(tzinfo=DHAKA).isoformat())
    prepare(c)
    sign(c, "manager")
    worker = post(c, "Register operator", code="CLOSE-01", name="Line operator",
                  factory="Delta Knits", hourly=75, overtime_hourly=150)["id"]
    post(c, "Record operator skill", worker=worker, code="SEW", machine="Lockstitch",
         level="Qualified", evidence="Operator assessment")
    sign(c, "reviewer")
    job = post(c, "Allocate line", order=1, line=0, work_line="Line A",
               size="M", quantity=110, target=day)["id"]
    operation = {"code": "SEW", "name": "Sew", "machine": "Lockstitch", "smv": "1"}
    subject = {"order": 1, "line": 0, "stage": "Sewing"}
    draft = post(c, "Draft bulletin", **subject, operations=[operation])["id"]
    bulletin = post(c, "Approve bulletin", **subject, expected=draft)["id"]
    slots = {"work_line": "Line A", "break_minutes": 0, "bulletin": bulletin, "staffing": {"SEW": [worker]}}
    shift = post(c, "Plan shift", **subject, **slots, name="Shift A",
                 start=day + "T08:00", end=day + "T12:00")["id"]
    second = post(c, "Plan shift", **subject, **slots, name="Shift B",
                  start=day + "T12:00", end=day + "T16:00")["id"]
    first_barcode = "MPB-" + str(post(c, "Create bundle", allocation=job, quantity=100)["id"])
    returned = "MPB-" + str(post(c, "Create bundle", allocation=job, quantity=10)["id"])
    for barcode in (first_barcode, returned):
        post(c, "Scan output", barcode=barcode, stage="Cutting", worker=worker, minutes=10)
        post(c, "Release to stations", barcode=barcode, shift=shift)
    post(c, "Cancel station release", barcode=returned, shift=shift)
    clock[0] = datetime.fromisoformat(day + "T12:05")
    release = c.get("/api/factory-floor?order=1&line=0").json()["allocations"][0]["bundles"][0]["events"][-1]
    offline_split = c.post("/api/factory-floor", json={
        "data": {"kind": "Split bundle", "barcode": first_barcode, "moving_pieces": 60,
                 "hold_remainder": True, "note": "Segregate defects"},
        "sync": {"login": "reviewer", "request": str(uuid4()), "occurred_at": day + "T10:30",
                 "basis": {first_barcode: {"event": release["id"]}}},
    })
    assert offline_split.is_success, offline_split.text
    moving, held = offline_split.json()["replacements"]
    post(c, "Complete station", barcode=moving["barcode"], shift=shift, code="SEW", worker=worker,
         completed_at=day + "T10:35")
    post(c, "Scan output", barcode=moving["barcode"], stage="Sewing", shift=shift,
         worker=worker, minutes=20, completed_at=day + "T10:40")

    def state(ident=shift):
        return c.get("/api/factory-floor?order=1&line=0").json()["shift_closing"][str(ident)]

    expected = {"opening": 0, "received": 110, "transferred": 60, "returned": 10,
                "rejected": 0, "closing": 40, "held": 40}
    assert state()["expected"] == expected
    assert state(second)["expected"]["opening"] == 40
    assert state(second)["expected"]["held"] == 40
    sewing = c.get("/api/factory-floor?order=1&line=0").json()["shifts"][0]
    assert sewing["balance"]["stations"][0]["held_wip"] == 40
    counted = post(c, "Record shift count", shift=shift, revision=0,
                   observed=expected | {"transferred": 59}, note="Handover sheet 7801")
    assert state()["status"] == "Needs review"
    sign(c, "assistant")
    post(c, "Close shift", 403, shift=shift, revision=counted["id"], expected=expected, note="Denied")
    sign(c, "manager")
    closed = post(c, "Close shift", shift=shift, revision=counted["id"], expected=expected,
                  note="Extra transfer confirmed on the station scan")
    assert state()["status"] == "Closed with variance"
    sign(c, "reviewer")
    post(c, "Reject held bundle", barcode=held["barcode"], shift=shift,
         completed_at=day + "T11:55", note="QA confirmed unrecoverable defects")
    post(c, "Bundle QC", 422, barcode=held["barcode"], result="Pass", note="Already rejected")
    assert state()["status"] == "Needs recheck"
    assert state(second)["expected"]["opening"] == 0
    latest = expected | {"held": 0, "rejected": 40, "closing": 0}
    assert state()["expected"] == latest
    counted = post(c, "Record shift count", shift=shift, revision=closed["id"],
                   observed=latest, note="Count corrected using QA disposition")
    post(c, "Close shift", 409, shift=shift, revision=counted["id"], expected=expected, note="Old snapshot")
    post(c, "Close shift", shift=shift, revision=counted["id"], expected=latest, note="Count and ledger match")
    params = {"ids": [1], "end": day, "view": "Shift closing", "format": "json"}
    reports = [row for row in c.post("/api/report", json=params).json()["rows"] if row["Shift"] == "Shift A"]
    assert {row["Status"] for row in reports} == {"Closed"}
    assert {row["Measure"]: row["System"] for row in reports}["Rejected"] == 40
    assert c.post("/api/report", json=params | {"format": "pdf"}).content.startswith(b"%PDF")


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

from datetime import datetime

import shift_ops
from domain import today
from test_erp import sign
from test_floor import order, post, prepare

pytest_plugins = ("test_erp",)


def test_po_7801_bulletin_qualifications_and_station_wip(client, monkeypatch):
    c = client
    day = today()
    monkeypatch.setattr(
        shift_ops, "local_now", lambda: datetime.fromisoformat(day + "T18:00")
    )
    prepare(c)
    sign(c, "manager")
    workers = [
        post(
            c,
            "Register operator",
            factory=factory,
            code=f"IE-{i}",
            name=f"Operator {i}",
            hourly=75,
            overtime_hourly=150,
        )["id"]
        for i, factory in enumerate(["Delta Knits"] * 4 + ["Meghna Apparel"], 1)
    ]
    collar = {"code": "COL", "name": "Collar", "machine": "Lockstitch", "smv": "0.5"}
    sleeve = {"code": "SLV", "name": "Sleeve join", "machine": "Overlock", "smv": "1.5"}

    def skill(worker, op, level="Qualified", status=200):
        post(
            c,
            "Record operator skill",
            status,
            worker=worker,
            code=op["code"],
            machine=op["machine"],
            level=level,
            evidence="IE sign-off",
        )

    for worker in workers[:2]:
        skill(worker, collar)
    for worker in workers[2:]:
        skill(worker, sleeve)
    skill(workers[1], sleeve, "In training")
    sign(c, "assistant")
    skill(workers[1], sleeve, status=403)
    sign(c, "reviewer")
    subject = {"order": 1, "line": 0, "stage": "Sewing"}
    post(c, "Draft bulletin", 422, **subject, operations=[collar, collar])
    draft = post(c, "Draft bulletin", **subject, operations=[collar, sleeve])
    post(c, "Draft bulletin", 422, **subject, operations=[collar, sleeve])
    approved = post(c, "Approve bulletin", **subject, expected=draft["id"])
    post(c, "Approve bulletin", 422, **subject, expected=draft["id"])
    split = c.get("/api/factory-floor?order=1&line=1").json()
    assert (
        next(row for row in split["bulletins"] if row["stage"] == "Sewing")["approved"][
            "id"
        ]
        == approved["id"]
    )
    assert {row["worker"] for row in split["skills"]} == {workers[4]}
    job = post(
        c,
        "Allocate line",
        order=1,
        line=0,
        work_line="Line 04",
        size="M",
        quantity=200,
        target=day,
    )
    assignments = {"COL": workers[:2], "SLV": workers[2:4]}
    plan = subject | {
        "work_line": "Line 04",
        "name": "Shift A",
        "start": day + "T08:00",
        "end": day + "T12:00",
        "break_minutes": 0,
        "target_efficiency": "80",
        "bulletin": approved["id"],
        "staffing": assignments,
    }
    post(c, "Plan shift", 422, **(plan | {"bulletin": draft["id"]}))
    post(
        c,
        "Plan shift",
        422,
        **(plan | {"staffing": assignments | {"SLV": [workers[2], workers[4]]}}),
    )
    post(
        c,
        "Plan shift",
        422,
        **(plan | {"staffing": assignments | {"SLV": [workers[1]]}}),
    )
    shift = post(c, "Plan shift", **plan)
    assert shift["operators"] == 4 and shift["smv"] == "2.0"

    def current():
        return c.get("/api/factory-floor?order=1&line=0").json()["shifts"][0]

    assert current()["balance"]["suggestion"] is None
    sign(c, "manager")
    skill(workers[1], sleeve, "Trainer")
    sign(c, "reviewer")
    assert current()["balance"]["suggestion"]["worker"] == workers[1]
    assert current()["target"] == 256
    draft2 = post(
        c,
        "Draft bulletin",
        **subject,
        expected=approved["id"],
        operations=[collar, sleeve | {"smv": "1.2"}],
    )
    approved2 = post(c, "Approve bulletin", **subject, expected=draft2["id"])
    shift_b = post(
        c,
        "Plan shift",
        **(plan | {"name": "Shift B", "start": day + "T12:00", "end": day + "T16:00"}),
    )
    incompatible = post(
        c,
        "Plan shift",
        **(
            plan
            | {
                "name": "Shift C",
                "start": day + "T16:00",
                "end": day + "T20:00",
                "bulletin": approved2["id"],
            }
        ),
    )
    bundle = post(c, "Create bundle", allocation=job["id"], quantity=100)
    barcode = "MPB-" + str(bundle["id"])
    post(
        c,
        "Scan output",
        barcode=barcode,
        stage="Cutting",
        worker=workers[0],
        minutes=10,
    )
    origin = {"barcode": barcode, "shift": shift["id"]}
    post(
        c,
        "Scan output",
        422,
        **origin,
        worker=workers[2],
        stage="Sewing",
        minutes=200,
        completed_at=day + "T10:00",
    )
    post(c, "Release to stations", **origin)
    post(c, "Cancel station release", **origin)
    assert current()["balance"]["stations"][0]["wip"] == 0
    post(c, "Plan shift", 422, **(plan | {"replace": shift["id"]}))
    post(c, "Release to stations", **origin)
    post(c, "Release to stations", 422, **origin)
    assert current()["balance"]["stations"][0]["wip"] == 100
    post(
        c,
        "Complete station",
        422,
        **origin,
        code="SLV",
        worker=workers[2],
        completed_at=day + "T10:00",
    )
    post(
        c,
        "Complete station",
        **origin,
        code="COL",
        worker=workers[0],
        completed_at=day + "T10:00",
    )
    post(
        c,
        "Complete station",
        422,
        **origin,
        code="COL",
        worker=workers[0],
        completed_at=day + "T10:00",
    )
    post(c, "Cancel station release", 422, **origin)
    assert [
        (row["wip"], row["completed"]) for row in current()["balance"]["stations"]
    ] == [(0, 100), (100, 0)]
    report = {"ids": [1], "end": day, "view": "Station WIP", "format": "json"}
    station_rows = c.post("/api/report", json=report).json()["rows"]
    assert (
        station_rows[1]["WIP pcs"] == 100
        and station_rows[1]["Bottleneck"] == "Capacity"
    )
    assert (
        b"Sleeve join" in c.post("/api/report", json=report | {"format": "csv"}).content
    )
    post(
        c,
        "Complete station",
        422,
        barcode=barcode,
        shift=incompatible["id"],
        code="SLV",
        worker=workers[2],
        completed_at=day + "T17:00",
    )
    follow = origin | {"shift": shift_b["id"]}
    sign(c, "manager")
    skill(workers[2], sleeve, "Revoked")
    sign(c, "reviewer")
    assert current()["balance"]["staffing_issues"] == ["Sleeve join"]
    post(
        c,
        "Complete station",
        422,
        **follow,
        code="SLV",
        worker=workers[2],
        completed_at=day + "T13:00",
    )
    post(
        c,
        "Complete station",
        **follow,
        code="SLV",
        worker=workers[3],
        completed_at=day + "T13:00",
    )
    assert current()["ready_for_output"] == 100
    assert order(c)["lines"][0]["counts"]["Sewing"] == 0
    post(
        c,
        "Scan output",
        **follow,
        worker=workers[3],
        stage="Sewing",
        minutes=200,
        completed_at=day + "T13:05",
    )
    assert current()["ready_for_output"] == 0
    assert [line["counts"]["Sewing"] for line in order(c)["lines"]] == [100, 0]
    hourly = c.post("/api/report", json=report | {"view": "Hourly production"}).json()[
        "rows"
    ]
    assert sum(row["Actual"] for row in hourly) == 100
    assert (
        next(row for row in hourly if row["Start (Dhaka)"].endswith("13:00"))["Actual"]
        == 100
    )

    # Finish 60 pieces while the 40 on hold stay at the first station.
    fresh = post(c, "Create bundle", allocation=job["id"], quantity=100)
    source = f"MPB-{fresh['id']}"
    post(
        c, "Scan output", barcode=source, stage="Cutting", worker=workers[0], minutes=10
    )
    post(c, "Release to stations", barcode=source, shift=shift_b["id"])
    split = {
        "barcode": source,
        "moving_pieces": 60,
        "hold_remainder": True,
        "note": "Segregate defective pieces",
    }
    sign(c, "assistant")
    post(c, "Split bundle", 403, **split)
    sign(c, "reviewer")
    post(c, "Split bundle", 422, **(split | {"moving_pieces": 100}))
    moving, held = post(c, "Split bundle", **split)["replacements"]
    post(c, "Split bundle", 422, **split)
    assert c.get(f"/api/factory-floor/bundles/{source}").json()["superseded_by"] == [
        moving["id"],
        held["id"],
    ]
    assert c.get(f"/api/factory-floor/labels/{fresh['id']}").status_code == 422
    assert c.get(f"/api/factory-floor/labels/{held['id']}").content.startswith(b"%PDF")
    post(c, "Create bundle", 422, allocation=job["id"], quantity=1)
    b = c.get("/api/factory-floor?order=1&line=0").json()["shifts"][1]
    assert [b["balance"]["stations"][0][key] for key in ("wip", "held_wip")] == [
        100,
        40,
    ]
    post(
        c,
        "Merge bundles",
        422,
        barcode=moving["barcode"],
        other=held["barcode"],
        note="Hold remains",
    )
    post(
        c,
        "Complete station",
        422,
        barcode=held["barcode"],
        shift=shift_b["id"],
        code="COL",
        worker=workers[0],
        completed_at=day + "T14:05",
    )

    def complete_pair(part, stamp):
        post(
            c,
            "Complete station",
            barcode=part["barcode"],
            shift=shift_b["id"],
            code="COL",
            worker=workers[0],
            completed_at=day + "T" + stamp + ":10",
        )
        post(
            c,
            "Complete station",
            barcode=part["barcode"],
            shift=shift_b["id"],
            code="SLV",
            worker=workers[3],
            completed_at=day + "T" + stamp + ":20",
        )
        post(
            c,
            "Scan output",
            barcode=part["barcode"],
            shift=shift_b["id"],
            worker=workers[3],
            stage="Sewing",
            minutes=50,
            completed_at=day + "T" + stamp + ":30",
        )

    post(c, "Cancel station release", 422, barcode=held["barcode"], shift=shift_b["id"])
    complete_pair(moving, "14")
    assert [line["counts"]["Sewing"] for line in order(c)["lines"]] == [160, 0]
    b_rows = [
        row
        for row in c.post("/api/report", json=report).json()["rows"]
        if row["Shift"] == "Shift B"
    ]
    assert (
        b_rows[0]["WIP pcs"],
        b_rows[0]["QC hold pcs"],
        b_rows[0]["Station completions"],
    ) == (40, 40, 60)
    post(
        c,
        "Bundle QC",
        barcode=held["barcode"],
        result="Pass",
        note="QA confirmed repair",
    )
    assert order(c)["lines"][0]["counts"]["Sewing"] == 160
    first, second = post(
        c,
        "Split bundle",
        barcode=held["barcode"],
        moving_pieces=15,
        note="Rebundle after inspection",
    )["replacements"]
    recombined = post(
        c,
        "Merge bundles",
        barcode=first["barcode"],
        other=second["barcode"],
        note="Rejoin at the same station",
    )["replacements"][0]
    assert recombined["quantity"] == 40
    post(
        c,
        "Merge bundles",
        422,
        barcode=first["barcode"],
        other=second["barcode"],
        note="Stale labels",
    )
    complete_pair(recombined, "15")
    assert [line["counts"]["Sewing"] for line in order(c)["lines"]] == [200, 0]
    assert order(c)["lines"][0]["counts"]["Cutting"] == 200
    result = c.post("/api/report", json=report).json()["rows"]
    assert sum(row["QC hold pcs"] for row in result) == 0
    assert sum(row["WIP pcs"] for row in result) == 0
    assert (
        sum(
            row["Station completions"]
            for row in result
            if row["Operation code"] == "COL"
        )
        == 200
    )
    hourly = c.post("/api/report", json=report | {"view": "Hourly production"}).json()[
        "rows"
    ]
    assert sum(row["Actual"] for row in hourly) == 200

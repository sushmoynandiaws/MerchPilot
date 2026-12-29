from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from domain import today
from floor_sync import temporary_code
from test_automation import creds, protect
from test_erp import sign
from test_floor import post, prepare

pytest_plugins = ("test_erp",)


def test_offline_bundle_retry_checkpoint_dependency_and_conflict(client):
    c = client
    prepare(c)
    job = post(
        c,
        "Allocate line",
        order=1,
        line=0,
        work_line="Line A",
        size="M",
        quantity=100,
        target=today(),
    )["id"]
    ident = post(c, "Create bundle", allocation=job, quantity=100)["id"]
    barcode = f"MPB-{ident}"

    def packet(data, basis, login="reviewer"):
        return {
            "data": data,
            "sync": {"request": str(uuid4()), "login": login, "basis": basis},
        }

    def send(payload):
        return c.post("/api/factory-floor", json=payload)

    split = packet(
        {
            "kind": "Split bundle",
            "barcode": barcode,
            "moving_pieces": 60,
            "hold_remainder": True,
            "note": "Offline segregation",
        },
        {barcode: {"event": 0}},
    )
    split["sync"]["temporary_labels"] = True
    # Both requests represent the same operation and may arrive before either response.
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = list(pool.map(send, [split, split]))
    assert first.status_code == retry.status_code == 200
    assert first.json() == retry.json()
    a, b = first.json()["replacements"]
    assert a["temporary_barcode"] == temporary_code(UUID(split["sync"]["request"]), 1)
    assert (
        c.get(f"/api/factory-floor/bundles/{a['temporary_barcode']}").json()["barcode"]
        == a["barcode"]
    )
    state = c.get("/api/factory-floor?order=1&line=0").json()
    held = next(
        row for row in state["allocations"][0]["bundles"] if row["id"] == b["id"]
    )
    assert len(state["allocations"][0]["bundles"]) == 3
    assert held["qc_hold"] is True
    wrong = split | {"data": split["data"] | {"moving_pieces": 50}}
    assert send(wrong).status_code == 409
    sign(c, "assistant")
    assert send(split).status_code == 403
    sign(c, "reviewer")
    clear = packet(
        {
            "kind": "Bundle QC",
            "barcode": b["barcode"],
            "result": "Pass",
            "note": "Cleared",
        },
        {b["barcode"]: {"event": held["events"][-1]["id"]}},
    )
    merge = packet(
        {
            "kind": "Merge bundles",
            "barcode": a["barcode"],
            "other": b["barcode"],
            "note": "Same checkpoint",
        },
        {
            a["barcode"]: {"event": 0},
            b["barcode"]: {"request": clear["sync"]["request"]},
        },
    )
    alias = b["temporary_barcode"]
    clear["data"]["barcode"] = alias
    clear["sync"]["basis"] = {alias: {"request": split["sync"]["request"]}}
    merge["data"]["other"] = alias
    merge["sync"]["basis"] = {
        a["barcode"]: {"event": 0},
        alias: {"request": clear["sync"]["request"]},
    }
    merge["sync"]["temporary_labels"] = True
    assert send(merge).status_code == 409
    assert send(clear).is_success
    result = send(merge)
    assert result.is_success, result.text
    assert send(merge).json() == result.json()
    assert result.json()["replacements"][0]["quantity"] == 100
    stale = packet(clear["data"], {alias: {"event": held["events"][-1]["id"]}})
    assert send(stale).status_code == 409
    final = c.get("/api/factory-floor?order=1&line=0").json()["allocations"][0][
        "bundles"
    ]
    assert sum(row["quantity"] for row in final if not row["superseded_by"]) == 100
    assert not any(row["qc_hold"] for row in final)


def test_supervisor_can_apply_a_conflict_once_against_reviewed_bundle_state(client):
    c = client
    prepare(c)
    job = post(c, "Allocate line", order=1, line=0, work_line="Line A",
               size="M", quantity=100, target=today())["id"]
    barcode = f"MPB-{post(c, 'Create bundle', allocation=job, quantity=100)['id']}"
    first = {
        "data": {"kind": "Split bundle", "barcode": barcode, "moving_pieces": 60,
                 "hold_remainder": True, "note": "Isolate defects"},
        "sync": {"request": str(uuid4()), "login": "qa-review", "temporary_labels": True,
                 "basis": {barcode: {"event": 0}}},
    }
    sign(c, "manager")
    worker = post(c, "Register operator", code="QC-01", name="Line operator", factory="Delta Knits",
                  hourly=75, overtime_hourly=150)["id"]
    sign(c, "reviewer")
    cutting = post(c, "Scan output", barcode=barcode, stage="Cutting", worker=worker, minutes=20)
    protect(c)
    password = "test-staff-review-password"
    for login, department in (("qa-review", "QA"), ("reporting-review", "Reporting")):
        added = c.post("/api/staff", json={"login": login, "name": department + " review",
                       "department": department, "buyers": [], "password": password})
        assert added.is_success, added.text

    def login_as(login, secret=password):
        signed = c.post("/api/login", json={"role": login, "password": secret})
        assert signed.is_success, signed.text

    login_as("qa-review")
    endpoint = "/api/factory-floor"
    queue = endpoint + "/sync-review"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: c.post(endpoint, json=first), range(2)))
    assert all(response.status_code == 409 for response in responses)
    ident = responses[0].json()["conflict_id"]
    assert responses[1].json()["conflict_id"] == ident
    path = f"{queue}/{ident}"
    decision = {"action": "Apply pending action", "note": "Confirmed after cutting",
                "events": {barcode: cutting["id"]}}
    login_as("reporting-review")
    assert c.get(queue, params={"order": 1}).status_code == 403
    assert c.post(path, json=decision).status_code == 403
    login_as("manager", creds["manager"])
    assert c.post(path, json=decision).status_code == 403
    login_as("qa-review")
    conflicts = c.get(queue, params={"order": 1}).json()["conflicts"]
    assert [row["id"] for row in conflicts] == [ident]
    assert conflicts[0]["bundles"][barcode]["event"]["id"] == cutting["id"]
    assert c.post(path, json=decision | {"events": {barcode: 0}}).status_code == 409
    assert len(c.get(queue, params={"order": 1}).json()["conflicts"]) == 1
    resolved = c.post(path, json=decision)
    assert resolved.is_success, resolved.text
    assert c.post(path, json=decision).json() == resolved.json()
    assert c.post(endpoint, json=first).json() == resolved.json()["result"]
    assert c.get(queue, params={"order": 1}).json()["conflicts"] == []
    rows = c.get(endpoint, params={"order": 1}).json()["allocations"][0]["bundles"]
    assert sorted((row["quantity"], row["qc_hold"], row["next"]) for row in rows
                  if not row["superseded_by"]) == [(40, True, "Sewing"), (60, False, "Sewing")]

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from domain import today
from floor_sync import temporary_code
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

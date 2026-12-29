from uuid import uuid4

import app
import lab_pilot
import store
from test_automation import creds, login, protect

pytest_plugins = ("test_erp",)
ADMIN = "/api/admin/lab-pilot"
PILOT = "/api/lab/pilot"


def test_closed_pilot_metrics_surveys_and_manager_boundary(client, monkeypatch):
    now = [1800000000]
    monkeypatch.setattr(lab_pilot, "time", lambda: now[0])
    monkeypatch.setattr(app.lab, "_hits", app.lab.Counter())
    assert client.get(ADMIN).status_code == 403
    assert client.post(ADMIN, json={"name": "Pilot"}).status_code == 403
    protect(client)
    before = client.get("/api/data").json()["orders"]
    created = client.post(ADMIN, json={"name": "Cohort A", "seats": 2, "days": 14})
    assert created.is_success, created.text
    path = f"{ADMIN}/{created.json()['id']}"
    issued = client.post(path + "/invites", json={"count": 2}).json()["codes"]
    assert len(set(issued)) == 2
    assert client.post(path + "/invites", json={"count": 1}).status_code == 422
    empty = client.get(path).json()
    assert empty["invited"] == 2 and empty["joined"] == 0
    assert empty["median_first_output"] is None
    assert all(code not in client.get(path).text for code in issued)
    slug = store.company_slug.set("tenant-manager")
    try:
        assert client.get(path).status_code == 403
    finally:
        store.company_slug.reset(slug)
    assert login(client, "assistant", creds["assistant"]).is_success
    assert client.get(path).status_code == 403
    client.cookies.clear()
    assert client.get(path).status_code == 401

    first, second, outsider = [{"X-Lab-Pilot": str(uuid4())} for _ in range(3)]
    answers = {"fabric": "3.024", "order_fabric": "302.40", "unit_cost": "2.2229", "fob": "2.6152"}
    endpoint = "/api/lab/tshirt"
    normal = client.get(endpoint).json() | {"answers": answers}
    assert client.post(endpoint + "/check", json=normal).is_success

    def deny_erp(*args, **kwargs):
        raise AssertionError("Learner activity entered ERP storage or audit")

    with monkeypatch.context() as isolated:
        isolated.setattr(store, "workspace_engine", deny_erp)
        isolated.setattr(app.access, "audit", deny_erp)
        isolated.setattr(app.saas, "lookup", deny_erp)
        for index, participant in enumerate((first, second)):
            payload = {"code": issued[index], "consent": True}
            joined = client.post(PILOT + "/join", headers=participant, json=payload)
            assert joined.is_success and "set-cookie" not in joined.headers
            assert client.post(PILOT + "/join", headers=participant, json=payload).is_success
            assert client.post(PILOT + "/join", headers=outsider, json=payload).status_code == 409
            assert client.post(PILOT + "/start", headers=participant, json={"activity": "tshirt"}).is_success
        assert client.post(PILOT + "/start", headers=outsider, json={"activity": "tshirt"}).status_code == 401
        assert client.get("/api/company/test-tenant/lab/pilot/status").status_code == 404
        now[0] += 90
        assert client.post(endpoint + "/check", headers=first, json=normal).json()["correct"] == 3
        same = normal | {"answers": answers | {"fabric": "0.252"}}
        assert client.post(endpoint + "/check", headers=first, json=same).json()["correct"] == 4
        retry = client.get(endpoint, params={"variant": 1}).json()
        retry.update(answers={"fabric": "0.263125", "order_fabric": "328.91", "unit_cost": 0, "fob": 0})
        # Calculate the offered answer using the read-only training path, before submitting the retry.
        preview = client.post(endpoint + "/check", json=retry).json()
        retry["answers"] = {item["key"]: item["expected"] for item in preview["feedback"]}
        assert client.post(endpoint + "/check", headers=first, json=retry).json()["correct"] == 4
        assert client.post(PILOT + "/feedback", headers=first, json={
            "rating": 4, "blocker": "Units and conversions", "note": "A worked example helped.",
        }).json()["feedback_sent"] is True
        assert client.post(PILOT + "/feedback", headers=first, json={
            "rating": 4, "blocker": "Other", "note": "Contact learner@example.test",
        }).status_code == 422
        survey = {"preference": "Monthly", "priority": "Repeat practice", "monthly": 300, "pack": 700, "cv": 0}
        for _ in range(2):
            assert client.post(PILOT + "/pricing", headers=first, json=survey).json()["pricing_sent"] is True

    assert login(client, "manager", creds["manager"]).is_success
    response = client.get(path)
    result = response.json()
    assert result["joined"] == result["started"] == result["guided_started"] == 2
    assert result["guided_completed"] == result["valid_outputs"] == 1
    assert result["median_first_output"] == 90
    assert result["critical_retry"] == {"pairs": 1, "first_errors": 1, "retry_errors": 0, "reduction_pct": 100}
    assert result["pricing"]["responses"] == 1
    assert result["pricing"]["amounts"]["monthly"] == {"n": 1, "median": 300}
    assert result["pricing"]["amounts"]["cv"] == {"n": 1, "median": 0}
    assert result["comments"] == [{"rating": 4, "blocker": "Units and conversions", "note": "A worked example helped."}]
    assert all(participant["X-Lab-Pilot"] not in response.text for participant in (first, second, outsider))
    assert client.get("/api/data").json()["orders"] == before
    assert client.post(path + "/close", json={}).is_success
    assert client.get(PILOT + "/status", headers=first).status_code == 410
    assert client.post(endpoint + "/check", headers=first, json=normal).status_code == 410
    assert client.post(endpoint + "/check", json=normal).is_success

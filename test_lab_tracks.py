from io import BytesIO

from openpyxl import load_workbook

import app
import lab_learning
import store
from test_automation import creds, login, protect

pytest_plugins = ("test_erp",)
PUBLIC = "/api/lab/tracks"
LEARNING = lab_learning.PATH
INSTITUTE = LEARNING + "/institute"
ADMIN = "/api/admin/lab-institutes"
PASSWORD = "Expanded-lab-test-password!"
GOLDEN = {
    "woven-shirt": {"marker": "1.3625", "order": "1684.04", "cost": "5.9408", "fob": "6.9891"},
    "denim": {"cut": "1250", "order": "1864.52", "wash": "0.5250", "cost": "10.1458", "fob": "11.9363"},
    "sweater": {"required": "397.83", "cones": "336", "allocated": "420.00", "cost": "4.5450", "fob": "5.3471"},
    "qa": {"classification": "Major", "decision": "Hold for rework and reinspection",
           "evidence": "Affected lot, defects, owner and reinspection result"},
    "time-action": {"start": "9 March", "handover": "15 March", "follow_up": "Original commitment, revised forecast and follow-up"},
    "shipping": {"eligible": "1,140", "release": "Hold shipment pending clearance or approved partial",
                 "docs": "Match packing list, invoice and approved scope; keep C-020 on hold"},
}


def attempt(slug):
    return {"revision": slug + "-v1", "variant": 0, "answers": GOLDEN[slug]}


def test_expanded_laboratory_scores_six_golden_cases_and_exports_workbooks(client):
    assert {case["slug"] for case in client.get(PUBLIC).json()} == GOLDEN.keys()
    for slug, answers in GOLDEN.items():
        brief = client.get(f"{PUBLIC}/{slug}").json()
        assert all("expected" not in field and "formula" not in field for field in brief["fields"])
        marked = client.post(f"{PUBLIC}/{slug}/check", json=attempt(slug)).json()
        assert marked["correct"] == marked["total"] == len(answers)
        if brief["kind"] == "costing":
            file = client.post(f"{PUBLIC}/{slug}/export", json=attempt(slug))
            assert file.is_success, file.text
            book = load_workbook(BytesIO(file.content), data_only=False)
            sheet = book["Cost Sheet"]
            assert sheet[f"B{1 + len(answers)}"].value.startswith("=")
            assert sheet[f"C{1 + len(answers)}"].value == float(answers["fob"])
            assert book["Case"]["B3"].value == slug + "-v1"
    unsafe = attempt("shipping")
    unsafe["answers"] = unsafe["answers"] | {"release": "Ship 19 cartons now"}
    score = client.post(PUBLIC + "/shipping/check", json=unsafe).json()
    assert score["correct"] == 2 and not score["feedback"][1]["correct"]
    forged_qty = attempt("denim")
    forged_qty["answers"] = forged_qty["answers"] | {"cut": "1249.7"}
    assert client.post(PUBLIC + "/denim/check", json=forged_qty).status_code == 422
    assert client.get(PUBLIC + "/qa?variant=1").status_code == 422


def test_institute_enrollment_counts_only_owned_training_completions(client, monkeypatch):
    monkeypatch.setattr(app.lab, "_hits", app.lab.Counter())
    protect(client)
    old_orders = client.get("/api/data").json()["orders"]
    client.cookies.clear()

    def register(handle):
        resp = client.post(LEARNING + "/account/register", json={"handle": handle, "password": PASSWORD})
        assert resp.is_success, resp.text
        token = client.cookies[lab_learning.COOKIE]
        client.cookies.clear()
        return token

    def use(token):
        client.cookies.clear()
        client.cookies.set(lab_learning.COOKIE, token, path=LEARNING)

    coordinator = register("institute-coordinator")
    outsider = register("another-coordinator")
    learner = register("cohort-learner")
    assert login(client, "manager", creds["manager"]).is_success
    body = {"institute": "Textile Institute A", "name": "Test batch", "coordinator": "institute-coordinator",
            "capacity": 2, "days": 30}
    first = client.post(ADMIN, json=body).json()["id"]
    another = client.post(ADMIN, json=body | {"institute": "Institute B", "coordinator": "another-coordinator"}).json()["id"]
    assert client.get(f"{ADMIN}/{first}").json()["joined"] == 0
    marker = store.company_slug.set("company-test")
    try:
        assert client.get(ADMIN).status_code == 403
    finally:
        store.company_slug.reset(marker)
    use(outsider)
    assert client.get(f"{INSTITUTE}/{first}/report").status_code == 404
    assert client.post(f"{INSTITUTE}/{first}/invites", json={"count": 1}).status_code == 404
    use(coordinator)
    assert client.get(f"{INSTITUTE}/{another}/report").status_code == 404
    assert client.get(ADMIN).status_code == 401
    issued = client.post(f"{INSTITUTE}/{first}/invites", json={"count": 2}).json()["codes"]
    assert len(set(issued)) == 2
    assert client.post(f"{INSTITUTE}/{first}/invites", json={"count": 1}).status_code == 422

    def deny_erp(*args, **kwargs):
        raise AssertionError("Lab training or institute route entered ERP")

    track_path = LEARNING + "/tracks/woven-shirt"
    tbody = attempt("woven-shirt")
    with monkeypatch.context() as isolated:
        isolated.setattr(store, "workspace_engine", deny_erp)
        isolated.setattr(app.access, "audit", deny_erp)
        isolated.setattr(app.saas, "lookup", deny_erp)
        payload = {"code": issued[0], "share_completion": True}
        use(learner)
        assert client.post(track_path + "/check", json=tbody | {"version": 0}).is_success
        assert client.post(INSTITUTE + "/join", json=payload | {"share_completion": False}).status_code == 422
        assert client.post(INSTITUTE + "/join", json=payload).json()["id"] == first
        assert client.post(INSTITUTE + "/join", json=payload).is_success
        assert client.post(INSTITUTE + "/join", json=payload | {"code": issued[1]}).status_code == 409
        assert client.get(f"{INSTITUTE}/{first}/report").status_code == 404
        assert client.get(INSTITUTE).json()["enrolled"][0]["completed"] == []
        use(outsider)
        assert client.post(INSTITUTE + "/join", json=payload).status_code == 409
        assert client.get(track_path).json() == {"draft": None, "version": 0}

        use(learner)
        partial = tbody | {"version": 1, "answers": {"marker": "1.3625"}}
        assert client.post(track_path + "/save", json=partial).json()["version"] == 2
        assert client.get(track_path).json()["draft"]["answers"] == partial["answers"]
        assert client.post(track_path + "/check", json=tbody | {"version": 1}).status_code == 409
        assert client.post(track_path + "/check", json=tbody | {"version": 2}).json()["result"]["correct"] == 4
        assert client.post(track_path + "/check", json=tbody | {"version": 3}).is_success
        assert client.get(INSTITUTE).json()["enrolled"][0]["completed"] == ["woven-shirt"]
        assert client.get(LEARNING + "/progress").json()["practice"][0]["expanded"] is True
        assert client.get("/api/demo/lab/learning/institute").status_code == 404
        assert client.get("/api/company/test-tenant/lab/tracks").status_code == 404
        use(coordinator)
        result = client.get(f"{INSTITUTE}/{first}/report").json()
        assert result["joined"] == 1 and result["tracks"][0]["completed"] == 1 and result["finished"] == 0
        assert all(code not in str(result) for code in issued)
        assert "cohort-learner" not in str(result)

    client.cookies.clear()
    assert login(client, "manager", creds["manager"]).is_success
    assert client.post(f"{ADMIN}/{first}/close", json={}).is_success
    assert client.get("/api/data").json()["orders"] == old_orders
    use(outsider)
    assert client.post(INSTITUTE + "/join", json={"code": issued[1], "share_completion": True}).status_code == 410
    use(learner)
    assert client.post(LEARNING + "/tracks/qa/check", json=attempt("qa") | {"version": 0}).is_success
    assert client.get(INSTITUTE).json()["enrolled"][0]["completed"] == ["woven-shirt"]
    assert client.post(LEARNING + "/delete-account", json={"password": PASSWORD}).is_success
    use(coordinator)
    assert client.get(f"{INSTITUTE}/{first}/report").json()["joined"] == 0

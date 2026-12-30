from io import BytesIO

from openpyxl import load_workbook
from pypdf import PdfReader

import app
import lab_learning
import store
from lab_journey_content import PO, REVISION
from test_automation import creds, login, protect

pytest_plugins = ("test_erp",)
GUEST = "/api/lab/journey"
LEARNING = lab_learning.PATH
SIGNED = LEARNING + "/journey"
PASSWORD = "Journey-training-password!"
ANSWERS = [
    {"quantity": "1200", "source": "E02 · Issued PO", "approval": "Requested · confirmation pending"},
    {"marker": "1.3625", "order": "1684.04", "cost": "5.9408", "fob": "6.9891", "quote": "Counter at USD 7.00 · await acceptance"},
    {"sample": "V2 approved · E05", "cutting": "Wait for material readiness"},
    {"start": "9 March", "handover": "15 March", "communication": "Keep 12 March request · share 15 March forecast"},
    {"hold": "Hold C-020 for rework and reinspection", "cleared": "1140", "release": "Shipment on hold · partial approval pending"},
    {"scope": "Release C-001 to C-019 · keep C-020 on hold", "shipped": "1140", "open": "60", "invoice": "7980.00"},
]


def test_buyer_po_replay_and_exports_keep_dates_quantities_and_holds_consistent(client):
    history = {"revision": REVISION, "steps": []}
    initial = client.post(GUEST + "/resume", json=history).json()
    assert initial["current"]["title"] == "Buyer PO email"
    assert "E10" not in str(initial) and "expected" not in str(initial)
    assert client.post(GUEST + "/step", json=history | {"answers": ANSWERS[5]}).status_code == 422
    assert client.post(GUEST + "/export/daily", json=history).status_code == 422

    wrong_quantity = dict(ANSWERS[0], quantity="1100")
    failure = client.post(GUEST + "/step", json=history | {"answers": wrong_quantity}).json()
    assert failure["steps"] == [] and failure["decisions"] == []
    assert not failure["feedback"][0]["correct"] and "expected" not in str(failure)
    assert client.post(GUEST + "/export/daily", json=history | {"steps": [wrong_quantity]}).status_code == 422

    for index, answers in enumerate(ANSWERS, 1):
        if index == 5:
            early_release = dict(answers, release="Dispatch 19 cartons")
            rejected = client.post(GUEST + "/step", json=history | {"answers": early_release}).json()
            assert len(rejected["steps"]) == 4
        if index == 6:
            rows = str(state["report"])
            assert "0 pcs dispatched" in rows and "15 Mar" in rows and "12 Mar" in rows
        outcome = client.post(GUEST + "/step", json=history | {"answers": answers})
        assert outcome.is_success, outcome.text
        state = outcome.json()
        assert len(state["steps"]) == len(state["decisions"]) == index
        assert all(field["correct"] for field in state["feedback"])
        history["steps"] = state["steps"]
        if index == 1:
            assert client.post(GUEST + "/export/excel", json=history).status_code == 422
    assert state["current"] is None
    assert client.post(GUEST + "/step", json=history | {"answers": ANSWERS[5]}).status_code == 422
    assert "16 Mar" in str(state["report"]) and "60 pcs open" in str(state["report"])

    spreadsheet = client.post(GUEST + "/export/excel", json=history)
    assert spreadsheet.is_success and PO in spreadsheet.headers["content-disposition"]
    workbook = load_workbook(BytesIO(spreadsheet.content))
    assert workbook["Cost Sheet"]["C5"].value == 6.9891
    assert workbook["Cost Sheet"]["B5"].value.startswith("=")
    assert workbook["Shipment"]["B5"].value == "=B3*B4"
    assert workbook["Shipment"]["B6"].value == "=B2-B3"
    assert workbook["Decision Log"].max_row == 7
    assert workbook["Evidence"].max_row == 11
    decision_log = client.post(GUEST + "/export/decisions", json=history)
    assert decision_log.is_success
    assert "E08, E09, E10" in decision_log.text and "C-020 (60 pcs) remains on hold" in decision_log.text
    daily = client.post(GUEST + "/export/daily", json=history)
    assert daily.is_success
    pdf_text = " ".join(page.extract_text() for page in PdfReader(BytesIO(daily.content)).pages)
    assert PO in pdf_text and "1,140 pcs shipped" in pdf_text and "USD 7,980.00" in pdf_text and "60 pcs open" in pdf_text


def test_po_journey_sync_stays_private_and_never_enters_erp(client, monkeypatch):
    protect(client)
    before = client.get("/api/data").json()["orders"]
    assert client.get(SIGNED).status_code == 401
    assert client.get("/api/demo/lab/learning/journey").status_code == 404
    assert client.get("/api/company/test-tenant/lab/learning/journey").status_code == 404
    client.cookies.clear()
    monkeypatch.setattr(app.lab, "_hits", app.lab.Counter())

    def forbid_erp(*args, **kwargs):
        raise AssertionError("Lab PO journey entered live ERP code")

    with monkeypatch.context() as isolated:
        isolated.setattr(store, "workspace_engine", forbid_erp)
        isolated.setattr(app.access, "audit", forbid_erp)
        isolated.setattr(app.saas, "lookup", forbid_erp)
        auth = {"handle": "journey-learner", "password": PASSWORD}
        assert client.post(LEARNING + "/account/register", json=auth).is_success
        assert client.post(SIGNED + "/step", json={"version": 0, "answers": ANSWERS[0]}).json()["version"] == 1
        client.cookies.clear()
        assert client.post(LEARNING + "/account/login", json=auth).is_success
        assert client.get(SIGNED).json()["current"]["title"] == "Costing and quote"
        assert client.post(SIGNED + "/step", json={"version": 0, "answers": ANSWERS[1]}).status_code == 409
        assert client.post(SIGNED + "/step", json={"version": 1, "answers": ANSWERS[1]}).json()["version"] == 2
        assert client.post(SIGNED + "/export/excel", json={}).is_success
        evidence = client.get(LEARNING + "/progress").json()["practice"][0]
        assert evidence["journey"] and evidence["best"]["correct"] == 2
        client.cookies.clear()
        assert client.post(LEARNING + "/account/register", json=auth | {"handle": "journey-other"}).is_success
        assert client.get(SIGNED).json()["steps"] == []
        assert client.post(SIGNED + "/export/decisions", json={}).status_code == 422
        client.cookies.clear()
        assert client.post(LEARNING + "/account/login", json=auth).is_success
        assert client.post(SIGNED + "/reset", json={"version": 2}).json()["steps"] == []
        assert client.get(LEARNING + "/progress").json()["practice"][0]["best"]["correct"] == 2
    assert login(client, "manager", creds["manager"]).is_success
    assert client.get("/api/data").json()["orders"] == before

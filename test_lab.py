from io import BytesIO

from openpyxl import load_workbook

import app
import lab
import store
from test_erp import sign

pytest_plugins = ("test_erp",)


def test_lab_costing_stays_outside_erp_and_exports_formula_and_verified_values(client, monkeypatch):
    before = client.get("/api/data").json()["orders"]
    client.cookies.clear()

    def deny_erp(*args, **kwargs):
        raise AssertionError("Training request entered the ERP workspace")

    root = "/api/lab/tshirt"
    with monkeypatch.context() as isolated:
        isolated.setattr(store, "workspace_engine", deny_erp)
        isolated.setattr(app.access, "audit", deny_erp)
        isolated.setattr(app.saas, "lookup", deny_erp)
        response = client.get(root)
        assert response.is_success and "set-cookie" not in response.headers
        seed = response.json()
        assert seed["sheet"]["quantity"] == 1200
        answers = {"fabric": "3.024", "order_fabric": "302.40", "unit_cost": "2.2229", "fob": "2.6152"}
        draft = seed | {"answers": answers}
        response = client.post(root + "/check", json=draft)
        assert response.is_success, response.text
        result = response.json()
        assert result["correct"] == 3
        assert "kg/dozen" in result["feedback"][0]["hint"]
        assert result["quote"]["FOB"] == "2.6152"
        calculated = client.post(root + "/check", json=draft | {"answers": answers | {"fabric": "0.252"}}).json()
        assert calculated["correct"] == 4

        replacement = seed["sheet"] | {"body": seed["sheet"]["body"] | {"unit": "g/pc", "net": "240"}}
        assert client.post(root + "/check", json=draft | {"sheet": replacement}).json()["quote"] == result["quote"]
        invalid = seed["sheet"] | {"commission": "60", "margin": "40"}
        assert client.post(root + "/check", json=draft | {"sheet": invalid}).status_code == 422
        assert client.post(root + "/check", json=draft | {"order": 1}).status_code == 422
        assert client.post(root + "/check", content=b" " * 4097).status_code == 413
        assert client.get("/api/company/test-tenant/lab/tshirt").status_code == 404
        assert client.get("/api/demo/lab/tshirt").status_code == 404

        exported = client.post(root + "/export", json=draft)
        assert exported.is_success
        workbook = load_workbook(BytesIO(exported.content))
        assert workbook.sheetnames == ["Cost Sheet", "Assumptions", "Feedback"]
        costs = workbook["Cost Sheet"]
        assert costs["F2"].value == 302.4 and costs["G12"].value == 2.6152
        assert costs["H12"].data_type == "f" and "Assumptions!" in costs["H12"].value
        assert workbook["Feedback"]["D2"].value == "Review"

    assert client.get("/api/data").status_code == 401
    sign(client, "assistant")
    assert client.get("/api/data").json()["orders"] == before


def test_lab_request_limit_is_bounded(client, monkeypatch):
    original = lab.allow_request

    def allow_once(request, action, _limit):
        original(request, action, 1)

    monkeypatch.setattr(lab, "_hits", lab.Counter())
    monkeypatch.setattr(lab, "_window", -1)
    monkeypatch.setattr(lab, "allow_request", allow_once)
    root = "/api/lab/tshirt"
    payload = client.get(root).json() | {"answers": {"fabric": 0, "order_fabric": 0, "unit_cost": 0, "fob": 0}}
    assert client.post(root + "/check", json=payload).status_code == 200
    refused = client.post(root + "/check", json=payload)
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "60"

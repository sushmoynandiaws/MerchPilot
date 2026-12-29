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


def test_phase_two_drills_retries_costing_and_capstone_are_stateless(client, monkeypatch):
    before = client.get("/api/data").json()["orders"]
    client.cookies.clear()
    root = "/api/lab/"

    def deny_erp(*args, **kwargs):
        raise AssertionError("Phase 2 entered the live ERP data path")

    def attempt(slug, answers, variant=0, **extra):
        seed = client.get(root + slug, params={"variant": variant}).json()
        return seed | {"answers": answers, **extra}

    def send(slug, payload, action="check"):
        response = client.post(root + slug + "/" + action, json=payload)
        assert response.is_success, response.text
        return response

    def workbook(response):
        return load_workbook(BytesIO(response.content))

    drills = {
        "dozen-conversion": ("net_fabric", "0.2400"), "grams-conversion": ("net_fabric", "0.5200"),
        "fabric-waste": ("fabric", "0.2520"), "order-consumption": ("order_fabric", "302.40"),
        "button-cost": ("trim_cost", "0.1500"), "setup-allocation": ("setup_cost", "0.0900"),
        "full-unit-cost": ("unit_cost", "5.6888"), "break-even": ("break_even", "2.6581"),
        "target-fob": ("fob", "2.6152"),
    }
    with monkeypatch.context() as isolated:
        isolated.setattr(store, "workspace_engine", deny_erp)
        isolated.setattr(app.access, "audit", deny_erp)
        isolated.setattr(app.saas, "lookup", deny_erp)
        catalog = client.get(root + "catalog").json()
        assert {row["slug"] for row in catalog if row["kind"] == "drill"} == drills.keys()
        assert {row["slug"] for row in catalog if row["kind"] == "case"} == {"tshirt", "polo", "hoodie"}
        for slug, (key, answer) in drills.items():
            first = attempt(slug, {key: answer})
            first_result = send(slug, first).json()
            assert first_result["correct"] == 1 and len(first_result["feedback"]) == 1
            retry = attempt(slug, {key: answer}, variant=1)
            assert retry == attempt(slug, {key: answer}, variant=1)
            result = send(slug, retry).json()
            assert result["correct"] == 0 and result["feedback"][0]["expected"] != answer, slug
            retry["answers"][key] = result["feedback"][0]["expected"]
            assert send(slug, retry).json()["correct"] == 1

        tampered = attempt("button-cost", {"trim_cost": "0.15"})
        assert client.post(root + "button-cost/check", json=tampered | {"variant": 20}).status_code == 422
        tampered["sheet"]["quantity"] = 1
        assert client.post(root + "button-cost/check", json=tampered).status_code == 422
        assert client.get("/api/company/test-tenant/lab/catalog").status_code == 404

        polo = {"fabric": "0.252", "order_fabric": "302.40", "unit_cost": "2.5784", "fob": "3.0334"}
        hoodie = {"fabric": "0.5512", "order_fabric": "440.96", "unit_cost": "5.6888", "fob": "6.6927"}
        for slug, answers, trim_rows in (
            ("polo", polo, {"Buttons", "Placket interlining"}),
            ("hoodie", hoodie, {"Zipper", "Drawcord", "One-time setup"}),
        ):
            payload = attempt(slug, answers)
            assert send(slug, payload).json()["correct"] == 4
            sheet = workbook(send(slug, payload, "export"))["Cost Sheet"]
            rows = {row[0].value: row for row in sheet.iter_rows(min_row=2)}
            assert trim_rows <= rows.keys()
            assert rows["Target FOB"][6].value == float(answers["fob"])
            assert rows["Target FOB"][7].data_type == "f"
            if slug == "hoodie":
                assert rows["One-time setup"][6].value == 0.09 and "Assumptions!" in rows["One-time setup"][7].value

        capstone = "buyer-negotiation"
        payload = attempt(capstone, {"material_cost": "1.5184", **polo}, negotiation={
            "decision": "accept", "basis": "margin", "price": None, "note": "I accept the lower target",
        })
        bad = send(capstone, payload).json()["negotiation"]
        assert bad["score"] == 80 and bad["proposal_margin"] == "6.53"
        payload["negotiation"].update(decision="counteroffer", price="3.04", note="=Quote needs confirmation")
        correct = send(capstone, payload).json()["negotiation"]
        assert correct["score"] == 100 and correct["min_quote"] == "3.04"
        book = workbook(send(capstone, payload, "export"))
        assert book["Comparison"]["C3"].value == 3.04
        assert book["Negotiation"]["B4"].value == "=Quote needs confirmation"
        assert book["Negotiation"]["B4"].data_type == "s"
        assert book["Rubric"]["B2"].value == 25
        payload["negotiation"].update(decision="revise", basis="spec", price="2.83")
        revised = send(capstone, payload).json()["negotiation"]
        assert revised["score"] == 100 and revised["proposed_cost"] == "2.3984"
        payload["negotiation"].update(decision="clarify", basis="quantity", price=None)
        assert send(capstone, payload).json()["negotiation"]["proposal_margin"] is None

    assert client.get("/api/data").status_code == 401
    sign(client, "assistant")
    assert client.get("/api/data").json()["orders"] == before

from io import BytesIO
from unittest.mock import Mock

from openpyxl import load_workbook
from pypdf import PdfReader

import app
import lab_calculators as calc
import store

pytest_plugins = ("test_erp",)
URL = "/api/lab/calculators"

EXPECTED = {
    "gsm": 180, "roll-weight": 21.6, "roll-length": 100, "woven-gsm": 162.8,
    "cover": 16, "knit-gsm": 180, "loom": 90,
    "yarn-count": 16.4028, "denier": 150, "ply": 20, "twist": 944.8819,
    "draft": 50, "regain": 8.5, "yarn-booking": 320,
    "marker": 0.8453, "knit-consumption": 2.7216, "woven-consumption": 1.4764,
    "marker-efficiency": 75, "lays": 3, "thread": 31185, "cut-quantity": 1250,
    "smv": 0.5175, "line-efficiency": 75, "hourly-target": 90, "capacity": 720,
    "staffing": 40, "line-balance": 80, "downtime": 52.5,
    "liquor": 2280, "dye": 7.5, "bath-dose": 28.8, "pickup": 70,
    "shrinkage": 6, "pattern": 75, "batches": 0.525,
    "four-point": 20, "dhu": 9, "defective": 6, "rft": 92, "aql": 2,
    "rework": 30, "reinspection": 10, "fob": 6.9882, "margin": 12.1429,
    "cpm": 0.0625, "cm": 0.96, "fabric-price": 4.8842, "target-fabric": 9.875,
    "print": 0.315, "cbm": 1.68, "cartons": 21, "gross-weight": 351,
    "air-weight": 14, "container": 270, "landed": 8.23, "balance": 420,
}


def test_calculator_examples_practice_and_downloads():
    tools = calc.catalog_data()
    assert len(tools) == len(EXPECTED) == 56
    assert len({tool["group"] for tool in tools}) == 8
    for t in tools:
        key = t["slug"]
        data = [str(f[3]) for f in t["inputs"]]
        results = calc.solve(t, data)
        assert results == t["example"]
        assert results[-1]["value"] == str(EXPECTED[key]), key
        assert len({calc.solve(t, v)[-1]["value"] for v in [data, *t["exercises"]]}) == 7
        assert len(t["steps"]) >= 2 and all(t["note"]) and all(t["title"])
        sheet = load_workbook(BytesIO(calc.workbook(t, data, results).body))["Calculator"]
        assert sheet["E2"].value == float(data[0])
        for row in list(sheet.rows)[len(data)+1:]:
            assert row[4].data_type == "f"
            assert "CEIL(" not in row[4].value and "FLOOR(" not in row[4].value
        assert sheet.cell(sheet.max_row, 7).value == EXPECTED[key]
        pdf = PdfReader(BytesIO(calc.pdf(t, data, results).body))
        assert len(pdf.pages) == 1 and t["title"][0] in pdf.pages[0].extract_text()


def test_calculator_api_isolated_and_validated(client, monkeypatch):
    client.cookies.clear()
    blocked = Mock(side_effect=AssertionError("Calculator touched ERP"))
    monkeypatch.setattr(store, "workspace_engine", blocked)
    monkeypatch.setattr(app.access, "audit", blocked)
    monkeypatch.setattr(app.saas, "lookup", blocked)
    assert len(client.get(URL).json()) == 56

    def send(tool, values, action="solve", **extra):
        return client.post(f"{URL}/{tool}/{action}", json={"values": values, **extra})

    for slug, values in [
        ("gsm", ["0", "1"]), ("gsm", ["1", "0"]), ("gsm", ["=1+1", "100"]),
        ("gsm", ["1", "1e308"]), ("gsm", ["1", "NaN"]), ("gsm", [True, "1"]),
        ("gsm", ["1"]), ("gsm", ["1", "2", "3"]), ("staffing", ["3.1", "1", "2", "50"]),
        ("reinspection", ["60", "49", "12"]), ("line-balance", ["99", "2", "41"]),
        ("marker-efficiency", ["13", "8", "150"]), ("fob", ["5", "90", "10"]),
        ("yarn-booking", ["10", "100", "3"]), ("aql", ["10", "8", "1"]),
        ("target-fabric", ["1", "40", "80", "2", "1"]),
    ]:
        assert send(slug, values).status_code == 422
    assert send("gsm", ["2", "100"], "xlsx", formula="=2").status_code == 422
    assert send("unknown", ["1"]).status_code == 404
    assert send("gsm", ["2.12", "100"]).json()[-1]["value"] == "212"
    assert send("yarn-booking", ["9.5", "5", "0.1"]).json()[-1]["value"] == "100"
    assert send("shrinkage", ["100", "102"]).json()[-1]["value"] == "-2"
    assert send("aql", ["11", "200", "10"]).json()[-1]["value"] == "-1"
    assert send("gsm", ["2.12", "100"], "pdf").content.startswith(b"%PDF")
    xlsx = send("gsm", ["2.12", "100"], "xlsx")
    assert load_workbook(BytesIO(xlsx.content))["Calculator"]["E5"].value == "=E2 / E4"
    blocked.assert_not_called()

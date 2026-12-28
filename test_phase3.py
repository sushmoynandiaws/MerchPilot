from datetime import date
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook

import advanced
from domain import today
from test_automation import creds, login, protect
from test_merch import post

pytest_plugins = ("test_automation",)


def test_copilot_context_calculations_and_exports(c):
    query = "PO-7801-এর quantity ২০০ পিস বাড়ালে অতিরিক্ত কত টাকা লাগবে?"
    result = c.post("/api/copilot", json={"question": query}).raise_for_status().json()
    assert result["intent"] == "impact"
    estimate = result["rows"][0]
    assert estimate["scenario_quantity"] == 1200
    assert Decimal(estimate["order_value_change"]) == 930
    assert estimate["extra_total_cost"] is None
    assert result["sources"] == [{"order": 1, "line": 0, "reference": "PO-7801"}]
    followup = {"question": "What about 1500 instead?", "focus": result["focus"]}
    scenario = c.post("/api/copilot", json=followup).raise_for_status().json()
    assert scenario["rows"][0]["baseline_quantity"] == 1000
    assert scenario["rows"][0]["scenario_quantity"] == 1500
    for fmt, header in [("pdf", b"%PDF"), ("xlsx", b"PK")]:
        assert c.post(
            "/api/copilot", json=followup | {"format": fmt}
        ).content.startswith(header)
    q = c.post(
        "/api/copilot",
        json={"question": "আজকে কোন পাঁচটি order সবচেয়ে বেশি priority দেওয়া উচিত?"},
    ).json()
    assert 0 < len(q["rows"]) <= 5 and q["intent"] == "priority"
    assert [r["due"] for r in q["rows"]] == sorted(r["due"] for r in q["rows"])
    protect(c)
    employee = {
        "login": "briefing-user",
        "name": "Briefing User",
        "password": "test-user-password123",
        "buyers": ["Northline"],
        "department": "Reporting",
    }
    c.post("/api/staff", json=employee).raise_for_status()
    login(c, "briefing-user", employee["password"]).raise_for_status()
    scoped = c.post(
        "/api/copilot",
        json={
            "question": "What about that order?",
            "focus": {"intent": "orders", "ref": "PO-7802"},
        },
    ).json()
    assert not scoped["rows"] and not scoped["sources"]
    assert "PO-7802" not in c.get("/api/briefing").text
    assert c.get("/api/planning/capacity").status_code == 403
    assert c.get("/api/planning/suppliers").status_code == 403
    assert c.get("/api/planning/delivery?order=2").status_code == 403
    assert c.post("/api/merch/simulate", json={"order": 2}).status_code == 403
    assert "PO-7802" not in c.get("/api/planning/delivery").text
    assert not c.get("/api/bi/trends", params={"buyer": "Atelier Rue"}).json()["risks"]
    login(c, "manager", creds["manager"]).raise_for_status()
    c.post(
        "/api/staff", json=employee | {"department": "Production", "version": 1}
    ).raise_for_status()
    login(c, "briefing-user", employee["password"]).raise_for_status()
    assert (
        c.get("/api/briefing").status_code == c.get("/api/bi/trends").status_code == 403
    )


def test_briefing_and_analytics_follow_live_records(c):
    order = c.get("/api/data").json()["orders"][0]
    c.post(
        "/api/orders/1",
        json={
            "action": "task",
            "version": order["version"],
            "owner": "Nila",
            "due": today(-1),
            "reason": "Confirm box labels",
        },
    ).raise_for_status()
    data = c.get("/api/briefing").raise_for_status().json()
    assert (
        data["signals"]["escalated"]
        == c.get("/api/data").json()["signals"]["escalated"]
    )
    assert any(x["next"] == "Confirm box labels" for x in data["priorities"])
    wb = load_workbook(BytesIO(c.get("/api/briefing?format=xlsx").content))
    assert "Shipment watch" in wb.sheetnames
    assert any("Confirm box labels" in row for row in wb["Daily priorities"].values)
    trends = c.get(
        "/api/bi/trends", params={"period": "7", "factory": order["factory"]}
    ).json()
    assert len(trends["production"]) == 7 and trends["end"] == today()
    assert sum(x["packed"] for x in trends["production"]) > 0
    assert c.get("/api/bi/trends?period=7&format=pdf").content.startswith(b"%PDF")
    login(c, "reviewer")
    post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Buyer receivable",
            "reference": "INV-RANK",
            "party": order["buyer"],
            "issued": today(-5),
            "due": today(-1),
            "amount": "500",
        },
        order=1,
    )
    balances = c.get("/api/bi/trends").json()["receivables"]
    answer = c.post(
        "/api/copilot",
        json={"question": "Which buyer has the highest outstanding balance?"},
    ).json()
    assert answer["rows"] == balances
    assert (
        balances[0]["buyer"] == order["buyer"]
        and Decimal(balances[0]["overdue"]) == 500
    )
    assert answer["sources"][0]["order"] == 1


def test_last_month_uses_dispatch_dates_and_excludes_unknown():
    rows = [
        {"factory": "A", "on_time": False, "departure": "2026-10-24"},
        {"factory": "B", "on_time": True, "departure": "2026-10-28"},
        {"factory": "B", "on_time": None, "departure": "2026-10-30"},
        {"factory": "C", "on_time": False, "departure": "2026-11-01"},
    ]
    assert advanced.delivery_rank(rows, date(2026, 10, 1), date(2026, 10, 31)) == [
        {"factory": "A", "completed": 1, "late": 1, "on_time_pct": 0},
        {"factory": "B", "completed": 1, "late": 0, "on_time_pct": 100},
    ]

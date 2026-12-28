from decimal import Decimal as D
from io import BytesIO

from openpyxl import load_workbook

from domain import today
from test_advanced import write
from test_merch import post

pytest_plugins = ("test_automation",)


def materials(c):
    return post(
        c,
        {
            "kind": "BOM",
            "materials": [
                {
                    "category": "Fabric",
                    "item": "Cotton",
                    "supplier": "Mill",
                    "unit": "kg",
                    "consumption": "0.5",
                    "rate": "4",
                }
            ],
        },
        order=2,
    )


def test_capacity_revision_and_approved_backlog(c):
    profile = dict(
        kind="Capacity",
        factory="Delta Knits",
        specialization="Tee",
        certificates="Audit",
        expiry=today(60),
        rating=4,
        start=today(),
        end=today(30),
        capacity=4500,
        booked=100,
        attachment="data:application/pdf;base64,JVBERi0xLjQKJSVFT0Y=",
    )
    original = post(c, profile)
    revision = post(c, profile | {"capacity": 4000})
    post(c, profile | {"start": today(2), "end": today(45)}, 422)
    assert revision["revision"] > original["revision"]
    result = c.get("/api/planning/capacity").raise_for_status().json()
    assert len(result["windows"]) == 1
    window = result["windows"][0]
    assert window["revision"] == revision["revision"]
    assert (
        next(l for l in window["lines"] if l["reference"] == "PO-7801")["remaining"]
        == 1000
    )
    assert window["available"] == 3900 - sum(l["remaining"] for l in window["lines"])
    assert c.get("/api/planning/capacity?format=xlsx").content.startswith(b"PK")


def test_profit_scenario_is_read_only(c):
    materials(c)
    cost = post(
        c, {"kind": "Costing", "cm": "1.8", "commission_pct": 5, "offer": 6}, order=2
    )
    baseline = c.get("/api/data").json()["revision"]
    settings = {
        "order": 2,
        "quantity": 2200,
        "price": "6.50",
        "commission_pct": "10",
        "unit_cost": "4",
    }
    sim = c.post("/api/merch/simulate", json=settings).raise_for_status().json()
    assert sim["currency"] == "USD" and sim["cost_revision"] == cost["revision"]
    assert D(sim["baseline"]["price"]) == D("5.65")
    assert D(sim["scenario"]["profit"]) == 4070
    assert D(sim["scenario"]["break_even"]) == D("4.4445")
    assert (
        c.post(
            "/api/merch/simulate", json=settings | {"commission_pct": 100}
        ).status_code
        == 422
    )
    assert c.get("/api/data").json()["revision"] == baseline


def test_supplier_rejection_does_not_enter_warehouse_and_late_completion_is_counted(c):
    materials(c)
    write(c, dict(kind="Supplier", name="Mill", contact="Local", category="Fabric"))
    po = write(
        c,
        dict(
            kind="Purchase order",
            order=2,
            line=0,
            reference="MAT4",
            supplier="Mill",
            item="Cotton",
            unit="kg",
            quantity=50,
            unit_price=4,
            due=today(-1),
        ),
    )
    rejected = write(
        c,
        dict(
            kind="Goods receipt",
            purchase=po["revision"],
            reference="ALL-REJECTED",
            quantity=0,
            rejected_quantity=50,
            received=today(-1),
        ),
    )
    before = c.get("/api/advanced").raise_for_status().json()
    assert all(r["receipt"] != rejected["revision"] for r in before["lots"])
    assert c.get("/api/ledger").is_success
    before = c.get("/api/planning/suppliers").raise_for_status().json()
    assert before["scorecard"][0]["incomplete"] == 1
    write(
        c,
        dict(
            kind="Goods receipt",
            purchase=po["revision"],
            reference="REPLACEMENT",
            quantity=50,
            rejected_quantity=0,
            received=today(),
        ),
    )
    after = c.get("/api/planning/suppliers").raise_for_status().json()
    assert (
        after["scorecard"][0]["late_completed"]
        == after["scorecard"][0]["rejected_receipts"]
        == 1
    )
    assert after["scorecard"][0]["otif_pct"] == 0
    assert (
        D(after["evidence"][0]["accepted"]) == 50
        and D(after["evidence"][0]["rejected"]) == 50
    )
    assert c.get("/api/ledger").is_success


def test_forecast_uses_movements_and_approval_holds_and_syncs(c):
    result = (
        c.get("/api/planning/delivery?order=2&line=0")
        .raise_for_status()
        .json()["predictions"][0]
    )
    assert result["status"] == "Likely late"
    assert (
        result["packing_days_observed"] >= 3
        and result["projected_dispatch"] > result["target"]
    )
    blocked = c.get("/api/planning/delivery?order=1&line=0").json()["predictions"][0]
    assert blocked["status"] == "Blocked" and blocked["projected_dispatch"] is None
    body = {"question": "Predict delivery for PO-7802"}
    copilot = c.post("/api/copilot", json=body).raise_for_status().json()
    assert copilot["intent"] == "forecast"
    assert copilot["rows"][0]["projected_dispatch"] == result["projected_dispatch"]
    brief = load_workbook(BytesIO(c.get("/api/briefing?format=xlsx").content))
    assert "forecast" in next(brief["Shipment watch"].values)

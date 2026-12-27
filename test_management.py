from io import BytesIO

from openpyxl import load_workbook

import office
from domain import today
from test_automation import login

pytest_plugins = ("test_automation",)


def workbook(*rows):
    original = {
        "Buyer": "Northline",
        "PO": "MGMT-01",
        "Factory": "Delta Knits",
        "Owner": "Lia",
        "Style": "Basic polo",
        "Colour": "Navy",
        "Quantity": 100,
        "Unit price": 4,
        "Currency": "USD",
        "Delivery": today(10),
        "Sizes": "S:100",
        "Packaging": 0,
        "GSM": 210,
        "Line total": 400,
    }
    data = office.workbook(
        {"Orders": [{k: (original | row).get(k) for k in office.HEAD} for row in rows]}
    )
    return {"file": ("management.xlsx", data)}


def test_partner_revision_approval_and_excel_history(c):
    created = c.post(
        "/api/partners",
        json={"kind": "Buyer", "name": "New Buyer", "contact": "contact@example.test"},
    )
    assert created.is_success, created.text
    assert (
        c.post("/api/partners", json={"kind": "Buyer", "name": "new buyer"}).status_code
        == 422
    )
    buyer = created.json()
    url = f"/api/partners/{buyer['id']}"
    edit = {
        "status": "Archived",
        "code": "NB",
        "display_name": "New Buyer Ltd",
        "country": "Bangladesh",
        "contact": "buy@example.test",
        "reason": "Stopped new sourcing",
        "version": buyer["version"],
    }
    assert c.post(url, json=edit).status_code == 403

    file = workbook({"Buyer": "New Buyer"})
    preview = c.post("/api/excel/preview", files=file).json()
    assert preview["orders"] == 1
    login(c, "reviewer")
    before = c.get("/api/data").json()["revision"]
    saved = c.post(url, json=edit)
    assert saved.is_success, saved.text
    assert c.post(url, json=edit).status_code == 409
    assert c.get("/api/data").json()["revision"] != before
    assert c.get(url + "/history").json()[0]["reason"] == edit["reason"]
    rejected = c.post(
        "/api/excel/import", files=file, data={"preview": preview["preview"]}
    )
    assert rejected.status_code == 409
    assert (
        "archived"
        in c.post("/api/excel/preview", files=file).json()["rows"][0]["Details"]
    )

    saved = c.post(
        url,
        json=edit
        | {
            "status": "Active",
            "version": saved.json()["version"],
            "reason": "Reopened sourcing",
        },
    )
    assert saved.is_success
    mixed = workbook({"Buyer": "New Buyer"}, {"PO": "BAD", "Sizes": "S:50"})
    peek = c.post("/api/excel/preview", files=mixed).json()
    assert peek["exceptions"] == 1 and peek["orders"] == 1
    assert (
        c.post(
            "/api/excel/import",
            files=mixed,
            data={"preview": peek["preview"], "strict": "true"},
        ).status_code
        == 422
    )
    assert not c.get("/api/data").json()["importBatches"]
    uploaded = c.post(
        "/api/excel/import", files=mixed, data={"preview": peek["preview"]}
    )
    assert uploaded.is_success, uploaded.text
    upload = uploaded.json()
    oid = upload["created"][0]["id"]
    assert upload["rows"][0]["Status"] == "Imported"
    assert (
        c.post(
            "/api/excel/import", files=mixed, data={"preview": peek["preview"]}
        ).status_code
        == 409
    )
    data = c.get("/api/data").json()
    assert data["importBatches"][0]["created"][0]["id"] == oid
    assert (
        str(upload["batch"])
        in next(o for o in data["orders"] if o["id"] == oid)["lines"][0]["docs"][0][
            "text"
        ]
    )

    assert c.post(url, json=edit | {"version": saved.json()["version"]}).is_success
    order = next(o for o in c.get("/api/data").json()["orders"] if o["id"] == oid)
    assert order["buyer"] == "New Buyer"
    quality = next(r for r in c.get("/api/work").json()["quality"] if r["oid"] == oid)
    flag = next(r for r in quality["flags"] if r["category"] == "Master data")
    assert flag["partner"] == buyer["id"]
    report = c.post(
        "/api/report",
        json={
            "ids": [oid],
            "view": "Data exceptions",
            "end": today(),
            "format": "json",
        },
    ).json()
    assert flag["detail"] in [r["Exception"] for r in report["rows"]]
    assert [oid, 0] in report["links"]


def test_report_outputs_respect_preview_and_date_scope(c):
    ids = [o["id"] for o in c.get("/api/data").json()["orders"]]
    args = {
        "ids": ids,
        "view": "Production movements",
        "start": today(-2),
        "end": today(),
    }
    preview = c.post("/api/report", json=args | {"format": "json"})
    assert preview.is_success, preview.text
    data = preview.json()
    assert all(args["start"] <= r["Date"] <= args["end"] for r in data["rows"])
    assert data["rows"] and len(data["links"]) == len(data["rows"])
    for fmt in ("csv", "pdf", "xlsx"):
        export = c.post(
            "/api/report", json=args | {"format": fmt, "preview": data["preview"]}
        )
        assert export.is_success, export.text
        if fmt == "xlsx":
            sheet = load_workbook(BytesIO(export.content)).active
            assert len(data["rows"]) + 2 == sheet.max_row
        elif fmt == "pdf":
            assert export.content.startswith(b"%PDF-")
        else:
            assert export.content.decode("utf-8-sig").startswith("Date,Order,PO,")
    assert (
        c.post(
            "/api/report", json=args | {"format": "csv", "preview": "stale"}
        ).status_code
        == 409
    )

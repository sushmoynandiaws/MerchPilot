from domain import today
from test_automation import login
from test_management import workbook

pytest_plugins = ("test_automation",)


def test_buyer_alias_keeps_order_ids_reports_and_workbooks(c):
    original = c.post(
        "/api/partners", json={"kind": "Buyer", "name": "Northline Old"}
    ).json()
    target = next(
        p for p in c.get("/api/data").json()["partners"] if p["name"] == "Northline"
    )
    file = workbook({"Buyer": original["name"]})
    imported = c.post("/api/excel/import", files=file)
    assert imported.is_success, imported.text
    oid = imported.json()["created"][0]["id"]
    body = {
        "target": target["id"],
        "source_version": original["version"],
        "target_version": target["version"],
        "reason": "Same company",
    }
    url = f"/api/partners/{original['id']}/merge/"
    assert c.post(url + "commit", json=body).status_code == 403
    login(c, "reviewer")
    preview = c.post(url + "preview", json=body)
    assert (
        preview.is_success
        and preview.json()["orders"] == 1
        and not preview.json()["conflicts"]
    )
    staged = workbook({"Buyer": original["name"], "PO": "ALIAS-NEW"})
    before = c.post("/api/excel/preview", files=staged).json()
    merged = c.post(url + "commit", json=body)
    assert merged.is_success, merged.text
    assert (
        c.post(
            "/api/excel/import", files=staged, data={"preview": before["preview"]}
        ).status_code
        == 409
    )
    order = next(o for o in c.get("/api/data").json()["orders"] if o["id"] == oid)
    assert order["buyer"] == original["name"] and order["buyer_master"] == "Northline"
    assert c.get(f"/api/orders/{oid}/events").is_success
    assert c.post(url + "commit", json=body).status_code in (409, 422)
    data = c.get("/api/data").json()
    assert data["importBatches"][0]["created"][0]["id"] == oid
    report = c.post(
        "/api/report", json={"ids": [oid], "end": today(), "format": "json"}
    ).json()
    assert (
        report["links"] == [[oid, 0]]
        and "Northline (recorded as Northline Old)"
        in report["rows"][0]["Buyer / factory"]
    )
    row = c.post("/api/excel/preview", files=workbook({"Buyer": "Northline"})).json()[
        "rows"
    ][0]
    assert row["Status"] == "Matched" and row["Order ID"] == oid
    new = c.post("/api/excel/import", files=staged)
    assert new.is_success and new.json()["created"][0]["buyer"] == "Northline"
    assert (
        c.get(f"/api/partners/{original['id']}/history").json()[0]["after"][
            "merged_into"
        ]
        == target["id"]
    )


def test_merge_collision_does_not_mutate_source(c):
    source = c.post(
        "/api/partners", json={"kind": "Buyer", "name": "Second Northline"}
    ).json()
    target = next(
        p for p in c.get("/api/data").json()["partners"] if p["name"] == "Northline"
    )
    for name in (source["name"], target["name"]):
        r = c.post(
            "/api/excel/import", files=workbook({"Buyer": name, "PO": "Collision-1"})
        )
        assert r.is_success, r.text
    login(c, "reviewer")
    url = f"/api/partners/{source['id']}/merge/"
    proposal = {
        "target": target["id"],
        "source_version": source["version"],
        "target_version": target["version"],
        "reason": "Review",
    }
    preview = c.post(url + "preview", json=proposal)
    assert preview.json()["conflicts"] == ["collision-1"]
    assert c.post(url + "commit", json=proposal).status_code == 422
    assert (
        next(
            p for p in c.get("/api/data").json()["partners"] if p["id"] == source["id"]
        )["status"]
        == "Active"
    )


def test_factory_merge_keeps_source_documents_and_invoice_party(c):
    factory = c.post(
        "/api/partners", json={"name": "Delta Legacy", "kind": "Factory"}
    ).json()
    target = next(
        p for p in c.get("/api/data").json()["partners"] if p["name"] == "Delta Knits"
    )
    file = workbook({"Factory": factory["name"], "PO": "FACTORY-MERGE"})
    result = c.post("/api/excel/import", files=file)
    assert result.is_success, result.text
    oid = result.json()["created"][0]["id"]
    login(c, "reviewer")
    merge = c.post(
        f"/api/partners/{factory['id']}/merge/commit",
        json={
            "target": target["id"],
            "source_version": factory["version"],
            "target_version": target["version"],
            "reason": "Same facility",
        },
    )
    assert merge.is_success, merge.text
    order = next(o for o in c.get("/api/data").json()["orders"] if o["id"] == oid)
    assert (
        order["factory"] == "Delta Legacy" and order["factory_master"] == "Delta Knits"
    )
    assert (
        c.post("/api/excel/preview", files=workbook({"PO": "FACTORY-MERGE"})).json()[
            "rows"
        ][0]["Order ID"]
        == oid
    )
    assert (
        c.get(f"/api/partners/{target['id']}/history").json()[0]["after"]["id"]
        == factory["id"]
    )
    from test_merch import post

    invoice = post(
        c,
        {
            "kind": "Financial invoice",
            "invoice_type": "Factory payable",
            "party": "Delta Legacy",
            "reference": "Legacy invoice",
            "issued": today(),
            "due": today(10),
            "amount": "100",
        },
        order=oid,
    )
    assert invoice["party"] == "Delta Legacy"

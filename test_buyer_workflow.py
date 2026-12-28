from test_automation import creds, login, protect
from test_merch import post
from domain import today

pytest_plugins = ("test_automation",)


def test_po_7801_buyer_templates_and_portal(c):
    def put(path, body, status=200):
        response = c.post("/api/" + path, json=body)
        assert response.status_code == status, response.text
        return response.json()

    def order():
        return next(
            o for o in c.get("/api/data").json()["orders"] if o["ref"] == "PO-7801"
        )

    initial = order()
    oid = initial["id"]
    factory_a, factory_b = initial["factory"], "Meghna Apparel"
    old_delivery = initial["lines"][0]["buyer"]["delivery"]
    login(c, "reviewer")
    put(
        f"orders/{oid}/factory-split",
        {
            "version": initial["version"],
            "line": 0,
            "reason": "Verify buyer workflow for PO-7801",
            "allocations": [
                {
                    "factory": factory_a,
                    "qty": 700,
                    "sizes": {"S": 140, "M": 420, "L": 140},
                },
                {
                    "factory": factory_b,
                    "qty": 500,
                    "sizes": {"S": 100, "M": 300, "L": 100},
                },
            ],
        },
    )

    def act(index, action, **fields):
        return put(
            f"orders/{oid}",
            {"line": index, "version": order()["version"], "action": action, **fields},
        )

    def approve_supplier(index, qty, delivery):
        act(
            index,
            "document",
            kind="Supplier",
            values={"qty": qty, "delivery": delivery},
            text=f"Factory confirms {qty} pieces for {delivery}",
        )
        act(
            index,
            "approve",
            fields=order()["lines"][index]["eligible"],
            reason="Verify factory confirmation",
        )

    for index, qty in enumerate((700, 500)):
        approve_supplier(index, qty, old_delivery)

    defaults = c.get("/api/ta-templates").json()["defaults"]
    template = {
        "buyer": initial["buyer"],
        "name": "Buyer basics",
        "offsets": {
            stage: offset
            for stage, offset in zip(defaults, (28, 21, 14, 12, 2, 0), strict=True)
        },
    }
    put("ta-templates", template | {"offsets": defaults | {"Shipment": 2}}, 422)
    template_id = put("ta-templates", template)["id"]
    other = put("ta-templates", template | {"buyer": "Atelier Rue"})["id"]
    apply = {
        "oid": oid,
        "line": 1,
        "version": order()["version"],
        "template_version": 1,
    }
    put("ta-templates/apply", apply | {"template": other}, 422)
    put("ta-templates/apply", apply | {"template": template_id})
    for line in order()["lines"]:
        assert line["plan"]["template"]["name"] == template["name"]
    put(
        "ta-templates",
        template | {"id": template_id, "version": 1, "name": "Revised template"},
    )
    assert order()["lines"][0]["plan"]["template"]["name"] == template["name"]

    pp = post(
        c,
        {
            "kind": "Sample request",
            "sample_type": "PP",
            "round": 1,
            "quantity": 2,
            "factory": factory_b,
            "due": today(2),
        },
        order=oid,
        line=1,
    )
    event = {
        "kind": "Sample update",
        "sample_request": pp["revision"],
        "event_date": today(),
    }
    post(c, event | {"status": "Made"}, order=oid, line=1)
    post(
        c,
        event | {"status": "Sent", "courier": "QA Courier", "tracking": "QA-PP"},
        order=oid,
        line=1,
    )
    post(c, event | {"status": "Received"}, order=oid, line=1)
    protect(c)
    pw = "buyer-portal-example-pass"
    for name, buyer in (
        ("portal-north", initial["buyer"]),
        ("portal-outside", "Atelier Rue"),
    ):
        put(
            "portal/admin",
            {
                "login": name,
                "role": "Buyer",
                "partner": buyer,
                "name": name,
                "password": pw,
            },
        )

    def enter(name):
        put("portal/login", {"login": name, "password": pw})

    def buyer_order():
        return next(
            o for o in c.get("/api/portal/data").json()["orders"] if o["id"] == oid
        )

    enter("portal-outside")
    assert all(o["id"] != oid for o in c.get("/api/portal/data").json()["orders"])
    revision = {
        "order": oid,
        "line": 0,
        "kind": "Delivery revision",
        "event_date": today(),
        "requested_delivery": today(10),
        "notes": "Buyer requests the later date",
    }
    put("portal/submit", revision, 403)

    enter("portal-north")
    buyer = buyer_order()
    assert buyer["summary"] == {"requested": 1200, "packed": 0, "shipped": 0}
    assert [line["factory"] for line in buyer["lines"]] == [factory_a, factory_b]
    assert buyer["lines"][1]["samples"][0]["ready_for_buyer"]
    decision = {
        "order": oid,
        "line": 1,
        "kind": "Sample approval",
        "event_date": today(),
        "sample_request": pp["revision"],
        "decision": "Approved",
        "notes": "PP approved by buyer",
    }
    sample_submission = put("portal/submit", decision)["id"]
    put("portal/submit", decision | {"decision": "Changes needed"}, 422)
    delivery_submission = put("portal/submit", revision)["id"]
    put("portal/submit", revision | {"line": 1, "requested_delivery": today(11)}, 422)
    pending = buyer_order()
    assert pending["lines"][1]["samples"][0]["awaiting_review"]
    assert all(
        line["delivery_status"]["pending"] == today(10) for line in pending["lines"]
    )
    assert all(
        line["delivery_status"]["confirmed"] == old_delivery
        for line in pending["lines"]
    )

    login(c, "reviewer", creds["reviewer"])

    def report(view):
        return put(
            "report",
            {
                "ids": [oid],
                "end": today(16),
                "start": today(-60),
                "view": view,
                "format": "json",
            },
        )

    assert {"Review buyer sample decision", "Review buyer delivery revision"} <= {
        r["Action"] for r in report("Follow-ups")["rows"]
    }
    for submission in (sample_submission, delivery_submission):
        put(
            "portal/review",
            {
                "id": submission,
                "decision": "Accept",
                "reason": "Verified buyer request",
            },
        )
    assert all(
        line["confirmed"]["delivery"] == old_delivery for line in order()["lines"]
    )
    assert all(line["buyer"]["delivery"] == today(10) for line in order()["lines"])
    assert report("Follow-ups")["rows"]
    assert not any(
        r["Action"].startswith("Review buyer") for r in report("Follow-ups")["rows"]
    )

    for index, qty in enumerate((700, 500)):
        approve_supplier(index, qty, today(10))
    report_rows = report("Milestones")["rows"]
    inspections = [r for r in report_rows if r["Milestone"] == "Inspection"]
    assert len(inspections) == 2
    assert all(
        r["Buyer template"] == template["name"] and r["Due"] == today(8)
        for r in inspections
    )
    assert [r["Status"] for r in report_rows if r["Milestone"] == "Buyer approval"] == [
        "Open",
        "Complete",
    ]
    assert (
        len(
            [
                r
                for r in report("PO revisions")["rows"]
                if r["Field"] == "Delivery" and r["Approved"] == today(10)
            ]
        )
        == 2
    )
    post(
        c,
        {
            "kind": "Release production",
            "sample_request": pp["revision"],
            "evidence": "Reviewed portal PP approval",
        },
        order=oid,
        line=1,
    )

    enter("portal-north")
    for line in buyer_order()["lines"]:
        assert line["delivery_status"]["confirmed"] == today(10)
        assert line["delivery_status"]["previous"] == old_delivery
        assert line["delivery_status"]["pending"] is None
    assert buyer_order()["lines"][1]["samples"][0]["status"] == "Approved"

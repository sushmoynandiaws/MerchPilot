import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

import app
import file_store
import saas
import store as db
import vault
from domain import today
from test_automation import creds

PASSWORD = "company-owner-test-password"
STAFF = "company-staff-test-password"
HEADERS = {"x-merchpilot": "1"}


def test_company_onboarding_billing_and_isolation(tmp_path, monkeypatch):
    url = os.getenv("MERCH_SAAS_TEST_DATABASE_URL") or (
        "sqlite:///" + str(tmp_path / "platform.db")
    )
    monkeypatch.setattr(db, "engine", db.database_engine(url))
    monkeypatch.setattr(app, "passwords", creds)
    monkeypatch.setenv("MERCH_COMPANY_DIR", str(tmp_path / "companies"))
    monkeypatch.setenv("ERP_VAULT_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ERP_RUN_JOBS", "0")
    monkeypatch.setenv("SEED_DEMO", "0")

    def check(response, status=200):
        assert response.status_code == status, response.text[:450]
        return response.json()

    def portal_login(path, password, login="manager", expected=200):
        return check(
            c.post(path + "login", json={"role": login, "password": password}), expected
        )

    with TestClient(app.app, headers=HEADERS) as c:
        check(c.get("/api/saas/admin"), 401)
        portal_login("/api/", creds["manager"])
        check(
            c.post(
                "/api/saas/admin/settings",
                json={
                    "price": 2500,
                    "payee": "Example test payee",
                    "instructions": "Test routing details",
                },
            )
        )

        def create(slug, name, password):
            data = {"slug": slug, "name": name, "email": slug + "@example.test"}
            invitation = check(c.post("/api/saas/admin/invite", json=data))
            check(c.post("/api/saas/admin/invite", json=data), 409)

            def token(result):
                return parse_qs(urlsplit(result["link"]).fragment)["invite"][0]

            replacement = check(c.post("/api/saas/admin/reissue/" + slug, json={}))
            payload = {"slug": slug, "token": token(invitation), "password": password}
            check(c.post("/api/saas/activate", json=payload), 422)
            payload["token"] = token(replacement)
            check(c.post("/api/saas/activate", json=payload))
            check(c.post("/api/saas/activate", json=payload), 422)
            path = "/api/company/" + slug + "/"
            check(c.get(path + "data"), 401)
            portal_login(path, password)
            return path

        suffix = secrets.token_hex(3)
        a, b = "alpha-" + suffix, "beta-" + suffix
        A = create(a, "Alpha Apparel", PASSWORD)
        B = create(b, "Beta Apparel", PASSWORD + "-b")
        check(c.get(A + "saas/admin"), 403)
        check(c.get("/api/company/invalid-company/data"), 404)
        check(c.get(A + "data"))  # Signing into B kept the independent A session.
        portal_login(B, PASSWORD, expected=403)
        portal_login(A, creds["manager"], expected=403)

        for path in (A, B):
            check(
                c.post(
                    path + "staff",
                    json={
                        "login": "operator",
                        "name": "QA Operator",
                        "department": "Merchandising",
                        "buyers": [],
                        "password": STAFF + path[-3:-1],
                    },
                )
            )
            assert check(c.get(path + "data"))["orders"] == []

        assert check(c.get(A + "session"))["company"]["active_until"] == today(14)
        alpha_cookie = next(
            cookie.value for cookie in c.cookies.jar if cookie.name.endswith("-" + a)
        )
        beta_cookie = next(
            cookie.name for cookie in c.cookies.jar if cookie.name.endswith("-" + b)
        )
        with TestClient(c.app, headers=HEADERS) as visitor:
            visitor.cookies.set(beta_cookie, alpha_cookie)
            check(visitor.get(B + "data"), 401)

        billing_path = "saas/billing/invoices"

        def request_invoice():
            return check(c.post(A + billing_path, json={}))["id"]

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, retry = list(executor.map(lambda i: request_invoice(), range(2)))
        assert first == retry
        second = check(c.post(B + billing_path, json={}))["id"]
        assert second > first
        detail = A + billing_path + "/" + str(first)
        assert c.get(detail + "/pdf").content.startswith(b"%PDF")
        check(c.get(B + billing_path + "/" + str(first) + "/pdf"), 404)
        check(
            c.post(
                B + billing_path + "/" + str(first), json={"reference": "TEST-FOREIGN"}
            ),
            422,
        )
        payment = {"reference": "BANK-" + suffix}
        check(c.post(detail, json=payment))
        check(c.post(detail, json=payment))
        other = B + billing_path + "/" + str(second)
        check(c.post(other, json=payment), 409)
        review = "/api/saas/admin/invoices/" + str(first)
        check(
            c.post(review, json={"decision": "reject", "note": "Check reference again"})
        )
        check(c.post(detail, json=payment))
        decision = {"decision": "confirm", "note": "Matched bank statement for test"}
        check(c.post(review, json=decision))
        check(c.post(review, json=decision))
        alpha = check(c.get(A + "saas/billing"))
        assert alpha["company"]["plan"] == "Standard"
        assert alpha["company"]["active_until"] == today(44)
        assert [(i["status"], i["amount"]) for i in alpha["invoices"]] == [
            ("Paid", 2500)
        ]
        assert check(c.get(B + "saas/billing"))["company"]["plan"] == "Trial"

        check(c.post(A + "logout", json={}))
        portal_login(A, STAFF + A[-3:-1], login="operator")
        check(c.get(A + "saas/billing"), 403)
        for kind, name in (
            ("Buyer", "Alpha-only buyer"),
            ("Factory", "Alpha-only factory"),
        ):
            check(
                c.post(A + "partners", json={"kind": kind, "name": name, "contact": ""})
            )
        placed = check(
            c.post(
                A + "orders",
                json={
                    "ref": "PO-7801",
                    "buyer": "Alpha-only buyer",
                    "factory": "Alpha-only factory",
                    "owner": "QA",
                    "date": today(),
                    "text": "Tenant-only PO",
                    "lines": [
                        {
                            "style": "Polo",
                            "color": "Navy",
                            "qty": 12,
                            "price": "4.65",
                            "currency": "USD",
                            "delivery": today(15),
                            "sizes": {"M": 12},
                        }
                    ],
                },
            )
        )
        assert check(c.get(A + "data"))["orders"][0]["ref"] == "PO-7801"
        assert check(c.get(B + "data"))["orders"] == []
        assert check(c.get("/api/data"))["orders"] == []
        check(c.get(B + "orders/" + str(placed["id"]) + "/events"), 404)
        check(c.get(A + "portal/data"), 401)

        with db.engine.begin() as conn:
            conn.execute(
                saas.companies.update()
                .where(saas.companies.c.slug == a)
                .values(active_until=today())
            )
        check(c.get(A + "data"), 402)
        assert check(c.get(A + "session"))["company"]["status"] == "Expired"
        portal_login(A, PASSWORD)
        assert check(c.get(A + "saas/billing"))["company"]["status"] == "Expired"
        assert check(c.get(B + "session"))["company"]["status"] == "Trial"

        for slug in (a, b):
            token = db.company_slug.set(slug)
            try:
                with db.workspace_engine().connect() as conn:
                    assert conn.scalar(
                        select(vault.config.c.name).where(
                            vault.config.c.name == "access"
                        )
                    )
                assert (
                    file_store.object_prefix("records") == f"companies/{slug}/records/"
                )
            finally:
                db.company_slug.reset(token)


def test_public_demo_can_practice_and_resets_without_touching_protected_data(
    tmp_path, monkeypatch
):
    import demo as public_demo

    monkeypatch.setattr(
        db, "engine", db.database_engine("sqlite:///" + str(tmp_path / "private.db"))
    )
    monkeypatch.setattr(app, "passwords", creds)
    monkeypatch.setenv("SEED_DEMO", "0")
    monkeypatch.setenv("MERCH_PUBLIC_DEMO", "1")
    monkeypatch.setenv("ERP_VAULT_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ERP_RUN_JOBS", "0")

    public = "/api/demo/"
    private = "/api/"

    def check(response, expected=200):
        assert response.status_code == expected, response.text[:400]
        return response.json()

    def order_payload():
        return {
            "ref": "PO-DEMO-SESSION",
            "buyer": "Northline",
            "factory": "Delta Knits",
            "owner": "Noor Rahman",
            "date": today(),
            "text": "Session-only purchase order",
            "lines": [
                {
                    "style": "Polo",
                    "color": "Navy",
                    "qty": 12,
                    "price": "4.65",
                    "currency": "USD",
                    "delivery": today(15),
                    "sizes": {"M": 12},
                }
            ],
        }

    with TestClient(app.app, headers=HEADERS) as client:
        assert check(client.get(private + "session"))["public_demo_available"]
        check(client.get(public + "data"), 401)
        check(client.post(private + "login", json={"role": "manager"}), 403)
        check(
            client.post(
                private + "login",
                json={"role": "manager", "password": creds["manager"]},
            )
        )
        for role in ("manager", "assistant"):
            session = check(client.post(public + "login", json={"role": role}))
            assert session["role"] == role and session["public_demo"]
        assert check(client.get(private + "data"))["orders"] == []

        created = check(client.post(public + "orders", json=order_payload()))["id"]
        state = check(client.get(public + "data"))["orders"]
        assert any(o["id"] == created and o["ref"] == "PO-DEMO-SESSION" for o in state)

        review = check(client.get(public + "mail"))["items"][0]
        o = next(o for o in state if o["id"] == review["matched"])
        check(
            client.post(
                public + "orders/" + str(o["id"]),
                json={
                    "action": "document",
                    "line": 0,
                    "version": o["version"],
                    "kind": "Supplier",
                    "mail_id": review["id"],
                    "values": {"qty": 1200},
                    "text": "Review supplier email quantity",
                },
            )
        )
        assert (
            check(client.get(public + "mail?status=Linked"))["items"][0]["id"]
            == review["id"]
        )

        check(client.post(public + "login", json={"role": "reviewer"}))
        scope = {"order": 2, "line": 0}
        before = check(client.post(public + "merch/read", json=scope))
        qc = check(
            client.post(
                public + "merch/save",
                json={
                    **scope,
                    "version": before["version"],
                    "revision": len(before["rows"]),
                    "data": {
                        "kind": "Inspection",
                        "stage": "Final",
                        "plan": "Demo plan",
                        "sample": 50,
                        "rejected": 1,
                        "critical": 1,
                        "major_aql": 2.5,
                        "minor_aql": 4,
                        "accept_major": 3,
                        "accept_minor": 5,
                        "measurement": "Chest",
                        "target": 34,
                        "actual": 34,
                        "tolerance": 1,
                        "defects": "Hole",
                        "corrective_action": "Replace",
                        "responsible": "Lia",
                        "due": today(),
                    },
                },
            )
        )
        assert qc["result"] == "Fail"
        pdf = client.post(
            public + "report",
            json={"ids": [1, 2, created], "end": today(), "format": "pdf"},
        )
        assert pdf.is_success and pdf.content.startswith(b"%PDF")
        assert check(client.get(public + "data"))["orders"][1]["lines"][0]["qc_hold"]

        for endpoint in ("secure", "mail/connect", "saas/admin/invite", "staff"):
            check(client.post(public + endpoint, json={}), 403)

        other = TestClient(client.app, headers=HEADERS)
        try:
            check(other.post(public + "login", json={"role": "reviewer"}))
            assert not any(
                o["ref"] == "PO-DEMO-SESSION"
                for o in check(other.get(public + "data"))["orders"]
            )
            assert check(other.get(public + "mail"))["counts"]["Pending"] == 3
            fresh_qc = check(other.post(public + "merch/read", json=scope))
            assert not fresh_qc["rows"]
        finally:
            other.close()
        assert check(client.get(private + "data"))["orders"] == []

        with db.engine.connect() as conn:
            edited = conn.scalar(
                select(public_demo.sessions.c.id).where(
                    public_demo.sessions.c.snapshot.is_not(None)
                )
            )
        check(client.post(public + "logout", json={}))
        assert public_demo.load(edited, True) is None
        check(client.get(public + "data"), 401)
        check(client.post(public + "login", json={"role": "assistant"}))
        assert check(client.get(public + "mail"))["counts"]["Pending"] == 3

        check(client.post(public + "orders", json=order_payload()))
        with db.engine.begin() as conn:
            conn.execute(
                public_demo.sessions.update()
                .where(
                    public_demo.sessions.c.snapshot.is_not(None),
                )
                .values(expires=0)
            )
        assert check(client.get(public + "session"))["role"] is None
        check(client.get(public + "data"), 401)
        public_demo.cleanup()
        with db.engine.connect() as conn:
            assert not conn.scalar(
                select(public_demo.sessions.c.id).where(
                    public_demo.sessions.c.snapshot.is_not(None)
                )
            )

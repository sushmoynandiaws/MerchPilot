from sqlalchemy import func, select

import app
import lab_assessment
import lab_learning
import store
from test_automation import creds, login, protect

pytest_plugins = ("test_erp",)
ROOT = lab_learning.PATH
MENTORS = "/api/admin/lab-mentors"
PASSWORD = "Learner-test-password-94!"
ANSWERS = {
    "net": "0.2137", "gross": "0.2244", "order_kg": "179.51",
    "supplier": "A", "unit_cost": "2.1936", "fob": "2.5807",
}


def test_sourcing_grade_requires_critical_units_even_above_pass_mark(monkeypatch):
    monkeypatch.setattr(lab_assessment, "randbelow", lambda _: 0)
    brief = lab_assessment.new_brief()
    grade = lab_assessment.grade(brief, lab_assessment.Answers(**ANSWERS), lab_assessment.REVISION)
    assert grade["score"] == 100 and grade["passed"]
    wrong_unit = lab_assessment.Answers(**(ANSWERS | {"net": "213.7"}))
    grade = lab_assessment.grade(brief, wrong_unit, lab_assessment.REVISION)
    assert grade["score"] == 85 and not grade["passed"]
    assert not any("expected" in row for row in grade["rubric"])


def test_learner_sync_scoring_mentor_and_deletion_are_private(client, monkeypatch):
    monkeypatch.setattr(lab_assessment, "randbelow", lambda _: 0)
    monkeypatch.setattr(app.lab, "_hits", app.lab.Counter())
    practice = ROOT + "/practice/tshirt"
    protect(client)
    before = client.get("/api/data").json()["orders"]
    assert client.get(ROOT + "/progress").status_code == 401
    assert client.get(MENTORS).json() == []
    client.cookies.clear()

    def deny_erp(*args, **kwargs):
        raise AssertionError("Learner route entered ERP storage, audit or company lookup")

    def register(handle):
        result = client.post(ROOT + "/account/register", json={"handle": handle, "password": PASSWORD})
        assert result.is_success
        assert "HttpOnly" in result.headers["set-cookie"] and "SameSite=strict" in result.headers["set-cookie"]
        assert "Path=" + ROOT in result.headers["set-cookie"]
        return client.cookies[lab_learning.COOKIE]

    def use(token):
        client.cookies.clear()
        client.cookies.set(lab_learning.COOKIE, token, path=ROOT)

    with monkeypatch.context() as isolation:
        isolation.setattr(store, "workspace_engine", deny_erp)
        isolation.setattr(app.access, "audit", deny_erp)
        isolation.setattr(app.saas, "lookup", deny_erp)
        owner = register("learner-one")
        assert client.post(ROOT + "/account/register", json={"handle": "learner-one", "password": PASSWORD}).status_code == 409
        assert client.get(ROOT + "/progress").json() == {"practice": [], "assessments": []}
        draft = client.get("/api/lab/tshirt").json() | {
            "answers": {"fabric": "0.252", "order_fabric": "", "unit_cost": "", "fob": ""},
        }
        assert client.post(practice + "/save", json={"version": 0, "draft": draft}).json()["version"] == 1
        assert client.get(practice).json()["draft"]["answers"]["fabric"] == "0.252"
        client.cookies.clear()
        signed = client.post(ROOT + "/account/login", json={"handle": "learner-one", "password": PASSWORD})
        assert signed.is_success
        second_device = client.cookies[lab_learning.COOKIE]
        assert owner != second_device
        assert client.get(practice).json()["version"] == 1
        draft["answers"].update(order_fabric="302.40", unit_cost="2.2229", fob="2.6152")
        assert client.post(practice + "/check", json={"version": 1, "draft": draft}).json()["result"]["correct"] == 4
        use(owner)
        assert client.post(practice + "/save", json={"version": 1, "draft": draft}).status_code == 409
        assert client.get(ROOT + "/progress").json()["practice"][0]["best"]["correct"] == 4

        started = client.post(ROOT + "/assessment", json={}).json()
        attempt = f"{ROOT}/assessment/{started['id']}"
        assert started["answers"] == {} and started["result"] is None
        assert "weight" not in started["brief"] and "rubric" not in started
        assert client.post(ROOT + "/assessment", json={}).json()["id"] == started["id"]
        assert client.post(attempt + "/review", json={}).status_code == 422
        assert client.post(attempt + "/save", json={"version": 0, "answers": {"net": ANSWERS["net"]}}).json()["version"] == 1
        use(second_device)
        assert client.get(attempt).json()["answers"] == {"net": ANSWERS["net"]}
        assert client.post(attempt + "/submit", json={"version": 0, "answers": ANSWERS}).status_code == 409
        submission = {"version": 1, "answers": ANSWERS}
        marked = client.post(attempt + "/submit", json=submission).json()
        assert marked["result"]["passed"] and marked["result"]["score"] == 100
        assert client.post(attempt + "/submit", json=submission).json() == marked

        client.cookies.clear()
        mentor = register("lab-mentor")
        assert client.get(attempt).status_code == 404
        assert client.get(practice).json() == {"version": 0, "draft": None}
        assert client.get(ROOT + "/mentor").status_code == 403
        assert client.get("/api/demo/lab/learning/progress").status_code == 404
        assert client.get("/api/company/example/lab/learning/progress").status_code == 404

    assert client.get("/api/data").status_code == 401
    assert client.post(MENTORS, json={"handle": "lab-mentor", "enabled": True}).status_code == 401
    assert login(client, "manager", creds["manager"]).is_success
    assert client.post(MENTORS, json={"handle": "lab-mentor", "enabled": True}).is_success
    assert client.get("/api/data").json()["orders"] == before
    use(mentor)
    assert client.get(ROOT + "/mentor").json() == []
    review = f"{ROOT}/mentor/{started['id']}"
    note = {"note": "Check the MOQ before comparing supplier purchase costs."}
    assert client.post(review, json=note).status_code == 404
    use(owner)
    assert client.post(attempt + "/review", json={}).json()["review_requested"]
    use(mentor)
    queue = client.get(ROOT + "/mentor").json()
    assert [row["id"] for row in queue] == [started["id"]]
    assert "learner" not in queue[0] and "password" not in queue[0]
    assert client.post(review, json=note).is_success
    assert client.post(review, json=note).status_code == 404
    use(owner)
    assert client.get(attempt).json()["mentor_feedback"]["note"] == note["note"]
    assert client.post(ROOT + "/delete-account", json={"password": "wrong-password-here"}).status_code == 403
    assert client.post(ROOT + "/delete-account", json={"password": PASSWORD}).is_success
    for token in (owner, second_device):
        use(token)
        assert client.get(ROOT + "/progress").status_code == 401
    with lab_learning.engine().connect() as c:
        for table in (lab_learning.practice, lab_learning.assessments):
            assert c.scalar(select(func.count()).select_from(table)) == 0
    use(mentor)
    assert client.get(ROOT + "/mentor").json() == []

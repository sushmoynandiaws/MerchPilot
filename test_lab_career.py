from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader

import lab_career as career
import lab_learning as learning

pytest_plugins = ("test_erp",)
URL = "/api/lab/career"
PRIVATE = learning.PATH + "/career"
FILE = {"Content-Type": "application/octet-stream"}
PASSWORD = "Testing-only-2027"


def sample(v=0):
    return {"variant": v, "answers": [a for a, _ in career.exercise(v)[1]]}


def test_career_questions_and_critical_grade(client):
    data = client.get(URL + "/numbers").json()
    assert len({q["prompt"] for q in data}) == len(data) == 280
    assert "198 g/m²" in data[0]["answer"]
    assert set(client.get(URL + "/assessment").json()) == {"variant", "po", "brief", "rows", "tasks"}
    body = sample()
    assert body["answers"][6:9] == ["568", "31", "2385.60"]
    body["answers"][0] = "=sum( $B$2 : $B$5 )"
    assert client.post(URL + "/grade", json=body).json()["score"] == 100
    for index, error in [(3, "The revised quantity"), (9, "Send passed pieces now")]:
        bad = sample()
        bad["answers"][index] = error
        result = client.post(URL + "/grade", json=bad).json()
        assert result["score"] == 90 and not result["passed"]
    for v in (1, 5, 345, 9999):
        case = career.exercise(v)[0]
        assert all(len(set(t["options"])) == 3 for t in case["tasks"] if t["options"])
        assert career.grade(career.Submission(**sample(v)))["passed"]
    assert client.post(URL + "/grade", json=body | {"score": 100}).status_code == 422
    assert client.post(URL + "/grade", json=body | {"answers": []}).status_code == 422
    assert client.post(URL + "/grade", json=body | {"variant": -1}).status_code == 422


def test_career_workbook_and_cv(client):
    client.cookies.clear()
    book = load_workbook(BytesIO(client.get(URL + "/workbook?variant=0").content))
    for addr, formula in zip(["B6", "C6", "D6"], sample()["answers"]):
        book["Packing"][addr] = formula
    buf = BytesIO()
    book.save(buf)
    result = client.post(URL + "/excel?variant=0", content=buf.getvalue(), headers=FILE)
    assert result.json()["formulas"] == sample()["answers"][:3]
    assert client.post(URL + "/excel?variant=2", content=buf.getvalue(), headers=FILE).status_code == 422
    cv = {"name": "Alex Sample", "email": "alex@example.com", "role": "Merchandiser", "layout": "graduate",
          "projects": "Checked <20 orders & reconciled quantities", "skills": "Excel, costing", "education": "BSc"}
    for kind in ("docx", "pdf"):
        res = client.post(URL + "/" + kind, json=cv)
        assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
        if kind == "docx":
            with ZipFile(BytesIO(res.content)) as archive:
                assert b"&lt;20 orders &amp;" in archive.read("word/document.xml")
        else:
            assert len(PdfReader(BytesIO(res.content)).pages) == 1
        text = client.post(URL + "/import", content=res.content, headers=FILE).json()["text"]
        assert "Alex Sample" in text and "reconciled" in text and "alex@example.com" in text
    assert client.post(URL + "/docx", json=cv | {"email": "wrong"}).status_code == 422
    assert client.post(URL + "/import", content=b"x" * 1000001, headers=FILE).status_code == 413
    assert client.post(URL + "/import", content=b"invalid", headers=FILE).status_code == 422
    assert client.post(URL + "/docx", json=cv | {"projects": "abcd\u0000!"}).status_code == 422


def test_career_portfolio_is_opt_in_and_anonymous(client, monkeypatch):
    client.cookies.clear()
    body = {"owner": "career-one", "submission": sample()}
    assert client.post(PRIVATE + "/share", json=body).status_code == 401

    def login(name):
        client.cookies.clear()
        res = client.post(learning.PATH + "/account/register", json={"handle": name, "password": PASSWORD})
        assert res.is_success
        return client.cookies[learning.COOKIE]

    def lookup(token):
        return client.post(URL + "/portfolio", json={"token": token})

    token = login("career-one")
    bad = sample()
    bad["answers"][9] = "Ship all packed stock"
    assert client.post(PRIVATE + "/share", json=body | {"submission": bad}).status_code == 422
    link = client.post(PRIVATE + "/share", json=body).json()["token"]
    login("career-two")
    assert client.get(PRIVATE).json()["expires"] is None
    assert client.post(PRIVATE + "/revoke", json={"owner": "career-one"}).status_code == 409
    client.cookies.clear()
    summary = lookup(link).json()
    assert set(summary) == {"score", "skills", "expires"} and summary["skills"]["Excel"]["earned"] == 30
    assert "career-one" not in str(summary)
    with monkeypatch.context() as mp:
        mp.setattr(learning, "now", lambda: summary["expires"])
        assert lookup(link).status_code == 404
    client.cookies.set(learning.COOKIE, token, path=learning.PATH)
    new = client.post(PRIVATE + "/share", json=body).json()["token"]
    assert lookup(link).status_code == 404 and lookup(new).status_code == 200
    assert client.post(PRIVATE + "/revoke", json={"owner": body["owner"]}).is_success
    assert lookup(new).status_code == 404
    final = client.post(PRIVATE + "/share", json=body).json()["token"]
    assert client.post(learning.PATH + "/delete-account", json={"password": PASSWORD}).is_success
    assert lookup(final).status_code == 404

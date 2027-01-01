from io import BytesIO

from openpyxl import load_workbook
from reportlab.pdfgen.canvas import Canvas

import app
import lab_learning as learning
import lab_studio as studio
import store

pytest_plugins = ("test_erp",)
URL = "/api/lab/studio"
PRIVATE = learning.PATH + "/studio"
PASSWORD = "Lab-learner-test-only"
FILE = {"Content-Type": "application/octet-stream"}


def sample(template="KN01-1"):
    return studio.STYLES[template]["defaults"].copy()


def test_all_styles_are_distinct_and_costable():
    assert len(studio.STYLES) == 216
    assert len({(s["title"], s["fabric"]) for s in studio.catalog()}) == 216
    for style in studio.catalog():
        sheet = studio.Sheet(**style["defaults"])
        result = studio.price(sheet)
        assert float(result["gross"]) > 0
        assert all(float(q["FOB"]) > float(q["unit_cost"]) for q in result["sources"].values())
    result = studio.price(studio.Sheet(**sample()))
    assert result["needed"] == "267.6240"
    assert result["sources"]["A"]["FOB"] == "2.8353"
    assert result["sources"]["B"]["booked"] == "500.0000"
    assert result["sources"]["B"]["FOB"] == "3.6686"
    woven = studio.price(studio.Sheet(**sample("WV01-1")))
    assert woven["needed"] == "1684.0370"
    assert studio.price(studio.Sheet(**sample("SW01-1")))["gross"] == "0.4066"


def test_ai_estimating_and_excel_roundtrip(client, monkeypatch):
    client.cookies.clear()

    def deny(*args, **kwargs):
        raise AssertionError("Studio used an ERP resource")

    monkeypatch.setattr(store, "workspace_engine", deny)
    monkeypatch.setattr(app.access, "audit", deny)
    monkeypatch.setattr(app.saas, "lookup", deny)
    assert len(client.get(URL).json()) == 216
    assert client.post(URL + "/price", json=sample() | {"margin": 97}).status_code == 422
    assert client.post(URL + "/price", json=sample() | {"efficiency": 0}).status_code == 422
    assert client.post(URL + "/price", json=sample() | {"net": "NaN"}).status_code == 422
    brief = "Cotton crew neck T-shirt, 2,000 pcs, 190 GSM, area 1.3 m², USD 4.50/kg, SMV 9"
    ai = client.post(URL + "/suggest", json={"text": brief}).json()["estimates"][0]
    sheet = ai["sheet"]
    assert sheet["template"] == "KN01-1" and sheet["quantity"] == 2000
    assert sheet["net"] == "1.3" and sheet["spec"] == "190" and sheet["rate_a"] == "4.50"
    assert client.post(URL + "/price", json=sheet).json()["sources"]["A"]["FOB"] == ai["price"]
    assert client.post(URL + "/suggest", json={"text": "unrecognized data"}).status_code == 422
    conflict = studio.suggest("French terry hoodie 800 pcs vs 900 pcs")
    assert conflict["warnings"] and "quantity" not in conflict["estimates"][0]["used"]
    assert studio.suggest("কটন পোলো শার্ট ৫০০ পিস")["estimates"][0]["sheet"]["quantity"] == 500
    data = BytesIO()
    canvas = Canvas(data)
    canvas.drawString(30, 200, "Classic woven shirt cotton poplin 760 pcs width 150 cm. SMV 21.")
    canvas.save()
    result = client.post(URL + "/tech-pack", headers=FILE, content=data.getvalue()).json()
    assert result["estimates"][0]["sheet"]["template"] == "WV01-1"
    assert result["estimates"][0]["sheet"]["spec"] == "150"
    assert result["estimates"][0]["sheet"]["smv"] == "21"
    assert studio.suggest("Polo shirt. SMV 14.75.")["estimates"][0]["sheet"]["smv"] == "14.75"
    assert client.post(URL + "/tech-pack", headers=FILE, content=b"invalid").status_code == 422

    def upload(raw):
        return client.post(URL + "/import", headers=FILE, content=raw)

    for key in ("KN01-1", "WV01-1", "SW01-1"):
        blob = client.post(URL + "/export", json=sample(key) | {"source": "B"}).content
        book = load_workbook(BytesIO(blob))
        assert book["Costing"]["B10"].data_type == "f"
        assert book["Inputs"]["B9"].value == "B"
        assert upload(blob).json()["sheet"]["template"] == key
    book["Inputs"]["B4"] = 1800
    book["Costing"]["B10"] = 999
    raw = BytesIO()
    book.save(raw)
    preview = upload(raw.getvalue()).json()
    assert preview["sheet"]["quantity"] == 1800 and float(preview["price"]) != 999
    book["Inputs"]["B4"] = "=300+1"
    raw = BytesIO()
    book.save(raw)
    assert upload(raw.getvalue()).status_code == 422
    assert upload(b"not a workbook").status_code == 422
    assert upload(b"x" * 1000001).status_code == 413
    assert client.post(URL + "/price", content=b"x" * 4097).status_code == 413


def test_private_revisions_public_projection_revocation_and_erasure(client, monkeypatch):
    client.cookies.clear()
    assert client.get(PRIVATE).status_code == 401

    def login(name):
        response = client.post(learning.PATH + "/account/register", json={"handle": name, "password": PASSWORD})
        assert response.is_success, response.text
        return client.cookies[learning.COOKIE]

    def buyer(token):
        return client.post(URL + "/buyer", json={"token": token})

    now = learning.now()
    token = login("studio-first")
    first = {"owner": "studio-first", "sheet": sample(), "note": "Private supplier terms", "version": 0}
    assert client.post(PRIVATE + "/save", json=first).is_success
    assert client.post(PRIVATE + "/save", json=first).status_code == 409
    item = {"reference": sample()["reference"], "number": 1, "owner": "studio-first"}
    link = client.post(PRIVATE + "/share", json=item).json()["token"]
    later = first | {"sheet": sample() | {"margin": 20}, "version": 1}
    assert client.post(PRIVATE + "/save", json=later).is_success
    assert client.post(PRIVATE + "/remove", json=item).status_code == 409
    entries = client.get(PRIVATE).json()["entries"]
    assert [v["number"] for v in entries] == [2, 1] and link not in str(entries)
    assert entries[0]["result"]["sources"]["A"]["FOB"] != entries[1]["result"]["sources"]["A"]["FOB"]
    client.cookies.clear()
    quote = buyer(link).json()
    assert set(quote) == {"reference", "number", "title", "fabric", "quantity", "FOB", "value", "expires"}
    assert quote["FOB"] == "2.8353" and quote["number"] == 1
    login("studio-second")
    assert client.get(PRIVATE).json()["entries"] == []
    assert client.post(PRIVATE + "/save", json=later).status_code == 409
    for action in ["remove", "revoke", "share"]:
        assert client.post(PRIVATE + "/" + action, json=item | {"owner": "studio-second"}).status_code == 404
    client.cookies.clear()
    client.cookies.set(learning.COOKIE, token, path=learning.PATH)
    with monkeypatch.context() as patch:
        patch.setattr(learning, "now", lambda: now + 8*86400)
        assert buyer(link).status_code == 404
    new = client.post(PRIVATE + "/share", json=item).json()["token"]
    assert buyer(link).status_code == 404
    assert client.post(PRIVATE + "/revoke", json=item).is_success and buyer(new).status_code == 404
    last = client.post(PRIVATE + "/share", json=item).json()["token"]
    assert client.post(learning.PATH + "/delete-account", json={"password": PASSWORD}).is_success
    assert buyer(last).status_code == 404

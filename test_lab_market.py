from sqlalchemy import select

import lab_learning as learning
import lab_market as market
from domain import today

pytest_plugins = ("test_erp",)
PRIVATE = learning.PATH + "/market"
PUBLIC = "/api/lab/market/compare"
OFFER = dict(currency="BDT", price=300, freight=600, moq=300, days=12)
SCENARIO = dict(offers=[OFFER], quantity=1000, usage=.25, usd=.5, bdt=60, target=2.5, margin=15,
                commission=5, rate=120, alternate=125, change=10, lead=14)


def test_market_fx_material_and_fob(client):
    client.cookies.clear()
    data = client.post(PUBLIC, json=SCENARIO).json()
    assert data["needed"] == "250.0000"
    row = data["rows"][0]
    assert row["booked"] == "300.0000"
    base, fx, both = row["base"], row["fx"], row["combined"]
    assert base["landed"] == "755.0000" and base["budget"] == "398.0000"
    assert base["FOB"] == "2.1938" and base["total_profit"] == "620.0000" and base["within"]
    assert fx["landed"] == "724.8000" and fx["total_profit"] == "670.2000"
    assert both["landed"] == "796.8000" and both["total_profit"] == "598.2000"
    # USD-only inputs are independent of FX. No double conversion.
    usd = OFFER | dict(currency="USD", price=3, freight=5)
    res = client.post(PUBLIC, json=SCENARIO | dict(offers=[usd], bdt=0, target=.25)).json()["rows"][0]
    assert res["fx"] == res["base"] and not res["base"]["within"]
    assert res["base"]["budget"].startswith("-")


def test_market_ranking_and_validation(client):
    offers = [OFFER | dict(days=15, price=1), OFFER | dict(price=200, moq=900),
              OFFER | dict(currency="USD", price=2.5, freight=0), OFFER]
    res = client.post(PUBLIC, json=SCENARIO | dict(offers=offers)).json()
    assert [r["index"] for r in res["rows"]] == [2, 3, 1, 0]
    assert not res["rows"][-1]["eligible"]
    for bad in [dict(rate=0), dict(alternate="NaN"), dict(margin=95), dict(quantity=-1), dict(offers=[]),
                dict(change=-100), dict(offers=[OFFER | dict(supplier="Private")])]:
        assert client.post(PUBLIC, json=SCENARIO | bad).status_code == 422


def test_market_learner_quote_ownership(client):
    client.cookies.clear()
    password = "Testing-only-2027"
    quote = OFFER | dict(kind="Yarn", material="30 Ne", unit="kg", supplier="Mill A", issued=today())
    body = dict(owner="market-one", quote=quote)
    assert client.get(PRIVATE).status_code == client.post(PRIVATE, json=body).status_code == 401

    def login(handle):
        client.cookies.clear()
        assert client.post(learning.PATH + "/account/register", json=dict(handle=handle, password=password)).is_success
        return client.cookies[learning.COOKIE]

    token = login("market-one")
    for bad in [dict(issued=today(1)), dict(unit="yd"), dict(price=-3), dict(currency="EUR"), dict(supplier=" ")]:
        assert client.post(PRIVATE, json=body | {"quote": quote | bad}).status_code == 422
    saved = client.post(PRIVATE, json=body).json()["quotes"][0]
    duplicate = {**body, "quote": quote | dict(supplier="mill   a", price=310)}
    assert client.post(PRIVATE, json=duplicate).status_code == 409
    assert client.post(PRIVATE, json=body | {"quote": quote | dict(issued=today(-1))}).is_success
    login("market-two")
    assert client.get(PRIVATE).json()["quotes"] == []
    assert client.post(PRIVATE, json=body).status_code == 409
    action = {"owner": "market-two", "id": saved["id"]}
    assert client.post(PRIVATE + "/remove", json=action).status_code == 404
    client.cookies.clear()
    client.cookies.set(learning.COOKIE, token, path=learning.PATH)
    assert len(client.get(PRIVATE).json()["quotes"]) == 2
    assert len(client.post(PRIVATE + "/remove", json=dict(action, owner="market-one")).json()["quotes"]) == 1
    assert client.post(learning.PATH + "/delete-account", json={"password": password}).is_success
    with learning.engine().connect() as c:
        assert not c.execute(select(market.observations)).first()

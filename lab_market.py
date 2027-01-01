"""Learner-owned material quotes and stateless USD costing scenarios."""
from datetime import date
from decimal import Decimal as D
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import JSON, Column, ForeignKey, Integer, Table, select

import lab
import lab_learning as learning
import lab_market_feed
import merch
from domain import Model, require, today

private = APIRouter(prefix=learning.PATH + "/market")
router = APIRouter(prefix="/api/lab/market")


@router.get("/feed")
def prices(request: Request):
    lab.allow_request(request, "market-feed", 120)
    return lab_market_feed.public_feed()


observations = Table(
    "lab_market_quotes", learning.meta,
    Column("id", Integer, primary_key=True),
    Column("learner", ForeignKey(learning.accounts.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("data", JSON, nullable=False),
)

Price = Annotated[D, Field(gt=0, le=1000000, decimal_places=6)]
Rate = Annotated[D, Field(ge=1, le=1000, decimal_places=6)]


class Offer(Model):
    currency: Literal["USD", "BDT"]
    price: Price
    moq: merch.Amount
    freight: merch.Amount
    days: int = Field(ge=0, le=730, strict=True)


class Quote(Offer):
    kind: Literal["Yarn", "Fabric"]
    material: str = Field(min_length=1, max_length=110)
    unit: Literal["kg", "m", "yd"]
    supplier: str = Field(min_length=1, max_length=70)
    issued: date

    @model_validator(mode="after")
    def validate_basis(self):
        if self.kind == "Yarn" and self.unit != "kg":
            raise ValueError("Enter yarn prices per kg.")
        if not "2000-01-01" <= self.issued.isoformat() <= today():
            raise ValueError("Check the quote date in Dhaka.")
        return self


class Owner(Model):
    owner: str


class Save(Owner):
    quote: Quote


class Remove(Owner):
    id: int = Field(gt=0, le=2147483647, strict=True)


def book(c, user):
    rows = c.execute(select(observations).where(observations.c.learner == user["id"])
                     .order_by(observations.c.id.desc())).mappings()
    return {"owner": user["handle"], "quotes": [dict(r["data"], id=r["id"]) for r in rows]}


def check_owner(c, request, owner):
    user = learning.locked_account(c, request)
    if user["handle"] != owner:
        raise HTTPException(409, "Your Lab session changed. Reload the page.")
    return user


@private.get("")
def history(request: Request):
    with learning.engine().connect() as c:
        return book(c, learning.signed_in(c, request))


def identity(q):
    return tuple(" ".join(q[k].lower().split()) for k in ("kind", "material", "unit", "supplier", "issued"))


@private.post("")
def add(body: Save, request: Request):
    lab.allow_request(request, "market-save", 60)
    with learning.engine().begin() as c:
        user = check_owner(c, request, body.owner)
        rows = book(c, user)["quotes"]
        data = body.quote.model_dump(mode="json")
        if any(identity(row) == identity(data) for row in rows):
            raise HTTPException(409, "This supplier already has a quote for this material and date.")
        require(len(rows) < 1000, "Remove an older quote before adding more than 1,000 entries.")
        c.execute(observations.insert().values(learner=user["id"], data=data))
        return book(c, user)


@private.post("/remove")
def remove(body: Remove, request: Request):
    lab.allow_request(request, "market-remove", 60)
    with learning.engine().begin() as c:
        user = check_owner(c, request, body.owner)
        result = c.execute(observations.delete().where(
            observations.c.learner == user["id"], observations.c.id == body.id))
        if not result.rowcount:
            raise HTTPException(404, "Quote not found. Refresh your price history.")
        return book(c, user)


class Scenario(Model):
    offers: list[Offer] = Field(min_length=1, max_length=20)
    quantity: int = Field(ge=1, le=10000000, strict=True)
    usage: Price
    usd: merch.Amount
    bdt: merch.Amount
    target: Price
    margin: merch.Amount
    commission: merch.Amount
    rate: Rate
    alternate: Rate
    lead: int = Field(ge=0, le=730, strict=True)
    change: D = Field(gt=-100, le=1000, decimal_places=4)


@router.post("/compare")
def compare(s: Scenario, request: Request):
    lab.allow_request(request, "market-compare", 180)
    require(s.margin + s.commission < 100, "Margin and commission must total less than 100%.")
    needed = s.quantity * s.usage
    cost = merch.Cost(kind="Costing", offer=s.target, commission_pct=s.commission, margin_pct=s.margin)
    net = s.target * (100 - s.margin - s.commission) / 100
    results = []
    for i, offer in enumerate(s.offers):
        booked = max(needed, offer.moq)

        def estimate(rate, change=D(0)):
            divisor = rate if offer.currency == "BDT" else D(1)
            other = s.usd + s.bdt / rate
            total = (booked * offer.price * (1 + change / 100) + offer.freight) / divisor
            quote = merch.cost_quote(cost, total / s.quantity + other, s.quantity, "USD")
            # Maximum supplier unit rate in the original currency, net of fixed freight.
            budget = ((net - other) * s.quantity * divisor - offer.freight) / booked
            return {**quote, "landed": merch.money(total), "budget": merch.money(budget),
                    "within": total <= (net - other) * s.quantity}, total

        base, total = estimate(s.rate)
        fx, _ = estimate(s.alternate)
        combined, _ = estimate(s.alternate, s.change)
        results.append((total, {"index": i, "eligible": offer.days <= s.lead, "booked": merch.money(booked),
                                "base": base, "fx": fx, "combined": combined}))
    results.sort(key=lambda pair: (not pair[1]["eligible"], pair[0], s.offers[pair[1]["index"]].days))
    return {"needed": merch.money(needed), "rows": [row for _, row in results]}

"""Dated FX rates, tax filing snapshots and read-only bank reconciliation."""

import csv
import io
import json
import os
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP
from decimal import Decimal as D
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field, ValidationError

import ledger
from domain import Model, Short, now, require, today

Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Money = Annotated[D, Field(gt=0, max_digits=20, decimal_places=8)]
Signed = Annotated[D, Field(max_digits=20, decimal_places=8)]


class FXRate(Model):
    kind: Literal["FX rate"]
    date: date
    currency: Currency
    base: Currency
    rate: Money
    reference: Short


class Exchange(Model):
    kind: Literal["FX exchange"]
    date: date
    sold: Currency
    bought: Currency
    sold_amount: Money
    bought_amount: Money
    reference: Short


class TaxRate(Model):
    kind: Literal["Tax rate"]
    code: Short
    date: date
    rate: Annotated[D, Field(ge=0, le=100, decimal_places=4)]
    decimals: int = Field(default=2, ge=0, le=4)
    reference: Short


class Filing(Model):
    kind: Literal["Tax filing"]
    start: date
    end: date
    currency: Currency
    reference: Short


class TaxPayment(Model):
    kind: Literal["Tax payment"]
    filing: int = Field(gt=0)
    date: date
    amount: Money
    reference: Short


class BankLine(Model):
    transaction_id: Short
    date: date
    amount: Signed
    description: str = Field(default="", max_length=240)


class BankImport(Model):
    kind: Literal["Bank import"]
    bank: Short
    currency: Currency
    csv: str = Field(min_length=1, max_length=200000)


class BankSync(Model):
    kind: Literal["Bank sync"]
    bank: Short


class Match(Model):
    kind: Literal["Bank match"]
    transaction: int = Field(gt=0)
    source: Short


class Write(Model):
    data: Annotated[
        FXRate
        | Exchange
        | TaxRate
        | Filing
        | TaxPayment
        | BankImport
        | BankSync
        | Match,
        Field(discriminator="kind"),
    ]


def append(c, body):
    identity = c.execute(
        ledger.journal.insert().values(body=body)
    ).inserted_primary_key[0]
    c.execute(ledger.state.update().values(revision=ledger.state.c.revision + 1))
    return identity


def tax_open(rows, currency, day):
    require(
        not any(
            r["kind"] == "Tax filing"
            and r["currency"] == currency
            and r["start"] <= day <= r["end"]
            for r in rows
        ),
        "This tax period has a filing on record. Use an open-period correction.",
    )


def tax_fields(c, code, net, currency, day, direction):
    if not code:
        return {}
    rows = ledger.manual_rows(c)
    tax_open(rows, currency, day)
    rates = [
        r
        for r in rows
        if r["kind"] == "Tax rate" and r["code"] == code and r["date"] <= day
    ]
    require(rates, "Choose a tax code effective on the document date")
    rate = max(rates, key=lambda r: r["date"])
    tax = (D(net) * D(rate["rate"]) / 100).quantize(
        D(1).scaleb(-rate["decimals"]), rounding=ROUND_HALF_UP
    )
    return {
        "tax_code": code,
        "tax_rate": rate["rate"],
        "tax_decimals": rate["decimals"],
        "tax": str(tax),
        "gross": str(D(net) + tax),
        "tax_direction": direction,
    }


def tax_report(entries, start, end, currency):
    groups = defaultdict(
        lambda: {
            "sales_base": D(0),
            "purchase_base": D(0),
            "output": D(0),
            "input": D(0),
        }
    )
    for r in entries:
        if (
            r.get("tax_code")
            and r["currency"] == currency
            and start <= r["date"] <= end
        ):
            bucket = groups[r["tax_code"]]
            bucket[
                "sales_base" if r["tax_direction"] == "output" else "purchase_base"
            ] += D(r["tax_base"])
            bucket[r["tax_direction"]] += D(r["tax_value"])
    return [
        {
            "code": k,
            **{x: str(v) for x, v in a.items()},
            "net_tax": str(a["output"] - a["input"]),
        }
        for k, a in sorted(groups.items())
    ]


def fx_conversion(entries, rows, base, as_of, start=None):
    rates = defaultdict(list)
    for r in rows:
        if r["kind"] == "FX rate" and r["base"] == base:
            rates[r["currency"]].append(r)
    totals = defaultdict(D)
    missing = set()
    cogs = D(0)
    for r in entries:
        if r["date"] > as_of:
            continue
        rate = D(1)
        if r["currency"] != base:
            choices = [x for x in rates[r["currency"]] if x["date"] <= r["date"]]
            if not choices:
                missing.add((r["currency"], r["date"]))
                continue
            rate = D(max(choices, key=lambda x: x["date"])["rate"])
        for line in r["lines"]:
            amount = (D(line["debit"]) - D(line["credit"])) * rate
            totals[line["account"]] += amount
            if line["account"] == "5000" and (not start or r["date"] >= start):
                cogs += amount
    return {
        "base": base,
        "complete": not missing,
        "missing": [
            {"currency": currency, "date": day} for currency, day in sorted(missing)
        ],
        "balances": [
            {"account": k, "net_debit": str(value)}
            for k, value in sorted(totals.items())
        ]
        if not missing
        else [],
        "cogs": str(cogs) if not missing else None,
    }


def bank_candidates(entries):
    result = []
    for r in entries:
        amount = sum(
            (
                D(x["debit"]) - D(x["credit"])
                for x in r["lines"]
                if x["account"] == "1000"
            ),
            D(0),
        )
        if amount:
            result.append(
                {k: r[k] for k in ("source", "date", "currency", "reference")}
                | {"amount": str(amount)}
            )
    return result


def providers():
    from store import company_slug

    if company_slug.get():
        return {}
    try:
        value = json.loads(os.getenv("MERCH_BANK_FEEDS", "{}"))
        require(isinstance(value, dict), "Invalid bank feed configuration")
        return value
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid bank feed configuration") from exc


def fetch_bank(bank):
    conf = providers().get(bank)
    require(isinstance(conf, dict), "Configure this bank feed on the server first")
    endpoint = conf.get("url")
    token = conf.get("token")
    require(
        isinstance(endpoint, str)
        and isinstance(token, str)
        and token
        and "\n" not in token
        and "\r" not in token,
        "Invalid bank feed configuration",
    )
    parsed = urlsplit(endpoint)
    require(
        parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and not parsed.fragment,
        "Configure a trusted HTTPS statement endpoint",
    )
    try:
        with (
            httpx.Client(timeout=15, follow_redirects=False) as client,
            client.stream(
                "GET",
                endpoint,
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept": "application/json",
                },
            ) as response,
        ):
            response.raise_for_status()
            data = bytearray()
            for part in response.iter_bytes():
                require(
                    len(data) + len(part) <= 300000,
                    "Bank feed exceeds the batch size limit",
                )
                data.extend(part)
        items = json.loads(data)
        require(
            isinstance(items, list) and len(items) <= 500,
            "Bank feed must return up to 500 statement rows",
        )
        currency = conf["currency"]
        require(
            isinstance(currency, str)
            and len(currency) == 3
            and currency.isascii()
            and currency.isupper()
            and currency.isalpha(),
            "Invalid feed currency",
        )
        return currency, [BankLine.model_validate(row) for row in items]
    except (httpx.HTTPError, ValidationError, KeyError, ValueError) as exc:
        raise RuntimeError("Bank feed could not be read or has invalid rows") from exc


def import_bank(v):
    if isinstance(v, BankSync):
        return fetch_bank(v.bank)
    reader = csv.DictReader(io.StringIO(v.csv.lstrip("\ufeff")))
    require(
        reader.fieldnames is not None
        and set(reader.fieldnames)
        <= {"transaction_id", "date", "amount", "description"}
        and {"transaction_id", "date", "amount"} <= set(reader.fieldnames)
        and len(reader.fieldnames) == len(set(reader.fieldnames)),
        "CSV needs transaction_id,date,amount and optional description",
    )
    result = []
    try:
        for row in reader:
            require(len(result) < 500, "Import up to 500 transactions per batch")
            result.append(BankLine.model_validate(row))
    except ValidationError as exc:
        raise ValueError(f"Invalid bank statement row {reader.line_num}") from exc
    return v.currency, result


def save(c, user, v, imported=None):
    user.allow(user.full and (user == "manager" or user.permits("Finance")))
    if isinstance(v, (Filing, FXRate, TaxRate)):
        user.allow(user == "manager" or user.department == "Finance")
    _, closed = ledger.lock(c)
    rows = ledger.manual_rows(c)
    record = v.model_dump(mode="json", exclude={"csv"})
    if isinstance(v, FXRate):
        ledger.check_day(v.date, closed)
        require(
            v.currency != v.base
            and not any(
                r["kind"] == "FX rate"
                and (r["currency"], r["base"], r["date"])
                == (v.currency, v.base, str(v.date))
                for r in rows
            ),
            "Use different currencies and one FX rate per pair and date",
        )
    elif isinstance(v, TaxRate):
        ledger.check_day(v.date, closed)
        require(
            not any(
                r["kind"] == "Tax rate"
                and r["code"] == v.code
                and r["date"] == str(v.date)
                for r in rows
            ),
            "Tax code already has a rate for this date",
        )
    elif isinstance(v, Exchange):
        ledger.check_day(v.date, closed)
        require(
            v.sold != v.bought
            and not any(
                r["kind"] == "FX exchange"
                and r["reference"].casefold() == v.reference.casefold()
                for r in rows
            ),
            "Choose different currencies and a unique exchange reference",
        )
    elif isinstance(v, Filing):
        require(
            v.start <= v.end <= date.fromisoformat(today()), "Invalid tax filing dates"
        )
        require(
            not any(
                r["kind"] == "Tax filing"
                and r["currency"] == v.currency
                and (
                    r["reference"].casefold() == v.reference.casefold()
                    or r["start"] <= str(v.end)
                    and r["end"] >= str(v.start)
                )
                for r in rows
            ),
            "This currency already has a filing reference or overlapping period",
        )
        ledger.check_day(today(), closed)
        record["tax_totals"] = tax_report(
            ledger.entries(c), str(v.start), str(v.end), v.currency
        )
        output = sum((D(r["output"]) for r in record["tax_totals"]), D(0))
        input_tax = sum((D(r["input"]) for r in record["tax_totals"]), D(0))
        record.update(
            date=today(),
            net_due=str(output - input_tax),
            memo="Tax filing reclassification",
            lines=[
                {
                    "account": k,
                    "debit": str(max(value, D(0))),
                    "credit": str(max(-value, D(0))),
                }
                for k, value in (
                    ("2100", output),
                    ("1220", -input_tax),
                    ("2120", input_tax - output),
                )
                if value
            ],
        )
    elif isinstance(v, TaxPayment):
        user.allow(user.permits("Finance"))
        ledger.check_day(v.date, closed)
        filing = next(
            (r for r in rows if r["kind"] == "Tax filing" and r["id"] == v.filing), None
        )
        paid = sum(
            (
                D(r["amount"])
                for r in rows
                if r["kind"] == "Tax payment" and r["filing"] == v.filing
            ),
            D(0),
        )
        require(
            filing
            and str(v.date) >= filing["date"]
            and paid + v.amount <= D(filing["net_due"]),
            "Choose an unpaid tax filing and an amount within its liability",
        )
        require(
            not any(
                r["kind"] == "Tax payment"
                and r["reference"].casefold() == v.reference.casefold()
                for r in rows
            ),
            "Tax payment reference already exists",
        )
        record.update(
            ledger.pair(
                "",
                str(v.date),
                filing["currency"],
                v.amount,
                "2120",
                "1000",
                v.reference,
                "Tax remittance",
            )
        )
    elif isinstance(v, (BankImport, BankSync)):
        currency, items = imported
        previous = {
            (r["bank"], r["currency"], r["transaction_id"]): r
            for r in rows
            if r["kind"] == "Bank transaction"
        }
        count = 0
        for item in items:
            require(
                item.amount != 0 and str(item.date) <= today(),
                "Bank transactions must be non-zero and dated on or before today",
            )
            data = item.model_dump(mode="json")
            key = (v.bank, currency, item.transaction_id)
            if old := previous.get(key):
                require(
                    old["date"] == data["date"] and D(old["amount"]) == item.amount,
                    "Feed reused a transaction ID with different posting data",
                )
                continue
            data.update(
                kind="Bank transaction",
                bank=v.bank,
                currency=currency,
                by=user.actor,
                at=now(),
            )
            append(c, data)
            previous[key] = data
            count += 1
        return {"imported": count, "skipped": len(items) - count}
    else:
        bank = next(
            (
                r
                for r in rows
                if r["kind"] == "Bank transaction" and r["id"] == v.transaction
            ),
            None,
        )
        require(
            bank
            and not any(
                r["kind"] == "Bank match"
                and (r["transaction"] == v.transaction or r["source"] == v.source)
                for r in rows
            ),
            "Bank transaction or journal movement is already matched",
        )
        candidates = bank_candidates(ledger.entries(c))
        candidate = next((x for x in candidates if x["source"] == v.source), None)
        require(
            candidate
            and candidate["currency"] == bank["currency"]
            and D(candidate["amount"]) == D(bank["amount"])
            and abs(
                (
                    date.fromisoformat(candidate["date"])
                    - date.fromisoformat(bank["date"])
                ).days
            )
            <= 7,
            "Bank match needs the same currency and amount within seven days",
        )
    record.update(by=user.actor, at=now())
    return record | {"id": append(c, record)}


def view(c, base, start, end, currency):
    rows = ledger.manual_rows(c)
    entries = ledger.entries(c)
    matched = {r["transaction"]: r["source"] for r in rows if r["kind"] == "Bank match"}
    return {
        "fx": fx_conversion(entries, rows, base, end, start),
        "tax": tax_report(entries, start, end, currency),
        "bank": [
            r | {"matched_source": matched.get(r["id"])}
            for r in rows
            if r["kind"] == "Bank transaction"
        ],
        "unmatched_books": [
            r for r in bank_candidates(entries) if r["source"] not in matched.values()
        ],
        "feeds": sorted(providers()),
        "rates": [r for r in rows if r["kind"] in ("FX rate", "Tax rate")],
        "filings": [
            r
            | {
                "balance": str(
                    D(r.get("net_due", "0"))
                    - sum(
                        (
                            D(p["amount"])
                            for p in rows
                            if p["kind"] == "Tax payment" and p["filing"] == r["id"]
                        ),
                        D(0),
                    )
                )
            }
            for r in rows
            if r["kind"] == "Tax filing"
        ],
    }

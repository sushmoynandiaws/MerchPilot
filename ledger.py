"""Double-entry journals linked to immutable commercial and warehouse records."""

from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, String, Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import store as db
from domain import Model, Short, now, require, today

state = Table(
    "ledger_state",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("closed_through", String, nullable=False),
)
journal = Table(
    "ledger_journal",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("body", JSON, nullable=False),
)
CHART = {
    "1000": ("Bank", "Asset"),
    "1010": ("Cash", "Asset"),
    "1020": ("FX clearing", "Asset"),
    "1100": ("Buyer receivables", "Asset"),
    "1110": ("Commission receivables", "Asset"),
    "1200": ("Raw materials inventory", "Asset"),
    "1210": ("Work in progress", "Asset"),
    "1220": ("Recoverable input tax", "Asset"),
    "1500": ("Equipment", "Asset"),
    "2000": ("Commercial payables", "Liability"),
    "2010": ("Goods received not invoiced", "Liability"),
    "2020": ("Materials supplier payables", "Liability"),
    "2030": ("Wages payable", "Liability"),
    "2040": ("Payroll deductions payable", "Liability"),
    "2100": ("Output tax", "Liability"),
    "2120": ("Filed tax settlement", "Liability"),
    "3000": ("Owner equity", "Equity"),
    "3100": ("Opening balance equity", "Equity"),
    "4000": ("Sales", "Income"),
    "4100": ("Commission income", "Income"),
    "4200": ("Other income", "Income"),
    "5000": ("Cost of sales", "Expense"),
    "5100": ("Factory expense", "Expense"),
    "5200": ("Operating expense", "Expense"),
    "5300": ("Inventory adjustments", "Expense"),
    "5400": ("Supplier purchase credits", "Expense"),
    "5500": ("Payroll expense", "Expense"),
}
CONTROL = {
    "1020",
    "1220",
    "2100",
    "2120",
    "1100",
    "1110",
    "1200",
    "2000",
    "2010",
    "2020",
    "2030",
}
INVOICE_ACCOUNTS = {
    "Buyer receivable": ("1100", "4000"),
    "Commission receivable": ("1110", "4100"),
    "Factory payable": ("5100", "2000"),
    "Expense payable": ("5200", "2000"),
}


class Entry(Model):
    account: Short
    debit: Annotated[D, Field(ge=0, max_digits=20, decimal_places=8)] = D(0)
    credit: Annotated[D, Field(ge=0, max_digits=20, decimal_places=8)] = D(0)


class Manual(Model):
    kind: Literal["Journal"]
    date: date
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    reference: Short
    memo: Short
    lines: list[Entry] = Field(min_length=2, max_length=40)


class Reverse(Model):
    kind: Literal["Reverse journal"]
    date: date
    journal: int = Field(gt=0)
    reference: Short
    memo: Short


class Close(Model):
    kind: Literal["Close period"]
    through: date
    memo: Short


class Account(Model):
    kind: Literal["Account"]
    code: str = Field(pattern=r"^[1-9][0-9]{3,7}$")
    name: Short
    type: Literal["Asset", "Liability", "Equity", "Income", "Expense"]


class Write(Model):
    data: Annotated[Manual | Reverse | Close | Account, Field(discriminator="kind")]


def lock(c):
    insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
    c.execute(
        insert(state)
        .values(id=1, revision=0, closed_through="")
        .on_conflict_do_nothing()
    )
    c.execute(state.update().where(state.c.id == 1).values(revision=state.c.revision))
    return c.execute(
        select(state.c.revision, state.c.closed_through).where(state.c.id == 1)
    ).one()


def check_day(day, closed):
    require(
        closed < str(day) <= today(),
        "Posting date is in a closed period or in the future",
    )


def settings(c):
    row = c.execute(select(state.c.revision, state.c.closed_through)).first()
    return (row.revision, row.closed_through) if row else (0, "")


def manual_rows(c):
    return [
        dict(r.body, id=r.id) for r in c.execute(select(journal).order_by(journal.c.id))
    ]


def chart(rows):
    return CHART | {
        r["code"]: (r["name"], r["type"]) for r in rows if r["kind"] == "Account"
    }


def save(c, user, v):
    user.allow(user.full and (user == "manager" or user.permits("Finance")))
    _, closed = lock(c)
    rows = manual_rows(c)
    if isinstance(v, Close):
        user.allow(user == "manager")
        check_day(v.through, closed)
        c.execute(state.update().values(closed_through=str(v.through)))
        record = v.model_dump(mode="json")
    elif isinstance(v, Account):
        require(v.code not in chart(rows), "Account code already exists")
        record = v.model_dump(mode="json")
    else:
        user.allow(user.permits("Finance"))
        check_day(v.date, closed)
        require(
            not any(
                r.get("reference", "").casefold() == v.reference.casefold()
                for r in rows
            ),
            "Journal reference already exists",
        )
        if isinstance(v, Reverse):
            old = next(
                (r for r in rows if r["id"] == v.journal and r["kind"] == "Journal"),
                None,
            )
            require(
                old
                and old["date"] <= str(v.date)
                and not any(r.get("reversal_of") == v.journal for r in rows),
                "Choose an unreversed original journal and a date on or after posting",
            )
            record = {
                "kind": v.kind,
                "date": str(v.date),
                "currency": old["currency"],
                "reference": v.reference,
                "memo": v.memo,
                "reversal_of": v.journal,
                "lines": [
                    {
                        "account": r["account"],
                        "debit": r["credit"],
                        "credit": r["debit"],
                    }
                    for r in old["lines"]
                ],
            }
        else:
            accounts = chart(rows)
            require(
                all(
                    r.account in accounts and r.account not in CONTROL for r in v.lines
                ),
                "Use registered accounts. Control accounts are posted from their source registers.",
            )
            require(
                all(bool(r.debit) != bool(r.credit) for r in v.lines),
                "Enter exactly one debit or credit on each line",
            )
            require(
                sum(r.debit for r in v.lines) == sum(r.credit for r in v.lines),
                "Journal debits and credits must balance exactly",
            )
            record = v.model_dump(mode="json")
    record.update(by=user.actor, at=now())
    identity = c.execute(journal.insert().values(body=record)).inserted_primary_key[0]
    c.execute(state.update().values(revision=state.c.revision + 1))
    return dict(record, id=identity)


def pair(
    source,
    posting_date,
    currency,
    amount,
    debit,
    credit,
    reference,
    memo,
    order=None,
    line=None,
):
    return {
        "source": source,
        "date": posting_date,
        "currency": currency,
        "reference": reference,
        "memo": memo,
        "order": order,
        "line": line,
        "lines": [
            {"account": debit, "debit": str(amount), "credit": "0"},
            {"account": credit, "debit": "0", "credit": str(amount)},
        ],
    }


def tax_lines(entry, row, reverse=False):
    if not row.get("tax_code"):
        return entry
    tax = D(row["tax"])
    net = D(row["amount"])
    sign = -1 if reverse else 1
    entry.update(
        tax_code=row["tax_code"],
        tax_direction=row["tax_direction"],
        tax_base=str(net * sign),
        tax_value=str(tax * sign),
    )
    if tax:
        if row["tax_direction"] == "output":
            entry["lines"][0]["debit"] = str(net + tax)
            entry["lines"].append({"account": "2100", "debit": "0", "credit": str(tax)})
        elif reverse:
            entry["lines"][0]["debit"] = str(net + tax)
            entry["lines"].append({"account": "1220", "debit": "0", "credit": str(tax)})
        else:
            entry["lines"][1]["credit"] = str(net + tax)
            entry["lines"].append({"account": "1220", "debit": str(tax), "credit": "0"})
    return entry


def commercial(c):
    import merch

    result = []
    invoices = {}
    postings = {}
    table = merch.records
    kind = table.c.body["kind"].as_string()
    rows = c.execute(
        select(table.c.scope, table.c.body)
        .where(
            kind.in_(
                (
                    "Financial invoice",
                    "Settlement",
                    "Void invoice",
                    "Reverse settlement",
                )
            )
        )
        .order_by(table.c.id)
    )
    for key, row in rows:
        if not key.startswith("O"):
            continue
        order, line = map(int, key[1:].split("-"))
        source = f"{key}/{row['revision']}"
        if row["kind"] in ("Void invoice", "Reverse settlement"):
            original = postings[(key, row["target_revision"])]
            result.append(
                {
                    **original,
                    "source": source,
                    "date": row["event_date"],
                    "reference": row["reference"],
                    "memo": row["kind"],
                    **(
                        {
                            "tax_base": str(-D(original["tax_base"])),
                            "tax_value": str(-D(original["tax_value"])),
                        }
                        if original.get("tax_code")
                        else {}
                    ),
                    "lines": [
                        {
                            "account": line["account"],
                            "debit": line["credit"],
                            "credit": line["debit"],
                        }
                        for line in original["lines"]
                    ],
                }
            )
        elif row["kind"] == "Financial invoice":
            invoices[(key, row["revision"])] = row
            dr, cr = INVOICE_ACCOUNTS[row["invoice_type"]]
            result.append(
                tax_lines(
                    pair(
                        source,
                        row["issued"],
                        row["currency"],
                        row["amount"],
                        dr,
                        cr,
                        row["reference"],
                        row["invoice_type"],
                        order,
                        line,
                    ),
                    row,
                )
            )
        else:
            invoice = invoices[(key, row["invoice_revision"])]
            cash = "1010" if row["method"] == "Cash" else "1000"
            control = INVOICE_ACCOUNTS[invoice["invoice_type"]]
            dr, cr = (
                (cash, control[0])
                if invoice["invoice_type"].endswith("receivable")
                else (control[1], cash)
            )
            result.append(
                pair(
                    source,
                    row["event_date"],
                    invoice["currency"],
                    row["amount"],
                    dr,
                    cr,
                    row["transaction_ref"],
                    "Invoice settlement",
                    order,
                    line,
                )
            )
        postings[(key, row["revision"])] = result[-1]
    return result


def materials(rows, warehouse):
    indexed = {r["revision"]: r for r in rows}
    result = []
    for row in rows:
        kind, revision = row["kind"], row["revision"]
        source = f"PROC/{revision}"
        if kind == "Goods receipt" and not D(row["quantity"]):
            continue
        if kind in (
            "Goods receipt",
            "Stock adjustment",
            "Supplier bill",
            "Supplier payment",
            "Supplier credit note",
        ):
            if kind in ("Supplier payment", "Supplier credit note"):
                bill = indexed[row["bill"]]
                lot = warehouse.lots[bill["receipt"]]
                amount, dr, cr = (
                    D(row["amount"]),
                    "2020",
                    "5400"
                    if kind == "Supplier credit note"
                    else "1010"
                    if row["method"] == "Cash"
                    else "1000",
                )
            else:
                lot = warehouse.lots[
                    revision if kind == "Goods receipt" else row["receipt"]
                ]
                q = D(row["delta"] if kind == "Stock adjustment" else row["quantity"])
                amount = abs(q) * D(lot["unit_price"])
                dr, cr = {
                    "Goods receipt": ("1200", "2010"),
                    "Supplier bill": ("2010", "2020"),
                    "Stock adjustment": ("1200", "5300") if q > 0 else ("5300", "1200"),
                }[kind]
            purchase = indexed[lot["purchase"]]
            entry = pair(
                source,
                row.get("received") or row["event_date"],
                lot["currency"],
                amount,
                dr,
                cr,
                row["reference"],
                kind,
                purchase["order"],
                purchase["line"],
            )
            result.append(
                tax_lines(entry, row, reverse=kind == "Supplier credit note")
                if kind in ("Supplier bill", "Supplier credit note")
                else entry
            )
        elif kind in ("Material issue", "Material return"):
            returned = kind == "Material return"
            issue = indexed[row["issue"]] if returned else row
            reservation = indexed[issue["reservation"]]
            costs = defaultdict(D)
            for allocation in [row] if returned else warehouse.issued[revision]:
                lot = warehouse.lots[allocation["receipt"]]
                costs[lot["currency"]] += D(lot["unit_price"]) * D(
                    allocation["quantity"]
                )
            for currency, amount in sorted(costs.items()):
                result.append(
                    pair(
                        f"{source}/{currency}",
                        row["event_date"],
                        currency,
                        amount,
                        "1200" if returned else "1210",
                        "1210" if returned else "1200",
                        row["reference"] if returned else f"Issue #{revision}",
                        kind,
                        reservation["order"],
                        reservation["line"],
                    )
                )
    return result


def entries(c, procurement=None, warehouse=None, manual=None):
    import floor

    if procurement is None:
        import advanced

        procurement = advanced.all_rows(c)
    if warehouse is None:
        from warehouse import Warehouse

        warehouse = Warehouse(procurement)
    if manual is None:
        manual = manual_rows(c)
    result = commercial(c) + materials(procurement, warehouse)
    result.extend(floor.postings(c))
    result.extend(dict(r, source=f"GL/{r['id']}") for r in manual if r.get("lines"))
    for r in (x for x in manual if x["kind"] == "FX exchange"):
        result.extend(
            (
                pair(
                    f"GL/{r['id']}/SOLD",
                    r["date"],
                    r["sold"],
                    r["sold_amount"],
                    "1020",
                    "1000",
                    r["reference"],
                    "FX sold",
                ),
                pair(
                    f"GL/{r['id']}/BOUGHT",
                    r["date"],
                    r["bought"],
                    r["bought_amount"],
                    "1000",
                    "1020",
                    r["reference"],
                    "FX bought",
                ),
            )
        )
    return result


def wip_balance(postings, order, line, day):
    result = defaultdict(D)
    for r in postings:
        if r.get("order") == order and r.get("line") == line and r["date"] <= day:
            for x in r["lines"]:
                if x["account"] == "1210":
                    result[r["currency"]] += D(x["debit"]) - D(x["credit"])
    return result


def dispatch_cost(c, order, line, version, day, previous, current, qty, actor):
    from finance_ops import append

    require(
        qty and previous < current <= qty, "Invalid dispatch quantity for cost posting"
    )
    postings = entries(c)
    require(
        not any(
            r.get("order") == order
            and r.get("line") == line
            and r["date"] > day
            and any(x["account"] == "1210" for x in r["lines"])
            for r in postings
        ),
        "Dispatch date cannot precede the latest WIP movement on this line",
    )
    for currency, balance in sorted(wip_balance(postings, order, line, day).items()):
        require(balance >= 0, "Review negative work in progress before dispatch")
        amount = (
            balance
            if current == qty
            else (balance * D(current - previous) / D(qty - previous)).quantize(
                D(".000000000001"), rounding="ROUND_DOWN"
            )
        )
        if amount:
            entry = pair(
                f"O{order}-{line}/SHIP/{version}",
                day,
                currency,
                amount,
                "5000",
                "1210",
                f"PO {order} / v{version}",
                "Dispatch cost",
                order,
                line,
            )
            append(c, entry | {"kind": "Dispatch cost", "by": actor, "at": now()})


def report(c, procurement, warehouse, as_of, start=None, detail=True):
    manual = manual_rows(c)
    accounts = chart(manual)
    postings = entries(c, procurement, warehouse, manual)
    dated = sorted(
        (r for r in postings if r["date"] <= as_of),
        key=lambda r: (r["date"], r["source"]),
    )
    balances = defaultdict(lambda: [D(0), D(0)])
    income = defaultdict(D)
    rows = []
    for entry in dated:
        currency = entry["currency"]
        for line in entry["lines"]:
            code = line["account"]
            debit, credit = D(line["debit"]), D(line["credit"])
            balance = balances[(currency, code)]
            balance[0] += debit
            balance[1] += credit
            if accounts[code][1] in ("Income", "Expense") and (
                not start or entry["date"] >= start
            ):
                income[(currency, code)] += credit - debit
            if detail and (not start or entry["date"] >= start):
                rows.append(
                    {
                        **line,
                        **{
                            k: entry.get(k)
                            for k in (
                                "source",
                                "date",
                                "currency",
                                "reference",
                                "memo",
                                "order",
                                "line",
                            )
                        },
                        "name": accounts[code][0],
                        "net_debit": str(balance[0] - balance[1]),
                    }
                )
    trial, pnl = [], []
    statements = defaultdict(lambda: defaultdict(D))
    for (currency, code), (debits, credits) in sorted(balances.items()):
        name, category = accounts[code]
        balance = debits - credits
        trial.append(
            {
                "currency": currency,
                "account": code,
                "name": name,
                "type": category,
                "debit": str(max(balance, D(0))),
                "credit": str(max(-balance, D(0))),
            }
        )
        if category == "Asset":
            statements[currency]["assets"] += balance
        elif category == "Liability":
            statements[currency]["liabilities"] -= balance
        elif category == "Equity":
            statements[currency]["equity"] -= balance
        else:
            statements[currency]["earnings_to_date"] -= balance
            statements[currency]["period_profit"] += income[(currency, code)]
            pnl.append(
                {
                    "currency": currency,
                    "account": code,
                    "name": name,
                    "type": category,
                    "amount": str(income[(currency, code)]),
                }
            )
    summary = []
    for currency, item in sorted(statements.items()):
        closing_equity = item["equity"] + item["earnings_to_date"]
        summary.append(
            {
                "currency": currency,
                "assets": str(item["assets"]),
                "liabilities": str(item["liabilities"]),
                "equity": str(closing_equity),
                "period_profit": str(item["period_profit"]),
                "wip": str(
                    balances[(currency, "1210")][0] - balances[(currency, "1210")][1]
                ),
                "cogs": str(-income[(currency, "5000")]),
                "supplier_credits": str(income[(currency, "5400")]),
                "filed_tax_balance": str(
                    balances[(currency, "2120")][1] - balances[(currency, "2120")][0]
                ),
                "inventory": str(
                    balances[(currency, "1200")][0] - balances[(currency, "1200")][1]
                ),
                "balance_check": str(
                    item["assets"] - item["liabilities"] - closing_equity
                ),
            }
        )
    return {
        "accounts": [
            {"code": code, "name": a[0], "type": a[1], "control": code in CONTROL}
            for code, a in sorted(accounts.items())
        ],
        "closed_through": settings(c)[1],
        "journal": rows,
        "trial": trial,
        "pnl": pnl,
        "summary": summary,
        "history": [
            r
            for r in manual
            if r["kind"] in ("Journal", "Reverse journal", "Close period")
        ]
        if detail
        else [],
    }

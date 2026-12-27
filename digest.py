"""Durable report snapshots and explicit, single-use dispatch."""

import logging
import os
import re
import smtplib
import ssl
from collections import Counter
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Literal

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, String, Table, select
from sqlalchemy.exc import IntegrityError

import access
import advanced
import office
import reports
import store as db
import vault
from domain import DHAKA, Model, now, require, today
from operations import compose, pipeline, worklist

outbox = Table(
    "outbox",
    db.meta,
    Column("id", Integer, primary_key=True),
    Column("slot", String, unique=True, nullable=True),
    Column("status", String),
    Column("kind", String),
    Column("buyer", String),
    Column("info", JSON),
    Column("sheets", JSON),
)

default_schedule = {
    "daily": False,
    "weekly": False,
    "time": "17:00",
    "weekday": 3,
    "recipient": "",
}


class Schedule(Model):
    daily: bool
    weekly: bool
    time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    weekday: int = Field(ge=0, le=6)
    recipient: str = Field(default="", max_length=254)


class Draft(Model):
    item: str
    ai: bool = False


class Letter(Model):
    version: int
    item: str
    recipient: str = Field(max_length=254)
    subject: str = Field(min_length=1, max_length=180)
    text: str = Field(min_length=1, max_length=4500)


class Decision(Model):
    action: Literal["send", "dismiss", "approve"]
    recipient: str = Field(default="", max_length=254)


def address(raw):
    require(
        re.fullmatch(r"[A-Za-z0-9_+.-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", raw),
        "Supply one valid recipient address",
    )
    return raw


def sender():
    account = vault.read("account") or {}
    if (
        account.get("provider") == "Gmail"
        and account.get("allow_send")
        and not account.get("paused")
    ):
        return ("smtp.gmail.com", 465, account["email"], vault.unlock(account["auth"]))
    if all(os.getenv("ERP_SMTP_" + k) for k in ("HOST", "USER", "PASSWORD")):
        return (
            os.environ["ERP_SMTP_HOST"],
            int(os.getenv("ERP_SMTP_PORT", "465")),
            os.environ["ERP_SMTP_USER"],
            os.environ["ERP_SMTP_PASSWORD"],
        )


def configured():
    return sender() is not None


def send(info, sheets):
    msg = EmailMessage()
    host, port, user, password = sender()
    msg["From"] = address(user)
    msg["To"] = address(info["recipient"])
    msg["Subject"] = info["subject"]
    msg.set_content(info["text"])
    if sheets:
        msg.add_attachment(
            office.workbook(sheets),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="MerchPilot-report.xlsx",
        )
    opts = {"host": host, "port": port, "timeout": 25}
    tls = ssl.create_default_context()
    with (
        smtplib.SMTP_SSL(**opts, context=tls) if port == 465 else smtplib.SMTP(**opts)
    ) as server:
        if port != 465:
            server.starttls(context=tls)
        server.login(user, password)
        server.send_message(msg)


def issue(c, u, key):
    u.allow(not u.masked)
    orders = u.orders(c)
    items = worklist(
        orders, milestones=advanced.milestone_calendar(orders, advanced.all_rows(c))
    )
    item = next((e for e in items if e["id"] == key), None)
    require(item, "This item has changed or was resolved. Refresh the list.")
    return next(o for o in orders if o["id"] == item["oid"]), item


def draft(c, u, body):
    order, item = issue(c, u, body.item)
    if body.ai:
        u.allow(u.full)
    return dict(compose(order, item, body.ai), version=order["version"])


def queue(c, u, body):
    u.edit()
    order, item = issue(c, u, body.item)
    require(
        body.version == order["version"],
        "Order changed. Regenerate this reminder before submitting.",
    )
    address(body.recipient)
    require(not re.search(r"[\r\n]", body.subject), "Enter a single-line subject")
    info = {
        **body.model_dump(),
        "at": now(),
        "by": u.actor,
        "version": order["version"],
        "owner": item["owner"],
    }
    c.execute(
        outbox.insert().values(
            kind="Follow-up",
            buyer=order["buyer"],
            info=info,
            status="Pending",
            sheets={},
        )
    )


def visible(u, r):
    return not u.masked and (u.full if not r.buyer else u.can_see(r.buyer))


def listing(c, u, kind):
    u.allow(not u.masked)
    rows = c.execute(
        select(
            outbox.c.id, outbox.c.kind, outbox.c.info, outbox.c.buyer, outbox.c.status
        )
        .where(
            outbox.c.kind == "Follow-up"
            if kind == "mail"
            else outbox.c.kind != "Follow-up"
        )
        .order_by(outbox.c.id.desc())
    )
    return [
        dict(r.info, id=r.id, status=r.status, kind=r.kind)
        for r in rows
        if visible(u, r)
    ]


def book(c, u, rid):
    row = c.execute(select(outbox).where(outbox.c.id == rid)).first()
    require(row and visible(u, row) and row.sheets, "Report unavailable")
    return row.sheets


def decide(u, rid, v):
    u.allow(u == "manager")
    state = {"approve": "Approved", "dismiss": "Dismissed", "send": "Sending"}[v.action]
    with db.engine.begin() as c:
        row = c.execute(select(outbox).where(outbox.c.id == rid)).first()
        require(row, "Unknown draft")
        if v.action == "send":
            require(row.status == "Approved", "Approve before sending")
            require(configured(), "Configure SMTP before sending")
        elif v.action == "approve":
            require(row.status == "Pending", "Already reviewed")
        else:
            require(
                row.status in ("Pending", "Approved"), "Cannot dismiss this message"
            )
        info = row.info
        if row.kind == "Follow-up" and v.action != "dismiss":
            o, _ = issue(c, u, info["item"])
            require(
                o["version"] == info["version"],
                "Order changed. Dismiss this draft and prepare a new one.",
            )
        if v.action == "approve":
            info.update(
                recipient=address(v.recipient), approvedBy=u.actor, approvedAt=now()
            )
        if v.action == "send":
            require(
                info["recipient"] == v.recipient, "Recipient changed. Refresh first."
            )
        info.update(acted=now(), actor=u.actor)
        if (
            c.execute(
                outbox.update()
                .where(outbox.c.id == rid, outbox.c.status == row.status)
                .values(status=state, info=info)
            ).rowcount
            != 1
        ):
            raise RuntimeError("Already handled")
    if state == "Sending":
        try:
            send(info, row.sheets)
        except Exception:  # noqa: BLE001 - never log SMTP secrets or retry a possibly accepted delivery
            state = "Check delivery"
        else:
            state = "Sent"
        with db.engine.begin() as c:
            c.execute(outbox.update().where(outbox.c.id == rid).values(status=state))
        require(
            state == "Sent",
            "Unable to confirm delivery. Check your sent folder before creating another draft.",
        )
    return {"status": state}


def build(c, orders, end, days, inquiries):
    start = (end - timedelta(days=days - 1)).isoformat()
    prior = (end - timedelta(days=days * 2 - 1)).isoformat()
    end_date = end.isoformat()
    events = (
        c.execute(
            select(db.events)
            .where(db.events.c.oid.in_([o["id"] for o in orders]))
            .order_by(db.events.c.id)
        )
        .mappings()
        .all()
    )
    current = Counter()
    previous = Counter()
    for e in events:
        dt = reports.local(e["at"])
        if not prior <= dt <= end_date:
            continue
        target = current if dt >= start else previous
        target["Order updates"] += 1
        if e["action"] == "approve":
            target["Approvals"] += 1
        if e["action"] == "production":
            for k in ("Packing", "Shipped"):
                target[k] += e["after"][k] - e["before"][k]
    comparison = [
        {
            "Metric": k,
            "Current": current[k],
            "Previous": previous[k],
            "Change": current[k] - previous[k],
        }
        for k in ("Order updates", "Approvals", "Packing", "Shipped")
    ]
    todo = worklist(
        orders, inquiries, advanced.milestone_calendar(orders, advanced.all_rows(c))
    )
    owners = Counter(i["owner"] for i in todo)
    late = Counter(i["owner"] for i in todo if i["due"] < today())
    owner_rows = [
        {"Merchandiser": k, "Open actions": n, "Overdue": late[k]}
        for k, n in owners.most_common()
    ]
    short = []
    for o in orders:
        for l in o["lines"]:
            qty = l["confirmed"].get("qty")
            if qty is None or qty > l["counts"]["Packing"]:
                short.append(
                    {
                        "PO": o["ref"],
                        "Style": l["style"],
                        "Colour": l["color"],
                        "Approved": qty or "Pending",
                        "Packed": l["counts"]["Packing"],
                        "Remaining": qty - l["counts"]["Packing"] if qty else "Pending",
                        "Owner": o["owner"],
                    }
                )
    details = reports.rows(orders, events, start, end_date)
    summary = f"{start} to {end_date} • Dhaka\n\n{len(orders)} orders in view. {len(todo)} open actions, including {sum(late.values())} overdue.\n{current['Packing']:,} pieces packed and {current['Shipped']:,} shipped during this period. Previous period shipped {previous['Shipped']:,}.\n{len(short)} lines still need packing or quantity approval."
    return summary, {
        "Period comparison": comparison,
        "Open actions by owner": owner_rows,
        "Production gaps": short,
        "Monitoring": details,
    }


def generate(days, u, slot=None):
    end = datetime.now(DHAKA).date()
    kind = "Daily" if days == 1 else "Weekly"
    config = vault.read("schedule", default_schedule)
    with db.engine.begin() as c:
        if slot and c.scalar(select(outbox.c.id).where(outbox.c.slot == slot)):
            return
        orders = u.orders(c)
        db.show_canonical_partners(orders, db.partner_rows(c), u)
        summary, sheets = build(c, orders, end, days, pipeline(c, u))
        info = {
            "by": "Scheduler" if slot else u.actor,
            "at": now(),
            "subject": f"MerchPilot {kind} • {end}",
            "text": summary,
            "recipient": config["recipient"],
        }
        c.execute(
            outbox.insert().values(
                slot=slot, kind=kind, status="Pending", info=info, sheets=sheets
            )
        )
    if slot:
        access.audit("Scheduler", slot)


def tick():
    cfg = vault.read("schedule", default_schedule)
    dt = datetime.now(DHAKA)
    if dt.strftime("%H:%M") < cfg["time"]:
        return
    for key, days in [("daily", 1), ("weekly", 7)]:
        if cfg[key] and (days == 1 or dt.weekday() == cfg["weekday"]):
            generate(days, access.User("manager"), f"{key} {dt.date()}")


def poll(stop):
    while not stop.wait(30):
        try:
            tick()
        except IntegrityError:
            continue
        except Exception:  # noqa: BLE001 - a storage failure must not terminate scheduled reporting
            logging.getLogger("uvicorn.error").warning(
                "Scheduled report failed. Check workspace storage."
            )

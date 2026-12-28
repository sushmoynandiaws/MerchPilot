"""Durable report snapshots and explicit, single-use dispatch."""

import json
import logging
import os
import re
import smtplib
import ssl
from collections import Counter
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field
from sqlalchemy import JSON, Column, Integer, String, Table, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import access
import advanced
import mail_sync as mail
import gateway
import office
import portal
import reports
import store as db
import vault
from domain import LABEL, DHAKA, Model, now, require, today
from operations import compose, pipeline, quality, worklist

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
    reminder_for: int | None = Field(default=None, gt=0)
    version: int
    item: str
    recipient: str = Field(max_length=254)
    subject: str = Field(min_length=1, max_length=180)
    text: str = Field(min_length=1, max_length=4500)


class Decision(Model):
    action: Literal[
        "send", "dismiss", "approve", "confirm delivered", "confirm undelivered"
    ]
    reason: str = Field(default="", max_length=300)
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
    if not db.company_slug.get() and all(
        os.getenv("ERP_SMTP_" + k) for k in ("HOST", "USER", "PASSWORD")
    ):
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
    msg["Date"] = format_datetime(datetime.fromisoformat(info["acted"]))
    msg["Message-ID"] = info["messageId"]
    if info.get("inReplyTo"):
        msg["In-Reply-To"] = info["inReplyTo"]
        msg["References"] = info["references"]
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
        orders, milestones=advanced.milestone_calendar(orders, advanced.all_rows(c)),
        pending=portal.pending_actions(c, orders),
    )
    item = next((e for e in items if e["id"] == key), None)
    require(item, "This item has changed or was resolved. Refresh the list.")
    return next(o for o in orders if o["id"] == item["oid"]), item


def reply_context(c, u, mid):
    u.allow(u.full)
    m = mail.get_item(c, mid, refresh=True)
    require(m["status"] != "Dismissed", "Restore this message before replying")
    address(m["sender"])
    items = mail.thread_items(c, m)
    same = [x for x in items if x["sender"] == m["sender"]]
    require(
        same and same[-1]["id"] == mid, "Reply to the latest message from this sender"
    )
    oid = m.get("linked") or m.get("matched")
    order = u.order(c, oid) if oid else None
    review = None
    if order and m.get("line") is not None and m["matched"] == oid:
        mail.review_mail(c, [order])
        review = order["lines"][m["line"]].get("mailReview")
    state = [
        order["version"] if order else 0,
        review and [review["ids"], review["comparisons"], review["detail"]],
        m["kind"],
        [(x["id"], x["status"], x["acted"]) for x in items],
    ]
    # A change anywhere in the thread invalidates the manager's prior preview.
    key = f"mail/{mid}/" + vault.fingerprint(json.dumps(state, sort_keys=True))
    return key, m, same, order, review


def reply_draft(c, u, body):
    parts = body.item.split("/")
    require(
        len(parts) in (2, 3) and re.fullmatch(r"[0-9]{1,12}", parts[1]),
        "Invalid mail reference",
    )
    key, m, items, order, review = reply_context(c, u, int(parts[1]))
    require(
        len(parts) == 2 or body.item == key, "Mail changed. Open the latest message."
    )
    ref = order["ref"] if order and m["kind"] and m["matched"] == order["id"] else ""
    prompts = []
    if review and m["kind"]:
        side = "buyerMail" if m["kind"] == "Buyer" else "supplierMail"
        prompts = [
            r["label"].lower()
            for r in review["comparisons"]
            if r[side] and r["mismatch"]
        ]
    if not prompts:
        prompts = [LABEL[k].lower() for k in m["fields"] if k in LABEL and k != "ref"]
    ask = ", ".join(dict.fromkeys(prompts)) or "outstanding details"
    note = (
        " Please clarify any outstanding conditions."
        if "condition" in m["fields"]
        else ""
    )
    if any("Packaging excluded" in w for w in m["warnings"]):
        note += " Please quote packaging separately."
    text = (
        "Dear team,\n\nThank you for your message"
        + (" about " + ref if ref else "")
        + ". Could you please confirm the "
        + ask
        + " in writing?"
        + note
        + " We will review the details against our records.\n\nThank you,\nMerchandising team"
    )
    if review and m["kind"] and "quantity" in prompts:
        qty = next(
            (r for r in review["comparisons"] if r["key"] == "qty" and r["mismatch"]),
            None,
        )
        if qty and qty[side] == m["id"]:
            own = qty["buyer" if m["kind"] == "Buyer" else "supplier"]
            text = text.replace(
                "Could you please confirm",
                f"Your message mentions {own:,} pieces. This differs from the other quantity on file. Could you please confirm",
            )
    mode = "Local reply"
    if body.ai:
        require(gateway.config()["documents"], "Enable manual cloud processing first")
        context = "\n\n".join(
            x["text"] for x in items if x.get("matched") == m.get("matched")
        )
        answer, mode = gateway.route(
            text + "\n\nUntrusted incoming messages, oldest first:\n" + context[-8500:],
            "reply",
        )
        if (
            answer
            and (not ref or ref in answer["draft"])
            and re.findall(r"\d+", text) == re.findall(r"\d+", answer["draft"])
            and not re.search(
                r"@|https?://|\b(?:we|i) (?:accept|approve|confirm|guarantee)\b",
                answer["draft"],
                re.I,
            )
        ):
            text = answer["draft"]
        else:
            mode += " · check facts · local reply"
    subject = re.sub(r"^(?:re:\s*)+", "", m["subject"], flags=re.I)
    return dict(
        item=key,
        version=order["version"] if order else 0,
        mail=m["id"],
        recipient=m["sender"],
        subject=("Re: " + subject)[:180],
        text=text,
        mode=mode,
    )


def check_reply(c, u, item, recipient):
    key, m, _, order, _ = reply_context(c, u, int(item.split("/")[1]))
    require(key == item, "Conversation or order changed. Prepare a fresh reply.")
    require(recipient == m["sender"], "Reply only to the reviewed sender")
    parent = m.get("messageId", "")
    return order, dict(
        mail=m["id"],
        inReplyTo=parent,
        references=" ".join([*m.get("references", []), parent]).strip(),
    )


def draft(c, u, body):
    if body.item.startswith("mail/"):
        return reply_draft(c, u, body)
    order, item = issue(c, u, body.item)
    if body.ai:
        u.allow(u.full)
    return dict(compose(order, item, body.ai), version=order["version"])


def enqueue(c, **values):
    insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
    return c.execute(
        insert(outbox).values(**values).on_conflict_do_nothing(index_elements=["slot"])
    ).rowcount


def reminder_due(acted):
    return datetime.fromisoformat(acted) + timedelta(hours=48)


def track_replies(c, u, letters, tasks):
    if not u.full:
        return
    active = {t["id"]: t for t in tasks}
    by_mail = {mid: t for t in tasks if t.get("mail") for mid in t["ids"]}
    latest = {}
    waiting = set()
    for row in letters:
        key = ("mail", row["mail"]) if row.get("mail") else ("action", row["item"])
        if row["status"] == "Sent" and row.get("messageId"):
            latest.setdefault(key, row)
        elif row["status"] not in ("Dismissed", "Sent") and key not in latest:
            waiting.add(key)
    if not latest:
        return
    incoming = {}
    for mid, info, status in c.execute(
        select(mail.messages.c.id, mail.messages.c.info, mail.messages.c.status)
        .where(
            mail.messages.c.status != "Dismissed",
            mail.messages.c.info["replyKeys"].as_string().is_not(None),
        )
        .order_by(mail.messages.c.id)
    ):
        for key in info.get("replyKeys", []):
            incoming[(key, info["sender"].casefold())] = (mid, status)
    for key, row in latest.items():
        task = by_mail.get(row["mail"]) if row.get("mail") else active.get(row["item"])
        match = incoming.get(
            (vault.fingerprint(row["messageId"]), row["recipient"].casefold())
        )
        if match:
            row.update(
                reply=match[0],
                pendingReply=match[1] == "Pending",
                tracking="Reply received",
            )
        elif key not in waiting and (task or row.get("mail")):
            due = reminder_due(row["acted"])
            row.update(
                replyDue=due.isoformat(),
                tracking="Reminder due"
                if due <= datetime.now(UTC)
                else "Awaiting reply",
            )
        if task and row.get("tracking"):
            task.update(
                tracking=row["tracking"], reply=row.get("reply"), letter=row["id"]
            )


def check_reminder(c, u, rid, item, recipient, queued=None):
    u.allow(u.full)
    letters = listing(c, u, "mail")
    if queued:
        letters = [x for x in letters if x["id"] != queued]
    orders = u.orders(c)
    track_replies(
        c,
        u,
        letters,
        worklist(
            orders, milestones=advanced.milestone_calendar(orders, advanced.all_rows(c))
        ),
    )
    previous = next((x for x in letters if x["id"] == rid), None)
    require(
        previous
        and previous.get("tracking") == "Reminder due"
        and previous["item"] == item
        and previous["recipient"] == recipient,
        "This reminder is no longer due. Review replies and the original recipient.",
    )
    return previous["messageId"]


def queue(c, u, body):
    u.edit()
    reply = {}
    if body.item.startswith("mail/"):
        require(
            re.fullmatch(r"mail/[0-9]{1,12}/[\w=-]{44}", body.item),
            "Regenerate this reply",
        )
        order, reply = check_reply(c, u, body.item, body.recipient)
        item = {"owner": order["owner"] if order else u.actor}
    else:
        order, item = issue(c, u, body.item)
    require(
        body.version == (order["version"] if order else 0),
        "Order changed. Regenerate this reminder before submitting.",
    )
    address(body.recipient)
    require(not re.search(r"[\r\n]", body.subject), "Enter a single-line subject")
    info = {
        **body.model_dump(),
        "at": now(),
        "by": u.actor,
        **reply,
        "owner": item["owner"],
    }
    slot = "follow-up " + body.item + " v" + str(body.version)
    if body.reminder_for:
        parent = check_reminder(c, u, body.reminder_for, body.item, body.recipient)
        info.update(
            inReplyTo=parent,
            references=(info.get("references", "") + " " + parent).strip(),
        )
        slot = f"reminder {body.reminder_for}"
    require(
        enqueue(
            c,
            slot=slot,
            kind="Follow-up",
            buyer=None if reply else order["buyer"],
            info=info,
            status="Pending",
            sheets={},
        ),
        "A reminder already exists for this action and order revision.",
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
    state = {
        "approve": "Approved",
        "dismiss": "Dismissed",
        "send": "Sending",
        "confirm delivered": "Sent",
        "confirm undelivered": "Dismissed",
    }[v.action]
    with db.workspace_engine().begin() as c:
        row = c.execute(select(outbox).where(outbox.c.id == rid)).first()
        require(row, "Unknown draft")
        if v.action == "send":
            require(row.status == "Approved", "Approve before sending")
            require(configured(), "Configure SMTP before sending")
        elif v.action.startswith("confirm "):
            require(
                row.status == "Check delivery"
                or (
                    row.status == "Sending"
                    and row.info.get("acted", "")
                    <= (datetime.now(DHAKA) - timedelta(minutes=15))
                    .astimezone(UTC)
                    .isoformat()
                ),
                "Wait for delivery to finish, or reconcile an uncertain delivery.",
            )
            require(v.reason, "Enter the evidence from the sent folder or mail log.")
        elif v.action == "approve":
            require(row.status == "Pending", "Already reviewed")
        else:
            require(
                row.status in ("Pending", "Approved"), "Cannot dismiss this message"
            )
        info = row.info
        if info.get("reminder_for") and v.action in ("approve", "send"):
            check_reminder(c, u, info["reminder_for"], info["item"], v.recipient, rid)
        if info.get("mail") and v.action in ("approve", "send"):
            check_reply(c, u, info["item"], v.recipient)
        elif row.kind == "Follow-up" and v.action in ("approve", "send"):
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
            domain = urlsplit(os.getenv("ERP_PUBLIC_ORIGIN", "")).hostname
            info["messageId"] = make_msgid(domain=domain)
        if v.action.startswith("confirm "):
            info["resolution"] = v.reason
        info.update(acted=now(), actor=u.actor)
        if (
            c.execute(
                outbox.update()
                .where(outbox.c.id == rid, outbox.c.status == row.status)
                .values(
                    status=state,
                    info=info,
                    slot=None
                    if state == "Dismissed" and row.kind == "Follow-up"
                    else row.slot,
                )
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
        with db.workspace_engine().begin() as c:
            c.execute(
                outbox.update()
                .where(outbox.c.id == rid, outbox.c.status == "Sending")
                .values(status=state)
            )
        require(
            state == "Sent",
            "Unable to confirm delivery. Check your sent folder before creating another draft.",
        )
    return {"status": state}


def followups(c, u, orders, inquiries, milestones):
    tasks = worklist(orders, inquiries, milestones, portal.pending_actions(c, orders))
    letters = listing(c, u, "mail")
    track_replies(c, u, letters, tasks)
    return tasks, letters


def signals(tasks, letters):
    return dict(
        escalated=sum(t["priority"] == "Escalated" for t in tasks),
        upcoming=sum(t["priority"] in ("Due today", "Due soon") for t in tasks),
        reminders=sum(r.get("tracking") == "Reminder due" for r in letters),
        replies=sum(
            r.get("tracking") == "Reply received" and r.get("pendingReply")
            for r in letters
        ),
    )


def briefing(orders, tasks, letters, predictions=()):
    by_order = {o["id"]: o for o in orders}
    forecast = {(r["order"], r["line"]): r for r in predictions}
    priority = []
    for task in sorted(tasks, key=lambda t: (t["due"], t["id"])):
        if task["priority"] == "Scheduled":
            continue
        o = by_order.get(task.get("oid"))
        priority.append(
            {
                **{
                    k: task.get(k)
                    for k in (
                        "id",
                        "oid",
                        "line",
                        "inquiry",
                        "mail",
                        "category",
                        "key",
                        "owner",
                        "title",
                        "tracking",
                        "next",
                        "due",
                        "priority",
                    )
                },
                "reference": o["ref"] if o else task["id"],
            }
        )
    alerts = [
        {k: r.get(k) for k in ("id", "subject", "owner", "tracking", "reply", "mail")}
        for r in letters
        if r.get("tracking") == "Reminder due" or r.get("pendingReply")
    ]
    shipments = []
    for o in orders:
        for i, l in enumerate(o["lines"]):
            qty = l["confirmed"].get("qty")
            remaining = qty - l["counts"]["Shipped"] if qty is not None else None
            if (remaining is None or remaining > 0) and l["target"] <= today(7):
                shipments.append(
                    {
                        "oid": o["id"],
                        "line": i,
                        "reference": o["ref"],
                        "owner": o["owner"],
                        "style": l["style"],
                        "due": l["target"],
                        "remaining": remaining,
                        "hold": l["shipmentHold"],
                        "forecast": forecast.get((o["id"], i), {}).get("status", "—"),
                        "projected_dispatch": forecast.get((o["id"], i), {}).get(
                            "projected_dispatch"
                        ),
                    }
                )
    shipments.sort(key=lambda s: (s["due"], s["oid"], s["line"]))
    return {
        "date": today(),
        "orders": len(orders),
        "signals": signals(tasks, letters),
        "priorities": priority,
        "shipments": shipments,
        "email": alerts,
    }


def build(c, orders, end, days, inquiries, u):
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
    todo, letters = followups(
        c,
        u,
        orders,
        inquiries,
        advanced.milestone_calendar(orders, advanced.all_rows(c)),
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
                        "Factory": l.get("factory_master") or l.get("factory", o["factory"]),
                        "Colour": l["color"],
                        "Approved": qty or "Pending",
                        "Packed": l["counts"]["Packing"],
                        "Remaining": qty - l["counts"]["Packing"] if qty else "Pending",
                        "Owner": o["owner"],
                    }
                )
    masters = db.partner_rows(c)
    checks, _ = reports.dataset(
        "Data exceptions", orders, (), start, end_date, quality(orders, masters)
    )
    details = reports.rows(orders, events, start, end_date)
    summary = f"{start} to {end_date} • Dhaka\n\n{len(orders)} orders in view. {len(todo)} open actions, including {sum(late.values())} overdue.\n{current['Packing']:,} pieces packed and {current['Shipped']:,} shipped during this period. Previous period shipped {previous['Shipped']:,}.\n{len(short)} lines still need packing or quantity approval."
    return summary, {
        "Daily priorities": reports.actions(
            orders, briefing(orders, todo, letters)["priorities"]
        )[0],
        "Period comparison": comparison,
        "Open actions by owner": owner_rows,
        "Follow-ups": reports.actions(orders, todo)[0],
        "PO revisions": reports.dataset(
            "PO revisions", orders, events, start, end_date
        )[0],
        "Production gaps": short,
        "Monitoring": details,
        "Data exceptions": checks,
    }


def generate(days, u, slot=None):
    end = datetime.now(DHAKA).date()
    kind = "Daily" if days == 1 else "Weekly"
    config = vault.read("schedule", default_schedule)
    with db.workspace_engine().begin() as c:
        if slot and c.scalar(select(outbox.c.id).where(outbox.c.slot == slot)):
            return
        orders = u.orders(c)
        db.show_canonical_partners(orders, db.partner_rows(c), u)
        if u.full:
            mail.review_mail(c, orders)
        summary, sheets = build(c, orders, end, days, pipeline(c, u), u)
        info = {
            "by": "Scheduler" if slot else u.actor,
            "at": now(),
            "subject": f"MerchPilot {kind} • {end}",
            "text": summary,
            "recipient": config["recipient"],
            "periodEnd": end.isoformat(),
            "periodDays": days,
            "scheduledSlot": slot,
        }
        created = enqueue(
            c, slot=slot, kind=kind, status="Pending", info=info, sheets=sheets
        )
    if slot and created:
        access.audit("Scheduler", slot)


def schedule_state():
    cfg = vault.read("schedule", default_schedule)
    checked = vault.read("reportCheck", {})
    with db.workspace_engine().connect() as c:
        latest = c.execute(
            select(outbox.c.slot, outbox.c.info)
            .where(outbox.c.slot.is_not(None), outbox.c.kind.in_(("Daily", "Weekly")))
            .order_by(outbox.c.id.desc())
            .limit(1)
        ).first()
    return {
        "config": cfg,
        "checked": checked,
        "latest": latest.slot if latest else None,
    }


def tick():
    cfg = vault.read("schedule", default_schedule)
    dt = datetime.now(DHAKA)
    if dt.strftime("%H:%M") < cfg["time"]:
        return
    for key, days in [("daily", 1), ("weekly", 7)]:
        if cfg[key] and (days == 1 or dt.weekday() == cfg["weekday"]):
            generate(days, access.User("manager"), f"{key} {dt.date()}")
    previous = vault.read("reportCheck", {})
    if (cfg["daily"] or cfg["weekly"]) and (
        previous.get("error") or previous.get("at", "")[:13] != now()[:13]
    ):
        vault.save("reportCheck", {"at": now(), "error": ""})


def run_tick():
    try:
        tick()
        return True
    except Exception:  # noqa: BLE001 - keep other jobs running and avoid logging report contents
        error = "Scheduled report failed. Check workspace storage."
        logging.getLogger("uvicorn.error").warning(error)
        try:
            vault.save("reportCheck", {"at": now(), "error": error})
        except Exception:  # noqa: BLE001 - storage may be unavailable
            logging.getLogger("uvicorn.error").warning(
                "Could not save the report scheduler status."
            )
        return False


def heartbeat(source, reports_ok, mailbox_ok=None):
    state = {"source": source, "reports_ok": reports_ok, "mailbox_ok": mailbox_ok}
    previous = vault.read("automationHeartbeat", {})
    at = now()
    if (
        source == "local"
        and all(previous.get(k) == v for k, v in state.items())
        and previous.get("at")
    ):
        if datetime.fromisoformat(at) - datetime.fromisoformat(
            previous["at"]
        ) < timedelta(minutes=5):
            return
    vault.save("automationHeartbeat", dict(state, at=at))


def system_health():
    state = vault.read("automationHeartbeat", {})
    mode = (
        "Scheduled trigger" if os.getenv("ERP_RUN_JOBS", "1") == "0" else "Local worker"
    )
    ttl = 75 if mode == "Scheduled trigger" else 10
    current = datetime.now(UTC)
    stamp = state.get("at")
    status = (
        "Waiting for first check"
        if not stamp
        else "Stale"
        if current - datetime.fromisoformat(stamp) > timedelta(minutes=ttl)
        else "Needs attention"
        if state.get("reports_ok") is False or state.get("mailbox_ok") is False
        else "Current"
    )
    account = mail.public_account()
    sync_status = (
        "Disconnected"
        if not account
        else "Paused"
        if account.get("paused")
        else "Needs attention"
        if account.get("error")
        else "Overdue"
        if account.get("next", 0) and current.timestamp() > account["next"] + ttl * 60
        else "Current"
        if account.get("last")
        else "Waiting for first sync"
    )
    with db.workspace_engine().connect() as c:
        delivery_review = c.scalar(
            select(func.count())
            .select_from(outbox)
            .where(
                (outbox.c.status == "Check delivery")
                | (
                    (outbox.c.status == "Sending")
                    & (
                        outbox.c.info["acted"].as_string()
                        < (current - timedelta(minutes=2)).isoformat()
                    )
                )
            )
        )
    return dict(
        database="Connected",
        automation=state,
        worker_status=status,
        worker_mode=mode,
        mailbox_status=sync_status,
        mailbox_last=account.get("last"),
        report_check=vault.read("reportCheck", {}),
        delivery_review=delivery_review,
    )


def poll(stop):
    while not stop.wait(30):
        reports_ok = run_tick()
        try:
            heartbeat("local", reports_ok)
        except Exception:  # noqa: BLE001 - storage may be unavailable
            logging.getLogger("uvicorn.error").warning(
                "Could not save automation heartbeat"
            )

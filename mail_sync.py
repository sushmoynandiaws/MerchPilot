"""Read-only email ingestion. Messages stay staged until an operator links one."""

import base64
import imaplib
import json
import os
import re
import ssl
import time
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import quote, urlencode

import httpx
from pydantic import Field, SecretStr
from sqlalchemy import JSON, Column, Integer, String, Table, select, func
from sqlalchemy.exc import IntegrityError

import store
import office
import vault
from domain import LABEL, DHAKA, Model, now, require, today
from extract import extract, pdf_text, extract_upload, _is_image

messages = Table(
    "mail_items",
    store.meta,
    Column("id", Integer, primary_key=True),
    Column("uid", String, unique=True),
    Column("status", String, index=True),
    Column("info", JSON),
    Column("payload", JSON),
    Column("order_id", Integer),
    Column("actor", String),
    Column("acted", String),
)
scans = Table(
    "mail_scans",
    store.meta,
    Column("mail", Integer, primary_key=True),
    Column("part", Integer, primary_key=True),
    Column("sealed", String, nullable=False),
)
HOSTS = {"Gmail": "imap.gmail.com"}
if os.getenv("ERP_IMAP_HOST"):
    HOSTS["IMAP"] = os.environ["ERP_IMAP_HOST"]
GOOGLE_API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URL = "https://oauth2.googleapis.com/token"
LIMIT = 4_500_000
BATCH = 20


class Folder(Model):
    folder: str = Field(
        min_length=1, max_length=90, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _./-]*$"
    )


class Connection(Folder):
    provider: Literal["Gmail", "IMAP"]
    email: str = Field(max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: SecretStr
    allow_send: bool = False


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.skip = True
        if tag in ("br", "tr", "p", "div", "li"):
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def parse(raw):
    m = BytesParser(policy=policy.default).parsebytes(raw)
    sender = parseaddr(str(m.get("From", "")))[1][:254].lower()
    subject = " ".join(str(m.get("Subject", "No subject")).split())[:250]
    warnings = []
    try:
        stamp = parsedate_to_datetime(str(m.get("Date", "")))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        date = stamp.astimezone(DHAKA).date().isoformat()
        if date > today():
            warnings.append("Future message date. Verify the source date.")
            stamp = datetime.now(UTC)
    except (ValueError, TypeError, OverflowError):
        stamp = datetime.now(UTC)
        date = today()
        warnings.append("Missing message date. Verify the source date.")
    body = m.get_body(preferencelist=("plain", "html"))
    value = ""
    if body:
        value = body.get_payload(decode=True) or b""
        try:
            value = value.decode(body.get_content_charset() or "utf8", errors="replace")
        except LookupError:
            value = value.decode(errors="replace")
        if body.get_content_type() == "text/html":
            parser = Plain()
            parser.feed(value)
            value = "".join(parser.parts)
    value = re.split(r"(?im)^(?:On .{1,240}wrote:|> |-{3,}\s*Original Message)", value)[
        0
    ].strip()
    files, attachments, pending = [], [], {}
    sections = [subject + "\n" + value]
    for part in m.walk():
        name = part.get_filename()
        if (
            not name
            and part.get_content_disposition() != "attachment"
            and part.get_content_type() != "application/pdf"
        ):
            continue
        if len(files) >= 5:
            warnings.append("Additional attachments omitted. Check the original email.")
            break
        files.append(" ".join(str(name or "attachment").split())[:100])
        raw_file = part.get_payload(decode=True) or b""
        label = files[-1]
        meta = {"name": label, "part": len(files), "status": "Manual check"}
        attachments.append(meta)
        try:
            if raw_file.startswith(b"%PDF-"):
                try:
                    content = pdf_text(raw_file)
                except ValueError as exc:
                    if "No readable text" not in str(exc):
                        raise
                    content = None
            elif _is_image(raw_file):
                content = None
            elif (
                label.lower().endswith(".xlsx")
                or part.get_content_type() == office.MIME
            ):
                content = office.rows(raw_file, attachment=True)
            else:
                raise ValueError("Unsupported attachment. Check the original.")
            if content is None:
                pending[len(files)] = raw_file
                meta["status"] = "OCR pending"
            else:
                meta.update(
                    status="Read", page=1 + sum(x.count("\f") + 1 for x in sections)
                )
                sections.append(content)
        except ValueError as exc:
            warnings.append(f"{label}: {exc}")
    text = "\f".join(sections).replace("\x00", "").strip()
    if len(text) > 58000:
        warnings.append("Message truncated. Check the original.")
    if not value and len(sections) == 1:
        warnings.append("No readable body. Check the original message.")
    return (
        {
            "sender": sender,
            "subject": subject,
            "date": date,
            "files": files,
            "attachments": attachments,
            "sent": stamp.astimezone(UTC).isoformat(),
            "warnings": warnings,
        },
        text[:58000] or "(empty)",
        m,
        pending,
    )


def match(text, orders):
    hits = []
    folded = text.casefold()
    for o in orders:
        if any(
            v.casefold() in folded
            and re.search(
                r"(?<![\w-])" + re.escape(v) + r"(?![\w-])", text, re.IGNORECASE
            )
            for v in (o["ref"], o["code"])
        ):
            hits.append(o)
    if len(hits) != 1:
        return None, None, "Multiple POs" if hits else "Unmatched"
    o = hits[0]
    if len(o["lines"]) == 1:
        return o["id"], 0, "Exact PO"
    found = [
        i
        for i, l in enumerate(o["lines"])
        if re.search(r"\b" + re.escape(l["color"]) + r"\b", text, re.IGNORECASE)
    ]
    if len(found) == 1:
        return o["id"], found[0], "PO + colour"
    return o["id"], None, "Choose line"


def screen_changes(text, fields, warnings):
    """Treat conflicting figures and requests as review items, even after AI extraction."""
    checks = (
        ("qty", r"\b([\d,]+)\s*(?:pcs|pieces|units)\b", "quantities"),
        ("price", r"(?:USD|EUR|BDT|\$)\s*(\d+(?:\.\d+)?)\b", "prices"),
        ("currency", r"\b(USD|EUR|BDT)\b", "currencies"),
        ("gsm", r"\b(\d{2,4})\s*gsm\b", "fabric weights"),
        ("delivery", r"\b(\d{4}-\d\d-\d\d)\b", "dates"),
    )
    for key, pattern, name in checks:
        found = {
            v.replace(",", "").upper() for v in re.findall(pattern, text, re.IGNORECASE)
        }
        if len(found) > 1:
            fields.pop(key, None)
            if key == "delivery":
                fields.pop("before", None)
            if key in ("price", "currency"):
                fields.pop("price", None)
                fields.pop("pack", None)
            warnings.append(
                f"Multiple {name}. Check the original and enter the correct value."
            )
    if re.search(
        r"\b(?:please confirm|can you confirm|could you confirm|awaiting confirmation|not yet confirmed|pending approval)\b",
        text,
        re.IGNORECASE,
    ):
        warnings.append(
            "This may be a request. Check for explicit confirmation before updating an order."
        )
    if re.search(
        r"(?:exclud(?:es?|ing)|without|excluding the cost of)\s+(?:the\s+)?pack(?:ing|aging)|pack(?:ing|aging)(?: costs?)?\s+(?:excluded|extra|not included)",
        text,
        re.IGNORECASE,
    ):
        fields.pop("pack", None)
        warnings.append(
            "Packaging excluded. Verify the extra cost before calculating the total."
        )
    if "condition" in fields:
        warnings.append(
            "Conditional commitment. Keep the target separate from confirmed delivery."
        )


def source_match(text, sender, orders, masters):
    oid, line, reason = match(text, orders)
    verified = [
        p for p in masters if p["contact"] and p["contact"].casefold() == sender
    ]
    if oid:
        order = next(o for o in orders if o["id"] == oid)
        # The order's original contact and the retained partner's contact are both relevant evidence.
        canonical = store.canonical_partners(masters)
        def names(kind, name):
            return {name, canonical.get((kind, name), {}).get("name", name)}

        buyer_names = names("Buyer", order["buyer"])
        factory_names = [
            names("Factory", item.get("factory", order["factory"])) for item in order["lines"]
        ]
        matched_factories = {p["name"] for p in verified if p["kind"] == "Factory"}
        allowed = {"Buyer": buyer_names, "Factory": set().union(*factory_names)}
        verified = [p for p in verified if p["name"] in allowed[p["kind"]]]
        if any("allocation" in item for item in order["lines"]):
            if any(p["kind"] == "Factory" for p in verified):
                candidates = [i for i, values in enumerate(factory_names) if values & matched_factories]
                if line not in candidates:
                    colours = [
                        i for i in candidates
                        if re.search(r"\b" + re.escape(order["lines"][i]["color"]) + r"\b", text, re.IGNORECASE)
                    ]
                    if colours:
                        candidates = colours
                    line = candidates[0] if len(candidates) == 1 else None
                    reason = "PO + factory" if line is not None else "Choose line"
            elif any(p["kind"] == "Buyer" for p in verified):
                candidates = {
                    item.get("allocation", {}).get("source_line", i)
                    for i, item in enumerate(order["lines"])
                    if re.search(r"\b" + re.escape(item["color"]) + r"\b", text, re.IGNORECASE)
                }
                if not candidates:
                    candidates = {
                        item.get("allocation", {}).get("source_line", i)
                        for i, item in enumerate(order["lines"])
                    }
                if len(candidates) == 1:
                    line = next(iter(candidates))
                    reason = "PO + buyer"
    kinds = {p["kind"] for p in verified}
    kind = (
        {"Buyer": "Buyer", "Factory": "Supplier"}.get(next(iter(kinds)))
        if len(kinds) == 1
        else None
    )
    return {"match": reason, "matched": oid, "line": line, "kind": kind}


def match_orders(c):
    return [
        dict(r.body, id=r.id, code=f"GC-{r.id:03d}")
        for r in c.execute(select(store.orders))
    ]


contact_mismatch = "Contact does not match this order. Confirm the source type."
unverified_sender = "Unverified sender. Confirm the source type."


def ingest(raw, account, source_id, demo=False, gmail_thread=None):
    info, text, header, pending = parse(raw)

    def ids(name):
        return re.findall(
            r"<[A-Za-z0-9_.+=/-]{1,150}@[A-Za-z0-9.-]{1,150}>",
            str(header.get(name, "")),
        )

    mid = str(header.get("Message-ID", ""))

    def identity(value):
        return vault.fingerprint(account.casefold() + "|" + value)

    uid = identity(mid or source_id)
    refs = list(dict.fromkeys(ids("References") + ids("In-Reply-To")))
    thread = (
        identity("gmail:" + gmail_thread)
        if gmail_thread
        else identity(refs[0])
        if refs
        else uid
    )
    with store.workspace_engine().connect() as c:
        if c.scalar(select(messages.c.id).where(messages.c.uid == uid)):
            return False
        if refs:
            parent = c.execute(
                select(messages.c.info)
                .where(messages.c.uid.in_([identity(x) for x in refs[-20:]]))
                .order_by(messages.c.id.desc())
            ).first()
            if parent and parent.info.get("thread"):
                thread = parent.info["thread"]
        info["thread"] = thread
        if refs:
            info["replyKeys"] = [vault.fingerprint(x) for x in refs[-20:]]
        orders = match_orders(c)
        masters = store.partner_rows(c)
        match_info = source_match(text, info["sender"], orders, masters)
        if (
            match_info["match"] == "Unmatched"
            and (refs or gmail_thread)
            and not re.search(r"\bPO[-:#]", text, re.I)
        ):
            prior = (
                c.execute(
                    select(messages.c.info).where(
                        messages.c.info["thread"].as_string() == thread,
                        messages.c.info["sender"].as_string() == info["sender"],
                        messages.c.status != "Dismissed",
                    )
                )
                .scalars()
                .all()
            )
            hits = {p["matched"] for p in prior if p.get("matched")}
            if len(hits) == 1:
                order = next((o for o in orders if o["id"] in hits), None)
                if order:
                    info["threadRef"] = order["ref"]
                    match_info = source_match(
                        order["ref"] + "\n" + text, info["sender"], orders, masters
                    )
    if not match_info["kind"]:
        info["warnings"].append(
            contact_mismatch if match_info["matched"] else unverified_sender
        )
    analysis = extract(text, "rules" if demo else "mail")
    fields = analysis["fields"]
    screen_changes(text, fields, info["warnings"])
    info.update(
        **match_info,
        mode=analysis["mode"],
        count=len(fields),
        demo=demo,
        received=now(),
    )
    payload = {
        "text": text,
        "fields": fields,
        "messageId": next(iter(ids("Message-ID")), ""),
        "references": refs[-12:],
    }
    try:
        with store.workspace_engine().begin() as c:
            inserted = c.execute(
                messages.insert().values(
                    uid=uid,
                    status="Pending",
                    info=info,
                    payload=payload if demo else vault.seal(payload),
                )
            )
            for part, data in pending.items():
                c.execute(
                    scans.insert().values(
                        mail=inserted.inserted_primary_key[0],
                        part=part,
                        sealed=vault.seal(base64.b64encode(data).decode()),
                    )
                )
    except IntegrityError:
        return False
    return True


def summary(row):
    return dict(
        row.info,
        id=row.id,
        status=row.status,
        linked=row.order_id,
        by=row.actor,
        acted=row.acted,
    )


def get_item(c, mid, refresh=False):
    row = c.execute(select(messages).where(messages.c.id == mid)).first()
    if not row:
        raise LookupError("No such message")
    item = unpack(row)
    if refresh and row.status == "Pending":
        item.update(
            source_match(
                item.get("threadRef", "") + "\n" + item["text"],
                item["sender"],
                match_orders(c),
                store.partner_rows(c),
            )
        )
        item["warnings"] = [
            w
            for w in item["warnings"]
            if w
            not in (
                unverified_sender,
                contact_mismatch,
                "Contact does not match this order.",
                "Sender could not be verified for this order. Confirm the source type.",
            )
        ]
        if not item["kind"]:
            item["warnings"].append(
                contact_mismatch if item["matched"] else unverified_sender
            )
    return item


def read_scan(mid, part):
    with store.workspace_engine().connect() as c:
        row = c.execute(select(messages).where(messages.c.id == mid)).first()
        source = c.scalar(
            select(scans.c.sealed).where(scans.c.mail == mid, scans.c.part == part)
        )
    require(row and row.status == "Pending" and source, "Refresh this pending message")
    info = row.info
    meta = next((x for x in info["attachments"] if x["part"] == part), None)
    require(
        meta and meta["status"] == "OCR pending", "This attachment was already read"
    )
    payload = unpack(row)
    payload = {k: payload[k] for k in ("text", "fields", "messageId", "references")}
    result = extract_upload(base64.b64decode(vault.unlock(source)))
    start = payload["text"].count("\f") + 2
    text = payload["text"] + "\f" + result["text"]
    require(len(text) <= 58000, "Message too long. Review this attachment separately.")
    fields = payload["fields"]
    for k, field in result["fields"].items():
        if k in fields and fields[k]["value"] != field["value"]:
            fields.pop(k)
            info["warnings"].append(f"Conflicting {k} in scan. Verify manually.")
        else:
            fields[k] = dict(field, page=field["page"] + start - 1)
    screen_changes(text, fields, info["warnings"])
    payload["text"] = text
    meta.update(status="OCR read", page=start)
    info.update(
        count=len(fields),
        mode=result["mode"],
        warnings=list(dict.fromkeys(info["warnings"])),
    )
    with store.workspace_engine().begin() as c:
        info.update(
            source_match(
                info.get("threadRef", "") + "\n" + text,
                info["sender"],
                match_orders(c),
                store.partner_rows(c),
            )
        )
        changed = c.execute(
            messages.update()
            .where(
                messages.c.id == mid,
                messages.c.status == "Pending",
                messages.c.acted == row.acted,
            )
            .values(
                info=info,
                payload=payload if info["demo"] else vault.seal(payload),
                acted=now(),
            )
        )
        if changed.rowcount != 1:
            raise RuntimeError("Message changed. Refresh before reading this scan.")
        c.execute(scans.delete().where(scans.c.mail == mid, scans.c.part == part))


def unpack(row):
    return summary(row) | (
        row.payload if row.info["demo"] else vault.unlock(row.payload)
    )


def thread_items(c, item):
    if not item.get("thread"):
        return [item]
    rows = c.execute(
        select(messages)
        .where(
            messages.c.info["thread"].as_string() == item["thread"],
            messages.c.status != "Dismissed",
        )
        .order_by(messages.c.info["sent"].as_string().desc(), messages.c.id.desc())
        .limit(31)
    ).all()
    return [unpack(r) for r in reversed(rows)]


def review_mail(c, orders):
    """Derive open reviews from the inbox, never mutate the approved order."""
    if not orders:
        return
    masters = store.partner_rows(c)
    by_id = {o["id"]: o for o in orders}
    active = {}
    all_orders = None
    for row in c.execute(
        select(messages)
        .where(messages.c.status == "Pending")
        .order_by(
            func.coalesce(
                messages.c.info["sent"].as_string(),
                messages.c.info["received"].as_string(),
            ),
            messages.c.id,
        )
    ):
        if all_orders is None:
            all_orders = match_orders(c)
        m = unpack(row)
        m.update(
            source_match(
                m.get("threadRef", "") + "\n" + m["text"],
                m["sender"],
                all_orders,
                masters,
            )
        )
        if m["matched"] in by_id and m["line"] is not None:
            active.setdefault((m["matched"], m["line"]), []).append(m)
    if not active:
        return
    linked = dict(
        c.execute(
            select(messages.c.id, messages.c.info["sent"].as_string()).where(
                messages.c.status == "Linked",
                messages.c.order_id.in_({oid for oid, _ in active}),
            )
        ).all()
    )
    for (oid, idx), items in active.items():
        order = by_id[oid]
        line = order["lines"][idx]
        linked_at = {}
        for doc in line["docs"]:
            origin = re.match(r"Mailbox #(\d+) · ", doc["text"])
            if origin:
                mid = int(origin[1])
                if linked.get(mid):
                    linked_at[doc["id"]] = (linked[mid], mid)
        values = {"Buyer": {}, "Supplier": {}}
        before = line["buyer"].get("before", False)
        notes = []
        for m in items:
            kind = m["kind"]
            if not kind:
                notes.append("Check sender")
                continue
            if any(
                a["status"] != "Read" and a["status"] != "OCR read"
                for a in m.get("attachments", [])
            ):
                notes.append("Check attachments")
            if m["warnings"]:
                notes.extend(m["warnings"])
            for k, field in m["fields"].items():
                if k in LABEL:
                    evidence = line["links"][kind].get(k)
                    if evidence in linked_at and linked_at[evidence] > (
                        m.get("sent", m["received"]),
                        m["id"],
                    ):
                        notes.append(f"Newer {kind.lower()} evidence on file")
                        continue
                    values[kind][k] = (field["value"], m["id"])
                    if k == "delivery" and kind == "Buyer":
                        before = m["fields"].get("before", {}).get("value", False)
        comparisons = []
        for k, label in LABEL.items():
            if not any(k in values[side] for side in values):
                continue
            buyer, b = values["Buyer"].get(k, (line["buyer"].get(k), None))
            supplier, s = values["Supplier"].get(k, (line["supplier"].get(k), None))
            approved = line["confirmed"].get(k)
            if "allocation" in line and b and k in ("qty", "sizes"):
                if buyer != line["poBuyer"].get(k):
                    notes.append("Buyer PO changed. Review the factory split.")
                supplier, s, approved = None, None, line["poBuyer"].get(k)
            mismatch = buyer is not None and supplier is not None and buyer != supplier
            if k == "delivery" and before and supplier and buyer:
                mismatch = supplier >= buyer
            gap = abs(buyer - supplier) if k == "qty" and mismatch else None
            if gap:
                notes.insert(
                    0, f"{gap:,} pcs gap ({buyer:,} buyer / {supplier:,} supplier)"
                )
            elif mismatch:
                notes.append(label + " differs")
            elif approved is not None and any(
                v is not None and v != approved for v in (buyer, supplier)
            ):
                notes.append(label + " differs from approval")
            comparisons.append(
                dict(
                    key=k,
                    label=label,
                    before=k == "delivery" and before,
                    buyer=buyer,
                    buyerMail=b,
                    supplier=supplier,
                    supplierMail=s,
                    approved=approved,
                    mismatch=mismatch,
                )
            )
        due = (
            datetime.fromisoformat(min(m["received"] for m in items))
            .astimezone(DHAKA)
            .date()
            .isoformat()
        )
        last = items[-1]["id"]
        title = f"Mail review #{last}"
        detail = " · ".join(dict.fromkeys(notes))[:400] or "Verify incoming evidence"
        line["mailReview"] = dict(
            key="mail-" + str(last),
            mail=last,
            ids=[m["id"] for m in items],
            title=title,
            detail=detail,
            category="Mail",
            owner=order["owner"],
            due=due,
            since=due,
            overdue=due < today(),
            next=detail,
            comparisons=comparisons,
        )


def claim(c, mid, actor, oid=None, status="Linked"):
    item = get_item(c, mid)
    if item["status"] != "Pending":
        raise RuntimeError("This message has already been reviewed")
    if (
        c.execute(
            messages.update()
            .where(messages.c.id == mid, messages.c.status == "Pending")
            .values(status=status, actor=actor, acted=now(), order_id=oid)
        ).rowcount
        != 1
    ):
        raise RuntimeError("Someone already reviewed this message")
    return f"Mailbox #{mid} · {item['sender']} · {item['date']}\n{item['text']}"


def demo_batch():
    samples = [
        (
            "buyer2",
            "PO-7802 · Fabric specification",
            "Please check GSM. Fabric is 201 GSM. Colour: Sage",
        ),
        (
            "supplier0",
            "New workwear order",
            "Can you confirm 1,850 pieces at USD 4.65? Delivery before "
            + today(28)
            + ".",
        ),
        (
            "factory1",
            "PO-7801 · Revised quantity confirmed",
            "We confirm 1,200 pieces. All other terms unchanged.",
        ),
    ]
    added = 0
    for n, (who, subject, text) in enumerate(samples):
        m = EmailMessage()
        m["From"] = who + "@example.test"
        m["Subject"] = subject
        m["Date"] = format_datetime(datetime.now(UTC))
        m["Message-ID"] = f"<demo-{n}@example.test>"
        m.set_content(text)
        added += ingest(m.as_bytes(), "fixture", str(n), True)
    return added


def open_imap(account):
    host = HOSTS[account["provider"]]
    im = imaplib.IMAP4_SSL(
        host, 993, ssl_context=ssl.create_default_context(), timeout=14
    )
    try:
        im.login(account["email"], vault.unlock(account["auth"]))
        status, _ = im.select('"' + account["folder"] + '"', readonly=True)
        if status != "OK":
            raise ValueError("Folder not found")
        return im
    except Exception:
        im.shutdown()
        raise


def imap_batch(a):
    with open_imap(a) as im:
        validity = im.response("UIDVALIDITY")[1][0]
        if not validity:
            raise ValueError("No UID validity")
        uid = str(int(validity))
        if a.get("validity") != uid:
            a.update(cursor=0, validity=uid)
        cursor = a.get("cursor", 0)
        status, found = im.uid("search", None, "UID", f"{cursor + 1}:*")
        if status != "OK":
            raise ValueError("Cannot list messages")
        ids = sorted(int(v) for v in found[0].split() if int(v) > cursor)
        for n in ids[:BATCH] if cursor else ids[-BATCH:]:
            status, parts = im.uid("fetch", str(n), f"(BODY.PEEK[]<0.{LIMIT + 1}>)")
            if status != "OK":
                raise ValueError("Cannot read message")
            raw = next((v[1] for v in parts if isinstance(v, tuple)), b"")
            yield f"{a['folder']}:{uid}:{n}", raw
            a["cursor"] = n


def google_ready():
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def oauth_url(state, callback):
    require(
        google_ready(), "Set the Google web client in server configuration or use IMAP."
    )
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
        {
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "redirect_uri": callback,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )


def token(**values):
    r = httpx.post(
        TOKEN_URL,
        data=dict(
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            **values,
        ),
        timeout=15,
        trust_env=False,
    )
    r.raise_for_status()
    return r.json()


def google_get(access, path, **q):
    with httpx.stream(
        "GET",
        GOOGLE_API + path,
        params=q,
        headers={"Authorization": "Bearer " + access},
        timeout=15,
        trust_env=False,
    ) as r:
        r.raise_for_status()
        data = bytearray()
        for chunk in r.iter_bytes():
            data.extend(chunk)
            if len(data) > 6_500_000:
                return {}
        return json.loads(data)


def gmail_batch(a):
    data = token(grant_type="refresh_token", refresh_token=vault.unlock(a["auth"]))
    access = data["access_token"]
    page = google_get(
        access,
        "/messages",
        labelIds=a["label"],
        maxResults=BATCH,
        **({"pageToken": a["page"]} if a.get("page") else {}),
    )
    for msg in reversed(page.get("messages", [])):
        key = msg["id"]
        if key in a.get("seen", []):
            continue
        body = google_get(access, "/messages/" + quote(key, safe=""), format="raw")
        yield (
            key,
            base64.urlsafe_b64decode(body.get("raw", "") + "==="),
            body.get("threadId") or msg.get("threadId"),
        )
        a["seen"] = (a.get("seen", []) + [key])[-500:]
    a["page"] = (
        page.get("nextPageToken")
        if a.get("first") is False
        and not any(m["id"] in a.get("anchor", []) for m in page.get("messages", []))
        else None
    )
    if not a.get("first_page"):
        a["first_page"] = [m["id"] for m in page.get("messages", [])]
    if not a["page"]:
        a["anchor"] = a.pop("first_page", [])
    a["first"] = False


def google_connect(code, callback, folder):
    with vault.exclusive_job("mailbox"):
        require(not vault.read("account"), "Disconnect the existing account first")
        try:
            t = token(grant_type="authorization_code", code=code, redirect_uri=callback)
            access = t["access_token"]
            email = google_get(access, "/profile")["emailAddress"]
            label = next(
                v["id"]
                for v in google_get(access, "/labels")["labels"]
                if v["name"].casefold() == folder.casefold() or v["id"] == folder
            )
            a = {
                "email": email,
                "provider": "Google",
                "folder": folder,
                "label": label,
                "auth": vault.seal(t["refresh_token"]),
            }
        except (
            httpx.HTTPError,
            KeyError,
            TypeError,
            StopIteration,
            ValueError,
            RuntimeError,
            AttributeError,
        ):
            raise ValueError(
                "Check the Google consent, web client and existing Gmail label."
            ) from None
        vault.save("account", a)


def connect(conn):
    with vault.exclusive_job("mailbox"):
        require(not vault.read("account"), "Disconnect the existing account first")
        require(conn.provider in HOSTS, "IMAP provider not configured")
        pw = conn.password.get_secret_value()
        if conn.provider == "Gmail":
            pw = pw.replace(" ", "")
        require(bool(pw), "Provide a mailbox app password")
        a = {
            "provider": conn.provider,
            "email": conn.email,
            "folder": conn.folder,
            "auth": vault.seal(pw),
            "allow_send": conn.provider == "Gmail" and conn.allow_send,
        }
        try:
            with open_imap(a):
                pass
        except (imaplib.IMAP4.error, OSError, ValueError, RuntimeError):
            raise ValueError(
                "Connection failed. Check the account, app password, IMAP access and folder name."
            ) from None
        vault.save("account", a)


def public_account():
    a = vault.read("account") or {}
    return {
        k: a[k]
        for k in (
            "provider",
            "folder",
            "email",
            "paused",
            "allow_send",
            "last",
            "error",
            "added",
            "skipped",
            "duplicates",
            "next",
        )
        if k in a
    }


def sync(manual=False):
    if not manual:
        account = vault.read("account")
        if not account or account.get("paused") or account.get("next", 0) > time.time():
            return None
    with vault.exclusive_job("mailbox", required=manual) as claimed:
        if not claimed:
            return None
        a = vault.read("account")
        if not a or a.get("paused") or (not manual and a.get("next", 0) > time.time()):
            return
        a.update(added=0, skipped=0, duplicates=0, error="")
        try:
            batch = gmail_batch if a["provider"] == "Google" else imap_batch
            deadline = time.monotonic() + 100
            for key, raw, *thread in batch(a):
                if time.monotonic() >= deadline:
                    break
                if not raw or len(raw) > LIMIT:
                    a["skipped"] += 1
                    continue
                try:
                    added = ingest(
                        raw, a["email"], key, gmail_thread=thread[0] if thread else None
                    )
                    a["added" if added else "duplicates"] += 1
                except (
                    ValueError,
                    TypeError,
                    UnicodeError,
                    RecursionError,
                    IndexError,
                ):
                    a["skipped"] += 1
        except Exception:  # noqa: BLE001 - sanitize upstream failures at the account boundary
            a["error"] = (
                "Sync interrupted. Check the folder, credentials and network. Retry or reconnect."
            )
        a.update(last=now(), next=int(time.time()) + (900 if a["error"] else 300))
        vault.save("account", a)
        return public_account()


def poll(stop):
    while not stop.wait(10):
        try:
            sync()
        except Exception:  # noqa: BLE001 - keep the scheduler alive on storage failures
            import logging

            logging.getLogger("uvicorn.error").warning(
                "Mailbox sync paused. Check workspace storage."
            )
            stop.wait(60)

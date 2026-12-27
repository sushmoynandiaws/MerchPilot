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
from sqlalchemy import JSON, Column, Integer, String, Table, select
from sqlalchemy.exc import IntegrityError

import store
import vault
from domain import DHAKA, Model, now, require, today
from extract import extract, pdf_text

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
    except (ValueError, TypeError, OverflowError):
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
    files = []
    sections = [subject + "\n" + value]
    for part in m.walk():
        name = part.get_filename()
        if (
            not name
            and part.get_content_disposition() != "attachment"
            and part.get_content_type() != "application/pdf"
        ):
            continue
        files.append(str(name or "attachment")[:100])
        if len(files) > 5:
            warnings.append("Additional attachments omitted. Check the original email.")
            break
        if part.get_content_type() == "application/pdf" or str(name).lower().endswith(
            ".pdf"
        ):
            try:
                sections.append(pdf_text(part.get_payload(decode=True) or b""))
            except ValueError:
                warnings.append("Unreadable PDF. Verify manually.")
        else:
            warnings.append("Attachment skipped. Only text PDFs are parsed.")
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
            "warnings": warnings,
        },
        text[:58000] or "(empty)",
        str(m.get("Message-ID", "")),
    )


def match(text, orders):
    hits = []
    for o in orders:
        if any(
            re.search(r"(?<![\w-])" + re.escape(v) + r"(?![\w-])", text, re.IGNORECASE)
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
        names = {}
        for kind in ("Buyer", "Factory"):
            original = order[kind.lower()]
            names[kind] = {
                original,
                canonical.get((kind, original), {}).get("name", original),
            }
        verified = [p for p in verified if p["name"] in names[p["kind"]]]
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


def ingest(raw, account, source_id, demo=False):
    info, text, mid = parse(raw)
    uid = vault.fingerprint(account.casefold() + "|" + (mid or source_id))
    with store.engine.connect() as c:
        if c.scalar(select(messages.c.id).where(messages.c.uid == uid)):
            return False
        match_info = source_match(
            text, info["sender"], match_orders(c), store.partner_rows(c)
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
    payload = {"text": text, "fields": fields}
    try:
        with store.engine.begin() as c:
            c.execute(
                messages.insert().values(
                    uid=uid,
                    status="Pending",
                    info=info,
                    payload=payload if demo else vault.seal(payload),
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
    item = summary(row) | (
        row.payload if row.info["demo"] else vault.unlock(row.payload)
    )
    if refresh and row.status == "Pending":
        item.update(
            source_match(
                item["text"], item["sender"], match_orders(c), store.partner_rows(c)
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
        yield key, base64.urlsafe_b64decode(body.get("raw", "") + "===")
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
            for key, raw in batch(a):
                if time.monotonic() >= deadline:
                    break
                if not raw or len(raw) > LIMIT:
                    a["skipped"] += 1
                    continue
                try:
                    added = ingest(raw, a["email"], key)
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

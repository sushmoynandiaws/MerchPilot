import os
from copy import deepcopy

from sqlalchemy import (
    JSON,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    func,
    insert,
    select,
    update,
)

from domain import (
    ROLES,
    STAGES,
    Action,
    NewOrder,
    apply,
    new_order,
    now,
    require,
    snapshot,
    today,
    view,
)


def database_engine(url):
    if url.startswith(("postgresql://", "postgres://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if url.startswith("postgresql+psycopg://"):
        import certifi
        from sqlalchemy.engine import make_url

        parsed = make_url(url)
        options = {"prepare_threshold": None, "connect_timeout": 15}
        if (parsed.host or "").endswith(".neon.tech"):
            options.update(
                sslmode="verify-full",
                sslrootcert=os.path.relpath(certifi.where())
                if os.name == "nt"
                else certifi.where(),
            )
        return create_engine(
            parsed,
            pool_pre_ping=True,
            pool_size=4,
            max_overflow=4,
            connect_args=options,
        )
    return create_engine(url)


engine = database_engine(os.getenv("DATABASE_URL", "sqlite:///merchtrack.db"))
meta = MetaData()
partners = Table(
    "partners",
    meta,
    Column("id", Integer, primary_key=True),
    Column("kind", String),
    Column("name", String),
    Column("contact", String),
    UniqueConstraint("kind", "name"),
)
partner_profiles = Table(
    "partner_profiles",
    meta,
    Column("partner", Integer, primary_key=True),
    Column("kind", String, nullable=False),
    Column("name_key", String, nullable=False),
    Column("code_key", String),
    Column("version", Integer, nullable=False),
    Column("body", JSON, nullable=False),
    UniqueConstraint("kind", "name_key"),
    UniqueConstraint("kind", "code_key"),
)
partner_events = Table(
    "partner_events",
    meta,
    Column("id", Integer, primary_key=True),
    Column("partner", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("body", JSON, nullable=False),
    UniqueConstraint("partner", "version"),
)
orders = Table(
    "orders",
    meta,
    Column("id", Integer, primary_key=True),
    Column("buyer_key", String),
    Column("po_key", String),
    Column("version", Integer),
    Column("body", JSON),
    UniqueConstraint("buyer_key", "po_key"),
)
events = Table(
    "events",
    meta,
    Column("id", Integer, primary_key=True),
    Column("oid", Integer, index=True),
    Column("version", Integer),
    Column("at", String),
    Column("actor", String),
    Column("action", String),
    Column("line", Integer),
    Column("reason", String),
    Column("before", JSON),
    Column("after", JSON),
    UniqueConstraint("oid", "version"),
)


def log(c, oid, version, actor, action, reason, previous, current, line=0, at=None):
    c.execute(
        insert(events).values(
            oid=oid,
            version=version,
            actor=actor,
            action=action,
            line=line,
            reason=reason,
            before=previous,
            after=current,
            at=at or now(),
        )
    )


def partner_rows(c):
    query = (
        select(partners, partner_profiles.c.version, partner_profiles.c.body)
        .outerjoin(partner_profiles, partner_profiles.c.partner == partners.c.id)
        .order_by(partners.c.name)
    )
    return [
        {
            "id": r.id,
            "name": r.name,
            "kind": r.kind,
            "contact": r.contact,
            "version": r.version or 0,
            "status": "Active",
            "display_name": "",
            "country": "",
            "code": "",
            **(r.body or {}),
        }
        for r in c.execute(query)
    ]


def canonical_partners(masters):
    by_id = {p["id"]: p for p in masters}
    result = {}
    for partner in masters:
        current = partner
        while current.get("merged_into"):
            current = by_id[current["merged_into"]]
        result[(partner["kind"], partner["name"])] = current
    return result


def show_canonical_partners(orders, masters, user):
    canonical = canonical_partners(masters)
    for order in orders:
        for kind in ("Buyer", "Factory"):
            key = kind.lower()
            original = order[key]
            target = canonical.get((kind, original))
            if (
                target
                and target["name"] != original
                and (kind == "Factory" or user.can_see(target["name"]))
            ):
                order[key + "_master"] = target["name"]


def merge_partner(c, source_id, data, actor, commit=False):
    require(source_id != data.target, "Choose a different partner to keep.")
    if commit:
        c.execute(
            select(partners.c.id)
            .where(partners.c.id.in_([source_id, data.target]))
            .order_by(partners.c.id)
            .with_for_update()
        ).all()
    masters = partner_rows(c)
    by_id = {p["id"]: p for p in masters}
    source, target = by_id.get(source_id), by_id.get(data.target)
    if not source or not target:
        raise LookupError("Partner not found")
    require(source["kind"] == target["kind"], "Merge partners of the same type.")
    require(
        not source.get("merged_into") and target["status"] == "Active",
        "Choose an unmerged source and an active partner to keep.",
    )
    if (source["version"], target["version"]) != (
        data.source_version,
        data.target_version,
    ):
        raise RuntimeError("Partner changed. Refresh before merging.")
    canonical = canonical_partners(masters)
    source_names = [
        p["name"]
        for p in masters
        if canonical[(p["kind"], p["name"])]["id"] == source_id
    ]
    target_names = [
        p["name"]
        for p in masters
        if canonical[(p["kind"], p["name"])]["id"] == data.target
    ]
    kind = source["kind"].lower()
    if kind == "buyer":
        source_condition = orders.c.buyer_key.in_(
            [name.casefold() for name in source_names]
        )
    else:
        source_condition = orders.c.body["factory"].as_string().in_(source_names)
    count = c.scalar(select(func.count()).select_from(orders).where(source_condition))
    collisions = []
    if kind == "buyer":
        same_ref = orders.alias("retained")
        collisions = list(
            c.scalars(
                select(orders.c.po_key)
                .where(
                    source_condition,
                    select(same_ref.c.id)
                    .where(
                        same_ref.c.buyer_key.in_(
                            [name.casefold() for name in target_names]
                        ),
                        same_ref.c.po_key == orders.c.po_key,
                    )
                    .exists(),
                )
                .distinct()
                .order_by(orders.c.po_key)
                .limit(20)
            )
        )
    result = {
        "source": source["name"],
        "target": target["name"],
        "orders": count,
        "conflicts": collisions,
    }
    if not commit:
        return result
    require(
        not collisions, "Resolve matching PO references before merging these buyers."
    )
    version = source["version"] + 1
    profile = {k: source[k] for k in ("display_name", "country", "code")}
    profile.update(status="Merged", merged_into=data.target)
    values = {
        "version": version,
        "body": profile,
        "code_key": source["code"].casefold() or None,
    }
    if source["version"]:
        updated = c.execute(
            partner_profiles.update()
            .where(
                partner_profiles.c.partner == source_id,
                partner_profiles.c.version == source["version"],
            )
            .values(**values)
        )
        if updated.rowcount != 1:
            raise RuntimeError("Partner changed. Refresh before merging.")
    else:
        c.execute(
            partner_profiles.insert().values(
                partner=source_id,
                kind=source["kind"],
                name_key=" ".join(source["name"].split()).casefold(),
                **values,
            )
        )
    c.execute(
        partner_events.insert().values(
            partner=source_id,
            version=version,
            body={
                "before": source,
                "after": source | profile | {"version": version},
                "reason": data.reason,
                "by": actor,
                "at": now(),
                "orders": count,
            },
        )
    )
    return result


def require_partner(c, kind, name, active=True):
    row = c.execute(
        select(partners.c.id)
        .where(partners.c.kind == kind, partners.c.name == name)
        .with_for_update()
    ).first()
    if not row:
        raise ValueError("Select an existing " + kind)
    profile = c.scalar(
        select(partner_profiles.c.body).where(partner_profiles.c.partner == row.id)
    )
    if active and profile and profile["status"] != "Active":
        raise ValueError(kind + " is archived. Choose an active partner.")
    return row.id


def save_partner(c, data, actor, pid=None):
    if pid is None:
        name_key = " ".join(data.name.split()).casefold()
        require(
            not any(
                r["kind"] == data.kind
                and " ".join(r["name"].split()).casefold() == name_key
                for r in partner_rows(c)
            ),
            "Partner already exists with this name",
        )
        pid = c.execute(
            partners.insert().values(**data.model_dump())
        ).inserted_primary_key[0]
        profile = {"display_name": "", "country": "", "code": "", "status": "Active"}
        previous = {}
        version = 1
        name, kind, contact, reason = (
            data.name,
            data.kind,
            data.contact,
            "Partner created",
        )
    else:
        row = c.execute(
            select(partners).where(partners.c.id == pid).with_for_update()
        ).first()
        if not row:
            raise LookupError("Partner not found")
        previous = next(r for r in partner_rows(c) if r["id"] == pid)
        require(
            not previous.get("merged_into"), "A merged partner is retained as an alias."
        )
        if previous["version"] != data.version:
            raise RuntimeError("Partner changed. Refresh before saving.")
        name, kind, contact, reason = row.name, row.kind, data.contact, data.reason
        name_key = " ".join(name.split()).casefold()
        profile = data.model_dump(include={"display_name", "country", "code", "status"})
        if profile["code"]:
            require(
                not any(
                    r["id"] != pid
                    and r["kind"] == kind
                    and r["code"].casefold() == profile["code"].casefold()
                    for r in partner_rows(c)
                ),
                "Partner code is already assigned",
            )
        version = data.version + 1
        c.execute(partners.update().where(partners.c.id == pid).values(contact=contact))
    values = {
        "version": version,
        "body": profile,
        "code_key": profile["code"].casefold() or None,
    }
    if version == 1:
        c.execute(
            partner_profiles.insert().values(
                partner=pid, kind=kind, name_key=name_key, **values
            )
        )
    elif (
        c.execute(
            partner_profiles.update()
            .where(
                partner_profiles.c.partner == pid,
                partner_profiles.c.version == version - 1,
            )
            .values(**values)
        ).rowcount
        != 1
    ):
        raise RuntimeError("Partner changed. Refresh before saving.")
    current = {
        "id": pid,
        "name": name,
        "kind": kind,
        "contact": contact,
        "version": version,
        **profile,
    }
    c.execute(
        partner_events.insert().values(
            partner=pid,
            version=version,
            body={
                "before": previous,
                "after": current,
                "reason": reason,
                "by": actor,
                "at": now(),
            },
        )
    )
    return current


def create(c, data, actor, masters=None):
    o = new_order(data, actor)
    pairs = [("Buyer", data.buyer), ("Factory", data.factory)]
    if masters is None:
        c.execute(
            select(partners.c.id)
            .where(
                (partners.c.kind == "Buyer") & (partners.c.name == data.buyer)
                | (partners.c.kind == "Factory") & (partners.c.name == data.factory)
            )
            .order_by(partners.c.id)
            .with_for_update()
        ).all()
        masters = partner_rows(c)
    registered = {(p["kind"], p["name"]): p for p in masters}
    for kind, name in pairs:
        master = registered.get((kind, name))
        require(master, "Select an existing " + kind)
        require(
            master["status"] == "Active",
            kind + " is archived or merged. Choose an active partner.",
        )
    if any(p.get("merged_into") and p["kind"] == "Buyer" for p in masters):
        canonical = canonical_partners(masters)
        aliases = [
            p["name"].casefold()
            for p in masters
            if p["kind"] == "Buyer"
            and p["name"] != data.buyer
            and canonical[("Buyer", p["name"])]["name"] == data.buyer
        ]
        require(
            not aliases
            or not c.scalar(
                select(orders.c.id)
                .where(
                    orders.c.buyer_key.in_(aliases),
                    orders.c.po_key == data.ref.casefold(),
                )
                .limit(1)
            ),
            "This PO already exists under a merged buyer alias.",
        )
    oid = c.execute(
        orders.insert().values(
            body=o,
            version=1,
            buyer_key=data.buyer.casefold(),
            po_key=data.ref.casefold(),
        )
    ).inserted_primary_key[0]
    log(c, oid, 1, actor, "create", "Original PO saved", {}, {"ref": data.ref})
    return oid


def read(c, oid):
    row = c.execute(select(orders).where(orders.c.id == oid)).first()
    if not row:
        raise LookupError("Order not found")
    return row


def record(row):
    return view(
        dict(
            deepcopy(row.body), id=row.id, version=row.version, code=f"GC-{row.id:03d}"
        )
    )


def history(c, oid):
    return [
        dict(r)
        for r in c.execute(
            select(events).where(events.c.oid == oid).order_by(events.c.version.desc())
        ).mappings()
    ]


def change(c, oid, a, role):
    if role == "manager" or (
        role != "reviewer"
        and (
            a.action in ["approve", "reject", "clarify"]
            or (
                a.action == "sample"
                and a.stage in ["Approved", "Changes needed", "Fabric approved"]
            )
        )
    ):
        raise PermissionError("Merchandiser review required")
    dispatch = a.action == "production" and a.stage == "Shipped"
    if dispatch:
        import ledger

        _, closed = ledger.lock(c)
        day = str(a.date) if a.date else today()
        ledger.check_day(day, closed)
    row = read(c, oid)
    if a.version != row.version:
        raise RuntimeError("Order changed. Refresh before editing.")
    o = row.body
    if a.line >= len(o["lines"]):
        raise ValueError("Unknown line")
    l = o["lines"][a.line]

    def state():
        if a.action == "approve":
            return l["confirmed"].copy()
        if a.action == "sample":
            return {"sample": l["sample"], "date": l.get("sampleDate")}
        if a.action == "production":
            return l["counts"].copy()
        if a.action in ["archive", "reject", "document"]:
            return {
                "buyer": snapshot(l)["buyer"],
                "supplier": snapshot(l)["supplier"],
                "documents": len(l["docs"]),
                "source": a.doc or len(l["docs"]),
            }
        return deepcopy(
            {
                "tasks": l["tasks"],
                "assignments": l["follow"],
                "clarification": l.get("question"),
            }
        )

    old = state()
    actor = getattr(role, "actor", ROLES[role])
    apply(o, a, actor)
    result = c.execute(
        update(orders)
        .where(orders.c.id == oid, orders.c.version == a.version)
        .values(version=a.version + 1, body=o)
    )
    if result.rowcount != 1:
        raise RuntimeError("Stale edit. Refresh and retry.")
    if dispatch:
        ledger.dispatch_cost(
            c,
            oid,
            a.line,
            a.version + 1,
            day,
            old["Shipped"],
            l["counts"]["Shipped"],
            l["confirmed"].get("qty"),
            actor,
        )
    current = state()
    if a.action == "approve":
        changed = [k for k in current if current[k] != old.get(k)]
        current["_sources"] = {
            k: {
                side: docs[k]
                for side, docs in snapshot(l)["links"].items()
                if k in docs
            }
            for k in changed
        }
    log(
        c,
        oid,
        a.version + 1,
        actor,
        a.action,
        a.reason
        or (
            a.kind + " source recorded"
            if a.action == "document"
            else a.stage or "Document archived"
        ),
        old,
        current,
        a.line,
    )


def seed(c):
    buyers = [
        "Northline",
        "Atelier Rue",
        "Field & Form",
        "Crest Apparel",
        "Oak & Finch",
        "Harbor Co.",
    ]
    factories = ["Delta Knits", "Meghna Apparel", "Summit Textiles", "Riverloom"]
    for k, names in [("Buyer", buyers), ("Factory", factories)]:
        for i, name in enumerate(names):
            c.execute(
                partners.insert().values(
                    kind=k, name=name, contact=f"{k.lower()}{i + 1}@example.test"
                )
            )
    styles = [
        "Classic Polo",
        "Crew Neck Tee",
        "Utility Jacket",
        "Oxford Shirt",
        "Fleece Hoodie",
        "Work Trousers",
        "Ribbed Tee",
        "Zip Hoodie",
        "Field Jacket",
        "Cotton Polo",
        "Cargo Pants",
        "Overshirt",
    ]
    colors = [
        "Navy",
        "Sage",
        "Sand",
        "Sky",
        "Charcoal",
        "Olive",
        "Clay",
        "Lavender",
        "Cobalt",
        "Brick",
        "Ink",
        "Amber",
    ]
    for j, qty in enumerate(
        [1000, 2000, 950, 1600, 3200, 2400, 1800, 3000, 1200, 2800, 1500, 2200]
    ):
        sizes = {"S": qty // 5, "M": qty * 3 // 5, "L": qty // 5}
        if j == 2:
            sizes = {"S": 150, "M": 250, "L": 300, "XL": 200}
        due = today([4, 9, 6, 1, 14, 7, 3, 10, 12, 18, 8, 2][j])
        data = NewOrder(
            ref=f"PO-{7801 + j}",
            owner=list(ROLES.values())[j % 2],
            buyer=buyers[j % 6],
            factory=factories[j % 4],
            date=today(-14),
            lines=[
                {
                    "style": styles[j],
                    "color": colors[j],
                    "qty": qty,
                    "sizes": sizes,
                    "price": str(4 + j) + ".65",
                    "pack": "0.20",
                    "currency": "USD",
                    "delivery": due,
                    "gsm": 210,
                }
            ],
        )
        o = new_order(data, ROLES["assistant"])
        o["created"] = today(-14) + "T03:30:00+00:00"
        l = o["lines"][0]
        l["docs"][0]["at"] = o["created"]

        def source(kind, days, vals, txt, o=o, l=l):
            apply(
                o,
                Action(
                    action="document",
                    version=1,
                    kind=kind,
                    date=today(days),
                    values=vals,
                    text=txt,
                ),
                ROLES["assistant"],
            )
            l["docs"][-1].update(archived=True, at=today(days) + "T04:00:00+00:00")

        source(
            "Supplier",
            -13,
            {"qty": qty, "delivery": due},
            f"We confirm {qty:,} pieces for delivery on {due}.",
        )
        if j not in [2, 8]:
            l["confirmed"] = l["docs"][0]["values"].copy()
            for d in l["docs"]:
                d["used"] = True
        if j == 0:
            source(
                "Buyer",
                -1,
                {"qty": 1200, "sizes": {"S": 240, "M": 720, "L": 240}},
                "Please increase to 1,200 pieces. S 240, M 720, L 240. Keep the original delivery date.",
            )
            l["follow"]["qty"] = {
                "owner": ROLES["assistant"],
                "due": today(),
                "next": "Obtain written confirmation for 1,200 pcs.",
            }
        if j == 2:
            l["follow"]["sizes"] = {
                "owner": ROLES["reviewer"],
                "due": today(-1),
                "next": "Ask buyer to verify the missing 50 pieces.",
            }
        if j == 3:
            source(
                "Supplier",
                0,
                {"delivery": today(5)},
                "Revised dispatch date proposed for " + today(5),
            )
        if j == 6:
            source("Buyer", 0, {"gsm": 215}, "Please use 215 GSM for the next run.")
        l["sample"] = {0: "Received", 2: "Awaiting fabric", 8: "Sent"}.get(
            j, "Approved"
        )
        vals = (
            [0] * 5
            if l["sample"] != "Approved"
            else [qty, int(qty * 0.85), int(qty * 0.76), int(qty * 0.65), 0]
        )
        if j == 1:
            vals = [2000, 800, 400, 200, 0]
        if j in (5, 9):
            vals = [qty] * 5
        if j == 4:
            vals = [3200, 2590, 1830, 1340, 0]
        if j == 7:
            vals = [2600, 1200, 520, 0, 0]
        if j == 10:
            vals = [1100, 0, 0, 0, 0]
        if j == 11:
            vals = [2200, 2200, 2200, 2200, 1500]
        l["counts"] = dict(zip(STAGES, vals))
        oid = c.execute(
            orders.insert().values(
                body=o,
                version=1,
                buyer_key=data.buyer.casefold(),
                po_key=data.ref.casefold(),
            )
        ).inserted_primary_key[0]
        log(
            c,
            oid,
            1,
            ROLES["assistant"],
            "create",
            "Demo PO imported",
            {},
            {"ref": data.ref},
            at=o["created"],
        )
        v = 1
        if l["confirmed"]:
            v += 1
            log(
                c,
                oid,
                v,
                ROLES["reviewer"],
                "approve",
                "Initial terms verified",
                {},
                l["confirmed"],
                at=today(-12) + "T05:00:00+00:00",
            )
        if max(vals):
            prior = dict.fromkeys(STAGES, 0)
            for n, f in enumerate([0.12, 0.34, 0.49, 0.57, 0.81, 0.89, 1]):
                v += 1
                cur = {k: int(val * f) for k, val in l["counts"].items()}
                log(
                    c,
                    oid,
                    v,
                    ROLES["assistant"],
                    "production",
                    "Daily production update",
                    prior,
                    cur,
                    at=today(n - 6) + "T00:15:00+00:00",
                )
                prior = cur
        if len(l["docs"]) > 2 or j in (2, 8):
            v += 1
            log(
                c,
                oid,
                v,
                ROLES["assistant"],
                "document",
                "Source pending review",
                {},
                l["docs"][-1]["values"],
                at=today() + "T00:00:00+00:00",
            )
        c.execute(orders.update().where(orders.c.id == oid).values(version=v))


def init():
    meta.create_all(engine)
    with engine.begin() as c:
        if (
            not c.scalar(select(partners.c.id).limit(1))
            and os.getenv("SEED_DEMO") == "1"
            and engine.dialect.name == "sqlite"
            and os.getenv("ERP_PASSWORDS", "") in ("", "{}")
            and not os.getenv("MERCH_PRODUCTION")
        ):
            seed(c)

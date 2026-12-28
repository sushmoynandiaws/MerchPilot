"""Order aggregate. Evidence is append-only except for explicit review and archive flags."""

import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from datetime import date as Date
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

DHAKA = ZoneInfo("Asia/Dhaka")


def now():
    return datetime.now(UTC).isoformat()


def today(offset=0):
    return (datetime.now(DHAKA).date() + timedelta(days=offset)).isoformat()


ROLES = {"assistant": "Noor Rahman", "reviewer": "Arif Hasan", "manager": "Maya Karim"}


def role_names():
    if os.getenv("SEED_DEMO") == "1" and not os.getenv("MERCH_PRODUCTION"):
        return ROLES.copy()
    return {
        "assistant": "Reporting assistant",
        "reviewer": "Merchandiser",
        "manager": "Manager",
    }


STAGES = ["Cutting", "Sewing", "Finishing", "Packing", "Shipped"]
FLOW = {
    "Awaiting fabric": ["Fabric approved"],
    "Fabric approved": ["Sample made"],
    "Sample made": ["Sent"],
    "Sent": ["Received"],
    "Received": ["Approved", "Changes needed"],
    "Changes needed": ["Revised sample"],
    "Revised sample": ["Sent"],
    "Approved": [],
}
LABEL = {
    "ref": "Reference",
    "qty": "Quantity",
    "sizes": "Size breakdown",
    "price": "Unit price",
    "currency": "Currency",
    "gsm": "Fabric GSM",
    "delivery": "Delivery",
    "pack": "Packaging",
    "color": "Colour",
}
Short = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=90)
]
Qty = Annotated[int, Field(strict=True, gt=0, le=10000000)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Partner(Model):
    name: Short
    kind: Literal["Buyer", "Factory"]
    contact: str = Field(default="", max_length=180)


class PartnerUpdate(Model):
    version: int = Field(ge=0)
    contact: str = Field(default="", max_length=180)
    display_name: str = Field(default="", max_length=90)
    code: str = Field(default="", max_length=32)
    country: str = Field(default="", max_length=56)
    status: Literal["Active", "Archived"]
    reason: Short


class PartnerMerge(Model):
    target: int = Field(gt=0)
    source_version: int = Field(ge=0)
    target_version: int = Field(ge=0)
    reason: Short


class Values(Model):
    ref: Short | None = None
    color: Short | None = None
    qty: Qty | None = None
    price: Money | None = None
    currency: Annotated[str, StringConstraints(pattern="^[A-Z]{3}$")] | None = None
    pack: Money | None = None
    gsm: Qty | None = None
    sizes: dict[Short, Annotated[int, Field(strict=True, ge=0, le=10000000)]] | None = (
        None
    )
    delivery: Date | None = None
    before: bool | None = None
    condition: str | None = Field(default=None, max_length=250)

    @model_validator(mode="after")
    def valid(self):
        if self.sizes is not None and (
            not self.sizes
            or len(self.sizes) > 30
            or len({k.casefold() for k in self.sizes}) != len(self.sizes)
        ):
            raise ValueError("Check size labels and values")
        if self.before and not self.delivery:
            raise ValueError("Provide a delivery deadline")
        if self.delivery and self.before is None:
            self.before = False
        return self

    def clean(self):
        d = self.model_dump(mode="json", exclude_none=True)
        for k in ("price", "pack"):
            if k in d:
                d[k] = format(Decimal(d[k]), ".2f")
        return d


class Line(Values):
    style: Short
    color: Short
    qty: Qty
    price: Money
    delivery: Date
    currency: Annotated[str, StringConstraints(pattern="^[A-Z]{3}$")]


class NewOrder(Model):
    mail_id: int | None = Field(default=None, gt=0)
    ref: Short
    buyer: Short
    factory: Short
    owner: Short
    date: Date
    lines: list[Line] = Field(min_length=1, max_length=40)
    text: str = Field(default="", max_length=60000)


class Allocation(Model):
    factory: Short
    qty: Qty
    sizes: dict[Short, Annotated[int, Field(strict=True, ge=0, le=10000000)]] = Field(
        default_factory=dict, max_length=30
    )


class FactorySplit(Model):
    version: int = Field(ge=1)
    line: int = Field(ge=0)
    reason: Short
    allocations: list[Allocation] = Field(min_length=2, max_length=10)


def factory_for(order, line):
    return line.get("factory", order["factory"])


class Action(Model):
    mail_id: int | None = Field(default=None, gt=0)
    version: int
    action: Literal[
        "document",
        "archive",
        "reject",
        "approve",
        "sample",
        "production",
        "follow",
        "clarify",
        "task",
        "complete",
    ]
    line: int = Field(default=0, ge=0)
    doc: int = Field(default=0, ge=0)
    kind: Literal["Buyer", "Supplier", "Note"] = "Note"
    values: Values = Field(default_factory=Values)
    date: Date | None = None
    text: str = Field(default="", max_length=60000)
    reason: str = Field(default="", max_length=500)
    stage: str = ""
    count: int = Field(default=0, strict=True, ge=0, le=10000000)
    owner: str = Field(default="", max_length=90)
    due: Date | None = None
    key: str = ""
    depends: int = Field(default=0, ge=0)
    fields: list[str] = Field(default_factory=list, max_length=12)


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def new_order(data, actor):
    require(data.date.isoformat() <= today(), "Source date cannot be in the future")
    lines = []
    for line in data.lines:
        v = line.clean()
        style = v.pop("style")
        v["ref"] = data.ref
        require(
            not v.get("condition"), "Enter a conditional update as separate evidence"
        )
        require(
            all(
                (l["style"].casefold(), l["color"].casefold())
                != (style.casefold(), v["color"].casefold())
                for l in lines
            ),
            "Duplicate style and colour",
        )
        doc = {
            "id": 1,
            "kind": "PO",
            "date": data.date.isoformat(),
            "text": data.text or "Manually entered purchase order",
            "values": v,
            "by": actor,
            "at": now(),
            "archived": True,
        }
        lines.append(
            {
                "style": style,
                "color": v["color"],
                "docs": [doc],
                "confirmed": {},
                "sample": "Awaiting fabric",
                "counts": dict.fromkeys(STAGES, 0),
                "follow": {},
                "tasks": [],
            }
        )
    return {
        "ref": data.ref,
        "buyer": data.buyer,
        "factory": data.factory,
        "owner": data.owner,
        "lines": lines,
        "created": now(),
    }


def timeline(line):
    return sorted(line["docs"], key=lambda d: (d["date"], d["id"]))


def snapshot(l):
    po = l["docs"][0]["values"]
    buyer = po.copy()
    supplier = {}
    target = None
    allocation = l.get("allocation")
    issues = {}
    links = {"Buyer": dict.fromkeys(po, 1), "Supplier": {}}

    def flag(key, title, detail, category="Conflict"):
        issues[key] = {
            "key": key,
            "title": title,
            "detail": detail,
            "category": category,
        }

    for d in timeline(l):
        if not d["archived"]:
            flag(
                "archive" + str(d["id"]),
                "Archive missing",
                f"Verify document #{d['id']}",
                "Missing",
            )
        if d.get("rejected") or d["kind"] not in links:
            continue
        if allocation and d["kind"] == "Supplier" and d["id"] <= allocation["previous_source"]:
            continue
        v = d["values"]
        if d["kind"] == "Supplier" and ("condition" in v or "delivery" in v):
            target = d if v.get("condition") else None
        if v.get("condition"):
            continue
        dest = buyer if d["kind"] == "Buyer" else supplier
        dest.update(v)
        links[d["kind"]].update(dict.fromkeys(v, d["id"]))
    po_buyer = buyer.copy()
    if allocation:
        buyer["qty"] = allocation["qty"]
        if allocation["sizes"]:
            buyer["sizes"] = allocation["sizes"]
        else:
            buyer.pop("sizes", None)
        if (po_buyer["qty"], po_buyer.get("sizes") or {}) != (
            allocation["po_qty"], allocation["po_sizes"]
        ):
            flag(
                "allocation",
                "Factory split needs review",
                "The buyer revised the PO quantity or size breakdown. Update the factory split before proceeding.",
            )
    approved = l["confirmed"]
    proposed = buyer.copy()
    for k, name in LABEL.items():
        b = buyer.get(k)
        s = supplier.get(k)
        if k in ("ref", "color") and b != po[k]:
            flag(k, name + " mismatch", f"Original {po[k]} · request {b}")
        elif k in ("qty", "delivery") and s is None:
            flag(k, name + " pending", "Awaiting supplier confirmation", "Missing")
        elif k == "delivery" and buyer.get("before") and s:
            if s >= b:
                flag(k, "Deadline conflict", f"Before {b} · supplier {s}")
            else:
                proposed.update(delivery=s, before=False)
        elif s is not None and b is not None and b != s:
            if k == "qty":
                flag(
                    k,
                    "Quantity mismatch",
                    f"{abs(b - s):,} pcs {'short' if b > s else 'over'} · {b:,} requested / {s:,} confirmed",
                )
            else:
                flag(k, name + " mismatch", f"Requested {b} · supplier {s}")
        elif k in ("sizes", "pack") and b is None:
            flag(k, name + " missing", "Request the missing detail", "Missing")
    if supplier.get("pack") is not None and buyer.get("pack") is None:
        flag(
            "pack",
            "Packaging unverified",
            "Verify the packaging charge with the buyer",
            "Missing",
        )
    if buyer.get("sizes"):
        total = sum(buyer["sizes"].values())
        if total != buyer["qty"]:
            flag(
                "sizes",
                "Size total mismatch",
                f"{total:,} counted / {buyer['qty']:,} reported · {abs(total - buyer['qty']):,} pcs difference",
            )
    if target:
        v = target["values"]
        flag(
            "delivery",
            "Conditional target",
            f"{v.get('delivery', 'Pending')} · {v['condition']}",
            "Missing",
        )
    if buyer["qty"] < l["counts"]["Cutting"]:
        flag("qty", "Below cut quantity", "Review completed work")
    if l.get("question"):
        flag("clarify", "Clarification requested", l["question"], "Missing")
    blocked = set(issues)
    if blocked & {"qty", "sizes", "allocation"}:
        blocked.update(["qty", "sizes"])
    if blocked & {"currency", "price", "pack"}:
        blocked.update(["currency", "price", "pack"])
    if blocked & {"ref", "color", "clarify"}:
        blocked.update(LABEL)
    eligible = [
        k
        for k in LABEL
        if k in proposed and k not in blocked and approved.get(k) != proposed[k]
    ]
    if eligible:
        flag(
            "review",
            "Approval needed",
            ", ".join(LABEL[k] for k in eligible),
            "Approval",
        )
    pp_pending = bool(l.get("latestTech") or l.get("managedPP")) and l.get(
        "releasedTech"
    ) != l.get("latestTech", 0)
    if pp_pending:
        flag(
            "pp",
            "PP release pending",
            "Approve and release the current PP sample before updating production.",
            "Missing",
        )
        issues["pp"]["since"] = l.get("ppOpened", today())
    if l.get("qc_hold"):
        flag(
            "qc",
            "QC hold",
            "Resolve defects and record a passing final inspection before dispatch.",
        )
        issues["qc"].update(l.get("qc_action", {}))
    for i in issues.values():
        i.update(l["follow"].get(i["key"], {}))
    for ix, t in enumerate(l["tasks"], 1):
        if not t.get("done"):
            issues["t" + str(ix)] = dict(
                t,
                key="t" + str(ix),
                title="Follow-up",
                category="Task",
                detail=t["next"],
            )
    cost = None
    if all(k in approved for k in ["pack", "qty", "price", "currency"]):
        cost = str(
            (Decimal(approved["price"]) + Decimal(approved["pack"])) * approved["qty"]
        )
    base = approved if approved.get("delivery") else buyer
    deadline = Date.fromisoformat(base["delivery"])
    if base.get("before") and deadline > Date.min:
        deadline -= timedelta(days=1)
    hold = ""
    if pp_pending:
        hold = "Release production from the current approved PP sample"
    elif l["sample"] != "Approved":
        hold = "Sample approval required"
    elif not approved.get("qty"):
        hold = "Quantity approval required"
    elif blocked.intersection(
        {"qty", "sizes", "ref", "color", "gsm", "clarify"}
    ) or set(eligible).intersection({"qty", "sizes", "gsm"}):
        hold = "Resolve and approve production changes first"
    ship_hold = "QC hold: final pass required" if l.get("qc_hold") else hold
    if not ship_hold and (
        "delivery" in blocked or "delivery" in eligible or not approved.get("delivery")
    ):
        ship_hold = "Confirm the delivery date before dispatch"
    return {
        "target": deadline.isoformat(),
        "productionHold": hold,
        "shipmentHold": ship_hold,
        "buyer": buyer,
        **({"poBuyer": po_buyer} if allocation else {}),
        "supplier": supplier,
        "links": links,
        "eligible": eligible,
        "proposed": proposed,
        "issues": list(issues.values()),
        "total": cost,
    }


def issue_start(line, key):
    if key == "pp" and "ppOpened" in line:
        return line["ppOpened"]
    if key in line.get("issueSince", {}):
        return line["issueSince"][key]
    if key == "allocation":
        source = next(
            (d for d in reversed(timeline(line)) if d["kind"] == "Buyer" and not d.get("rejected") and {"qty", "sizes"} & d["values"].keys()),
            line["docs"][0],
        )
    elif key.startswith("archive"):
        source = line["docs"][int(key[7:]) - 1]
    else:
        source = next(
            (
                d
                for d in reversed(line["docs"])
                if d["kind"] != "Note" and (key in d["values"] or key == "review")
            ),
            line["docs"][0],
        )
    return datetime.fromisoformat(source["at"]).astimezone(DHAKA).date().isoformat()


def view(order):
    for l in order["lines"]:
        l.update(snapshot(l))
        l["nextStages"] = FLOW[l["sample"]]
        for i in l["issues"]:
            i.setdefault("owner", order["owner"])
            i.setdefault("since", issue_start(l, i["key"]))
            i.setdefault("due", i["since"])
            i.setdefault("next", i["detail"])
            i["overdue"] = i["due"] < today()
    return order


def apply(order, a, actor):
    require(a.line < len(order["lines"]), "Unknown order line")
    l = order["lines"][a.line]
    x = snapshot(l)
    starts = {i["key"]: issue_start(l, i["key"]) for i in x["issues"]}
    doc = l["docs"]
    kind = a.action
    reason = a.reason
    dateval = a.date.isoformat() if a.date else today()
    require(dateval <= today(), "Source date cannot be in the future")
    if kind in ("approve", "reject", "clarify", "sample", "complete"):
        require(reason.strip(), "Give a decision reason")
    group = [
        other for other in order["lines"]
        if "allocation" in l
        and other.get("allocation", {}).get("source_line") == l["allocation"]["source_line"]
    ] or [l]
    if kind == "document":
        vals = a.values.clean()
        require(
            a.text and (a.kind == "Note" or vals),
            "Provide the source text and update fields",
        )
        require(set(vals) != {"before"}, "Enter a delivery date")
        require(
            a.kind == "Note" or dateval >= doc[0]["date"], "Update predates original PO"
        )
        require(
            a.kind != "Supplier" or not vals.get("before"),
            "Supply an exact date or a conditional target",
        )
        require(
            a.kind == "Supplier" or not vals.get("condition"),
            "Only supplier targets can be conditional",
        )
        require(
            not any(
                d["kind"] == a.kind
                and d["date"] == dateval
                and d["text"] == a.text
                and d["values"] == vals
                for d in doc
            ),
            "Duplicate source",
        )
        doc.append(
            {
                "kind": a.kind,
                "id": len(doc) + 1,
                "date": dateval,
                "text": a.text,
                "values": vals,
                "at": now(),
                "by": actor,
                "archived": False,
            }
        )
        if a.kind == "Buyer" and len(group) > 1:
            source = doc[-1]
            source["shared"] = f"{a.line}/{source['id']}"
            for other in group:
                if other is not l:
                    other["docs"].append(
                        dict(deepcopy(source), id=len(other["docs"]) + 1)
                    )
        if a.kind != "Note":
            l.pop("question", None)
    elif kind in ("archive", "reject"):
        require(0 < a.doc <= len(doc), "Choose a document")
        d = doc[a.doc - 1]
        if kind == "archive":
            require(not d["archived"], "Already archived")
            d["archived"] = True
        else:
            require(
                a.doc > 1 and not d.get("rejected") and not d.get("used"),
                "Cannot reject the original PO or reviewed evidence. Record a correction instead.",
            )
            d["rejected"] = reason
        if d.get("shared"):
            field = "archived" if kind == "archive" else "rejected"
            for other in group:
                for source in other["docs"]:
                    if source.get("shared") == d["shared"]:
                        source[field] = d[field]
    elif kind == "approve":
        keys = set(a.fields)
        require(
            keys and keys <= set(x["eligible"]),
            "Resolve conflicts first or refresh the order",
        )
        for fields in ({"qty", "sizes"}, {"currency", "price", "pack"}):
            if keys & fields:
                keys.update(fields & set(x["eligible"]))
        for k in sorted(keys):
            l["confirmed"][k] = x["proposed"][k]
            for index in x["links"].values():
                if k in index:
                    source = doc[index[k] - 1]
                    source["used"] = True
                    if source.get("shared"):
                        for other in group:
                            for copy in other["docs"]:
                                if copy.get("shared") == source["shared"]:
                                    copy["used"] = True
    elif kind == "clarify":
        l["question"] = reason
    elif kind == "sample":
        require(
            a.stage in FLOW[l["sample"]], "Complete the preceding sample step first"
        )
        require(
            dateval >= l.get("sampleDate", doc[0]["date"]),
            "Sample date precedes previous step",
        )
        l.update(sample=a.stage, sampleDate=dateval)
    elif kind == "production":
        hold = x["shipmentHold"] if a.stage == "Shipped" else x["productionHold"]
        require(not hold, hold)
        require(a.stage in STAGES, "Unknown production stage")
        if a.stage == "Shipped":
            require(
                not (l.get("consignments") or l.get("allocation")),
                "Dispatch from Shipment Management",
            )
        n = STAGES.index(a.stage)
        limit = l["counts"][STAGES[n - 1]] if n else l["confirmed"].get("qty", 0)
        require(
            l["counts"][a.stage] < a.count <= limit,
            "Count must increase and stay within the approved upstream quantity",
        )
        l["counts"][a.stage] = a.count
    elif kind in ("follow", "task"):
        require(a.owner and a.due and reason, "Add an owner, due date and next action")
        task = {
            "owner": a.owner,
            "due": a.due.isoformat(),
            "next": reason,
            "since": today(),
        }
        if kind == "task":
            require(a.depends <= len(l["tasks"]), "Unknown dependency")
            require(
                not any(
                    not t.get("done")
                    and t.get("depends", 0) == a.depends
                    and " ".join(t["next"].casefold().split())
                    == " ".join(reason.casefold().split())
                    for t in l["tasks"]
                ),
                "This line already has an open task for that action",
            )
            l["tasks"].append(dict(task, depends=a.depends))
        else:
            require(
                any(i["key"] == a.key and i["category"] != "Task" for i in x["issues"]),
                "Issue already resolved",
            )
            l["follow"][a.key] = task
    elif kind == "complete":
        require(0 < a.doc <= len(l["tasks"]), "Choose a task")
        t = l["tasks"][a.doc - 1]
        require(
            not t.get("done")
            and (not t["depends"] or l["tasks"][t["depends"] - 1].get("done")),
            "Task completed or blocked",
        )
        t["done"] = reason
    active = {i["key"] for i in snapshot(l)["issues"]}
    l["issueSince"] = {k: starts.get(k, today()) for k in active}
    l["follow"] = {k: v for k, v in l["follow"].items() if k in active}

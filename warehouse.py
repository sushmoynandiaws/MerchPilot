"""Warehouse positions rebuilt from the append-only procurement register."""

from collections import defaultdict
from decimal import Decimal as D
from io import BytesIO

from domain import require, today

DEFAULT_BIN = "MAIN/RECEIVING"
ROLL_FIELDS = ("roll_id", "barcode", "shade_lot", "length_m", "width_cm")


class Warehouse:
    def __init__(self, rows):
        self.bins = {DEFAULT_BIN}
        self.lots = {}
        self.positions = defaultdict(lambda: [D(0), D(0)])
        self.reservations = {}
        self.roll_qc = {}
        self.issued = {}
        purchases = {}
        for row in rows:
            kind = row["kind"]
            revision = row["revision"]
            if kind == "Warehouse bin":
                self.bins.add(row["location"])
            elif kind == "Purchase order":
                purchases[revision] = row
            elif kind == "Goods receipt":
                if not D(row["quantity"]):
                    continue
                purchase = purchases[row["purchase"]]
                self.lots[revision] = {
                    **{
                        k: purchase[k]
                        for k in ("supplier", "item", "unit", "currency", "unit_price")
                    },
                    "receipt": revision,
                    "purchase": row["purchase"],
                    "lot": row.get("lot") or row["reference"],
                    "received": row["received"],
                    "expiry": row.get("expiry"),
                    **{
                        field: row[field]
                        for field in ROLL_FIELDS
                        if row.get(field) is not None
                    },
                }
                self.positions[(revision, row.get("bin") or DEFAULT_BIN)][0] += D(
                    row["quantity"]
                )
            elif kind == "Fabric roll QC":
                self.roll_qc[row["receipt"]] = row
            elif kind == "Stock reservation":
                allocations = row.get("allocations")
                if allocations is None:
                    allocations = self.allocate(
                        purchases[row["purchase"]], D(row["quantity"]), legacy=True
                    )
                remaining = {}
                for allocation in allocations:
                    key = allocation["receipt"], allocation["bin"]
                    q = D(allocation["quantity"])
                    self.positions[key][1] += q
                    remaining[key] = q
                self.reservations[revision] = remaining
            elif kind in ("Material issue", "Release reservation"):
                remaining = self.reservations[row["reservation"]]
                quantity = D(row["quantity"])
                allocations = row.get("allocations")
                if allocations is None:
                    allocations = self.consume(
                        row["reservation"], quantity, issue=False
                    )
                for allocation in allocations:
                    key = allocation["receipt"], allocation["bin"]
                    q = D(allocation["quantity"])
                    remaining[key] -= q
                    self.positions[key][1] -= q
                    if kind == "Material issue":
                        self.positions[key][0] -= q
                if kind == "Material issue":
                    self.issued[revision] = allocations
            elif kind == "Bin transfer":
                q = D(row["quantity"])
                self.positions[(row["receipt"], row["from_bin"])][0] -= q
                self.positions[(row["receipt"], row["to_bin"])][0] += q
            elif kind == "Material return":
                self.positions[(row["receipt"], row["bin"])][0] += D(row["quantity"])
            elif kind == "Stock adjustment":
                self.positions[(row["receipt"], row["bin"])][0] += D(row["delta"])

    def expired(self, key):
        expiry = self.lots[key[0]]["expiry"]
        return expiry is not None and expiry < today()

    def qc_status(self, receipt):
        if not self.lots[receipt].get("roll_id"):
            return "Untracked"
        return self.roll_qc.get(receipt, {}).get("result", "Pending")

    def usable(self, key):
        return not self.expired(key) and self.qc_status(key[0]) in ("Pass", "Untracked")

    def allocate(
        self, purchase, quantity, receipt=None, bin=None, legacy=False, *, shade=None
    ):
        keys = [
            key
            for key in self.positions
            if all(
                self.lots[key[0]][k] == purchase[k]
                for k in ("supplier", "item", "unit")
            )
            and (receipt is None or key[0] == receipt)
            and (bin is None or key[1] == bin)
            and (legacy or self.usable(key))
            and (
                legacy
                or not purchase.get("track_rolls")
                or self.lots[key[0]].get("roll_id")
            )
            and (shade is None or self.lots[key[0]].get("shade_lot") == shade)
        ]
        if not legacy and receipt in self.lots:
            require(
                self.qc_status(receipt) in ("Pass", "Untracked"),
                "Fabric roll QC is Pending or on Hold. Select a roll with a passing inspection.",
            )
        if legacy:
            keys.sort()
        else:
            keys.sort(
                key=lambda key: (
                    self.lots[key[0]]["expiry"] or "9999-12-31",
                    self.lots[key[0]]["received"],
                    key,
                )
            )
            groups = defaultdict(list)
            for key in keys:
                groups[self.lots[key[0]].get("shade_lot")].append(key)
            keys = next(
                (
                    group
                    for group in groups.values()
                    if sum(self.free(key) for key in group) >= quantity
                ),
                [],
            )
        return self.take(
            ((key, self.free(key)) for key in keys),
            quantity,
            "Insufficient available stock in matching lots and bins within one eligible shade lot",
        )

    def free(self, key):
        on_hand, reserved = self.positions.get(key, (D(0), D(0)))
        return on_hand - reserved

    def consume(self, reservation, quantity, issue):
        return self.take(
            (
                (key, q)
                for key, q in self.reservations[reservation].items()
                if not issue or self.usable(key)
            ),
            quantity,
            "Insufficient eligible reserved stock. Release expired or QC-held lots and reserve replacements.",
        )

    @staticmethod
    def take(positions, quantity, message):
        allocations = []
        for (receipt, bin), available in positions:
            q = min(quantity, available)
            if q > 0:
                allocations.append({"receipt": receipt, "bin": bin, "quantity": str(q)})
                quantity -= q
            if not quantity:
                break
        require(not quantity, message)
        return allocations

    def balances(self):
        return [
            {
                **self.lots[key[0]],
                "bin": key[1],
                "on_hand": str(on_hand),
                "reserved": str(reserved),
                "expired": self.expired(key),
                "qc_status": self.qc_status(key[0]),
                "qc_points": self.roll_qc.get(key[0], {}).get("points_per_100_sq_yd"),
                "available": str(on_hand - reserved if self.usable(key) else D(0)),
                "value": str(on_hand * D(self.lots[key[0]]["unit_price"])),
            }
            for key, (on_hand, reserved) in sorted(self.positions.items())
            if on_hand
        ]


def roll_label(lot):
    from reportlab.graphics.barcode.code128 import Code128
    from reportlab.pdfgen.canvas import Canvas

    buf = BytesIO()
    pdf = Canvas(buf, pagesize=(288, 180))
    pdf.setTitle("MerchPilot roll label")
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(14, 153, "Roll " + lot["roll_id"])
    pdf.setFont("Helvetica", 10)
    pdf.drawString(
        14, 130, "Shade " + lot["shade_lot"] + " / Receipt " + str(lot["receipt"])
    )
    code = Code128(lot["barcode"], barWidth=0.7, barHeight=39, humanReadable=True)
    pdf.saveState()
    pdf.translate(14, 53)
    pdf.scale(min(1, 260 / code.width), 1)
    code.drawOn(pdf, 0, 0)
    pdf.restoreState()
    pdf.drawString(14, 22, "MerchPilot / Fabric roll")
    pdf.save()
    return buf.getvalue()

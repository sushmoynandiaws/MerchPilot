"""Generate the small fictional workbook used in the interview walkthrough."""

from pathlib import Path

from domain import today
from office import HEAD, workbook


def sample():
    base = dict(
        zip(
            HEAD,
            [
                "Northline",
                "DEMO-120",
                "Delta Knits",
                "Noor Rahman",
                "Classic Polo",
                "Navy",
                1000,
                4.65,
                "USD",
                today(50),
                "S:200, M:600, L:200",
                0.2,
                210,
                4850,
            ],
            strict=True,
        )
    )
    orders = [
        base,
        {**base, "Colour": "Sage"},
        {**base, "PO": "DEMO-121", "Sizes": "S:200, M:500, L:200"},
        {**base, "PO": "DEMO-122", "Line total": 4650},
        {**base, "PO": "DEMO-123", "Style": ""},
        {**base, "PO": "DEMO-124"},
        {**base, "PO": "DEMO-124"},
        {**base, "PO": "PO-7801", "Delivery": today(4)},
    ]
    notes = [
        {
            "Rows": "2 and 3",
            "What to check": "Two colours on one new PO. Both lines must pass before import.",
        },
        {"Rows": "4", "What to check": "Sizes total 900. The order requests 1,000."},
        {"Rows": "5", "What to check": "Line total omits packaging."},
        {"Rows": "6", "What to check": "Style is missing."},
        {
            "Rows": "7 and 8",
            "What to check": "Duplicate order line. Both rows should be held.",
        },
        {
            "Rows": "9",
            "What to check": "Compare with PO-7801 in the demo workspace. The buyer requested 1,200 pieces.",
        },
    ]
    return workbook({"Orders": orders, "Walkthrough": notes})


if __name__ == "__main__":
    Path("MerchPilot-practice.xlsx").write_bytes(sample())

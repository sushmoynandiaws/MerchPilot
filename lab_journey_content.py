"""Versioned, fictional buyer-to-shipment case for MerchPilot Lab."""

from lab_track_content import costing

SLUG = "buyer-po-journey"
REVISION = SLUG + "-v1"
TITLE = "Buyer PO Journey"
PO = "LAB-PO-7810"
COST_BASIS, COST_INPUTS, COST_FIELDS = costing("woven-shirt", 0)


def choose(key, label, expected, hint, *options):
    return {"key": key, "label": label, "expected": expected, "hint": hint, "options": options}


def number(key, label, expected, precision, hint, unit):
    return {"key": key, "label": label, "expected": expected, "hint": hint, "precision": precision, "unit": unit}


def evidence(ref, date, sender, subject, body):
    return {"ref": ref, "date": date, "sender": sender, "subject": subject, "body": body}


STAGES = (
    {
        "title": "Buyer PO email", "date": "02 Mar 2027",
        "prompt": "Buyer-এর latest instruction থেকে confirmed quantity আর requested handover আলাদা করে PO record করো।",
        "evidence": [
            evidence("E01", "01 Mar", "Northline Buying", "Initial inquiry · Woven shirt",
                     "Please estimate 1,100 white shirts. Target USD 6.70 FOB. Handover by 12 March if possible. Formal PO to follow."),
            evidence("E02", "02 Mar", "Northline Buying", f"Issued PO · {PO}",
                     "Quantity confirmed at 1,200 white woven shirts. This replaces the inquiry quantity. USD 6.70 is a target only. We still request handover by 12 March. Confirm the date and price after review."),
        ],
        "fields": [
            number("quantity", "Confirmed order quantity", 1200, "1", "Read the issued PO and use its replacement quantity.", "pcs"),
            choose("source", "Primary evidence for order quantity", "E02 · Issued PO", "Use the issued PO over the initial inquiry.",
                   "E01 · Initial inquiry", "E02 · Issued PO"),
            choose("approval", "Record 12 March handover as", "Requested · confirmation pending",
                   "The buyer requested the date and asked for confirmation after review.",
                   "Confirmed delivery", "Requested · confirmation pending", "Delivery cancelled"),
        ],
        "action": "Record 1,200 pcs. Buyer target USD 6.70 and requested 12 Mar handover both remain pending.",
        "next": "Merchandiser · prepare the costing and quote.",
    },
    {
        "title": "Costing and quote", "date": "03 Mar 2027",
        "prompt": "Supplier inputs দিয়ে Woven Shirt-এর costing করো। Intermediate হিসাব round কোরো না।",
        "evidence": [
            evidence("E03", "03 Mar", "Factory costing desk", "Validated inputs for this exercise",
                     COST_BASIS + " Buyer target USD 6.70. The quote may round upward to the next USD 0.05. Seek written buyer acceptance."),
        ],
        "facts": [{"label": label, "value": f"{value} {unit}"} for label, value, unit in COST_INPUTS.values()],
        "fields": [
            row | {"hint": hint} for row, hint in zip(COST_FIELDS, (
                "Divide net panel area by usable width × marker efficiency.",
                "Apply spreading loss once and multiply by the issued PO quantity.",
                "Allocate fabric cost to each piece and add trims, CM and other costs.",
                "Divide unit cost by 1 minus the selling-price commission and the target margin.",
            ), strict=True)
        ] + [
            choose("quote", "Buyer quote action", "Counter at USD 7.00 · await acceptance",
                   "The buyer target falls below the required FOB. Round the counteroffer upward and await acceptance.",
                   "Accept USD 6.70", "Counter at USD 7.00 · await acceptance", "Record USD 7.00 as already accepted"),
        ],
        "action": "Cost USD 5.9408/pc. Target FOB USD 6.9891/pc. Counter USD 7.00/pc pending buyer acceptance.",
        "next": "Merchandiser · follow up for written price and sample approval.",
    },
    {
        "title": "Sample approval", "date": "07 Mar 2027",
        "prompt": "Sample revision আর final buyer response মিলিয়ে approval record করো।",
        "evidence": [
            evidence("E04", "05 Mar", "Northline QA", "Sample V1 corrections",
                     "Please revise the pocket topstitching. Sample V1 requires corrections. Hold bulk cutting."),
            evidence("E05", "07 Mar", "Northline Buying", "Sample V2 and revised price",
                     "Sample V2 is approved for the issued PO. We accept USD 7.00 FOB per piece. Start cutting only after fabric readiness is confirmed. Handover date still needs confirmation."),
        ],
        "fields": [
            choose("sample", "Sample approval to record", "V2 approved · E05", "The V1 message requests corrections. E05 explicitly approves V2.",
                   "V1 approved · E04", "V2 approved · E05", "Both versions approved"),
            choose("cutting", "Bulk cutting decision", "Wait for material readiness", "V2 approval alone does not satisfy the factory material gate.",
                   "Start cutting now", "Wait for material readiness", "Release shipment"),
        ],
        "action": "Record V2 and USD 7.00 FOB as approved. Cutting still waits for fabric readiness.",
        "next": "Factory planner · obtain evidence of material readiness.",
    },
    {
        "title": "T&A planning", "date": "08 Mar 2027",
        "prompt": "Sample approval, fabric readiness ও milestone dependency মিলিয়ে earliest handover বের করো।",
        "evidence": [
            evidence("E06", "08 Mar", "Factory planner", "Fabric cleared and ready",
                     "Fabric is ready today. Cutting may start the day after both approvals are present. Final inspection is five calendar days after cutting starts. Handover is one day after a passing inspection. All dates use calendar days."),
        ],
        "fields": [
            choose("start", "Earliest cutting date", "9 March", "Sample was approved 7 March; materials were ready 8 March. Start the following day.",
                   "8 March", "9 March", "10 March"),
            choose("handover", "Earliest handover forecast", "15 March", "Cut 9 March, inspect 14 March, and allow one more day for handover.",
                   "12 March", "14 March", "15 March"),
            choose("communication", "How to record the delivery change", "Keep 12 March request · share 15 March forecast",
                   "Keep the original request and send the new forecast for buyer confirmation.",
                   "Overwrite the buyer request with 15 March", "Keep 12 March request · share 15 March forecast", "Mark 12 March confirmed"),
        ],
        "action": "Cutting planned 09 Mar, final inspection 14 Mar, earliest handover forecast 15 Mar. Original 12 Mar request retained.",
        "next": "Merchandiser · communicate the forecast and request a revised buyer commitment.",
    },
    {
        "title": "QA hold", "date": "14 Mar 2027",
        "prompt": "Inspection evidence দেখে cartons release বা hold করো। QA clearance আর shipment approval আলাদা করে রাখো।",
        "evidence": [
            evidence("E07", "14 Mar", "Factory QA", "Carton separation and rework hold",
                     "20 cartons packed at 60 pcs each. QA cleared C-001 through C-019 against the approved scope. The group including C-020 exceeded the buyer's training-case limit: 4 major defects against a limit of 3. Keep C-020 on hold for rework and reinspection by 18 March. No partial-shipment approval is on file."),
        ],
        "fields": [
            choose("hold", "Affected-carton action", "Hold C-020 for rework and reinspection",
                   "The major-defect count exceeds the agreed limit; the affected carton must remain on hold.",
                   "Release C-020", "Hold C-020 for rework and reinspection", "Clear C-020 after packing"),
            number("cleared", "QA-cleared quantity", 1140, "1", "19 QA-cleared cartons × 60 pcs.", "pcs"),
            choose("release", "Shipment status after QA", "Shipment on hold · partial approval pending",
                   "QA clearance alone does not authorize shipping less than the buyer PO.",
                   "Dispatch 19 cartons", "Dispatch all 20 cartons", "Shipment on hold · partial approval pending"),
        ],
        "action": "1,140 pcs QA-cleared. 60 pcs in C-020 on rework hold. Shipment release is pending buyer partial approval.",
        "next": "QA · reinspect C-020 by 18 Mar. Merchandiser · obtain buyer partial approval.",
    },
    {
        "title": "Shipment release", "date": "16 Mar 2027",
        "prompt": "Buyer approval, QA scope ও revised shipping documents মিলিয়ে actual shipment record করো।",
        "evidence": [
            evidence("E08", "15 Mar", "Northline Buying", "Written partial shipment approval",
                     "Ship only the 19 QA-cleared cartons C-001 through C-019 on 16 March. 1,140 pcs are approved for this shipment. Keep C-020 pending QA reinspection and separate approval."),
            evidence("E09", "16 Mar", "Commercial desk", "Revised packing list and commercial invoice",
                     "Packing list: C-001 through C-019, 19 cartons, 1,140 pcs. Invoice: 1,140 pcs at USD 7.00 FOB per piece. The original full-order documents were superseded."),
            evidence("E10", "16 Mar", "Forwarder", "Handover confirmation",
                     "19 cartons handed over on 16 March against revised documents and the buyer's written partial approval. C-020 was excluded."),
        ],
        "fields": [
            choose("scope", "Release scope to record", "Release C-001 to C-019 · keep C-020 on hold",
                   "Amended documents and buyer approval cover only the 19 cleared cartons.",
                   "Release all 20 cartons", "Release C-001 to C-019 · keep C-020 on hold", "Release C-020 alone"),
            number("shipped", "Actual shipped quantity", 1140, "1", "Match the packing list, approval and forwarder handover.", "pcs"),
            number("open", "Remaining quantity on hold", 60, "1", "The PO has 1,200 pcs and this partial shipment has 1,140 pcs.", "pcs"),
            number("invoice", "Commercial invoice value", "7980.00", ".01", "Multiply 1,140 shipped pcs by the approved USD 7.00 FOB price.", "USD"),
        ],
        "action": "Dispatched 19 cartons (1,140 pcs) on 16 Mar. Invoice USD 7,980.00. C-020 (60 pcs) remains on hold.",
        "next": "QA · reinspect C-020 by 18 Mar. Commercial · arrange a separate release after approval.",
    },
)

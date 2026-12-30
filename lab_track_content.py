"""Original costing and order-operation scenarios for the expanded Lab."""

from decimal import ROUND_CEILING, Decimal as D

TRACKS = {
    "woven-shirt": ("Woven Shirt", "costing"),
    "denim": ("Denim", "costing"),
    "sweater": ("Sweater", "costing"),
    "qa": ("QA inspection", "simulation"),
    "time-action": ("T&A planning", "simulation"),
    "shipping": ("Shipping release", "simulation"),
}


def ceil(value):
    return value.to_integral_value(rounding=ROUND_CEILING)


def number(key, label, unit, worked, formula, precision=".0001"):
    return {"key": key, "label": label, "unit": unit, "expected": worked, "formula": formula, "precision": precision}


def costing(slug, variant):
    qty = D(1200 + 60 * variant)
    commission, margin = D(3), D(12)
    specs = {"qty": ("Delivery order", qty, "pcs")}
    if slug == "woven-shirt":
        area, width, efficiency, waste, rate = D("1.62"), D("1.45"), D(82), D(3), D("3.20") + D(".04") * variant
        fixed = D("1.45")
        length = area / (width * efficiency / 100)
        order = length * (1 + waste / 100) * qty
        cost = order * rate / qty + fixed
        notes = "Panel area includes seam allowance. Usable width excludes selvedge. Apply marker efficiency, then add spreading loss once."
        specs |= {
            "area": ("Net cut-panel area", area, "m²/pc"), "width": ("Usable width", width, "m"),
            "efficiency": ("Marker efficiency", efficiency, "%"), "waste": ("Spreading loss add-on", waste, "%"),
            "rate": ("Fabric rate", rate, "USD/m"), "fixed": ("Trims, CM & other costs", fixed, "USD/pc"),
        }
        rows = [
            number("marker", "Marker length per piece", "m/pc", length, "={area}/({width}*{efficiency}/100)"),
            number("order", "Purchased fabric", "m", order, "=B2*(1+{waste}/100)*{qty}", ".01"),
            number("cost", "Order unit cost", "USD/pc", cost, "=B3*{rate}/{qty}+{fixed}"),
        ]
    elif slug == "denim":
        reject, marker, shrink, waste = D(4), D("1.36"), D(7), D(2)
        batch, wash, rate, fixed = D(180), D(90 + 2 * variant), D("4.65"), D("2.30")
        cut = ceil(qty / (1 - reject / 100))
        order = cut * marker / (1 - shrink / 100) * (1 + waste / 100)
        wash_cost = ceil(cut / batch) * wash / qty
        cost = (order * rate + cut * fixed) / qty + wash_cost
        notes = "Marker length is a finished-size equivalent with width shrinkage already allowed for. Apply length shrinkage and cutting loss once. Each started wash batch is billed in full. Spread all costs over the delivery order."
        specs |= {
            "reject": ("Post-wash rejects", reject, "% of cut pcs"), "marker": ("Equivalent marker length", marker, "m/pc"),
            "shrink": ("Length shrinkage", shrink, "%"), "waste": ("Cutting loss add-on", waste, "%"),
            "batch": ("Wash capacity", batch, "pcs/batch"), "wash": ("Charge per started wash batch", wash, "USD"),
            "rate": ("Denim price", rate, "USD/m"), "fixed": ("Trims & sewing", fixed, "USD/cut pc"),
        }
        rows = [
            number("cut", "Pieces to cut", "pcs", cut, "=ROUNDUP({qty}/(1-{reject}/100),0)", "1"),
            number("order", "Purchased denim", "m", order, "=B2*{marker}/(1-{shrink}/100)*(1+{waste}/100)", ".01"),
            number("wash", "Washing cost per delivered piece", "USD/pc", wash_cost, "=ROUNDUP(B2/{batch},0)*{wash}/{qty}"),
            number("cost", "Order unit cost", "USD/pc", cost, "=(B3*{rate}+B2*{fixed})/{qty}+B4"),
        ]
    else:
        grams, loss, cone, moq = D(305), D(8), D("1.25"), D(420)
        rate, fixed = D("7.10") + D(".08") * variant, D("2.06")
        required = grams / 1000 * qty / (1 - loss / 100)
        cones = ceil(max(required, moq) / cone)
        allocated = cones * cone
        cost = allocated * rate / qty + fixed
        notes = "Yarn loss is a share of purchased yarn. Use one dye lot. Apply supplier MOQ and round up to full cones. Charge the whole yarn purchase to this training order."
        specs |= {
            "grams": ("Net yarn in garment", grams, "g/pc"), "loss": ("Yarn loss", loss, "% of input"),
            "cone": ("Cone weight", cone, "kg"), "moq": ("Dye-lot MOQ", moq, "kg"),
            "rate": ("Yarn rate", rate, "USD/kg"), "fixed": ("Knitting, linking, trims & finishing", fixed, "USD/pc"),
        }
        rows = [
            number("required", "Gross yarn requirement", "kg", required, "={grams}/1000*{qty}/(1-{loss}/100)", ".01"),
            number("cones", "Cones to purchase", "cones", cones, "=ROUNDUP(MAX(B2,{moq})/{cone},0)", "1"),
            number("allocated", "Purchased yarn", "kg", allocated, "=B3*{cone}", ".01"),
            number("cost", "Order unit cost", "USD/pc", cost, "=B4*{rate}/{qty}+{fixed}"),
        ]
    specs |= {"commission": ("Commission", commission, "% of FOB"), "margin": ("Target margin", margin, "% of FOB")}
    rows.append(number("fob", "Target FOB", "USD/pc", cost / (1 - (commission + margin) / 100),
                       f"=B{len(rows)+1}/(1-({{commission}}+{{margin}})/100)"))
    return notes, specs, rows


def choice(key, label, expected, reason, *options):
    return {"key": key, "label": label, "expected": expected, "options": options, "reason": reason}


SIMULATIONS = {
    "qa": (
        "Final inspection · LAB-PO-7805",
        [("Fictional order", "1,200 woven shirts"), ("Sample", "80 pieces"),
         ("Observed defects", "Critical 0 · Major 4 · Minor 3"),
         ("Buyer checklist", "Accept up to 0 critical, 3 major and 5 minor. Apply each limit separately.")],
        [
            choice("classification", "Which class exceeds its acceptance limit?", "Major", "Four major defects exceed the buyer limit of three.", "Critical", "Major", "Minor", "None"),
            choice("decision", "What happens to the affected lot?", "Hold for rework and reinspection",
                   "Hold the lot and record the defects. Release follows a passing reinspection and approval.",
                   "Release the entire lot", "Hold for rework and reinspection", "Delete the inspection record"),
            choice("evidence", "What evidence should the reviewer record?", "Affected lot, defects, owner and reinspection result",
                   "Link the original inspection, action owner and reinspection to the same lot.",
                   "Only the total order quantity", "Affected lot, defects, owner and reinspection result", "Buyer name only"),
        ],
    ),
    "time-action": (
        "T&A recovery · LAB-PO-7805",
        [("Sample approval", "Received 7 March"), ("Material readiness", "Confirmed 8 March"),
         ("Cutting start", "The day after both prerequisites are met"),
         ("Final inspection", "5 calendar days after cutting starts"),
         ("Buyer handover", "12 March. Handover requires a passing inspection and takes 1 additional calendar day.")],
        [
            choice("start", "Earliest cutting start", "9 March", "Both sample and materials are ready on 8 March. Cutting starts the next day.", "8 March", "9 March", "10 March"),
            choice("handover", "Earliest feasible handover if inspection passes", "15 March",
                   "Cutting starts 9 March, earliest inspection is 14 March, and handover is 15 March.", "12 March", "14 March", "15 March"),
            choice("follow_up", "What should the merchandiser record now?", "Original commitment, revised forecast and follow-up",
                   "Keep the original commitment and record the forecast separately. Request buyer alignment with evidence.",
                   "Mark 12 March confirmed", "Change the original commitment to 15 March", "Original commitment, revised forecast and follow-up"),
        ],
    ),
    "shipping": (
        "Shipment release · LAB-PO-7805",
        [("Buyer PO", "1,200 pieces"), ("Packed", "20 cartons × 60 pieces"),
         ("QA", "19 cartons cleared. Carton C-020 contains 60 pieces on QA hold."),
         ("Commercial", "Packing list and invoice show 1,200 pieces. Buyer has not approved a partial shipment."),
         ("Release rule", "A partial shipment requires buyer approval, QA clearance for the shipment scope and matching revised documents.")],
        [
            choice("eligible", "How many packed pieces are QA-cleared?", "1,140", "19 cleared cartons × 60 pieces = 1,140.", "1,080", "1,140", "1,200"),
            choice("release", "What can ship now?", "Hold shipment pending clearance or approved partial",
                   "The full scope is blocked by QA, and there is no buyer approval for a partial.", "Ship all 20 cartons", "Ship 19 cartons now", "Hold shipment pending clearance or approved partial"),
            choice("docs", "Buyer approves a 19-carton partial. What must be done before release?",
                   "Match packing list, invoice and approved scope; keep C-020 on hold",
                   "Use 19 cleared cartons and 1,140 pieces on both documents. Keep the affected carton blocked.",
                   "Keep both documents at 1,200 pieces", "Match packing list, invoice and approved scope; keep C-020 on hold", "Include C-020 to match the original PO"),
        ],
    ),
}

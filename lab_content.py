"""Versioned, fictional costing briefs and exercises for MerchPilot Lab."""

CORE = ("fabric", "order_fabric", "unit_cost", "fob")

FIELDS = {
    "fabric": ("Body fabric", "kg/pc", ".0001", "Net body fabric kg/pc-এ এনে একবার wastage যোগ করো।"),
    "order_fabric": ("Order body fabric", "kg", ".01", "Gross body fabric kg/pc-কে অর্ডারের পিস সংখ্যা দিয়ে গুণ করো।"),
    "unit_cost": ("Total unit cost", "USD/pc", ".0001", "সব BOM row, CM, print, overhead, seller-side cost ও per-piece setup যোগ করো।"),
    "fob": ("Target FOB", "USD/pc", ".0001", "Unit cost-কে ১ থেকে commission ও target margin (দশমিকে) বাদ দিয়ে পাওয়া সংখ্যায় ভাগ করো।"),
    "net_fabric": ("Net body fabric", "kg/pc", ".0001", "kg/dozen হলে ১২ দিয়ে ভাগ করো। g/pc হলে ১,০০০ দিয়ে ভাগ করো।"),
    "trim_cost": ("First extra trim cost", "USD/pc", ".0001", "প্রতি পোশাকের প্রথম extra trim-এর পরিমাণ × প্রতি trim-এর দাম।"),
    "setup_cost": ("Setup allocation", "USD/pc", ".0001", "এককালীন setup cost অর্ডারের মোট পিস দিয়ে ভাগ করো।"),
    "break_even": ("Break-even FOB", "USD/pc", ".0001", "Unit cost ÷ (১ − commission)। Break-even-এ profit শূন্য।"),
    "material_cost": ("BOM material total", "USD/pc", ".0001", "সব fabric ও trim row যোগ করো। CM, print ও overhead আলাদা থাকবে।"),
}

STYLES = {
    "tshirt": {
        "title": "T-shirt", "style": "Basic crew-neck T-shirt", "po": "LAB-PO-7801",
        "secondary": "Collar rib", "packaging": "Polybag", "trims": {},
        "brief": "Basic crew-neck, single jersey body, rib neck এবং individual polybag।",
    },
    "polo": {
        "title": "Polo", "style": "Printed piqué Polo", "po": "LAB-PO-7802",
        "secondary": "Collar rib", "packaging": "Packing allowance", "trims": {"buttons": "Buttons", "interlining": "Placket interlining"},
        "brief": "Piqué body, rib collar, তিনটি button, placket interlining এবং chest print।",
    },
    "hoodie": {
        "title": "Hoodie", "style": "Zip-front fleece Hoodie", "po": "LAB-PO-7803",
        "secondary": "Cuff and hem rib", "packaging": "Polybag", "trims": {"zipper": "Zipper", "drawcord": "Drawcord"},
        "brief": "Body fleece-এর consumption-এ unlined hood অন্তর্ভুক্ত। Cuff rib, zipper, drawcord ও এককালীন print setup-এর হিসাব আলাদা।",
    },
}

STYLE_INPUTS = {
    "tshirt": {},
    "polo": {
        "rib": {"net": "12", "unit": "g/pc", "waste": "0", "rate": "5.00"},
        "label": {"net": "2", "rate": "0.025"}, "packaging": {"net": "1", "rate": "0.12"},
        "extras": {"buttons": {"net": "3", "rate": "0.05"}, "interlining": {"net": "1", "rate": "0.08"}},
        "cm": "0.62", "printing": "0.18", "overhead": "0.21", "seller_cost": "0.05", "offer": "2.85",
    },
    "hoodie": {
        "quantity": 800, "body": {"net": "520", "unit": "g/pc", "waste": "6", "rate": "5.20"},
        "rib": {"net": "42", "unit": "g/pc", "waste": "5", "rate": "5.50"},
        "label": {"net": "2", "rate": "0.035"}, "packaging": {"net": "1", "rate": "0.10"},
        "extras": {"zipper": {"net": "1", "rate": "0.42"}, "drawcord": {"net": "1", "rate": "0.18"}},
        "cm": "1.15", "printing": "0.22", "overhead": "0.27", "seller_cost": "0.08",
        "setup": "72", "offer": "6.30",
    },
}

DRILLS = {
    "dozen-conversion": ("tshirt", "kg/dozen conversion", "Net body fabric প্রতি পিসে kg-এ বের করো।", "net_fabric"),
    "grams-conversion": ("hoodie", "Grams to kilograms", "Body fleece-এর net grams প্রতি পিসে kg-এ লেখো।", "net_fabric"),
    "fabric-waste": ("polo", "Add fabric wastage", "Net থেকে wastage-সহ gross body fabric বের করো।", "fabric"),
    "order-consumption": ("tshirt", "Order fabric requirement", "পুরো order-এর gross body fabric kg-এ বের করো।", "order_fabric"),
    "button-cost": ("polo", "Button cost", "প্রতি Polo-তে কয়টি button ও প্রতি button-এর দাম দেখে cost বের করো।", "trim_cost"),
    "setup-allocation": ("hoodie", "Print setup allocation", "এককালীন print setup প্রতি Hoodie-তে কত পড়ে হিসাব করো।", "setup_cost"),
    "full-unit-cost": ("hoodie", "Full unit cost", "BOM ও processing থেকে এক পিস Hoodie-এর মোট cost বের করো।", "unit_cost"),
    "break-even": ("polo", "Break-even quote", "Commission অন্তর্ভুক্ত করে শূন্য profit-এর quote বের করো।", "break_even"),
    "target-fob": ("tshirt", "Target FOB quote", "Commission ও target margin রেখে একটি FOB quote বের করো।", "fob"),
}

CAPSTONE = "buyer-negotiation"


def activity(slug):
    if slug in STYLES:
        style, kind, fields = slug, "case", CORE
        title, prompt = STYLES[style]["title"], STYLES[style]["brief"]
    elif slug == CAPSTONE:
        style, kind, fields = "polo", "capstone", ("material_cost", *CORE)
        title = "Buyer negotiation"
        prompt = "Buyer target ও কম quantity-এর অনুরোধ দেখে quote দাও। Supplier MOQ এবং margin দুটোই বিবেচনা করো।"
    else:
        style, title, prompt, field = DRILLS[slug]
        kind, fields = "drill", (field,)
    data = STYLES[style]
    return {
        **data, "slug": slug, "style_id": style, "kind": kind, "title": title, "prompt": prompt,
        "po": "LAB-PO-7804" if slug == CAPSTONE else data["po"],
        "fields": [{"key": key, "label": FIELDS[key][0], "unit": FIELDS[key][1],
                    "places": 2 if FIELDS[key][2] == ".01" else 4} for key in fields],
    }

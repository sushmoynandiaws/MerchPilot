"""Original teaching examples. Input letters come first, then one letter per result.
Rules: n = whole, z = allow zero, p = at most 100, l = below 100.
"""
FABRIC = ("Fabric", "কাপড়")
YARN = ("Yarn", "সুতা")
CUT = ("Cutting", "কাটিং")
SEW = ("Production", "উৎপাদন")
FINISH = ("Dyeing & finishing", "ডাইং ও ফিনিশিং")
QA = ("Quality", "মান নিয়ন্ত্রণ")
COST = ("Costing", "কস্টিং")
SHIP = ("Shipping", "শিপমেন্ট")

QTY = ("Order quantity", "অর্ডারের পরিমাণ", "pcs", 1200, "n")
GSM = ("Fabric GSM", "কাপড়ের জিএসএম", "g/m²", 180)
WIDTH = ("Usable width", "ব্যবহারযোগ্য প্রস্থ", "cm", 150)
LOSS = ("Input loss", "ইনপুট থেকে ক্ষতি", "%", 5, "zl")
WASTE = ("Waste add-on", "অতিরিক্ত অপচয়", "%", 5, "zp")
EFF = ("Efficiency", "দক্ষতা", "%", 75, "p")
SMV = ("Standard time", "প্রমিত সময়", "min/pc", 12)
STAFF = ("Operators", "অপারেটর", "people", 24, "n")
SHIFT = ("Net shift time", "শিফটের কার্যসময়", "min", 480)
CHECKED = ("Inspected pieces", "পরীক্ষিত পিস", "pcs", 200, "n")
DRY = ("Dry fabric", "শুকনো কাপড়", "kg", 300)
LIQUOR = ("Liquor per kg", "প্রতি কেজিতে তরল", "L/kg", 8)
FOB = ("FOB price", "এফওবি মূল্য", "USD/pc", 7)
UNIT = ("Unit cost", "একক খরচ", "USD/pc", 5.94)
COMM = ("Sales commission", "বিক্রয় কমিশন", "%", 3, "zl")
MARGIN = ("Target margin", "লক্ষ্য মার্জিন", "%", 12, "zl")
PACK = ("Pieces per carton", "প্রতি কার্টনে পিস", "pcs", 60, "n")
BOX = [("Length", "দৈর্ঘ্য", "cm", 60), ("Width", "প্রস্থ", "cm", 40), ("Height", "উচ্চতা", "cm", 35)]
COUNT = ("Cotton count", "কটন কাউন্ট", "Ne", 36)
CATALOG = {}


def add(group, slug, title, bn, en_note, bn_note, inputs, steps, *, rule="", digits=4):
    assert slug not in CATALOG
    CATALOG[slug] = {"group": group, "slug": slug, "title": (title, bn), "note": (en_note, bn_note),
                         "inputs": inputs, "steps": steps, "rule": rule, "digits": digits}


add(FABRIC, "gsm", "Fabric GSM", "কাপড়ের জিএসএম",
    "Scale the weight of a measured swatch to one square metre. Use the actual cut area.",
    "নমুনার প্রকৃত ক্ষেত্রফল থেকে এক বর্গমিটার কাপড়ের ওজন বের করো।",
    [("Sample weight", "নমুনার ওজন", "g", 1.8), ("Sample area", "নমুনার ক্ষেত্রফল", "cm²", 100)],
    [("Area in square metres", "বর্গমিটারে ক্ষেত্রফল", "m²", "B / 10000"),
     ("Fabric GSM", "কাপড়ের জিএসএম", "g/m²", "A / C")])
add(FABRIC, "roll-weight", "Fabric roll weight", "রোলের ওজন",
    "Calculate cloth weight using flat width. Exclude the tube and wrapping.",
    "খোলা প্রস্থ দিয়ে শুধু কাপড়ের ওজন বের করো। টিউব ও মোড়ক বাদ দাও।",
    [("Length", "দৈর্ঘ্য", "m", 80), WIDTH, GSM],
    [("Roll area", "রোলের ক্ষেত্রফল", "m²", "A * B / 100"),
     ("Net weight", "নিট ওজন", "kg", "D * C / 1000")])
add(FABRIC, "roll-length", "Length from roll weight", "ওজন থেকে রোলের দৈর্ঘ্য",
    "Divide net mass by the mass of one running metre at the measured width.",
    "এক মিটার কাপড়ের ওজন দিয়ে রোলের নিট ওজন ভাগ করো।",
    [("Net mass", "নিট ভর", "kg", 27), WIDTH, GSM],
    [("Mass per metre", "প্রতি মিটারে ভর", "g/m", "B * C / 100"),
     ("Roll length", "রোলের দৈর্ঘ্য", "m", "A * 1000 / D")])
add(FABRIC, "woven-gsm", "Woven GSM estimate", "ওভেন কাপড়ের আনুমানিক জিএসএম",
    "Sum warp and weft mass per square metre. Crimp here is extra yarn length on straight cloth length.",
    "সোজা কাপড়ের চেয়ে সুতার বাড়তি দৈর্ঘ্যকে ক্রিম্প ধরে টানা ও পড়েনের ভর যোগ করো।",
    [("Ends per cm", "প্রতি সেমিতে টানা", "ends/cm", 40), ("Picks per cm", "প্রতি সেমিতে পড়েন", "picks/cm", 30),
     ("Warp linear density", "টানা সুতার টেক্স", "tex", 20), ("Weft linear density", "পড়েন সুতার টেক্স", "tex", 25),
     ("Warp crimp", "টানার ক্রিম্প", "%", 6, "zp"), ("Weft crimp", "পড়েনের ক্রিম্প", "%", 4, "zp")],
    [("Warp mass", "টানার ভর", "g/m²", "A * C * (1 + E / 100) / 10"),
     ("Weft mass", "পড়েনের ভর", "g/m²", "B * D * (1 + F / 100) / 10"),
     ("Estimated GSM", "আনুমানিক জিএসএম", "g/m²", "G + H")])
add(FABRIC, "cover", "Warp cover factor", "টানার কভার ফ্যাক্টর",
    "Use the cotton-count convention for warp cover. This index is not a percentage.",
    "টানার ঘনত্বের সূচক পেতে ইঞ্চিতে টানা ও কটন কাউন্ট ব্যবহার করো। এটি শতকরা হার নয়।",
    [("Ends per inch", "প্রতি ইঞ্চিতে টানা", "EPI", 96), COUNT],
    [("Count root", "কাউন্টের বর্গমূল", "√Ne", "sqrt(B)"), ("Warp cover", "টানার কভার", "index", "A / C")])
add(FABRIC, "knit-gsm", "Knit GSM from loops", "লুপ থেকে নিট জিএসএম",
    "Estimate single jersey mass from measured loop density and average loop length. Assume one yarn per loop.",
    "এক লুপে একটি সুতা ধরে লুপের ঘনত্ব ও গড় দৈর্ঘ্য থেকে সিঙ্গেল জার্সির ভর বের করো।",
    [("Courses per cm", "প্রতি সেমিতে কোর্স", "courses/cm", 20), ("Wales per cm", "প্রতি সেমিতে ওয়েল", "wales/cm", 15),
     ("Loop length", "লুপের দৈর্ঘ্য", "mm", 3), ("Linear density", "সুতার টেক্স", "tex", 20)],
    [("Loops per square metre", "প্রতি বর্গমিটারে লুপ", "loops/m²", "A * B * 10000"),
     ("Yarn length", "সুতার দৈর্ঘ্য", "m/m²", "E * C / 1000"), ("Estimated GSM", "আনুমানিক জিএসএম", "g/m²", "F * D / 1000")])
add(FABRIC, "loom", "Loom output", "তাঁতের উৎপাদন",
    "Assume one pick per revolution. Efficiency discounts stopped time.",
    "প্রতি পাকের জন্য একটি পিক ধরো। দক্ষতা দিয়ে বন্ধ থাকার সময়ের প্রভাব ধরো।",
    [("Loom speed", "তাঁতের গতি", "rpm", 600), SHIFT, EFF, ("Pick density", "পিকের ঘনত্ব", "picks/cm", 24)],
    [("Effective picks", "কার্যকর পিক", "picks", "A * B * C / 100"), ("Woven length", "বোনা দৈর্ঘ্য", "m", "E / (D * 100)")])

add(YARN, "yarn-count", "Cotton count to tex", "কটন কাউন্ট থেকে টেক্স",
    "Convert indirect English cotton count to mass per kilometre using the rounded constant 590.5.",
    "ইংরেজি কটন কাউন্ট থেকে প্রতি কিলোমিটারে ভর পেতে ৫৯০.৫ ধ্রুবক ধরো।",
    [COUNT], [("Grams per metre", "প্রতি মিটারে গ্রাম", "g/m", "0.5905 / A"), ("Linear density", "রৈখিক ঘনত্ব", "tex", "B * 1000")])
add(YARN, "denier", "Denier from a sample", "নমুনা থেকে ডেনিয়ার",
    "Denier is the mass in grams of 9,000 metres of yarn. Start with a weighed length.",
    "নির্দিষ্ট দৈর্ঘ্যের ওজন থেকে ৯,০০০ মিটার সুতার গ্রাম বের করলেই ডেনিয়ার পাওয়া যায়।",
    [("Mass", "ভর", "g", 2.5), ("Sample length", "নমুনার দৈর্ঘ্য", "m", 150)],
    [("Grams per km", "প্রতি কিমিতে গ্রাম", "tex", "A * 1000 / B"), ("Denier", "ডেনিয়ার", "den", "C * 9")])
add(YARN, "ply", "Two-ply resultant count", "দুই প্লাই সুতার কাউন্ট",
    "Combine two cotton yarns of equal length. Ignore twist contraction.",
    "সমান দৈর্ঘ্যের দুই কটন সুতা এক করো। পাকের ফলে সংকোচন এখানে বাদ।",
    [("First yarn", "প্রথম সুতা", "Ne", 30), ("Second yarn", "দ্বিতীয় সুতা", "Ne", 60)],
    [("Combined reciprocal", "বিপরীত মানের যোগফল", "1/Ne", "1 / A + 1 / B"), ("Resultant count", "ফলিত কাউন্ট", "Ne", "1 / C")])
add(YARN, "twist", "Yarn twist", "সুতার পাক",
    "Use the English cotton twist multiplier to calculate turns per inch, then per metre.",
    "ইংরেজি কটন টুইস্ট মাল্টিপ্লায়ার দিয়ে প্রতি ইঞ্চির পাক থেকে প্রতি মিটারের পাক বের করো।",
    [COUNT, ("Twist multiplier", "টুইস্ট মাল্টিপ্লায়ার", "TM", 4)],
    [("Turns per inch", "প্রতি ইঞ্চির পাক", "TPI", "B * sqrt(A)"), ("Turns per metre", "প্রতি মিটারের পাক", "TPM", "C * 100 / 2.54")])
add(YARN, "draft", "Spinning draft", "স্পিনিং ড্রাফট",
    "Compare total feed linear density with delivery density in the same unit, ignoring waste.",
    "অপচয় বাদ দিয়ে একই এককে মোট ফিড ও আউটপুটের রৈখিক ঘনত্বের অনুপাত নাও।",
    [("Each feed", "প্রতি ফিড", "tex", 600), ("Feed ends", "ফিড সংখ্যা", "ends", 2, "n"), ("Output", "আউটপুট", "tex", 24)],
    [("Total feed", "মোট ফিড", "tex", "A * B"), ("Draft ratio", "ড্রাফট অনুপাত", "×", "D / C")])
add(YARN, "regain", "Moisture regain", "আর্দ্রতা রিগেইন",
    "Express the mass of moisture as a percentage of oven-dry mass.",
    "ওভেনে শুকনো ভরের তুলনায় আর্দ্রতার ভর শতকরায় প্রকাশ করো।",
    [("Conditioned mass", "আর্দ্র নমুনার ভর", "g", 108.5), ("Oven-dry mass", "শুকনো ভর", "g", 100)],
    [("Water mass", "পানির ভর", "g", "A - B"), ("Regain", "রিগেইন", "%", "C * 100 / B")], rule="B<=A")
add(YARN, "yarn-booking", "Yarn cone booking", "সুতার কোন বুকিং",
    "Allow for loss on purchased yarn and round up to whole cones.",
    "কেনা সুতার ওপর ক্ষতি ধরে পরবর্তী পূর্ণ কোন পর্যন্ত বুকিং করো।",
    [("Net requirement", "নিট প্রয়োজন", "kg", 380), LOSS, ("Cone weight", "কোনের ওজন", "kg", 1.25)],
    [("Gross yarn", "মোট সুতা", "kg", "A / (1 - B / 100)"), ("Cones to book", "প্রয়োজনীয় কোন", "cones", "ceil(D / C)")], digits=0)

add(CUT, "marker", "Marker consumption", "মার্কার থেকে কাপড়ের খরচ",
    "Add the two end allowances once per lay, then divide by complete sets in the marker.",
    "এক লেয়ারের দুই প্রান্তের মোট বাড়তি দৈর্ঘ্য একবার যোগ করে পূর্ণ পোশাকের সংখ্যা দিয়ে ভাগ করো।",
    [("Marker length", "মার্কারের দৈর্ঘ্য", "m", 6.4), ("Total end allowance", "দুই প্রান্তে বাড়তি", "cm", 4, "z"),
     ("Garments in marker", "মার্কারে পোশাক", "pcs", 8, "n"), WASTE],
    [("Lay length", "লে দৈর্ঘ্য", "m", "A + B / 100"), ("Gross consumption", "মোট খরচ", "m/pc", "E / C * (1 + D / 100)")])
add(CUT, "knit-consumption", "Knit consumption per dozen", "প্রতি ডজনে নিট কাপড়",
    "Use all panels for one garment including seam allowance. Add cutting waste once.",
    "সেলাই ভাতাসহ এক পোশাকের সব প্যানেলের ক্ষেত্রফল নাও। কাটিং অপচয় একবার যোগ করো।",
    [("Total panel area", "প্যানেলের ক্ষেত্রফল", "m²/pc", 1.2), GSM, WASTE],
    [("Net weight", "নিট ওজন", "kg/pc", "A * B / 1000"), ("Gross per dozen", "ডজনে মোট", "kg/dozen", "D * 12 * (1 + C / 100)")])
add(CUT, "woven-consumption", "Woven consumption", "ওভেন কাপড়ের খরচ",
    "Use panel area and usable fabric width. Marker efficiency already includes gaps between pieces.",
    "প্যানেল ও ব্যবহারযোগ্য প্রস্থ ধরো। পিসের মাঝের ফাঁকা স্থান মার্কার দক্ষতায় ধরা আছে।",
    [("Panel area", "প্যানেলের ক্ষেত্রফল", "m²/pc", 1.62), WIDTH, ("Marker efficiency", "মার্কার দক্ষতা", "%", 80, "p")],
    [("Marker length per piece", "প্রতি পিসে মার্কার", "m/pc", "A / (B / 100 * C / 100)"), ("Yards per piece", "প্রতি পিসে গজ", "yd/pc", "D / 0.9144")])
add(CUT, "marker-efficiency", "Marker efficiency", "মার্কারের দক্ষতা",
    "Compare the area of all patterns to the total rectangular marker area.",
    "সব প্যাটার্নের দখল করা ক্ষেত্রফলকে মোট মার্কার ক্ষেত্রফলের সঙ্গে তুলনা করো।",
    [("Pattern area", "প্যাটার্নের ক্ষেত্রফল", "m²", 9), ("Marker length", "মার্কার দৈর্ঘ্য", "m", 8), WIDTH],
    [("Marker area", "মার্কার ক্ষেত্রফল", "m²", "B * C / 100"), ("Efficiency", "দক্ষতা", "%", "A * 100 / D")], rule="A<=D")
add(CUT, "lays", "Cutting lay plan", "কাটিং লে পরিকল্পনা",
    "Use one size ratio throughout. Round up plies and lays so the final lay may be shorter in height.",
    "একই সাইজ অনুপাত ধরে প্লাই ও লে পূর্ণ সংখ্যায় বাড়াও। শেষ লেয়ের উচ্চতা কম হতে পারে।",
    [QTY, ("Pieces per ply", "প্রতি প্লাইয়ে পিস", "pcs", 8, "n"), ("Ply limit", "প্লাই সীমা", "plies", 60, "n")],
    [("Required plies", "প্রয়োজনীয় প্লাই", "plies", "ceil(A / B)"), ("Total lays", "মোট লে", "lays", "ceil(D / C)")], digits=0)
add(CUT, "thread", "Sewing thread requirement", "সেলাই সুতার প্রয়োজন",
    "Apply your measured total thread-to-seam ratio for one stitch type, including all thread paths.",
    "এক ধরনের স্টিচে সব সুতা মিলিয়ে মাপা সুতা ও সিমের অনুপাত নাও।",
    [("Seam length", "সিমের দৈর্ঘ্য", "m/pc", 4.5), ("Thread per seam metre", "প্রতি মিটার সিমে সুতা", "m/m", 5.5), WASTE, QTY],
    [("Net thread", "নিট সুতা", "m/pc", "A * B"), ("Order thread", "অর্ডারের সুতা", "m", "E * D * (1 + C / 100)")])
add(CUT, "cut-quantity", "Cut quantity for rejects", "বাতিল ধরে কাটিং পরিমাণ",
    "Treat rejected pieces as a share of the cut quantity. Round the cut requirement up.",
    "বাতিল পিসকে মোট কাটা পিসের অংশ ধরে প্রয়োজনীয় পূর্ণ পিস বের করো।",
    [QTY, ("Reject rate", "বাতিলের হার", "%", 4, "zl")],
    [("Expected yield", "ব্যবহারযোগ্য হার", "%", "100 - B"), ("Cut quantity", "কাটিং পরিমাণ", "pcs", "ceil(A * 100 / C)")], digits=0)

add(SEW, "smv", "SMV from time study", "সময় পর্যবেক্ষণ থেকে এসএমভি",
    "Adjust average seconds per piece for operator rating. Add the allowance on basic time.",
    "প্রতি পিসের গড় সময়কে রেটিং দিয়ে সংশোধন করে মূল সময়ের ওপর ভাতা যোগ করো।",
    [("Observed time", "পর্যবেক্ষিত সময়", "s/pc", 30), ("Performance rating", "কাজের রেটিং", "%", 90),
     ("Time allowance", "সময় ভাতা", "%", 15, "zp")],
    [("Basic time", "মূল সময়", "min/pc", "A * B / 6000"), ("Standard minute value", "প্রমিত সময়", "min/pc", "D * (1 + C / 100)")])
add(SEW, "line-efficiency", "Line efficiency", "লাইনের দক্ষতা",
    "Divide earned standard minutes for good pieces by total operator minutes worked.",
    "ভালো পিসের অর্জিত প্রমিত মিনিটকে সব অপারেটরের মোট কর্মমিনিট দিয়ে ভাগ করো।",
    [("Good output", "ভালো পিস", "pcs", 720, "nz"), SMV, STAFF, SHIFT],
    [("Earned minutes", "অর্জিত মিনিট", "min", "A * B"), ("Available minutes", "মোট মিনিট", "min", "C * D"),
     ("Line efficiency", "লাইনের দক্ষতা", "%", "E * 100 / F")])
add(SEW, "hourly-target", "Hourly line target", "ঘণ্টায় লাইনের লক্ষ্য",
    "Calculate complete pieces per hour at the planned efficiency, without an extra downtime deduction.",
    "পরিকল্পিত দক্ষতায় প্রতি ঘণ্টায় সম্পূর্ণ পিস বের করো। বন্ধ সময় দ্বিতীয়বার বাদ দিও না।",
    [STAFF, EFF, SMV], [("Effective minutes", "কার্যকর মিনিট", "min/h", "A * 60 * B / 100"),
                       ("Hourly target", "ঘণ্টার লক্ষ্য", "pcs/h", "floor(D / C)")], digits=0)
add(SEW, "capacity", "Shift capacity", "শিফটের ধারণক্ষমতা",
    "Estimate whole pieces for a balanced line using net shift time per operator.",
    "সুষম লাইনে প্রতি অপারেটরের কার্যসময় ধরে এক শিফটের পূর্ণ পিস হিসাব করো।",
    [STAFF, SHIFT, EFF, SMV], [("Effective minutes", "কার্যকর মিনিট", "min", "A * B * C / 100"),
                              ("Shift output", "শিফটের উৎপাদন", "pcs", "floor(E / D)")], digits=0)
add(SEW, "staffing", "Operators required", "প্রয়োজনীয় অপারেটর",
    "Compare required work minutes with effective time per operator for a single shift.",
    "এক শিফটে কাজের প্রয়োজনীয় মিনিটকে একজনের কার্যকর সময় দিয়ে ভাগ করো।",
    [QTY, SMV, SHIFT, EFF], [("Work content", "মোট কাজ", "min", "A * B"),
                             ("Operators required", "প্রয়োজনীয় অপারেটর", "people", "ceil(E * 100 / C / D)")], digits=0)
add(SEW, "line-balance", "Line balance efficiency", "লাইন ব্যালান্সের দক্ষতা",
    "Use sequential single-operator stations. The longest station time sets the cycle.",
    "প্রতি স্টেশনে একজন অপারেটর ধরো। ধীরতম স্টেশনের সময়ই সাইকেল টাইম।",
    [("Total work per piece", "পিসে মোট কাজ", "s", 480), ("Stations", "স্টেশন", "count", 10, "n"),
     ("Bottleneck cycle", "ধীরতম সাইকেল", "s", 60)],
    [("Time budget", "মোট উপলব্ধ সময়", "s", "B * C"), ("Balance efficiency", "ব্যালান্স দক্ষতা", "%", "A * 100 / D")], rule="C<=A<=D")
add(SEW, "downtime", "Downtime loss", "বন্ধ সময়ে ক্ষতি",
    "Estimate lost output when the whole line stops. Use the normal running efficiency.",
    "পুরো লাইন বন্ধ হলে স্বাভাবিক দক্ষতা ধরে সম্ভাব্য উৎপাদন ক্ষতি বের করো।",
    [("Stop duration", "বন্ধ সময়", "min", 35, "z"), STAFF, EFF, SMV],
    [("Lost labour", "হারানো কর্মসময়", "min", "A * B"), ("Lost output equivalent", "সমতুল্য হারানো পিস", "pcs", "E * C / (100 * D)")])

add(FINISH, "liquor", "Dye bath volume", "ডাই বাথের আয়তন",
    "Multiply dry load by litres per kilogram. Subtract water already carried in with wet goods.",
    "শুকনো ওজনকে প্রতি কেজির তরল দিয়ে গুণ করে ভেজা কাপড়ে থাকা পানি বাদ দাও।",
    [DRY, LIQUOR, ("Water carried in", "কাপড়ে থাকা পানি", "L", 120, "z")],
    [("Total bath", "মোট তরল", "L", "A * B"), ("Water to add", "যোগ করার পানি", "L", "D - C")], rule="C<=D")
add(FINISH, "dye", "Dye weight on fibre", "ফাইবারের ওজনে রং",
    "Apply the specified percentage to dry fibre weight. The example is an arithmetic exercise.",
    "শুকনো ফাইবারের ওজনে দেওয়া শতাংশ প্রয়োগ করো। এটি হিসাবের অনুশীলন।",
    [DRY, ("Recipe share", "রেসিপির হার", "% owf", 2.5, "p")],
    [("One percent of load", "ওজনের এক শতাংশ", "kg", "A / 100"), ("Dye mass", "রঙের ভর", "kg", "C * B")])
add(FINISH, "bath-dose", "Bath dosage", "বাথে উপাদানের পরিমাণ",
    "Use the specified grams per litre of bath, independent of fibre percentage.",
    "ফাইবারের শতকরা হারের বদলে প্রতি লিটার তরলে নির্ধারিত গ্রাম নাও।",
    [DRY, LIQUOR, ("Concentration", "ঘনত্ব", "g/L", 12)],
    [("Bath volume", "তরলের আয়তন", "L", "A * B"), ("Required mass", "প্রয়োজনীয় ভর", "kg", "D * C / 1000")])
add(FINISH, "pickup", "Padding wet pick-up", "প্যাডিংয়ে তরল ধারণ",
    "Express retained liquid as a percentage of dry fabric mass after squeezing.",
    "চাপ দেওয়ার পর ধরে রাখা তরলের ভর শুকনো কাপড়ের তুলনায় শতকরায় দেখো।",
    [("Wet sample", "ভেজা নমুনা", "g", 170), ("Dry sample", "শুকনো নমুনা", "g", 100)],
    [("Liquid retained", "ধরে রাখা তরল", "g", "A - B"), ("Wet pick-up", "তরল ধারণ", "%", "C * 100 / B")], rule="B<=A")
add(FINISH, "shrinkage", "Wash shrinkage", "ধোয়ার পর সংকোচন",
    "Measure the same marked length before and after washing. A negative result means growth.",
    "ধোয়ার আগে ও পরে একই দাগের দূরত্ব মাপো। ঋণাত্মক মান মানে দৈর্ঘ্য বেড়েছে।",
    [("Before wash", "ধোয়ার আগে", "cm", 50), ("After wash", "ধোয়ার পরে", "cm", 47)],
    [("Length lost", "দৈর্ঘ্যের হ্রাস", "cm", "A - B"), ("Shrinkage", "সংকোচন", "%", "C * 100 / A")])
add(FINISH, "pattern", "Pattern shrinkage allowance", "প্যাটার্নে সংকোচন ভাতা",
    "Work backwards from the required washed length. Shrinkage is based on the cut length.",
    "ধোয়ার পরের কাঙ্ক্ষিত দৈর্ঘ্য থেকে উল্টো হিসাব করো। সংকোচন কাটার সময়ের দৈর্ঘ্যের ওপর।",
    [("Finished length", "চূড়ান্ত দৈর্ঘ্য", "cm", 72), ("Shrinkage", "সংকোচন", "%", 4, "zl")],
    [("Length retained", "অবশিষ্ট দৈর্ঘ্যের হার", "%", "100 - B"), ("Cut length", "কাটার দৈর্ঘ্য", "cm", "A * 100 / C")])
add(FINISH, "batches", "Wash batches and cost", "ওয়াশ ব্যাচ ও খরচ",
    "Charge every started batch at the full batch rate, even when the final load is small.",
    "শেষ ব্যাচ ছোট হলেও প্রতি শুরু করা ব্যাচের জন্য পুরো চার্জ ধরো।",
    [QTY, ("Batch capacity", "ব্যাচের ক্ষমতা", "pcs", 180, "n"), ("Batch fee", "ব্যাচ খরচ", "USD", 90)],
    [("Batches", "ব্যাচ", "batches", "ceil(A / B)"), ("Wash cost per piece", "পিসে ওয়াশ খরচ", "USD/pc", "D * C / A")])

add(QA, "four-point", "Four-point fabric inspection", "চার পয়েন্টে কাপড় পরীক্ষা",
    "Use total penalty points assigned under the buyer’s rules. Compare the normalized score with their limit.",
    "বায়ারের নিয়মে দেওয়া মোট পেনাল্টি পয়েন্ট নাও। প্রতি ১০০ বর্গগজের স্কোর তাদের সীমার সঙ্গে মেলাও।",
    [("Penalty points", "পেনাল্টি পয়েন্ট", "points", 24, "nz"), ("Inspected length", "পরীক্ষিত দৈর্ঘ্য", "yd", 80),
     ("Cuttable width", "কাটার উপযোগী প্রস্থ", "in", 54)],
    [("Area inspected", "পরীক্ষিত ক্ষেত্রফল", "yd²", "B * C / 36"), ("Points per 100 yd²", "প্রতি ১০০ বর্গগজে পয়েন্ট", "points/100 yd²", "A * 100 / D")])
add(QA, "dhu", "Defects per hundred units", "প্রতি শত পিসে ত্রুটি",
    "Count every defect, including several on one garment. DHU can exceed 100.",
    "এক পোশাকের একাধিক ত্রুটিও আলাদা করে গুনবে। ডিএইচইউ ১০০ ছাড়াতে পারে।",
    [("Total defects", "মোট ত্রুটি", "defects", 18, "nz"), CHECKED],
    [("Defects per unit", "পিসে ত্রুটি", "defects/pc", "A / B"), ("DHU", "ডিএইচইউ", "defects/100 pcs", "C * 100")])
add(QA, "defective", "Defective garment rate", "ত্রুটিযুক্ত পোশাকের হার",
    "Count a faulty garment once regardless of the number of defects on it.",
    "এক পোশাকে যত ত্রুটিই থাকুক, ত্রুটিযুক্ত পিস হিসেবে একবার গুনবে।",
    [("Defective pieces", "ত্রুটিযুক্ত পিস", "pcs", 12, "nz"), CHECKED],
    [("Defective fraction", "ত্রুটিযুক্ত অংশ", "ratio", "A / B"), ("Defective rate", "ত্রুটিযুক্ত পিসের হার", "%", "C * 100")], rule="A<=B")
add(QA, "rft", "Right first time", "প্রথমবারেই পাস",
    "Exclude every piece that fails its first inspection, even if later repaired.",
    "পরে মেরামত হলেও প্রথম পরীক্ষায় ফেল করা সব পিস বাদ দাও।",
    [("First inspection failures", "প্রথমবার ফেল", "pcs", 16, "nz"), CHECKED],
    [("First-pass pieces", "প্রথমবার পাস", "pcs", "B - A"), ("First-pass yield", "প্রথমবারে পাসের হার", "%", "C * 100 / B")], rule="A<=B")
add(QA, "aql", "AQL acceptance check", "এ কিউ এল গ্রহণসীমা যাচাই",
    "Use one defect class and a completed single sample with Re = Ac + 1. Enter the buyer’s sample size and Ac. Negative headroom exceeds Ac. This is not a sampling table or shipment approval.",
    "এক শ্রেণির ত্রুটিতে পূর্ণ একক নমুনা ও Re = Ac + ১ ধরো। বায়ারের নমুনা আকার ও Ac দাও। ঋণাত্মক মান সীমা পেরিয়েছে। এটি নমুনা সারণি বা শিপমেন্ট অনুমোদন নয়।",
    [("Defective units found", "ত্রুটিযুক্ত পিস", "pcs", 8, "nz"), ("Plan sample size", "পরিকল্পিত নমুনা", "pcs", 200, "n"),
     ("Acceptance number", "গ্রহণসীমা", "Ac", 10, "nz")],
    [("Rejection number", "বাতিলের সীমা", "Re", "C + 1"), ("Remaining allowance", "সীমা পর্যন্ত বাকি", "pcs", "D - 1 - A")], rule="A<=B,C<B", digits=0)
add(QA, "rework", "Rework cost", "রিওয়ার্কের খরচ",
    "Combine repair time and replacement materials. Exclude the original manufacturing cost.",
    "মেরামতের সময় ও বদলানো উপকরণের খরচ যোগ করো। মূল উৎপাদন খরচ বাদ দাও।",
    [("Pieces to repair", "মেরামতের পিস", "pcs", 60, "n"), ("Repair time", "মেরামতের সময়", "min/pc", 5),
     ("Labour rate", "শ্রমের হার", "USD/min", 0.08), ("Extra material", "অতিরিক্ত উপকরণ", "USD/pc", 0.1, "z")],
    [("Repair cost per piece", "পিসে মেরামত খরচ", "USD/pc", "B * C + D"), ("Total rework cost", "মোট রিওয়ার্ক খরচ", "USD", "A * E")])
add(QA, "reinspection", "Reinspection balance", "পুনঃপরীক্ষার বাকি পিস",
    "Separate cleared pieces from those still waiting on QC. Do not count rejects as pending.",
    "ছাড়পত্র পাওয়া ও বাতিল পিস আলাদা করো। বাকি পিসগুলোই সিদ্ধান্তের অপেক্ষায়।",
    [("Originally held", "আটকানো পিস", "pcs", 60, "n"), ("Cleared", "ছাড় পাওয়া", "pcs", 48, "nz"), ("Rejected", "বাতিল", "pcs", 2, "nz")],
    [("Decided pieces", "সিদ্ধান্ত হয়েছে", "pcs", "B + C"), ("Pending pieces", "অপেক্ষায় আছে", "pcs", "A - D")], rule="D<=A", digits=0)

add(COST, "fob", "FOB target price", "লক্ষ্য এফওবি মূল্য",
    "Enter all costs per piece before commission. Both commission and profit are percentages of the selling price.",
    "কমিশনের আগের সব খরচ প্রতি পিসে দাও। কমিশন ও মুনাফা দুটোই বিক্রয়মূল্যের শতাংশ।",
    [UNIT, COMM, MARGIN],
    [("Share available for cost", "খরচের জন্য অবশিষ্ট", "%", "100 - B - C"), ("Target FOB", "লক্ষ্য এফওবি", "USD/pc", "A * 100 / D")], rule="0<D")
add(COST, "margin", "Margin after commission", "কমিশনের পর মার্জিন",
    "Deduct commission and unit cost from FOB. Divide by FOB, not by cost. A negative result is a loss.",
    "এফওবি থেকে কমিশন ও খরচ বাদ দিয়ে এফওবি দিয়ে ভাগ করো। ঋণাত্মক ফল লোকসান।",
    [FOB, UNIT, COMM], [("Profit per piece", "পিসে মুনাফা", "USD/pc", "A * (1 - C / 100) - B"),
                        ("Sales margin", "বিক্রয় মার্জিন", "%", "D * 100 / A")])
add(COST, "cpm", "Cost per minute", "প্রতি মিনিটের খরচ",
    "Spread period cost across attended operator minutes. This rate does not include an efficiency adjustment.",
    "পুরো সময়ের খরচকে অপারেটরদের উপস্থিত মিনিটে ভাগ করো। এখানে দক্ষতা সমন্বয় করা হয়নি।",
    [("Period operating cost", "সময়কালের মোট খরচ", "USD", 18000), STAFF, SHIFT, ("Shifts per operator", "প্রতি অপারেটরের শিফট", "shifts", 25, "n")],
    [("Paid minutes", "পরিশোধিত মিনিট", "min", "B * C * D"), ("CPM", "প্রতি মিনিটের খরচ", "USD/min", "A / E")])
add(COST, "cm", "Making cost per piece", "প্রতি পিসের মেকিং খরচ",
    "Convert SMV to attended time using efficiency once. Use a cost rate per attended minute.",
    "দক্ষতা একবার প্রয়োগ করে প্রমিত মিনিট থেকে কাজের সময় বের করো। উপস্থিত মিনিটের খরচ নাও।",
    [SMV, EFF, ("Cost per attended minute", "উপস্থিত মিনিটের খরচ", "USD/min", 0.06)],
    [("Attended time", "প্রয়োজনীয় সময়", "min/pc", "A * 100 / B"), ("Cost of making", "মেকিং খরচ", "USD/pc", "D * C")])
add(COST, "fabric-price", "Finished fabric price", "প্রস্তুত কাপড়ের মূল্য",
    "Charge yarn and knitting per input kg. Add dyeing and finishing charged per output kg after loss.",
    "ইনপুট কেজিতে সুতা ও নিটিং খরচ ধরো। ক্ষতির পর আউটপুট কেজিতে ডাইং ও ফিনিশিং যোগ করো।",
    [("Yarn rate", "সুতার দাম", "USD/kg", 3.1), ("Knitting", "নিটিং", "USD/kg", 0.4, "z"), LOSS, ("Finishing and dyeing", "ফিনিশিং ও ডাইং", "USD/kg", 1.2, "z")],
    [("Input cost per good kg", "ভালো কেজিতে ইনপুট খরচ", "USD/kg", "(A + B) / (1 - C / 100)"),
     ("Finished rate", "প্রস্তুত কাপড়ের দাম", "USD/kg", "E + D")])
add(COST, "target-fabric", "Fabric budget at buyer price", "বায়ারের দামে কাপড়ের বাজেট",
    "Reserve margin and commission, then subtract other costs. A negative budget means the offer cannot cover the target.",
    "মার্জিন ও কমিশন রেখে অন্য খরচ বাদ দাও। ঋণাত্মক বাজেট হলে এই দামে লক্ষ্য পূরণ হবে না।",
    [FOB, COMM, MARGIN, ("Other cost", "অন্যান্য খরচ", "USD/pc", 2, "z"), ("Gross consumption", "মোট খরচ", "kg/pc", 0.4)],
    [("Available cost share", "খরচের অংশ", "%", "100 - B - C"), ("Fabric budget", "কাপড়ের বাজেট", "USD/pc", "A * F / 100 - D"),
     ("Maximum fabric rate", "সর্বোচ্চ দর", "USD/kg", "G / E")], rule="0<F")
add(COST, "print", "Print cost allocation", "প্রিন্ট খরচ বণ্টন",
    "Allocate setup over the order and add the variable cost for every print location.",
    "অর্ডারে সেটআপ খরচ ভাগ করে পোশাকের প্রতিটি প্রিন্ট স্থানের খরচ যোগ করো।",
    [QTY, ("Setup fee", "সেটআপ খরচ", "USD", 90, "z"), ("Print locations", "প্রিন্টের স্থান", "count", 2, "n"), ("Rate per print", "প্রতি প্রিন্টের দর", "USD", 0.12)],
    [("Setup per piece", "পিসে সেটআপ", "USD/pc", "B / A"), ("Print cost", "প্রিন্ট খরচ", "USD/pc", "E + C * D")])

add(SHIP, "cbm", "Carton CBM", "কার্টনের সিবিএম",
    "Use the outside dimensions of identical cartons. Convert cubic centimetres to cubic metres.",
    "একই মাপের কার্টনের বাইরের মাপ নিয়ে ঘন সেন্টিমিটার থেকে ঘনমিটারে রূপান্তর করো।",
    BOX + [("Cartons", "কার্টন", "ctn", 20, "n")],
    [("Single carton volume", "এক কার্টনের আয়তন", "m³", "A * B * C / 1000000"), ("Shipment volume", "চালানের আয়তন", "m³", "E * D")])
add(SHIP, "cartons", "Cartons required", "প্রয়োজনীয় কার্টন",
    "Use a fixed pack ratio. A partly filled final carton still counts as one.",
    "প্রতি কার্টনে একই ধারণক্ষমতা ধরো। আংশিক ভরা শেষ কার্টনও একটিই গুনবে।",
    [("Shipment pieces", "চালানের পিস", "pcs", 1240, "n"), PACK],
    [("Carton equivalents", "সমতুল্য কার্টন", "ctn", "A / B"), ("Cartons needed", "প্রয়োজনীয় কার্টন", "ctn", "ceil(C)")], digits=0)
add(SHIP, "gross-weight", "Shipment gross weight", "চালানের মোট ওজন",
    "Combine packed garment mass with the tare of all outer cartons, including a partial carton.",
    "প্যাক করা পোশাকের সঙ্গে আংশিক ভরাসহ সব বাইরের কার্টনের নিজস্ব ওজন যোগ করো।",
    [QTY, ("Packed piece", "প্যাক করা পিস", "g/pc", 280), PACK, ("Empty carton", "খালি কার্টন", "kg/ctn", 0.75)],
    [("Garment mass", "পোশাকের ওজন", "kg", "A * B / 1000"), ("Gross weight", "মোট ওজন", "kg", "E + ceil(A / C) * D")])
add(SHIP, "air-weight", "Air chargeable weight", "বিমান ভাড়ার ওজন",
    "Compare actual and volumetric weight for one carton using the carrier’s divisor, before carrier rounding.",
    "এক কার্টনের ক্ষেত্রে পরিবহনকারীর ভাজক দিয়ে আয়তনিক ওজন ও প্রকৃত ওজন তুলনা করো। রাউন্ডিং বাদ।",
    BOX + [("Carrier divisor", "ভাজক", "cm³/kg", 6000), ("Gross weight", "মোট ওজন", "kg", 12)],
    [("Volumetric weight", "আয়তনিক ওজন", "kg", "A * B * C / D"), ("Chargeable weight", "ভাড়ার ওজন", "kg", "max(E, F)")])
add(SHIP, "container", "Container carton fit", "কন্টেইনারে কার্টন",
    "Use one fixed orientation and usable inside space. This geometric estimate ignores weight limits and loading gaps.",
    "একই দিকে সাজিয়ে ব্যবহারযোগ্য ভেতরের মাপ নাও। এই জ্যামিতিক হিসাবে ওজনসীমা ও ফাঁক ধরা নেই।",
    BOX + [("Inside length", "ভেতরের দৈর্ঘ্য", "cm", 590), ("Inside width", "ভেতরের প্রস্থ", "cm", 235),
           ("Inside height", "ভেতরের উচ্চতা", "cm", 239)],
    [("Cartons per layer", "প্রতি স্তরে কার্টন", "ctn", "floor(D / A) * floor(E / B)"),
     ("Cartons in load", "মোট কার্টন", "ctn", "G * floor(F / C)")], digits=0)
add(SHIP, "landed", "Landed unit cost", "আমদানির পর একক খরচ",
    "Assume duty on CIF for this exercise. Enter freight, insurance and local costs per piece.",
    "অনুশীলনে সিআইএফ মূল্যে শুল্ক ধরো। ভাড়া, বিমা ও স্থানীয় খরচ পিস হিসেবে দাও।",
    [FOB, ("Freight", "ভাড়া", "USD/pc", 0.25, "z"), ("Insurance", "বিমা", "USD/pc", 0.05, "z"),
     ("Assumed duty", "ধরা শুল্ক", "%", 10, "z"), ("Local cost", "স্থানীয় খরচ", "USD/pc", 0.2, "z")],
    [("CIF value", "সিআইএফ মূল্য", "USD/pc", "A + B + C"), ("Landed cost", "মোট আমদানি খরচ", "USD/pc", "F * (1 + D / 100) + E")])
add(SHIP, "balance", "Partial shipment balance", "আংশিক চালানের বাকি মূল্য",
    "Subtract shipped quantities from the order. Value only the pieces still open at the agreed FOB.",
    "অর্ডার থেকে পাঠানো পিস বাদ দিয়ে সম্মত দামে শুধু বাকি পিসের মূল্য হিসাব করো।",
    [QTY, ("Already shipped", "পাঠানো হয়েছে", "pcs", 1140, "nz"), FOB],
    [("Open quantity", "বাকি পরিমাণ", "pcs", "A - B"), ("Open order value", "বাকি মূল্য", "USD", "D * C")], rule="B<=A", digits=2)

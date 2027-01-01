"""Synthetic single-size cost cards. No rates or specifications from ERP records."""
import itertools
import math
import re
from collections import Counter
from functools import lru_cache

# Each style defines the net cut area (m²) or garment weight (g), SMV, trim kit and price.
# Each route defines material, GSM or usable cm (0 for yarn), rate, waste add-on,
# sewing time multiplier, finishing process and cost per piece.
STYLES = {}


def family(code, group, basis, styles, routes):
    for i, (name, net, minutes, trim, kit) in enumerate(styles, 1):
        for j, (fabric, spec, rate, waste, factor, finish, fee) in enumerate(routes, 1):
            slug = f"{code}{i:02d}-{j}"
            STYLES[slug] = {
                "id": slug, "group": group, "basis": basis, "title": name,
                "fabric": fabric, "trim": trim, "finish": finish,
                "defaults": {
                    "template": slug, "reference": "LAB-" + slug, "quantity": 1200,
                    "net": net, "spec": spec, "marker": 82 if basis == "woven" else 100,
                    "waste": waste, "source": "A", "rate_a": rate, "moq_a": 50,
                    "rate_b": round(rate * .94, 3), "moq_b": 500,
                    "trims": kit, "pack": .12, "smv": round(minutes * factor, 2),
                    "cpm": .065, "efficiency": 75, "finish": fee, "setup": 60,
                    "overhead": .18, "freight": .08, "commission": 3, "margin": 12,
                },
            }


family("KN", "Knitwear", "knit", [
    ("Crew neck T-shirt", 1.18, 8, "Neck rib, tape, labels", .17),
    ("V-neck T-shirt", 1.16, 9.5, "V rib and labels", .19),
    ("Long sleeve T-shirt", 1.53, 11, "Rib cuffs and neckband", .32),
    ("Polo shirt", 1.36, 15, "Collar, placket and buttons", .52),
    ("Raglan baseball tee", 1.43, 12, "Contrast trim and neck tape", .28),
    ("Sleeveless tank top", .86, 6.5, "Armhole binding and label", .14),
    ("Henley shirt", 1.26, 13, "Placket and snap set", .34),
    ("Knit tunic dress", 1.88, 16, "Side tape and belt", .46),
    ("Lounge shorts", 1.02, 11, "Waist elastic and cord", .29),
], [
    ("Combed cotton jersey", 180, 4.2, 5, 1, "Screen print", .18),
    ("Organic cotton pique", 220, 5.5, 6, 1.1, "Chest embroidery", .32),
    ("Cotton elastane rib", 200, 5.1, 7, 1.15, "Heat transfer", .21),
])
family("WV", "Woven", "woven", [
    ("Classic woven shirt", 1.62, 19, "Buttons, lining and collar stays", .42),
    ("Oxford button down shirt", 1.79, 23, "Buttons and collar fusing", .53),
    ("Short sleeve resort shirt", 1.34, 16, "Coconut buttons and label", .38),
    ("Pleated blouse", 1.54, 24, "Pearl buttons and interfacing", .55),
    ("Belted shirt dress", 2.45, 31, "Belt, buckle and buttons", .89),
    ("Chino trousers", 1.93, 27, "Zip, button and pocketing", .74),
    ("Cargo shorts", 1.6, 29, "Snaps, zip and flaps", .91),
    ("A-line skirt", 1.36, 18, "Invisible zip and hook", .39),
    ("Sleeveless jumpsuit", 2.56, 36, "Long zip and belt", .83),
], [
    ("Cotton poplin", 145, 3.2, 3, 1, "Soft wash", .21),
    ("Linen viscose blend", 140, 4.5, 5, 1.12, "Enzyme wash", .45),
    ("Stretch cotton twill", 150, 3.85, 4, 1.08, "Piece dye finish", .32),
])
family("DN", "Denim", "woven", [
    ("Straight leg jeans", 1.96, 28, "Fly, rivets and patch", .95),
    ("Skinny jeans", 1.71, 26, "Zip, rivets and button", .89),
    ("Wide leg jeans", 2.21, 29, "Zip, waist button and patch", 1.02),
    ("Denim trucker jacket", 2.15, 41, "Tack buttons and adjusters", 1.35),
    ("Denim mini skirt", 1.04, 19, "Rivets, zip and patch", .62),
    ("Denim dungarees", 2.64, 42, "Bib buckles and shank buttons", 1.44),
    ("Denim Bermuda shorts", 1.51, 23, "Pocketing, zip and rivets", .78),
    ("Western denim shirt", 1.84, 25, "Metal snaps and interfacing", .91),
    ("Denim pinafore dress", 1.98, 31, "Strap hardware and buttons", 1.08),
], [
    ("10 oz stretch denim", 148, 3.65, 5, 1, "Enzyme wash", .65),
    ("12 oz rigid denim", 150, 4.2, 6, 1.1, "Stone wash", .96),
    ("8 oz cotton denim", 143, 3.05, 4, .95, "Rinse wash", .36),
])
family("SW", "Sweaters", "yarn", [
    ("Crew neck sweater", 380, 21, "Neck reinforcement and label", .18),
    ("V-neck pullover", 350, 22, "Neck tape and label", .15),
    ("Button cardigan", 420, 28, "Buttons and placket tape", .55),
    ("Cable knit sweater", 550, 34, "Shoulder tape and labels", .22),
    ("Sleeveless sweater vest", 270, 16, "Armhole tape and label", .16),
    ("Turtleneck sweater", 470, 24, "Neck support and labels", .21),
    ("Knit poncho", 610, 26, "Fringe and tag", .34),
    ("Half zip sweater", 450, 29, "Quarter zip and guard", .67),
    ("Knitted beanie", 82, 8, "Pom and badge", .17),
], [
    ("Cotton yarn 12 gauge", 0, 5.8, 7, 1, "Linking and wash", .64),
    ("Acrylic yarn 7 gauge", 0, 3.9, 6, .87, "Linking and steam", .48),
    ("Merino blend yarn 10 gauge", 0, 12, 8, 1.23, "Linking and blocking", .86),
])
family("SP", "Sportswear", "knit", [
    ("Training jersey", 1.21, 9.5, "Neckband and heat label", .2),
    ("Running singlet", .78, 7, "Reflective tape and binding", .31),
    ("Compression leggings", 1.17, 16, "Wide elastic and gusset", .49),
    ("Cycling jersey", 1.28, 22, "Zip, elastic grip and tape", 1.06),
    ("Track pants", 1.62, 20, "Zip pockets and elastic", .85),
    ("Yoga tank", .83, 10, "Binding and elastic", .33),
    ("Sports bra", .61, 17, "Band, pads and straps", .96),
    ("Tennis skort", 1.14, 19, "Elastic and liner", .59),
    ("Rugby polo", 1.39, 17, "Placket and collar", .61),
], [
    ("Polyester stretch mesh", 165, 4.55, 6, 1, "Sublimation", .66),
    ("Recycled stretch interlock", 195, 5.6, 5, 1.08, "Transfer logo", .26),
    ("Nylon spandex jersey", 225, 7.2, 8, 1.15, "Reflective print", .44),
])
family("FL", "Fleece & outerwear", "knit", [
    ("Pullover hoodie", 2.08, 21, "Rib, eyelets and drawcord", .76),
    ("Full zip hoodie", 2.14, 26, "Zip, eyelets, rib and cord", 1.17),
    ("Crew sweatshirt", 1.65, 15, "Neck, cuff and waist rib", .52),
    ("Fleece joggers", 1.72, 18, "Elastic, cord and cuffs", .59),
    ("Half zip fleece", 1.89, 20, "Half zip and chin guard", .65),
    ("Fleece gilet", 1.28, 18, "Centre zip and binding", .75),
    ("Bomber jacket", 2.02, 32, "Zip, pocketing and rib", 1.53),
    ("Cropped sweatshirt", 1.29, 13, "Cuff rib and tape", .42),
    ("Hooded robe", 3.02, 30, "Belt and hanger loop", .5),
], [
    ("Cotton French terry", 280, 4.8, 6, 1, "Water print", .33),
    ("Brushed poly cotton fleece", 320, 4.45, 7, 1.1, "Applique", .53),
    ("Recycled polyester fleece", 300, 5.25, 6, 1.06, "Embroidered badge", .41),
])
family("KD", "Kidswear", "knit", [
    ("Baby bodysuit", .51, 11, "Snap set and binding", .32),
    ("Infant sleepsuit", .86, 16, "Guarded zip and cuff", .43),
    ("Kids T-shirt", .66, 6.5, "Neck rib and label", .13),
    ("Toddler leggings", .58, 8, "Waist elastic", .11),
    ("Kids nightdress", 1.05, 12, "Binding and tape", .18),
    ("Baby bib", .18, 4, "Binding and snap", .09),
    ("Kids pyjama set", 1.25, 17, "Cuffs and waist elastic", .31),
    ("School polo", .85, 12, "Collar and buttons", .32),
    ("Baby romper", .7, 13, "Snaps and neck tape", .28),
], [
    ("Soft cotton jersey", 155, 4.6, 5, 1, "Soft wash", .09),
    ("Organic cotton interlock", 195, 5.7, 6, 1.12, "Water print", .19),
    ("Stretch bamboo blend", 180, 6.1, 7, 1.08, "Heat label", .08),
])
family("WK", "Workwear", "woven", [
    ("Chef coat", 2.1, 30, "Double buttons and tape", .88),
    ("Workshop coverall", 3.54, 55, "Zip, elastic and snaps", 1.86),
    ("Utility vest", 1.43, 27, "Zip and pocket closures", 1.05),
    ("Bib apron", .97, 9, "Straps and buckle", .31),
    ("Scrub top", 1.45, 15, "Neck tape and labels", .17),
    ("Scrub trousers", 1.72, 17, "Elastic and drawcord", .36),
    ("Lab coat", 2.4, 32, "Snaps and pocket trim", .69),
    ("Mechanic cargo pants", 2.1, 36, "Zip and reinforcement kit", 1.2),
    ("Service uniform shirt", 1.67, 22, "Buttons and epaulettes", .62),
], [
    ("Poly cotton drill", 150, 2.6, 4, 1, "Logo embroidery", .26),
    ("Cotton canvas", 144, 3.7, 6, 1.19, "Garment wash", .42),
    ("Recycled polyester twill", 148, 3.1, 5, 1.05, "Transfer badge", .18),
])


# Fit a sparse TF-IDF nearest-neighbour index to Lab styles only.
def features(text):
    text = re.sub(r"\bt[- ]?shirts?\b|\btees?\b|টি[ -]?শার্ট", "tshirt", text.lower())
    for word, english in {"পোলো": "polo", "হুডি": "hoodie", "ডেনিম": "denim", "শার্ট": "shirt",
                          "জিন্স": "jeans", "সোয়েটার": "sweater", "সুয়েটার": "sweater",
                          "ফ্লিস": "fleece", "কটন": "cotton", "জার্সি": "jersey"}.items():
        text = text.replace(word, " " + english + " ")
    words = re.findall("[a-z]+", text)
    return Counter(words + [a + " " + b for a, b in itertools.pairwise(words)])


def normalized(counts, weights):
    v = {k: n * weights[k] for k, n in counts.items() if k in weights}
    length = math.sqrt(sum(x*x for x in v.values())) or 1
    return {k: x / length for k, x in v.items()}


@lru_cache(maxsize=1)
def index():
    docs, freq = {}, Counter()
    for slug, t in STYLES.items():
        title = features(t["title"])
        docs[slug] = title + title + title + features(t["fabric"]) + features(t["finish"]) + features(t["group"])
        freq.update(docs[slug].keys())
    weights = {k: 1 + math.log(len(docs) / n) for k, n in freq.items()}
    return weights, {k: normalized(v, weights) for k, v in docs.items()}


def neighbours(text, gsm):
    weights, vectors = index()
    query = normalized(features(text), weights)
    child = re.search(r"\b(baby|kids?|kidswear|infant|toddler|school|children)\b|শিশু|বাচ্চা", text, re.IGNORECASE)
    ranked = []
    for key, v in vectors.items():
        style = STYLES[key]
        score = sum(query.get(k, 0) * w for k, w in v.items())
        if style["group"] == "Kidswear" and not child:
            score *= .45
        if style["group"] == "Kidswear" and child:
            score *= 1.5
        if score < .08:
            continue
        if gsm and style["basis"] == "knit":
            score *= 1 + .25 / (1 + abs(gsm - style["defaults"]["spec"]) / 15)
        ranked.append((key, score))
    return sorted(ranked, key=lambda pair: -pair[1])[:3]

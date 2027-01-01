import type { Card } from "./library-data";

// Atlas order is fixed. The four pairs are teaching specs, not measured mill samples.
const faces: [string, string, string, string, number, number[][]][] = [
  [
    "Single jersey",
    "Plain face loops with a purl back",
    "T-shirts and base layers",
    "Spirality",
    4.2,
    [
      [32, 140],
      [30, 160],
      [26, 180],
      [24, 200],
    ],
  ],
  [
    "Piqué",
    "Tuck stitches form a small textured repeat",
    "Polo shirts and golf tops",
    "Barré",
    4.7,
    [
      [32, 170],
      [30, 190],
      [26, 210],
      [24, 230],
    ],
  ],
  [
    "1×1 rib",
    "Alternating face and reverse wales",
    "Cuffs and fitted tops",
    "Needle line",
    4.65,
    [
      [32, 170],
      [30, 190],
      [26, 220],
      [24, 250],
    ],
  ],
  [
    "Interlock",
    "Two linked rib structures give two smooth faces",
    "Babywear and double-knit tops",
    "Dropped stitch",
    4.85,
    [
      [40, 160],
      [36, 185],
      [32, 210],
      [30, 240],
    ],
  ],
  [
    "French terry",
    "Face stitches carry loose loops on the reverse",
    "Joggers and sweatshirts",
    "Loop pull",
    4.8,
    [
      [30, 220],
      [26, 250],
      [24, 280],
      [20, 320],
    ],
  ],
  [
    "Brushed fleece",
    "Raised inner yarns form a soft back",
    "Hoodies and winter layers",
    "Pilling",
    5.1,
    [
      [30, 240],
      [26, 280],
      [24, 320],
      [20, 350],
    ],
  ],
  [
    "Waffle knit",
    "Raised stitch grids surround recessed cells",
    "Thermals and lounge tops",
    "Uneven texture",
    4.95,
    [
      [32, 170],
      [30, 200],
      [26, 230],
      [24, 260],
    ],
  ],
  [
    "Pointelle mesh",
    "Openwork loops create a regular eyelet pattern",
    "Ventilated panels and cover-ups",
    "Broken yarn",
    5.25,
    [
      [40, 110],
      [36, 130],
      [32, 150],
      [30, 170],
    ],
  ],
  [
    "Poplin",
    "Plain 1/1 weave with a fine crosswise rib",
    "Business shirts and blouses",
    "Missing pick",
    2.5,
    [
      [60, 90],
      [50, 105],
      [40, 120],
      [32, 145],
    ],
  ],
  [
    "Twill",
    "2/1 warp-faced diagonal repeat",
    "Chinos and uniform trousers",
    "Bow",
    3.0,
    [
      [32, 160],
      [26, 190],
      [20, 230],
      [16, 260],
    ],
  ],
  [
    "Canvas",
    "Dense plain weave with heavier yarns",
    "Aprons and utility jackets",
    "Slub",
    3.6,
    [
      [20, 220],
      [16, 260],
      [12, 300],
      [10, 350],
    ],
  ],
  [
    "Denim",
    "3/1 warp-faced twill with contrasting weft",
    "Jeans and trucker jackets",
    "Skew",
    3.95,
    [
      [16, 245],
      [12, 300],
      [10, 355],
      [8, 410],
    ],
  ],
  [
    "Sateen",
    "Five-end satin weave with long weft floats",
    "Dresses and dress shirts",
    "Snag",
    3.2,
    [
      [60, 105],
      [50, 125],
      [40, 145],
      [32, 165],
    ],
  ],
  [
    "Herringbone",
    "Reversing twill diagonals form chevrons",
    "Overshirts and blazers",
    "Broken end",
    3.65,
    [
      [40, 125],
      [32, 155],
      [24, 195],
      [20, 235],
    ],
  ],
  [
    "Oxford",
    "Basket weave with paired warp ends",
    "Button-down shirts",
    "Reed mark",
    2.9,
    [
      [50, 110],
      [40, 135],
      [32, 155],
      [26, 175],
    ],
  ],
  [
    "Corduroy",
    "Extra weft pile cut into lengthwise cords",
    "Trousers and shackets",
    "Pile streak",
    4.35,
    [
      [24, 210],
      [20, 245],
      [16, 285],
      [12, 335],
    ],
  ],
];
const fibres: [string, string, number, string][] = [
  ["Cotton", "100% combed cotton", 1, "Check dimensional change after laundering."],
  ["Cotton / poly", "60% cotton, 40% polyester", 0.91, "Check shade consistency across both fibres."],
  ["Organic cotton", "100% organic cotton", 1.22, "Request traceability documents before making a claim."],
  ["Cotton / lyocell", "70% cotton, 30% lyocell", 1.29, "Check surface change after wet rubbing."],
  ["Poly / cotton", "65% polyester, 35% cotton", 0.86, "Check heat sensitivity before pressing."],
  ["Cotton / modal", "80% cotton, 20% modal", 1.17, "Check drape and growth after hanging."],
  ["Recycled blend", "75% cotton, 25% recycled polyester", 1.08, "Check recycled content documentation and lot shade."],
  ["Cotton / linen", "85% cotton, 15% linen", 1.34, "Agree a reference sample for natural yarn variation."],
];

export const fabrics: Card[] = [];
// Interleave constructions so a page of results shows different structures.
for (const [blend, [name, composition, factor, check]] of fibres.entries()) {
  for (const weight of [1, 0, 2, 3]) {
    for (const [tile, [face, construction, use, issue, base, weights]] of faces.entries()) {
      const [count, gsm] = weights[weight];
      const knit = tile < 8;
      const rate = (base * factor * (knit ? 1 + (count - weights[1][0]) * 0.006 : gsm / weights[1][1])).toFixed(2);
      const price = "USD " + rate + (knit ? " / kg" : " / m");
      fabrics.push({
        id: `F-${String(tile + 1).padStart(2, "0")}${blend + 1}${weight + 1}`,
        name: face,
        group: knit ? "Knit" : "Woven",
        variant: name + " · " + gsm + " GSM",
        summary: use,
        tile,
        issue,
        gsm,
        material: name,
        facts: {
          Composition: composition,
          Construction: construction,
          "Yarn count": count + " Ne " + (knit ? "(face)" : "(warp)"),
          "Fabric weight": gsm + " g/m²",
          "End use": use,
          "Possible defect": issue,
          "Sample price": price + (knit ? "" : " · 150 cm usable width"),
          "Price source": "MerchPilot Lab training model v1 · 1 Jan 2027",
          "Before sourcing": check,
        },
      });
    }
  }
}

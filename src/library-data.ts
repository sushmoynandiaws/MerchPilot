import { fabrics } from "./library-fabrics";
import { prints, washCards } from "./library-finishes";
import { trims } from "./library-trims";
import { defects } from "./library-defects";

export type Card = {
  id: string;
  name: string;
  group: string;
  variant: string;
  summary: string;
  facts: Record<string, string>;
  tile?: number;
  gsm?: number;
  issue?: string;
  material?: string;
  template?: string;
};
export const sections = {
  fabrics: {
    title: "Fabrics",
    label: "fabric specifications",
    field: "construction",
    guide:
      "Compare the yarn count, fabric weight and intended use. The images illustrate structures. Sample prices use a training model, updated 1 Jan 2027.",
    bn: "সুতার কাউন্ট, প্রতি বর্গমিটারের ওজন ও ব্যবহার মিলিয়ে দেখো। ছবিগুলো উদাহরণ। দামগুলো অনুশীলনের জন্য।",
    tool: "gsm",
  },
  printing: {
    title: "Printing",
    label: "print applications",
    field: "printing method",
    guide:
      "Choose a print method and placement. Check the artwork size and fabric before requesting a strike-off.",
    bn: "কাপড় ও প্রিন্টের জায়গা অনুযায়ী মাপ ঠিক করো। অনুমোদনের জন্য আগে ছোট নমুনা নাও।",
    tool: "print",
  },
  washes: {
    title: "Washes",
    label: "finishing trials",
    field: "finishing method",
    guide:
      "Review the target finish and what to inspect on each denim style. These examples cover sample approval only.",
    bn: "ডেনিমের ফিনিশ ও পোশাকের ধরন দেখে স্যাম্পল যাচাই করো। এখানে শুধু নমুনা অনুমোদনের উদাহরণ আছে।",
    tool: "batches",
  },
  trims: {
    title: "Trims",
    label: "trim specifications",
    field: "trim",
    guide:
      "Match size, application and purchasing unit before adding a trim or accessory to the bill of materials.",
    bn: "BOM তৈরির আগে ট্রিমের মাপ, ব্যবহার আর কেনার একক দেখে নাও।",
    tool: "thread",
  },
  smv: {
    title: "Garment SMV",
    label: "time estimates",
    field: "garment style",
    guide:
      "Standard minute value is the time allowed for one good piece. These estimates use training data from Costing Studio. Check actual times on the line.",
    bn: "একটি ভালো পিস তৈরির নির্ধারিত সময়কে SMV বলে। এগুলো অনুশীলনের হিসাব। লাইনে সময় মেপে যাচাই করো।",
    tool: "smv",
  },
  defects: {
    title: "Defects",
    label: "inspection cases",
    field: "defect",
    guide:
      "Start with what you see. Check the location and likely cause before deciding whether to hold or release a lot.",
    bn: "লক্ষণ ও জায়গা দেখে সম্ভাব্য কারণ যাচাই করো। লট ছাড়ার আগে বায়ারের নিয়ম মিলিয়ে নাও।",
    tool: "dhu",
  },
};
export type Section = keyof typeof sections;
export const groups = Object.keys(sections) as Section[];
// Show one case per topic before repeating the same topic with another application.
export function byTopic(cards: Card[]) {
  const seen = new Map<string, number>();
  return cards
    .map((card) => {
      const rank = seen.get(card.name) ?? 0;
      seen.set(card.name, rank + 1);
      return { card, rank };
    })
    .sort((a, b) => a.rank - b.rank)
    .map((row) => row.card);
}
export const catalog: Record<Section, Card[]> = {
  fabrics,
  printing: byTopic(prints),
  washes: byTopic(washCards),
  trims: byTopic(trims),
  smv: [],
  defects: byTopic(defects),
};

export type StyleCard = {
  id: string;
  title: string;
  group: string;
  fabric: string;
  trim: string;
  finish: string;
  defaults: { smv: number; cpm: number; efficiency: number };
};
export function timeCard({ id, title, group, fabric, trim, finish, defaults }: StyleCard): Card {
  const { smv, cpm, efficiency } = defaults;
  return {
    id: "S-" + id,
    name: title,
    variant: fabric,
    group,
    summary: smv + " min / pc",
    template: id,
    facts: {
      SMV: smv + " min / pc",
      "Trim kit": trim,
      Finishing: finish,
      "Line efficiency": efficiency + "%",
      "Cost per attended minute": "$" + cpm,
      "Making cost": `$${((smv * cpm * 100) / efficiency).toFixed(4)} / pc`,
      "CM calculation": `${smv} × ${cpm} ÷ (${efficiency} / 100)`,
      Source: "MerchPilot Lab · Costing Studio " + id,
    },
  };
}

const aliases: Record<string, string> = {
  কটন: "cotton",
  সুতি: "cotton",
  নিট: "knit",
  ওভেন: "woven",
  ডেনিম: "denim",
  জার্সি: "jersey",
  পিকে: "pique",
  টুইল: "twill",
  পপলিন: "poplin",
  শার্ট: "shirt",
  পোলো: "polo",
  হুডি: "hoodie",
  বোতাম: "button",
  জিপার: "zipper",
  লেবেল: "label",
  সেলাই: "sewing",
  ওয়াশ: "wash",
  ওয়াশ: "wash",
  প্রিন্ট: "print",
  ফ্লিস: "fleece",
  দাগ: "stain",
};
export function normalize(s: string) {
  return s
    .toLowerCase()
    .replace(/[০-৯]/g, (n) => String(n.charCodeAt(0) - 2534))
    .split(/\s+/)
    .map((term) => aliases[term] ?? term)
    .join(" ")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[-/]/g, " ");
}
export function searchable(c: Card) {
  return normalize([c.id, c.name, c.group, c.variant, c.summary, c.template, ...Object.values(c.facts)].join(" "));
}

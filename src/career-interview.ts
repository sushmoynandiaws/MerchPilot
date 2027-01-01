import { catalog, type Card, type Section } from "./library-data";
import { roles, situations, type Role } from "./career-roles";

export type Question = {
  id: string;
  prompt: string;
  answer: string;
  topic: string;
  role: Role;
  kind: string;
  link?: string;
};
export type Numerical = Pick<Question, "id" | "topic" | "prompt" | "answer" | "link">;
const numericalRoles: Record<string, Role> = {
  Quality: "Quality Assurance",
  Production: "Industrial Engineer",
  Shipping: "Commercial Officer",
  Cutting: "Production Officer",
  "Dyeing & finishing": "Production Officer",
  Yarn: "Merchandiser",
  Fabric: "Merchandiser",
  Costing: "ERP Reporting Assistant",
};
export function numericQuestion(q: Numerical): Question {
  return { ...q, role: numericalRoles[q.topic], kind: "Calculation" };
}

const bank: Question[] = [];
const angles = ["What would you do first?", "What evidence would you check?", "How would you follow up?"];
roles.forEach((role, index) => {
  situations[role].forEach(([caseText, ...answers], i) => {
    answers.forEach((answer, j) =>
      bank.push({
        id: `case-${index}-${i}-${j}`,
        role,
        kind: "Scenario",
        prompt: caseText + ". " + angles[j],
        answer,
        topic: ["Decision", "Evidence", "Follow-up"][j],
      }),
    );
  });
});

function lesson(
  section: Section,
  role: Role,
  build: (name: string, f: Card["facts"], card: Card) => [string, string][],
) {
  const seen = new Set<string>();
  for (const c of catalog[section]) {
    if (seen.has(c.name)) continue;
    seen.add(c.name);
    build(c.name, c.facts, c).forEach(([prompt, answer], i) =>
      bank.push({
        id: c.id + "-" + i,
        role,
        kind: "Technical",
        topic: c.group,
        prompt,
        answer,
        link: `/lab/library/#${section}/${c.id}`,
      }),
    );
  }
}
lesson("defects", "Quality Assurance", (name, f) => [
  [`How would you recognise ${name.toLowerCase()} during inspection?`, f["Look for"] + ". " + f["Where to check"]],
  [
    `An inspector reports ${name.toLowerCase()}. What is a possible cause to investigate?`,
    f["Possible cause"] + ". " + f["Follow-up"],
  ],
  [
    `You see this symptom in ${f["Look for"].toLowerCase().includes("seam") ? "a seam" : "a sample"} — ${f["Look for"].toLowerCase()}. What defect would you log?`,
    name + ". " + f["Where to check"],
  ],
  [
    `Which follow-up check would you request for ${name.toLowerCase()} before releasing a lot?`,
    f["Follow-up"] + " " + f.Disposition,
  ],
]);
lesson("trims", "Merchandiser", (name, f) => [
  [`Where would you use a ${name.toLowerCase()} on a garment?`, f.Application + ". " + f["Incoming check"]],
  [
    `What would you inspect when a shipment of ${name.toLowerCase()} arrives?`,
    f["Incoming check"] + " " + f.Approval,
  ],
  [
    `How would you specify a ${name.toLowerCase()} for a trial BOM, including size and purchase unit?`,
    `Example for ${f.Application.toLowerCase()} — ${f["Sample spec"]}. Record each ${f["BOM unit"]} and confirm the supplier's unit.`,
  ],
]);
lesson("printing", "Production Officer", (name, f) => [
  [`What result would you expect from ${name.toLowerCase()}?`, f.Effect + ". " + f["Quality check"]],
  [
    `Suggest a trial fabric for ${name.toLowerCase()} and explain how to secure approval.`,
    f["Test ground"] + ". " + f["Buyer approval"],
  ],
  [
    `How would you inspect a ${name.toLowerCase()} chest graphic after sampling?`,
    f["Quality check"] + " " + f.Placement,
  ],
]);
lesson("washes", "Production Officer", (name, f) => [
  [`What is the goal of ${name.toLowerCase()} on denim?`, f["Finish target"] + ". " + f.Approval],
  [`What is a specific process check after ${name.toLowerCase()}?`, f["Process check"]],
  [
    `A buyer requests ${name.toLowerCase()} on five-pocket jeans. How would you audit the first sample?`,
    f["Garment audit"] + " " + f["Process check"],
  ],
]);
lesson("fabrics", "Industrial Engineer", (name, f) => [
  [`What construction distinguishes ${name.toLowerCase()}?`, f.Construction + "."],
  [
    `Suggest a use for ${name.toLowerCase()} based on its structure.`,
    f.Construction + ". A typical use is " + f["End use"].toLowerCase() + ".",
  ],
  [
    `Give an example of a yarn and weight specification for ${name.toLowerCase()}. Is that a universal standard?`,
    f["Yarn count"] +
      " at " +
      f["Fabric weight"] +
      " is one training example. Confirm the buyer specification before production.",
  ],
  [
    `Which defect would you look for in ${name.toLowerCase()} and how would you verify it?`,
    f["Possible defect"] + ". " + catalog.defects.find((d) => d.name === f["Possible defect"])!.facts["Follow-up"],
  ],
]);
export const questions = bank;

// A browser-only TF-IDF nearest-neighbour model. Fit on the Lab's examples, never on user answers.
const stop = new Set(
  "the a an and or of to from on as it this that is be with would i will my we then for in at before after you what how first should check".split(
    " ",
  ),
);
const synonyms: Record<string, string> = {
  purchase: "po",
  verify: "compare",
  confirm: "approve",
  confirmation: "approve",
  confirmed: "approve",
  approved: "approve",
  approval: "approve",
  hold: "isolate",
  quarantine: "isolate",
  qty: "quantity",
  amount: "quantity",
  discrepancy: "gap",
  difference: "gap",
  mail: "email",
  request: "ask",
  inform: "notify",
  alert: "notify",
  record: "log",
  proof: "evidence",
  colour: "color",
  colourway: "color",
  অর্ডার: "order",
  অনুমোদন: "approve",
  যাচাই: "compare",
  পরিমাণ: "quantity",
  ক্রেতা: "buyer",
  নমুনা: "sample",
  হিসাব: "calculate",
  রেকর্ড: "log",
};
function tokens(text: string) {
  return (text.toLowerCase().match(/[a-z0-9]+|[\u0980-\u09ff]+/g) ?? [])
    .filter((w) => !stop.has(w))
    .map((w) => (Object.hasOwn(synonyms, w) ? synonyms[w] : w.replace(/s$/, "")));
}
const df = new Map<string, number>();
for (const q of bank) for (const word of new Set(tokens(q.answer))) df.set(word, (df.get(word) ?? 0) + 1);
function vector(s: string) {
  const words = [...new Set(tokens(s))];
  const weights = words.map((w) => Math.log(1 + bank.length / (df.get(w) ?? 1)));
  const norm = Math.hypot(...weights) || 1;
  return new Map(words.map((w, i) => [w, weights[i] / norm]));
}
const answers = bank.map((q) => vector(q.answer));
function similarity(a: Map<string, number>, b: Map<string, number>) {
  let score = 0;
  a.forEach((weight, key) => {
    score += weight * (b.get(key) ?? 0);
  });
  return score;
}
export type Turn = { q: Question; text: string; match: number; feedback: string };
export function coach(q: Question, text: string, history: Turn[]) {
  const response = vector(text);
  const expected = vector(q.answer);
  const hits = [...expected.keys()].filter((k) => response.has(k));
  const match = Math.round(100 * similarity(expected, response));
  const feedback =
    hits.length < 2 || match < 20
      ? "Explain the decision using specific evidence from the case. Check the answer guide for the missing steps."
      : match < 48
        ? "You touched on relevant concepts. Explain how you would verify the result and who would act next."
        : "Your answer covers several reference terms. Check the sequence and assumptions against the guide.";
  const focus = q.answer
    .split(/(?<=[.!?])\s+/)
    .sort((a, b) => similarity(vector(a), response) - similarity(vector(b), response))[0];
  const turn = { q, text, match, feedback: match < 48 ? feedback + " Revisit this point — " + focus : feedback };
  const used = new Set([...history.map((t) => t.q.id), q.id]);
  let next: Question | undefined;
  let best = -1;
  bank.forEach((candidate, i) => {
    if (candidate.role !== q.role || used.has(candidate.id)) return;
    const sameCase = candidate.id.split("-").slice(0, -1).join("-") === q.id.split("-").slice(0, -1).join("-");
    const probing = sameCase && match < 40 && q.kind === "Scenario" && candidate.topic === "Evidence";
    const fresh = history.every((t) => t.q.topic !== candidate.topic) && candidate.topic !== q.topic;
    const rank =
      similarity(answers[i], response) +
      0.35 * similarity(answers[i], expected) +
      (probing ? 2 : 0) +
      (fresh ? 0.15 : 0);
    if (rank > best) {
      best = rank;
      next = candidate;
    }
  });
  return { turn, next: next! };
}

export type Values = Record<string, any>;
export type Issue = {
  key: string;
  title: string;
  detail: string;
  category: string;
  owner: string;
  due: string;
  next: string;
  overdue: boolean;
};
export type Doc = {
  kind: string;
  id: number;
  date: string;
  at: string;
  by: string;
  values: Values;
  text: string;
  archived: boolean;
  rejected?: string;
  used?: boolean;
};
export type Line = {
  style: string;
  color: string;
  docs: Doc[];
  confirmed: Values;
  buyer: Values;
  supplier: Values;
  proposed: Values;
  eligible: string[];
  counts: Record<string, number>;
  sample: string;
  nextStages: string[];
  issues: Issue[];
  links: Record<string, Record<string, number>>;
  total: string | null;
  tasks: Values[];
};
export type Order = {
  id: number;
  code: string;
  ref: string;
  owner: string;
  buyer: string;
  factory: string;
  version: number;
  created: string;
  lines: Line[];
};
export type Data = {
  deadlines: number;
  masked: boolean;
  orders: Order[];
  stages: string[];
  today: string;
  partners: { name: string; kind: string; contact: string }[];
  changes: { date: string; id: number; values: Record<string, number> }[];
  role: string;
  labels: Record<string, string>;
};
export type Identity = {
  full: boolean;
  masked: boolean;
  department: string;
  otp: boolean;
  login: string;
  users: Record<string, string>;
  role: string | null;
  demo: boolean;
};
export const roles: Record<string, string> = {
  assistant: "Reporting assistant",
  reviewer: "Merchandiser",
  manager: "Manager",
};
export const fmt = (n: number) => n.toLocaleString("en-US");
export function day(d: string, year = false) {
  return new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: year ? "numeric" : undefined,
    timeZone: "Asia/Dhaka",
  });
}
export function timestamp(d: string) {
  return new Date(d).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Dhaka",
  });
}
export function display(v: any, k: string, obj: Values = {}) {
  if (v == null) return "—";
  if (k === "sizes")
    return Object.entries(v)
      .map(([s, q]) => s + " " + q)
      .join(" · ");
  if (k === "delivery") return (obj.before ? "Before " : "") + day(v, true);
  return typeof v === "number" ? fmt(v) : String(v);
}
export async function api(path: string, body?: unknown, blob = false) {
  let res = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers:
            body instanceof FormData
              ? { "x-merchpilot": "1" }
              : { "x-merchpilot": "1", "Content-Type": "application/json" },
          body: body instanceof FormData ? body : JSON.stringify(body),
        },
  );
  if (!res.ok) {
    if (res.status === 401) location.reload();
    throw Error(
      (await res.json().catch(() => null))?.detail ||
        "Service unavailable. Please retry.",
    );
  }
  return blob ? res.blob() : res.json();
}
export function summary(o: Order) {
  const sum = (key: string) => o.lines.reduce((t, l) => t + l.counts[key], 0);
  const qty = o.lines.reduce((t, l) => t + l.buyer.qty, 0),
    approved = o.lines.reduce((t, l) => t + (l.confirmed.qty || 0), 0),
    packed = sum("Packing"),
    shipped = sum("Shipped");
  const issues = o.lines.flatMap((l) => l.issues);
  const delivery = o.lines
    .map((l) => l.confirmed.delivery || l.buyer.delivery)
    .sort()[0];
  const state = issues.some((i) => i.category === "Conflict")
    ? "Flagged"
    : issues.length
      ? "In review"
      : shipped === qty
        ? "Shipped"
        : sum("Cutting")
          ? "In production"
          : "Sampling";
  return { qty, approved, packed, shipped, delivery, issues, state };
}
export function offset(d: string, n: number) {
  let x = new Date(d + "T12:00:00Z");
  x.setUTCDate(x.getUTCDate() + n);
  return x.toISOString().slice(0, 10);
}

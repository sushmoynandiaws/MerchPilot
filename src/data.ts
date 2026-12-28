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
  factory?: string;
  factory_master?: string;
  poBuyer?: Values;
  allocation?: {
    source_line: number;
    qty: number;
    sizes: Record<string, number>;
    previous_source: number;
  };
  mailReview?: Values;
  productionHold: string;
  shipmentHold: string;
  target: string;
  plan?: { owner: string };
  qc_hold?: boolean;
  floor_managed?: boolean;
  consignments?: boolean;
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
  inquiry?: number;
  id: number;
  code: string;
  ref: string;
  owner: string;
  buyer: string;
  factory: string;
  buyer_master?: string;
  factory_master?: string;
  version: number;
  created: string;
  lines: Line[];
};
export function factoryName(o: Order, line?: Line) {
  return line?.factory_master || line?.factory || o.factory_master || o.factory;
}

export type Partner = {
  id: number;
  name: string;
  kind: "Buyer" | "Factory";
  contact: string;
  version: number;
  display_name: string;
  code: string;
  country: string;
  status: "Active" | "Archived" | "Merged";
  merged_into?: number;
};
export type Data = {
  revision: string;
  login: string;
  inquiries: number;
  approval: number;
  overdueActions: number;
  signals?: Record<string,number>;
  deadlines: number;
  masked: boolean;
  orders: Order[];
  stages: string[];
  today: string;
  partners: Partner[];
  importBatches: Values[];
  changes: { date: string; id: number; values: Record<string, number> }[];
  role: string;
  labels: Record<string, string>;
};
export type CompanyInfo = {
  name: string;
  slug: string;
  plan: string;
  status: string;
  active_until: string | null;
};
const workspaceQuery = new URLSearchParams(location.search);
export const companySlug = workspaceQuery.get("company");
export const demoChoice = companySlug ? null : workspaceQuery.get("demo");
export const companyQuery = companySlug ? "?company=" + encodeURIComponent(companySlug) : "";
export const apiURL = (path: string) =>
  "/api/" + (companySlug && path !== "saas/activate"
    ? "company/" + encodeURIComponent(companySlug) + "/" : demoChoice !== null ? "demo/" : "") + path;

export type Identity = {
  company?: CompanyInfo;
  company_admin?: boolean;
  sign_in_roles?: string[];
  public_demo?: boolean;
  public_demo_available?: boolean;
  full: boolean;
  masked: boolean;
  department: string;
  otp: boolean;
  login: string;
  users: Record<string, string>;
  role: string | null;
  demo: boolean;
};
export const specialist = (id?: Identity) =>
  !!id && ["QA", "Commercial", "Finance"].includes(id.department);
export const permits = (id: Identity, department: string) =>
  id.department === department || (id.department === "Workspace" && id.role === "reviewer");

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
export const updates =
  typeof BroadcastChannel !== "undefined"
    ? new BroadcastChannel("merchpilot-workspace" + (demoChoice !== null ? "?demo=1" : companyQuery))
    : null;

let endingDemo = false;

export async function api(path: string, body?: unknown, blob = false) {
  const ending = demoChoice !== null && path === "logout";
  if (ending) endingDemo = true;
  const res = await fetch(
    apiURL(path),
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
  ).catch((error) => {
    if (ending) endingDemo = false;
    throw error;
  });
  if (!res.ok) {
    if (ending) endingDemo = false;
    if (res.status === 401 && !endingDemo) location.reload();
    if (res.status === 402 && companySlug && !location.hash.startsWith("#Company%20Workspace")) {
      location.hash = "Company Workspace";
      location.reload();
    }
    throw Error(
      (await res.json().catch(() => null))?.detail ||
        "Service unavailable. Please retry.",
    );
  }
  if (
    body !== undefined &&
    /^(orders|inquiries|plan|ta-templates|partners|letters|outbox|login|logout|import|excel|merch|export-docs|mail|advanced|portal|carrier|ledger|finance-ops|factory-floor|gateway|schedule|brief|sessions)(\/|$)/.test(
      path,
    ) &&
    ![
      "merch/read",
      "export-docs/read",
      "export-docs/download",
      "gateway/test",
      "gateway/benchmark",
      "gateway/models",
      "carrier/read",
      "merch/print",
      "excel/preview",
      "excel/exceptions",
    ].includes(path)
  )
    updates?.postMessage("refresh");
  return blob ? res.blob() : res.json();
}
export function summary(o: Order) {
  const sum = (key: string) => o.lines.reduce((t, l) => t + l.counts[key], 0);
  const qty = o.lines.reduce((t, l, index) =>
    t + (l.allocation ? index === l.allocation.source_line ? l.poBuyer!.qty : 0 : l.buyer.qty), 0),
    approved = o.lines.reduce((t, l) => t + (l.confirmed.qty || 0), 0),
    packed = sum("Packing"),
    shipped = sum("Shipped");
  const issues = o.lines.flatMap((l) => l.issues);
  const delivery = o.lines
    .map((l) => l.target || l.confirmed.delivery || l.buyer.delivery)
    .sort()[0];
  const state = issues.some((i) => i.category === "Conflict")
    ? "Flagged"
    : issues.length
      ? "In review"
      : o.lines.every(
            (l) =>
              l.confirmed.qty &&
              l.counts.Shipped === l.confirmed.qty &&
              l.confirmed.qty === l.buyer.qty,
          )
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
export function partnerContact(d: Data, name?: string) {
  return name ? d.partners.find((p) => p.name === name)?.contact || "" : "";
}
export function whatsappUrl(message: string, contact = "") {
  const digits = contact.replace(/\D/g, "");
  const phone = digits.length >= 8 && digits.length <= 15 ? digits : "";
  return (
    "https://wa.me/" +
    phone +
    "?text=" +
    encodeURIComponent(message.slice(0, 1800))
  );
}

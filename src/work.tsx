import { TATemplates } from "./ta-templates";
import {
  useState,
  useEffect,
  createContext,
  useContext,
  type ReactNode,
  type ComponentType,
  type FormEvent,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  CalendarClock,
  Check,
  Download,
  FileSpreadsheet,
  FileText,
  Inbox,
  LineChart,
  MailCheck,
  MessageSquareText,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  UsersRound,
} from "lucide-react";
import {
  api,
  apiURL,
  specialist,
  factoryName,
  day,
  timestamp,
  offset,
  partnerContact,
  whatsappUrl,
  fmt,
  type Identity,
  type Data,
  type Values,
  type Order,
} from "./data";
import { Badge, Empty } from "./shared";
import "./work.css";
import { Merch } from "./merch";
import { Advanced } from "./advanced";
import {
  Calculator,
  Layers,
  Factory,
  ClipboardCheck,
  Ship,
} from "lucide-react";

export const extra = {
  Inquiries: [
    Inbox,
    "Track buyer requirements, factory quotations and sample negotiations before a purchase order.",
  ],
  "T&A calendar": [
    CalendarClock,
    "Plan backwards from delivery. Track approvals, production, inspection and shipment.",
  ],
  "Follow-ups": [
    MailCheck,
    "Review open actions, prepare reminders and track approval for delivery.",
  ],
  "Data quality": [
    LineChart,
    "Check completeness, contradictions and repeated records across your order lines.",
  ],
  "Excel import": [
    FileSpreadsheet,
    "Compare an Excel sheet with current buyer requests before importing new orders.",
  ],
  "Report automation": [
    FileText,
    "Schedule daily and weekly monitoring workbooks and review delivery drafts.",
  ],
  "AI assistant": [
    Sparkles,
    "Separate requests, commitments and open questions before updating the ERP.",
  ],
  Security: [
    ShieldCheck,
    "Manage account protection, staff permissions and the workspace activity log.",
  ],
  Costing: [
    Calculator,
    "Calculate cost, profit and FOB from your bill of materials.",
  ],
  BOM: [Layers, "Plan consumption, stock and procurement by style."],
  "Factory Sourcing": [
    Factory,
    "Compare factory availability, compliance and inquiry quotes.",
  ],
  "Quality Control": [
    ClipboardCheck,
    "Record inspections, defects and corrective actions.",
  ],
  "Shipment Management": [
    Ship,
    "Book, dispatch and confirm separate consignments.",
  ],
  "Commercial & Finance": [
    FileSpreadsheet,
    "Manage proforma invoices, L/C records, billing, collections and actual contribution.",
  ],
  "Tech Pack": [
    FileText,
    "Version style specifications, measurements and materials, approve and generate a BOM.",
  ],
  "Sample Management": [
    ClipboardCheck,
    "Manage sample rounds, courier, buyer feedback and release production.",
  ],
  Procurement: [
    Layers,
    "BOM-linked purchasing, receipts, stock reservation and issue.",
  ],
  "Advanced T&A": [
    CalendarClock,
    "Dependency milestones, critical path and daily production targets.",
  ],
  "BI Dashboard": [
    LineChart,
    "Role-scoped factory, order, QC and commercial analytics.",
  ],
  "Partner Portals": [
    UsersRound,
    "Buyer/factory access and reviewed external submissions.",
  ],
  "Mobile QC": [
    ClipboardCheck,
    "Touch-friendly inspection and defect photo capture.",
  ],
  "AI Copilot": [Sparkles, "Ask grounded questions of authorized ERP records."],
  "Carrier Tracking": [
    Ship,
    "DCSA carrier event retrieval and consignment visibility.",
  ],
  "Company Workspace": [
    ShieldCheck,
    "Separate-company protected database and session deployment.",
  ],
  "Daily Briefing": [
    FileText,
    "Review today’s shipment risks, deadlines and replies.",
  ],
} as const;
type Page = keyof typeof extra;
type Props = {
  d: Data;
  id: Identity;
  screen: Page;
  go: (s: string) => void;
  reload: () => Promise<Data>;
  detail: (o: Order, i?: number, tab?: string) => void;
  openIssue: (
    o: Order,
    i: number,
    issue: { key: string; category: string },
  ) => void;
  notify: (s: string) => void;
  Modal: ComponentType<{
    title: string;
    close: () => void;
    children: ReactNode;
  }>;
  showModal: (t: string, props: Values) => void;
};
export type Panel = Props & {
  w: Values;
  busy: boolean;
  run: (cb: () => Promise<any>) => Promise<void>;
  dialog: (s?: string) => void;
  save: (
    path: string,
    b: Values,
    msg: string,
    toOrder?: boolean,
  ) => Promise<void>;
  title: string;
  manager: boolean;
  can: boolean;
};
const pages = {
  Inquiries: Pipeline,
  "T&A calendar": Calendar,
  "Follow-ups": Follow,
  "Data quality": Quality,
  "Excel import": Excel,
  "Report automation": Reports,
  "AI assistant": Assistant,
  Security,
  Costing: Merch,
  BOM: Merch,
  "Factory Sourcing": Merch,
  "Quality Control": Merch,
  "Shipment Management": Merch,
  "Commercial & Finance": Merch,
  "Tech Pack": Merch,
  "Sample Management": Merch,
  Procurement: Advanced,
  "Advanced T&A": Advanced,
  "BI Dashboard": Advanced,
  "Partner Portals": Advanced,
  "Mobile QC": Merch,
  "AI Copilot": Advanced,
  "Carrier Tracking": Advanced,
  "Company Workspace": Advanced,
  "Daily Briefing": Briefing,
};
const form = (e: FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Values;
};
const dateDiff = (x: string, y: string) =>
  Math.round((Date.parse(x) - Date.parse(y)) / 86400000);
function due(x: string, today: string) {
  const n = dateDiff(x, today);
  return (
    <Badge
      text={n < 0 ? -n + "d late" : n === 0 ? "Today" : day(x)}
      tone={n < 0 ? "red" : n <= 3 ? "gold" : "gray"}
    />
  );
}
function Tabs({
  options,
  value,
  change,
}: {
  options: string[];
  value: string;
  change: (x: string) => void;
}) {
  return (
    <div className="tabs">
      {options.map((t) => (
        <button
          key={t}
          onClick={() => change(t)}
          className={value === t ? "on" : ""}
        >
          {t}
        </button>
      ))}
    </div>
  );
}
function Metrics({ items }: { items: [string, string | number, string?][] }) {
  return (
    <div className="tiles">
      {items.map(([name, value, note]) => (
        <div className="card metric" key={name}>
          <span>{name}</span>
          <b>{value}</b>
          {note && <small>{note}</small>}
        </div>
      ))}
    </div>
  );
}
function Table({
  heads,
  children,
  empty = "No matching records.",
}: {
  heads: string[];
  children: ReactNode[];
  empty?: string;
}) {
  return children.length ? (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  ) : (
    <Empty>{empty}</Empty>
  );
}
function Query({
  value,
  set,
  placeholder,
}: {
  value: string;
  set: (s: string) => void;
  placeholder: string;
}) {
  return (
    <div className="query">
      <Search />
      <input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={value}
        onChange={(e) => set(e.target.value)}
      />
    </div>
  );
}
function matches(q: string, ...fields: any[]) {
  return fields.join(" ").toLowerCase().includes(q.trim().toLowerCase());
}
function orderOf(d: Data, r: Values) {
  return d.orders.find((o) => o.id === r.oid);
}
function Ref({ p, r }: { p: Panel; r: Values }) {
  const o = orderOf(p.d, r),
    l = o?.lines[r.line];
  return o ? (
    <>
      <button className="link" onClick={() => p.detail(o, r.line)}>
        {o.ref}
      </button>
      <small>
        {l?.style} · {l?.color}{l?.allocation && " · " + factoryName(o, l)}
      </small>
    </>
  ) : (
    <>Refresh orders</>
  );
}
const DialogContext = createContext<any>(null);
function WorkDialog({
  children,
  title,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const { Modal, busy, dialog, warning } = useContext(DialogContext);
  return (
    <Modal
      title={title}
      close={() => {
        if (!busy) dialog();
      }}
    >
      <div className="pad stack">
        {warning}
        {children}
      </div>
    </Modal>
  );
}
export function Work(props: Props) {
  const [w, load] = useState<Values>(),
    [busy, wait] = useState(false),
    [err, fail] = useState(""),
    [title, open] = useState("");
  const { screen, id, d, notify, reload, Modal, detail } = props;
  const dialog = (s = "") => {
    fail("");
    open(s);
  };
  const run = async (cb: () => Promise<any>) => {
    wait(true);
    fail("");
    try {
      await cb();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  };
  useEffect(() => {
    let live = true;
    api("work")
      .then((x) => {
        if (!live) return;
        if (x.revision && d.revision && x.revision !== d.revision)
          return reload().then(() => {});
        load(x);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [d]);
  useEffect(() => {
    if (title || busy || screen !== "Report automation") return;
    const timer = setInterval(() => {
      if (
        !document.hidden &&
        !document.querySelector("dialog[open],form:focus-within")
      )
        run(reload);
    }, 60000);
    return () => clearInterval(timer);
  }, [screen, title, busy]);
  const save = (path: string, b: Values, msg: string, toOrder = false) =>
    run(async () => {
      const v = await api(path, b).catch(async (error) => {
        if (path.startsWith("outbox/")) await reload();
        throw error;
      });
      dialog();
      const fresh = await reload();
      notify(msg);
      if (path === "inquiries" && b.mail_id) props.go("Inquiries");
      if (toOrder) {
        const o = fresh.orders.find((o) => o.id === v.id);
        if (o) detail(o);
      }
    });
  const Component = pages[screen],
    manager = id.role === "manager",
    can = !manager && !id.masked && !specialist(id) && (
      !id.public_demo || screen === "Quality Control" || screen === "Mobile QC"
    );
  const warning = err ? <p role="alert">{err}</p> : null;
  return (
    <DialogContext.Provider value={{ Modal, title, busy, dialog, warning }}>
      <div className="work stack">
        {!title && warning}
        {!w ? (
          !err ? (
            <Empty>Loading workspace…</Empty>
          ) : (
            <button onClick={() => run(reload)}>Retry</button>
          )
        ) : (
          <Component
            {...props}
            {...{ w, run, busy, save, dialog, title, manager, can }}
            Modal={WorkDialog}
          />
        )}
      </div>
    </DialogContext.Provider>
  );
}
function Pipeline(p: Panel) {
  const { w, d, Modal, can, busy, title, dialog, save, run, go } = p;
  const items: Values[] = w.inquiries;
  const [v, pick] = useState<Values>({}),
    [q, set] = useState(""),
    [stage, select] = useState(
      location.hash.endsWith("/due") ? "Due now" : "All",
    );
  const stages = ["Inquiry", "Quotation", "Negotiation", "Sample", "Closed"];
  const rows = items.filter(
    (x) =>
      (stage === "All" ||
        stage === x.stage ||
        (stage === "Due now" &&
          x.due <= d.today &&
          !["Closed", "Converted"].includes(x.stage))) &&
      matches(q, "IN-" + x.id, x.buyer, x.style, x.factory, x.owner),
  );
  const open = items.filter((x) => !["Converted", "Closed"].includes(x.stage));
  const edit = (item: Values = {}) => {
    pick(item);
    dialog(item.id ? "Inquiry details" : "New inquiry");
  };
  const mail = location.hash.split("/")[1];
  useEffect(() => {
    if (mail === "record") {
      const item = items.find(
        (x) => x.id === Number(location.hash.split("/")[2]),
      );
      if (item) edit(item);
      return;
    }
    if (mail && can && /^\d+$/.test(mail))
      run(async () => {
        const x = await api("mail/" + Number(mail));
        if (x.status !== "Pending") throw Error("Already reviewed");
        const fields = Object.fromEntries(
          Object.entries(x.fields as Record<string, Values>).map(([k, r]) => [
            k,
            r.value,
          ]),
        );
        edit({ ...fields, mail_id: x.id, spec: x.subject, source: x.text });
      });
  }, []);
  const partners = (kind: string) =>
    d.partners
      .filter(
        (t) =>
          t.kind === kind &&
          (t.status === "Active" || t.name === v[kind.toLowerCase()]),
      )
      .map((t) => <option key={t.name}>{t.name}</option>);
  const locked = !can || v.stage === "Converted";
  return (
    <>
      <Metrics
        items={[
          ["Open inquiries", open.length],
          ["Awaiting quote", open.filter((x) => !x.quote).length],
          ["Follow-up overdue", open.filter((x) => x.due < d.today).length],
          ["Converted to PO", items.filter((x) => x.oid).length],
        ]}
      />
      <section className="card">
        <div className="heading">
          <div className="row">
            <Query value={q} set={set} placeholder="Buyer, style or owner" />
            <select
              aria-label="Inquiry stage"
              value={stage}
              onChange={(e) => select(e.target.value)}
            >
              {["All", "Due now", ...stages, "Converted"].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </div>
          {can && (
            <div className="row">
              {p.id.full && (
                <button onClick={() => go("Mailbox")}>From mailbox</button>
              )}
              <button className="primary" onClick={() => edit()}>
                <Plus />
                New inquiry
              </button>
            </div>
          )}
        </div>
        <Table
          heads={[
            "Inquiry / buyer",
            "Product",
            "Stage",
            "Target / quote",
            "Owner",
            "Next contact",
            "",
          ]}
          empty="No inquiries yet. Register a buyer request or open an email in Mailbox."
        >
          {rows.map((x) => (
            <tr key={x.id}>
              <td>
                <button className="link" onClick={() => edit(x)}>
                  IN-{x.id}
                </button>
                <small>{x.buyer}</small>
              </td>
              <td>
                {x.style} · {x.color}
                <small>
                  {x.qty ? fmt(x.qty) + " pcs" : "Quantity pending"}
                </small>
              </td>
              <td>
                <Badge text={x.stage} tone={x.oid ? "green" : "blue"} />
              </td>
              <td>
                {x.currency} {x.price ?? "—"} / {x.quote ?? "—"}
                {x.selected_quotation && (
                  <small>
                    Quote #{x.selected_quotation} · Factory target{" "}
                    {day(x.quoted_delivery, true)}
                  </small>
                )}
                <small>{x.factory}</small>
              </td>
              <td>{x.owner}</td>
              <td>
                {x.oid || x.stage === "Closed" ? "—" : due(x.due, d.today)}
              </td>
              <td>
                <div className="row">
                  <button onClick={() => edit(x)}>Details</button>
                  {x.oid ? (
                    <button onClick={() => go("Orders/" + x.oid)}>
                      View PO
                    </button>
                  ) : (
                    can &&
                    x.stage !== "Closed" && (
                      <button
                        disabled={
                          x.agreed == null ||
                          !x.factory ||
                          !x.qty ||
                          !x.delivery ||
                          x.stage === "Inquiry" ||
                          d.partners.some(
                            (p) =>
                              p.status === "Archived" &&
                              (p.name === x.buyer || p.name === x.factory),
                          )
                        }
                        onClick={() => {
                          pick(x);
                          dialog("Convert to order");
                        }}
                      >
                        Convert
                      </button>
                    )
                  )}
                </div>
              </td>
            </tr>
          ))}
        </Table>
      </section>
      {title && (
        <Modal title={title} close={dialog}>
          {title === "Convert to order" ? (
            <form
              onSubmit={(e) => {
                const a = form(e);
                save(
                  "inquiries/" + v.id + "/convert",
                  { ...a, version: v.version },
                  "Order created",
                  true,
                );
              }}
            >
              <strong>
                {v.buyer} · {v.style} / {v.color}
              </strong>
              <p>
                {v.qty} pcs × {v.currency} {v.agreed} · Delivery {v.delivery} ·{" "}
                {v.factory}
              </p>
              <label>
                Buyer PO reference
                <input name="ref" required />
              </label>
              <label>
                PO date
                <input
                  type="date"
                  name="date"
                  max={d.today}
                  defaultValue={d.today}
                  required
                />
              </label>
              <label>
                Confirmation evidence
                <textarea
                  name="proof"
                  required
                  placeholder="Quote the approved buyer PO or confirmation."
                />
              </label>
              <button className="primary" disabled={busy}>
                Create purchase order
              </button>
            </form>
          ) : (
            <form
              onSubmit={(e) => {
                const a = form(e);
                for (const k of ["price", "quote", "agreed", "delivery"])
                  a[k] = a[k] || null;
                a.qty = a.qty ? Number(a.qty) : null;
                save(
                  "inquiries",
                  {
                    ...a,
                    id: v.id || 0,
                    version: v.version || 0,
                    mail_id: v.mail_id,
                  },
                  "Inquiry saved",
                );
              }}
            >
              {v.source && (
                <details>
                  <summary>Source email</summary>
                  <pre>{v.source}</pre>
                </details>
              )}
              <fieldset className="grid" disabled={locked}>
                <label>
                  Buyer
                  <select name="buyer" required defaultValue={v.buyer}>
                    <option value="">Choose buyer</option>
                    {partners("Buyer")}
                  </select>
                </label>
                <label>
                  Stage
                  <select name="stage" defaultValue={v.stage}>
                    {[...stages, ...(v.oid ? ["Converted"] : [])].map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Style
                  <input name="style" defaultValue={v.style} required />
                </label>
                <label>
                  Colour
                  <input name="color" required defaultValue={v.color} />
                </label>
                <label className="wide">
                  Product specification
                  <textarea
                    name="spec"
                    defaultValue={v.spec}
                    placeholder="Fabric, GSM, trims and packaging"
                  />
                </label>
                <label>
                  Expected quantity
                  <input
                    min="1"
                    type="number"
                    name="qty"
                    defaultValue={v.qty}
                  />
                </label>
                <label>
                  Currency
                  <input
                    name="currency"
                    pattern="[A-Z]{3}"
                    defaultValue={v.currency || "USD"}
                    required
                  />
                </label>
                <label>
                  Factory
                  <select name="factory" defaultValue={v.factory}>
                    <option value="">Unassigned</option>
                    {partners("Factory")}
                  </select>
                </label>
                {Object.entries({
                  price: "Target price",
                  quote: "Factory quote",
                  agreed: "Agreed unit price",
                }).map(([key, label]) => (
                  <label key={key}>
                    {label}
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      name={key}
                      defaultValue={v[key]}
                    />
                  </label>
                ))}
                <label>
                  Expected delivery
                  <input
                    type="date"
                    name="delivery"
                    defaultValue={v.delivery}
                  />
                </label>
                <label>
                  Next follow-up
                  <input
                    type="date"
                    name="due"
                    required
                    defaultValue={v.due || offset(d.today, 2)}
                  />
                </label>
                <label>
                  Owner
                  <input
                    name="owner"
                    required
                    defaultValue={v.owner || p.id.users[p.id.role!]}
                  />
                </label>
                <label>
                  Negotiation notes
                  <input name="notes" defaultValue={v.notes} />
                </label>
              </fieldset>
              {!locked && (
                <>
                  <p>
                    To convert, select Quotation, Negotiation or Sample and
                    record the factory, quote, agreed price, quantity and
                    delivery.
                  </p>
                  <button className="primary" disabled={busy}>
                    Save inquiry
                  </button>
                </>
              )}
              {v.history && (
                <>
                  <h2>Revision history</h2>
                  {v.history
                    .slice()
                    .reverse()
                    .map((h: Values, i: number) => (
                      <div key={i} className="entry">
                        <strong>
                          {h.stage} · {h.factory}{" "}
                          {h.quote ? h.currency + " " + h.quote : ""}
                        </strong>
                        <small>
                          {h.by} · {timestamp(h.at)}
                        </small>
                        <p>{h.notes}</p>
                      </div>
                    ))}
                </>
              )}
            </form>
          )}
        </Modal>
      )}
    </>
  );
}

function Calendar(p: Panel) {
  const { w, d, dialog, can, title, Modal, busy, save } = p;
  const [mode, view] = useState("Agenda"),
    [anchor, setAnchor] = useState(d.today),
    [q, set] = useState(
      d.orders.find((o) => o.id === Number(location.hash.split("/")[1]))?.ref ||
        "",
    ),
    [filter, select] = useState(
      location.hash.endsWith("/due") ? "At risk" : "Open",
    ),
    [v, pick] = useState<Values>({});
  const [, orderId, lineIndex] = location.hash.split("/");
  const items: Values[] = w.calendar.filter(
    (x: Values) =>
      !Number(orderId) ||
      (x.oid === Number(orderId) &&
        (!lineIndex || x.line === Number(lineIndex))),
  );
  const rows = items
    .filter((r) => {
      const o = orderOf(d, r);
      return (
        matches(q, o?.ref, o?.buyer, r.owner, r.stage) &&
        (filter === "All" ||
          (filter === "Done" && r.done) ||
          (!r.done &&
            (filter === "Open" ||
              (filter === "At risk" &&
                (r.due <= d.today || r.latePlan || r.status === "Blocked")) ||
              (filter === "Overdue" && r.due < d.today) ||
              (filter === "Due today" && r.due === d.today))))
      );
    })
    .sort((a, b) => a.due.localeCompare(b.due));
  const monday = offset(
    anchor,
    -((new Date(anchor + "T12:00:00Z").getUTCDay() + 6) % 7),
  );
  const plan = items.filter(
    (r) => !r.advanced && r.oid === v.oid && r.line === v.line,
  );
  const edit = (r: Values) => {
    if (r.advanced)
      return p.go("Advanced T&A/" + r.oid + "-" + r.line + "/" + r.advanced);
    pick({ ...r, version: orderOf(d, r)?.version });
    dialog("Milestone plan");
  };
  const todo = items.filter((x) => !x.done);
  const current = orderOf(d, v);
  return (
    <>
      <Metrics
        items={[
          ["Overdue", todo.filter((x) => x.due < d.today).length],
          ["Due today", todo.filter((x) => x.due === d.today).length],
          [
            "Next seven days",
            todo.filter((x) => x.due > d.today && x.due <= offset(d.today, 7))
              .length,
          ],
          ["Completed", items.length - todo.length],
        ]}
      />
      <section className="card">
        {!!Number(orderId) && (
          <div className="heading">
            <strong>
              Plan for {orderOf(d, { oid: Number(orderId) })?.ref}{" "}
              {lineIndex && "· Line " + (Number(lineIndex) + 1)}
            </strong>
            <button onClick={() => p.go("T&A calendar")}>
              Show all orders
            </button>
          </div>
        )}
        <Tabs options={["Agenda", "Week"]} value={mode} change={view} />
        {p.id.role === "reviewer" && <div className="heading">
          <button onClick={() => dialog("Buyer T&A templates")}>Buyer T&A templates</button>
        </div>}
        <div className="heading">
          <div className="row">
            <Query value={q} set={set} placeholder="PO, milestone or owner" />
            <select
              aria-label="Status"
              value={filter}
              onChange={(e) => select(e.target.value)}
            >
              {["Open", "At risk", "Due today", "Overdue", "Done", "All"].map(
                (x) => (
                  <option key={x}>{x}</option>
                ),
              )}
            </select>
          </div>
          {mode === "Week" ? (
            <div className="row">
              <button
                aria-label="Previous week"
                onClick={() => setAnchor(offset(anchor, -7))}
              >
                <ArrowLeft />
              </button>
              <button onClick={() => setAnchor(d.today)}>Today</button>
              <input
                aria-label="Week containing"
                type="date"
                value={anchor}
                onChange={(e) => e.target.value && setAnchor(e.target.value)}
              />
              <button
                aria-label="Next week"
                onClick={() => setAnchor(offset(anchor, 7))}
              >
                <ArrowRight />
              </button>
            </div>
          ) : (
            <small>Calendar days · Asia/Dhaka</small>
          )}
        </div>
        {mode === "Agenda" ? (
          <Table
            heads={["Order", "Milestone", "Owner", "Deadline", "Status", ""]}
          >
            {rows.map((r, i) => (
              <tr key={i}>
                <td>
                  <Ref p={p} r={r} />
                </td>
                <td>
                  {r.stage}
                  <small>
                    {r.advanced
                      ? "Advanced T&A · " + r.status
                      : r.manual
                        ? "Custom dates"
                        : r.template ||
                          (r.confirmed ? "Approved date" : "Buyer target")}
                    {r.latePlan ? " · Past target" : ""}
                  </small>
                </td>
                <td>{r.owner}</td>
                <td>{day(r.due, true)}</td>
                <td>
                  {r.done ? (
                    <Badge text="Done" tone="green" />
                  ) : (
                    due(r.due, d.today)
                  )}
                </td>
                <td>
                  {(can || r.advanced) && (
                    <button onClick={() => edit(r)}>
                      {r.advanced ? "Open milestone" : "Edit plan"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          <div className="scroll">
            <div className="week">
              {Array.from({ length: 7 }, (_, i) => offset(monday, i)).map(
                (dt, i) => (
                  <div key={dt} className={dt === d.today ? "today" : ""}>
                    <b>
                      {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i]} ·{" "}
                      {day(dt)}
                    </b>
                    {rows
                      .filter((r) => r.due === dt)
                      .map((r, n) => (
                        <button
                          key={n}
                          className={
                            r.done ? "completed" : dt < d.today ? "behind" : ""
                          }
                          onClick={() =>
                            can
                              ? edit(r)
                              : p.go(
                                  "Orders/" +
                                    r.oid +
                                    "/" +
                                    r.line +
                                    "/Production",
                                )
                          }
                        >
                          <strong>{orderOf(d, r)?.ref}</strong>
                          {r.stage}
                          <small>{r.owner}</small>
                        </button>
                      ))}
                  </div>
                ),
              )}
            </div>
          </div>
        )}
        <footer>
          Default lead times are 35, 28, 21, 18, 3 and 0 calendar days before
          delivery. Edit each line to fit your factory.
        </footer>
      </section>
      {title === "Milestone plan" && (
        <Modal title={title} close={dialog}>
          <form
            onSubmit={(e) => {
              const a = form(e);
              const dates = Object.fromEntries(
                plan.map((x) => [x.stage, a[x.stage]]),
              );
              save(
                "plan",
                {
                  oid: v.oid,
                  line: v.line,
                  version: v.version,
                  dates,
                  owner: a.owner,
                  inspected: !!a.inspected,
                  note: a.note,
                  reset: !!a.reset,
                },
                "Plan updated",
              );
            }}
          >
            <h2>
              {orderOf(d, v)?.ref} · {orderOf(d, v)?.lines[v.line].style}
            </h2>
            <p>
              Latest delivery {day(v.target, true)}. The sample and production
              records control completion. Inspection is recorded here.
            </p>
            <label>
              Plan owner
              <input name="owner" defaultValue={v.owner} required />
            </label>
            <div className="grid">
              {plan.map((r) => (
                <label key={r.stage}>
                  {r.stage}
                  {r.done ? " ✓" : ""}
                  <input
                    required
                    name={r.stage}
                    type="date"
                    defaultValue={r.due}
                  />
                </label>
              ))}
            </div>
            <label className="inline">
              <input
                type="checkbox"
                name="inspected"
                disabled={orderOf(d, v)?.lines[v.line].qc_hold !== undefined}
                defaultChecked={plan.some(
                  (x) => x.stage === "Inspection" && x.done,
                )}
              />
              Inspection completed{" "}
              {orderOf(d, v)?.lines[v.line].qc_hold !== undefined &&
                "· Managed by Quality Control"}
            </label>
            <label>
              Inspection record or note
              <input name="note" defaultValue={v.note} maxLength={300} />
            </label>
            <label className="inline">
              <input type="checkbox" name="reset" />
              Restore automatic dates from delivery
            </label>
            <button className="primary" disabled={busy}>
              Save plan
            </button>
          </form>
          {can && current && <div className="pad">
            {v.template && <p>Current buyer template: {v.template}</p>}
            <button onClick={() => dialog("Apply buyer template")}>Use buyer template</button>
          </div>}
        </Modal>
      )}
      {title === "Buyer T&A templates" && (
        <Modal title={title} close={dialog}><TATemplates p={p} /></Modal>
      )}
      {title === "Apply buyer template" && current && (
        <Modal title={title} close={dialog}><TATemplates p={p} order={current} line={v.line} /></Modal>
      )}
    </>
  );
}
function Quality(p: Panel) {
  const rows: Values[] = p.w.quality;
  const [tab, change] = useState("All"),
    [q, set] = useState(""),
    [overdue, setOverdue] = useState(false);
  const is = (r: Values, k: string) =>
    r.flags.some((f: Values) => f.category === k);
  const count = (k: string) => rows.filter((r) => is(r, k)).length;
  const complete = rows.length - count("Missing");
  const filtered = rows.filter((r) => {
    const o = orderOf(p.d, r);
    return (
      (tab === "All" || is(r, tab) || (tab === "Clear" && !r.flags.length)) &&
      (!overdue ||
        r.flags.some(
          (f: Values) => f.overdue && (tab === "All" || f.category === tab),
        )) &&
      matches(
        q,
        o?.ref,
        o?.buyer,
        o?.owner,
        r.flags.map((x: Values) => x.detail).join(" "),
      )
    );
  });
  const pct = rows.length
    ? Math.round((complete * 1000) / rows.length) / 10
    : 0;
  return (
    <>
      <Metrics
        items={[
          ["Order lines", rows.length],
          ["Complete", complete, "No missing items"],
          ["Conflicting", count("Conflict")],
          ["Duplicate", count("Duplicate")],
          [
            "Past due",
            rows.filter((r) => r.flags.some((f: Values) => f.overdue)).length,
          ],
        ]}
      />
      <section className="card pad">
        <div className="between">
          <h2>Data completeness</h2>
          <strong>{rows.length ? pct + "%" : "—"}</strong>
        </div>
        <div className="qualitybar">
          <div style={{ width: pct + "%" }} />
        </div>
        <p>
          {count("Missing")}{" "}
          {count("Missing") === 1 ? "line has" : "lines have"} missing records
          or confirmations. Conflicts and duplicates are checked separately and
          may overlap.
        </p>
      </section>
      <section className="card">
        <Tabs
          options={[
            "All",
            "Missing",
            "Conflict",
            "Approval",
            "Duplicate",
            "Mail",
            "Master data",
            "Clear",
          ]}
          value={tab}
          change={change}
        />
        <div className="heading">
          <Query value={q} set={set} placeholder="Order, owner or issue" />
          <label className="inline">
            <input
              type="checkbox"
              checked={overdue}
              onChange={(e) => setOverdue(e.target.checked)}
            />{" "}
            Overdue only
          </label>
          <button onClick={() => p.go("Reports/Data exceptions")}>
            Exception report
          </button>
          <button onClick={() => p.go("Excel import")}>
            <FileSpreadsheet />
            Compare spreadsheet
          </button>
        </div>
        <Table heads={["Order", "Buyer", "Owner", "Checks", ""]}>
          {filtered.map((r, i) => (
            <tr key={i}>
              <td>
                <Ref p={p} r={r} />
              </td>
              <td>{orderOf(p.d, r)?.buyer}</td>
              <td>{orderOf(p.d, r)?.owner}</td>
              <td>
                {r.flags.length ? (
                  r.flags
                    .filter(
                      (f: Values) =>
                        (tab === "All" || f.category === tab) &&
                        (!overdue || f.overdue),
                    )
                    .map((f: Values, j: number) => (
                      <div className="checkline" key={j}>
                        <Badge text={f.category} /> <strong>{f.detail}</strong>
                        <small>
                          {f.owner}
                          {f.due ? " · Due " + day(f.due, true) : ""}{" "}
                          {f.overdue && " · Overdue"}
                        </small>
                        <small>{f.next}</small>
                        <button
                          onClick={() => {
                            const o = orderOf(p.d, r);
                            if (f.mail) p.go("Mailbox/" + f.mail);
                            else if (f.category === "Master data")
                              p.go(
                                "Partners" + (f.partner ? "/" + f.partner : ""),
                              );
                            else if (o && f.key)
                              p.openIssue(o, r.line, {
                                key: f.key,
                                category: f.category,
                              });
                            else if (o) p.detail(o, r.line);
                          }}
                        >
                          {f.category === "Master data"
                            ? "Open partner"
                            : "Open issue"}
                        </button>
                      </div>
                    ))
                ) : (
                  <Badge text="Clear" tone="green" />
                )}
              </td>
              <td>
                <button onClick={() => p.go("Orders/" + r.oid + "/" + r.line)}>
                  Verify
                </button>
              </td>
            </tr>
          ))}
        </Table>
      </section>
    </>
  );
}
function Excel(p: Panel) {
  const [file, pick] = useState<File>(),
    [result, set] = useState<Values>(),
    [filter, select] = useState("All"),
    [strict, setStrict] = useState(false);
  const process = (action: string) =>
    p.run(async () => {
      const f = new FormData();
      f.append("file", file!);
      if (action === "import") {
        f.append("preview", result!.preview);
        f.append("strict", String(strict));
      }
      const r = await api("excel/" + action, f, action === "exceptions");
      if (action === "exceptions") {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(r);
        a.download = "MerchPilot-exceptions.xlsx";
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      } else if (action === "import") {
        set(r);
        select("All");
        await p.reload();
        p.notify(r.orders + " orders imported · Batch #" + r.batch);
      } else set(r);
    });
  const data: Values[] = result?.rows || [];
  return (
    <>
      <section className="card">
        <div className="heading">
          <h2>
            <FileSpreadsheet />
            Workbook review
          </h2>
          <a className="dl" href={apiURL("excel/template")}>
            <Download />
            Download template
          </a>
        </div>
        <div className="pad stack">
          <div className="drop">
            <label>
              Choose a completed Excel workbook
              <input
                key={file ? "picked" : "new"}
                type="file"
                accept=".xlsx"
                disabled={p.busy}
                onChange={(e) => {
                  pick(e.target.files?.[0]);
                  set(undefined);
                  select("All");
                }}
              />
            </label>
            <p>
              {file?.name ||
                "First worksheet · up to 1,000 lines · 3 MB · values only"}
            </p>
            <button
              className="primary"
              disabled={!file || p.busy}
              onClick={() => process("preview")}
            >
              Check workbook
            </button>
          </div>
          <p>
            Use one row per style and colour. Dates use YYYY-MM-DD. Enter sizes
            as S:250, M:500, L:250. The line total includes packaging per piece.
            Blank optional fields are skipped during comparison.
          </p>
        </div>
      </section>
      {result && (
        <>
          <Metrics
            items={[
              ["Rows checked", data.length],
              [
                "Matched lines",
                data.filter((r) => r.Status === "Matched").length,
              ],
              ["Exceptions", result.exceptions],
              [result.batch ? "Imported POs" : "New POs", result.orders],
            ]}
          />
          <section className="card">
            <div className="heading">
              <select
                aria-label="Filter results"
                value={filter}
                onChange={(e) => select(e.target.value)}
              >
                {[
                  "All",
                  "Ready",
                  "Matched",
                  "Exception",
                  "Blocked",
                  "Imported",
                ].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
              <div className="row">
                {p.can && !result.batch && (
                  <label className="inline">
                    <input
                      type="checkbox"
                      checked={strict}
                      onChange={(e) => setStrict(e.target.checked)}
                    />{" "}
                    All rows must pass
                  </label>
                )}
                <button
                  disabled={p.busy || !result.exceptions || !file}
                  onClick={() => process("exceptions")}
                >
                  <Download />
                  Exceptions
                </button>
                {p.can && !result.batch && (
                  <button
                    className="primary"
                    disabled={
                      p.busy ||
                      !result.orders ||
                      (strict && !!result.exceptions)
                    }
                    onClick={() => process("import")}
                  >
                    Import {result.orders} new POs
                  </button>
                )}
              </div>
            </div>
            <Table heads={["Row", "PO", "Buyer", "Style", "Status", "Details"]}>
              {data
                .filter((r) => filter === "All" || filter === r.Status)
                .map((r) => (
                  <tr key={r.Row}>
                    <td>{r.Row}</td>
                    <td>
                      {r["Order ID"] ? (
                        <button
                          className="link"
                          onClick={() => p.go("Orders/" + r["Order ID"])}
                        >
                          {r.PO}
                        </button>
                      ) : (
                        r.PO
                      )}
                    </td>
                    <td>{r.Buyer}</td>
                    <td>{r.Style}</td>
                    <td>
                      <Badge
                        text={r.Status}
                        tone={
                          ["Ready", "Imported"].includes(r.Status)
                            ? "green"
                            : r.Status === "Matched"
                              ? "blue"
                              : "red"
                        }
                      />
                    </td>
                    <td className="wrap">{r.Details}</td>
                  </tr>
                ))}
            </Table>
            <footer>
              Valid new POs can be imported as a batch. All rows must pass
              blocks the batch if any exception remains.
            </footer>
          </section>
        </>
      )}
      <section className="card">
        <div className="heading">
          <h2>Recent import batches</h2>
          <button onClick={() => p.go("Data quality")}>Data quality</button>
        </div>
        <Table
          heads={[
            "Batch",
            "Workbook",
            "Imported by",
            "Date",
            "Rows checked",
            "Exceptions",
            "Purchase orders",
          ]}
        >
          {(p.d.importBatches || []).map((b) => (
            <tr key={b.id}>
              <td>#{b.id}</td>
              <td>{b.file}</td>
              <td>{b.by}</td>
              <td>{b.at.slice(0, 10)}</td>
              <td>{b.checked}</td>
              <td>{b.exceptions}</td>
              <td>
                {b.created.map((o: Values) => (
                  <button
                    key={o.id}
                    className="link"
                    onClick={() => p.go("Orders/" + o.id)}
                  >
                    {o.ref}
                  </button>
                ))}
              </td>
            </tr>
          ))}
        </Table>
      </section>
    </>
  );
}
function Assistant(p: Panel) {
  const mid = Number(location.hash.split("/")[1] || 0);
  const [text, write] = useState(
      p.id.demo
        ? "PO-7801 · We confirm 1,000 pieces. Delivery on 2027-03-25 is subject to fabric availability. Please confirm the size breakdown."
        : "",
    ),
    [result, set] = useState<Values>(),
    [mode, selectMode] = useState("local");
  const analyze = (mail_id?: number) =>
    p.run(async () =>
      set(
        await api("assistant", {
          text: mail_id ? "Imported message" : text,
          mail_id,
          mode,
        }),
      ),
    );
  useEffect(() => {
    if (mid && p.id.full)
      p.run(async () => {
        const item = await api("mail/" + mid);
        write(item.text);
        set(await api("assistant", { text: "Imported message", mail_id: mid }));
      });
  }, []);
  return (
    <>
      <section className="card">
        <div className="heading">
          <h2>
            <MessageSquareText />
            Communication review
          </h2>
          {p.id.full && (
            <div className="row">
              {!!mid && (
                <button onClick={() => p.go("AI assistant")}>
                  New analysis
                </button>
              )}
              <button onClick={() => p.go("Mailbox")}>Open mailbox</button>
            </div>
          )}
        </div>
        <div className="pad stack">
          <label>
            Buyer or supplier message
            <textarea
              rows={6}
              readOnly={!!mid || p.busy}
              value={text}
              maxLength={58000}
              onChange={(e) => {
                write(e.target.value);
                set(undefined);
              }}
            />
          </label>
          <div className="between">
            <small>
              {mode === "cloud"
                ? "Only the first 10,000 characters go to the configured provider. Local rules check the full text."
                : mid
                  ? "Using saved suggestions and current order evidence."
                  : "Local analysis"}
            </small>
            {p.w.cloud && (
              <select
                aria-label="Analysis mode"
                value={mode}
                disabled={p.busy}
                onChange={(e) => {
                  selectMode(e.target.value);
                  set(undefined);
                }}
              >
                <option value="local">
                  {mid ? "Saved analysis" : "Local analysis"}
                </option>
                <option value="cloud">Cloud analysis</option>
              </select>
            )}
            <button
              disabled={p.busy || !text.trim()}
              className="primary"
              onClick={() => analyze(mid || undefined)}
            >
              <Sparkles />
              Analyse message
            </button>
          </div>
        </div>
      </section>
      {result && (
        <>
          <section className="card">
            <div className="heading">
              <h2>Source review</h2>
              <small>
                {result.mode}
                {result.source &&
                  " · Mail #" +
                    result.source.mail +
                    " · " +
                    result.source.status}
              </small>
            </div>
            <div className="pad stack">
              <div className="row">
                <Badge text={result.match} />
                {result.oid && (
                  <button
                    className="link"
                    onClick={() =>
                      p.go("Orders/" + result.oid + "/" + (result.line || 0))
                    }
                  >
                    Open matching PO <ArrowRight />
                  </button>
                )}
              </div>
              <div className="grid">
                {Object.entries(result.groups as Record<string, string[]>).map(
                  ([k, v]) => (
                    <div className="entry" key={k}>
                      <Badge
                        text={k}
                        tone={
                          k === "Confirmed"
                            ? "green"
                            : k === "Requested"
                              ? "blue"
                              : "gold"
                        }
                      />
                      {v.length ? (
                        v.map((x, i) => <p key={i}>{x}</p>)
                      ) : (
                        <small>No clear statement</small>
                      )}
                    </div>
                  ),
                )}
              </div>
              {Object.entries(result.fields as Record<string, Values>).map(
                ([k, v]) => (
                  <div key={k}>
                    <strong>
                      {p.d.labels[k] || k} ·{" "}
                      {k === "sizes"
                        ? Object.entries(v.value)
                            .map(([size, n]) => `${size}: ${n}`)
                            .join(", ")
                        : String(v.value)}
                    </strong>
                    <small>{v.quote}</small>
                  </div>
                ),
              )}
              <p>
                Classification is a suggestion. Check the sender and source
                before treating any statement as confirmed.
              </p>
            </div>
          </section>
          <section className="card pad stack">
            <h2>Outstanding checks</h2>
            {result.missing.length > 0 && (
              <p>Missing · {result.missing.join(", ")}</p>
            )}
            {result.warnings.map((x: string, i: number) => (
              <p className="danger" key={i}>
                <TriangleAlert /> {x}
              </p>
            ))}
            <h2>Next actions</h2>
            {result.actions.map((x: string) => (
              <div key={x}>
                <Check /> {x}
              </div>
            ))}
            <div className="row">
              {result.source?.status === "Pending" &&
                p.can &&
                result.oid &&
                result.line != null && (
                  <button
                    onClick={() => {
                      const order = p.d.orders.find((o) => o.id === result.oid);
                      if (order)
                        p.showModal("Add evidence", {
                          order,
                          i: result.line,
                          mail: {
                            id: result.source.mail,
                            sender: result.source.sender,
                            text,
                            kind: result.source.kind,
                            fields: result.fields,
                          },
                        });
                    }}
                  >
                    Review as evidence
                  </button>
                )}
              <button onClick={() => p.go("Follow-ups")}>
                Go to follow-ups <ArrowRight />
              </button>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function Outbox({ p, rows }: { p: Panel; rows: Values[] }) {
  const { manager, id, dialog, title, Modal, save, w, busy } = p;
  const [selected, pick] = useState<number>();
  const v = rows.find((x) => x.id === selected);
  const [filter, choose] = useState(
    location.hash.endsWith("/delivery-review")
      ? "Needs reconciliation"
      : location.hash.endsWith("/drafts")
        ? "Pending"
        : "All",
  );
  const sendable = manager && !id.demo && w.smtp;
  return (
    <section className="card">
      <div className="heading">
        <h2>Review & delivery</h2>
        <select
          aria-label="Delivery status"
          value={filter}
          onChange={(e) => choose(e.target.value)}
        >
          {[
            "All",
            "Pending",
            "Approved",
            "Sent",
            "Dismissed",
            "Check delivery",
            "Sending",
            "Needs reconciliation",
          ].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </div>
      <Table
        heads={["Subject", "Created", "Recipient", "Status", ""]}
        empty="No drafts here. Create one to start a review."
      >
        {rows
          .filter(
            (x) =>
              filter === "All" ||
              filter === x.status ||
              (filter === "Needs reconciliation" &&
                (x.status === "Check delivery" ||
                  (x.status === "Sending" &&
                    Date.now() - Date.parse(x.acted) > 120000))),
          )
          .map((x) => (
            <tr key={x.id}>
              <td className="wrap">
                <strong>{x.subject}</strong>
                <small>{x.by}</small>
              </td>
              <td>{timestamp(x.at)}</td>
              <td>{x.recipient || "To be assigned"}</td>
              <td>
                <Badge
                  text={x.status}
                  tone={
                    x.status === "Sent"
                      ? "green"
                      : x.status === "Approved"
                        ? "blue"
                        : "gold"
                  }
                />
              </td>
              <td>
                <div className="row">
                  {x.kind !== "Follow-up" && (
                    <a className="dl" href={apiURL("brief/" + x.id + "/download")}>
                      <Download />
                      XLSX
                    </a>
                  )}
                  <button
                    onClick={() => {
                      pick(x.id);
                      dialog("Delivery review");
                    }}
                  >
                    Review
                  </button>
                </div>
              </td>
            </tr>
          ))}
      </Table>
      <footer>
        {sendable
          ? "The manager must approve the recipient and send separately."
          : id.demo
            ? "Demo mode · approval is available. External delivery is disabled."
            : w.smtp
              ? "External delivery requires manager approval."
              : "Delivery offline · enable sending when connecting Gmail or configure server SMTP."}
      </footer>
      {title === "Delivery review" && v && (
        <Modal title={title} close={dialog}>
          <h2>{v.subject}</h2>
          {v.mail && (
            <button onClick={() => p.go("Mailbox/" + v.mail)}>
              Review source #{v.mail}
            </button>
          )}
          <pre>{v.text}</pre>
          {v.kind !== "Follow-up" && (
            <a className="dl" href={apiURL("brief/" + v.id + "/download")}>
              <Download />
              Review attached workbook
            </a>
          )}
          <small>
            {v.by} · {timestamp(v.at)}{" "}
            {v.approvedBy && " · Approved by " + v.approvedBy}
          </small>
          {manager && v.status === "Pending" ? (
            <form
              onSubmit={(e) => {
                const f = form(e);
                save(
                  "outbox/" + v.id,
                  { action: "approve", recipient: f.recipient },
                  "Approved for delivery",
                );
              }}
            >
              <label>
                Verified recipient
                <input
                  name="recipient"
                  type="email"
                  required
                  defaultValue={v.recipient}
                  readOnly={!!v.mail || !!v.reminder_for}
                />
              </label>
              <button className="primary" disabled={busy}>
                Approve draft
              </button>
            </form>
          ) : (
            <p>To · {v.recipient || "Pending"}</p>
          )}
          {manager && v.status === "Approved" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                save(
                  "outbox/" + v.id,
                  { action: "send", recipient: v.recipient },
                  "Sent to SMTP server",
                );
              }}
            >
              <label className="inline">
                <input type="checkbox" required disabled={!sendable} />I
                verified the recipient and authorize external delivery.
              </label>
              <button className="primary" disabled={!sendable || busy}>
                <Send />
                Send email
              </button>
            </form>
          )}
          {v.resolution && <p>Delivery evidence · {v.resolution}</p>}
          {manager &&
            !id.demo &&
            ["Check delivery", "Sending"].includes(v.status) && (
              <form
                className="stack"
                onSubmit={(e) => {
                  const a = form(e);
                  save(
                    "outbox/" + v.id,
                    { action: a.action, reason: a.reason },
                    "Delivery reconciled",
                  );
                }}
              >
                <label>
                  Resolution
                  <select name="action">
                    <option value="confirm delivered">
                      Confirmed delivered
                    </option>
                    <option value="confirm undelivered">
                      Confirmed not sent
                    </option>
                  </select>
                </label>
                <label>
                  Sent folder or mail log evidence
                  <input name="reason" required maxLength={300} />
                </label>
                <button disabled={busy}>Record delivery result</button>
              </form>
            )}
          {manager && ["Pending", "Approved"].includes(v.status) && (
            <button
              disabled={busy}
              onClick={() =>
                save("outbox/" + v.id, { action: "dismiss" }, "Draft dismissed")
              }
            >
              Dismiss draft
            </button>
          )}
        </Modal>
      )}
    </section>
  );
}
function Follow(p: Panel) {
  const { w, d, dialog, title, Modal, run, busy, save, can } = p;
  const [tab, change] = useState(
      /\/(drafts|delivery-review)$/.test(location.hash)
        ? "Email drafts"
        : /\/(reminders|replies)$/.test(location.hash)
          ? "Reply tracking"
          : "Actions",
    ),
    [q, set] = useState(""),
    [owner, filter] = useState(""),
    [only, limit] = useState(location.hash.endsWith("/overdue")),
    [soon, upcoming] = useState(location.hash.endsWith("/upcoming")),
    [status, setStatus] = useState(
      location.hash.endsWith("/replies")
        ? "Reply received"
        : location.hash.endsWith("/reminders")
          ? "Reminder due"
          : "All",
    ),
    [v, pick] = useState<Values>({}),
    [draftText, setDraftText] = useState("");
  const tracked = (w.letters as Values[]).filter((x) => x.tracking);
  const tasks: Values[] = w.tasks,
    owners = [...new Set(tasks.map((x) => x.owner))].sort();
  const items = tasks.filter(
    (x) =>
      (!only || x.due < d.today) &&
      (!soon || ["Due today", "Due soon"].includes(x.priority)) &&
      (!owner || owner === x.owner) &&
      matches(
        q,
        x.id,
        x.buyer,
        x.next,
        x.title,
        orderOf(d, x)?.ref,
        orderOf(d, x)?.buyer,
      ),
  );
  const compose = (x: Values, ai = false) =>
    run(async () => {
      const r = await api("draft", {
        item: x.item || (x.mail ? "mail/" + x.mail : x.id),
        ai,
      });
      pick({ ...x, ...r });
      setDraftText(
        x.reminder_for
          ? "Following up on our previous message.\n\n" + r.text
          : r.text || "",
      );
      dialog("Reminder draft");
    });
  useEffect(() => {
    const mid = Number(location.hash.split("/reply/")[1]);
    if (can && p.id.full && mid) compose({ mail: mid });
  }, []);
  return (
    <>
      <Metrics
        items={[
          ["Open actions", tasks.length],
          ["Past due", tasks.filter((x) => x.due < d.today).length],
          ["Owners", owners.length],
          [
            "For approval",
            w.letters.filter((x: Values) => x.status === "Pending").length,
          ],
        ]}
      />
      <Tabs
        options={[
          "Actions",
          "Email drafts",
          ...(p.id.full ? ["Reply tracking"] : []),
          "Workload",
        ]}
        value={tab}
        change={change}
      />
      {tab === "Actions" ? (
        <section className="card">
          <div className="heading">
            <div className="row">
              <Query value={q} set={set} placeholder="Order or action" />
              <select
                aria-label="Owner"
                value={owner}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">All owners</option>
                {owners.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
              <label className="inline">
                <input
                  type="checkbox"
                  checked={only}
                  onChange={(e) => {
                    limit(e.target.checked);
                    upcoming(false);
                  }}
                />
                Overdue only
              </label>
              <label className="inline">
                <input
                  type="checkbox"
                  checked={soon}
                  onChange={(e) => {
                    upcoming(e.target.checked);
                    limit(false);
                  }}
                />
                Due within 3 days
              </label>
            </div>
          </div>
          <Table
            heads={["Reference", "Next action", "Owner", "Waiting", "Due", ""]}
          >
            {items.map((x) => (
              <tr key={x.id}>
                <td>
                  {x.inquiry ? (
                    <>
                      <button
                        className="link"
                        onClick={() => p.go("Inquiries/record/" + x.inquiry)}
                      >
                        {x.id}
                      </button>
                      <small>{x.buyer}</small>
                    </>
                  ) : (
                    <Ref p={p} r={x} />
                  )}
                </td>
                <td className="wrap">
                  <strong>{x.title}</strong>
                  <small>{x.next}</small>
                  {x.tracking && (
                    <small>
                      {x.tracking} · Email #{x.letter}
                    </small>
                  )}
                  {x.reply && (
                    <button
                      className="link"
                      onClick={() => p.go("Mailbox/" + x.reply)}
                    >
                      Check reply #{x.reply}
                    </button>
                  )}
                </td>
                <td>{x.owner}</td>
                <td>{x.wait}d</td>
                <td>
                  {x.priority === "Escalated" ? (
                    <Badge tone="red" text="Escalated" />
                  ) : (
                    due(x.due, d.today)
                  )}
                  <small>{day(x.due, true)}</small>
                </td>
                <td>
                  <div className="row">
                    <button
                      onClick={() => {
                        if (x.category === "Portal review") return p.go("Partner Portals/" + x.key.slice(7));
                        if (x.mail) return p.go("Mailbox/" + x.mail);
                        if (x.inquiry)
                          return p.go("Inquiries/record/" + x.inquiry);
                        if (x.category === "Milestone")
                          return p.go(
                            x.advanced
                              ? "Advanced T&A/" +
                                  x.oid +
                                  "-" +
                                  x.line +
                                  "/" +
                                  x.advanced
                              : "T&A calendar/" + x.oid + "/" + x.line,
                          );
                        const order = orderOf(d, x);
                        if (order)
                          p.openIssue(order, x.line, {
                            key: x.key,
                            category: x.category,
                          });
                      }}
                    >
                      {x.mail
                        ? "Review mail"
                        : x.inquiry
                          ? "Inquiry"
                          : x.category === "Milestone"
                            ? "Plan"
                            : x.category === "Task"
                              ? "Tasks"
                              : x.key.startsWith("archive")
                                ? "Source"
                                : x.key === "qc"
                                  ? "Inspect"
                                  : x.key === "pp"
                                    ? "PP release"
                                    : "Review"}
                    </button>
                    {can && !x.inquiry && (
                      <button disabled={busy} onClick={() => compose(x)}>
                        {x.mail ? "Smart reply" : "Draft"}
                      </button>
                    )}
                    {can && !x.mail && (
                      <a
                        className="btn"
                        href={whatsappUrl(
                          `Follow-up on ${orderOf(d, x)?.code || x.id}${orderOf(d, x)?.ref ? ` (${orderOf(d, x)?.ref})` : ""}\n${x.title}: ${x.next}\nDue: ${day(x.due, true)}`,
                          partnerContact(
                            d,
                            x.factory || orderOf(d, x)?.buyer || x.buyer,
                          ),
                        )}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        WhatsApp
                      </a>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
          <footer>
            Overdue actions appear in the manager’s escalation list until
            resolved or rescheduled. Milestones appear within three days or when
            at risk.
          </footer>
        </section>
      ) : tab === "Workload" ? (
        <section className="card">
          <div className="heading">
            <h2>Owner workload</h2>
          </div>
          <Table
            heads={[
              "Owner",
              "Open",
              "Escalated",
              "Due within 3 days",
              "Next deadline",
            ]}
          >
            {owners.map((name) => {
              const list = tasks.filter((t) => t.owner === name);
              return (
                <tr key={name}>
                  <td>
                    <button
                      className="link"
                      onClick={() => {
                        filter(name);
                        change("Actions");
                        limit(false);
                        upcoming(false);
                        set("");
                      }}
                    >
                      {name}
                    </button>
                  </td>
                  <td>{list.length}</td>
                  <td>
                    {list.filter((t) => t.priority === "Escalated").length}
                  </td>
                  <td>
                    {
                      list.filter((t) =>
                        ["Due today", "Due soon"].includes(t.priority),
                      ).length
                    }
                  </td>
                  <td>{day(list[0].due, true)}</td>
                </tr>
              );
            })}
          </Table>
        </section>
      ) : tab === "Reply tracking" ? (
        <section className="card">
          <div className="heading">
            <h2>Reply tracking</h2>
            <select
              aria-label="Reply status"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              {["All", "Awaiting reply", "Reminder due", "Reply received"].map(
                (s) => (
                  <option key={s}>{s}</option>
                ),
              )}
            </select>
          </div>
          <Table
            heads={[
              "Sent message",
              "Owner",
              "Recipient",
              "Status",
              "Next step",
            ]}
            empty="No matching sent messages. Replies are checked in the connected mailbox folder."
          >
            {tracked
              .filter((x) => status === "All" || status === x.tracking)
              .map((x) => (
                <tr key={x.id}>
                  <td className="wrap">
                    <strong>{x.subject}</strong>
                    <small>
                      #{x.id} · {timestamp(x.acted)}
                    </small>
                  </td>
                  <td>{x.owner}</td>
                  <td>{x.recipient}</td>
                  <td>
                    <Badge
                      text={x.tracking}
                      tone={
                        x.reply
                          ? "green"
                          : x.tracking === "Reminder due"
                            ? "gold"
                            : "blue"
                      }
                    />
                    {x.replyDue && <small>{timestamp(x.replyDue)}</small>}
                  </td>
                  <td>
                    {x.reply ? (
                      <button onClick={() => p.go("Mailbox/" + x.reply)}>
                        {x.pendingReply ? "Review reply" : "Linked reply"} #
                        {x.reply}
                      </button>
                    ) : x.tracking === "Reminder due" && can ? (
                      <button
                        disabled={busy}
                        onClick={() =>
                          compose({
                            item: x.item,
                            mail: x.mail,
                            reminder_for: x.id,
                            recipient: x.recipient,
                          })
                        }
                      >
                        Prepare reminder
                      </button>
                    ) : x.mail ? (
                      <button onClick={() => p.go("Mailbox/" + x.mail)}>
                        View source
                      </button>
                    ) : (
                      "Monitor"
                    )}
                  </td>
                </tr>
              ))}
          </Table>
          <footer>
            Reminders become due after 48 hours. Verify the sender and link the
            reply before updating the order. Each reminder needs manager
            approval.
          </footer>
        </section>
      ) : (
        <Outbox p={p} rows={w.letters} />
      )}
      {title === "Reminder draft" && (
        <Modal
          title={v.mail ? "Smart reply · Mail #" + v.mail : title}
          close={dialog}
        >
          {v.mail && (
            <p>
              Check the sender and quoted details. AI rewriting uses recent
              messages from this sender.
            </p>
          )}
          <div className="between">
            <small>{v.mode}</small>
            {w.cloud && (
              <button
                disabled={busy || !!v.reminder_for || draftText !== v.text}
                title="Rewrites the original follow-up before manual edits"
                onClick={() => compose(v, true)}
              >
                <Sparkles />
                Rewrite with AI
              </button>
            )}
          </div>
          <form
            onSubmit={(e) => {
              const f = form(e);
              save(
                "letters",
                {
                  ...f,
                  item: v.item || v.id,
                  version: v.version,
                  reminder_for: v.reminder_for,
                },
                "Draft queued for approval",
              );
            }}
          >
            <label>
              Recipient
              <input
                name="recipient"
                type="email"
                required
                placeholder="merchandiser@example.com"
                defaultValue={v.recipient}
                readOnly={!!v.mail || !!v.reminder_for}
              />
            </label>
            <label>
              Subject
              <input
                name="subject"
                maxLength={180}
                required
                defaultValue={v.subject}
              />
            </label>
            <label>
              Message
              <textarea
                name="text"
                required
                rows={10}
                maxLength={4500}
                value={draftText}
                readOnly={busy}
                onChange={(e) => setDraftText(e.target.value)}
              />
            </label>
            <p>
              Check the facts and recipient. The manager reviews each draft
              before sending.
            </p>
            <div className="row wrap-row">
              <button className="primary" disabled={busy}>
                Queue for approval
              </button>
              {!v.mail && (
                <a
                  className="btn"
                  href={whatsappUrl(
                    draftText,
                    partnerContact(
                      d,
                      v.factory || orderOf(d, v)?.buyer,
                    ),
                  )}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open in WhatsApp
                </a>
              )}
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
function Briefing(p: Panel) {
  const [data, setData] = useState<Values>();
  const [failure, fail] = useState("");
  const [owner, setOwner] = useState("");
  useEffect(() => {
    let live = true;
    api("briefing")
      .then((value) => {
        if (live) {
          setData(value);
          fail("");
        }
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [p.d.revision]);
  if (failure) return <p role="alert">{failure}</p>;
  if (!data) return <p role="status">Building today’s briefing…</p>;
  const owners = [
    ...new Set<string>(
      [...data.priorities, ...data.shipments, ...data.email]
        .map((x: Values) => x.owner)
        .filter(Boolean),
    ),
  ].sort();
  const byOwner = (x: Values) => !owner || x.owner === owner;
  const open = (x: Values, tab?: string) => {
    if (x.mail) return p.go("Mailbox/" + x.mail);
    if (x.inquiry) return p.go("Inquiries/record/" + x.inquiry);
    const order = orderOf(p.d, x);
    if (order && x.category === "Milestone" && !tab)
      return p.go("T&A calendar/" + x.oid + "/" + x.line);
    if (order && x.category && !tab)
      return p.openIssue(order, x.line, { key: x.key, category: x.category });
    if (order) p.detail(order, x.line, tab);
  };
  return (
    <div className="stack">
      <section className="card pad stack">
        <div className="between">
          <h2>{day(data.date, true)} · Dhaka</h2>
          <div className="row wrap-row">
            <a className="btn" href={apiURL("briefing?format=xlsx")}>
              Download briefing
            </a>
            {p.id.full && (
              <button onClick={() => p.go("Report automation")}>
                Report automation
              </button>
            )}
          </div>
        </div>
        <div className="row wrap-row">
          <button onClick={() => p.go("Follow-ups/overdue")}>
            {data.signals.escalated} overdue
          </button>
          <button onClick={() => p.go("Follow-ups/upcoming")}>
            {data.signals.upcoming} due within 3 days
          </button>
          {p.id.full && (
            <button onClick={() => p.go("Follow-ups/replies")}>
              {data.signals.replies} replies to review
            </button>
          )}
          {p.id.full && (
            <button onClick={() => p.go("Follow-ups/reminders")}>
              {data.signals.reminders} reminders due
            </button>
          )}
        </div>
        <label>
          Owner
          <select value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">All owners</option>
            {owners.map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
      </section>
      <section className="card">
        <div className="heading">
          <h2>Priority actions</h2>
        </div>
        <Table
          heads={["Reference", "Action", "Owner", "Due", "Priority"]}
          empty="No actions due over the next three days."
        >
          {data.priorities.filter(byOwner).map((x: Values) => (
            <tr key={x.id}>
              <td>
                <button className="link" onClick={() => open(x)}>
                  {x.reference}
                </button>
              </td>
              <td className="wrap">
                <b>{x.title}</b>
                <small>{x.next}</small>
              </td>
              <td>{x.owner}</td>
              <td>{day(x.due, true)}</td>
              <td>
                <Badge
                  text={x.priority}
                  tone={x.priority === "Escalated" ? "red" : "gold"}
                />
              </td>
            </tr>
          ))}
        </Table>
      </section>
      <section className="card">
        <div className="heading">
          <h2>Shipment watch</h2>
        </div>
        <Table
          heads={[
            "Reference",
            "Style",
            "Owner",
            "Delivery",
            "Unshipped",
            "Shipment hold",
            "Forecast",
          ]}
          empty="No open shipments due within seven days."
        >
          {data.shipments.filter(byOwner).map((x: Values) => (
            <tr key={x.oid + "/" + x.line}>
              <td>
                <button className="link" onClick={() => open(x, "Production")}>
                  {x.reference}
                </button>
              </td>
              <td>{x.style}</td>
              <td>{x.owner}</td>
              <td>{day(x.due, true)}</td>
              <td>
                {x.remaining == null ? "Pending approval" : fmt(x.remaining)}
              </td>
              <td className="wrap">{x.hold || "—"}</td>
              <td>
                <button
                  className="link"
                  onClick={() =>
                    p.go(
                      "Shipment Management/prediction/" + x.oid + "-" + x.line,
                    )
                  }
                >
                  {x.forecast}
                </button>
                {x.projected_dispatch && (
                  <small>{day(x.projected_dispatch, true)}</small>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </section>
      {p.id.full && (
        <section className="card">
          <div className="heading">
            <h2>Email to review</h2>
          </div>
          <Table
            heads={["Message", "Owner", "Status", ""]}
            empty="No replies or reminders due."
          >
            {data.email.filter(byOwner).map((x: Values) => (
              <tr key={x.id}>
                <td className="wrap">{x.subject}</td>
                <td>{x.owner}</td>
                <td>{x.tracking}</td>
                <td>
                  <button
                    onClick={() =>
                      p.go(
                        x.reply ? "Mailbox/" + x.reply : "Follow-ups/reminders",
                      )
                    }
                  >
                    {x.reply ? "View reply" : "Open reminders"}
                  </button>
                </td>
              </tr>
            ))}
          </Table>
        </section>
      )}
    </div>
  );
}

function Reports(p: Panel) {
  const { manager, w, save, busy, id } = p;
  const s = w.schedule;
  const [scheduleState, setScheduleState] = useState<Values>();
  useEffect(() => {
    if (!manager) return;
    let active = true;
    api("schedule")
      .then((data) => {
        if (active) setScheduleState(data);
      })
      .catch(() => {
        if (active) setScheduleState(undefined);
      });
    return () => {
      active = false;
    };
  }, [manager, w]);
  return (
    <>
      {id.full ? (
        <section className="card">
          <div className="heading">
            <h2>Monitoring workbooks</h2>
            <div className="row">
              {[1, 7].map((n) => (
                <button
                  disabled={busy}
                  key={n}
                  onClick={() => save("brief/" + n, {}, "Workbook ready")}
                >
                  <Plus />
                  Generate {n === 1 ? "daily" : "weekly"}
                </button>
              ))}
            </div>
          </div>
          <div className="pad stack">
            <div className="row">
              {[
                "Management summary",
                "Period comparison",
                "Actions by owner",
                "Production gaps",
                "Data exceptions",
              ].map((x) => (
                <span key={x} className="chip">
                  <Check /> {x}
                </span>
              ))}
            </div>
            {manager && scheduleState && (
              <div className="facts">
                <span>
                  Latest scheduled snapshot · {scheduleState.latest || "None"}
                </span>
                <span>
                  Last due check ·{" "}
                  {scheduleState.checked.at
                    ? timestamp(scheduleState.checked.at)
                    : "Waiting"}
                </span>
                {scheduleState.checked.error && (
                  <span role="status">{scheduleState.checked.error}</span>
                )}
              </div>
            )}
            {manager ? (
              <form
                key={JSON.stringify(s)}
                onSubmit={(e) => {
                  const a = form(e);
                  save(
                    "schedule",
                    {
                      daily: !!a.daily,
                      weekly: !!a.weekly,
                      time: a.time,
                      weekday: Number(a.weekday),
                      recipient: a.recipient,
                    },
                    "Schedule saved",
                  );
                }}
              >
                <div className="grid">
                  <label className="inline">
                    <input
                      type="checkbox"
                      name="daily"
                      defaultChecked={s.daily}
                    />
                    Daily report
                  </label>
                  <label className="inline">
                    <input
                      type="checkbox"
                      name="weekly"
                      defaultChecked={s.weekly}
                    />
                    Weekly report
                  </label>
                  <label>
                    Time in Dhaka
                    <input
                      type="time"
                      name="time"
                      max="23:30"
                      step={1800}
                      defaultValue={s.time}
                      required
                    />
                  </label>
                  <label>
                    Weekly run
                    <select name="weekday" defaultValue={s.weekday}>
                      {[
                        "Monday",
                        "Tuesday",
                        "Wednesday",
                        "Thursday",
                        "Friday",
                        "Saturday",
                        "Sunday",
                      ].map((x, i) => (
                        <option value={i} key={x}>
                          {x}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label>
                  Suggested recipient
                  <input
                    type="email"
                    name="recipient"
                    defaultValue={s.recipient}
                    placeholder="Assign during approval"
                  />
                </label>
                <p>
                  Cloud schedules run on the hour and half hour in Dhaka. Choose
                  a time on or before 23:30. The manager reviews each report
                  before sending.
                </p>
                <div>
                  <button className="primary" disabled={busy}>
                    Save schedule
                  </button>
                </div>
              </form>
            ) : (
              <p>
                The manager can configure automatic reports and approve
                delivery.
              </p>
            )}
          </div>
        </section>
      ) : (
        <p>
          Workspace-wide snapshots require unrestricted buyer access. Export
          assigned orders from Reports.
        </p>
      )}
      {id.full && <Outbox p={p} rows={w.reports} />}
    </>
  );
}
function Security(p: Panel) {
  const { w, d, id, manager, run, busy, dialog, title, Modal, save } = p;
  const [tab, change] = useState(
      manager && location.hash.endsWith("/operations")
        ? "Operations"
        : "Account",
    ),
    [signIns, setSignIns] = useState<Values[]>([]),
    [health, setHealth] = useState<Values>(),
    [updated, refreshHealth] = useState(0),
    [people, staff] = useState<Values[]>([]),
    [events, list] = useState<Values[]>([]),
    [v, pick] = useState<Values>({}),
    [secret, show] = useState(""),
    [q, set] = useState(""),
    [skip, move] = useState(0),
    [sessionRows, setSessions] = useState<Values[]>([]);
  const sessions = () => api("sessions").then(setSessions);
  useEffect(() => {
    if (tab !== "Account") return;
    let active = true;
    api("sessions")
      .then((rows) => {
        if (active) setSessions(rows);
      })
      .catch((e) => {
        if (active) p.notify(e.message);
      });
    return () => {
      active = false;
    };
  }, [tab, id.login]);
  useEffect(() => {
    if (!manager) return;
    let active = true;
    const t = setTimeout(
      () =>
        run(async () => {
          if (tab === "Employees") {
            const a = await api("staff");
            if (active) staff(a);
          }
          if (tab === "Activity") {
            const a = await api(
              "activity?q=" + encodeURIComponent(q) + "&offset=" + skip,
            );
            if (active) list(a);
          }
        }),
      180,
    );
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [w, tab, q, skip]);
  useEffect(() => {
    if (!manager || tab !== "Operations") return;
    let active = true;
    run(async () => {
      const [health, review] = await Promise.all([
        api("system-health"),
        api("security/review"),
      ]);
      if (active) {
        setHealth(health);
        setSignIns(review.login);
      }
    });
    return () => {
      active = false;
    };
  }, [manager, tab, updated]);
  const edit = (r: Values = {}) => {
    pick(r);
    dialog(r.login ? "Edit employee" : "New employee");
  };
  return (
    <>
      {manager && (
        <Tabs
          options={["Account", "Employees", "Activity", "Operations"]}
          value={tab}
          change={change}
        />
      )}
      {tab === "Operations" && manager && (
        <>
          <section className="card pad stack" aria-label="System health">
            <div className="between">
              <h2>System health</h2>
              <button
                disabled={busy}
                onClick={() => refreshHealth(updated + 1)}
              >
                Refresh health
              </button>
            </div>
            {health && (
              <>
                <div className="row wrap-row">
                  <Badge text={"Database · " + health.database} tone="green" />
                  <Badge
                    text={health.worker_mode + " · " + health.worker_status}
                    tone={health.worker_status === "Current" ? "green" : "gold"}
                  />
                  <Badge
                    text={"Mailbox · " + health.mailbox_status}
                    tone={
                      health.mailbox_status === "Current" ? "green" : "gold"
                    }
                  />
                </div>
                <small>
                  Automation checked{" "}
                  {health.automation.at ? timestamp(health.automation.at) : "—"}{" "}
                  · Last mailbox sync{" "}
                  {health.mailbox_last ? timestamp(health.mailbox_last) : "—"}
                </small>
                {health.report_check?.error && (
                  <p role="alert">{health.report_check.error}</p>
                )}
                <div className="row wrap-row">
                  <button onClick={() => p.go("Report automation")}>
                    Report automation
                  </button>
                  <button onClick={() => p.go("Follow-ups/delivery-review")}>
                    {health.delivery_review} deliveries to reconcile
                  </button>
                  <button onClick={() => p.go("AI gateway")}>
                    AI request monitoring
                  </button>
                </div>
              </>
            )}
          </section>
          <section className="card">
            <div className="heading">
              <h2>Sign-in review · last 24 hours</h2>
            </div>
            <Table
              heads={[
                "Account",
                "Failed",
                "Rate limited",
                "Latest attempt",
                "Review",
              ]}
              empty="No failed sign-ins in the last 24 hours."
            >
              {signIns.map((row) => (
                <tr key={row.actor}>
                  <td>{row.actor}</td>
                  <td>{row.failed}</td>
                  <td>{row.limited}</td>
                  <td>{timestamp(row.last)}</td>
                  <td>
                    {row.needs_review ? (
                      <Badge text="Review" tone="gold" />
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          </section>
        </>
      )}
      {id.demo && !id.public_demo && (
        <section className="card pad stack">
          <h2>
            <ShieldCheck />
            Demo workspace
          </h2>
          <p>
            Switch to Manager from the profile menu and use Set passwords in AI
            gateway before creating staff accounts or enabling two-factor
            authentication.
          </p>
          <div>
            <button onClick={() => p.go("AI gateway")}>
              Open AI gateway <ArrowRight />
            </button>
          </div>
        </section>
      )}
      {tab === "Account" && (
        <section className="card pad stack">
          <h2>
            {id.users[id.role!]} · {id.department}
          </h2>
          <p>
            {id.masked
              ? "Production access · commercial terms and source evidence are masked."
              : id.full
                ? "All buyers in this workspace"
                : "Only assigned buyers are visible."}
          </p>
          <div className="entry stack">
            <h2>Active sessions</h2>
            {sessionRows.map((row) => (
              <div className="between" key={row.key}>
                <span>
                  {row.current ? "This session" : "Other session"} · Started{" "}
                  {timestamp(row.created)}
                </span>
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("sessions/revoke", {
                        key: row.key,
                      });
                      if (result.current) {
                        location.replace("/?login");
                        return;
                      }
                      await sessions();
                    })
                  }
                >
                  {row.current ? "Sign out" : "Revoke session"}
                </button>
              </div>
            ))}
          </div>
          <div className="entry stack">
            <h2>
              Authenticator app{" "}
              <Badge
                text={id.otp ? "Enabled" : "Off"}
                tone={id.otp ? "green" : "gray"}
              />
            </h2>
            {!secret && !id.otp ? (
              <div>
                <button
                  disabled={busy || id.demo}
                  onClick={() =>
                    run(async () =>
                      show((await api("otp", { action: "begin" })).secret),
                    )
                  }
                >
                  Set up two-factor login
                </button>
              </div>
            ) : (
              <form
                onSubmit={(e) => {
                  const a = form(e);
                  run(async () => {
                    await api("otp", {
                      action: id.otp ? "disable" : "confirm",
                      code: a.code,
                    });
                    location.reload();
                  });
                }}
              >
                {secret && (
                  <>
                    <p>
                      Enter this setup key in your authenticator app. Use a
                      six-digit, 30-second time-based account. Store the key
                      securely. Setup expires after ten minutes.
                    </p>
                    <code>{secret}</code>
                  </>
                )}
                <label>
                  Current authenticator code
                  <input
                    name="code"
                    required
                    pattern="[0-9]{6}"
                    inputMode="numeric"
                  />
                </label>
                <button disabled={busy}>
                  {id.otp ? "Disable and sign out" : "Enable and sign out"}
                </button>
              </form>
            )}
          </div>
        </section>
      )}
      {tab === "Employees" && (
        <section className="card">
          <div className="heading">
            <h2>
              <UsersRound />
              Employee accounts
            </h2>
            <button
              className="primary"
              disabled={id.demo}
              onClick={() => edit()}
            >
              <Plus />
              New employee
            </button>
          </div>
          <Table
            heads={["Name", "Department", "Buyers", "Access", ""]}
            empty="No individual employee logins yet."
          >
            {people.map((x) => (
              <tr key={x.login}>
                <td>
                  {x.name}
                  <small>{x.login}</small>
                </td>
                <td>{x.department}</td>
                <td className="wrap">{x.buyers.join(", ") || "All buyers"}</td>
                <td>
                  <Badge
                    text={x.active ? "Active" : "Disabled"}
                    tone={x.active ? "green" : "gray"}
                  />
                </td>
                <td>
                  <button onClick={() => edit(x)}>Edit</button>
                </td>
              </tr>
            ))}
          </Table>
          <footer>
            Creating the first employee disables both shared staff logins. The
            manager keeps administrative access.
          </footer>
        </section>
      )}
      {tab === "Activity" && (
        <section className="card">
          <div className="heading">
            <Query
              value={q}
              set={(x) => {
                set(x);
                move(0);
              }}
              placeholder="User, action or xlsx"
            />
            <button onClick={() => run(p.reload)}>
              <RefreshCw />
              Refresh
            </button>
          </div>
          <Table heads={["Dhaka time", "User", "Event", "HTTP"]}>
            {events.map((x) => (
              <tr key={x.id}>
                <td>{timestamp(x.at)}</td>
                <td>{x.actor}</td>
                <td className="wrap">{x.event}</td>
                <td>
                  <Badge
                    text={String(x.status)}
                    tone={x.status >= 400 ? "red" : "green"}
                  />
                </td>
              </tr>
            ))}
          </Table>
          <footer>
            <button disabled={!skip} onClick={() => move(skip - 100)}>
              Previous
            </button>
            {skip + 1}–{skip + events.length}
            <button
              disabled={events.length < 100}
              onClick={() => move(skip + 100)}
            >
              Next
            </button>
          </footer>
        </section>
      )}
      {title && (
        <Modal title={title} close={dialog}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const body = Object.fromEntries(f);
              save(
                "staff",
                {
                  ...body,
                  buyers: f.getAll("buyers"),
                  active: f.has("active"),
                  version: v.version || 0,
                  password: body.password || null,
                },
                "Employee saved",
              );
            }}
          >
            <div className="grid">
              <label>
                Login
                <input
                  required
                  name="login"
                  minLength={3}
                  maxLength={40}
                  readOnly={!!v.login}
                  defaultValue={v.login}
                />
              </label>
              <label>
                Full name
                <input name="name" required defaultValue={v.name} />
              </label>
              <label>
                Department
                <select name="department" defaultValue={v.department}>
                  <option>Reporting</option>
                  <option>Merchandising</option>
                  <option>Production</option>
                  <option>QA</option>
                  <option>Commercial</option>
                  <option>Finance</option>
                </select>
              </label>
              <label>
                {v.login ? "New password (optional)" : "Password"}
                <input
                  type="password"
                  autoComplete="new-password"
                  name="password"
                  minLength={12}
                  required={!v.login}
                />
              </label>
            </div>
            <p>
              QA signs off inspections, Commercial releases shipments, and Finance posts accounting records. Reporting enters evidence and Merchandising approves PO changes.
              Production can update counts and sees masked order data. Selecting
              individual buyers restricts access and hides the shared mailbox.
            </p>
            <fieldset>
              <legend>Buyer access · leave empty for all</legend>
              {d.partners
                .filter((t) => t.kind === "Buyer")
                .map((t) => (
                  <label key={t.name} className="inline">
                    <input
                      type="checkbox"
                      name="buyers"
                      value={t.name}
                      defaultChecked={v.buyers?.includes(t.name)}
                    />
                    {t.name}
                  </label>
                ))}
            </fieldset>
            <label className="inline">
              <input
                name="active"
                type="checkbox"
                defaultChecked={v.active ?? true}
              />
              Active account
            </label>
            <button className="primary" disabled={busy}>
              Save employee
            </button>
          </form>
          {v.login && (
            <button
              disabled={busy}
              onClick={() => {
                if (
                  confirm(
                    "Reset this employee's authenticator and sign them out?",
                  )
                )
                  save(
                    "otp",
                    { action: "reset", employee: v.login },
                    "Authenticator reset",
                  );
              }}
            >
              Reset authenticator
            </button>
          )}
        </Modal>
      )}
    </>
  );
}

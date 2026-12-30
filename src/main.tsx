import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type FormEvent,
} from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  Info,
  Mail,
  Waypoints,
  ClipboardList,
  Files,
  ListChecks,
  ChartNoAxesCombined,
  Users,
  Plus,
  Download,
  Search,
  Menu,
  ChevronsUpDown,
  ChevronRight,
  ArrowRight,
  ArrowLeft,
  Box,
  TriangleAlert,
  Clock3,
  Factory,
  X,
  SlidersHorizontal,
  FileCheck2,
  PanelLeft,
  FileUp,
  Bell,
  CheckCircle2,
  LogOut,
  Layers3,
  RefreshCw,
  ChevronLeft,
  type LucideIcon,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { Work, extra } from "./work";
import { Portal } from "./portal";
import { Automation } from "./automation";
import "./automation.css";
import { Detail } from "./detail";
import { FactoryFloor } from "./floor";
import { useFloorSync } from "./floor-sync";
import { Forms } from "./forms";
import { Badge, Empty, Meter, tones, MailReview } from "./shared";
import {
  companyQuery,
  specialist,
  demoChoice,
  api,
  updates,
  fmt,
  day,
  roles,
  summary,
  offset,
  type Identity,
  type Partner,
  type Order,
  factoryName,
  type Data,
  type Line,
  type Values,
  type Issue,
} from "./data";

const menu: [string, LucideIcon][] = [
  ["Overview", LayoutDashboard],
  ["Orders", ClipboardList],
  ["Document inbox", Files],
  ["Review queue", ListChecks],
  ["Production", Factory],
  ["Reports", ChartNoAxesCombined],
  ["Partners", Users],
  ["Mailbox", Mail],
  ["AI gateway", Waypoints],
];
const workMenu = Object.entries(extra).map(
  ([name, [icon]]) => [name, icon] as [string, LucideIcon],
);
const tabs = [
  "Verification",
  "PO revisions",
  "Documents",
  "Production",
  "Tasks",
  "History",
];
const names: Record<string, string> = {
  Navy: "#273b62",
  Sage: "#729882",
  Sand: "#c4a479",
  Sky: "#83b5d2",
  Charcoal: "#485362",
  Olive: "#868859",
  Clay: "#b97454",
  Lavender: "#a397c6",
  Cobalt: "#3e63a8",
  Brick: "#a34848",
  Ink: "#324660",
  Amber: "#dda44f",
};
function Brand() {
  return (
    <a
      className="brand"
      href="/about/"
      title="About MerchPilot"
      aria-label="MerchPilot home"
    >
      <img src="/mark.svg" alt="" width="32" />
      <span>
        MerchPilot
        <small>Your AI-Powered Merchandising Partner.</small>
      </span>
    </a>
  );
}
function Product({ l }: { l: Line }) {
  let c = names[l.color] || "#52789a";
  return (
    <span className="product" style={{ background: c + "16" }}>
      <svg viewBox="0 0 36 36" width="30" aria-hidden="true">
        {/pants|trouser/i.test(l.style) ? (
          <path fill={c} d="M10 4H26L29 32H20L18 13 16 32H7Z" />
        ) : (
          <>
            <path
              fill={c}
              d="M12 5Q18 10 24 5L29 7 35 15 29 20 26 17V32H10V17L7 20 1 15 7 7Z"
            />
            <path fill="#0002" d="M10 12l2 18h12l2-18v20H10Z" />
            <path stroke="#fff8" fill="none" d="M12 5q6 12 12 0" />
            {/jacket|shirt|hoodie|polo/i.test(l.style) && (
              <path stroke="#fff8" d="M18 10v21M12 17h4m4 0h4" />
            )}
          </>
        )}
      </svg>
    </span>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      aria-label={title}
    >
      <div className="heading">
        <h2>{title}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
function Trend({ orders, data }: { orders: Order[]; data: Data }) {
  const [width, setWidth] = useState(640);
  const plot = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const ob = new ResizeObserver(([e]) =>
      setWidth(Math.max(250, e.contentRect.width)),
    );
    ob.observe(plot.current!);
    return () => ob.disconnect();
  }, []);
  const [n, setN] = useState(7),
    [hover, setHover] = useState(-1);
  const series = ["Sewing", "Packing"],
    colors = ["#07876d", "#8471e7"];
  const pts = Array.from({ length: n }, (_, i) =>
    offset(data.today, i - n + 1),
  ).map((d) => ({
    date: d,
    nums: series.map((k) =>
      data.changes.reduce(
        (v, r) =>
          r.date === d && orders.some((o) => o.id === r.id)
            ? v + r.values[k]
            : v,
        0,
      ),
    ),
  }));
  const step = Math.max(
      1,
      Math.ceil(Math.max(...pts.flatMap((p) => p.nums)) / 400) * 100,
    ),
    x = (i: number) => 46 + (570 * i) / (n - 1),
    y = (v: number) => 174 - (154 * v) / (step * 4);
  return (
    <section className="card trend">
      <div className="heading">
        <h2>Production activity</h2>
        <select
          aria-label="Chart period"
          value={n}
          onChange={(e) => {
            setN(+e.target.value);
            setHover(-1);
          }}
        >
          {[7, 14, 30].map((i) => (
            <option key={i} value={i}>
              Last {i} days
            </option>
          ))}
        </select>
      </div>
      <div className="legend">
        {series.map((k, j) => (
          <span key={k}>
            <i style={{ background: colors[j] }} />
            {k}
          </span>
        ))}
        <small>Pieces per day</small>
      </div>
      <div className="plot" ref={plot} onMouseLeave={() => setHover(-1)}>
        <svg
          viewBox="0 0 640 206"
          preserveAspectRatio="none"
          role="img"
          aria-label="Daily sewing and packing output"
          onMouseMove={(e) => {
            let r = e.currentTarget.getBoundingClientRect();
            setHover(
              Math.min(
                n - 1,
                Math.max(
                  0,
                  Math.round(
                    ((((e.clientX - r.left) * 640) / r.width - 46) / 570) *
                      (n - 1),
                  ),
                ),
              ),
            );
          }}
        >
          {[0, 1, 2, 3, 4].map((a) => (
            <g key={a}>
              <path
                d={"M46 " + y(a * step) + " H616"}
                stroke="#dde5e7"
                strokeDasharray="4 4"
              />
              <text
                transform={
                  "translate(34 0) scale(" +
                  640 / width +
                  " 1) translate(-34 0)"
                }
                x="34"
                y={y(a * step) + 4}
                textAnchor="end"
              >
                {width < 500 && a * step >= 1000
                  ? +((a * step) / 1000).toFixed(1) + "k"
                  : fmt(a * step)}
              </text>
            </g>
          ))}
          {pts.map(
            (p, i) =>
              i % Math.ceil(n / (width < 435 ? 4 : 7)) === 0 && (
                <text
                  transform={
                    "translate(" +
                    x(i) +
                    " 0) scale(" +
                    640 / width +
                    " 1) translate(" +
                    -x(i) +
                    " 0)"
                  }
                  key={i}
                  x={x(i)}
                  y="200"
                  textAnchor="middle"
                >
                  {day(p.date)}
                </text>
              ),
          )}
          {colors.map((color, j) => {
            let d = pts
              .map((p, i) =>
                i
                  ? "C " +
                    (x(i) + x(i - 1)) / 2 +
                    " " +
                    y(pts[i - 1].nums[j]) +
                    " " +
                    (x(i) + x(i - 1)) / 2 +
                    " " +
                    y(p.nums[j]) +
                    " " +
                    x(i) +
                    " " +
                    y(p.nums[j])
                  : "M46 " + y(p.nums[j]),
              )
              .join(" ");
            return (
              <g key={color}>
                <defs>
                  <linearGradient id={"fade" + j} x2="0" y2="1">
                    <stop stopColor={color} stopOpacity=".18" />
                    <stop offset="100%" stopColor={color} stopOpacity=".01" />
                  </linearGradient>
                </defs>
                <path fill={"url(#fade" + j + ")"} d={d + " L616 174 H46 Z"} />
                <path strokeWidth="2.6" stroke={color} fill="none" d={d} />
                {pts.map(
                  (p, i) =>
                    (i === hover || n === 7) && (
                      <circle
                        key={i}
                        cx={x(i)}
                        cy={y(p.nums[j])}
                        r="4"
                        fill={color}
                        stroke="#fff"
                        strokeWidth="2"
                      />
                    ),
                )}
              </g>
            );
          })}
        </svg>
        {pts[hover] && (
          <div
            className="tip"
            style={{ left: Math.min(73, (100 * x(hover)) / 640) + "%" }}
          >
            {day(pts[hover].date)}
            <br />
            Sewn {fmt(pts[hover].nums[0])}
            <br />
            Packed {fmt(pts[hover].nums[1])}
          </div>
        )}
      </div>
    </section>
  );
}
import { ActivateCompany, CompanyWorkspace } from "./saas";

function App() {
  const signInPage = new URLSearchParams(location.search).has("login");
  const [id, identity] = useState<Identity>(),
    [d, setD] = useState<Data>(),
    [pendingMail, setPendingMail] = useState(0),
    [syncError, setSyncError] = useState(false),
    [alerts, setAlerts] = useState<Values>({}),
    [route, nav] = useState(location.hash.slice(1) || "Overview"),
    [mobile, setMobile] = useState(false),
    [userMenu, setUser] = useState(false);
  const [filters, filter] = useState<Values>({}),
    [show, toggle] = useState(false),
    [page, paginate] = useState(0);
  const [modal, open] = useState(""),
    [error, fail] = useState(""),
    [toast, notify] = useState(""),
    [busy, block] = useState(false),
    [selected, pick] = useState<Values>({});
  const [events, setEvents] = useState<Values[]>([]),
    [status, choose] = useState("All"),
    [query, search] = useState(""),
    [docId, focusDoc] = useState(0);
  const [target, num = "0", line = "0", section = "Verification"] =
    decodeURIComponent(route).split("/");
  const screen =
    id?.masked &&
    !["Production", "Factory floor", "Orders", "T&A calendar", "Security"].includes(target)
      ? "Production"
      : id && !id.full && ["Mailbox", "AI gateway"].includes(target)
        ? "Overview"
        : target;
  const tab = id?.masked ? "Production" : section;
  const workpage = Object.hasOwn(extra, screen)
    ? (screen as keyof typeof extra)
    : null;
  const [period, periodSet] = useState(1),
    [end, endSet] = useState(""),
    [first, setFirst] = useState(""),
    [reportView, setReportView] = useState(
      decodeURIComponent(location.hash) === "#Reports/Data exceptions"
        ? "Data exceptions"
        : "Monitoring",
    ),
    [report, setReport] = useState<{
      title: string;
      rows: Values[];
      links: [number, number][];
      preview: string;
    }>();
  const [partnerType, setPartnerType] = useState("All"),
    [partnerStatus, setPartnerStatus] = useState("All");
  const current =
      screen === "Orders" ? d?.orders.find((o) => o.id === +num) : undefined,
    l = current?.lines[+line];
  const role = id?.role || "",
    can = role !== "manager" && !id?.masked && !specialist(id),
    review = role === "reviewer";
  const nextStatus = useRef("All");
  const go = (s: string, state = "All") => {
    if (s === "Reports/Data exceptions") {
      setReportView("Data exceptions");
      filter({});
    }
    if (s.startsWith("Partners/")) {
      setPartnerType("All");
      setPartnerStatus("All");
    }
    nextStatus.current = state;
    location.hash = s;
    setMobile(false);
    setUser(false);
    open("");
    fail("");
    search("");
    choose(state);
    paginate(0);
  };
  const detail = (o: Order, i = 0, t = tabs[0], doc = 0) => {
    focusDoc(doc);
    go("Orders/" + o.id + "/" + i + "/" + t);
  };
  const generation = useRef(0);
  const reload = async (background = false) => {
    const request = ++generation.current;
    const fresh: Data = await api("data");
    if (
      request !== generation.current ||
      (background && document.querySelector("dialog[open],form:focus-within"))
    )
      return fresh;
    if (background && fresh.login !== id?.login) {
      location.reload();
      return fresh;
    }
    if (demoChoice !== null) history.replaceState(null, "", "/?demo=1" + location.hash);
    else if (signInPage) history.replaceState(null, "", "/" + companyQuery + location.hash);
    setSyncError(false);
    setD(fresh);
    setAlerts({
      deadlines: fresh.deadlines,
      inquiries: fresh.inquiries,
      approval: fresh.approval,
    });
    return fresh;
  };
  useFloorSync(id?.role && !id.public_demo && screen !== "Factory floor" ? id.login : "", async results => {
    updates?.postMessage("refresh");
    await reload(true);
    notify(results.length + " floor operations synced");
  });
  const login = async (r: string, p = "", code = "") => {
    let s = await api("login", { role: r, password: p, code });
    identity(s);
    setUser(false);
    setMobile(false);
    if (s.company?.status !== "Expired") await reload();
  };
  const start = async () => {
    if (demoChoice && Object.hasOwn(roles, demoChoice)) {
      await login(demoChoice);
      return;
    }
    let s = await api("session");
    identity(s);
    if (signInPage || s.company?.status === "Expired") return;
    if (s.role) await reload();
    else if (s.demo) await login("assistant");
  };
  const attempt = async (fn: () => Promise<any>) => {
    fail("");
    block(true);
    try {
      await fn();
    } catch (e: any) {
      fail(e.message);
    } finally {
      block(false);
    }
  };
  const showModal = (m: string, props: Values = {}) => {
    fail("");
    pick(props);
    open(m);
  };
  const reset = () => {
    filter({});
    choose("All");
    paginate(0);
  };
  useEffect(() => {
    attempt(start);
    const change = () => {
      search("");
      nav(location.hash.slice(1) || "Overview");
      setMobile(false);
      open("");
      paginate(0);
      choose(nextStatus.current);
      nextStatus.current = "All";
      setUser(false);
      window.scrollTo(0, 0);
    };
    const kb = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        showModal("Find an order");
      }
      if (e.key === "Escape") {
        setMobile(false);
        setUser(false);
      }
    };
    window.addEventListener("hashchange", change);
    window.addEventListener("keydown", kb);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("keydown", kb);
    };
  }, []);
  useEffect(() => {
    if (!role || !d || busy) return;
    let active = true,
      checking = false;
    async function checkInbox() {
      if (document.hidden || checking || !active) return;
      checking = true;
      try {
        const next = await api("alerts");
        if (!active) return;
        if (next.login && next.login !== id?.login) {
          location.reload();
          return;
        }
        if (screen !== "Mailbox") setPendingMail(next.pending);
        setSyncError(false);
        setAlerts(next);
        if (next.revision && next.revision !== d!.revision) {
          if (document.querySelector("dialog[open],form:focus-within")) {
            notify("Workspace changed. Finish or close the form to refresh.");
          } else await reload(true);
        }
      } catch {
        if (active) setSyncError(true);
      } finally {
        checking = false;
      }
    }
    checkInbox();
    const timer = setInterval(checkInbox, 30000);
    document.addEventListener("visibilitychange", checkInbox);
    window.addEventListener("focus", checkInbox);
    updates?.addEventListener("message", checkInbox);
    document.addEventListener("close", checkInbox, true);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", checkInbox);
      window.removeEventListener("focus", checkInbox);
      updates?.removeEventListener("message", checkInbox);
      document.removeEventListener("close", checkInbox, true);
    };
  }, [role, screen, d, busy]);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => notify(""), 3000);
    return () => clearTimeout(t);
  }, [toast]);
  useEffect(() => {
    if (!current || tab !== "History") return;
    let live = true;
    api("orders/" + current.id + "/events")
      .then((rows) => {
        if (live) setEvents(rows);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [current, tab]);
  useEffect(() => {
    if (d && screen === "Reports") {
      let alive = true;
      setReport(undefined);
      api("report", reportRequest("json"))
        .then((r) => {
          if (alive) setReport(r);
        })
        .catch((e) => {
          if (alive) fail(e.message);
        });
      return () => {
        alive = false;
      };
    }
  }, [d, screen, filters, period, end, first, reportView]);
  if (id?.role && id.company?.status === "Expired")
    return <main className="company-expired">
      <div className="toolbar">
        <Brand />
        <button onClick={() => attempt(async () => { await api("logout", {}); location.reload(); })}>
          Sign out
        </button>
      </div>
      <CompanyWorkspace id={id} />
    </main>;
  if (!d || !id?.role)
    return (
      <div className="login">
        <section className="card">
          <Brand />
          {error && <p role="alert">{error}</p>}
          {demoChoice !== null && error && !id ? (
            <a className="btn" href="/?login">Back to sign in</a>
          ) : id?.role && signInPage ? (
            <div className="stack">
              <h1>Welcome back</h1>
              <p>
                Signed in as {id.users[id.role]} · {roles[id.role]}
              </p>
              <button
                className="primary"
                disabled={busy}
                onClick={() => attempt(reload)}
              >
                Continue to workspace
              </button>
            </div>
          ) : id?.demo && signInPage ? (
            <div className="stack">
              <h1>Sign in</h1>
              <p>Try a role in the demo workspace.</p>
              <div className="login-shortcuts" role="group" aria-label="Demo roles">
                {Object.entries(roles).map(([role, label]) => (
                  <button key={role} className="btn" disabled={busy} onClick={() => attempt(() => login(role))}>
                    Demo as {label}
                  </button>
                ))}
              </div>
            </div>
          ) : id && !id.demo ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const inputs = new FormData(e.currentTarget);
                const submitter = (e.nativeEvent as SubmitEvent).submitter;
                const shortcut = submitter instanceof HTMLButtonElement ? submitter.value : "";
                const username = shortcut || String(inputs.get("username") || "").trim().toLowerCase();
                if (!username) {
                  fail("Enter your employee login or choose a role below.");
                  e.currentTarget.querySelector<HTMLInputElement>('[name="username"]')?.focus();
                  return;
                }
                attempt(() => login(username, String(inputs.get("password")), String(inputs.get("code") || "")));
              }}
            >
              <h1>{id.company ? "Sign in to " + id.company.name : "Sign in"}</h1>
              <input
                name="username"
                autoComplete="username"
                aria-label="Employee login"
                placeholder={id.company ? "Manager or employee login" : "Employee login (if assigned)"}
              />
              <input
                required
                type="password"
                name="password"
                autoComplete="current-password"
                aria-label="Password"
                placeholder="Password"
              />
              <input
                name="code"
                inputMode="numeric"
                autoComplete="one-time-code"
                aria-label="Authenticator code"
                placeholder="2FA code if enabled"
                maxLength={6}
              />
              <button className="primary" disabled={busy}>
                Sign in
              </button>
              <div className="login-shortcuts" role="group" aria-label="Quick sign-in">
                {(id.sign_in_roles || (id.company ? ["manager"] : Object.keys(roles))).map((role) => (
                  <button key={role} type="submit" className="btn" value={role} disabled={busy}>
                    Sign in as {roles[role]}
                  </button>
                ))}
              </div>
              <a className="partner-sign-in" href={companyQuery ? companyQuery + "&portal=1" : "?portal=1"}>
                Buyer or factory sign-in
              </a>
            </form>
          ) : (
            <button onClick={() => attempt(start)}>
              {error ? "Retry" : "Loading workspace…"}
            </button>
          )}
          {id?.public_demo_available && !id.demo && (
            <div className="login-public-demo">
              <h2>Try the demo</h2>
              <p>Practice with your own temporary sample workspace.</p>
              <div className="login-shortcuts" role="group" aria-label="Demo roles">
                {["manager", "reviewer", "assistant"].map((role) => (
                  <a key={role} className="btn" href={"/?demo=" + role}>Demo as {roles[role]}</a>
                ))}
              </div>
            </div>
          )}
          <a className="about-link" href="/about/">
            About MerchPilot
          </a>
        </section>
      </div>
    );
  const matches = (o: Order, term: string) =>
    [
      o.ref,
      o.code,
      o.buyer,
      ...o.lines.map((item) => factoryName(o, item)),
      o.buyer_master,
      o.factory_master,
      o.owner,
      ...o.lines.flatMap((l) => [l.style, l.color]),
    ]
      .join(" ")
      .toLowerCase()
      .includes(term.toLowerCase().trim());
  const lineMatches = (o: Order, l: Line) =>
    (!filters.factory || filters.factory === factoryName(o, l) || filters.factory === (l.factory || o.factory)) &&
    (!filters.date || l.target === filters.date) &&
    (!filters.owner ||
      o.owner === filters.owner ||
      l.plan?.owner === filters.owner ||
      l.issues.some((a) => a.owner === filters.owner));
  const orders = d.orders.filter(
    (o) =>
      (!filters.buyer ||
        filters.buyer === o.buyer ||
        filters.buyer === o.buyer_master) &&
      o.lines.some((l) => lineMatches(o, l)),
  );
  const getIssues = (a: Order[]) =>
    a
      .flatMap((o) =>
        o.lines.flatMap((l, i) => l.issues.map((issue) => ({ issue, o, i }))),
      )
      .sort(
        (a, b) =>
          Number(b.issue.category === "Conflict") -
            Number(a.issue.category === "Conflict") ||
          a.issue.due.localeCompare(b.issue.due),
      );
  const allIssues = getIssues(d.orders);
  const matchingOrders = new Set(orders);
  const queue = allIssues.filter(
    ({ o, i, issue }) =>
      matchingOrders.has(o) &&
      lineMatches(o, o.lines[i]) &&
      (!filters.owner || issue.owner === filters.owner),
  );
  const pending = queue.filter((a) => a.issue.category === "Approval");
  const overview = screen === "Overview";
  const automation = screen === "Mailbox" || screen === "AI gateway";
  const active =
    d.orders.length !== orders.length || Object.values(filters).some(Boolean);
  const docs = orders
    .flatMap((o) =>
      o.lines.flatMap((l, i) =>
        lineMatches(o, l) ? l.docs.map((doc) => ({ doc, o, i })) : [],
      ),
    )
    .sort(
      (a, b) =>
        b.doc.date.localeCompare(a.doc.date) ||
        b.doc.at.localeCompare(a.doc.at),
    );
  const term = query.trim().toLowerCase();
  const inbox = docs.filter(
    ({ doc, o, i }) =>
      (status === "All" ||
        (status === "Unarchived" && !doc.archived) ||
        (status === "Archived" && doc.archived) ||
        (status === "Rejected" && doc.rejected) ||
        (status === "Used in approval" && doc.used)) &&
      (matches(o, term) ||
        [doc.kind, doc.by, doc.text, o.lines[i].style]
          .join(" ")
          .toLowerCase()
          .includes(term)),
  );
  const reviews = queue.filter(
    ({ issue: i, o }) =>
      (status === "All" ||
        i.category === status ||
        (status === "Issues" && i.category !== "Approval") ||
        (status === "Overdue" && i.overdue)) &&
      (matches(o, term) ||
        [i.owner, i.title, i.next, i.detail]
          .join(" ")
          .toLowerCase()
          .includes(term)),
  );
  const output = orders
    .flatMap((o) => o.lines.map((line, i) => ({ o, line, i })))
    .filter(({ line: l, o }) => {
      if (!lineMatches(o, l)) return false;
      const done = !!l.confirmed.qty && l.counts.Shipped === l.confirmed.qty;
      if (status === "Running") return l.counts.Cutting > l.counts.Shipped;
      if (status === "On hold")
        return !!(l.productionHold || l.shipmentHold) && !done;
      if (status === "Ready to cut")
        return !l.productionHold && !l.counts.Cutting && !done;
      if (status === "Ready to ship")
        return !l.shipmentHold && l.counts.Packing > l.counts.Shipped;
      if (status === "Shipped") return done;
      return true;
    });
  const change = async (a: Values, o = current!, i = +line) => {
    await api("orders/" + o.id, { ...a, version: o.version, line: i });
    await reload();
    open("");
    notify("Order updated");
  };
  const update = (a: Values) => attempt(() => change(a));
  const split = (a: Values) => attempt(async () => {
    await api("orders/" + current!.id + "/factory-split", {
      ...a, version: current!.version, line: +line,
    });
    await reload();
    notify("Factory split saved");
  });
  function reportRequest(format: string) {
    return {
      ids: orders.map((o) => o.id),
      days: period || 1,
      ...(period === 0 && first ? { start: first } : {}),
      end: end || d!.today,
      view: reportView,
      ...(format !== "json" && report ? { preview: report.preview } : {}),
      format,
    };
  }
  const download = (format: string) =>
    attempt(async () => {
      const blob = await api("report", reportRequest(format), true);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "MerchPilot-" + (end || d.today) + "." + format;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    });
  const source = (o?: Order, i = 0) =>
    showModal("Add evidence", { order: o, i });
  const openIssue = (
    o: Order,
    i: number,
    issue: Pick<Issue, "key" | "category">,
  ) => {
    if (issue.key.startsWith("archive"))
      return detail(o, i, "Documents", Number(issue.key.slice(7)));
    if (issue.key === "pp")
      return go("Sample Management/" + o.id + "-" + i + "/release");
    if (issue.key === "qc") return go("Quality Control/" + o.id + "-" + i);
    if (issue.key === "allocation") return detail(o, i, "Factory split");
    detail(o, i, issue.category === "Task" ? "Tasks" : "Verification");
  };
  const issueItem = (
    { o, i, issue }: { o: Order; i: number; issue: Issue },
    mini = false,
  ) => {
    const Icon =
      issue.category === "Approval"
        ? FileCheck2
        : issue.category === "Conflict"
          ? TriangleAlert
          : Clock3;
    return (
      <button
        key={o.id + "-" + i + issue.key}
        className="issue"
        onClick={() => openIssue(o, i, issue)}
      >
        <span className={"tile " + tones[issue.category]}>
          <Icon />
        </span>
        <span className="grow">
          <strong>{issue.title}</strong>
          <small>
            {o.code} · {o.buyer}
            {!mini && " · " + o.lines[i].style}
          </small>
        </span>
        {!mini && (
          <>
            <span className="grow">
              {issue.detail}
              <small>{issue.owner}</small>
            </span>
            <Badge text={issue.category} />
          </>
        )}
        <small className={issue.overdue ? "danger" : ""}>
          {issue.overdue
            ? "Overdue"
            : issue.due === d.today
              ? "Today"
              : day(issue.due)}
        </small>
        <ChevronRight />
      </button>
    );
  };
  const tiles: [string, string, string, LucideIcon, string, () => void][] = [
    [
      "Total orders",
      fmt(orders.length),
      fmt(orders.reduce((s, o) => s + summary(o).qty, 0)) + " pcs requested",
      Box,
      "green",
      () => go("Orders"),
    ],
    [
      "Lines in production",
      fmt(
        output.filter(({ line: l }) => l.counts.Cutting > l.counts.Shipped)
          .length,
      ),
      fmt(output.reduce((s, { line: l }) => s + l.counts.Packing, 0)) +
        " pcs packed · all lines",
      Factory,
      "blue",
      () => go("Production", "Running"),
    ],
    [
      "Open issues",
      fmt(queue.filter((x) => x.issue.category !== "Approval").length),
      queue.filter((x) => x.issue.category !== "Approval" && x.issue.overdue)
        .length + " overdue",
      TriangleAlert,
      "gold",
      () => go("Review queue", "Issues"),
    ],
    [
      "Awaiting review",
      fmt(pending.length),
      "Pending approvals",
      FileCheck2,
      "purple",
      () => go("Review queue", "Approval"),
    ],
  ];
  const navbutton = ([title, Icon]: [string, LucideIcon]) =>
    (id.masked &&
      !["Production", "Factory floor", "Orders", "T&A calendar", "Security"].includes(title)) ||
    (id.public_demo && title === "Factory floor") ||
    (!id.full &&
      ["AI gateway", "Mailbox", "Report automation"].includes(title)) ? null : (
      <button
        key={title}
        className={title === screen ? "active" : ""}
        onClick={() => {
          reset();
          go(title);
        }}
      >
        <Icon />
        {title}
        {title === "Inquiries" && alerts.inquiries > 0 && (
          <b aria-hidden="true" title="Follow-ups due">
            {alerts.inquiries}
          </b>
        )}
        {title === "T&A calendar" && alerts.deadlines > 0 && (
          <b aria-hidden="true" title="Due today or at risk">
            {alerts.deadlines}
          </b>
        )}
        {title === "Mailbox" && pendingMail > 0 && (
          <b aria-hidden="true" title={pendingMail + " pending emails"}>
            {pendingMail}
          </b>
        )}
        {title === "Review queue" && !!allIssues.length && (
          <b>{allIssues.length}</b>
        )}
      </button>
    );
  const filterbar = (
    <div className="filters">
      {["buyer", "factory", "owner"].map((k) => (
        <select
          key={k}
          aria-label={"Filter by " + k}
          value={filters[k] || ""}
          onChange={(e) => {
            paginate(0);
            filter({ ...filters, [k]: e.target.value });
          }}
        >
          <option value="">
            All {k === "factory" ? "factories" : k + "s"}
          </option>
          {Array.from(
            new Set(
              d.orders.flatMap((o) =>
                k === "owner"
                  ? [
                      o.owner,
                      ...o.lines.map((l) => l.plan?.owner || o.owner),
                      ...summary(o).issues.map((i) => i.owner),
                    ]
                  : k === "buyer"
                    ? [o.buyer, o.buyer_master || o.buyer]
                    : o.lines.map((item) => factoryName(o, item)),
              ),
            ),
          ).map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      ))}
      <label className="inline">
        Delivery
        <input
          type="date"
          value={filters.date || ""}
          onChange={(e) => {
            paginate(0);
            filter({ ...filters, date: e.target.value });
          }}
        />
      </label>
      <button onClick={reset}>Reset</button>
    </div>
  );
  const filtered = orders.filter(
    (o) => status === "All" || summary(o).state === status,
  );
  const pageSize = overview ? 5 : 10;
  const list = (overview ? filtered : filtered.slice().reverse()).slice(
    page * pageSize,
    (page + 1) * pageSize,
  );
  const table = (
    <section className="card">
      <div className="heading">
        <h2>
          {overview ? "Order tracker" : "All orders"} <em>{filtered.length}</em>
        </h2>
        <div className="row">
          {!overview && (
            <select
              aria-label="Order status"
              value={status}
              onChange={(e) => {
                choose(e.target.value);
                paginate(0);
              }}
            >
              {["All", ...Object.keys(tones).slice(0, 5)].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          )}
          {overview && (
            <button className="link" onClick={() => go("Orders")}>
              View all <ArrowRight />
            </button>
          )}
        </div>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Order ID",
                "Product",
                "Buyer",
                "Quantity",
                "Packed",
                "Delivery",
                "Status",
                "",
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map((o) => {
              let v = summary(o);
              return (
                <tr className="selectable" key={o.id} onClick={() => detail(o)}>
                  <td>
                    <button className="code">{o.code}</button>
                  </td>
                  <td>
                    <div className="row">
                      <Product l={o.lines[0]} />
                      <span>
                        <strong>{o.lines[0].style}</strong>
                        <small>
                          {o.lines[0].color}
                          {o.lines.length > 1
                            ? " +" + (o.lines.length - 1)
                            : ""}
                        </small>
                      </span>
                    </div>
                  </td>
                  <td>
                    {o.buyer_master || o.buyer}
                    {o.buyer_master && <small>Recorded as {o.buyer}</small>}
                  </td>
                  <td>
                    {fmt(v.qty)}
                    <small>{fmt(v.approved)} approved</small>
                  </td>
                  <td>
                    <Meter n={v.packed} total={v.approved} />
                    <small>{fmt(v.shipped)} shipped</small>
                  </td>
                  <td>
                    {day(filters.date || v.delivery, true)}
                    {o.lines.length > 1 && (
                      <small>
                        {filters.date ? "Matching line" : "Earliest target"}
                      </small>
                    )}
                  </td>
                  <td>
                    <Badge text={v.state} />
                  </td>
                  <td>
                    <ChevronRight />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!list.length ? (
        <Empty>No orders match the filters.</Empty>
      ) : (
        <footer>
          {page * pageSize + 1}–{page * pageSize + list.length} of{" "}
          {filtered.length} orders
          <div className="row">
            <button
              aria-label="Previous page"
              disabled={!page}
              onClick={() => paginate(page - 1)}
            >
              <ChevronLeft />
            </button>
            <button
              aria-label="Next page"
              disabled={(page + 1) * pageSize >= filtered.length}
              onClick={() => paginate(page + 1)}
            >
              <ChevronRight />
            </button>
          </div>
        </footer>
      )}
    </section>
  );
  const add = (
    <button className="primary" onClick={() => showModal("New purchase order")}>
      <Plus />
      New order
    </button>
  );
  const desc: Record<string, string> = {
    Overview:
      "Track orders, production and exceptions across your buying house.",
    Orders: "Purchase orders and their latest requested quantities.",
    "Document inbox":
      "Original orders, buyer requests, supplier updates and internal notes.",
    Production:
      "Cumulative output by style and colour. Select a line to update it.",
    "Factory floor": "Allocate work, track bundles, review operator output and manage attendance.",
    "Review queue":
      "Resolve exceptions and review changes before confirmation.",
    Partners: "Your buyer and factory directory.",
    Mailbox:
      "Review incoming order updates and their source before filing them.",
    "AI gateway":
      "Manage verified models, fallback order and where your documents are processed.",
    Reports:
      "Current values for lines updated in the period and all outstanding issues.",
  };
  return (
    <div className="shell">
      {mobile && <div className="shade" onClick={() => setMobile(false)} />}
      <aside className={mobile ? "open" : ""}>
        <Brand />
        <div className="workspace">
          <span className="org">
            <Layers3 />
          </span>
          <div>
            {id.company?.name || (id.demo ? "Gulshan Studio" : "MerchPilot")}
            <small>Buying house</small>
          </div>
        </div>
        <nav>
          <h4>Workspace</h4>
          {[
            menu[0],
            workMenu[0],
            ...menu.slice(1, 5),
            ["Factory floor", Factory] as [string, LucideIcon],
            workMenu[1],
            workMenu[2],
            ...(id.masked
              ? []
              : workMenu.filter(([title]) => title === "Daily Briefing")),
          ].map(navbutton)}
          {!id.masked && (
            <>
              <h4>Merchandising</h4>
              {workMenu
                .slice(8)
                .filter(([title]) => title !== "Daily Briefing")
                .map(navbutton)}
              <h4>Management</h4>
              {[workMenu[3], ...menu.slice(5, 7), workMenu[4]].map(navbutton)}
              <h4>Automation</h4>
            </>
          )}
          {[menu[7], workMenu[6], workMenu[5], menu[8], workMenu[7]].map(
            navbutton,
          )}
        </nav>
        <div className="bottom">
          {id.demo && (
            <div className="demo">
              <span />
              Demo workspace
            </div>
          )}
          {userMenu && (
            <div className="switch">
              <a className="about-menu" href="/about/">
                <Info /> About MerchPilot
              </a>
              {role === "manager" && !id.demo && !id.company && <a className="about-menu" href="/lab/?pilot-admin">
                <Info /> Lab pilot dashboard
              </a>}
              {role === "manager" && !id.demo && !id.company && <a className="about-menu" href="/lab/?mentor-admin">
                <Info /> Lab mentor access
              </a>}
              {role === "manager" && !id.demo && !id.company && <a className="about-menu" href="/lab/?institute-admin">
                <Info /> Lab institute cohorts
              </a>}
              {id.demo ? (
                <>
                  {id.public_demo && (
                    <>
                      <button disabled={busy} onClick={() => attempt(async () => {
                        await api("logout", {});
                        location.replace("/?demo=" + role);
                      })}>Reset demo data</button>
                      <button disabled={busy} onClick={() => attempt(async () => {
                        await api("logout", {});
                        location.replace("/?login");
                      })}>End demo session</button>
                    </>
                  )}
                  <h4>Switch demo role</h4>
                  {Object.entries(id.users).map(([k, name]) => (
                    <button
                      className={k === role ? "active" : ""}
                      key={k}
                      onClick={() => attempt(() => login(k))}
                    >
                      <div>
                        {name}
                        <small>{roles[k]}</small>
                      </div>
                    </button>
                  ))}
                </>
              ) : (
                <button
                  onClick={() =>
                    attempt(async () => {
                      await api("logout", {});
                      location.reload();
                      setD(undefined);
                    })
                  }
                >
                  <LogOut />
                  Sign out
                </button>
              )}
            </div>
          )}
          <button
            className="profile"
            onClick={() => setUser(!userMenu)}
            aria-label="Account and roles"
          >
            <span className="avatar">
              {id.users[role]
                .split(" ")
                .map((n) => n[0])
                .join("")}
            </span>
            <div>
              {id.users[role]}
              <small>{roles[role]}</small>
            </div>
            <ChevronsUpDown />
          </button>
        </div>
      </aside>
      <main>
        <header>
          <button
            className="mobile"
            aria-label="Open menu"
            onClick={() => setMobile(true)}
          >
            <Menu />
          </button>
          <div className="crumb">
            <PanelLeft />
            Workspace
            <ChevronRight />
            <strong>{screen}</strong>
            {current && (
              <>
                {" "}
                <ChevronRight />
                {current.code}
              </>
            )}
          </div>
          <button className="search" onClick={() => showModal("Find an order")}>
            <Search />
            Search orders… <kbd>Ctrl K</kbd>
          </button>
          <button
            className="icon"
            title="Refresh data"
            onClick={() =>
              attempt(async () => {
                await reload();
                notify("Data refreshed");
              })
            }
          >
            <RefreshCw />
          </button>
          <button
            className="icon bell"
            title="Review notifications"
            onClick={() => {
              reset();
              showModal("Notifications");
            }}
          >
            <Bell />
            {(allIssues.length > 0 ||
              alerts.deadlines > 0 ||
              alerts.inquiries > 0 ||
              alerts.approval > 0 ||
              Object.values(d.signals || {}).some((n) => n > 0) ||
              pendingMail > 0) && <i />}
          </button>
        </header>
        <div className="content">
          {syncError && (
            <p role="alert">
              Sync interrupted. Showing the last saved view.{" "}
              <button onClick={() => attempt(reload)}>Retry sync</button>
            </p>
          )}
          {error && !modal && (
            <p role="alert">
              {error} <button onClick={() => fail("")}>Dismiss</button>
            </p>
          )}
          {current && l ? (
            <>
              <div className="pagehead">
                <div>
                  <button className="link" onClick={() => go("Orders")}>
                    <ArrowLeft />
                    All orders
                  </button>
                  <h1>
                    {current.code} <Badge text={summary(current).state} />
                  </h1>
                  <p>
                    {current.ref} · {current.buyer_master || current.buyer} ·{" "}
                    {factoryName(current, l)} ·{" "}
                    {current.owner}
                  </p>
                </div>
                <div className="row">
                  {!id.public_demo && tab === "Production" && (
                    <button onClick={() => go("Factory floor/" + current.id + "-" + line)}>Factory floor</button>
                  )}
                  {!id.masked && tab === "Production" && (
                    <>
                      <button
                        onClick={() =>
                          go("Quality Control/" + current.id + "-" + line)
                        }
                      >
                        Inspect
                      </button>
                      <button
                        onClick={() =>
                          go("Shipment Management/" + current.id + "-" + line)
                        }
                      >
                        Shipments
                      </button>
                    </>
                  )}
                  {current.inquiry && (
                    <button
                      onClick={() => go("Inquiries/record/" + current.inquiry)}
                    >
                      IN-{current.inquiry}
                    </button>
                  )}
                  <button
                    onClick={() =>
                      go("T&A calendar/" + current.id + "/" + line)
                    }
                  >
                    Line plan
                  </button>
                  {can && (
                    <button
                      className="primary"
                      onClick={() => source(current, +line)}
                    >
                      <Plus />
                      Add evidence
                    </button>
                  )}
                </div>
              </div>
              <div className="linepicker">
                {current.lines.map((item, i) => (
                  <button
                    className={i === +line ? "selected" : ""}
                    key={i}
                    onClick={() => detail(current, i, tab)}
                  >
                    <Product l={item} />
                    {item.style} · {item.color}{item.allocation && " · " + factoryName(current, item)}
                  </button>
                ))}
              </div>
              <div className="tabs">
                {(id.masked ? ["Production"] : review || l.allocation ? [...tabs, "Factory split"] : tabs).map((t) => (
                  <button
                    key={t}
                    className={tab === t ? "on" : ""}
                    onClick={() => detail(current, +line, t)}
                  >
                    {t}
                  </button>
                ))}
              </div>
              {l.mailReview && <MailReview review={l.mailReview} go={go} />}
              {!id.masked && tab === "Verification" && (
                <div className="row wrap-row">
                  <button
                    onClick={() =>
                      go(
                        "Shipment Management/prediction/" +
                          current.id +
                          "-" +
                          line,
                      )
                    }
                  >
                    Delivery prediction
                  </button>
                  <button
                    onClick={() => go("Costing/" + current.id + "-" + line)}
                  >
                    Profit simulator
                  </button>
                </div>
              )}
              <Detail
                {...{
                  o: current,
                  i: +line,
                  l,
                  tab,
                  d,
                  can: can || id.masked,
                  review,
                  events,
                  docId,
                  busy,
                  update,
                  split,
                  showModal,
                  detail,
                }}
              />
            </>
          ) : (
            <>
              <div className="pagehead">
                <div>
                  <h1>{overview ? "Order overview" : screen}</h1>
                  <p>{workpage ? extra[workpage][1] : desc[screen]}</p>
                </div>
                <div className="row">
                  {!workpage && !automation && screen !== "Partners" && (
                    <button
                      className={active || show ? "selected" : ""}
                      onClick={() => toggle(!show)}
                    >
                      <SlidersHorizontal />
                      {active ? "Filtered" : "Filters"}
                    </button>
                  )}
                  {screen === "Reports" && id.full && (
                    <button onClick={() => go("Report automation")}>
                      <Clock3 />
                      Scheduled reports
                    </button>
                  )}
                  {overview && (
                    <button onClick={() => go("Reports")}>
                      <Download />
                      Export
                    </button>
                  )}
                  {can && (overview || screen === "Orders") && add}
                  {screen === "Document inbox" && can && (
                    <button className="primary" onClick={() => source()}>
                      <FileUp />
                      Add evidence
                    </button>
                  )}
                  {screen === "Partners" && can && id.full && (
                    <button
                      className="primary"
                      onClick={() => showModal("Add partner")}
                    >
                      <Plus />
                      Add partner
                    </button>
                  )}
                </div>
              </div>
              {!workpage &&
                !automation &&
                screen !== "Partners" &&
                (show || active) &&
                filterbar}
              {workpage && (
                <Work
                  key={route + role}
                  {...{
                    d,
                    id,
                    screen: workpage,
                    openIssue,
                    go,
                    reload,
                    detail,
                    notify,
                    Modal,
                    showModal,
                  }}
                />
              )}
              {automation && (
                <Automation
                  key={route + role}
                  {...{
                    screen,
                    id,
                    d,
                    showModal,
                    detail,
                    go,
                    notify,
                    Modal,
                    setPendingMail,
                    reload,
                  }}
                />
              )}
              {overview && (
                <>
                  <div className="tiles">
                    {tiles.map(([name, value, note, Icon, tone, click]) => (
                      <button
                        key={name}
                        className="card metric"
                        onClick={click}
                      >
                        <span className={"tile " + tone}>
                          <Icon />
                        </span>
                        <span>{name}</span>
                        <b>{value}</b>
                        <small>{note}</small>
                      </button>
                    ))}
                  </div>
                  <div className="filters priorities">
                    <strong>Action list</strong>
                    {!active && (
                      <button onClick={() => go("Inquiries/due")}>
                        Inquiries due <b>{d.inquiries}</b>
                      </button>
                    )}
                    <button onClick={() => go("Document inbox", "Unarchived")}>
                      To archive{" "}
                      <b>{docs.filter((x) => !x.doc.archived).length}</b>
                    </button>
                    <button onClick={() => go("Review queue", "Overdue")}>
                      Overdue reviews{" "}
                      <b>{queue.filter((x) => x.issue.overdue).length}</b>
                    </button>
                    {!active && (
                      <button onClick={() => go("T&A calendar/due")}>
                        At-risk milestones <b>{d.deadlines}</b>
                      </button>
                    )}
                    {!active && (
                      <button onClick={() => go("Follow-ups/overdue")}>
                        Overdue actions <b>{d.overdueActions}</b>
                      </button>
                    )}
                    <button onClick={() => go("Production", "On hold")}>
                      Lines on hold{" "}
                      <b>
                        {
                          output.filter(
                            ({ line: l }) =>
                              (l.productionHold || l.shipmentHold) &&
                              (!l.confirmed.qty ||
                                l.counts.Shipped < l.confirmed.qty),
                          ).length
                        }
                      </b>
                    </button>
                  </div>
                  <div className="dual">
                    <Trend orders={orders} data={d} />
                    <section className="card attention">
                      <div className="heading">
                        <h2>
                          Needs attention <em>{queue.length}</em>
                        </h2>
                        <button
                          className="link"
                          onClick={() => go("Review queue")}
                        >
                          View all <ArrowRight />
                        </button>
                      </div>
                      {queue.slice(0, 4).map((t) => issueItem(t, true))}
                      {!queue.length && <Empty>All caught up.</Empty>}
                    </section>
                  </div>
                </>
              )}
              {(overview || screen === "Orders") && table}
              {screen === "Review queue" && (
                <section className="card">
                  <div className="tabs">
                    {[
                      "All",
                      "Issues",
                      "Conflict",
                      "Missing",
                      "Approval",
                      "Task",
                      "Overdue",
                    ].map((s) => (
                      <button
                        key={s}
                        className={status === s ? "on" : ""}
                        onClick={() => choose(s)}
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                  <div className="heading">
                    <h2>
                      Review items <em>{reviews.length}</em>
                    </h2>
                    <input
                      type="search"
                      aria-label="Search reviews"
                      placeholder="Order, owner or issue"
                      value={query}
                      onChange={(e) => search(e.target.value)}
                    />
                  </div>
                  <div className="issues">
                    {reviews.map((t) => issueItem(t))}
                    {!reviews.length && <Empty>No matching reviews</Empty>}
                  </div>
                </section>
              )}
              {screen === "Document inbox" && (
                <section className="card">
                  <div className="heading">
                    <h2>
                      Evidence <em>{inbox.length}</em>
                    </h2>
                    <div className="row">
                      <input
                        type="search"
                        aria-label="Search evidence"
                        placeholder="Order, sender or source text"
                        value={query}
                        onChange={(e) => search(e.target.value)}
                      />
                      <select
                        aria-label="Document status"
                        value={status}
                        onChange={(e) => choose(e.target.value)}
                      >
                        {[
                          "All",
                          "Unarchived",
                          "Archived",
                          "Used in approval",
                          "Rejected",
                        ].map((s) => (
                          <option key={s}>{s}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  {inbox.map(({ o, i, doc }) => (
                    <button
                      className="issue"
                      key={[o.id, i, doc.id].join()}
                      onClick={() => detail(o, i, "Documents", doc.id)}
                    >
                      <span className="tile green">
                        <Files />
                      </span>
                      <span className="grow">
                        <strong>
                          {o.code} · {doc.kind} #{doc.id}
                        </strong>
                        <small>
                          {o.ref} · {o.buyer} / {o.lines[i].style} · {doc.by}{" "}
                          {doc.used && "· Used in approval"}
                        </small>
                      </span>
                      <Badge
                        text={
                          doc.rejected
                            ? "Rejected"
                            : doc.archived
                              ? "Archived"
                              : "Unarchived"
                        }
                        tone={
                          doc.rejected ? "red" : doc.archived ? "green" : "gold"
                        }
                      />
                      <small>{day(doc.date, true)}</small>
                      <ChevronRight />
                    </button>
                  ))}
                  {!inbox.length && <Empty>No matching documents</Empty>}
                </section>
              )}
              {screen === "Factory floor" && !id.public_demo &&
                <FactoryFloor key={id.login + "/" + num} d={d} login={id.public_demo ? "" : id.login}
                  initial={num === "0" ? "" : num} reload={reload} go={go} />}
              {screen === "Production" && (
                <section className="card">
                  <div className="heading">
                    <h2>
                      Line output <em>{output.length}</em>
                    </h2>
                    <select
                      value={status}
                      onChange={(e) => choose(e.target.value)}
                      aria-label="Production status"
                    >
                      <option>All</option>
                      <option>Running</option>
                      <option>On hold</option>
                      <option>Ready to cut</option>
                      <option>Ready to ship</option>
                      <option>Shipped</option>
                    </select>
                  </div>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Order",
                            "Style / colour",
                            "Sample",
                            "Approved qty",
                            ...d.stages,
                            "To ship",
                            "Delivery",
                          ].map((s) => (
                            <th key={s}>{s}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {output.map(({ o, line, i }) => (
                          <tr
                            className="selectable"
                            key={o.id + "-" + i}
                            onClick={() => detail(o, i, "Production")}
                          >
                            <td>
                              <button className="code">{o.code}</button>
                            </td>
                            <td>
                              {line.style}
                              <small>{line.color}</small>
                            </td>
                            <td>
                              {line.sample}
                              <small className="danger">
                                {line.qc_hold
                                  ? line.shipmentHold
                                  : line.productionHold || line.shipmentHold}
                              </small>
                            </td>
                            <td>{fmt(line.confirmed.qty || 0)}</td>
                            {d.stages.map((s) => (
                              <td key={s}>{fmt(line.counts[s])}</td>
                            ))}
                            <td>
                              {line.confirmed.qty
                                ? fmt(line.confirmed.qty - line.counts.Shipped)
                                : "—"}
                            </td>
                            <td>
                              {day(
                                line.target ||
                                  line.confirmed.delivery ||
                                  line.buyer.delivery,
                                true,
                              )}
                            </td>
                          </tr>
                        ))}
                        {!output.length && (
                          <tr>
                            <td colSpan={d.stages.length + 6}>
                              <Empty>No matching production lines</Empty>
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
              {screen === "Partners" && (
                <section className="card">
                  <div className="heading">
                    <input
                      type="search"
                      aria-label="Search partners"
                      placeholder="Name, code or country"
                      value={query}
                      onChange={(e) => search(e.target.value)}
                    />
                    <div className="row">
                      <select
                        aria-label="Partner type"
                        value={partnerType}
                        onChange={(e) => setPartnerType(e.target.value)}
                      >
                        {["All", "Buyer", "Factory"].map((x) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                      <select
                        aria-label="Partner status"
                        value={partnerStatus}
                        onChange={(e) => setPartnerStatus(e.target.value)}
                      >
                        {["All", "Active", "Archived", "Merged"].map((x) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                      {+num > 0 && (
                        <button onClick={() => go("Partners")}>
                          Show all partners
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Partner",
                            "Type",
                            "Status",
                            "Contact",
                            "Orders",
                            "",
                          ].map((h) => (
                            <th key={h}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {d.partners
                          .filter(
                            (p) =>
                              (!+num || p.id === +num) &&
                              (partnerType === "All" ||
                                p.kind === partnerType) &&
                              (partnerStatus === "All" ||
                                p.status === partnerStatus) &&
                              [p.name, p.display_name, p.code, p.country]
                                .join(" ")
                                .toLowerCase()
                                .includes(query.toLowerCase().trim()),
                          )
                          .map((p) => {
                            const related = d.orders.filter((o) =>
                              p.kind === "Buyer"
                                ? o.buyer === p.name ||
                                  o.buyer_master === p.name
                                : o.factory === p.name ||
                                  o.factory_master === p.name,
                            );
                            const openOrders = related.filter((o) =>
                              o.lines.some(
                                (l) =>
                                  l.counts.Shipped <
                                  (l.confirmed.qty || l.buyer.qty),
                              ),
                            ).length;
                            return (
                              <tr key={p.id}>
                                <td>
                                  <strong>{p.display_name || p.name}</strong>
                                  {p.merged_into && (
                                    <button
                                      className="link"
                                      onClick={() =>
                                        go("Partners/" + p.merged_into)
                                      }
                                    >
                                      Open retained partner
                                    </button>
                                  )}
                                  <small>
                                    {[
                                      p.display_name && p.name,
                                      p.code,
                                      p.country,
                                    ]
                                      .filter(Boolean)
                                      .join(" · ")}
                                  </small>
                                </td>
                                <td>{p.kind}</td>
                                <td>
                                  <Badge
                                    text={p.status}
                                    tone={
                                      p.status === "Active" ? "green" : "gray"
                                    }
                                  />
                                </td>
                                <td>{p.contact || "—"}</td>
                                <td>
                                  <button
                                    className="link"
                                    onClick={() => {
                                      filter({
                                        [p.kind.toLowerCase()]: p.name,
                                      });
                                      go("Orders");
                                    }}
                                  >
                                    {related.length} orders <ChevronRight />
                                  </button>
                                  <small>{openOrders} open</small>
                                </td>
                                <td>
                                  {id.full && (
                                    <button
                                      disabled={busy}
                                      onClick={() =>
                                        showModal("Partner details", {
                                          partner: p,
                                        })
                                      }
                                    >
                                      Details
                                    </button>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
              {screen === "Reports" && (
                <section className="card">
                  <div className="heading">
                    <div className="row">
                      <select
                        value={period}
                        aria-label="Period"
                        onChange={(e) => periodSet(+e.target.value)}
                      >
                        <option value={1}>Daily</option>
                        <option value={7}>Weekly</option>
                        <option value={30}>30 days</option>
                        <option value={0}>Custom range</option>
                      </select>
                      <label className="inline">
                        Report
                        <select
                          aria-label="Report type"
                          value={reportView}
                          onChange={(e) => setReportView(e.target.value)}
                        >
                          {[
                            "Monitoring",
                            "Production movements",
                            "Shift performance",
                            "Hourly production",
                            "Station WIP",
                            "Shift closing",
                            "PO revisions",
                            "Follow-ups",
                            "Data exceptions",
                            "Milestones",
                          ].map((v) => (
                            <option key={v}>{v}</option>
                          ))}
                        </select>
                      </label>
                      {period === 0 && (
                        <label className="inline">
                          Starting
                          <input
                            type="date"
                            value={first}
                            max={end || d.today}
                            onChange={(e) => setFirst(e.target.value)}
                          />
                        </label>
                      )}
                      <label className="inline">
                        Ending
                        <input
                          type="date"
                          value={end || d.today}
                          max={
                            reportView === "Milestones" ? undefined : d.today
                          }
                          onChange={(e) => endSet(e.target.value)}
                        />
                      </label>
                    </div>
                    <div className="row">
                      {["xlsx", "pdf", "csv"].map((f) => (
                        <button
                          key={f}
                          disabled={!report?.rows.length || busy}
                          onClick={() => download(f)}
                        >
                          <Download />
                          {f.toUpperCase()}
                        </button>
                      ))}
                    </div>
                  </div>
                  {report?.rows.length ? (
                    <>
                      <p className="pad">
                        {report.title} · {report.rows.length} lines
                      </p>
                      <div className="scroll">
                        <table>
                          <thead>
                            <tr>
                              {Object.keys(report.rows[0]).map((k) => (
                                <th key={k}>{k}</th>
                              ))}
                              <th>Open</th>
                            </tr>
                          </thead>
                          <tbody>
                            {report.rows.map((r, i) => (
                              <tr key={i}>
                                {Object.values(r).map((v, j) => (
                                  <td className="wrap" key={j}>
                                    {v}
                                  </td>
                                ))}
                                <td>
                                  <button
                                    className="link"
                                    onClick={() => {
                                      const [oid, idx] = report.links[i];
                                      const selected = d.orders.find(
                                        (o) => o.id === oid,
                                      );
                                      if (selected)
                                        detail(
                                          selected,
                                          idx,
                                          ["Production movements", "Shift performance", "Hourly production", "Station WIP", "Shift closing"].includes(reportView)
                                            ? "Production"
                                            : reportView === "PO revisions"
                                              ? "PO revisions"
                                              : "Verification",
                                        );
                                    }}
                                  >
                                    Order
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  ) : (
                    <Empty>
                      {report
                        ? "No matching activity or open issues."
                        : "Building report…"}
                    </Empty>
                  )}
                </section>
              )}
            </>
          )}
        </div>
      </main>
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 />
          {toast}
        </div>
      )}
      {modal && (
        <Modal
          title={modal}
          close={() => {
            open("");
            fail("");
          }}
        >
          <div className="pad">
            {error && <p role="alert">{error}</p>}
            {modal === "Notifications" ? (
              <div className="stack">
                {(
                  [
                    [
                      "T&A calendar/due",
                      alerts.deadlines,
                      "milestones due or at risk",
                    ],
                    [
                      "Inquiries/due",
                      alerts.inquiries,
                      "inquiry follow-ups due",
                    ],
                    [
                      "Follow-ups/overdue",
                      d.signals?.escalated || 0,
                      "overdue actions escalated to management",
                    ],
                    [
                      "Follow-ups/upcoming",
                      d.signals?.upcoming || 0,
                      "actions due within three days",
                    ],
                    [
                      "Follow-ups/reminders",
                      d.signals?.reminders || 0,
                      "reminders due after 48 hours",
                    ],
                    [
                      "Follow-ups/replies",
                      d.signals?.replies || 0,
                      "matched replies to review",
                    ],
                    ["Review queue", allIssues.length, "open order issues"],
                    ["Mailbox", pendingMail, "emails awaiting review"],
                    [
                      "Follow-ups/drafts",
                      alerts.approval,
                      "drafts awaiting manager approval",
                    ],
                  ] as [string, number, string][]
                )
                  .filter((x) => x[1] > 0)
                  .map(([route, count, label]) => (
                    <button
                      className="between"
                      key={route}
                      onClick={() => {
                        reset();
                        go(route);
                        attempt(reload);
                      }}
                    >
                      {count} {label}
                      <ArrowRight />
                    </button>
                  ))}
                {!allIssues.length &&
                  !Object.values(d.signals || {}).some((n) => n > 0) &&
                  !alerts.deadlines &&
                  !alerts.inquiries &&
                  !alerts.approval &&
                  !pendingMail && <Empty>No pending alerts</Empty>}
                {role === "manager" && (
                  <button onClick={() => go("Report automation")}>
                    Review scheduled reports
                  </button>
                )}
              </div>
            ) : modal === "Find an order" ? (
              <Find
                orders={d.orders}
                matches={matches}
                pick={(o) => {
                  reset();
                  detail(o);
                }}
              />
            ) : modal === "Partner details" ? (
              <PartnerDetails
                partner={selected.partner}
                editable={
                  (review || role === "manager") &&
                  !selected.partner.merged_into
                }
                partners={d.partners}
                run={attempt}
                merged={async () => {
                  await reload();
                  open("");
                  notify("Partner merged");
                }}
                busy={busy}
                save={(body) =>
                  attempt(async () => {
                    await api("partners/" + selected.partner.id, body);
                    await reload();
                    open("");
                    notify("Partner saved");
                  })
                }
              />
            ) : (
              <Forms
                {...{
                  modal,
                  selected,
                  d,
                  id,
                  attempt,
                  busy,
                  change,
                  current,
                  l,
                  review,
                }}
                save={async (path: string, body: Values) => {
                  let res = await api(path, body);
                  let fresh = await reload();
                  open("");
                  notify("Saved");
                  if (path === "orders" && res.id) {
                    reset();
                    detail(fresh.orders.find((o) => o.id === res.id)!);
                  }
                }}
              />
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
function PartnerDetails({
  partner: p,
  editable,
  busy,
  save,
  partners,
  run,
  merged,
}: {
  partner: Partner;
  editable: boolean;
  busy: boolean;
  save: (body: Values) => void;
  partners: Partner[];
  run: (fn: () => Promise<void>) => Promise<void>;
  merged: () => Promise<void>;
}) {
  const [history, set] = useState<Values[]>(),
    [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    api("partners/" + p.id + "/history")
      .then((rows) => {
        if (active) set(rows);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [p.id]);
  const [target, chooseTarget] = useState("");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<Values>();
  const [previewBody, setPreviewBody] = useState<Values>();
  const candidates = partners.filter(
    (x) => x.id !== p.id && x.kind === p.kind && x.status === "Active",
  );
  const previewMerge = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const keeper = candidates.find((x) => x.id === +target);
    if (!keeper) return;
    run(async () => {
      const body = {
        target: keeper.id,
        source_version: p.version,
        target_version: keeper.version,
        reason,
      };
      setPreview(await api("partners/" + p.id + "/merge/preview", body));
      setPreviewBody(body);
    });
  };
  return (
    <div className="stack">
      <h3>{p.name}</h3>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save({
            version: p.version,
            ...Object.fromEntries(new FormData(e.currentTarget)),
          });
        }}
      >
        <div className="grid">
          <label>
            Display name
            <input
              name="display_name"
              defaultValue={p.display_name}
              maxLength={90}
              disabled={!editable}
            />
          </label>
          <label>
            Code
            <input
              name="code"
              defaultValue={p.code}
              maxLength={32}
              disabled={!editable}
            />
          </label>
          <label>
            Country
            <input
              name="country"
              defaultValue={p.country}
              maxLength={56}
              disabled={!editable}
            />
          </label>
          <label>
            Contact
            <input
              name="contact"
              defaultValue={p.contact}
              maxLength={180}
              disabled={!editable}
            />
          </label>
          <label>
            Status
            <select name="status" defaultValue={p.status} disabled={!editable}>
              <option>Active</option>
              <option>Archived</option>
            </select>
          </label>
        </div>
        {editable && (
          <>
            <label>
              Reason for change
              <input name="reason" required maxLength={90} />
            </label>
            <p>
              Archived partners stay on their existing orders. New orders
              require active partners.
            </p>
            <button className="primary" disabled={busy}>
              Save partner
            </button>
          </>
        )}
      </form>
      {p.merged_into && (
        <p>
          Merged into{" "}
          {partners.find((x) => x.id === p.merged_into)?.name ||
            "the retained partner"}
          .
        </p>
      )}
      {editable && candidates.length > 0 && (
        <section className="stack">
          <h3>Merge duplicate</h3>
          <form className="stack" onSubmit={previewMerge}>
            <label>
              Partner to keep
              <select
                required
                value={target}
                onChange={(e) => {
                  chooseTarget(e.target.value);
                  setPreview(undefined);
                }}
              >
                <option value="">Choose retained partner</option>
                {candidates.map((x) => (
                  <option value={x.id} key={x.id}>
                    {x.name} {x.code && "· " + x.code}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Merge reason
              <input
                required
                maxLength={90}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value);
                  setPreview(undefined);
                }}
              />
            </label>
            <button disabled={busy}>Preview merge</button>
          </form>
          {preview && (
            <div className="stack">
              <p>
                {preview.source} → {preview.target} · {fmt(preview.orders)}{" "}
                linked orders
              </p>
              {preview.conflicts.length > 0 ? (
                <p role="alert">
                  Matching PO references require review:{" "}
                  {preview.conflicts.join(", ")}
                </p>
              ) : (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api(
                        "partners/" + p.id + "/merge/commit",
                        previewBody,
                      );
                      await merged();
                    })
                  }
                >
                  Confirm merge
                </button>
              )}
            </div>
          )}
        </section>
      )}
      <h3>Change history</h3>
      {error && <p role="alert">{error}</p>}
      {history?.length === 0 && <p>No recorded changes.</p>}
      {history?.map((r) => (
        <details key={r.after.id + "-" + r.after.version}>
          <summary>
            {r.after.merged_into ? "Merge " + r.after.name + " · " : ""}
            {r.reason} · {r.by} · {r.at.slice(0, 10)}
          </summary>
          {["display_name", "code", "country", "contact", "status"]
            .filter((k) => r.before[k] !== r.after[k])
            .map((k) => (
              <p key={k}>
                {k.replaceAll("_", " ")} · {r.before[k] || "—"} →{" "}
                {r.after[k] || "—"}
              </p>
            ))}
        </details>
      ))}
    </div>
  );
}
function Find({
  orders,
  matches,
  pick,
}: {
  orders: Order[];
  matches: (o: Order, q: string) => boolean;
  pick: (o: Order) => void;
}) {
  const [q, set] = useState("");
  let a = orders.filter((o) => matches(o, q));
  return (
    <>
      <input
        autoFocus
        placeholder="Order ID, PO, buyer, factory or style"
        value={q}
        onChange={(e) => set(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && a.length) pick(a[0]);
        }}
      />
      {a.map((o) => (
        <button key={o.id} className="issue" onClick={() => pick(o)}>
          <Product l={o.lines[0]} />
          <strong>{o.code}</strong>
          {o.ref} · {o.buyer} · {o.lines[0].style}
        </button>
      ))}
      {!a.length && <Empty>No results</Empty>}
    </>
  );
}

const query = new URLSearchParams(location.search);
const pending = document.querySelector('meta[name="backend-pending"]');
if (pending && !query.has("login") && !query.has("portal")) {
  location.replace("/about/");
} else {
  createRoot(document.getElementById("root")!).render(
    pending ? (
      <div className="login">
        <section className="card">
          <Brand />
          <h1>Workspace offline</h1>
          <p>
            Sign-in will be available when the workspace server is connected.
          </p>
          <a className="about-link" href="/about/">
            Back to MerchPilot
          </a>
        </section>
      </div>
    ) : query.has("activate") ? (
      <ActivateCompany />
    ) : query.has("portal") ? (
      <Portal />
    ) : (
      <App />
    ),
  );
}

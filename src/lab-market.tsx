import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownRight,
  ArrowUpRight,
  ArrowRight,
  ArrowLeftRight,
  Plus,
  RefreshCw,
  Trash2,
  X,
  Check,
  BookOpen,
  LineChart,
  Layers,
  UserRound,
} from "lucide-react";
import { Auth, learn, LearningError, useAction, when } from "./lab-learning";
import { FeedBar, PriceList, useFeed, type Listing } from "./market-feed";
import { fabrics } from "./library-fabrics";
import "./lab.css";
import "./lab-market.css";

type Kind = "Yarn" | "Fabric";
type Currency = "BDT" | "USD";
type Spec = { kind: Kind; material: string; unit: string };
type Quote = Spec & {
  id: number;
  issued: string;
  supplier: string;
  currency: Currency;
  price: string;
  days: number;
  moq: string;
  freight: string;
};
type Book = { owner: string; quotes: Quote[] };
type Point = { date: string; value: number };
type Reference = Spec & { currency: Currency; source: string; url: string; points: Point[] } & Partial<
    Pick<Listing, "checked" | "status">
  >;
const yarnDates = ["2026-08-11", "2026-08-18", "2026-09-01", "2026-10-10"];
function yarn(count: number, prices: number[]): Reference {
  return {
    kind: "Yarn",
    material: count + "/1 carded cotton · 100%",
    unit: "kg",
    currency: "USD",
    source: "Yarn Price BD · indicative bulletins",
    url: "https://www.fashionshops10.com/BD/Dhaka/335446163841191/Yarn-Price-BD",
    points: prices.map((value, i) => ({ value, date: yarnDates[i] })),
  };
}
const archive: Reference[] = [
  yarn(30, [3.2, 3.25, 3.4, 3.45]),
  yarn(20, [3.1, 3.15, 3.3, 3.35]),
  {
    kind: "Fabric",
    material: "Denim · annual mill average",
    unit: "yd",
    currency: "BDT",
    source: "Envoy Textiles · FY2025 annual report, p. 73",
    url: "https://envoytextiles.com/envoy/images/investors/ir/30%20June%202025%20Annual%20Report%202025.pdf#page=75",
    points: [176.54, 212.96, 279.81, 280.15, 293.16].map((value, i) => ({ value, date: 2021 + i + "-06-30" })),
  },
];
const selectedFabric = fabrics.find((f) => f.id === new URLSearchParams(location.search).get("fabric"));
const librarySpec: Spec | undefined = selectedFabric
  ? {
      kind: "Fabric",
      material: selectedFabric.name + " · " + selectedFabric.variant,
      unit: selectedFabric.group === "Knit" ? "kg" : "m",
    }
  : undefined;
const norm = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();
const specKey = (s: Spec) => [s.kind, s.unit, norm(s.material)].join("/");
const fmt = (v: string | number, digits = 2, max = digits) =>
  Number(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: max });
const signed = (v: number, digits = 2) => (v > 0 ? "+" : "") + fmt(v, digits);
const day = (offset = 0) =>
  new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Dhaka",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(Date.now() + offset * 86400000);
const shortDate = (date: string) =>
  new Date(date + "T00:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const byDate = (a: Quote, b: Quote) => b.issued.localeCompare(a.issued) || b.id - a.id;
const latest = (qs: Quote[]) =>
  [
    ...new Map(
      [...qs]
        .sort(byDate)
        .reverse()
        .map((q) => [norm(q.supplier), q]),
    ).values(),
  ].sort(byDate);
const blank: Book = { owner: "", quotes: [] };
const fxUrl = "https://api.frankfurter.dev/v2/rates?base=USD&quotes=BDT&from=";

function useRates() {
  const [points, set] = useState<Point[]>([]);
  const [attempt, retry] = useState(0);
  const [status, state] = useState("Checking reference…");
  useEffect(() => {
    let active = true;
    const from = day(-30);
    state("Checking reference…");
    fetch(fxUrl + from, { credentials: "omit", referrerPolicy: "no-referrer", signal: AbortSignal.timeout(8500) })
      .then(async (r) => {
        if (!r.ok) throw Error();
        const rows = await r.json();
        if (!Array.isArray(rows) || !rows.length || rows.length > 32) throw Error();
        const checked = rows
          .map(({ base, quote, date, rate }) => {
            if (
              base !== "USD" ||
              quote !== "BDT" ||
              typeof rate !== "number" ||
              !(rate >= 1 && rate <= 1000) ||
              !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
              date < from ||
              date > day() ||
              new Date(date).toISOString().slice(0, 10) !== date
            )
              throw Error();
            return { date, value: rate };
          })
          .sort((a, b) => a.date.localeCompare(b.date));
        if (active) {
          set(checked);
          state(checked.at(-1)!.date < day(-4) ? "Older reference · confirm before use" : "");
        }
      })
      .catch(() => {
        if (active) {
          set([]);
          state("Rate unavailable. Enter a manual rate below.");
        }
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  return { points, status, reload: () => retry((n) => n + 1) };
}

function Plot({ points, annual = false, mini = false }: { points: Point[]; annual?: boolean; mini?: boolean }) {
  const [focus, setFocus] = useState<number>();
  if (!points.length) return null;
  const prices = points.map((p) => p.value);
  const min = Math.min(...prices),
    max = Math.max(...prices);
  const range = max - min || max * 0.04;
  const series = points.map(({ date, value }) => ({
    x:
      points.length === 1
        ? 50
        : 3 +
          (94 * (Date.parse(date) - Date.parse(points[0].date))) /
            (Date.parse(points.at(-1)!.date) - Date.parse(points[0].date) || 1),
    y: 82 - (64 * (value - min)) / range - (max === min ? 32 : 0),
  }));
  const line = series.map((p) => p.x + "," + p.y).join(" ");
  const i = Math.min(focus ?? points.length - 1, points.length - 1);
  const label = (d: string) => (annual ? "FY " + d.slice(0, 4) : shortDate(d));
  const id = mini ? "fx" : "material";
  return (
    <div className={"plot" + (mini ? " mini" : "")}>
      <div
        className="graph"
        onPointerLeave={() => setFocus(undefined)}
        onPointerMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect(),
            pos = (100 * (e.clientX - rect.left)) / rect.width;
          setFocus(
            series.reduce((best, p, n) => (Math.abs(p.x - pos) < Math.abs(series[best].x - pos) ? n : best), 0),
          );
        }}
      >
        <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".22" />
              <stop offset="1" stopColor="currentColor" stopOpacity=".015" />
            </linearGradient>
          </defs>
          {[18, 50, 82].map((y) => (
            <path
              key={y}
              d={"M0 " + y + " h100"}
              stroke="#d8e5e0"
              vectorEffect="non-scaling-stroke"
              strokeDasharray="4 4"
            />
          ))}
          <polygon points={"3,100 " + line + " " + series.at(-1)!.x + ",100"} fill={"url(#" + id + ")"} />
          <polyline
            points={line}
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
            fill="none"
          />
        </svg>
        {series.map(
          ({ x, y }, n) =>
            (n === i || series.length < 12) && (
              <span key={n} className={n === i ? "dot active" : "dot"} style={{ left: x + "%", top: y + "%" }} />
            ),
        )}
        <strong style={{ left: "clamp(4rem," + series[i].x + "%,calc(100% - 4rem))", top: series[i].y + "%" }}>
          {fmt(points[i].value, 2, 6)}
        </strong>
      </div>
      <div className="ends">
        <span>{label(points[0].date)}</span>
        {i !== 0 && i !== points.length - 1 && <b>{label(points[i].date)}</b>}
        {points.length > 1 && <span>{label(points.at(-1)!.date)}</span>}
      </div>
    </div>
  );
}

function Modal({ close, children, title }: { close: () => void; children: ReactNode; title: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog aria-label={title} ref={ref} onCancel={close}>
      <div className="spread">
        <h2>{title}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function Change({ points }: { points: Point[] }) {
  if (points.length < 2) return <small>First observation</small>;
  const change = (points.at(-1)!.value / points.at(-2)!.value - 1) * 100;
  return (
    <span className={"delta " + (change > 0 ? "up" : "")}>
      {change > 0 ? <ArrowUpRight /> : change < 0 ? <ArrowDownRight /> : null}
      {signed(change)}%
    </span>
  );
}

function QuoteForm({ spec, book, save }: { spec: Spec; book: Book; save: (b: Book, q: Quote) => void }) {
  const { pending, error, run } = useAction();
  const [currency, set] = useState<Currency>("USD");
  const [unit, choose] = useState(spec.unit);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const field = (k: string) => String(data.get(k)).trim();
    const quote = {
      kind: spec.kind,
      material: field("material"),
      supplier: field("supplier"),
      unit,
      currency,
      price: field("price"),
      moq: field("moq"),
      freight: field("freight"),
      days: Number(field("days")),
      issued: field("issued"),
    };
    void run(async () => {
      if (!quote.material || !quote.supplier || Number(quote.price) <= 0)
        throw Error("Enter a material, supplier and positive price.");
      if (
        book.quotes.some(
          (q) =>
            specKey(q) === specKey(quote) &&
            norm(q.supplier) === norm(quote.supplier) &&
            q.issued === quote.issued,
        )
      )
        throw Error("This supplier already has a quote for this material and date.");
      if (book.owner) {
        const updated = await learn<Book>("/market", { owner: book.owner, quote });
        save(updated, updated.quotes[0]);
      } else {
        const q = { ...quote, id: Date.now() };
        save({ ...book, quotes: [q, ...book.quotes] }, q);
      }
    });
  }
  return (
    <form onSubmit={submit}>
      <p>
        {book.owner
          ? "Saved privately to " + book.owner + " in Lab."
          : "Guest quotes are temporary. Sign in first to keep them across visits."}{" "}
        Use practice data only.
      </p>
      <div className="fields">
        <label className="wide">
          Material specification
          <input required name="material" list="materials" maxLength={110} defaultValue={spec.material} />
        </label>
        <datalist id="materials">
          {[...new Set(book.quotes.filter((q) => q.kind === spec.kind).map((q) => q.material))].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </datalist>
        <label>
          Supplier
          <input name="supplier" required maxLength={70} list="suppliers" placeholder="Mill name" />
        </label>
        <datalist id="suppliers">
          {[...new Set(book.quotes.map((q) => q.supplier))].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </datalist>
        <label>
          Quote date
          <input type="date" name="issued" required defaultValue={day()} min="2000-01-01" max={day()} />
        </label>
        <label>
          Unit
          <select value={unit} onChange={(e) => choose(e.target.value)}>
            {(spec.kind === "Yarn" ? ["kg"] : ["kg", "m", "yd"]).map((u) => (
              <option key={u}>{u}</option>
            ))}
          </select>
        </label>
        <label>
          Currency
          <select value={currency} onChange={(e) => set(e.target.value as Currency)}>
            <option>USD</option>
            <option>BDT</option>
          </select>
        </label>
        <label>
          Unit price ({currency}/{unit})
          <input name="price" required type="number" step=".000001" min=".000001" max={1000000} />
        </label>
        <label>
          MOQ ({unit})
          <input name="moq" required type="number" step=".000001" min={0} max={10000000} defaultValue={0} />
        </label>
        <label>
          Order freight ({currency})
          <input name="freight" required type="number" step=".000001" min={0} max={10000000} defaultValue={0} />
        </label>
        <label>
          Lead time (days)
          <input name="days" required type="number" min={0} max={730} defaultValue={14} />
        </label>
      </div>
      <p>
        Match count or GSM, finish, width, unit and delivery terms for a fair comparison. One quote per supplier,
        specification, unit and date.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={pending}>
        {book.owner ? "Save quote" : "Add temporary quote"}
      </button>
    </form>
  );
}

function History({
  qs,
  reference,
  published,
  remove,
  chosen,
  choose,
}: {
  qs: Quote[];
  reference?: Reference;
  published: Listing[];
  remove: (q: Quote) => void;
  chosen: string;
  choose: (key: string) => void;
}) {
  const seriesKey = (q: Quote) => q.currency + norm(q.supplier);
  const sources = [...new Map(qs.map((q) => [seriesKey(q), q])).values()];
  const selection =
    sources.some((q) => seriesKey(q) === chosen) || (!chosen && reference)
      ? chosen
      : qs.length
        ? seriesKey(qs[0])
        : "";
  const selected = qs.filter((q) => seriesKey(q) === selection);
  const ref = selection ? undefined : reference;
  const points = ref?.points ?? selected.map((q) => ({ date: q.issued, value: +q.price })).reverse();
  const basis = ref ?? selected[0];
  const [threshold, watch] = useState("5");
  const last = points.at(-1);
  const prev = points.at(-2);
  const peers =
    ref?.checked && !prev && last
      ? published
          .filter((p) => p.kind === ref.kind && p.status !== "cached" && p.points.at(-1)?.date === last.date)
          .sort((a, b) => Number(b.material === ref.material) - Number(a.material === ref.material))
          .slice(0, 4)
      : [];
  return (
    <>
      {!!sources.length && (
        <label className="series">
          Price source
          <select value={selection} onChange={(e) => choose(e.target.value)}>
            {reference && <option value="">{reference.checked ? "Bangladesh feed" : "Published history"}</option>}
            {sources.map((q) => (
              <option value={seriesKey(q)} key={seriesKey(q)}>
                {q.supplier} · {q.currency}
              </option>
            ))}
          </select>
        </label>
      )}
      {last ? (
        <>
          <div className="spread headline">
            <div>
              <strong>{fmt(last.value, 2, 6)}</strong> {basis.currency}/{basis.unit}
            </div>
            <div>
              <Change points={points} /> {prev && <small>vs previous</small>}
            </div>
          </div>
          {prev ? (
            <Plot points={points} annual={ref?.kind === "Fabric" && !ref.checked} />
          ) : peers.length > 1 ? (
            <div className="market-peers">
              <small>
                Same-day listings · {basis.currency}/{basis.unit} · {shortDate(last.date)}
              </small>
              {peers.map((p) => {
                const price = p.points.at(-1)!.value;
                return (
                  <div key={p.key}>
                    <span>{p.material.split(" · ")[0]}</span>
                    <i
                      aria-hidden
                      style={{
                        width: (100 * price) / Math.max(...peers.map((q) => q.points.at(-1)!.value)) + "%",
                      }}
                    />
                    <b>{fmt(price)}</b>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="notice">A trend will appear after the next dated price.</p>
          )}
          {ref ? (
            <p className="source">
              {ref.checked
                ? (ref.kind === "Yarn" ? "Published " : "Observed ") + shortDate(last.date)
                : "Historical"}{" "}
              ·{" "}
              <a target="_blank" rel="noreferrer" href={ref.url}>
                {ref.source} ↗
              </a>
              {ref.checked ? (
                <>
                  {ref.kind === "Fabric" ? " · Retail listing per yard" : " · Mill LC reference, updated weekly"}
                  <br />
                  Verified {when(ref.checked)}
                  {ref.status === "cached" && (
                    <strong className="error"> · Last check failed. Showing saved price.</strong>
                  )}
                  {ref.status === "dated" && <strong className="error"> · Older than 8 days</strong>}
                </>
              ) : ref.kind === "Fabric" ? (
                " · weighted selling price per yard"
              ) : (
                " · Bangladesh"
              )}
            </p>
          ) : (
            <p className="source">Quoted unit price before freight or MOQ. Each currency has its own history.</p>
          )}
          {prev && (
            <div className="watch">
              <label>
                Flag changes ≥{" "}
                <input
                  aria-label="Change threshold percent"
                  type="number"
                  min=".01"
                  step=".01"
                  value={threshold}
                  onChange={(e) => watch(e.target.value)}
                />{" "}
                %
              </label>
              {+threshold > 0 && (
                <span role="status">
                  {Math.abs((last.value / prev.value - 1) * 100) + 1e-8 >= +threshold
                    ? "Threshold reached"
                    : "Below threshold"}
                </span>
              )}
            </div>
          )}
          <details>
            <summary>Price records ({points.length})</summary>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>
                      {basis.currency}/{basis.unit}
                    </th>
                    {!ref && (
                      <>
                        <th>MOQ</th>
                        <th>Freight</th>
                        <th>Days</th>
                        <th>Action</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {points
                    .slice()
                    .reverse()
                    .map(({ date, value }, i) => (
                      <tr key={date}>
                        <td>{shortDate(date)}</td>
                        <td>{fmt(value, 2, 6)}</td>
                        {!ref && (
                          <>
                            <td>{selected[i].moq}</td>
                            <td>{selected[i].freight}</td>
                            <td>{selected[i].days}</td>
                            <td>
                              <button aria-label={"Remove " + date} onClick={() => remove(selected[i])}>
                                <Trash2 />
                              </button>
                            </td>
                          </>
                        )}
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      ) : (
        <p className="empty">Add a dated supplier quote to start tracking this specification.</p>
      )}
    </>
  );
}

type Cost = {
  FOB: string;
  total_profit: string;
  unit_cost: string;
  landed: string;
  budget: string;
  within: boolean;
};
type Row = { index: number; eligible: boolean; booked: string; base: Cost; fx: Cost; combined: Cost };
type Comparison = { needed: string; rows: Row[] };
const initial = {
  quantity: "1000",
  usage: "0.25",
  lead: "21",
  usd: "0.65",
  bdt: "65",
  target: "3",
  commission: "3",
  margin: "12",
  alternate: "130",
  change: "5",
};
const keyFor = (q: Quote) => [q.id, q.price, q.issued, q.currency].join("-");
function Scenario({
  qs,
  reference,
  spec,
  rate,
  manual,
  setRate,
}: {
  qs: Quote[];
  reference?: Reference;
  spec: Spec;
  rate: string;
  manual: boolean;
  setRate: (s: string) => void;
}) {
  const [fields, set] = useState({ ...initial, ...(spec.unit !== "kg" ? { usage: "1.5", target: "6" } : {}) });
  const [id, pick] = useState("");
  const [result, show] = useState<{ key: string; data?: Comparison; error?: string }>();
  const quotes = latest(qs);
  if (!quotes.length && reference)
    quotes.push({
      ...reference,
      id: 0,
      supplier: reference.checked
        ? reference.kind === "Yarn"
          ? "Mill LC reference"
          : "Retail listing"
        : "Historical reference",
      issued: reference.points.at(-1)!.date,
      price: String(reference.points.at(-1)!.value),
      days: 0,
      moq: "0",
      freight: "0",
    });
  const [page, go] = useState(0);
  const pages = Math.ceil(quotes.length / 20);
  const group = Math.min(page, Math.max(pages - 1, 0));
  const batch = quotes.slice(group * 20, group * 20 + 20);
  const body = {
    ...fields,
    quantity: Number(fields.quantity),
    lead: Number(fields.lead),
    rate,
    offers: batch.map(({ currency, price, moq, freight, days }) => ({ currency, price, moq, freight, days })),
  };
  const key = JSON.stringify(body);
  const valid =
    !!batch.length &&
    Object.values({ ...fields, rate }).every((v) => v !== "") &&
    +rate >= 1 &&
    +rate <= 1000 &&
    +fields.alternate >= 1 &&
    +fields.alternate <= 1000;
  useEffect(() => {
    if (!valid) return;
    let active = true;
    const timer = setTimeout(
      () =>
        learn<Comparison>("/api/lab/market/compare", JSON.parse(key), "omit")
          .then((data) => {
            if (active) show({ key, data });
          })
          .catch((e) => {
            if (active) show({ key, error: e.message });
          }),
      300,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [key, valid]);
  const resultNow = valid && result?.key === key ? result : null;
  const data = resultNow?.data;
  const current = data?.rows.find((r) => keyFor(batch[r.index]) === id) ?? data?.rows[0];
  const chosen = current && batch[current.index];
  function input(k: keyof typeof initial, label: string, min = 0, max = 1000000) {
    return (
      <label>
        {label}
        <input
          type="number"
          required
          value={fields[k]}
          min={min}
          max={max}
          step={k === "lead" || k === "quantity" ? 1 : "any"}
          onChange={(e) => set({ ...fields, [k]: e.target.value })}
        />
      </label>
    );
  }
  return (
    <>
      <section id="suppliers">
        <div className="spread">
          <h2>Supplier comparison</h2>
          <small>
            {spec.material} · {spec.unit}
          </small>
        </div>
        <p>
          Latest quote per supplier for this specification and unit. Check availability, delivery terms and quote
          validity with the mill.
        </p>
        <div className="fields">
          {input("quantity", "Order (pcs)", 1, 10000000)}
          {input("usage", "Gross usage (" + spec.unit + "/pc)", 0.000001)}
          {input("lead", "Max lead (days)", 0, 730)}
          <label>
            Base BDT per USD
            <input
              type="number"
              step="any"
              min="1"
              max="1000"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
            <small>{manual ? "Manual scenario" : "Frankfurter reference"}</small>
          </label>
        </div>
        {pages > 1 && (
          <label>
            Compare a group of 20, newest first
            <select value={group} onChange={(e) => go(+e.target.value)}>
              {Array.from({ length: pages }, (_, i) => (
                <option key={i} value={i}>
                  Group {i + 1}
                </option>
              ))}
            </select>
          </label>
        )}
        {!qs.length && (
          <p className="notice">
            {reference
              ? (reference.checked ? "Using the latest available reference. " : "Using a historical price. ") +
                "Assumes zero freight and no MOQ. Add a supplier quote to replace it."
              : "Add a quote for this material to compare costs."}
          </p>
        )}
        {!!quotes.length && !data && (
          <p role="status" className={valid && !resultNow ? "" : "error"}>
            {!valid ? "Complete all fields. Enter FX rates from 1 to 1,000." : resultNow?.error || "Calculating…"}
          </p>
        )}
        {data && (
          <>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Supplier / date</th>
                    <th>Price / {spec.unit}</th>
                    <th>Lead</th>
                    <th>MOQ / booked ({spec.unit})</th>
                    <th>Freight</th>
                    <th>Material + freight</th>
                    <th>FOB / pc</th>
                    <th>Model FX</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r, n) => {
                    const q = batch[r.index];
                    return (
                      <tr key={q.id} className={current === r ? "selected" : ""}>
                        <td>
                          <b>{q.supplier}</b>
                          <small>{shortDate(q.issued)}</small>
                        </td>
                        <td>
                          {q.currency} {fmt(q.price, 2, 6)}
                        </td>
                        <td>
                          {q.id ? q.days + " d" : "—"}
                          {!r.eligible && <small className="error">Late</small>}
                        </td>
                        <td>
                          {fmt(q.moq, 0, 4)} / {fmt(r.booked, 0, 4)}
                        </td>
                        <td>
                          {q.currency} {fmt(q.freight, 2, 6)}
                        </td>
                        <td>
                          <b>${fmt(r.base.landed)}</b>
                          {q.id !== 0 && r.eligible && n === 0 && (
                            <small>{pages > 1 ? "Lowest on time in group" : "Lowest on time"}</small>
                          )}
                        </td>
                        <td>
                          ${fmt(r.base.FOB, 4)}
                          <small>{r.base.within ? "In budget" : "Over budget"}</small>
                        </td>
                        <td>
                          <button
                            aria-label={"Model " + q.supplier}
                            aria-pressed={current === r}
                            onClick={() => pick(keyFor(q))}
                          >
                            {current === r ? <Check /> : <ArrowRight />}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>
              Required {fmt(data.needed, 0, 4)} {spec.unit}. Book the larger of required volume and MOQ, then add
              freight once. {qs.length > 0 && !data.rows[0].eligible && "No supplier meets the lead time."}
            </p>
          </>
        )}
      </section>
      <section id="impact">
        <div className="spread">
          <h2>USD/BDT rate impact</h2>
          <b>{chosen?.supplier}</b>
        </div>
        <p>
          Keep the buyer offer fixed. Compare required FOB and order profit as the exchange rate and material price
          move.
        </p>
        <div className="fields">
          {input("target", "Buyer offer (USD/pc)", 0.000001)}
          {input("usd", "Other USD/pc")}
          {input("bdt", "Other BDT/pc")}
          {input("alternate", "Scenario BDT per USD", 1, 1000)}
          {input("margin", "Margin (%)", 0, 99.99)}
          {input("commission", "Commission (%)", 0, 99.99)}
          {input("change", "Material change (%)", -99.99, 1000)}
        </div>
        {current && chosen ? (
          <>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Cost / pc</th>
                    <th>Target FOB / pc</th>
                    <th>Order profit</th>
                    <th>Profit change</th>
                    <th>
                      Max {chosen.currency}/{chosen.unit}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {[current.base, current.fx, current.combined].map((r, i) => (
                    <tr key={i}>
                      <td>
                        {
                          [
                            "Base · " + rate,
                            "FX only · " + fields.alternate,
                            "FX + material " + signed(+fields.change) + "%",
                          ][i]
                        }
                      </td>
                      <td>${fmt(r.unit_cost, 4)}</td>
                      <td>${fmt(r.FOB, 4)}</td>
                      <td>${fmt(r.total_profit)}</td>
                      <td>{i ? signed(+r.total_profit - +current.base.total_profit) + " USD" : "—"}</td>
                      <td>
                        {+r.budget < 0 ? "No budget" : fmt(r.budget, 4)}
                        <small>{r.within ? "In budget" : "Over budget"}</small>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="notice">
              FX alone changes total profit by{" "}
              <b>{signed(+current.fx.total_profit - +current.base.total_profit)} USD</b>. With the price change,
              profit moves by <b>{signed(+current.combined.total_profit - +current.base.total_profit)} USD</b>{" "}
              versus base.
            </p>
            <details>
              <summary>How the calculation works</summary>
              <p>
                Divide BDT costs by BDT per USD. Only the material unit price changes in the last row. Order
                freight stays fixed in the quoted currency.
              </p>
              <p>
                FOB = unit cost ÷ (1 − margin − commission). Profit = pieces × (buyer offer × (1 − commission) −
                unit cost). Both percentages are shares of the selling price.
              </p>
              <p>
                The maximum rate uses the buyer offer less required margin, commission, other costs and freight,
                divided by booked units. It is shown in the supplier currency. Add any applicable duties or extra
                charges to other costs.
              </p>
            </details>
          </>
        ) : (
          <p role="status">
            {!quotes.length
              ? "Add a quote above to run this scenario."
              : resultNow?.error || (!valid ? "Check the rates and all required values." : "Calculating…")}
          </p>
        )}
      </section>
    </>
  );
}

function App() {
  const [book, load] = useState<Book>();
  const feed = useFeed();
  const published = feed.data?.prices ?? [];
  const references = [...published, ...archive];
  const defaultYarn = published.find((p) => p.kind === "Yarn") ?? archive[0];
  const defaultFabric = librarySpec ?? published.find((p) => p.kind === "Fabric") ?? archive[2];
  const [selection, select] = useState<Spec | undefined>(librarySpec);
  const spec = selection ?? defaultYarn;
  const [series, choose] = useState("");
  const [modal, open] = useState("");
  const [manual, setRate] = useState<string | null>(null);
  const { pending, error, run } = useAction();
  const { points, status, reload } = useRates();
  const ref = points.at(-1);
  const rate = manual ?? String(ref?.value ?? "");
  function refresh() {
    open("");
    load(undefined);
    void run(async () => {
      try {
        load(await learn<Book>("/market"));
      } catch (e) {
        if (e instanceof LearningError && e.status === 401) load(blank);
        else throw e;
      }
    });
  }
  useEffect(() => {
    refresh();
    function restore(e: PageTransitionEvent) {
      if (e.persisted) refresh();
    }
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);
  const existing = book?.quotes ?? [];
  const specs = new Map(
    [...references, ...(librarySpec ? [librarySpec] : []), ...existing].map((q) => [specKey(q), q]),
  );
  const qs = existing.filter((q) => specKey(q) === specKey(spec)).sort(byDate);
  const reference = references.find((r) => specKey(r) === specKey(spec));
  function change(s: Spec) {
    select({ kind: s.kind, material: s.material, unit: s.unit });
    const q = existing.filter((q) => specKey(q) === specKey(s)).sort(byDate)[0];
    choose(q ? q.currency + norm(q.supplier) : "");
  }
  function account() {
    if (book?.owner)
      void run(async () => {
        await learn("/logout", {});
        load(blank);
        change(defaultYarn);
        choose("");
      });
    else if (!existing.length || confirm("Signing in will clear temporary quotes. Continue?")) open("account");
  }
  function remove(q: Quote) {
    if (!book || pending || !confirm("Remove the " + q.issued + " quote from " + q.supplier + "?")) return;
    void run(async () => {
      const updated = book.owner
        ? await learn<Book>("/market/remove", { owner: book.owner, id: q.id })
        : { ...book, quotes: existing.filter((r) => r.id !== q.id) };
      load(updated);
      if (
        !reference &&
        !updated.quotes.some((r) => specKey(r) === specKey(spec)) &&
        specKey(spec) !== (librarySpec && specKey(librarySpec))
      )
        change(spec.kind === "Yarn" ? defaultYarn : defaultFabric);
    });
  }
  return (
    <>
      <header className="lab-header">
        <div className="lab-wrap lab-nav">
          <a href="/lab/" className="lab-mark">
            <img src="/mark.svg" alt="" width="34" height="34" /> MerchPilot Lab
          </a>
          <nav>
            <a href="/lab/studio/">Costing Studio</a>
            <a href="/lab/library/">Knowledge Library</a>
            <button disabled={!book || pending} onClick={account}>
              <UserRound />
              {book?.owner ? book.owner + " · Sign out" : "Lab sign-in"}
            </button>
          </nav>
        </div>
      </header>
      <main className="lab-wrap">
        <div className="spread intro">
          <div>
            <div className="kicker">Bangladesh · Sourcing</div>
            <h1>Market Intelligence</h1>
            <p>Track mill prices and see what a quote means for your buyer offer.</p>
          </div>
          <button
            className="primary"
            disabled={!book || pending}
            onClick={() => {
              select(spec);
              open("quote");
            }}
          >
            <Plus /> Add quote
          </button>
        </div>
        <FeedBar feed={feed} open={open} />
        <nav className="tabs" aria-label="Market tools">
          <button onClick={() => change(defaultYarn)} aria-pressed={spec.kind === "Yarn"}>
            <LineChart /> Yarn price tracker
          </button>
          <button onClick={() => change(defaultFabric)} aria-pressed={spec.kind === "Fabric"}>
            <Layers /> Fabric price history
          </button>
          <a href="#suppliers">Supplier comparison</a>
          <a href="#impact">USD/BDT impact</a>
        </nav>
        {error && (
          <p className="error" role="alert">
            {error} <button onClick={refresh}>Reload quotes</button>
          </p>
        )}
        <div className="grid">
          <section>
            <div className="spread">
              <h2>{spec.kind === "Yarn" ? "Yarn price tracker" : "Fabric price history"}</h2>
              <small>{book?.owner ? "Private Lab history" : "Guest · temporary quotes"}</small>
            </div>
            <select
              className="spec"
              aria-label="Material"
              value={specKey(spec)}
              onChange={(e) => change(specs.get(e.target.value)!)}
            >
              {[...specs.entries()]
                .filter(([, q]) => q.kind === spec.kind)
                .map(([k, q]) => (
                  <option key={k} value={k}>
                    {q.material} / {q.unit}
                    {archive.some((a) => specKey(a) === k) ? " · archive" : ""}
                  </option>
                ))}
            </select>
            <History {...{ qs, reference, published, remove, chosen: series, choose }} />
          </section>
          <section className="fx">
            <div className="spread">
              <h2>
                <ArrowLeftRight /> USD / BDT
              </h2>
              <button aria-label="Refresh exchange rate" onClick={reload}>
                <RefreshCw />
              </button>
            </div>
            <p>BDT for 1 US dollar</p>
            {ref && (
              <>
                <div className="spread headline">
                  <strong>{fmt(ref.value, 2, 6)}</strong>
                  <Change points={points} />
                </div>
                <Plot points={points} mini />
                <p className="source">As of {shortDate(ref.date)} · change vs previous observation</p>
                <details>
                  <summary>Daily rates ({points.length})</summary>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>BDT / USD</th>
                        </tr>
                      </thead>
                      <tbody>
                        {points
                          .slice()
                          .reverse()
                          .map((p) => (
                            <tr key={p.date}>
                              <td>{shortDate(p.date)}</td>
                              <td>{fmt(p.value, 2, 6)}</td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </>
            )}
            {status && (
              <p role="status" className="notice">
                {status}
              </p>
            )}
            <p>
              Indicative rate from{" "}
              <a href="https://frankfurter.dev/" target="_blank" rel="noreferrer">
                Frankfurter ↗
              </a>
              . Use your bank’s rate for a firm offer.
            </p>
            {ref && manual !== null ? (
              <button onClick={() => setRate(null)}>Use reference rate</button>
            ) : (
              <a className="jump" href="#suppliers">
                Adjust base rate <ArrowRight />
              </a>
            )}
          </section>
        </div>
        {book && (
          <Scenario key={specKey(spec)} {...{ qs, reference, spec, rate, manual: manual !== null, setRate }} />
        )}
        <footer className="spread">
          <span>Training only · Separate from ERP orders and supplier files</span>
          <a href="/lab/studio/">
            <BookOpen /> Costing Studio
          </a>
        </footer>
      </main>
      {(modal === "prices" || modal === "alerts") && (
        <Modal close={() => open("")} title={modal === "alerts" ? "Price alerts" : "Bangladesh prices"}>
          <PriceList
            feed={feed}
            alerts={modal === "alerts"}
            select={(item) => {
              select(item);
              choose("");
              open("");
            }}
          />
        </Modal>
      )}
      {modal === "quote" && book && (
        <Modal close={() => open("")} title={"Add " + spec.kind.toLowerCase() + " quote"}>
          <QuoteForm
            spec={spec}
            book={book}
            save={(b, q) => {
              load(b);
              change(q);
              choose(q.currency + norm(q.supplier));
              open("");
            }}
          />
        </Modal>
      )}
      {modal === "account" && (
        <Modal close={() => open("")} title="Learner account">
          <Auth
            ready={() => {
              change(defaultYarn);
              choose("");
              refresh();
            }}
          />
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("market")!).render(<App />);

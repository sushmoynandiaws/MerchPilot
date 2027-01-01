import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  BookmarkPlus,
  BookOpen,
  Calculator,
  Check,
  ChevronRight,
  Copy,
  Download,
  FileSpreadsheet,
  History,
  Layers,
  Link2,
  LockKeyhole,
  Search,
  Shirt,
  Sparkles,
  Upload,
  UserRound,
  X,
} from "lucide-react";
import { Auth, learn, LearningError, useAction, when } from "./lab-learning";
import "./lab.css";
import "./lab-studio.css";

const api = "/api/lab/studio";
const privateApi = "/studio";
type Sheet = Record<string, string | number> & { template: string; reference: string; source: "A" | "B" };
type Style = {
  id: string;
  group: string;
  title: string;
  fabric: string;
  trim: string;
  finish: string;
  basis: "knit" | "woven" | "yarn";
  defaults: Sheet;
};
type Quote = Record<
  "FOB" | "minimum" | "unit_cost" | "unit_profit" | "total_cost" | "total_profit" | "fabric" | "booked" | "extra",
  string
>;
type Result = {
  sources: Record<"A" | "B", Quote>;
  gross: string;
  needed: string;
  unit: string;
  cm: string;
  setup: string;
};
type Entry = {
  sheet: Sheet;
  result: Result;
  note: string;
  number: number;
  created: number;
  expires: number | null;
  title: string;
  fabric: string;
};
type Library = { owner: string; entries: Entry[] };
type Estimate = { sheet: Sheet; price: string; used: string[]; unapplied: string[] };
type Suggestions = { estimates: Estimate[]; warnings: string[] };
type Buyer = {
  reference: string;
  number: number;
  title: string;
  fabric: string;
  quantity: number;
  FOB: string;
  value: string;
  expires: number;
};
const views = ["Worksheet", "Templates", "AI costing", "Revisions"] as const;
type View = (typeof views)[number] | "Excel import" | "Account";
const names: Record<string, string> = {
  quantity: "Quantity",
  reference: "Style reference",
  net: "Panel area",
  spec: "Fabric GSM",
  marker: "Marker efficiency",
  waste: "Waste add-on",
  rate_a: "A rate",
  rate_b: "B rate",
  moq_a: "A minimum",
  moq_b: "B minimum",
  trims: "Trim kit",
  pack: "Packaging",
  smv: "SMV",
  cpm: "Cost per minute",
  efficiency: "Line efficiency",
  finish: "Finishing",
  setup: "One-time setup",
  overhead: "Overhead",
  freight: "Seller transport",
  commission: "Commission",
  margin: "Target margin",
  source: "Supplier",
  template: "Template",
};
const amount = (n: number | string, digits = 4) =>
  Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: digits });
const errorMessage = (e: unknown) => (e instanceof Error ? e.message : "Please try again.");
const unitOf = (s: Style) => (s.basis === "woven" ? "m" : "kg");
const publicRequest = <T,>(path: string, data?: object) => learn<T>(api + path, data, "omit");

function Header({ children }: { children?: React.ReactNode }) {
  return (
    <header className="studio-top">
      <div className="studio-wrap">
        <a href="/lab/" className="lab-mark">
          <img src="/mark.svg" width="31" height="31" alt="" />
          MerchPilot Lab
        </a>
        {children}
      </div>
    </header>
  );
}

function BuyerPage({ token }: { token: string }) {
  const [quote, setQuote] = useState<Buyer>();
  const [error, setError] = useState("");
  useEffect(() => {
    publicRequest<Buyer>("/buyer", { token })
      .then(setQuote)
      .catch((e) => setError(errorMessage(e)));
  }, [token]);
  return (
    <>
      <Header />
      <main className="buyer-page studio-wrap">
        {error ? (
          <p role="alert" className="lab-error">
            {error}
          </p>
        ) : !quote ? (
          <p role="status">Opening quote…</p>
        ) : (
          <section className="paper">
            <div className="kicker">Buyer quotation · Revision {quote.number}</div>
            <h1>{quote.reference}</h1>
            <h2>{quote.title}</h2>
            <p>{quote.fabric}</p>
            <dl>
              <div>
                <dt>Order quantity</dt>
                <dd>{quote.quantity.toLocaleString("en-US")} pcs</dd>
              </div>
              <div>
                <dt>FOB per piece</dt>
                <dd>USD {quote.FOB}</dd>
              </div>
              <div>
                <dt>Order value</dt>
                <dd>USD {amount(quote.value, 2)}</dd>
              </div>
              <div>
                <dt>Link valid until</dt>
                <dd>{when(quote.expires)}</dd>
              </div>
            </dl>
            <p className="note">MerchPilot Lab training quotation. For practice only.</p>
            <button onClick={() => window.print()}>Print quote</button>
          </section>
        )}
      </main>
    </>
  );
}

function Templates({ catalog, choose }: { catalog: Style[]; choose: (s: Sheet) => void }) {
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState("");
  const options = Array.from(new Set(catalog.map((t) => t.group)));
  const filtered = catalog.filter(
    (t) =>
      (!group || t.group === group) &&
      query
        .toLowerCase()
        .trim()
        .split(/\s+/)
        .every((word) =>
          [t.title, t.group, t.fabric, t.finish, t.id, t.trim].join(" ").toLowerCase().includes(word),
        ),
  );
  return (
    <section>
      <div className="template-tools">
        <label className="find-style">
          <Search />
          <input
            type="search"
            value={query}
            placeholder="Search style, fabric, trim or code"
            aria-label="Search templates"
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <select aria-label="Category" value={group} onChange={(e) => setGroup(e.target.value)}>
          <option value="">All categories</option>
          {options.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
        <small>{filtered.length} templates</small>
      </div>
      {!filtered.length && <p>No matching style. Try another fabric or category.</p>}
      <div className="catalog-grid">
        {filtered.map((t) => (
          <button className="paper template-card" key={t.id} onClick={() => choose(t.defaults)}>
            <span className="kicker">
              {t.group} · {t.id}
            </span>
            <strong>{t.title}</strong>
            <span>
              {t.fabric}{" "}
              {t.basis === "yarn" ? "" : " · " + t.defaults.spec + (t.basis === "woven" ? " cm" : " GSM")}
            </span>
            <span>
              {t.finish} · {t.defaults.smv} min
            </span>
            <span className="link">
              Use template <ArrowRight />
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

async function fileRequest<T>(path: string, file: File): Promise<T> {
  if (file.size > 1000000) throw Error("Choose a file up to 1 MB.");
  const res = await fetch(api + path, {
    method: "POST",
    credentials: "omit",
    headers: { "X-MerchPilot": "1", "Content-Type": "application/octet-stream" },
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw Error(data?.detail || "File could not be read.");
  return data;
}

function Intake({ ai, catalog, choose }: { ai: boolean; catalog: Style[]; choose: (s: Sheet) => void }) {
  const sample =
    "Cotton crew neck T-shirt, 2,000 pcs, 180 GSM, panel area 1.22 m², USD 4.50/kg, waste 5%, SMV 8, margin 12%";
  const [brief, setBrief] = useState("");
  const [suggestion, setSuggestion] = useState<Suggestions>();
  const { run, pending, error } = useAction();
  const [fileName, setFileName] = useState("");
  return (
    <div className="intake">
      <section className="paper">
        <div className="kicker">{ai ? "Local AI · Template matching" : "Excel · Inputs sheet"}</div>
        <h2>{ai ? "Estimate from a tech pack" : "Import a costing sheet"}</h2>
        {ai ? (
          <>
            <p>
              Paste a brief or upload a text PDF. A local nearest-neighbour model matches your brief to Lab
              templates. Stated values replace matching defaults. Review every estimate.
            </p>
            <details>
              <summary>What can the model read?</summary>
              <p>
                Include a garment, material and quantity in pcs. Specify GSM, area in m², usable width in cm or
                yarn weight in g. Add SMV, waste %, margin %, commission % or a supplier price in USD/kg or USD/m.
              </p>
              <p>
                Use selectable text. Scans and images need transcription. The Lab server processes the brief
                without an external AI provider.
              </p>
            </details>
            <p lang="bn">কোনো দাম দেওয়া না থাকলে অনুশীলনের দর ব্যবহার হবে। অনুমোদনের আগে মাপ ও একক মিলিয়ে নাও।</p>
            <label className="lab-field">
              Buyer brief
              <textarea
                placeholder={sample}
                value={brief}
                maxLength={1000}
                rows={5}
                onChange={(e) => {
                  setBrief(e.target.value);
                  setSuggestion(undefined);
                }}
                disabled={pending}
              />
            </label>
            <div className="lab-actions">
              <button
                disabled={pending}
                onClick={() => {
                  setBrief(sample);
                  setSuggestion(undefined);
                }}
              >
                Use example
              </button>
              <button
                className="lab-primary"
                disabled={pending || brief.trim().length < 3}
                onClick={() =>
                  void run(async () => {
                    setSuggestion(undefined);
                    setFileName("");
                    setSuggestion(await publicRequest<Suggestions>("/suggest", { text: brief }));
                  })
                }
              >
                <Sparkles />
                Estimate cost
              </button>
            </div>
            <hr />
          </>
        ) : (
          <p>
            Export an Excel workbook from the worksheet, edit values in column B of Inputs, then upload it here.
            Formula cells on other tabs are ignored. Import never creates a revision automatically.
          </p>
        )}
        <label className="upload">
          <Upload />
          {ai ? "Upload tech pack PDF" : "Choose .xlsx workbook"}
          <input
            type="file"
            aria-label={ai ? "Tech pack PDF" : "Studio workbook"}
            accept={ai ? ".pdf" : ".xlsx"}
            disabled={pending}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              setSuggestion(undefined);
              setFileName(file.name);
              void run(async () => {
                if (ai) setSuggestion(await fileRequest<Suggestions>("/tech-pack", file));
                else {
                  const preview = await fileRequest<Estimate>("/import", file);
                  setSuggestion({ estimates: [preview], warnings: [] });
                }
              });
            }}
          />
        </label>
        <p className="note">{fileName || "Up to 1 MB · Use fictional Lab data only."}</p>
        {error && (
          <p role="alert" className="lab-error">
            {error}
          </p>
        )}
      </section>
      <section className="previews">
        <h2>{ai ? "Suggested drafts" : "Import preview"}</h2>
        {pending ? (
          <p role="status">Checking inputs…</p>
        ) : !suggestion ? (
          <p>Review the estimate here before opening it in your worksheet.</p>
        ) : (
          <>
            {suggestion.warnings.map((x) => (
              <p className="lab-error" key={x}>
                {x}
              </p>
            ))}
            {suggestion.estimates.map(({ sheet, used, unapplied, price }) => {
              const style = catalog.find((t) => t.id === sheet.template)!;
              return (
                <section className="paper match" key={sheet.template}>
                  <div className="kicker">
                    {style.id} · {sheet.reference}
                  </div>
                  <h3>
                    {style.title} · {style.fabric}
                  </h3>
                  <p>
                    {sheet.quantity} pcs · Supplier {sheet.source} · <strong>FOB ${price}</strong>
                  </p>
                  {ai && (
                    <>
                      <small>
                        From brief ·{" "}
                        {used.length
                          ? used
                              .map(
                                (k) =>
                                  (k === "spec" && style.basis === "woven"
                                    ? "Width"
                                    : k === "net" && style.basis === "yarn"
                                      ? "Grams"
                                      : names[k]) +
                                  " " +
                                  sheet[k],
                              )
                              .join(", ")
                          : "Style match only"}
                      </small>
                      <p className="note">
                        Other values are template assumptions.
                        {unapplied.length > 0 ? " Not applied: " + unapplied.join(", ") : ""}
                      </p>
                    </>
                  )}
                  <button onClick={() => choose(sheet)}>
                    {ai ? "Use draft" : "Apply import"}
                    <ArrowRight />
                  </button>
                </section>
              );
            })}
          </>
        )}
      </section>
    </div>
  );
}

function Summary({
  sheet,
  result,
  save,
  pending,
  owner,
}: {
  sheet: Sheet;
  result?: Result;
  save: (note: string) => void;
  pending: boolean;
  owner: string;
}) {
  const [note, setNote] = useState("");
  const q = result?.sources[sheet.source];
  return (
    <aside className="summary paper">
      <div className="price-box">
        <span>Target FOB · USD / pc</span>
        <div aria-live="polite" data-testid="studio-fob">
          {q ? "$" + q.FOB : "—"}
        </div>
        <span>
          {Number(sheet.quantity).toLocaleString("en-US")} pcs · Supplier {sheet.source}
        </span>
      </div>
      <div className="summary-body">
        <h3>Cost per piece</h3>
        {q && result && (
          <>
            <dl>
              {[
                ["Material", q.fabric],
                ["Making", result.cm],
                ["Trims & packing", Number(sheet.trims) + Number(sheet.pack)],
                ["Finishing & setup", Number(sheet.finish) + Number(result.setup)],
                ["Overhead & transport", Number(sheet.overhead) + Number(sheet.freight)],
                ["Unit cost", q.unit_cost],
                ["Break-even", q.minimum],
                ["Order cost", q.total_cost],
                ["Target profit", q.total_profit],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>${amount(v)}</dd>
                </div>
              ))}
            </dl>
            <div className="usage">
              <span>Material booking</span>
              <strong>
                {amount(q.booked)} {result.unit}
              </strong>
              <small>
                {amount(result.needed)} required · {amount(q.extra)} extra
              </small>
            </div>
            {Number(q.extra) > 0 && (
              <p className="warning">Minimum order applies. Surplus is charged to this order.</p>
            )}
            <details>
              <summary>How FOB is calculated</summary>
              <p>CM = SMV × cost per minute ÷ line efficiency. Setup is spread over all pieces.</p>
              <p>FOB = unit cost ÷ (1 − commission rate − margin rate). Profit uses the unrounded FOB.</p>
            </details>
          </>
        )}
        {owner && (
          <label className="lab-field">
            Revision note
            <input
              maxLength={120}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. New fabric price"
            />
          </label>
        )}
        <button className="lab-primary save" disabled={pending || !q} onClick={() => save(note)}>
          <BookmarkPlus />
          {owner ? "Save revision" : "Sign in to save"}
        </button>
        <small className="privacy">
          <LockKeyhole />
          Private until you create a buyer link
        </small>
      </div>
    </aside>
  );
}

function Compare({ entries, open }: { entries: Entry[]; open: (e: Entry) => void }) {
  const [left, setLeft] = useState(entries[1]?.number ?? 1);
  const [right, setRight] = useState(entries[0].number);
  const a = entries.find((e) => e.number === left)!,
    b = entries.find((e) => e.number === right)!;
  const first = a.result.sources[a.sheet.source],
    second = b.result.sources[b.sheet.source];
  const rows: [string, string | number, string | number][] = [
    ["FOB / pc", first.FOB, second.FOB],
    ["Unit cost", first.unit_cost, second.unit_cost],
    ["Order cost", first.total_cost, second.total_cost],
    ["Target profit", first.total_profit, second.total_profit],
    ["Fabric / pc", first.fabric, second.fabric],
    ["Making / pc", a.result.cm, b.result.cm],
  ];
  for (const k of Object.keys(names)) {
    if (String(a.sheet[k]) !== String(b.sheet[k]))
      rows.push([
        k === "net" ? "Area or yarn weight" : k === "spec" ? "GSM or width" : names[k],
        a.sheet[k],
        b.sheet[k],
      ]);
  }
  return (
    <section className="paper comparison">
      <div className="block-title">
        <h2>Compare revisions</h2>
        <button onClick={() => open(b)}>
          Open R{b.number} <ArrowRight />
        </button>
      </div>
      <div className="pair">
        {(["From", "To"] as const).map((label, i) => (
          <label key={label} className="lab-field">
            {label}
            <select value={i ? right : left} onChange={(e) => (i ? setRight : setLeft)(Number(e.target.value))}>
              {entries.map((e) => (
                <option value={e.number} key={e.number}>
                  R{e.number} · {e.title} · {e.sheet.template}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {left === right ? (
        <p>Choose two different revisions to see changes.</p>
      ) : (
        <div className="lab-scroll">
          <table>
            <thead>
              <tr>
                <th>Metric or changed input</th>
                <th>R{left}</th>
                <th>R{right}</th>
                <th>Change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, x, y]) => {
                const delta = Number(y) - Number(x);
                return (
                  <tr key={label}>
                    <td>{label}</td>
                    <td>{x}</td>
                    <td>{y}</td>
                    <td>{Number.isFinite(delta) ? (delta > 0 ? "+" : "") + amount(delta, 6) : "Changed"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function HistoryView({
  library,
  open,
  refresh,
}: {
  library: Library;
  open: (e: Entry) => void;
  refresh: () => Promise<void>;
}) {
  const refs = Array.from(new Set(library.entries.map((e) => e.sheet.reference)));
  const [ref, setRef] = useState(refs[0]);
  const [target, setTarget] = useState<Entry>();
  const [days, setDays] = useState(7);
  const [url, setUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const { run, pending, error } = useAction();
  const current = refs.includes(ref) ? ref : refs[0];
  const entries = library.entries.filter((e) => e.sheet.reference === current).sort((a, b) => b.number - a.number);
  function act(action: "share" | "revoke" | "remove", entry: Entry) {
    void run(async () => {
      setUrl("");
      setCopied(false);
      const result = await learn<{ token?: string }>(privateApi + "/" + action, {
        owner: library.owner,
        reference: entry.sheet.reference,
        number: entry.number,
        days,
      });
      if (result.token) setUrl(location.origin + "/lab/studio/#quote=" + result.token);
      else setTarget(undefined);
      await refresh();
    });
  }
  if (!entries.length)
    return <div className="paper">No saved revisions. Save a worksheet to compare prices or share a quote.</div>;
  return (
    <>
      <div className="block-title collection">
        <label className="lab-field">
          Saved reference
          <select
            value={current}
            disabled={pending}
            onChange={(e) => {
              setRef(e.target.value);
              setTarget(undefined);
              setUrl("");
            }}
          >
            {refs.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <button disabled={pending} onClick={() => void run(refresh)}>
          Refresh history
        </button>
      </div>
      {error && (
        <p role="alert" className="lab-error">
          {error}
        </p>
      )}
      <div className="revision-layout">
        <section className="paper">
          <h2>Revision history</h2>
          {entries.map((e) => (
            <div className="rev" key={e.number}>
              <div className="block-title">
                <strong>
                  R{e.number} · ${e.result.sources[e.sheet.source].FOB}
                </strong>
                <small>{when(e.created)}</small>
              </div>
              <p>
                {e.title} · {e.sheet.quantity} pcs
              </p>
              {e.note && <p>{e.note}</p>}
              {e.expires && <small>Shared until {when(e.expires)}</small>}
              <div className="lab-actions">
                <button onClick={() => open(e)}>Open</button>
                <button
                  disabled={pending}
                  onClick={() => {
                    setTarget(e);
                    setUrl("");
                    setCopied(false);
                  }}
                >
                  <Link2 />
                  Buyer link
                </button>
                {e.expires && (
                  <button disabled={pending} onClick={() => act("revoke", e)}>
                    Revoke
                  </button>
                )}
              </div>
            </div>
          ))}
          <button
            className="plain danger"
            disabled={pending}
            onClick={() => {
              if (confirm("Delete all revisions and buyer links for " + current + "? This cannot be undone."))
                act("remove", entries[0]);
            }}
          >
            Delete series
          </button>
        </section>
        <div>
          {target && (
            <section className="paper share">
              <div className="block-title">
                <h2>Buyer preview · R{target.number}</h2>
                <button className="plain" aria-label="Close preview" onClick={() => setTarget(undefined)}>
                  <X />
                </button>
              </div>
              <p>
                {target.sheet.reference} · {target.title} · {target.fabric}
              </p>
              <strong>
                {target.sheet.quantity} pcs · FOB ${target.result.sources[target.sheet.source].FOB} / pc
              </strong>
              <p>
                Anyone with this link can see the reference, revision, style, fabric, quantity, FOB, order value
                and expiry. Costs and private notes stay hidden.
              </p>
              {url ? (
                <>
                  <label className="lab-field">
                    Buyer URL
                    <input value={url} readOnly onFocus={(e) => e.target.select()} />
                  </label>
                  <div className="lab-actions">
                    <button
                      onClick={() =>
                        void run(async () => {
                          await navigator.clipboard.writeText(url);
                          setCopied(true);
                        })
                      }
                    >
                      {copied ? <Check /> : <Copy />}
                      {copied ? "Copied" : "Copy link"}
                    </button>
                    <a href={url} target="_blank" rel="noreferrer" className="lab-primary">
                      View buyer quote
                    </a>
                  </div>
                  <p className="note">Copy it now. Only a fingerprint of this link is stored.</p>
                </>
              ) : (
                <div className="lab-actions">
                  <select
                    aria-label="Link validity"
                    value={days}
                    onChange={(e) => setDays(Number(e.target.value))}
                  >
                    <option value={1}>1 day</option>
                    <option value={7}>7 days</option>
                    <option value={30}>30 days</option>
                  </select>
                  <button disabled={pending} className="lab-primary" onClick={() => act("share", target)}>
                    {target.expires ? "Replace existing link" : "Create buyer link"}
                  </button>
                </div>
              )}
            </section>
          )}
          {entries.length > 1 ? (
            <Compare key={current + "-" + entries[0].number} entries={entries} open={open} />
          ) : (
            <section className="paper">Save a second revision with the same reference to compare changes.</section>
          )}
        </div>
      </div>
    </>
  );
}

function Studio() {
  const [catalog, setCatalog] = useState<Style[]>([]);
  const [sheet, setSheet] = useState<Sheet>();
  const [view, setView] = useState<View>("Worksheet");
  const [dirty, setDirty] = useState(false);
  const [result, setResult] = useState<Result>();
  const [issue, setIssue] = useState("");
  const [notice, setNotice] = useState("");
  const [library, setLibrary] = useState<Library>({ owner: "", entries: [] });
  const [saveKey, setSaveKey] = useState(0);
  const { run, pending, error } = useAction();
  const actions = [Calculator, Layers, Sparkles, History];
  async function refresh() {
    try {
      setLibrary(await learn<Library>(privateApi));
    } catch (e) {
      if (!(e instanceof LearningError && e.status === 401)) throw e;
      setLibrary({ owner: "", entries: [] });
    }
  }
  useEffect(() => {
    void run(async () => {
      const list = await publicRequest<Style[]>("");
      setCatalog(list);
      const requested = new URLSearchParams(location.search).get("template");
      const match = list.find((item) => item.id === requested);
      setSheet((match ?? list[0]).defaults);
      if (requested && !match) setNotice("That template is unavailable. Showing the first style.");
      await refresh();
    });
  }, []);
  useEffect(() => {
    if (!sheet) return;
    let active = true;
    const timer = setTimeout(() => {
      publicRequest<Result>("/price", sheet)
        .then((value) => {
          if (active) setResult(value);
        })
        .catch((e) => {
          if (active) setIssue(errorMessage(e));
        });
    }, 260);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [sheet]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function navigate(next: View) {
    setView(next);
    setNotice("");
    window.scrollTo(0, 0);
  }
  function replace(next: Sheet, changed = true) {
    if (dirty && !confirm("Replace the unsaved worksheet with this draft?")) return;
    setDirty(changed);
    setSheet({ ...next });
    setResult(undefined);
    setIssue("");
    setSaveKey((n) => n + 1);
    navigate("Worksheet");
  }
  function update(key: string, value: string) {
    setSheet((old) => old && { ...old, [key]: value });
    setDirty(true);
    setIssue("");
    setResult(undefined);
    setNotice("");
  }
  function save(note: string) {
    if (!library.owner) {
      navigate("Account");
      return;
    }
    if (!sheet || !result) return;
    const version = Math.max(
      0,
      ...library.entries.filter((e) => e.sheet.reference === sheet.reference.trim()).map((e) => e.number),
    );
    void run(async () => {
      const created = await learn<{ number: number }>(privateApi + "/save", {
        sheet,
        owner: library.owner,
        version,
        note,
      });
      setDirty(false);
      setNotice("Saved " + sheet.reference + " · R" + created.number + ". Open Revisions to compare or share.");
      setSaveKey((n) => n + 1);
      await refresh();
    });
  }
  async function download() {
    const response = await fetch(api + "/export", {
      method: "POST",
      credentials: "omit",
      headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
      body: JSON.stringify(sheet),
    });
    if (!response.ok) throw Error("Export unavailable. Check inputs and try again.");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await response.blob());
    a.download = "MerchPilot-Studio-" + sheet!.template + ".xlsx";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
  const style = catalog.find((s) => s.id === sheet?.template);
  function field(key: string, unit = "", label = names[key]) {
    return (
      <label className="lab-field" key={key}>
        {label}
        <span className="lab-number">
          <input
            type={key === "reference" ? "text" : "number"}
            step="any"
            aria-label={label}
            value={sheet![key]}
            maxLength={40}
            disabled={pending}
            onChange={(e) => update(key, e.target.value)}
          />
          {unit && <small>{unit}</small>}
        </span>
      </label>
    );
  }

  return (
    <>
      <Header>
        <a href="/lab/market/" className="to-calc">Market Intelligence</a>
        <a href="/lab/library/" className="to-calc">
          <BookOpen /> Knowledge Library
        </a>
        <a href="/lab/calculators/" className="to-calc">
          <Calculator />
          Calculator Hub
        </a>
        <button className="account" onClick={() => navigate("Account")}>
          <UserRound />
          {library.owner || "Lab sign-in"}
        </button>
      </Header>
      <main className="studio-wrap desk">
        <div className="block-title title-row">
          <div>
            <div className="kicker">MerchPilot Lab · Training workspace</div>
            <h1>Advanced Costing Studio</h1>
          </div>
          <div className="actions">
            <button disabled={!sheet || pending} onClick={() => navigate("Excel import")}>
              <Upload />
              Import Excel
            </button>
            {view === "Worksheet" && (
              <button className="lab-primary" disabled={!result || pending} onClick={() => void run(download)}>
                <Download />
                Export Excel
              </button>
            )}
          </div>
        </div>
        <nav className="studio-nav" aria-label="Studio sections">
          {views.map((name, i) => {
            const Icon = actions[i];
            return (
              <button key={name} aria-pressed={view === name} disabled={pending} onClick={() => navigate(name)}>
                <Icon />
                {name}
                {name === "Templates" && <span>{catalog.length}</span>}
              </button>
            );
          })}
        </nav>
        {error && (
          <p role="alert" className="lab-error">
            {error}
          </p>
        )}
        {notice && (
          <p role="status" className="notice">
            {notice}{" "}
            <button className="plain" onClick={() => navigate("Revisions")}>
              Revisions <ArrowRight />
            </button>
          </p>
        )}
        {sheet && style ? (
          <>
            {view === "Worksheet" && (
              <div className="work-grid">
                <a href="#breakdown" className="mobile-price">
                  FOB / pc · {result ? "$" + result.sources[sheet.source].FOB : "—"} <span>View costs ↓</span>
                </a>
                <div className="worksheet">
                  <section className="style-head paper">
                    <div className="style-icon">
                      <Shirt size={33} />
                    </div>
                    <div>
                      <div className="kicker">
                        {style.group} · {style.id}
                      </div>
                      <h2>{style.title}</h2>
                      <p>
                        {style.fabric} · {style.finish}
                      </p>
                    </div>
                    <button disabled={pending} onClick={() => navigate("Templates")}>
                      Change style <ChevronRight />
                    </button>
                  </section>
                  <section className="paper">
                    <h3>Order & consumption</h3>
                    <div className="fields">
                      {field("reference")}
                      {field("quantity", "pcs")}
                      {style.basis === "yarn" ? field("net", "g/pc", "Net yarn") : field("net", "m²/pc")}
                      {style.basis === "knit" && field("spec", "g/m²")}
                      {style.basis === "woven" && (
                        <>
                          {field("spec", "cm", "Usable width")}
                          {field("marker", "%")}
                        </>
                      )}
                      {field("waste", "%")}
                    </div>
                    <p className="method">
                      {style.basis === "knit"
                        ? "Net kg = cut panel area × GSM ÷ 1,000. Include all pieces and seam allowances."
                        : style.basis === "woven"
                          ? "Net metres = panel area ÷ usable width in metres ÷ marker efficiency."
                          : "Net kg = yarn grams ÷ 1,000."}{" "}
                      Add waste once on net usage.
                    </p>
                  </section>
                  <section className="paper supplier">
                    <div className="block-title">
                      <h3>Compare suppliers</h3>
                      <span>USD per {unitOf(style)}</span>
                    </div>
                    <div className="pair">
                      {(["A", "B"] as const).map((id) => {
                        const active = sheet.source === id,
                          q = result?.sources[id];
                        return (
                          <div key={id} className={active ? "offer selected" : "offer"}>
                            <button
                              disabled={pending}
                              className="plain"
                              aria-pressed={active}
                              onClick={() => update("source", id)}
                            >
                              {active && <Check />}Supplier {id}
                            </button>
                            <div className="fields">
                              {field("rate_" + id.toLowerCase(), "$")}
                              {field("moq_" + id.toLowerCase(), unitOf(style))}
                            </div>
                            <p>
                              FOB <strong>{q ? "$" + q.FOB : "—"}</strong> / pc
                            </p>
                          </div>
                        );
                      })}
                    </div>
                    <p className="note">
                      Select a supplier to use its price. The full minimum purchase is charged to this order.
                    </p>
                    {result && (
                      <p className="method">
                        {result.sources.A.total_cost === result.sources.B.total_cost ? (
                          "Both suppliers have the same order cost."
                        ) : (
                          <>
                            Supplier{" "}
                            {Number(result.sources.A.total_cost) < Number(result.sources.B.total_cost) ? "A" : "B"}{" "}
                            saves
                            {" $" +
                              amount(
                                Math.abs(
                                  Number(result.sources.A.total_cost) - Number(result.sources.B.total_cost),
                                ),
                                2,
                              )}{" "}
                            on this order after minimum purchases.
                          </>
                        )}
                      </p>
                    )}
                  </section>
                  <section className="paper">
                    <h3>Materials & making</h3>
                    <p>
                      {style.trim} · {style.finish}
                    </p>
                    <div className="fields">
                      {field("trims", "$/pc")}
                      {field("pack", "$/pc")}
                      {field("finish", "$/pc")}
                      {field("smv", "min")}
                      {field("cpm", "$")}
                      {field("efficiency", "%")}
                    </div>
                  </section>
                  <section className="paper">
                    <h3>Order costs & pricing</h3>
                    <div className="fields">
                      {field("setup", "$")}
                      {field("overhead", "$/pc")}
                      {field("freight", "$/pc")}
                      {field("commission", "%")}
                      {field("margin", "%")}
                    </div>
                  </section>
                  <small>
                    Training inputs only. Replace example rates with your own estimates. No live ERP orders are
                    modified.
                  </small>
                </div>
                <div className="side" id="breakdown">
                  {issue && (
                    <p role="alert" className="lab-error">
                      {issue}
                    </p>
                  )}
                  <Summary
                    key={saveKey}
                    sheet={sheet}
                    result={result}
                    save={save}
                    owner={library.owner}
                    pending={pending}
                  />
                </div>
              </div>
            )}
            {view === "Templates" && <Templates catalog={catalog} choose={replace} />}
            {(view === "AI costing" || view === "Excel import") && (
              <Intake key={view} ai={view === "AI costing"} catalog={catalog} choose={replace} />
            )}
            {view === "Revisions" && !!library.owner && (
              <HistoryView library={library} open={(e) => replace(e.sheet, false)} refresh={refresh} />
            )}
            {(view === "Account" || view === "Revisions") && !library.owner && (
              <Auth
                ready={() =>
                  void run(async () => {
                    await refresh();
                    if (view === "Account") navigate("Worksheet");
                  })
                }
              />
            )}
            {view === "Account" && !!library.owner && (
              <section className="paper">
                <h2>{library.owner}</h2>
                <p>{library.entries.length} of 100 revision slots used.</p>
                <div className="lab-actions">
                  <a className="lab-primary" href="/lab/?learn">
                    Learner workspace
                  </a>
                  <button
                    disabled={pending}
                    onClick={() => {
                      if (!dirty || confirm("Sign out and discard unsaved changes?"))
                        void run(async () => {
                          await learn("/logout", {});
                          setLibrary({ owner: "", entries: [] });
                          setDirty(false);
                          setSheet({ ...catalog[0].defaults });
                          setResult(undefined);
                          setIssue("");
                          navigate("Worksheet");
                        });
                    }}
                  >
                    Sign out
                  </button>
                </div>
              </section>
            )}
          </>
        ) : (
          !error && <p role="status">Opening Studio…</p>
        )}
      </main>
    </>
  );
}

const quote = new URLSearchParams(location.hash.slice(1)).get("quote");
createRoot(document.getElementById("studio")!).render(quote !== null ? <BuyerPage token={quote} /> : <Studio />);

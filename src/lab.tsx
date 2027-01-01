import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { PilotAdmin, PilotPanel, usePilot } from "./lab-pilot";
import { learn, LearnerGate, LearnerHome, MentorAdmin, MentorQueue } from "./lab-learning";
import { InstituteAdmin, InstituteLab } from "./lab-institute";
import { ExpandedLab } from "./lab-tracks";
import { BuyerJourney } from "./lab-journey";
import "./lab.css";

const endpoint = "/api/lab/";
const storage = "merchpilot-lab/tshirt";
const hints = [
  "Net consumption হলো wastage যোগ করার আগের পরিমাণ। আগে সব fabric-এর unit kg/pc-এ আনো।",
  "kg/dozen হলে ১২ দিয়ে ভাগ করো, g/pc হলে ১,০০০ দিয়ে। Gross × rate দিয়ে BOM-এর প্রতিটি cost বের করে CM ও অন্য charges যোগ করো।",
  "FOB-এর জন্য commission ও margin-কে দশমিকে আনো। দুটোই ১ থেকে বাদ দিয়ে যে সংখ্যা পাবে, মোট unit cost-কে তা দিয়ে ভাগ করো।",
];

type Fabric = { net: string; unit: string; waste: string; rate: string };
type Trim = { net: string; rate: string };
type Sheet = {
  quantity: string; body: Fabric; rib: Fabric; label: Trim; packaging: Trim;
  extras: Record<string, Trim>; cm: string; printing: string; overhead: string; seller_cost: string; setup: string;
  commission: string; margin: string; offer: string;
};
type Activity = {
  slug: string; kind: "case" | "drill" | "capstone"; title: string;
  style: string; po: string; secondary: string; packaging: string; trims: Record<string, string>; prompt: string;
  fields: { key: string; label: string; unit: string; places: number }[];
};
type Negotiation = { decision: string; basis: string; price: string; note: string };
type Draft = { revision: string; variant: number; sheet: Sheet; answers: Record<string, string>; negotiation?: Negotiation };
type Result = {
  correct: number;
  feedback: { key: string; label: string; answer: string; expected: string; correct: boolean; hint: string }[];
  materials: { name: string; unit: string; gross: string; required: string; unit_cost: string }[];
  quote: { unit_cost: string; minimum: string; FOB: string; unit_profit: string; offer_margin_pct: string };
  negotiation?: {
    decision: string; response: string; original_cost: string; proposed_cost: string; buyer_offer: string;
    proposed_offer: string | null; proposal_margin: string | null; min_quote: string; score: number;
    rubric: { label: string; earned: number; max: number }[];
  };
};

const costs = [
  ["cm", "CM"], ["printing", "Print"], ["overhead", "Overhead"], ["seller_cost", "Seller-side cost"],
  ["setup", "One-time setup"], ["commission", "Commission"], ["margin", "Target margin"], ["offer", "Buyer offer"],
] as const;

function draftKey(slug: string) {
  return slug === "tshirt" ? storage : "merchpilot-lab/" + slug;
}

function savedDraft(slug: string): Draft | null {
  try {
    const saved: Draft = JSON.parse(localStorage.getItem(draftKey(slug)) ?? "null");
    if (saved?.sheet?.body && saved.sheet.rib && saved.sheet.label && saved.sheet.packaging && saved.answers) return saved;
  } catch {
    // Browser storage is optional for guest training.
  }
  return null;
}

function NumberField({ label, value, onChange, min = "0", max, step = "any", unit }: {
  label: string; value: string; onChange: (value: string) => void;
  min?: string; max?: string; step?: string; unit?: string;
}) {
  return <label className="lab-field">
    <span>{label}</span>
    <span className="lab-number">
      <input type="number" inputMode={step === "1" ? "numeric" : "decimal"} min={min}
        max={max} step={step} required value={value} aria-label={unit ? label + " (" + unit + ")" : undefined}
        onChange={event => onChange(event.target.value)} />
      {unit && <small aria-hidden="true">{unit}</small>}
    </span>
  </label>;
}

function drillFacts(info: Activity, sheet: Sheet): [string, string][] {
  const body: [string, string] = ["Net body fabric", sheet.body.net + " " + sheet.body.unit];
  const quantity: [string, string] = ["Order pieces", sheet.quantity];
  const waste: [string, string] = ["Body waste", sheet.body.waste + "%"];
  switch (info.fields[0].key) {
    case "net_fabric": return [body];
    case "fabric": return [body, waste];
    case "order_fabric": return [body, waste, quantity];
    case "trim_cost": return [["Buttons per piece", sheet.extras.buttons.net], ["USD per button", sheet.extras.buttons.rate]];
    case "setup_cost": return [["Print setup USD", sheet.setup], quantity];
    default: return [];
  }
}

function Lab({ learner = false }: { learner?: boolean }) {
  const [catalog, setCatalog] = useState<Activity[]>([]);
  const [active, setActive] = useState<Activity>();
  const pilot = usePilot(learner ? undefined : active?.slug);
  const [draft, setDraft] = useState<Draft>();
  const [starter, setStarter] = useState<Draft>();
  const [result, setResult] = useState<Result>();
  const [hint, setHint] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [synced, setSynced] = useState(false);
  const feedback = useRef<HTMLElement>(null);

  async function load(info?: Activity, newVariant?: number) {
    if (learner && dirty && !window.confirm("Leave this worksheet without syncing your changes?")) return;
    setError("");
    setBusy(true);
    setResult(undefined);
    setHint(0);
    try {
      if (!info) {
        const response = await fetch(endpoint + "catalog", { credentials: "omit" });
        if (!response.ok) throw Error("Lab load করা যায়নি।");
        const items: Activity[] = await response.json();
        setCatalog(items);
        const requested = new URLSearchParams(location.search).get("case");
        info = items.find(item => item.slug === requested) ?? items[0];
      }
      const persisted = learner ? await learn<{ version: number; draft: Draft | null }>("/practice/" + info.slug) : undefined;
      const saved = newVariant === undefined ? (learner ? persisted?.draft ?? null : savedDraft(info.slug)) : null;
      const variant = newVariant ?? (saved && Number.isInteger(saved.variant) && saved.variant >= 0 && saved.variant <= 19 ? saved.variant : 0);
      const response = await fetch(endpoint + info.slug + "?variant=" + variant, { credentials: "omit" });
      if (!response.ok) throw Error("Practice load করা যায়নি। আবার চেষ্টা করো।");
      const data = await response.json();
      const initial: Draft = {
        revision: data.revision, variant: data.variant, sheet: { ...data.sheet, quantity: String(data.sheet.quantity) },
        answers: Object.fromEntries(info.fields.map(field => [field.key, ""])),
        ...(info.kind === "capstone" ? { negotiation: { decision: "", basis: "", price: "", note: "" } } : {}),
      };
      setActive(info);
      setStarter(initial);
      setVersion(persisted?.version ?? 0);
      setDirty(learner && newVariant !== undefined);
      setSynced(saved?.revision === initial.revision);
      setDraft(saved?.revision === initial.revision ? {
        ...initial, sheet: info.kind === "case" ? { ...initial.sheet, ...saved.sheet, quantity: String(saved.sheet.quantity) } : initial.sheet,
        answers: { ...initial.answers, ...saved.answers },
        negotiation: saved.negotiation ? { ...saved.negotiation, price: saved.negotiation.price ?? "" } : initial.negotiation,
      } : initial);
      const url = new URL(location.href);
      if (info.slug === "tshirt") url.searchParams.delete("case");
      else url.searchParams.set("case", info.slug);
      history.replaceState(null, "", url);
    } catch (err) {
      setError(learner ? (err as Error).message : "Practice load করা যায়নি। আবার চেষ্টা করো।");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (!draft || !active || learner) return;
    try { localStorage.setItem(draftKey(active.slug), JSON.stringify(draft)); } catch { /* A guest can still practice. */ }
  }, [active, draft, learner]);
  useEffect(() => {
    if (result) feedback.current?.focus();
  }, [result]);
  useEffect(() => {
    if (!learner || !dirty) return;
    const warning = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warning);
    return () => window.removeEventListener("beforeunload", warning);
  }, [learner, dirty]);

  function update(change: Partial<Draft>) {
    setDraft(current => current && { ...current, ...change });
    setResult(undefined);
    setError("");
    if (learner) setDirty(true);
  }

  async function request(action: "check" | "export" | "save") {
    if (!draft || !active || busy) return;
    setBusy(true);
    setError("");
    try {
      const negotiation = draft.negotiation;
      const payload = {
        ...draft, sheet: { ...draft.sheet, quantity: Number(draft.sheet.quantity) },
        ...(negotiation ? { negotiation: { ...negotiation,
          price: ["counteroffer", "revise"].includes(negotiation.decision) ? negotiation.price : null } } : {}),
      };
      if (learner && action !== "export") {
        const saved = await learn<{ version: number; result: Result | null }>("/practice/" + active.slug + "/" + action, {
          version, draft: payload,
        });
        setVersion(saved.version);
        setDirty(false);
        setSynced(true);
        if (saved.result) setResult(saved.result);
        return;
      }
      const response = await fetch(endpoint + active.slug + "/" + action, {
        method: "POST", credentials: "omit",
        headers: {
          "Content-Type": "application/json", "X-MerchPilot": "1",
          ...(action === "check" && pilot.token ? { "X-Lab-Pilot": pilot.token } : {}),
        },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const problem = await response.json().catch(() => null);
        if (pilot.token && [401, 410].includes(response.status)) pilot.leave();
        throw Error(typeof problem?.detail === "string" ? problem.detail : "অনুরোধটি সম্পন্ন হয়নি। আবার চেষ্টা করো।");
      }
      if (action === "check") {
        setResult(await response.json());
      } else {
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ??
          "MerchPilot-Lab-Costing.xlsx";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1500);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const sheet = draft?.sheet;
  const facts = active?.kind === "drill" && sheet ? drillFacts(active, sheet) : [];
  const proposal = draft?.negotiation;
  const proposalPrice = proposal && ["counteroffer", "revise"].includes(proposal.decision);
  const updateSheet = (change: Partial<Sheet>) => {
    if (sheet) update({ sheet: { ...sheet, ...change } });
  };
  const format = (value: string) => new Intl.NumberFormat("en", { maximumFractionDigits: 4 }).format(Number(value));

  return <>
    <header className="lab-header">
      <div className="lab-wrap lab-nav">
        <a href="/lab/" className="lab-mark"><img src="/mark.svg" alt="" width="32" height="32" /> MerchPilot Lab</a>
        <nav aria-label="Lab navigation">
          <a href="#cases">Cases &amp; drills</a>
          <a href="#lesson">Lesson</a>
          <a href="#practice">Practice</a>
          <a href="/lab/calculators/">Calculator Hub</a>
          <a href="/lab/studio/">Costing Studio</a>
          <a href="/lab/library/">Knowledge Library</a>
          <a href="/lab/career/">Career Lab</a>
          <a href="/lab/market/">Market Intelligence</a>
          <a href={learner ? "/lab/?track-learning" : "/lab/?tracks"}>Expanded training</a>
          <a href={learner ? "/lab/?learner-journey" : "/lab/?journey"}>Buyer PO Journey</a>
          {!learner && <a href="#pilot">Closed pilot</a>}
          <a href="/lab/?learn">{learner ? "Learner workspace" : "Learner sign-in"}</a>
          <a href="/about/">MerchPilot</a>
        </nav>
      </div>
    </header>
    <main className="lab-wrap">
      <section className="lab-hero" aria-labelledby="lab-title">
        <div>
          <p className="lab-context">Garments Costing</p>
          <h1 id="lab-title">{active?.kind === "case" ? active.title + " costing" : active?.title ?? "T-shirt costing"}<br /><span>হাতে-কলমে শেখো।</span></h1>
          <p>একটি buyer brief থেকে fabric consumption, BOM আর FOB হিসাব করো। নিজের উত্তর মিলিয়ে Excel sheet নিয়ে যাও।</p>
          <a className="lab-primary" href="#practice">Start practice</a>
        </div>
        <aside aria-labelledby="brief-title">
          <h2 id="brief-title">Buyer brief</h2>
          <dl>
            <div><dt>Practice PO</dt><dd>{active?.po ?? "LAB-PO-7801"}</dd></div>
            <div><dt>Style</dt><dd>{active?.style ?? "Basic crew-neck T-shirt"}</dd></div>
            <div><dt>Order</dt><dd>{format(starter?.sheet.quantity ?? "1200")} pcs</dd></div>
            <div><dt>Terms</dt><dd>FOB Chattogram · USD</dd></div>
          </dl>
          <p>এটি একটি কাল্পনিক অর্ডার। {learner ? "Save and sync করলে draft Lab account-এ থাকবে।" : "Draft এই browser-এ থাকে।"}</p>
        </aside>
      </section>

      {!!catalog.length && <section id="cases" className="lab-catalog" aria-labelledby="catalog-title">
        <h2 id="catalog-title">Cases &amp; drills</h2>
        <div className="lab-picker" aria-label="Costing cases">
          {catalog.filter(item => item.kind !== "drill").map(item => (
            <button type="button" key={item.slug} aria-pressed={item.slug === active?.slug}
              disabled={busy} onClick={() => { void load(item); location.hash = "practice"; }}>{item.title}</button>
          ))}
        </div>
        <details open>
          <summary>৯টি short drill</summary>
          <div className="lab-picker" aria-label="Short drills">
            {catalog.filter(item => item.kind === "drill").map(item => (
              <button type="button" key={item.slug} aria-pressed={item.slug === active?.slug}
                disabled={busy} onClick={() => { void load(item); location.hash = "practice"; }}>{item.title}</button>
            ))}
          </div>
        </details>
      </section>}

      <section className="lab-lesson" id="lesson" aria-labelledby="lesson-title">
        <h2 id="lesson-title">হিসাবের তিন ধাপ</h2>
        <div className="lab-steps">
          <article><h3>এককে মিল আনো</h3><p>Fabric rate যদি USD/kg হয়, net consumption-কে kg/pc-এ আনো। তারপর net-এর ওপর waste একবার যোগ করো।</p></article>
          <article><h3>প্রতি পিসের খরচ বের করো</h3><p>Gross consumption × rate দিয়ে প্রতিটি BOM row-এর cost বের করো। তারপর CM, print, overhead ও seller-side cost যোগ করো।</p></article>
          <article><h3>FOB quote হিসাব করো</h3><p>FOB = unit cost ÷ (1 − commission − margin)। Commission ও margin দুটোই এখানে selling price-এর শতাংশ।</p></article>
          <article><h3>Tech pack থেকে BOM</h3><p>Main fabric, rib, trims ও packing আলাদা row-এ বসাও। Polo-তে button আর Hoodie-তে zipper বাদ গেলে unit cost কম দেখাবে।</p></article>
          <article><h3>Setup আর CM আলাদা রাখো</h3><p>CM প্রতি পিসের processing cost। এককালীন setup-কে order quantity দিয়ে ভাগ করো। CM-এর rate-এ overhead আছে কি না দেখে বাড়তি overhead বসাও।</p></article>
          <article><h3>Buyer quote revise করো</h3><p>Buyer দাম বা quantity কমালে margin ও supplier MOQ যাচাই করো। Scope বদলানোর আগে buyer-এর approval লাগবে।</p></article>
        </div>
        <details className="lab-example">
          <summary>Worked example</summary>
          <p>ধরো একটি sample-এর net body fabric 1.80 kg/dozen। প্রতি পিসে 1.80 ÷ 12 = 0.15 kg। এতে 5% waste যোগ করলে gross 0.1575 kg/pc হয়। USD 4/kg দরে body fabric cost হয় USD 0.6300/pc।</p>
          <p>পুরো garment-এর unit cost USD 2.04, commission 3% ও margin 12% হলে target FOB = 2.04 ÷ 0.85 = USD 2.40।</p>
        </details>
      </section>

      <section id="practice" aria-labelledby="practice-title" className="lab-practice">
        <div className="lab-section-heading">
          <div><h2 id="practice-title">{active ? active.title + " practice" : "Practice sheet"}</h2>
            <p>{active?.prompt ?? "Case-এর দেওয়া inputs দিয়ে শুরু করো।"}</p>
            {draft && <p>Practice set {draft.variant + 1} / 20</p>}
            {learner && <p role="status">{dirty ? "Unsynced changes" : synced ? "Practice synced." : "No saved worksheet for this case yet."}</p>}
          </div>
          {starter && active && <div className="lab-actions lab-practice-actions">
            {learner && <button type="button" disabled={busy} onClick={() => void load(active)}>Reload synced draft</button>}
            <button type="button" disabled={busy} onClick={() => { update(starter); setHint(0); }}>Reset practice</button>
            <button type="button" disabled={busy} onClick={() => void load(active, (starter.variant + 1) % 20)}>Retry with new numbers</button>
          </div>}
        </div>
        {error && <p className="lab-error" role="alert">{error}</p>}
        {!sheet && (error ? <button type="button" onClick={() => void load()}>Try loading again</button> : <p role="status">Practice loading…</p>)}
        {sheet && draft && active && <form onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); void request("check"); }}>
          {active.kind === "capstone" && <p className="lab-buyer-note">
            Buyer target <strong>USD {sheet.offer}/pc</strong>। Buyer {Number(sheet.quantity) - 200} পিসে নামাতে চায়।
            Supplier MOQ {Number(sheet.quantity) - 100} পিস। বর্তমান sheet {sheet.quantity} পিস ধরে।
            Revised scope-এ print ও print setup বাদ দিতে হলে buyer approval লাগবে।
          </p>}
          {facts.length > 0 ? <dl className="lab-facts">
            {facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
          </dl> : <>
          <fieldset className="lab-fields" disabled={busy || active.kind !== "case"}>
            <legend>BOM ও order inputs</legend>
            <NumberField label="Order quantity" value={sheet.quantity} min="1" max="10000000" step="1"
              unit="pcs" onChange={quantity => updateSheet({ quantity })} />
            <div className="lab-materials">
              {([["body", "Body fabric"], ["rib", active.secondary]] as const).map(([key, name]) => (
                <div key={key} className="lab-material">
                  <h3>{name}</h3>
                  <NumberField label={name + " net"} value={sheet[key].net} min="0.000001" max="10000"
                    onChange={net => updateSheet({ [key]: { ...sheet[key], net } })} />
                  <label className="lab-field">{name} unit
                    <select value={sheet[key].unit} onChange={event => updateSheet({ [key]: { ...sheet[key], unit: event.target.value } })}>
                      <option>kg/dozen</option><option>kg/pc</option><option>g/pc</option>
                    </select>
                  </label>
                  <NumberField label={name + " waste"} unit="%" value={sheet[key].waste} max="100"
                    onChange={waste => updateSheet({ [key]: { ...sheet[key], waste } })} />
                  <NumberField label={name + " rate"} unit="USD/kg" value={sheet[key].rate} min="0.000001" max="10000"
                    onChange={rate => updateSheet({ [key]: { ...sheet[key], rate } })} />
                </div>
              ))}
              {([["label", "Labels"], ["packaging", active.packaging]] as const).map(([key, name]) => (
                <div key={key} className="lab-material">
                  <h3>{name}</h3>
                  <NumberField label={name + " net"} unit="pcs/pc" value={sheet[key].net} min="0.000001" max="10000"
                    onChange={net => updateSheet({ [key]: { ...sheet[key], net } })} />
                  <NumberField label={name + " rate"} unit="USD/pc" value={sheet[key].rate} min="0.000001" max="10000"
                    onChange={rate => updateSheet({ [key]: { ...sheet[key], rate } })} />
                </div>
              ))}
              {Object.entries(active.trims).map(([key, name]) => (
                <div key={key} className="lab-material">
                  <h3>{name}</h3>
                  <NumberField label={name + " net"} unit="pcs/pc" value={sheet.extras[key].net} min="0.000001" max="10000"
                    onChange={net => updateSheet({ extras: { ...sheet.extras, [key]: { ...sheet.extras[key], net } } })} />
                  <NumberField label={name + " rate"} unit="USD/pc" value={sheet.extras[key].rate} min="0.000001" max="10000"
                    onChange={rate => updateSheet({ extras: { ...sheet.extras, [key]: { ...sheet.extras[key], rate } } })} />
                </div>
              ))}
            </div>
          </fieldset>
          <fieldset className="lab-fields" disabled={busy || active.kind !== "case"}>
            <legend>Processing ও quote inputs</legend>
            <div className="lab-grid">
              {costs.map(([key, label]) => {
                const percent = key === "commission" || key === "margin";
                return <NumberField key={key} label={label} value={sheet[key]} unit={percent ? "%" : key === "setup" ? "USD/order" : "USD/pc"}
                  min={key === "offer" ? "0.000001" : "0"} max={percent ? "100" : key === "offer" ? "10000" : undefined}
                  onChange={value => updateSheet({ [key]: value })} />;
              })}
            </div>
          </fieldset>
          </>}
          {proposal && <fieldset className="lab-fields" disabled={busy}>
            <legend>Negotiation decision</legend>
            <div className="lab-grid">
              <label className="lab-field">Decision
                <select required value={proposal.decision} onChange={event => update({ negotiation: { ...proposal, decision: event.target.value } })}>
                  <option value="">Choose a response</option>
                  <option value="accept">Accept buyer target</option>
                  <option value="counteroffer">Counteroffer</option>
                  <option value="revise">Revise scope</option>
                  <option value="clarify">Ask for clarification</option>
                </select>
              </label>
              <label className="lab-field">Primary reason
                <select required value={proposal.basis} onChange={event => update({ negotiation: { ...proposal, basis: event.target.value } })}>
                  <option value="">Choose a reason</option>
                  <option value="margin">Target margin</option>
                  <option value="spec">Print scope and approval</option>
                  <option value="quantity">Order quantity and supplier MOQ</option>
                </select>
              </label>
              {proposalPrice && <NumberField label="Proposed price" unit="USD/pc" min=".01" max="10000"
                step=".01" value={proposal.price} onChange={price => update({ negotiation: { ...proposal, price } })} />}
            </div>
            <label className="lab-field lab-rationale">Buyer reply draft
              <textarea required maxLength={240} rows={3} value={proposal.note}
                onChange={event => update({ negotiation: { ...proposal, note: event.target.value } })} />
            </label>
          </fieldset>}
          <fieldset className="lab-fields" disabled={busy}>
            <legend>তোমার হিসাব</legend>
            <p>প্রতি পিসের উত্তর ৪ দশমিক পর্যন্ত, আর পুরো অর্ডারের fabric kg ২ দশমিক পর্যন্ত দাও।</p>
            <div className="lab-grid">
              {active.fields.map(({ key, label, unit }) => <NumberField key={key} label={label + " answer"}
                value={draft.answers[key] ?? ""} unit={unit} onChange={value => update({ answers: { ...draft.answers, [key]: value } })} />)}
            </div>
            <div className="lab-actions">
              <button className="lab-primary" type="submit">{busy ? "Checking…" : "Check my sheet"}</button>
              {learner && <button type="button" onClick={() => void request("save")}>Save and sync</button>}
              {hint < hints.length && <button type="button" onClick={() => setHint(value => value + 1)}>Show hint {hint + 1}</button>}
            </div>
            <div aria-live="polite">
              {hint > 0 && <ol className="lab-hints">{hints.slice(0, hint).map(step => <li key={step}>{step}</li>)}</ol>}
            </div>
          </fieldset>
        </form>}
        {result && <section ref={feedback} tabIndex={-1} className="lab-results" aria-labelledby="feedback-title">
          <div className="lab-section-heading">
            <div><h2 id="feedback-title">Feedback</h2><p role="status">{result.correct} / {result.feedback.length} হিসাব মিলেছে।</p></div>
            <button className="lab-primary" type="button" disabled={busy} onClick={() => void request("export")}>Export Excel</button>
          </div>
          <ul className="lab-feedback">{result.feedback.map(row => <li key={row.key}>
            <strong>{row.label}</strong>
            <span className={row.correct ? "lab-correct" : "lab-review"}>{row.correct ? "Correct" : "Review"}</span>
            <p>তোমার উত্তর {row.answer} · সঠিক হিসাব {row.expected}</p>
            {!row.correct && <p>{row.hint}</p>}
          </li>)}</ul>
          {active?.kind !== "drill" && <>
          <h3>Calculated BOM</h3>
          <div className="lab-scroll"><table>
            <thead><tr><th>Material</th><th>Gross per pc</th><th>Order requirement</th><th>USD/pc</th></tr></thead>
            <tbody>{result.materials.map(row => <tr key={row.name}>
              <th scope="row">{row.name}</th><td>{format(row.gross)} {row.unit}</td>
              <td>{format(row.required)} {row.unit}</td><td>{row.unit_cost}</td>
            </tr>)}</tbody>
          </table></div>
          <div className="lab-totals">
            <p><strong>{result.quote.unit_cost}</strong><span>Unit cost · USD</span></p>
            <p><strong>{result.quote.minimum}</strong><span>Break-even · USD</span></p>
            <p><strong>{result.quote.FOB}</strong><span>Target FOB · USD</span></p>
            <p><strong>{result.quote.offer_margin_pct}%</strong><span>Margin at buyer offer</span></p>
          </div>
          {Number(result.quote.offer_margin_pct) < Number(sheet?.margin) &&
            <p>Buyer offer-এ target margin পাওয়া যাচ্ছে না। Cost assumptions যাচাই করে quote revise করো।</p>}
          </>}
          {result.negotiation && <div className="lab-negotiation">
            <h3>Negotiation feedback</h3>
            <p><strong>{result.negotiation.decision}</strong> · {result.negotiation.score}/100</p>
            <p>{result.negotiation.response}</p>
            <div className="lab-scroll"><table>
              <thead><tr><th>Measure</th><th>Buyer scenario</th><th>Your proposal</th></tr></thead>
              <tbody>
                <tr><th scope="row">Unit cost · USD</th><td>{result.negotiation.original_cost}</td><td>{result.negotiation.proposed_cost}</td></tr>
                <tr><th scope="row">Offer · USD/pc</th><td>{result.negotiation.buyer_offer}</td><td>{result.negotiation.proposed_offer ?? "Pending clarification"}</td></tr>
                <tr><th scope="row">Margin %</th><td>{result.quote.offer_margin_pct}%</td><td>{result.negotiation.proposal_margin === null ? "Pending" : result.negotiation.proposal_margin + "%"}</td></tr>
              </tbody>
            </table></div>
            <p>এই scope-এ target margin রাখতে কমপক্ষে USD {result.negotiation.min_quote}/pc দরকার।</p>
            <details><summary>Practice rubric</summary><ul>
              {result.negotiation.rubric.map(row => <li key={row.label}>{row.label} · {row.earned}/{row.max}</li>)}
            </ul></details>
          </div>}
        </section>}
      </section>
      {!learner && <PilotPanel pilot={pilot} />}
    </main>
  </>;
}

const view = new URLSearchParams(location.search);
function App() {
  if (view.has("pilot-admin")) return <PilotAdmin />;
  if (view.has("mentor-admin")) return <MentorAdmin />;
  if (view.has("mentor")) return <LearnerGate>{user => <MentorQueue user={user} />}</LearnerGate>;
  if (view.has("institute-admin")) return <InstituteAdmin />;
  if (view.has("institutes")) return <LearnerGate>{() => <InstituteLab />}</LearnerGate>;
  if (view.has("learner-journey")) return <LearnerGate>{() => <BuyerJourney learner />}</LearnerGate>;
  if (view.has("journey")) return <BuyerJourney />;
  if (view.has("track-learning")) return <LearnerGate>{() => <ExpandedLab learner />}</LearnerGate>;
  if (view.has("tracks")) return <ExpandedLab />;
  if (view.has("learner-practice")) return <LearnerGate>{() => <Lab learner />}</LearnerGate>;
  if (view.has("learn")) return <LearnerGate>{user => <LearnerHome user={user} />}</LearnerGate>;
  return <Lab />;
}

createRoot(document.getElementById("lab")!).render(<App />);

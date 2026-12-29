import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import "./lab.css";

const endpoint = "/api/lab/tshirt";
const storage = "merchpilot-lab/tshirt";
const blank = { fabric: "", order_fabric: "", unit_cost: "", fob: "" };
const hints = [
  "Net consumption হলো wastage যোগ করার আগের পরিমাণ। আগে সব fabric-এর unit kg/pc-এ আনো।",
  "kg/dozen হলে ১২ দিয়ে ভাগ করো, g/pc হলে ১,০০০ দিয়ে। Gross × rate দিয়ে BOM-এর প্রতিটি cost বের করে CM ও অন্য charges যোগ করো।",
  "FOB-এর জন্য commission ও margin-কে দশমিকে আনো। দুটোই ১ থেকে বাদ দিয়ে যে সংখ্যা পাবে, মোট unit cost-কে তা দিয়ে ভাগ করো।",
];

type Fabric = { net: string; unit: string; waste: string; rate: string };
type Trim = { net: string; rate: string };
type Sheet = {
  quantity: string; body: Fabric; rib: Fabric; label: Trim; packaging: Trim;
  cm: string; printing: string; overhead: string; seller_cost: string;
  commission: string; margin: string; offer: string;
};
type Draft = { revision: string; sheet: Sheet; answers: typeof blank };
type Result = {
  correct: number;
  feedback: { key: string; label: string; answer: string; expected: string; correct: boolean; hint: string }[];
  materials: { name: string; unit: string; gross: string; required: string; unit_cost: string }[];
  quote: { unit_cost: string; minimum: string; FOB: string; unit_profit: string; offer_margin_pct: string };
};

const costs = [
  ["cm", "CM"], ["printing", "Print"], ["overhead", "Overhead"], ["seller_cost", "Seller-side cost"],
  ["commission", "Commission"], ["margin", "Target margin"], ["offer", "Buyer offer"],
] as const;
const answers = [
  ["fabric", "Body fabric", "kg/pc"], ["order_fabric", "Order body fabric", "kg"],
  ["unit_cost", "Total unit cost", "USD/pc"], ["fob", "Target FOB", "USD/pc"],
] as const;

function savedDraft(starter: Draft): Draft {
  try {
    const saved: Draft = JSON.parse(localStorage.getItem(storage) ?? "null");
    if (saved?.revision === starter.revision && saved.sheet?.body && saved.sheet.rib &&
        saved.sheet.label && saved.sheet.packaging && saved.answers) return saved;
  } catch {
    // Browser storage is optional for guest training.
  }
  return starter;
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

function Lab() {
  const [draft, setDraft] = useState<Draft>();
  const [starter, setStarter] = useState<Draft>();
  const [result, setResult] = useState<Result>();
  const [hint, setHint] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const feedback = useRef<HTMLElement>(null);

  async function load() {
    setError("");
    try {
      const response = await fetch(endpoint, { credentials: "omit" });
      if (!response.ok) throw Error("Practice load করা যায়নি। আবার চেষ্টা করো।");
      const data = await response.json();
      const initial: Draft = { revision: data.revision, sheet: { ...data.sheet, quantity: String(data.sheet.quantity) }, answers: blank };
      setStarter(initial);
      setDraft(savedDraft(initial));
    } catch {
      setError("Practice load করা যায়নি। আবার চেষ্টা করো।");
    }
  }

  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (!draft) return;
    try { localStorage.setItem(storage, JSON.stringify(draft)); } catch { /* A guest can still practice. */ }
  }, [draft]);
  useEffect(() => {
    if (result) feedback.current?.focus();
  }, [result]);

  function update(change: Partial<Draft>) {
    setDraft(current => current && { ...current, ...change });
    setResult(undefined);
    setError("");
  }

  async function request(action: "check" | "export") {
    if (!draft || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(endpoint + "/" + action, {
        method: "POST", credentials: "omit",
        headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
        body: JSON.stringify({ ...draft, sheet: { ...draft.sheet, quantity: Number(draft.sheet.quantity) } }),
      });
      if (!response.ok) {
        const problem = await response.json().catch(() => null);
        throw Error(typeof problem?.detail === "string" ? problem.detail : "অনুরোধটি সম্পন্ন হয়নি। আবার চেষ্টা করো।");
      }
      if (action === "check") {
        setResult(await response.json());
      } else {
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "MerchPilot-Lab-Tshirt-Costing.xlsx";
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
  const updateSheet = (change: Partial<Sheet>) => {
    if (sheet) update({ sheet: { ...sheet, ...change } });
  };
  const format = (value: string) => new Intl.NumberFormat("en", { maximumFractionDigits: 4 }).format(Number(value));

  return <>
    <header className="lab-header">
      <div className="lab-wrap lab-nav">
        <a href="/lab/" className="lab-mark"><img src="/mark.svg" alt="" width="32" height="32" /> MerchPilot Lab</a>
        <nav aria-label="Lab navigation">
          <a href="#lesson">Lesson</a>
          <a href="#practice">Practice</a>
          <a href="/about/">MerchPilot</a>
        </nav>
      </div>
    </header>
    <main className="lab-wrap">
      <section className="lab-hero" aria-labelledby="lab-title">
        <div>
          <p className="lab-context">Garments Costing</p>
          <h1 id="lab-title">T-shirt costing<br /><span>হাতে-কলমে শেখো।</span></h1>
          <p>একটি buyer brief থেকে fabric consumption, BOM আর FOB হিসাব করো। নিজের উত্তর মিলিয়ে Excel sheet নিয়ে যাও।</p>
          <a className="lab-primary" href="#practice">Start practice</a>
        </div>
        <aside aria-labelledby="brief-title">
          <h2 id="brief-title">Buyer brief</h2>
          <dl>
            <div><dt>Practice PO</dt><dd>LAB-PO-7801</dd></div>
            <div><dt>Style</dt><dd>Basic crew-neck T-shirt</dd></div>
            <div><dt>Order</dt><dd>1,200 pcs</dd></div>
            <div><dt>Terms</dt><dd>FOB Chattogram · USD</dd></div>
          </dl>
          <p>এটি একটি কাল্পনিক অর্ডার। Draft এই browser-এ থাকে।</p>
        </aside>
      </section>

      <section className="lab-lesson" id="lesson" aria-labelledby="lesson-title">
        <h2 id="lesson-title">হিসাবের তিন ধাপ</h2>
        <div className="lab-steps">
          <article><h3>এককে মিল আনো</h3><p>Fabric rate যদি USD/kg হয়, net consumption-কে kg/pc-এ আনো। তারপর net-এর ওপর waste একবার যোগ করো।</p></article>
          <article><h3>প্রতি পিসের খরচ বের করো</h3><p>Gross consumption × rate দিয়ে প্রতিটি BOM row-এর cost বের করো। তারপর CM, print, overhead ও seller-side cost যোগ করো।</p></article>
          <article><h3>FOB quote হিসাব করো</h3><p>FOB = unit cost ÷ (1 − commission − margin)। Commission ও margin দুটোই এখানে selling price-এর শতাংশ।</p></article>
        </div>
        <details className="lab-example">
          <summary>Worked example</summary>
          <p>ধরো একটি sample-এর net body fabric 1.80 kg/dozen। প্রতি পিসে 1.80 ÷ 12 = 0.15 kg। এতে 5% waste যোগ করলে gross 0.1575 kg/pc হয়। USD 4/kg দরে body fabric cost হয় USD 0.6300/pc।</p>
          <p>পুরো garment-এর unit cost USD 2.04, commission 3% ও margin 12% হলে target FOB = 2.04 ÷ 0.85 = USD 2.40।</p>
        </details>
      </section>

      <section id="practice" aria-labelledby="practice-title" className="lab-practice">
        <div className="lab-section-heading">
          <div><h2 id="practice-title">Practice sheet</h2><p>Case-এর দেওয়া inputs দিয়ে শুরু করো। পরে rate, wastage বা order quantity বদলে আবার হিসাব করো।</p></div>
          {starter && <button type="button" disabled={busy} onClick={() => { update(starter); setHint(0); }}>Reset practice</button>}
        </div>
        {error && <p className="lab-error" role="alert">{error}</p>}
        {!sheet && (error ? <button type="button" onClick={() => void load()}>Try loading again</button> : <p role="status">Practice loading…</p>)}
        {sheet && draft && <form onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); void request("check"); }}>
          <fieldset className="lab-fields" disabled={busy}>
            <legend>BOM ও order inputs</legend>
            <NumberField label="Order quantity" value={sheet.quantity} min="1" max="10000000" step="1"
              unit="pcs" onChange={quantity => updateSheet({ quantity })} />
            <div className="lab-materials">
              {([["body", "Body fabric"], ["rib", "Collar rib"]] as const).map(([key, name]) => (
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
              {([["label", "Labels"], ["packaging", "Polybag"]] as const).map(([key, name]) => (
                <div key={key} className="lab-material">
                  <h3>{name}</h3>
                  <NumberField label={name + " net"} unit="pcs/pc" value={sheet[key].net} min="0.000001" max="10000"
                    onChange={net => updateSheet({ [key]: { ...sheet[key], net } })} />
                  <NumberField label={name + " rate"} unit="USD/pc" value={sheet[key].rate} min="0.000001" max="10000"
                    onChange={rate => updateSheet({ [key]: { ...sheet[key], rate } })} />
                </div>
              ))}
            </div>
          </fieldset>
          <fieldset className="lab-fields" disabled={busy}>
            <legend>Processing ও quote inputs</legend>
            <div className="lab-grid">
              {costs.map(([key, label]) => {
                const percent = key === "commission" || key === "margin";
                return <NumberField key={key} label={label} value={sheet[key]} unit={percent ? "%" : "USD/pc"}
                  min={key === "offer" ? "0.000001" : "0"} max={percent ? "100" : key === "offer" ? "10000" : undefined}
                  onChange={value => updateSheet({ [key]: value })} />;
              })}
            </div>
          </fieldset>
          <fieldset className="lab-fields" disabled={busy}>
            <legend>তোমার হিসাব</legend>
            <p>প্রতি পিসের উত্তর ৪ দশমিক পর্যন্ত, আর পুরো অর্ডারের fabric kg ২ দশমিক পর্যন্ত দাও।</p>
            <div className="lab-grid">
              {answers.map(([key, label, unit]) => <NumberField key={key} label={label + " answer"}
                value={draft.answers[key]} unit={unit} onChange={value => update({ answers: { ...draft.answers, [key]: value } })} />)}
            </div>
            <div className="lab-actions">
              <button className="lab-primary" type="submit">{busy ? "Checking…" : "Check my sheet"}</button>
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
        </section>}
      </section>
    </main>
  </>;
}

createRoot(document.getElementById("lab")!).render(<Lab />);

import { useEffect, useRef, useState, type FormEvent } from "react";
import { formData, Heading, learn, useAction } from "./lab-learning";

const publicApi = "/api/lab/journey";
const learnerApi = "/api/lab/learning/journey";
const key = "merchpilot-lab/buyer-po-journey";
type Answers = Record<string, string>;
type Evidence = { ref: string; date: string; sender: string; subject: string; body: string };
type Stage = {
  title: string; date: string; prompt: string; evidence: Evidence[]; facts: { label: string; value: string }[];
  fields: { key: string; label: string; options?: string[]; precision?: string; unit?: string }[];
};
type Journey = {
  po: string; revision: string; version: number; steps: Answers[]; stages: string[]; current: Stage | null;
  evidence: Evidence[];
  decisions: { Date: string; Step: string; Evidence: string; Decision: string; "Follow-up": string }[];
  report: { Item: string; Status: string; "Evidence / action": string }[];
  feedback: { label: string; correct: boolean; hint: string }[];
};
type ExportKind = "excel" | "decisions" | "daily";

function guestHistory() {
  try { return JSON.parse(localStorage.getItem(key) ?? "{}") ?? {}; }
  catch { return {}; }
}

function saveGuest(history: { revision?: string; steps: Answers[] }) {
  try { localStorage.setItem(key, JSON.stringify({ revision: history.revision, steps: history.steps })); }
  catch { /* Guest training works even when browser storage is unavailable. */ }
}

function EvidenceList({ documents }: { documents: Evidence[] }) {
  return <ul className="lab-evidence">
    {documents.map(doc => <li key={doc.ref}>
      <h3>{doc.subject}</h3>
      <p className="lab-evidence-byline">{doc.ref} · {doc.sender} · {doc.date}</p>
      <p>{doc.body}</p>
    </li>)}
  </ul>;
}

export function BuyerJourney({ learner = false }: { learner?: boolean }) {
  const { run, pending, error } = useAction();
  const [journey, setJourney] = useState<Journey>();
  const heading = useRef<HTMLHeadingElement>(null);
  const focusOnAdvance = useRef(false);
  const root = learner ? learnerApi : publicApi;
  const credentials = learner ? "same-origin" : "omit";
  const current = journey?.current;
  const count = journey?.steps.length ?? 0;
  const load = async () => setJourney(await learn<Journey>(
    root + (learner ? "" : "/resume"), learner ? undefined : guestHistory(), credentials,
  ));
  useEffect(() => { void run(load); }, []);
  useEffect(() => {
    if (focusOnAdvance.current) {
      heading.current?.focus();
      focusOnAdvance.current = false;
    }
  }, [count]);

  function submit(event: FormEvent<HTMLFormElement>) {
    const data = formData(event);
    if (!journey || !current) return;
    const answers = Object.fromEntries(current.fields.map(field => [field.key, String(data.get(field.key))]));
    const body = learner ? { version: journey.version, answers } :
      { revision: journey.revision, steps: journey.steps, answers };
    void run(async () => {
      const next = await learn<Journey>(root + "/step", body, credentials);
      if (!learner) saveGuest(next);
      focusOnAdvance.current = next.steps.length > count;
      setJourney(next);
    });
  }

  function reset() {
    if (count > 0 && !window.confirm("Start over and clear this journey's saved decisions?")) return;
    void run(async () => {
      if (learner) {
        if (journey) setJourney(await learn<Journey>(root + "/reset", { version: journey.version }));
      } else {
        saveGuest({ steps: [] });
        await load();
      }
    });
  }

  function download(kind: ExportKind) {
    if (!journey) return;
    const suffix = { excel: "Costing.xlsx", decisions: "Decision-Log.csv", daily: "Daily-Report.pdf" }[kind];
    void run(async () => {
      const response = await fetch(root + "/export/" + kind, {
        method: "POST", credentials,
        headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
        body: JSON.stringify(learner ? {} : { revision: journey.revision, steps: journey.steps }),
      });
      if (!response.ok) {
        const problem = await response.json().catch(() => null);
        throw Error(problem?.detail ?? "Export করা যায়নি। আবার চেষ্টা করো।");
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "MerchPilot-Lab-" + journey.po + "-" + suffix;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  return <main className="lab-wrap lab-practice">
    <Heading title="Buyer PO Journey">
      <a href={learner ? "/lab/?learn" : "/lab/?learner-journey"}>{learner ? "Learner workspace" : "Sign in to save to your account"}</a>
    </Heading>
    <p>একটি কাল্পনিক buyer email থেকে শুরু করে costing, approvals, QA hold, shipment ও closeout পর্যন্ত একই PO নিয়ে কাজ করো।
      {learner ? " Verified steps তোমার Lab account-এ sync হবে।" : " Verified steps এই browser-এ save হবে।"}</p>
    {error && <p role="alert" className="lab-error">{error}</p>}
    {!journey && error && <div className="lab-actions">
      <button type="button" disabled={pending} onClick={() => void run(load)}>Try loading again</button>
      {!learner && <button type="button" disabled={pending} onClick={reset}>Start over</button>}
    </div>}
    {!journey && !error && <p role="status">Opening the training PO…</p>}
    {journey && <>
      <div className="lab-section-heading">
        <div><strong>{journey.po}</strong><p role="status">{count} / {journey.stages.length} steps verified</p></div>
        <div className="lab-actions">
          {learner && <button type="button" disabled={pending} onClick={() => void run(load)}>Reload synced journey</button>}
          {count > 0 && <button type="button" disabled={pending} onClick={reset}>Start over</button>}
        </div>
      </div>
      <ol className="lab-journey-steps" aria-label="PO journey steps">
        {journey.stages.map((title, index) => <li key={title} aria-current={count === index ? "step" : undefined}>
          <strong>{title}</strong><small>{count > index ? "Verified" : count === index ? "Current" : "Upcoming"}</small>
        </li>)}
      </ol>
      {current ? <section className="lab-fields">
        <h2 ref={heading} tabIndex={-1}>{current.title}</h2>
        <p>{current.date} · {current.prompt}</p>
        <EvidenceList documents={current.evidence} />
        {!!current.facts.length && <dl className="lab-facts">{current.facts.map(item => <div key={item.label}>
          <dt>{item.label}</dt><dd>{item.value}</dd>
        </div>)}</dl>}
        <form key={count} onSubmit={submit}>
          <fieldset disabled={pending} className="lab-track-answers">
            <legend>Your PO decisions</legend>
            {current.fields.map(field => <label key={field.key} className="lab-field">
              {field.label}
              {field.options ? <select aria-label={field.label} name={field.key} required defaultValue="">
                <option value="">Choose an action</option>{field.options.map(item => <option key={item}>{item}</option>)}
              </select> : <div className="lab-number">
                <input type="number" aria-label={field.label} name={field.key} required min="0" step={field.precision}
                  inputMode={field.precision === "1" ? "numeric" : "decimal"} />
                <small>{field.unit}</small>
              </div>}
            </label>)}
            <div className="lab-actions">
              <button className="lab-primary" type="submit">Verify and continue</button>
            </div>
          </fieldset>
        </form>
        {journey.feedback.some(row => !row.correct) && <div className="lab-error" role="alert">
          <p>এই step এখনো verify হয়নি। নিচের সিদ্ধান্তগুলো evidence দেখে ঠিক করো।</p>
          <ul>{journey.feedback.filter(row => !row.correct).map(row => <li key={row.label}><strong>{row.label}</strong> · {row.hint}</li>)}</ul>
        </div>}
      </section> : <section className="lab-fields">
        <h2 ref={heading} tabIndex={-1}>PO closed</h2>
        <p>দুই shipment ও invoice reconcile হয়েছে। ১,২০০ পিস shipped, open balance ও QA hold দুটোই শূন্য।</p>
      </section>}
      {count > 0 && <>
        <section className="lab-fields">
          <h2>Daily report</h2>
          <div className="lab-actions">
            {count >= 2 && <button type="button" disabled={pending} onClick={() => download("excel")}>Export Costing Excel</button>}
            <button type="button" disabled={pending} onClick={() => download("decisions")}>Export Decision Log CSV</button>
            <button type="button" disabled={pending} onClick={() => download("daily")}>Export Daily Report PDF</button>
          </div>
          <dl className="lab-evidence">{journey.report.map(row => <div key={row.Item}>
            <dt><strong>{row.Item}</strong></dt><dd>{row.Status} · {row["Evidence / action"]}</dd>
          </div>)}</dl>
        </section>
        <details className="lab-fields">
          <summary>Decision log</summary>
          <ol className="lab-progress-list">{journey.decisions.map(row => <li key={row.Step}>
            <strong>{row.Step}</strong> · {row.Date} · {row.Evidence}
            <p>{row.Decision}</p><p>{row["Follow-up"]}</p>
          </li>)}</ol>
        </details>
        <details className="lab-fields">
          <summary>Previous buyer emails and evidence</summary>
          <EvidenceList documents={journey.evidence} />
        </details>
      </>}
    </>}
  </main>;
}

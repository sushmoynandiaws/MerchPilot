import { useEffect, useState } from "react";
import { formData, Heading, learn, useAction } from "./lab-learning";

const publicApi = "/api/lab/tracks";
const localKey = (slug: string) => "merchpilot-lab/track/" + slug;
const guest = <T,>(path: string, body?: object) => learn<T>(publicApi + path, body, "omit");
type Track = { slug: string; title: string; kind: "costing" | "simulation"; revision: string };
type Brief = Track & {
  variant: number; notes: string; facts: { label: string; value: string }[];
  fields: { key: string; label: string; unit?: string; precision?: string; options?: string[] }[];
};
type Draft = { revision: string; variant: number; answers: Record<string, string> };
type Grade = { correct: number; total: number; feedback: {
  label: string; answer: string; expected: string; correct: boolean; explanation: string;
}[] };
type Saved = { version: number; draft: Draft | null };

function keepGuest(slug: string, draft: Draft) {
  try { localStorage.setItem(localKey(slug), JSON.stringify(draft)); }
  catch { /* Guest exercises also work without browser storage. */ }
}

export function ExpandedLab({ learner = false }: { learner?: boolean }) {
  const { run, pending, error } = useAction();
  const [catalog, setCatalog] = useState<Track[]>([]);
  const [brief, setBrief] = useState<Brief>();
  const [saved, setSaved] = useState<Saved>({ version: 0, draft: null });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Grade>();
  const [notice, setNotice] = useState("");
  const [dirty, setDirty] = useState(false);

  async function load(item: Track, variant?: number) {
    let versioned = { version: 0, draft: null } as Saved;
    if (learner) versioned = await learn<Saved>("/tracks/" + item.slug);
    else {
      try { versioned.draft = JSON.parse(localStorage.getItem(localKey(item.slug)) ?? "null"); }
      catch { /* Guest exercises also work without browser storage. */ }
    }
    const prior = versioned.draft?.revision === item.revision ? versioned.draft : null;
    const current = await guest<Brief>("/" + item.slug + "?variant=" + (variant ?? prior?.variant ?? 0));
    setBrief(current);
    setSaved(versioned);
    setAnswers(variant === undefined ? prior?.answers ?? {} : {});
    setResult(undefined);
    setNotice("");
    setDirty(learner && variant !== undefined);
    if (!learner && variant !== undefined) keepGuest(item.slug, { revision: item.revision, variant, answers: {} });
    const url = new URL(location.href);
    url.searchParams.set("track", item.slug);
    history.replaceState(null, "", url);
  }

  useEffect(() => { void run(async () => {
    const list = await guest<Track[]>("");
    setCatalog(list);
    const slug = new URLSearchParams(location.search).get("track");
    await load(list.find(item => item.slug === slug) ?? list[0]);
  }); }, []);
  useEffect(() => {
    if (!learner || !dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [learner, dirty]);

  function choose(item: Track, variant?: number) {
    if (dirty && !window.confirm("Leave the unsynced changes in this activity?")) return;
    void run(() => load(item, variant));
  }

  function edit(key: string, value: string) {
    if (!brief) return;
    const updated = { ...answers, [key]: value };
    setAnswers(updated);
    setNotice("");
    setResult(undefined);
    if (learner) setDirty(true);
    else keepGuest(brief.slug, { revision: brief.revision, variant: brief.variant, answers: updated });
  }

  function send(action: "save" | "check" | "export") {
    if (!brief) return;
    const draft = { revision: brief.revision, variant: brief.variant, answers };
    void run(async () => {
      setNotice("");
      if (action === "export") {
        const response = await fetch(publicApi + "/" + brief.slug + "/export", {
          method: "POST", credentials: "omit", headers: { "X-MerchPilot": "1", "Content-Type": "application/json" },
          body: JSON.stringify(draft),
        });
        if (!response.ok) throw Error("Excel export করা যায়নি। আবার চেষ্টা করো।");
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "MerchPilot-Lab-" + brief.title.replaceAll(" ", "-") + "-Costing.xlsx";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else if (learner) {
        const updated = await learn<{ version: number; result: Grade | null }>("/tracks/" + brief.slug + "/" + action, {
          ...draft, version: saved.version,
        });
        setSaved({ version: updated.version, draft });
        setDirty(false);
        setResult(updated.result ?? undefined);
        setNotice("Training progress synced.");
      } else {
        setResult(await guest<Grade>("/" + brief.slug + "/check", draft));
      }
    });
  }

  return <main className="lab-wrap lab-practice">
    <Heading title="Expanded training">
      <a href={learner ? "/lab/?learn" : "/lab/?track-learning" }>{learner ? "Learner workspace" : "Sign in to sync progress"}</a>
      <a href="/lab/?institutes">Institute cohorts</a>
      <a href={learner ? "/lab/?learner-journey" : "/lab/?journey"}>Buyer PO Journey</a>
    </Heading>
    <section className="lab-fields">
      <h2>Costing cases</h2>
      <div className="lab-picker">{catalog.filter(row => row.kind === "costing").map(row =>
        <button key={row.slug} type="button" aria-pressed={brief?.slug === row.slug} disabled={pending}
          onClick={() => choose(row)}>{row.title}</button>)}</div>
      <h2>Order simulations</h2>
      <div className="lab-picker">{catalog.filter(row => row.kind === "simulation").map(row =>
        <button key={row.slug} type="button" aria-pressed={brief?.slug === row.slug} disabled={pending}
          onClick={() => choose(row)}>{row.title}</button>)}</div>
    </section>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {brief && <section className="lab-fields">
      <div className="lab-section-heading">
        <div><h2>{brief.title} {brief.kind === "costing" ? "costing" : "simulation"}</h2><p>{brief.notes}</p></div>
        {brief.kind === "costing" && <p>Practice set {brief.variant + 1} / 10</p>}
      </div>
      <dl className="lab-facts">{brief.facts.map(fact => <div key={fact.label}><dt>{fact.label}</dt><dd>{fact.value}</dd></div>)}</dl>
      {brief.kind === "costing" && <p>হিসাবের মাঝখানে round কোরো না। উত্তর লেখার সময় length ও weight-এর order total ২ দশমিক এবং per-piece amount ৪ দশমিক পর্যন্ত দাও।</p>}
      {dirty && <p role="status">Unsynced changes</p>}
      <form onSubmit={event => { event.preventDefault(); send("check"); }}>
        <fieldset className="lab-track-answers" disabled={pending}>
          <legend>Your answers</legend>
          {brief.fields.map(field => <label key={field.key} className="lab-field">{field.label}
            {field.options ? <select value={answers[field.key] ?? ""} required onChange={event => edit(field.key, event.target.value)}>
              <option value="">Choose an action</option>
              {field.options.map(option => <option key={option}>{option}</option>)}
            </select> : <div className="lab-number">
              <input type="number" required min="0" step={field.precision} inputMode={field.precision === "1" ? "numeric" : "decimal"}
                aria-label={field.label} value={answers[field.key] ?? ""} onChange={event => edit(field.key, event.target.value)} />
              <small>{field.unit}</small>
            </div>}
          </label>)}
          <div className="lab-actions">
            <button type="submit" className="lab-primary">{brief.kind === "costing" ? "Check costing" : "Check decisions"}</button>
            {learner && <button type="button" onClick={() => send("save")}>Save and sync</button>}
            {learner && <button type="button" onClick={() => choose(brief)}>Reload synced activity</button>}
            {brief.kind === "costing" &&
              <button type="button" onClick={() => choose(brief, (brief.variant + 1) % 10)}>Retry with new numbers</button>}
          </div>
        </fieldset>
      </form>
    </section>}
    {result && brief && <section className="lab-fields">
      <div className="lab-section-heading">
        <div><h2>Feedback</h2><p role="status">{result.correct} / {result.total} correct</p></div>
        {brief.kind === "costing" &&
          <button type="button" disabled={pending} onClick={() => send("export")}>Export Excel</button>}
      </div>
      <ul className="lab-feedback">{result.feedback.map(row => <li key={row.label}>
        <strong>{row.label}</strong> · {row.correct ? "Correct" : "Review"}
        <p>Your answer · {row.answer}</p>
        {!row.correct && <p>Expected · {row.expected}</p>}
        <p>{row.explanation}</p>
      </li>)}</ul>
    </section>}
  </main>;
}

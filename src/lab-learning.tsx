import { useEffect, useState, type FormEvent, type ReactNode } from "react";

const path = "/api/lab/learning";
const mentorAdminPath = "/api/admin/lab-mentors";
const assessmentTitle = "Size-weighted sourcing and FOB";
const usernamePattern = "[a-z0-9][a-z0-9._-]{3,31}";

export class LearningError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export async function learn<T>(route: string, body?: object, credentials: RequestCredentials = "same-origin"): Promise<T> {
  const response = await fetch(route.startsWith("/api/") ? route : path + route, {
    credentials,
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
      body: JSON.stringify(body) } : {}),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new LearningError(data?.detail || "অনুরোধটি সম্পন্ন হয়নি। আবার চেষ্টা করো।", response.status);
  return data;
}

type Learner = { handle: string; mentor: boolean };
type Rubric = { skill: string; earned: number; max: number; critical: boolean };
type Grade = { score: number; passed: boolean; rubric: Rubric[] };
type Report = {
  id: number; revision: string; result: Grade | null; submitted: number | null;
  review_requested: number | null; mentor_feedback: { note: string; at: number } | null;
};
type Brief = {
  sizes: { size: string; pieces: number; grams: number }[];
  waste: number; suppliers: { name: string; rate: string; moq: number }[];
  other: string; setup: number; commission: number; margin: number;
};
type Attempt = Report & { version: number; brief: Brief; answers: Record<string, string> };
type Progress = {
  practice: { slug: string; title: string; expanded?: boolean; journey?: boolean; best: {
    correct: number; total: number; revision: string; scenario: number; at: number;
  } | null }[];
  assessments: Report[];
};

const answerFields = [
  ["net", "Weighted net body fabric", "kg/pc · 4 decimals"],
  ["gross", "Gross body fabric", "kg/pc · 4 decimals"],
  ["order_kg", "Order fabric requirement", "kg · 2 decimals"],
  ["supplier", "Selected supplier", "A or B"],
  ["unit_cost", "Unit cost with MOQ and setup", "USD/pc · 4 decimals"],
  ["fob", "Target FOB", "USD/pc · 4 decimals"],
] as const;

export const when = (epoch: number) => new Date(epoch * 1000).toLocaleString("en-GB", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Dhaka",
}) + " Dhaka";

export function formData(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

export function useAction() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    setPending(true);
    setError("");
    try { await action(); }
    catch (err) { setError((err as Error).message); }
    finally { setPending(false); }
  }
  return { run, pending, error };
}

export function Heading({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="lab-section-heading">
    <h1>{title}</h1>
    <nav className="lab-actions" aria-label="Learner navigation">
      <a href="/lab/">Public Lab</a>{children}
    </nav>
  </header>;
}

export function Auth({ ready }: { ready: (user: Learner) => void }) {
  const [registration, setRegistration] = useState(false);
  const { run, pending, error } = useAction();
  return <section className="lab-fields lab-learner-auth">
    <h2>{registration ? "Create a learner account" : "Sign in to Lab"}</h2>
    <p>Lab username দিয়ে sign in করলে অন্য device থেকেও saved practice ও assessment দেখতে পাবে।</p>
    <form key={String(registration)} onSubmit={event => {
      const data = formData(event);
      void run(async () => ready(await learn<Learner>("/account/" + (registration ? "register" : "login"), {
        handle: String(data.get("handle")).toLowerCase(), password: data.get("password"),
      })));
    }}>
      <label className="lab-field">Lab username
        <input name="handle" autoComplete="username" autoCapitalize="none" spellCheck={false}
          pattern={usernamePattern} minLength={4} maxLength={32} required />
      </label>
      {registration && <p><small>৪–৩২টি ছোট হাতের English letter, সংখ্যা, dot, hyphen বা underscore ব্যবহার করো।</small></p>}
      <label className="lab-field">Lab password
        <input name="password" type="password" autoComplete={registration ? "new-password" : "current-password"}
          minLength={12} maxLength={160} required />
      </label>
      {registration && <p><small>অন্তত ১২ অক্ষর। এই Lab account-এর password নিরাপদে রাখো।</small></p>}
      {error && <p className="lab-error" role="alert">{error}</p>}
      <div className="lab-actions">
        <button className="lab-primary" type="submit" disabled={pending}>{registration ? "Create account" : "Sign in"}</button>
        <button type="button" disabled={pending} onClick={() => setRegistration(!registration)}>
          {registration ? "I already have a Lab account" : "Create a Lab account"}
        </button>
      </div>
    </form>
  </section>;
}

export function LearnerGate({ children }: { children: (user: Learner) => ReactNode }) {
  const { run, pending, error } = useAction();
  const [user, setUser] = useState<Learner>();
  const [checked, setChecked] = useState(false);
  useEffect(() => { void run(async () => {
    try { setUser(await learn<Learner>("/session")); }
    catch (err) { if (!(err instanceof LearningError && err.status === 401)) throw err; }
    finally { setChecked(true); }
  }); }, []);
  if (user) return children(user);
  return <main className="lab-wrap lab-practice">
    <Heading title="MerchPilot Lab learner workspace" />
    {error && <p className="lab-error" role="alert">{error}</p>}
    {checked ? <Auth ready={setUser} /> : <p role="status">{pending ? "Checking Lab sign-in…" : "Opening Lab…"}</p>}
  </main>;
}

export function LearnerHome({ user }: { user: Learner }) {
  const { run, pending, error } = useAction();
  const [progress, setProgress] = useState<Progress>();
  const [attempt, setAttempt] = useState<Attempt>();
  const [saved, setSaved] = useState("");
  const refresh = async () => setProgress(await learn<Progress>("/progress"));
  useEffect(() => { void run(refresh); }, []);

  function view(ident?: number) {
    setSaved("");
    void run(async () => setAttempt(await learn<Attempt>(ident ? "/assessment/" + ident : "/assessment", ident ? undefined : {})));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    const data = formData(event);
    if (!attempt) return;
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const action = button?.value === "save" ? "save" : "submit";
    const answers = Object.fromEntries(answerFields.map(([key]) => [key, data.get(key)]).filter(([, value]) => value !== ""));
    void run(async () => {
      const updated = await learn<Attempt>("/assessment/" + attempt.id + "/" + action, { version: attempt.version, answers });
      setAttempt(updated);
      setSaved(action === "save" ? "Assessment draft synced." : "Assessment submitted.");
      await refresh();
    });
  }
  return <main className="lab-wrap lab-practice">
    <Heading title="Learner workspace">
      <a href="/lab/?track-learning">Expanded training</a>
      <a href="/lab/?institutes">Institute cohorts</a>
      <a href="/lab/?learner-journey">Buyer PO Journey</a>
      {user.mentor && <a href="/lab/?mentor">Mentor review queue</a>}
      <button disabled={pending} type="button" onClick={() => void run(async () => {
        await learn("/logout", {});
        location.href = "/lab/?learn";
      })}>Sign out of Lab</button>
    </Heading>
    <p>Signed in as <strong>{user.handle}</strong></p>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {saved && <p role="status">{saved}</p>}
    <section className="lab-fields">
      <h2>Practice progress</h2>
      <p>Worksheet sync করতে Save and sync চাপো। Check করলে draft এবং practice result একসঙ্গে save হয়।</p>
      <a className="lab-primary" href="/lab/?learner-practice#practice">Open synced practice</a>
      <a className="lab-primary" href="/lab/studio/">Costing Studio</a>
      <a className="lab-primary" href="/lab/library/">Knowledge Library</a>
      <a className="lab-primary" href="/lab/career/">Career Lab</a>
      <a className="lab-primary" href="/lab/market/">Market Intelligence</a>
      {!!progress?.practice.length && <ul className="lab-progress-list">{progress.practice.map(row => <li key={row.slug}>
        <a href={row.journey ? "/lab/?learner-journey" : row.expanded ? "/lab/?track-learning&track=" + row.slug :
          "/lab/?learner-practice&case=" + row.slug + "#practice"}>{row.title}</a>
        {row.best ? <> · {row.best.correct}/{row.best.total} {row.journey ? "steps verified" : "correct · Set " + row.best.scenario} · {row.best.revision} · {when(row.best.at)}</> : " · Draft saved"}
      </li>)}</ul>}
    </section>
    <section className="lab-fields">
      <div className="lab-section-heading">
        <div><h2>Scored assessment</h2><p>{assessmentTitle} · Pass mark 80/100 এবং সব critical check ঠিক হতে হবে।</p></div>
        <button type="button" disabled={pending} onClick={() => view()}>
          {progress?.assessments.some(row => !row.result) ? "Resume assessment" : "Start assessment"}
        </button>
      </div>
      {!!progress?.assessments.length && <ul className="lab-progress-list">{progress.assessments.map(row => <li key={row.id}>
        <button type="button" disabled={pending} onClick={() => view(row.id)}>Open assessment {row.id}</button>
        {" · "}{row.result ? (row.result.passed ? "Passed" : "Needs practice") + " · " + row.result.score + "/100" : "In progress"}
        {row.mentor_feedback && " · Mentor feedback ready"}
        {row.submitted && " · " + when(row.submitted)}
      </li>)}</ul>}
      {attempt && <article className="lab-fields">
        <div className="lab-section-heading"><h3>Assessment {attempt.id}</h3><small>{attempt.revision}</small></div>
        <BriefView brief={attempt.brief} />
        {attempt.result ? <>
          <GradeView report={attempt} />
          <dl className="lab-facts">{answerFields.map(([key, label, unit]) => <div key={key}>
            <dt>{label}</dt><dd>{attempt.answers[key]} · {unit}</dd>
          </div>)}</dl>
          {attempt.mentor_feedback ? <section>
            <h4>Mentor feedback</h4><p className="lab-mentor-note">{attempt.mentor_feedback.note}</p><small>{when(attempt.mentor_feedback.at)}</small>
          </section> : attempt.review_requested ? <p role="status">Mentor review requested.</p> : <>
            <p>Request করলে অনুমোদিত Lab mentor এই assessment-এর inputs, answers এবং marks দেখতে পাবেন।</p>
            <button type="button" disabled={pending} onClick={() => void run(async () => {
              setAttempt(await learn<Attempt>("/assessment/" + attempt.id + "/review", {}));
              await refresh();
            })}>Request mentor feedback</button>
          </>}
        </> : <form key={attempt.id + "-" + attempt.version} onSubmit={submit}>
          <div className="lab-grid">
            {answerFields.map(([key, label, unit]) => <label className="lab-field" key={key}>{label}
              {key === "supplier" ? <select name={key} defaultValue={attempt.answers[key] ?? ""} disabled={pending} required>
                <option value="">Choose supplier</option><option>A</option><option>B</option>
              </select> : <input name={key} type="number" inputMode="decimal" min="0"
                step={key === "order_kg" ? "0.01" : "0.0001"} defaultValue={attempt.answers[key]} disabled={pending} required />}
              <small>{unit}</small>
            </label>)}
          </div>
          <div className="lab-actions">
            <button type="submit" formNoValidate value="save" disabled={pending}>Save assessment draft</button>
            <button className="lab-primary" type="submit" value="submit" disabled={pending}>Submit assessment</button>
          </div>
        </form>}
      </article>}
    </section>
    <details className="lab-fields">
      <summary>Delete Lab account and progress</summary>
      <p>এতে তোমার Lab drafts, assessment results ও feedback মুছে যাবে।</p>
      <form onSubmit={event => {
        const data = formData(event);
        if (!window.confirm("Permanently delete this Lab learner account and its progress?")) return;
        void run(async () => {
          await learn("/delete-account", { password: data.get("password") });
          location.href = "/lab/?learn";
        });
      }}>
        <label className="lab-field">Confirm Lab password<input name="password" type="password"
          autoComplete="current-password" minLength={12} maxLength={160} required /></label>
        <button type="submit" disabled={pending}>Delete Lab account</button>
      </form>
    </details>
  </main>;
}

function BriefView({ brief }: { brief: Brief }) {
  return <>
    <p>একটি fictional Polo order। নিচের size mix থেকে weighted fabric হিসাব করো। Add-on waste একবার দাও। MOQ-এর জন্য বাড়তি fabric কিনতে হলে পুরো purchase cost order-এ ধরো। হিসাবের মাঝখানে round কোরো না।</p>
    <div className="lab-assessment-tables">
      <table><caption>Size mix and net fabric</caption><thead><tr><th>Size</th><th>Pieces</th><th>g/pc</th></tr></thead>
        <tbody>{brief.sizes.map(row => <tr key={row.size}><th scope="row">{row.size}</th><td>{row.pieces}</td><td>{row.grams}</td></tr>)}</tbody>
      </table>
      <table><caption>Supplier quotes</caption><thead><tr><th>Supplier</th><th>USD/kg</th><th>MOQ (kg)</th></tr></thead>
        <tbody>{brief.suppliers.map(row => <tr key={row.name}><th scope="row">{row.name}</th><td>{row.rate}</td><td>{row.moq}</td></tr>)}</tbody>
      </table>
    </div>
    <p>Waste {brief.waste}% · Other costs USD {brief.other}/pc · One-time setup USD {brief.setup} · Selling-price commission {brief.commission}% · Target margin {brief.margin}%</p>
  </>;
}

function GradeView({ report }: { report: Report }) {
  if (!report.result) return null;
  return <section>
    <p role="status"><strong>{report.result.score}/100</strong> · {report.result.passed ? "Passed" : "Needs practice"}</p>
    <ul className="lab-progress-list">{report.result.rubric.map(row => <li key={row.skill}>
      {row.skill} · {row.earned}/{row.max}{row.critical && " · Critical"}
    </li>)}</ul>
  </section>;
}

export function MentorQueue({ user }: { user: Learner }) {
  const { run, pending, error } = useAction();
  const [queue, setQueue] = useState<Attempt[]>();
  const [notice, setNotice] = useState("");
  const refresh = async () => setQueue(await learn<Attempt[]>("/mentor"));
  useEffect(() => { if (user.mentor) void run(refresh); }, [user.mentor]);
  return <main className="lab-wrap lab-practice">
    <Heading title="Mentor review queue"><a href="/lab/?learn">Learner workspace</a></Heading>
    {!user.mentor && <p>এই queue দেখতে Platform Manager-এর Lab mentor অনুমতি লাগবে।</p>}
    {error && <p className="lab-error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {user.mentor && <button type="button" disabled={pending} onClick={() => void run(refresh)}>Refresh queue</button>}
    {queue?.length === 0 && <p>No submissions are waiting for mentor review.</p>}
    {queue?.map(attempt => <details className="lab-fields" key={attempt.id}>
      <summary>Assessment {attempt.id} · {attempt.result?.score}/100 · Requested {when(attempt.review_requested!)}</summary>
      <BriefView brief={attempt.brief} />
      <dl className="lab-facts">{answerFields.map(([key, label, unit]) => <div key={key}>
        <dt>{label}</dt><dd>{attempt.answers[key]} · {unit}</dd>
      </div>)}</dl>
      <GradeView report={attempt} />
      <form onSubmit={event => {
        const data = formData(event);
        void run(async () => {
          await learn("/mentor/" + attempt.id, { note: data.get("note") });
          setNotice("Mentor feedback sent.");
          await refresh();
        });
      }}>
        <label className="lab-field">Mentor feedback<textarea name="note" minLength={3} maxLength={1200} rows={4} required /></label>
        <button type="submit" disabled={pending}>Send mentor feedback</button>
      </form>
    </details>)}
  </main>;
}

export function MentorAdmin() {
  const { run, pending, error } = useAction();
  const [mentors, setMentors] = useState<string[]>();
  const refresh = async () => setMentors(await learn<string[]>(mentorAdminPath));
  useEffect(() => { void run(refresh); }, []);
  function update(handle: string, enabled: boolean) {
    void run(async () => {
      await learn(mentorAdminPath, { handle, enabled });
      await refresh();
    });
  }
  return <main className="lab-wrap lab-practice">
    <Heading title="Lab mentor access"><a href="/lab/?pilot-admin">Pilot dashboard</a></Heading>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {mentors ? <section className="lab-fields">
      <h2>Manage mentors</h2>
      <p>Mentor-এর নিজের Lab account থাকতে হবে। Review চাওয়া assessment-ই mentor দেখতে পাবেন।</p>
      <form className="lab-actions" onSubmit={event => update(String(formData(event).get("handle")).toLowerCase(), true)}>
        <label className="lab-field">Mentor Lab username<input name="handle" pattern={usernamePattern} required /></label>
        <button type="submit" disabled={pending}>Grant mentor access</button>
      </form>
      <ul className="lab-progress-list">{mentors.map(handle => <li key={handle}>{handle}{" "}
        <button type="button" disabled={pending} onClick={() => update(handle, false)}>Revoke access</button>
      </li>)}</ul>
    </section> : !pending && <a href="/?login">Sign in as Platform Manager</a>}
  </main>;
}

import { useEffect, useRef, useState, type FormEvent } from "react";

const guest = "/api/lab/pilot";
const admin = "/api/admin/lab-pilot";
const browserKey = "merchpilot-lab/pilot-seat";
const priceOptions = [
  ["monthly", "Monthly · BDT per month"],
  ["pack", "One-time practice pack · BDT"],
  ["cohort", "Institute cohort · BDT per learner"],
  ["cv", "CV templates · one-time BDT"],
] as const;
type PilotStatus = { name: string; ends_at: number; feedback_sent: boolean; pricing_sent: boolean };
type Cohort = { id: number; name: string; seats: number; ends_at: number; closed: boolean };
type PilotResult = {
  cohort: Cohort; invited: number; joined: number; started: number; valid_outputs: number;
  median_first_output: number | null; guided_started: number; guided_completed: number;
  critical_retry: { pairs: number; first_errors: number; retry_errors: number; reduction_pct: number | null };
  activities: { title: string; kind: string; started: number; completed: number }[];
  comments: { rating: number; blocker: string; note: string }[]; rating: number | null;
  pricing: { responses: number; preferences: Record<string, number>; priorities: Record<string, number>;
    amounts: Record<string, { n: number; median: number | null }> };
};

class RequestError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

async function json<T>(path: string, options: { body?: object; token?: string; manager?: boolean } = {}): Promise<T> {
  const { body, token, manager } = options;
  const response = await fetch(path, {
    credentials: manager ? "same-origin" : "omit",
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json", "X-MerchPilot": "1" }),
      ...(token ? { "X-Lab-Pilot": token } : {}),
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new RequestError(payload?.detail || "The pilot request could not be completed. Try again.", response.status);
  }
  return response.json();
}

function browserToken() {
  try { return localStorage.getItem(browserKey) ?? ""; } catch { return ""; }
}

function saveToken(value: string) {
  try {
    if (value) localStorage.setItem(browserKey, value);
    else localStorage.removeItem(browserKey);
  } catch { /* A browser can participate for the current page without local storage. */ }
}

const endDate = (value: number) => new Date(value * 1000).toLocaleString("en-GB", {
  timeZone: "Asia/Dhaka", dateStyle: "medium", timeStyle: "short",
});

export function usePilot(activity?: string) {
  const token = useRef("");
  const [member, setMember] = useState<PilotStatus>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const active = Boolean(member);

  function leave() {
    token.current = "";
    saveToken("");
    setMember(undefined);
    setError("");
  }

  useEffect(() => {
    token.current = browserToken();
    if (!token.current) return;
    void json<PilotStatus>(guest + "/status", { token: token.current }).then(setMember).catch(err => {
      if (err instanceof RequestError && err.status === 410) leave();
      if (!(err instanceof RequestError && err.status === 401)) setError(err.message);
    });
  }, []);

  useEffect(() => {
    if (!active || !activity) return;
    void json(guest + "/start", { body: { activity }, token: token.current }).catch(err => {
      if (err instanceof RequestError && [401, 410].includes(err.status)) leave();
      setError(err.message);
    });
  }, [active, activity]);

  async function send(action: "join" | "feedback" | "pricing", body: object) {
    if (pending) return;
    if (action === "join" && !token.current) {
      token.current = crypto.randomUUID();
      saveToken(token.current);
    }
    setPending(true);
    setError("");
    try {
      setMember(await json<PilotStatus>(guest + "/" + action, { body, token: token.current }));
    } catch (err) {
      if (err instanceof RequestError && err.status === 410) leave();
      setError((err as Error).message);
    } finally {
      setPending(false);
    }
  }

  return { member, error, pending, send, leave, token: member ? token.current : "" };
}

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

export function PilotPanel({ pilot }: { pilot: ReturnType<typeof usePilot> }) {
  const { member, error, pending, send, leave } = pilot;
  return <section className="lab-fields" id="pilot" aria-labelledby="pilot-title">
    <h2 id="pilot-title">Closed pilot</h2>
    <p>Pilot-এ অংশ নিলে Lab কোন exercise শুরু ও শেষ হয়েছে, কত সময় লেগেছে এবং retry-তে critical ভুল কমেছে কি না মাপে। নাম, ইমেইল ও তোমার costing sheet metrics-এ রাখা হয় না।</p>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {!member ? <form onSubmit={event => {
      const data = fields(event);
      void send("join", { code: data.get("code"), consent: data.has("consent") });
    }}>
      <label className="lab-field lab-pilot-code">Pilot invite code
        <input name="code" type="password" required minLength={24} maxLength={24} autoComplete="off" />
      </label>
      <label className="lab-consent"><input name="consent" type="checkbox" required /> Anonymous pilot metrics শেয়ার করতে রাজি আছি।</label>
      <button type="submit" className="lab-primary" disabled={pending}>Join closed pilot</button>
    </form> : <>
      <p role="status"><strong>{member.name}</strong> · Pilot active · {endDate(member.ends_at)} Dhaka পর্যন্ত</p>
      <div className="lab-pilot-forms">
        <form onSubmit={event => {
          const data = fields(event);
          void send("feedback", { rating: Number(data.get("rating")), blocker: data.get("blocker"), note: data.get("note") });
        }}>
          <fieldset className="lab-fields" disabled={pending || member.feedback_sent}>
            <legend>Learner feedback</legend>
            {member.feedback_sent ? <p role="status">Feedback saved.</p> : <>
              <label className="lab-field">Ease of practice
                <select name="rating" required defaultValue="">
                  <option value="">Choose 1–5</option>
                  <option value="1">1 · Very difficult</option><option value="2">2 · Difficult</option>
                  <option value="3">3 · OK</option><option value="4">4 · Easy</option><option value="5">5 · Very easy</option>
                </select>
              </label>
              <label className="lab-field">Where did you get stuck?
                <select name="blocker" required defaultValue="">
                  <option value="">Choose one</option>
                  {["None", "Units and conversions", "Costing concepts", "Hints and feedback", "Mobile and navigation", "Excel export", "Other"].map(item =>
                    <option key={item}>{item}</option>)}
                </select>
              </label>
              <label className="lab-field">One improvement (optional)
                <textarea name="note" rows={3} maxLength={280} aria-describedby="pilot-feedback-note" />
              </label>
              <small id="pilot-feedback-note">নাম, কোম্পানি বা contact details বাদ দিয়ে শুধু অভিজ্ঞতা লেখো।</small>
              <div className="lab-actions"><button type="submit">Send feedback</button></div>
            </>}
          </fieldset>
        </form>
        <form onSubmit={event => {
          const data = fields(event);
          const amounts = Object.fromEntries(priceOptions.map(([key]) =>
            [key, data.get(key) === "" ? null : Number(data.get(key))]));
          void send("pricing", { preference: data.get("preference"), priority: data.get("priority"), ...amounts });
        }}>
          <fieldset className="lab-fields" disabled={pending || member.pricing_sent}>
            <legend>Pricing survey</legend>
            {member.pricing_sent ? <p role="status">Pricing survey saved.</p> : <>
              <label className="lab-field">Preferred pricing model
                <select name="preference" required defaultValue="">
                  <option value="">Choose one</option>
                  {["Free only", "Monthly", "One-time pack", "Institute cohort", "Undecided"].map(item =>
                    <option key={item}>{item}</option>)}
                </select>
              </label>
              <label className="lab-field">Feature you value most
                <select name="priority" required defaultValue="">
                  <option value="">Choose one</option>
                  {["Repeat practice", "Reviewer feedback", "Team access", "None"].map(item => <option key={item}>{item}</option>)}
                </select>
              </label>
              <p>সর্বোচ্চ কত দিতে আগ্রহী? বিনামূল্যে চাইলে ০ লেখো। কোনো option বাদ দিতে খালি রাখো।</p>
              {priceOptions.map(([key, label]) => <label key={key} className="lab-field">{label}
                <input type="number" name={key} min={0} max={100000} step={1} inputMode="numeric" />
              </label>)}
              <div className="lab-actions"><button type="submit">Send pricing survey</button></div>
            </>}
          </fieldset>
        </form>
      </div>
      <button type="button" onClick={leave} disabled={pending}>Leave pilot on this browser</button>
    </>}
  </section>;
}

export function PilotAdmin() {
  const [cohorts, setCohorts] = useState<Cohort[]>([]);
  const [report, setReport] = useState<PilotResult>();
  const [invites, setInvites] = useState<string[]>([]);
  const [authorized, setAuthorized] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function refresh(id?: number) {
    const options = { manager: true };
    const list = await json<Cohort[]>(admin, options);
    setCohorts(list);
    setAuthorized(true);
    const selection = id ?? list[0]?.id;
    setReport(selection ? await json<PilotResult>(admin + "/" + selection, options) : undefined);
  }

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError("");
    try { await action(); } catch (err) {
      if (err instanceof RequestError && [401, 403].includes(err.status)) {
        setAuthorized(false);
        setReport(undefined);
        setInvites([]);
      }
      setError((err as Error).message);
    } finally { setPending(false); }
  }

  useEffect(() => { void run(() => refresh()); }, []);
  const selected = report?.cohort;
  const open = selected && !selected.closed && selected.ends_at * 1000 > Date.now();
  const capacity = report ? report.cohort.seats - report.invited : 0;
  return <main className="lab-wrap lab-practice">
    <div className="lab-section-heading">
      <div><h1>Lab pilot dashboard</h1><p>Activity, anonymous feedback ও pricing preference</p></div>
      <a href="/lab/">Open Lab</a>
    </div>
    {error && <p className="lab-error" role="alert">{error}</p>}
    {!authorized && !pending && <a className="lab-primary" href="/?login">Sign in as Manager</a>}
    {authorized && <>
      <form className="lab-fields" onSubmit={event => {
        const data = fields(event);
        void run(async () => {
          const created = await json<{ id: number }>(admin, { manager: true, body: {
            name: data.get("name"), seats: Number(data.get("seats")), days: Number(data.get("days")),
          } });
          setInvites([]);
          await refresh(created.id);
        });
      }}>
        <h2>Create cohort</h2>
        <div className="lab-grid">
          <label className="lab-field">Cohort name<input name="name" required maxLength={80} /></label>
          <label className="lab-field">Seats<input name="seats" type="number" required min={1} max={25} defaultValue={20} /></label>
          <label className="lab-field">Pilot days<input name="days" type="number" required min={1} max={60} defaultValue={14} /></label>
        </div>
        <div className="lab-actions"><button type="submit" disabled={pending}>Create cohort</button></div>
      </form>
      {selected && report && <>
        <section className="lab-fields">
          <div className="lab-section-heading">
            <label className="lab-field">Pilot cohort
              <select value={selected.id} disabled={pending} onChange={event => {
                setInvites([]);
                const id = Number(event.target.value);
                void run(() => refresh(id));
              }}>
                {cohorts.map(cohort => <option key={cohort.id} value={cohort.id}>{cohort.name}</option>)}
              </select>
            </label>
            <button type="button" disabled={pending} onClick={() => void run(() => refresh(selected.id))}>Refresh results</button>
          </div>
          <p>{open ? "Open" : "Closed"} · Ends {endDate(selected.ends_at)} Dhaka · {capacity} invites available</p>
          {open && <div className="lab-actions">
            {capacity > 0 && <form className="lab-actions" onSubmit={event => {
              const count = Number(fields(event).get("count"));
              void run(async () => {
                const issued = await json<{ codes: string[] }>(admin + "/" + selected.id + "/invites", { manager: true, body: { count } });
                setInvites(issued.codes);
                await refresh(selected.id);
              });
            }}>
              <label className="lab-field">Invite count<input name="count" type="number" required min={1} max={capacity} defaultValue={1} /></label>
              <button type="submit" disabled={pending}>Generate invites</button>
            </form>}
            <button type="button" disabled={pending} onClick={() => {
              if (!window.confirm("Close enrollment and stop recording for this cohort?")) return;
              void run(async () => {
                await json(admin + "/" + selected.id + "/close", { manager: true, body: {} });
                setInvites([]);
                await refresh(selected.id);
              });
            }}>Close cohort</button>
          </div>}
          {invites.length > 0 && <label className="lab-field">
            New invite codes · copy before leaving this page
            <textarea readOnly value={invites.join("\n")} rows={Math.min(invites.length + 1, 10)} />
            <small>Each code admits one browser. Share codes individually with pilot participants.</small>
          </label>}
        </section>
        <PilotMetrics data={report} />
      </>}
    </>}
  </main>;
}

function PilotMetrics({ data }: { data: PilotResult }) {
  const retry = data.critical_retry;
  const completion = data.guided_started ? (data.guided_completed / data.guided_started * 100).toFixed(1) : null;
  const counts = (values: Record<string, number>) => Object.entries(values)
    .map(([option, n]) => option + " " + n).join(" · ") || "Awaiting responses";
  const rate = (errors: number) => retry.pairs ? (errors / retry.pairs * 100).toFixed(1) + "%" : "—";
  return <>
    <section className="lab-fields">
      <h2>Progress metrics</h2>
      <p>{data.joined} joined / {data.invited} invited · {data.started} started an activity</p>
      <ul>
        <li>Median time to first valid calculation <strong>{data.median_first_output === null ? "—" : data.median_first_output + " sec"}</strong> · n={data.valid_outputs} · target ≤180 sec</li>
        <li>Guided case completion <strong>{completion ? completion + "%" : "—"}</strong> · {data.guided_completed}/{data.guided_started} learners · target ≥60%</li>
        <li>Critical-error rate <strong>{rate(retry.first_errors)} → {rate(retry.retry_errors)}</strong> · {retry.pairs} same-activity retry pairs</li>
        <li>Relative error reduction <strong>{retry.reduction_pct === null ? "—" : retry.reduction_pct + "%"}</strong> · target ≥30%</li>
      </ul>
      <p>Retry compares the first check with the first check using new numbers for the same activity. A critical error is an incorrect fabric quantity, unit cost, break-even or target FOB.</p>
      {!!data.activities.length && <div className="lab-scroll"><table>
        <thead><tr><th>Activity</th><th>Started</th><th>Completed</th></tr></thead>
        <tbody>{data.activities.map(row => <tr key={row.title}><th scope="row">{row.title}</th><td>{row.started}</td><td>{row.completed}</td></tr>)}</tbody>
      </table></div>}
    </section>
    <section className="lab-fields">
      <h2>Learner feedback</h2>
      <p>{data.comments.length} responses · Mean ease rating {data.rating ?? "—"} / 5</p>
      <ul className="lab-feedback">{data.comments.map((row, i) => <li key={i}>
        <strong>{row.blocker}</strong> · {row.rating}/5 {row.note && <p>{row.note}</p>}
      </li>)}</ul>
    </section>
    <section className="lab-fields">
      <h2>Pricing survey</h2>
      <p>{data.pricing.responses} responses · Stated willingness to pay</p>
      <p>Preferred pricing model · {counts(data.pricing.preferences)}</p>
      <p>Feature priority · {counts(data.pricing.priorities)}</p>
      <div className="lab-scroll"><table>
        <thead><tr><th>Option</th><th>Median willingness to pay</th><th>Responses</th></tr></thead>
        <tbody>{priceOptions.map(([key, label]) => <tr key={key}>
          <th scope="row">{label}</th><td>{data.pricing.amounts[key].median ?? "—"}</td><td>{data.pricing.amounts[key].n}</td>
        </tr>)}</tbody>
      </table></div>
    </section>
  </>;
}

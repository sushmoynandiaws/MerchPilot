import { useEffect, useState } from "react";
import { ArrowRight, Download, Upload, Link2, ClipboardCheck } from "lucide-react";
import { Auth, learn, LearningError, useAction, when } from "./lab-learning";
import { api, readFile } from "./career-files";

type Task = { question: string; skill: string; critical: boolean; options: string[] };
type Case = { po: string; variant: number; brief: string[]; rows: [string, number, number][]; tasks: Task[] };
type Attempt = { variant: number; answers: string[] };
type Grade = {
  score: number;
  passed: boolean;
  marks: (Task & { expected: string; correct: boolean; why: string })[];
};
type Account = { owner: string; expires: number | null };
type Summary = { score: number; skills: Record<string, { earned: number; max: number }>; expires: number };

export function PublicReport({ token }: { token: string }) {
  const [report, setReport] = useState<Summary>();
  const { error, run } = useAction();
  useEffect(() => {
    void run(async () => setReport(await learn<Summary>(api + "/portfolio", { token }, "omit")));
  }, [token]);
  return (
    <section className="panel report">
      <span className="meta">MerchPilot Lab · Practice portfolio</span>
      <h1>Recruitment skills report</h1>
      {error ? (
        <p role="alert">{error}</p>
      ) : report ? (
        <>
          <h2>{report.score}/100 · Passed</h2>
          <p>Buyer PO reconciliation, Excel, QC and dispatch decisions</p>
          {Object.entries(report.skills).map(([name, s]) => (
            <div key={name} className="row split">
              <strong>{name}</strong>
              <span>
                {s.earned} / {s.max}
              </span>
            </div>
          ))}
          <p className="fine">
            Anonymous, self-directed practice. This does not certify a candidate’s identity or a proctored result.
            Link expires {when(report.expires)}.
          </p>
        </>
      ) : (
        <p>Loading report…</p>
      )}
    </section>
  );
}

function Sharing({ attempt }: { attempt?: Attempt }) {
  const [account, setAccount] = useState<Account>();
  const [showAuth, setShowAuth] = useState(false);
  const [url, setUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const { pending, error, run } = useAction();
  function refresh() {
    void run(async () => {
      try {
        setAccount(await learn<Account>("/career"));
      } catch (e) {
        if (!(e instanceof LearningError && e.status === 401)) throw e;
        setAccount(undefined);
      }
    });
  }
  useEffect(refresh, []);
  function action(kind: "share" | "revoke") {
    if (!account || pending) return;
    if (
      account.expires &&
      !confirm(
        kind === "revoke"
          ? "Stop access through the existing link?"
          : "Replace the previous link with this result?",
      )
    )
      return;
    void run(async () => {
      const data = await learn<{ token?: string; expires?: number }>("/career/" + kind, {
        owner: account.owner,
        ...(kind === "share" ? { submission: attempt } : {}),
      });
      setAccount({ ...account, expires: data.expires ?? null });
      setCopied(false);
      setUrl(data.token ? location.origin + "/lab/career/#report=" + data.token : "");
    });
  }
  return (
    <section className="panel sharing">
      <h3>
        <Link2 /> Practice portfolio
      </h3>
      <p>
        Pass a test and sign in to share an anonymous skill report for seven days. Anyone with the link can view
        the score and skill breakdown. Your CV, answers and username stay private.
      </p>
      {error && (
        <p role="alert">
          {error} <button onClick={refresh}>Retry</button>
        </p>
      )}
      {!account ? (
        showAuth ? (
          <Auth
            ready={() => {
              setShowAuth(false);
              refresh();
            }}
          />
        ) : (
          <button disabled={pending} onClick={() => setShowAuth(true)}>
            Sign in to Lab
          </button>
        )
      ) : (
        <>
          <p className="fine">
            Signed in as {account.owner} ·{" "}
            {account.expires ? "Active until " + when(account.expires) : "No active link"}
          </p>
          <div className="row">
            {attempt && (
              <button disabled={pending} onClick={() => action("share")}>
                {account.expires ? "Replace report link" : "Create report link"}
              </button>
            )}
            {account.expires && (
              <button disabled={pending} onClick={() => action("revoke")}>
                Revoke link
              </button>
            )}
          </div>
          {url && (
            <div className="row">
              <input aria-label="Skill report URL" readOnly value={url} onFocus={(e) => e.target.select()} />
              <button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(url);
                    setCopied(true);
                  } catch {
                    document.querySelector<HTMLInputElement>('input[aria-label="Skill report URL"]')?.select();
                  }
                }}
              >
                {copied ? "Copied" : "Copy link"}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export function Practical() {
  const [brief, setBrief] = useState<Case>();
  const [answers, setAnswers] = useState<string[]>([]);
  const [grade, setGrade] = useState<Grade>();
  const [started, setStarted] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const { run, pending, error } = useAction();
  useEffect(() => {
    if (!started || grade) return;
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [started, grade]);
  function start() {
    void run(async () => {
      const next = await learn<Case>(api + "/assessment", undefined, "omit");
      setBrief(next);
      setGrade(undefined);
      setAnswers(next.tasks.map(() => ""));
      setStarted(Date.now());
      setElapsed(0);
      window.scrollTo(0, 0);
    });
  }
  const count = answers.filter((s) => s.trim()).length;
  const attempt = brief ? { variant: brief.variant, answers } : undefined;
  return (
    <>
      <div className="row section-heading">
        <div>
          <h2>Practical recruitment test</h2>
          <p>Merchandising operations · 10 tasks · 100 marks</p>
        </div>
        {!!started && (
          <strong className="timer">
            {count}/10 answered · {Math.floor(elapsed / 60)}m {elapsed % 60}s
          </strong>
        )}
      </div>
      {!brief ? (
        <section className="panel intro">
          <h3>Review a buyer order before dispatch</h3>
          <p>
            Read the buyer revision, factory reply and QC log. Build an Excel reconciliation, calculate the invoice
            value and decide whether the goods can leave.
          </p>
          <p>
            Allow 15 minutes. Each answer earns 10 marks. Score at least 80 and pass both critical decisions. Time
            is for practice only.
          </p>
          <p lang="bn">
            Excel ছাড়াও তিনটি ফর্মুলা এখানে লিখতে পারো। অর্ডারের অমিল ও শিপমেন্ট ছাড়ার সিদ্ধান্ত দুটোই সঠিক হতে হবে।
          </p>
          <button className="primary" disabled={pending} onClick={start}>
            <ClipboardCheck />
            Start practical test
          </button>
        </section>
      ) : grade ? (
        <section className="panel result">
          <div className="row split">
            <h2>
              {grade.score}/100 · {grade.passed ? "Passed" : "Needs practice"}
            </h2>
            <button onClick={start} disabled={pending}>
              Try another case
            </button>
          </div>
          <p>Pass mark 80, including both critical decisions. Check your answers below.</p>
          {grade.marks.map((mark, i) => (
            <details key={i} open={!mark.correct}>
              <summary>
                <strong className={mark.correct ? "ok" : "miss"}>{mark.correct ? "10/10" : "0/10"}</strong>{" "}
                {mark.skill} {mark.critical ? " · Critical" : ""} — {mark.question}
              </summary>
              <p>Your response · {answers[i]}</p>
              <p>
                Expected · <strong>{mark.expected}</strong>
              </p>
              <p>{mark.why}</p>
            </details>
          ))}
        </section>
      ) : (
        <div className="practice-grid assessment">
          <aside className="panel brief">
            <span className="meta">Evidence · Fictional order</span>
            <h3>{brief.po}</h3>
            {brief.brief.map((line) => (
              <p key={line}>{line}</p>
            ))}
            <table>
              <thead>
                <tr>
                  {["Size", "Ordered", "Packed", "Unpacked"].map((t, i) => (
                    <th key={t}>
                      {String.fromCharCode(65 + i)}
                      <br />
                      {t}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {brief.rows.map(([size, n, q], i) => (
                  <tr key={size}>
                    <td>
                      {i + 2} · {size}
                    </td>
                    <td>{n}</td>
                    <td>{q}</td>
                    <td>–</td>
                  </tr>
                ))}
                <tr>
                  <th>6 · Total</th>
                  <td>B6</td>
                  <td>C6</td>
                  <td>D6</td>
                </tr>
              </tbody>
            </table>
            <p className="fine">
              Enter the three formulas on this page or edit the workbook and upload it. Upload replaces only the
              formula fields.
            </p>
            <div className="row">
              <a className="button" href={api + "/workbook?variant=" + brief.variant}>
                <Download />
                Excel
              </a>
              <label className="file">
                <Upload />
                Load Excel
                <input
                  type="file"
                  aria-label="Load Excel"
                  accept=".xlsx"
                  disabled={pending}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (!f) return;
                    void run(async () => {
                      const result = await readFile<{ formulas: string[] }>(f, "/excel?variant=" + brief.variant);
                      setAnswers((prev) => [...result.formulas, ...prev.slice(3)]);
                    });
                  }}
                />
              </label>
            </div>
          </aside>
          <form
            className="panel tasks"
            onSubmit={(e) => {
              e.preventDefault();
              if (!attempt || count !== 10 || pending) return;
              void run(async () => {
                setGrade(await learn<Grade>(api + "/grade", attempt, "omit"));
                window.scrollTo(0, 0);
              });
            }}
          >
            {brief.tasks.map((task, i) => {
              const change = (s: string) => setAnswers((prev) => prev.map((old, j) => (i === j ? s : old)));
              return (
                <label key={i}>
                  <span className="meta">
                    {i + 1} · {task.skill} {task.critical ? " · Critical" : ""}
                  </span>
                  {task.question}
                  {task.options.length ? (
                    <select
                      aria-label={"Answer " + (i + 1)}
                      required
                      value={answers[i]}
                      disabled={pending}
                      onChange={(e) => change(e.target.value)}
                    >
                      <option value="">Choose one</option>
                      {task.options.map((v) => (
                        <option key={v}>{v}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      aria-label={"Answer " + (i + 1)}
                      placeholder={i < 3 ? "= formula" : "Number only"}
                      inputMode={i < 3 ? "text" : "decimal"}
                      maxLength={70}
                      required
                      value={answers[i]}
                      disabled={pending}
                      onChange={(e) => change(e.target.value)}
                    />
                  )}
                </label>
              );
            })}
            <button className="primary" disabled={pending || count !== 10}>
              Submit for scoring <ArrowRight />
            </button>
          </form>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <Sharing attempt={grade?.passed ? attempt : undefined} />
    </>
  );
}

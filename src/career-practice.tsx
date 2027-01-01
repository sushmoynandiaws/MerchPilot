import { useState, useEffect } from "react";
import { ArrowRight, Bookmark, Check, ChevronLeft, ChevronRight, MessageSquare, Search } from "lucide-react";
import { roles, situations, type Role } from "./career-roles";
import { coach, questions, numericQuestion, type Question, type Turn, type Numerical } from "./career-interview";
import { api } from "./career-files";
import { learn } from "./lab-learning";

const storageKey = "merchpilot.career.bookmarks.v1";
function readSaved(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
    return Array.isArray(value) ? value.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
}
export function Bank({ practice }: { practice: (q: Question) => void }) {
  const [list, setList] = useState(questions);
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [role, setRole] = useState("");
  const [kind, setKind] = useState("");
  const [topic, setTopic] = useState("");
  const [query, setQuery] = useState("");
  const [saved, setSaved] = useState(readSaved);
  const [bookmarks, setBookmarks] = useState(false);
  const [storageError, setStorageError] = useState(false);
  const [page, setPage] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true);
    learn<Numerical[]>(api + "/numbers", undefined, "omit")
      .then((rows) => {
        if (active) setList([...questions, ...rows.map(numericQuestion)]);
      })
      .catch(() => {
        if (active) setList(questions);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [retry]);
  function toggle(id: string) {
    const next = saved.includes(id) ? saved.filter((k) => k !== id) : [...saved, id];
    setSaved(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      setStorageError(true);
    }
  }
  const filtered = list.filter(
    (q) => (!role || q.role === role) && (!kind || q.kind === kind) && (!bookmarks || saved.includes(q.id)),
  );
  const topics = Array.from(new Set(filtered.map((q) => q.topic))).sort();
  const words = query.trim().toLowerCase().split(/\s+/);
  const result = filtered.filter(
    (q) =>
      (!topic || topic === q.topic) &&
      words.every((w) => [q.prompt, q.answer, q.id, q.topic].join(" ").toLowerCase().includes(w)),
  );
  const pages = Math.ceil(result.length / 10),
    cursor = Math.max(0, Math.min(pages - 1, page));
  function reset() {
    setTopic("");
    setPage(0);
  }
  function turn(n: number) {
    setPage(n);
    window.scrollTo(0, 0);
  }
  return (
    <>
      <div className="row section-heading">
        <div>
          <h2>Interview questions</h2>
          <p>Try a response first. Open the question to review the answer and supporting material.</p>
        </div>
        <button
          aria-pressed={bookmarks}
          onClick={() => {
            setBookmarks(!bookmarks);
            reset();
          }}
        >
          <Bookmark />
          Saved ({saved.length})
        </button>
      </div>
      {storageError && <p role="alert">Bookmarks last for this session because browser storage is blocked.</p>}
      {!loading && list === questions && (
        <p role="alert">
          Calculation questions are unavailable. <button onClick={() => setRetry((n) => n + 1)}>Try again</button>
        </p>
      )}
      <div className="filters">
        <label className="search">
          <Search />
          <input
            type="search"
            aria-label="Search questions"
            placeholder="Search questions and answers"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(0);
            }}
          />
        </label>
        <select
          aria-label="Role filter"
          value={role}
          onChange={(e) => {
            setRole(e.target.value);
            reset();
          }}
        >
          <option value="">All roles</option>
          {roles.map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
        <select
          aria-label="Question type"
          value={kind}
          onChange={(e) => {
            setKind(e.target.value);
            reset();
          }}
        >
          <option value="">All question types</option>
          {["Scenario", "Technical", "Calculation"].map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <select
          aria-label="Topic filter"
          value={topic}
          onChange={(e) => {
            setTopic(e.target.value);
            setPage(0);
          }}
        >
          <option value="">All topics</option>
          {topics.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      <div className="section-heading row">
        <strong role="status">
          {result.length.toLocaleString("en-US")} of {list.length.toLocaleString("en-US")} questions
          {loading ? " · Loading calculations…" : ""}
        </strong>
        <button
          onClick={() => {
            reset();
            setRole("");
            setQuery("");
            setKind("");
            setBookmarks(false);
          }}
        >
          Reset filters
        </button>
      </div>
      {result.length === 0 && (
        <p className="panel">
          {bookmarks ? "No matching bookmarks in this browser." : "Try another topic or search term."}
        </p>
      )}
      <div className="question-list">
        {result.slice(cursor * 10, cursor * 10 + 10).map((q) => (
          <article className="panel" key={q.id}>
            <details>
              <summary>
                <span className="meta">
                  {q.role} · {q.topic} · {q.kind}
                </span>
                {q.prompt}
              </summary>
              <div className="guide">
                <strong>Answer guide</strong>
                <p>{q.answer}</p>
                <div className="row">
                  {q.link && (
                    <a href={q.link} target="_blank" rel="noreferrer">
                      Open reference ↗
                    </a>
                  )}
                  {q.kind !== "Calculation" && (
                    <button onClick={() => practice(q)}>
                      <MessageSquare />
                      Practise in mock interview
                    </button>
                  )}
                </div>
              </div>
            </details>
            <button
              className="save"
              aria-pressed={saved.includes(q.id)}
              aria-label={"Save " + q.id}
              onClick={() => toggle(q.id)}
            >
              <Bookmark fill={saved.includes(q.id) ? "currentColor" : "none"} />
            </button>
          </article>
        ))}
      </div>
      {pages > 1 && (
        <div className="row pager">
          <button aria-label="Previous questions" disabled={!cursor} onClick={() => turn(cursor - 1)}>
            <ChevronLeft />
          </button>
          Page {cursor + 1} of {pages}
          <button aria-label="Next questions" disabled={cursor + 1 === pages} onClick={() => turn(cursor + 1)}>
            <ChevronRight />
          </button>
        </div>
      )}
    </>
  );
}

export function Mock({ initial }: { initial?: Question }) {
  const [role, setRole] = useState<Role>(initial?.role ?? roles[0]);
  const [active, setActive] = useState(initial);
  const [text, setText] = useState("");
  const [history, setHistory] = useState<Turn[]>([]);
  const [next, setNext] = useState<Question>();
  const [done, setDone] = useState(false);
  const latest = history.at(-1);
  function start() {
    const choices = questions.filter((q) => q.role === role && q.topic === "Decision");
    setActive(choices[Math.floor(Math.random() * choices.length)]);
    setHistory([]);
    setDone(false);
    setNext(undefined);
    setText("");
  }
  function submit() {
    if (!active || text.trim().length < 10 || next) return;
    const result = coach(active, text.trim(), history);
    setHistory([...history, result.turn]);
    setNext(result.next);
  }
  const total = 5;
  return (
    <>
      <div className="section-heading row">
        <div>
          <h2>AI mock interview</h2>
          <p>Five questions in English. Your answers stay in this tab.</p>
        </div>
        {!!active && !done && (
          <button
            onClick={() => {
              if (confirm("End this round and clear its answers?")) {
                setActive(undefined);
                setHistory([]);
                setText("");
                setNext(undefined);
              }
            }}
          >
            End round
          </button>
        )}
      </div>
      <div className="practice-grid">
        <section className="panel interview">
          {!active ? (
            <>
              <h3>Choose a role</h3>
              <label>
                Interview role
                <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                  {roles.map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
              </label>
              <p className="fine">Example case</p>
              <h3>{situations[role][0][0]}.</h3>
              <button className="primary" onClick={start}>
                Start interview <ArrowRight />
              </button>
            </>
          ) : done ? (
            <>
              <span className="meta">Round complete · {role}</span>
              <h2>Interview review</h2>
              <p>
                Review each answer against the guide. Lower vocabulary overlap can also mean you used different
                words.
              </p>
              {history.map((t) => (
                <details key={t.q.id}>
                  <summary>{t.q.prompt}</summary>
                  <p>{t.text}</p>
                  <div className="guide">
                    <strong>Guide · {t.match}% term similarity</strong>
                    <p>{t.q.answer}</p>
                  </div>
                </details>
              ))}
              <div className="row">
                <button className="primary" onClick={start}>
                  New round
                </button>
                <button
                  onClick={() => {
                    setActive(undefined);
                    setHistory([]);
                    setNext(undefined);
                    setText("");
                  }}
                >
                  Change role
                </button>
              </div>
            </>
          ) : (
            <>
              <span className="meta">
                {role} · Question {history.length + (next ? 0 : 1)} of {total}
              </span>
              <progress max={total} value={history.length} aria-label="Interview progress" />
              <h3 aria-live="polite">{active.prompt}</h3>
              <label>
                Your answer
                <textarea
                  value={text}
                  readOnly={!!next}
                  rows={5}
                  maxLength={1400}
                  placeholder="Describe the decision, the evidence and your next step."
                  onChange={(e) => setText(e.target.value)}
                />
              </label>
              {next && latest ? (
                <>
                  <div role="status" className="guide">
                    <strong>Coach feedback · {latest.match}% term similarity</strong>
                    <p>{latest.feedback}</p>
                    <strong>Answer guide</strong>
                    <p>{latest.q.answer}</p>
                  </div>
                  <button
                    className="primary"
                    onClick={() => {
                      if (history.length === total) setDone(true);
                      else setActive(next);
                      setText("");
                      setNext(undefined);
                    }}
                  >
                    {history.length === total ? "See interview review" : "Next question"}
                    <ArrowRight />
                  </button>
                </>
              ) : (
                <button className="primary" disabled={text.trim().length < 10} onClick={submit}>
                  Review answer
                </button>
              )}
            </>
          )}
        </section>
        <aside className="panel">
          <h3>How the coach works</h3>
          <p>
            The local model compares the terms in your answer with the practice bank. It picks a related follow-up
            and checks which concepts you mentioned.
          </p>
          <p>
            Similarity measures vocabulary, not correctness. An opposite answer can share the same words. Read the
            guide before continuing.
          </p>
          <p lang="bn">
            প্রথমে সিদ্ধান্ত, তারপর প্রমাণ ও পরবর্তী পদক্ষেপ বলো। নিজের ভাষায় উত্তর দিতে পারো। মিলের হার চাকরির স্কোর নয়।
          </p>
          {history.length > 0 && (
            <div className="round-log">
              {history.map((t, i) => (
                <p key={t.q.id}>
                  <Check /> {i + 1}. {t.q.topic} · {t.match}%
                </p>
              ))}
            </div>
          )}
        </aside>
      </div>
    </>
  );
}

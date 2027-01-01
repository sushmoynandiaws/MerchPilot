import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Calculator,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  GraduationCap,
  Layers3,
  Lightbulb,
  Menu,
  Package,
  RotateCcw,
  Scissors,
  Search,
  Settings2,
  ShieldCheck,
  Spool,
  Tags,
  X,
} from "lucide-react";
import "./lab-calculators.css";

type Lang = 0 | 1;
type Pair = [string, string];
type Result = { key: string; value: string; working: string };
type Tool = {
  slug: string;
  group: Pair;
  title: Pair;
  note: Pair;
  digits: number;
  inputs: [string, string, string, number, string?][];
  steps: [string, string, string, string][];
  example: Result[];
  exercises: string[][];
};
const icons = [Layers3, Spool, Scissors, Settings2, FlaskConical, ShieldCheck, Tags, Package];
const endpoint = "/api/lab/calculators";
const letters = "ABCDEFGH";
const latin = (s: string) => s.replace(/[০-৯]/g, (d) => String(d.charCodeAt(0) - 2534));
const pretty = (s: string) => s.replaceAll("*", "×").replaceAll("/", "÷").replaceAll("sqrt", "√");
const examples = (t: Tool) => t.inputs.map((f) => String(f[3]));
const current = () => location.hash.slice(1);

// The cloth swatch and the ruler share the same 12-unit grid.
function Swatch() {
  return (
    <svg className="swatch" viewBox="0 0 220 132" aria-hidden="true">
      <defs>
        <pattern id="weave" width="8" height="8" patternUnits="userSpaceOnUse">
          <rect width="8" height="8" fill="#348673" />
          <path d="M0 2h4m0 4h4" stroke="#86bb9e" strokeWidth="3" />
          <path d="M2 4v4m4-8v4" stroke="#1c6c58" strokeWidth="3" />
        </pattern>
        <pattern id="ticks" width="12" height="20" patternUnits="userSpaceOnUse">
          <path d="M1 0v10m4-10v5m4-5v5" stroke="#73501e" />
        </pattern>
      </defs>
      <g transform="translate(48 17) rotate(10 60 46)">
        <rect x="3" y="6" width="128" height="86" rx="4" fill="#153e37" />
        <rect y="2" width="128" height="86" rx="4" fill="#82b8a8" />
        <rect x="-5" y="-5" width="128" height="86" rx="4" fill="url(#weave)" stroke="#266453" />
        <rect x="2" y="2" width="114" height="72" rx="1" fill="none" stroke="#d7ece1" strokeDasharray="4 3" />
      </g>
      <g transform="translate(23 88) rotate(-13)">
        <rect y="3" width="172" height="24" rx="4" fill="#85632c" />
        <rect width="172" height="24" rx="4" fill="#fbd48b" stroke="#ad7d30" />
        <rect x="12" width="150" height="12" fill="url(#ticks)" />
        {[1, 2, 3, 4, 5, 6].map((n) => (
          <text key={n} x={n * 24 - 1} y="20" fontSize="8" fill="#683e15">
            {n}
          </text>
        ))}
        <circle cx="7" cy="13" r="2.5" fill="#fff5de" stroke="#b7822a" />
      </g>
    </svg>
  );
}

function Directory({ tools, tool, lang, close }: { tools: Tool[]; tool: Tool; lang: Lang; close: () => void }) {
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(tool.group[0]);
  useEffect(() => {
    setOpen(tool.group[0]);
  }, [tool]);
  const groups = Array.from(new Set(tools.map((t) => t.group[0])));
  const term = search.trim().toLowerCase();
  const matches = tools.filter((t) =>
    [t.slug, ...t.title, ...t.group, ...t.inputs.flatMap((f) => f.slice(0, 2))]
      .join(" ")
      .toLowerCase()
      .includes(term),
  );
  return (
    <nav aria-label="Calculators" className="directory panel">
      <div className="find">
        <Search size={17} />
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={lang ? "হিসাব খুঁজুন" : "Search calculators"}
          aria-label={lang ? "হিসাব খুঁজুন" : "Search calculators"}
        />
      </div>
      {!matches.length && (
        <p className="empty">
          {lang ? "কিছু পাওয়া যায়নি।" : "No matches found."}
          <button onClick={() => setSearch("")}>{lang ? "মুছুন" : "Clear search"}</button>
        </p>
      )}
      {groups.map((name, i) => {
        const list = matches.filter((t) => t.group[0] === name);
        if (!list.length) return null;
        const Icon = icons[i],
          expanded = !!term || name === open;
        return (
          <div className="group" key={name}>
            <button
              className="groupbtn"
              aria-expanded={expanded}
              disabled={!!term}
              onClick={() => setOpen(expanded ? "" : name)}
            >
              <Icon size={17} />
              {list[0].group[lang]} <span>{list.length}</span>
              <ChevronDown size={15} />
            </button>
            {expanded &&
              list.map((t) => (
                <a
                  key={t.slug}
                  aria-current={tool === t ? "page" : undefined}
                  href={"#" + t.slug}
                  onClick={() => {
                    setOpen(name);
                    setSearch("");
                    close();
                  }}
                >
                  {t.title[lang]}
                </a>
              ))}
          </div>
        );
      })}
    </nav>
  );
}

function Sheet({ tool, lang }: { tool: Tool; lang: Lang }) {
  const t = (en: string, bn: string) => (lang ? bn : en);
  const [draft, setDraft] = useState(() => examples(tool));
  const [practice, setPractice] = useState(false);
  const [exercise, setExercise] = useState(0);
  const [answer, setAnswer] = useState("");
  const [hint, setHint] = useState(false);
  const [status, setStatus] = useState<"correct" | "retry" | "revealed">();
  const [results, setResults] = useState<Result[] | null>(tool.example);
  const [saved, setSaved] = useState<Result[] | null>(tool.example);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const inputs = practice ? tool.exercises[exercise] : draft;
  const last = tool.steps.at(-1)!;
  const unit = last[2];

  function reset(isPractice: boolean, index = 0) {
    setPractice(isPractice);
    setExercise(index);
    setAnswer("");
    setHint(false);
    setStatus(undefined);
    setError("");
    setResults(isPractice ? null : saved);
  }
  async function run(action: "solve" | "xlsx" | "pdf", reveal = false) {
    if (busy) return;
    const raw = latin(answer.trim());
    if (practice && action === "solve" && !reveal && !/^-?(?:\d+\.?\d*|\.\d+)$/.test(raw)) {
      setError(t("Enter a numerical answer.", "সংখ্যায় উত্তর দাও।"));
      return;
    }
    setBusy(action);
    setError("");
    try {
      const response = await fetch(endpoint + "/" + tool.slug + "/" + action, {
        method: "POST",
        credentials: "omit",
        headers: { "Content-Type": "application/json", "X-MerchPilot": "1" },
        body: JSON.stringify({
          values: inputs.map((v) =>
            latin(v.trim())
              .replace(/^\./, "0.")
              .replace(/(\d)\.$/, "$1"),
          ),
        }),
      });
      if (!response.ok) {
        const message = (await response.json().catch(() => null))?.detail;
        setError(message || t("Could not load the result. Please retry.", "ফল পাওয়া যায়নি। আবার চেষ্টা করো।"));
        return;
      }
      if (action !== "solve") {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(await response.blob());
        a.download = "MerchPilot-" + tool.slug + "." + action;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 30000);
        return;
      }
      const output: Result[] = await response.json();
      if (practice) {
        if (!reveal && Number(raw) !== Number(output.at(-1)!.value)) {
          setStatus("retry");
          setHint(true);
          return;
        }
        setStatus(reveal ? "revealed" : "correct");
      } else setSaved(output);
      setResults(output);
    } catch {
      setError(t("Connection interrupted. Try again.", "সংযোগ বিচ্ছিন্ন। আবার চেষ্টা করো।"));
    } finally {
      setBusy("");
    }
  }
  const usesCeil = tool.steps.some((s) => s[3].includes("ceil"));
  const usesFloor = tool.steps.some((s) => s[3].includes("floor"));
  return (
    <article>
      <div className="intro">
        <div>
          <span className="eyebrow">
            {tool.group[lang]} <span>/</span> {tool.title[lang ? 0 : 1]}
          </span>
          <h2>{tool.title[lang]}</h2>
          <p>{tool.note[lang]}</p>
        </div>
        <Swatch />
      </div>
      <div className="mode">
        <div role="group" className="switch" aria-label="Mode">
          <button aria-pressed={!practice} disabled={!!busy} onClick={() => practice && reset(false)}>
            <Calculator />
            {t("Calculate", "হিসাব")}
          </button>
          <button aria-pressed={practice} disabled={!!busy} onClick={() => !practice && reset(true)}>
            <GraduationCap />
            {t("Practice", "অনুশীলন")}
          </button>
        </div>
        <div className="exports">
          <button disabled={!results || !!busy} onClick={() => run("xlsx")}>
            <FileSpreadsheet />
            {busy === "xlsx" ? "…" : "Excel"}
          </button>
          <button disabled={!results || !!busy} onClick={() => run("pdf")}>
            <FileText />
            {busy === "pdf" ? "…" : "PDF"}
          </button>
        </div>
      </div>
      <div className="columns">
        <form
          className="panel inputs"
          onSubmit={(e) => {
            e.preventDefault();
            void run("solve");
          }}
        >
          <div className="paneltitle">
            <h3>
              {practice
                ? t("Problem", "প্রশ্ন") + " " + (exercise + 1) + " / " + tool.exercises.length
                : t("Your inputs", "তোমার দেওয়া মান")}
            </h3>
            {!practice && (
              <button
                type="button"
                className="plain"
                disabled={!!busy}
                onClick={() => {
                  setDraft(examples(tool));
                  setResults(tool.example);
                  setSaved(tool.example);
                  setError("");
                }}
              >
                <RotateCcw />
                {t("Reset", "রিসেট")}
              </button>
            )}
          </div>
          {tool.inputs.map((field, i) => (
            <label className="field" key={i}>
              <span>
                <b>{letters[i]}</b>
                {field[lang]}
              </span>
              <span className="control">
                <input
                  value={inputs[i]}
                  inputMode={field[4]?.includes("n") ? "numeric" : "decimal"}
                  aria-label={field[lang]}
                  required
                  readOnly={practice || !!busy}
                  maxLength={15}
                  onChange={(e) => {
                    setDraft(draft.map((v, j) => (i === j ? e.target.value : v)));
                    setResults(null);
                    setSaved(null);
                    setError("");
                  }}
                />
                <span>{field[2]}</span>
              </span>
            </label>
          ))}
          {practice && !results && (
            <label className="field answer">
              <span>
                {t("Find", "নির্ণয় করো")} · {last[lang]}
              </span>
              <span className="control">
                <input
                  required
                  aria-label={t("Your answer", "তোমার উত্তর")}
                  placeholder={t("Your answer", "তোমার উত্তর")}
                  maxLength={22}
                  value={answer}
                  readOnly={!!busy}
                  onChange={(e) => {
                    setAnswer(e.target.value);
                    setError("");
                    setStatus(undefined);
                  }}
                />
                <span>{unit}</span>
              </span>
              <small>
                {tool.digits
                  ? t(
                      "Round only the final answer to " + tool.digits + " decimal places.",
                      "শুধু শেষ উত্তর " + tool.digits + " দশমিক ঘরে দাও।",
                    )
                  : t("Enter a whole number.", "পূর্ণসংখ্যায় উত্তর দাও।")}
              </small>
            </label>
          )}
          {error && (
            <p role="alert" className="error">
              <CircleAlert />
              {error}
            </p>
          )}
          {status && (
            <p role="status" className={status === "retry" ? "error" : "feedback"}>
              {status === "retry" ? <CircleAlert /> : <CheckCircle2 />}
              {status === "retry"
                ? t(
                    "Try again. Check the units and each formula below.",
                    "আবার চেষ্টা করো। একক ও সূত্রগুলো মিলিয়ে দেখো।",
                  )
                : status === "correct"
                  ? t("Correct! Your answer matches.", "সঠিক উত্তর!")
                  : t("Solution revealed. Try the next problem.", "সমাধান দেখানো হয়েছে। পরেরটি চেষ্টা করো।")}
            </p>
          )}
          {practice && results ? (
            <button
              className="primary"
              type="button"
              disabled={!!busy}
              onClick={() => reset(true, (exercise + 1) % tool.exercises.length)}
            >
              {exercise === tool.exercises.length - 1
                ? t("Practice again", "আবার শুরু করো")
                : t("Next problem", "পরের প্রশ্ন")}
              <ArrowRight />
            </button>
          ) : (
            <button className="primary" type="submit" disabled={!!busy}>
              {busy === "solve" ? "…" : practice ? t("Check answer", "উত্তর যাচাই") : t("Calculate", "হিসাব করো")}
              <ArrowRight />
            </button>
          )}
          {practice && !results && (
            <div className="hints">
              <button type="button" className="plain" aria-pressed={hint} onClick={() => setHint(!hint)}>
                <Lightbulb />
                {hint ? t("Hide hint", "ইঙ্গিত লুকাও") : t("Hint", "ইঙ্গিত")}
              </button>
              <button type="button" className="plain" disabled={!!busy} onClick={() => run("solve", true)}>
                {t("Show solution", "সমাধান দেখাও")}
              </button>
            </div>
          )}
        </form>
        <div className="panel output">
          <div className="total" aria-live="polite">
            <span>
              {results ? t("Result", "ফলাফল") : t("Find", "নির্ণয় করো")} · {last[lang]}
            </span>
            <div>
              <strong>{results?.at(-1)?.value ?? "—"}</strong> {unit}
            </div>
          </div>
          <div className="steps">
            <h3>
              <BookOpen />
              {t("Step by step", "ধাপে ধাপে হিসাব")}
            </h3>
            {practice && !results && !hint ? (
              <p>
                {t(
                  "Try the problem first. Use a hint to see the formulas without the answer.",
                  "আগে নিজে চেষ্টা করো। ইঙ্গিত চাপলে উত্তর ছাড়া সূত্রগুলো দেখতে পাবে।",
                )}
              </p>
            ) : (
              <>
                {tool.steps.map((step, i) => {
                  const r = results?.[i];
                  return (
                    <div key={i} className="step">
                      <b>{letters[tool.inputs.length + i]}</b>
                      <div>
                        <h4>{step[lang]}</h4>
                        <code>{pretty(step[3])}</code>
                        {r && (
                          <div className="working">
                            {pretty(r.working)} ≈{" "}
                            <strong>
                              {r.value} {step[2]}
                            </strong>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
                <small>
                  {usesCeil && t("ceil rounds up. ", "ceil পরের পূর্ণসংখ্যা নেয়। ")}
                  {usesFloor && t("floor rounds down. ", "floor নিচের পূর্ণসংখ্যা নেয়। ")}
                  {t("Keep full precision until the final step.", "শেষ ধাপের আগে দশমিক কমিও না।")}
                </small>
              </>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}

function Hub() {
  const [lang, setLang] = useState<Lang>(0);
  const [tools, setTools] = useState<Tool[]>([]);
  const [slug, setSlug] = useState(current);
  const [menu, setMenu] = useState(false);
  const [failed, setFailed] = useState(false);
  const tool = tools.find((t) => t.slug === slug) ?? tools[0];
  useEffect(() => {
    const onChange = () => {
      setSlug(current());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    fetch(endpoint, { credentials: "omit" })
      .then(async (r) => {
        if (!r.ok) throw Error();
        setTools(await r.json());
      })
      .catch(() => setFailed(true));
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang ? "bn" : "en";
    if (tool) document.title = tool.title[lang] + " · Textile Calculator Hub · MerchPilot Lab";
  }, [tool, lang]);
  return (
    <>
      <header>
        <div className="wrap top">
          <a className="brand" href="/lab/">
            <img width="31" height="31" src="/mark.svg" alt="" />
            MerchPilot Lab
          </a>
          <a className="return" href="/lab/library/">
            {lang ? "টেক্সটাইল লাইব্রেরি" : "Knowledge Library"}
          </a>
          <a className="return" href="/lab/">
            <ArrowLeft />
            {lang ? "ল্যাবে ফিরুন" : "Back to Lab"}
          </a>
          <div role="group" className="switch language" aria-label="Language">
            <button lang="en" aria-pressed={!lang} onClick={() => setLang(0)}>
              EN
            </button>
            <button lang="bn" aria-pressed={!!lang} onClick={() => setLang(1)}>
              বাংলা
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="heading">
          <h1>{lang ? "টেক্সটাইল ক্যালকুলেটর হাব" : "Textile Calculator Hub"}</h1>
          {tool && (
            <span>
              {tools.length} {lang ? "টি হিসাব" : "calculators"}
            </span>
          )}
        </div>
        {tool ? (
          <div className="layout">
            <button className="browse" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              {menu ? <X /> : <Menu />}
              {lang ? "সব হিসাব দেখো" : "Browse calculators"}
              <ChevronDown />
            </button>
            <div className={menu ? "sidebar expanded" : "sidebar"}>
              <Directory tools={tools} tool={tool} lang={lang} close={() => setMenu(false)} />
            </div>
            <Sheet key={tool.slug} tool={tool} lang={lang} />
          </div>
        ) : failed ? (
          <p role="alert">
            {lang ? "লোড করা যায়নি।" : "Unable to load calculators."}{" "}
            <a href="/lab/calculators/">{lang ? "আবার চেষ্টা করো" : "Retry"}</a>
          </p>
        ) : (
          <p role="status">{lang ? "লোড হচ্ছে…" : "Loading calculators…"}</p>
        )}
      </main>
    </>
  );
}

createRoot(document.getElementById("hub")!).render(<Hub />);

import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  ArrowUpRight,
  Bookmark,
  BookOpen,
  Calculator,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Columns2,
  Droplets,
  Layers,
  ListFilter,
  Palette,
  ScanSearch,
  Scissors,
  Search,
  X,
} from "lucide-react";
import {
  byTopic,
  catalog,
  groups,
  normalize,
  searchable,
  sections,
  timeCard,
  type Card,
  type Section,
  type StyleCard,
} from "./library-data";
import "./lab.css";
import "./lab-library.css";

const icons = {
  fabrics: Layers,
  printing: Palette,
  washes: Droplets,
  trims: Scissors,
  smv: Clock3,
  defects: ScanSearch,
};
const references: Record<Section, [string, string][]> = {
  fabrics: [
    ["CottonWorks · Knit structures", "https://cottonworks.com/learning-hub/knitting/single-and-double-knits/"],
    ["CottonWorks · Weaves", "https://cottonworks.com/learning-hub/weaving/basic-woven-fabric-designs/"],
  ],
  printing: [
    [
      "CottonWorks · Print methods",
      "https://cottonworks.com/learning-hub/printing/cotton-printing-types-and-techniques/",
    ],
  ],
  washes: [["CottonWorks · Denim finishing", "https://cottonworks.com/learning-hub/denim/denim-finishing/"]],
  trims: [["Coats · Sewing problems", "https://www.coats.com/en/info-hub/solving-your-sewing-problems/"]],
  smv: [["ILO · Standard minutes, p. 33", "https://www.ilo.org/media/420056/download#page=33"]],
  defects: [
    ["Coats · Sewing problems", "https://www.coats.com/en/info-hub/solving-your-sewing-problems/"],
    ["CottonWorks · Fabric fault example", "https://cottonworks.com/defect/0173/"],
  ],
};
const savedKey = "merchpilot.lab.library.saved.v1";
const batchSize = 12;
function readSaved(): string[] {
  try {
    const list = JSON.parse(localStorage.getItem(savedKey) ?? "[]");
    return Array.isArray(list) ? [...new Set(list.filter((id) => typeof id === "string"))] : [];
  } catch {
    return [];
  }
}
function route() {
  const [key, id] = location.hash.slice(1).split("/");
  return { section: groups.find((k) => k === key) ?? "fabrics", id };
}
function Swatch({ card }: { card: Card }) {
  const i = card.tile!;
  return (
    <div className="swatch" role="img" aria-label={card.name + " · AI illustration of the structure"}>
      <span
        style={{
          backgroundPosition:
            (((i % 4) * 104 + 2) / 316) * 100 + "% " + ((Math.floor(i / 4) * 104 + 2) / 316) * 100 + "%",
        }}
      />
    </div>
  );
}
function Reading({ section }: { section: Section }) {
  return (
    <div className="reading">
      <strong>
        <BookOpen /> Further reading
      </strong>
      {references[section].map(([label, url]) => (
        <a key={url} href={url} target="_blank" rel="noreferrer">
          {label}
          <ArrowUpRight />
        </a>
      ))}
    </div>
  );
}

function Detail({
  section,
  items,
  close,
  investigate,
}: {
  section: Section;
  items: Card[];
  close: () => void;
  investigate: (name: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const isCompare = items.length > 1;
  const first = items[0];
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  const tool = section === "defects" && first.group !== "Sewing" ? "four-point" : sections[section].tool;
  return (
    <dialog
      ref={dialog}
      className={isCompare ? "comparison" : ""}
      aria-labelledby="record-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === dialog.current) close();
      }}
    >
      <div>
        <header>
          <div>
            <small>
              {sections[section].title} · {isCompare ? "Comparison" : first.id}
            </small>
            <h2 id="record-title">{isCompare ? "Compare references" : first.name}</h2>
          </div>
          <button className="icon" aria-label="Close details" onClick={close}>
            <X />
          </button>
        </header>
        <div className="record-body">
          {isCompare ? (
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Comparison table">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Reference</th>
                    {items.map((c) => (
                      <th key={c.id} scope="col">
                        {c.tile !== undefined && <Swatch card={c} />} {c.name}
                        <span>{c.variant}</span>
                        {c.id}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Object.keys(first.facts).map((key) => (
                    <tr key={key}>
                      <th scope="row">{key}</th>
                      {items.map((c) => (
                        <td key={c.id}>{c.facts[key]}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <>
              <p className="variant">
                {first.variant} · {first.group}
              </p>
              {first.tile !== undefined && <Swatch card={first} />}
              <dl>
                {Object.entries(first.facts).map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </>
          )}
          {section === "fabrics" && (
            <p className="note">
              AI illustrations show the general structure only. Prices and specifications are fictional examples
              for practice. Request a supplier swatch and current quote before buying.
            </p>
          )}
          <div className="actions">
            {!isCompare && first.issue && (
              <button className="lab-primary" onClick={() => investigate(first.issue!)}>
                <ScanSearch /> Inspect {first.issue}
              </button>
            )}
            {!isCompare && first.template && (
              <a className="lab-primary" href={"/lab/studio/?template=" + encodeURIComponent(first.template)}>
                Open in Costing Studio <ArrowRight />
              </a>
            )}
            <a href={"/lab/calculators/#" + tool}>
              <Calculator /> Related calculator
            </a>
            {!isCompare && first.tile !== undefined && (
              <a href={"/lab/market/?fabric=" + encodeURIComponent(first.id)}>Track fabric prices <ArrowRight /></a>
            )}
          </div>
          <Reading section={section} />
        </div>
      </div>
    </dialog>
  );
}

function Library() {
  const [{ section, id }, setRoute] = useState(route);
  const [styles, setStyles] = useState<Card[]>([]);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState("");
  const [type, setType] = useState("");
  const [material, setMaterial] = useState("");
  const [weight, setWeight] = useState("");
  const [sort, setSort] = useState("");
  const [saved, setSaved] = useState(readSaved);
  const [onlySaved, setOnlySaved] = useState(false);
  const [storageWarning, setStorageWarning] = useState(false);
  const [selection, setSelection] = useState<Card[]>([]);
  const [comparing, setComparing] = useState(false);
  const [page, setPage] = useState(1);
  const results = useRef<HTMLDivElement>(null);
  const data = { ...catalog, smv: styles };
  const cards = data[section],
    info = sections[section],
    Icon = icons[section];
  const record = id ? cards.find((c) => c.id === id) : undefined;
  const loading = section === "smv" && !styles.length;
  useEffect(() => {
    const abort = new AbortController();
    setFailed(false);
    fetch("/api/lab/studio", { credentials: "omit", signal: abort.signal })
      .then(async (res) => {
        if (!res.ok) throw Error();
        const list: StyleCard[] = await res.json();
        if (!list.length) throw Error();
        if (!abort.signal.aborted) setStyles(byTopic(list.map(timeCard)));
      })
      .catch(() => {
        if (!abort.signal.aborted) setFailed(true);
      });
    return () => abort.abort();
  }, [attempt]);
  function reset() {
    setPage(1);
    setGroup("");
    setQuery("");
    setMaterial("");
    setWeight("");
    setType("");
    setSort("");
    setOnlySaved(false);
  }
  useEffect(() => {
    const sync = () => {
      const next = route();
      if (next.section !== section) {
        reset();
        setSelection([]);
        setComparing(false);
      }
      setRoute(next);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, [section]);
  function changeSection(key: Section, focus = "") {
    reset();
    setSelection([]);
    setComparing(false);
    setType(focus);
    history.pushState(null, "", "#" + key);
    setRoute({ section: key, id: "" });
    if (focus) results.current?.scrollIntoView({ block: "start" });
  }
  function close() {
    if (comparing) {
      setComparing(false);
      return;
    }
    history.replaceState(null, "", "#" + section);
    setRoute(route());
  }
  function toggleSaved(card: Card) {
    const next = saved.includes(card.id) ? saved.filter((i) => i !== card.id) : [...saved, card.id];
    try {
      localStorage.setItem(savedKey, JSON.stringify(next));
    } catch {
      setStorageWarning(true);
    }
    setSaved(next);
  }
  function turn(n: number) {
    setPage(n);
    results.current?.scrollIntoView({ block: "start" });
    results.current?.focus({ preventScroll: true });
  }
  const index = useMemo(() => cards.map((c) => ({ c, text: searchable(c) })), [cards]);
  const words = normalize(query.trim()).split(/\s+/);
  const code = query.trim().toUpperCase();
  const exact = code && cards.find((c) => c.id === code || c.template === code);
  const matches = index
    .filter(
      ({ c, text }) =>
        (!onlySaved || saved.includes(c.id)) &&
        (!group || c.group === group) &&
        (!type || c.name === type) &&
        (!material || c.material === material) &&
        (!weight || String(c.gsm) === weight) &&
        (exact ? c === exact : words.every((word) => text.includes(word))),
    )
    .map(({ c }) => c);
  if (sort === "alpha") matches.sort((a, b) => a.name.localeCompare(b.name));
  if (sort === "gsm") matches.sort((a, b) => a.gsm! - b.gsm!);
  const pages = Math.ceil(matches.length / batchSize);
  const current = Math.max(1, Math.min(page, pages));
  const visible = matches.slice((current - 1) * batchSize, current * batchSize);
  const picked = cards.filter((c) => saved.includes(c.id)).length;
  const names = Array.from(new Set(cards.filter((c) => !group || c.group === group).map((c) => c.name))).sort();
  const active = !!(group || type || material || weight || query || onlySaved || sort);
  const count = new Set(cards.map((c) => c.name)).size;
  return (
    <>
      <header className="bar">
        <div className="frame">
          <a href="/lab/" className="lab-mark">
            <img src="/mark.svg" width="32" height="32" alt="" /> MerchPilot Lab
          </a>
          <nav aria-label="Lab tools">
            <a href="/lab/career/">Career Lab</a>
            <a href="/lab/calculators/">Calculator Hub</a>
            <a href="/lab/studio/">Costing Studio</a>
          </nav>
        </div>
      </header>
      <main className="frame">
        <div className="heading">
          <div>
            <h1>Textile Knowledge Library</h1>
            <p>Explore materials, compare specifications and check quality issues.</p>
          </div>
          <button
            className="saved"
            aria-pressed={onlySaved}
            onClick={() => {
              setOnlySaved(!onlySaved);
              setPage(1);
            }}
          >
            <Bookmark fill={onlySaved ? "currentColor" : "none"} /> Saved in {info.title} <span>{picked}</span>
          </button>
        </div>
        <nav className="sections" aria-label="Reference sections">
          {groups.map((key) => {
            const Symbol = icons[key];
            return (
              <button key={key} aria-pressed={section === key} onClick={() => changeSection(key)}>
                <Symbol />
                {sections[key].title} <span>{data[key].length || "–"}</span>
              </button>
            );
          })}
        </nav>
        <div className="tools">
          <label className="search">
            <Search />
            <input
              type="search"
              placeholder={
                "Search " + info.title.toLowerCase() + (section === "fabrics" ? " by name, GSM or use…" : "…")
              }
              value={query}
              maxLength={100}
              aria-label="Search references"
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
            />
          </label>
          <select
            aria-label="Category"
            value={group}
            onChange={(e) => {
              setGroup(e.target.value);
              setType("");
              setPage(1);
            }}
          >
            <option value="">All categories</option>
            {Array.from(new Set(cards.map((c) => c.group))).map((key) => (
              <option key={key}>{key}</option>
            ))}
          </select>
          <select
            aria-label="Reference type"
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All {info.field}s</option>
            {names.map((key) => (
              <option key={key}>{key}</option>
            ))}
          </select>
          {section === "fabrics" && (
            <>
              <select
                aria-label="Material"
                value={material}
                onChange={(e) => {
                  setMaterial(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All materials</option>
                {Array.from(new Set(cards.map((c) => c.material))).map((key) => (
                  <option key={key}>{key}</option>
                ))}
              </select>
              <select
                aria-label="Weight"
                value={weight}
                onChange={(e) => {
                  setWeight(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All GSM</option>
                {Array.from(new Set(cards.map((c) => c.gsm!)))
                  .sort((a, b) => a - b)
                  .map((key) => (
                    <option key={key} value={key}>
                      {key} GSM
                    </option>
                  ))}
              </select>
            </>
          )}
        </div>
        {storageWarning && <p role="alert">Browser storage is blocked. Saved items will last until you reload.</p>}
        {loading ? (
          failed ? (
            <p role="alert">
              Could not load Studio estimates. <button onClick={() => setAttempt((n) => n + 1)}>Try again</button>
            </p>
          ) : (
            <p role="status">Loading Studio estimates…</p>
          )
        ) : (
          <>
            {id && !record && (
              <p role="alert">
                This reference is unavailable. <button onClick={close}>Dismiss</button>
              </p>
            )}
            <div className="results" ref={results} tabIndex={-1}>
              <div>
                <strong aria-live="polite">
                  {matches.length} {info.label}
                </strong>
                <span>
                  {count} {info.field}s in library
                </span>
                {active && (
                  <button className="link" onClick={reset}>
                    <X />
                    Reset
                  </button>
                )}
              </div>
              <label className="sort">
                <ListFilter />
                <select
                  aria-label="Sort references"
                  value={sort}
                  onChange={(e) => {
                    setSort(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="">Library order</option>
                  <option value="alpha">Name A–Z</option>
                  {section === "fabrics" && <option value="gsm">Lightest first</option>}
                </select>
              </label>
            </div>
            {section === "fabrics" && (
              <p className="disclosure">AI swatches illustrate each construction. Prices are training examples.</p>
            )}
            {visible.length === 0 ? (
              <div className="empty">
                <Icon />
                <h2>{onlySaved && !picked ? "No saved references here yet" : "No matches"}</h2>
                <p>
                  {onlySaved && !picked
                    ? "Use the bookmark on a reference to save it in this browser."
                    : "Change your search or clear the filters."}
                </p>
                <button onClick={reset}>View all {info.title.toLowerCase()}</button>
              </div>
            ) : (
              <div className={"cards " + section}>
                {visible.map((c) => {
                  const pinned = saved.includes(c.id),
                    checked = selection.includes(c);
                  return (
                    <article key={c.id}>
                      <a
                        href={"#" + section + "/" + c.id}
                        className="open"
                        aria-label={c.name + " · " + c.variant}
                      >
                        {c.tile !== undefined ? (
                          <Swatch card={c} />
                        ) : (
                          <div className="marker">
                            <Icon /> {c.group}
                          </div>
                        )}
                        <div className="caption">
                          {c.tile !== undefined && <small>{c.group}</small>}
                          <h2>
                            {c.name}
                            <ChevronRight />
                          </h2>
                          <div className="spec">{c.variant}</div>
                          <p>{c.summary}</p>
                        </div>
                      </a>
                      <button
                        className="pin icon"
                        title={pinned ? "Remove bookmark" : "Save in this browser"}
                        aria-label={"Bookmark " + c.id}
                        aria-pressed={pinned}
                        onClick={() => toggleSaved(c)}
                      >
                        <Bookmark fill={pinned ? "currentColor" : "none"} />
                      </button>
                      <footer>
                        <label>
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={selection.length >= 3 && !checked}
                            onChange={() =>
                              setSelection(checked ? selection.filter((o) => o !== c) : [...selection, c])
                            }
                          />
                          Compare
                        </label>
                        <span>{c.id}</span>
                      </footer>
                    </article>
                  );
                })}
              </div>
            )}
            {pages > 1 && (
              <div className="pager">
                <button aria-label="Previous page" disabled={current === 1} onClick={() => turn(current - 1)}>
                  <ChevronLeft />
                </button>
                <span>
                  Page {current} of {pages}
                </span>
                <button aria-label="Next page" disabled={current === pages} onClick={() => turn(current + 1)}>
                  <ChevronRight />
                </button>
              </div>
            )}
            <section className="guide">
              <h2>
                <BookOpen /> How to use these references
              </h2>
              <p>{info.guide}</p>
              <p lang="bn">{info.bn}</p>
              <p>Bookmarks stay in this browser. Anyone using this browser profile can see them.</p>
              <Reading section={section} />
            </section>
          </>
        )}
        {selection.length > 0 && (
          <div className="tray">
            <span>
              <Check /> {selection.length} of 3 selected
            </span>
            <button onClick={() => setSelection([])}>Clear</button>
            <button className="lab-primary" disabled={selection.length < 2} onClick={() => setComparing(true)}>
              <Columns2 />
              Compare {selection.length}
            </button>
          </div>
        )}
        {(comparing || record) && (
          <Detail
            section={section}
            items={comparing ? selection : [record!]}
            close={close}
            investigate={(name) => changeSection("defects", name)}
          />
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("library")!).render(<Library />);

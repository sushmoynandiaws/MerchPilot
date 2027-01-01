import { useState, useEffect, useRef } from "react";
import { FileDown, Printer, Upload, Check, FileText, Lightbulb, Trash2 } from "lucide-react";
import { roles, skills, situations, type Role } from "./career-roles";
import { readFile, downloadCV } from "./career-files";
import { useAction } from "./lab-learning";

const fields = {
  name: "Full name",
  email: "Email",
  phone: "Phone",
  location: "Location",
  link: "Portfolio or LinkedIn",
  profile: "Profile",
  skills: "Skills",
  education: "Education",
  projects: "Projects",
  work: "Experience",
  training: "Training",
};
type Key = keyof typeof fields;
const blank = {
  name: "",
  email: "",
  phone: "",
  location: "",
  link: "",
  profile: "",
  skills: "",
  education: "",
  projects: "",
  work: "",
  training: "",
};
type Draft = typeof blank;
const sections: Key[] = ["profile", "skills", "education", "projects", "work", "training"];
const heading: Record<string, Key> = {
  profile: "profile",
  summary: "profile",
  "professional summary": "profile",
  "career objective": "profile",
  objective: "profile",
  education: "education",
  "academic qualifications": "education",
  experience: "work",
  "professional experience": "work",
  "work experience": "work",
  projects: "projects",
  "academic projects": "projects",
  skills: "skills",
  "technical skills": "skills",
  training: "training",
  certifications: "training",
};
const key = "merchpilot.career.cv.v1";
const max = (id: Key) => (sections.includes(id) ? 2800 : id === "name" ? 100 : 150);

export function parseCV(raw: string) {
  const data = { ...blank };
  let section: Key | undefined;
  let target: Role | undefined;
  for (const line of raw
    .split(/[\n\r\f]/)
    .map((v) => v.trim())
    .filter(Boolean)) {
    const h = line.toLowerCase().replace(/:$/, "");
    if (Object.hasOwn(heading, h)) {
      section = heading[h];
      continue;
    }
    if (section) {
      data[section] += (data[section] ? "\n" : "") + line;
      continue;
    }
    const email = line.match(/[^\s|@]+@[^\s|@]+\.[^\s|@]+/);
    if (email) {
      data.email = email[0];
      const parts = line.split("|").map((p) => p.trim());
      for (const part of parts.slice(1)) {
        if (/^\+?[\d ()-]{7,}$/.test(part)) data.phone = part;
        else data.location = part;
      }
      continue;
    }
    if (/^(https?:|www\.)/i.test(line)) data.link = line;
    else if (/^\+?[\d ()-]{7,}$/.test(line)) data.phone = line;
    else if (!data.name) data.name = line;
    else if (roles.some((r) => r === line)) target = roles.find((r) => r === line);
  }
  return { data, target };
}

export function CVBuilder({ role, setRole }: { role: Role; setRole: (r: Role) => void }) {
  const [cv, setCV] = useState(blank);
  const [layout, setLayout] = useState("graduate");
  const [notice, setNotice] = useState("");
  const [imported, setImported] = useState("");
  const [unsaved, setUnsaved] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const { run, pending, error } = useAction();
  const order: Key[] =
    layout === "graduate" ? sections : ["profile", "skills", "work", "projects", "education", "training"];
  const example: Draft = {
    ...blank,
    name: "Taylor Sample",
    email: "taylor@example.com",
    location: "Dhaka, Bangladesh",
    profile:
      "Entry-level " +
      role +
      " candidate with project experience in apparel operations and spreadsheet reporting.",
    skills: skills[role].join(", "),
    education: "BSc · Example University · 2027",
    projects:
      "Apparel operations simulation · 2027\nReviewed 12 sample records and documented 3 discrepancies for a supervisor.\nPractice case — " +
      situations[role][0][0] +
      ". " +
      situations[role][0][1],
    training: "Merchandising practice · Fictional training example",
  };
  const ready = Boolean(
    cv.name.trim() &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cv.email) &&
    [cv.education, cv.work, cv.projects].some((v) => v.trim()),
  );
  const checks: [boolean, string][] = [
    [!!cv.name.trim() && !!cv.email.trim(), "Add your name and a professional email."],
    [!!cv.education.trim() || !!cv.work.trim(), "Include education or employment with dates."],
    [!!cv.skills.trim(), "List relevant tools you can demonstrate."],
    [
      /\d/.test((cv.work + " " + cv.projects).replace(/\b(?:19|20)\d{2}\b/g, "")),
      "Show a measurable result in a project or work example.",
    ],
    [cv.profile.length > 30 && cv.profile.length < 460, "Write a focused summary of 31–459 characters."],
    [
      !/@example\.com|fictional training example/i.test(Object.values(cv).join(" ")),
      "Replace the fictional information before applying.",
    ],
  ];
  useEffect(() => {
    if (!unsaved) return;
    const warn = (ev: BeforeUnloadEvent) => {
      ev.preventDefault();
      ev.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);
  function replace(next: Draft, label: string) {
    if (Object.values(cv).some(Boolean) && !confirm("Replace the current CV fields?")) return false;
    setCV(next);
    setUnsaved(true);
    setNotice(label);
    return true;
  }
  function draft(action: "save" | "load" | "clear") {
    try {
      if (action === "save") {
        localStorage.setItem(key, JSON.stringify({ cv, role, layout }));
        setUnsaved(false);
        setNotice("Draft saved in this browser profile.");
      }
      if (action === "load") {
        const d = JSON.parse(localStorage.getItem(key) ?? "null");
        if (!d) {
          setNotice("No draft saved in this browser.");
          return;
        }
        if (
          !roles.includes(d.role) ||
          !["graduate", "professional"].includes(d.layout) ||
          !(Object.keys(blank) as Key[]).every((k) => typeof d.cv[k] === "string" && d.cv[k].length <= max(k))
        )
          throw Error();
        if (replace(d.cv, "Saved draft restored.")) {
          setLayout(d.layout);
          setRole(d.role);
          setUnsaved(false);
        }
      }
      if (action === "clear" && confirm("Remove the CV, imported text and saved draft from this browser?")) {
        localStorage.removeItem(key);
        setCV(blank);
        setNotice("CV cleared.");
        setImported("");
        setUnsaved(false);
      }
    } catch {
      setNotice("Browser storage is unavailable or the draft is invalid.");
    }
  }
  function exportFile(kind: "pdf" | "docx" | "print") {
    if (!form.current?.reportValidity()) return;
    if (!ready) {
      setNotice("Add valid contact details and education, experience or a project.");
      return;
    }
    if (kind === "print") {
      window.print();
      return;
    }
    void run(() => downloadCV(kind, { ...cv, role, layout }));
  }
  return (
    <>
      <div className="row section-heading">
        <div>
          <h2>CV builder</h2>
          <p>Write an editable, single-column CV for an apparel role.</p>
        </div>
        <div className="row">
          <button onClick={() => replace(example, "Example loaded. Replace all fictional details with your own.")}>
            Use example
          </button>
          <label className="file">
            <Upload />
            Import CV
            <input
              type="file"
              aria-label="Import CV"
              accept=".docx,.pdf"
              disabled={pending}
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (!f) return;
                void run(async () => {
                  setImported((await readFile<{ text: string }>(f, "/import")).text);
                  setNotice("");
                });
              }}
            />
          </label>
        </div>
      </div>
      <p className="fine">
        Text PDF or DOCX up to 1 MB. Import and document downloads use the Lab server in memory. Print and editing
        stay in this tab.
      </p>
      {imported && (
        <div className="panel">
          <h3>Review imported text</h3>
          <p>Check headings and contact details. Unrecognised text stays here for manual copying.</p>
          <textarea
            aria-label="Extracted CV"
            rows={7}
            value={imported}
            onChange={(e) => setImported(e.target.value)}
          />
          <div className="row">
            <button
              className="primary"
              onClick={() => {
                const proposal = parseCV(imported);
                if ((Object.keys(blank) as Key[]).some((k) => proposal.data[k].length > max(k))) {
                  setNotice("Shorten the extracted sections before filling the form.");
                  return;
                }
                if (
                  replace(
                    proposal.data,
                    "Review every imported field and copy any missing details from the text above.",
                  ) &&
                  proposal.target
                )
                  setRole(proposal.target);
              }}
            >
              Fill recognised fields
            </button>
            <button onClick={() => setImported("")}>Dismiss text</button>
          </div>
        </div>
      )}
      {notice && (
        <p role="status" className="info">
          {notice}
        </p>
      )}
      <div className="cv-grid">
        <form className="panel" ref={form} onSubmit={(e) => e.preventDefault()}>
          <div className="two">
            <label>
              Target role
              <select
                value={role}
                onChange={(e) => {
                  setRole(e.target.value as Role);
                  setUnsaved(true);
                }}
              >
                {roles.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            <label>
              Section order
              <select
                value={layout}
                onChange={(e) => {
                  setLayout(e.target.value);
                  setUnsaved(true);
                }}
              >
                <option value="graduate">Graduate</option>
                <option value="professional">Experienced</option>
              </select>
            </label>
            {(Object.keys(fields) as Key[]).map((k) => {
              const props = {
                value: cv[k],
                maxLength: max(k),
                onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
                  setCV((prev) => ({ ...prev, [k]: e.target.value }));
                  setUnsaved(true);
                  setNotice("");
                },
              };
              return (
                <label key={k} className={k === "link" || sections.includes(k) ? "wide" : ""}>
                  {fields[k]}
                  {k === "name" || k === "email" ? " *" : ""}
                  {sections.includes(k) ? (
                    <textarea
                      {...props}
                      rows={k === "skills" ? 2 : 3}
                      placeholder={
                        k === "skills"
                          ? skills[role].join(", ")
                          : k === "projects"
                            ? "What did you do? Include an outcome."
                            : undefined
                      }
                    />
                  ) : (
                    <input
                      {...props}
                      required={k === "name" || k === "email"}
                      type={k === "email" ? "email" : "text"}
                    />
                  )}
                </label>
              );
            })}
          </div>
          <p className="fine">
            Optional local storage is visible to anyone using this browser profile. Avoid saving on a shared
            computer.
          </p>
          <div className="row">
            <button type="button" onClick={() => draft("save")}>
              Save draft
            </button>
            <button type="button" onClick={() => draft("load")}>
              Restore
            </button>
            <button type="button" onClick={() => draft("clear")}>
              <Trash2 />
              Clear CV
            </button>
          </div>
        </form>
        <div className="cv-side">
          <div className="row exports">
            <button className="primary" disabled={pending} onClick={() => exportFile("pdf")}>
              <FileDown />
              PDF
            </button>
            <button disabled={pending} onClick={() => exportFile("docx")}>
              <FileText />
              Word
            </button>
            <button onClick={() => exportFile("print")}>
              <Printer />
              Print / Save PDF
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
          <article className="resume">
            <h2>{cv.name || "Your name"}</h2>
            <strong>{role}</strong>
            <p>{[cv.email, cv.phone, cv.location].filter(Boolean).join("  |  ") || "Email · Phone · Location"}</p>
            <p>{cv.link}</p>
            {order.map((k) =>
              cv[k].trim() ? (
                <section key={k}>
                  <h3>{fields[k]}</h3>
                  <p>{cv[k]}</p>
                </section>
              ) : null,
            )}
            {!order.some((k) => cv[k]) && (
              <div className="placeholder">
                Your sections will appear here as you write. Try the example for {role}.
              </div>
            )}
          </article>
          <aside className="panel tips">
            <h3>
              <Lightbulb /> CV review · {checks.filter((c) => c[0]).length}/{checks.length}
            </h3>
            {checks.some((c) => !c[0]) ? (
              checks.filter((c) => !c[0]).map(([, msg]) => <p key={msg}>{msg}</p>)
            ) : (
              <p>
                <Check /> Basic checks complete. Verify every claim before applying.
              </p>
            )}
            <p className="fine">
              Use only skills you can explain. Suggested topics for {role} include {skills[role].join(", ")}.
            </p>
          </aside>
        </div>
      </div>
    </>
  );
}

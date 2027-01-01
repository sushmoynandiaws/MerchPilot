import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { FileUser, MessagesSquare, BookOpenCheck, ClipboardCheck } from "lucide-react";
import { CVBuilder } from "./career-cv";
import { Bank, Mock } from "./career-practice";
import { Practical, PublicReport } from "./career-assessment";
import { roles, type Role } from "./career-roles";
import type { Question } from "./career-interview";
import "./lab.css";
import "./lab-career.css";

const tabs = [
  ["cv", "CV builder", FileUser],
  ["questions", "Question bank", BookOpenCheck],
  ["mock", "AI mock interview", MessagesSquare],
  ["practical", "Practical test", ClipboardCheck],
] as const;
type Tab = (typeof tabs)[number][0];
const current = () => tabs.find(([key]) => location.hash === "#" + key)?.[0] ?? "cv";

function Career() {
  const [view, setView] = useState<Tab>(current);
  const [visited, setVisited] = useState<Tab[]>([view]);
  const [role, setRole] = useState<Role>(roles[0]);
  const [seed, setSeed] = useState<{ q?: Question; key: number }>({ key: 0 });
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    function navigate() {
      const section = current();
      setView(section);
      setHash(location.hash);
      setVisited((previous) => (previous.includes(section) ? previous : [...previous, section]));
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  function practice(q: Question) {
    if (
      visited.includes("mock") &&
      !confirm("Start a new mock interview with this question? Any previous round will be cleared.")
    )
      return;
    setSeed((prev) => ({ q, key: prev.key + 1 }));
    location.hash = "mock";
  }
  return (
    <>
      <header className="top">
        <div className="container row split">
          <a className="lab-mark" href="/lab/">
            <img width="32" height="32" src="/mark.svg" alt="" />
            MerchPilot Lab
          </a>
          <nav>
            <a href="/lab/library/">Knowledge Library</a>
            <a href="/lab/studio/">Costing Studio</a>
            <a href="/lab/?learn">Learner account</a>
          </nav>
        </div>
      </header>
      <main className="container">
        {hash.startsWith("#report=") ? (
          <PublicReport key={hash} token={hash.slice(8)} />
        ) : (
          <>
            <div className="title">
              <h1>Career Lab</h1>
              <p>Prepare for a textile job with a focused CV, interview practice and a buyer order test.</p>
            </div>
            <nav aria-label="Career tools" className="tabs">
              {tabs.map(([key, label, Icon]) => (
                <a key={key} href={"#" + key} aria-current={view === key ? "page" : undefined}>
                  <Icon />
                  {label}
                </a>
              ))}
            </nav>
            <div hidden={view !== "cv"}>
              {visited.includes("cv") && <CVBuilder role={role} setRole={setRole} />}
            </div>
            <div hidden={view !== "questions"}>
              {visited.includes("questions") && <Bank practice={practice} />}
            </div>
            <div hidden={view !== "mock"}>
              {visited.includes("mock") && <Mock key={seed.key} initial={seed.q} />}
            </div>
            <div hidden={view !== "practical"}>{visited.includes("practical") && <Practical />}</div>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("career")!).render(<Career />);

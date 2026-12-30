import { useEffect, useState } from "react";
import { formData, Heading, learn, useAction, when } from "./lab-learning";

const admin = "/api/admin/lab-institutes";
type Cohort = {
  id: number; name: string; institute: string; capacity: number; open: boolean; closed: boolean; ends_at: number;
};
type CohortReport = Cohort & {
  joined: number; invited: number; finished: number; tracks: { slug: string; title: string; completed: number }[];
};
type Access = { enrolled: (Cohort & { completed: string[] })[]; managed: Cohort[] };

export function InstituteLab() {
  const { run, pending, error } = useAction();
  const [access, setAccess] = useState<Access>();
  const refresh = async () => setAccess(await learn<Access>("/institute"));
  useEffect(() => { void run(refresh); }, []);
  return <main className="lab-wrap lab-practice">
    <Heading title="Institute cohorts">
      <a href="/lab/?learn">Learner workspace</a><a href="/lab/?track-learning">Expanded training</a>
    </Heading>
    {error && <p role="alert" className="lab-error">{error}</p>}
    <section className="lab-fields">
      <h2>Join an institute cohort</h2>
      <p>Coordinator-এর দেওয়া একবার ব্যবহারযোগ্য code দিয়ে যোগ দাও। Cohort report-এ শুধু কতজন activity শেষ করেছে তা দেখা যাবে।</p>
      <form onSubmit={event => {
        const data = formData(event);
        void run(async () => {
          await learn("/institute/join", { code: data.get("code"), share_completion: data.has("consent") });
          await refresh();
        });
      }}>
        <label className="lab-field lab-pilot-code">Institute invite code
          <input name="code" type="password" autoComplete="off" minLength={24} maxLength={24} required />
        </label>
        <label className="lab-consent"><input name="consent" type="checkbox" required /> Cohort-এর aggregate completion report-এ আমার progress যোগ করতে রাজি।</label>
        <button className="lab-primary" type="submit" disabled={pending}>Join institute cohort</button>
      </form>
    </section>
    {!!access?.enrolled.length && <section className="lab-fields">
      <h2>Your cohorts</h2>
      <ul className="lab-progress-list">{access.enrolled.map(row => <li key={row.id}>
        <strong>{row.institute} · {row.name}</strong>{" · "}{row.completed.length} activities complete · {row.open ? "Open" : "Closed"}
        <p><a href="/lab/?track-learning">Open cohort training</a> · Ends {when(row.ends_at)}</p>
      </li>)}</ul>
    </section>}
    {!!access?.managed.length && <Cohorts list={access.managed} />}
  </main>;
}

export function InstituteAdmin() {
  const { run, pending, error } = useAction();
  const [list, setList] = useState<Cohort[]>();
  const refresh = async () => setList(await learn<Cohort[]>(admin));
  useEffect(() => { void run(refresh); }, []);
  return <main className="lab-wrap lab-practice">
    <Heading title="Manage Lab institutes"><a href="/lab/?institutes">Institute workspace</a></Heading>
    {error && <p role="alert" className="lab-error">{error}</p>}
    {list ? <>
      <form className="lab-fields" onSubmit={event => {
        const form = event.currentTarget;
        const data = formData(event);
        void run(async () => {
          await learn(admin, { institute: data.get("institute"), name: data.get("name"), coordinator: data.get("coordinator"),
            capacity: Number(data.get("capacity")), days: Number(data.get("days")) });
          form.reset();
          await refresh();
        });
      }}>
        <h2>Create institute cohort</h2>
        <p>Institute coordinator-এর আগে একটি Lab learner account থাকা দরকার। Cohort-এ ছয়টি expanded training activity থাকবে।</p>
        <div className="lab-grid">
          <label className="lab-field">Institute name<input name="institute" minLength={2} maxLength={80} required /></label>
          <label className="lab-field">Cohort name<input name="name" minLength={2} maxLength={80} required /></label>
          <label className="lab-field">Coordinator Lab username<input name="coordinator" minLength={4} maxLength={32} required /></label>
          <label className="lab-field">Seat limit<input name="capacity" type="number" defaultValue={30} min={1} max={100} required /></label>
          <label className="lab-field">Enrollment and training days<input name="days" type="number" defaultValue={30} min={1} max={180} required /></label>
        </div>
        <div className="lab-actions"><button className="lab-primary" type="submit" disabled={pending}>Create institute cohort</button></div>
      </form>
      {!!list.length && <Cohorts list={list} platform />}
    </> : !pending && <a href="/?login">Sign in as Platform Manager</a>}
  </main>;
}

function Cohorts({ list, platform = false }: { list: Cohort[]; platform?: boolean }) {
  const [selected, setSelected] = useState<number>();
  const id = selected ?? list[0].id;
  return <section className="lab-fields">
    <h2>Cohort results</h2>
    <label className="lab-field lab-institute-select">Managed cohort
      <select value={id} onChange={event => setSelected(Number(event.target.value))}>
        {list.map(row => <option key={row.id} value={row.id}>{row.institute} · {row.name}</option>)}
      </select>
    </label>
    <Report key={id} id={id} platform={platform} />
  </section>;
}

function Report({ id, platform }: { id: number; platform: boolean }) {
  const { run, pending, error } = useAction();
  const [report, setReport] = useState<CohortReport>();
  const [codes, setCodes] = useState<string[]>([]);
  const base = (platform ? admin : "/institute") + "/" + id;
  const refresh = async () => setReport(await learn<CohortReport>(base + (platform ? "" : "/report")));
  useEffect(() => { void run(refresh); }, [base]);
  const remaining = report ? report.capacity - report.invited : 0;
  return <>
    {error && <p role="alert" className="lab-error">{error}</p>}
    {report && <>
      <p>{report.open ? "Open" : "Closed"} · Ends {when(report.ends_at)}</p>
      <p role="status">{report.joined} joined / {report.invited} invited · {report.finished} finished all activities</p>
      <p>শুধু cohort-এ যোগ দেওয়ার পর এবং cohort খোলা থাকা অবস্থায় শেষ করা activity এখানে গোনা হয়।</p>
      <div className="lab-actions">
        {report.open && remaining > 0 && <form className="lab-actions" onSubmit={event => {
          const data = formData(event);
          void run(async () => {
            const issued = await learn<{ codes: string[] }>(base + "/invites", { count: Number(data.get("count")) });
            setCodes(issued.codes);
            await refresh();
          });
        }}>
          <label className="lab-field">Invite count<input name="count" type="number" min={1} max={remaining} defaultValue={1} required /></label>
          <button type="submit" disabled={pending}>Generate institute invites</button>
        </form>}
        <button type="button" disabled={pending} onClick={() => void run(refresh)}>Refresh cohort results</button>
        {platform && report.open && <button type="button" disabled={pending} onClick={() => {
          if (!window.confirm("Close this cohort and stop recording group completions?")) return;
          void run(async () => { await learn(base + "/close", {}); setCodes([]); await refresh(); });
        }}>Close institute cohort</button>}
      </div>
      {!!codes.length && <label className="lab-field">New institute invite codes
        <textarea readOnly rows={Math.min(8, codes.length + 1)} value={codes.join("\n")} />
        <small>একটি code একজন learner-এর জন্য। পেজ ছাড়ার আগে copy করো।</small>
      </label>}
      <div className="lab-scroll"><table>
        <thead><tr><th>Activity</th><th>Completed learners</th></tr></thead>
        <tbody>{report.tracks.map(track => <tr key={track.slug}><th scope="row">{track.title}</th>
          <td>{track.completed} / {report.joined}</td>
        </tr>)}</tbody>
      </table></div>
    </>}
  </>;
}

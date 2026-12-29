import { useState, type FormEvent } from "react";
import type { Values } from "./data";

function label(worker: Values) {
  return worker.code + " Â· " + worker.name;
}

type Submit = (body: Values) => Promise<void>;

export function OperationRegister({ stage, states, order, line, style, allowed, approve, busy, save }: {
  stage: string; states: Values[]; order: number; line: number; style: string;
  allowed: boolean; approve: boolean; busy: boolean; save: Submit;
}) {
  const state = states.find(row => row.stage === stage);
  const latest = state?.latest;
  const approved = state?.approved;
  const [rows, setRows] = useState(() => (latest?.operations || []).map((op: Values, i: number) => ({
    code: op.code, name: op.name, machine: op.machine, smv: op.smv, key: i + 1,
  })) as Array<{code: string; name: string; machine: string; smv: string; key: number}>);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void save({
      kind: "Draft bulletin", order, line, stage, expected: latest?.id ?? null,
      operations: rows.map((_, i) => ({
        code: fields.get("code-" + i), name: fields.get("name-" + i),
        machine: fields.get("machine-" + i), smv: fields.get("smv-" + i),
      })),
    });
  };
  return <section className="card sheet stack">
    <h3>Operation bulletin Â· {style}</h3>
    {approved && <p>Approved revision {approved.revision} Â· {approved.operations.length} stations</p>}
    {latest && <p>{latest.status} revision {latest.revision} Â· {latest.by}</p>}
    {latest && !allowed && <ol>{latest.operations.map((op: Values) =>
      <li key={op.code}>{op.code} Â· {op.name} Â· {op.machine} Â· SMV {op.smv}</li>)}</ol>}
    {allowed && <form className="stack" onSubmit={submit}>
      {rows.map((op, i) => <fieldset className="row wrap-row" key={op.key}>
        <legend>Operation {i + 1}</legend>
        <label>Operation code {i + 1}<input name={"code-" + i} defaultValue={op.code} maxLength={32} required /></label>
        <label>Station name {i + 1}<input name={"name-" + i} defaultValue={op.name} maxLength={90} required /></label>
        <label>Machine {i + 1}<input name={"machine-" + i} defaultValue={op.machine} maxLength={90} required /></label>
        <label>Operation SMV {i + 1}<input name={"smv-" + i} defaultValue={op.smv} type="number"
          min="0.001" max={1440} step="0.001" required /></label>
        <button type="button" aria-label={"Move operation " + (i + 1) + " up"} disabled={!i}
          onClick={() => {
            const next = [...rows];
            [next[i - 1], next[i]] = [next[i], next[i - 1]];
            setRows(next);
          }}>Move up</button>
        <button type="button" onClick={() => setRows(rows.filter(row => row.key !== op.key))}>Remove operation {i + 1}</button>
      </fieldset>)}
      <div className="row">
        <button type="button" disabled={rows.length >= 40} onClick={() => setRows([...rows, {
          key: Math.max(0, ...rows.map(row => row.key)) + 1, name: "", code: "", machine: "", smv: "",
        }])}>Add operation</button>
        <button className="primary" disabled={busy || !rows.length}>Save bulletin draft</button>
      </div>
    </form>}
    {approve && latest?.status === "Draft" && <div>
      <button disabled={busy} onClick={() => void save({
        kind: "Approve bulletin", order, line, stage, expected: latest.id,
      })}>Approve bulletin</button>
    </div>}
  </section>;
}

export function SkillMatrix({ workers, skills, bulletins, allowed, busy, save }: {
  workers: Values[]; skills: Values[]; bulletins: Values[]; allowed: boolean; busy: boolean; save: Submit;
}) {
  const catalogue = Array.from(new Map<string, Values>(bulletins.flatMap(state =>
    (state.latest?.operations || []).map((op: Values) => [op.code + " / " + op.machine, op] as const)
  )).values());
  return <section className="card sheet stack">
    <h3>Operator skill matrix</h3>
    {allowed && <form className="row wrap-row" onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      void save({ kind: "Record operator skill", worker: Number(fields.get("worker")),
        code: fields.get("code"), machine: fields.get("machine"), level: fields.get("level"), evidence: fields.get("evidence") });
    }}>
      <label>Skill operator<select name="worker" required defaultValue="">
        <option value="">Select operator</option>
        {workers.map(worker => <option key={worker.id} value={worker.id}>{label(worker)}</option>)}
      </select></label>
      <label>Skill operation code<input name="code" list="skill-codes" maxLength={32} required /></label>
      <datalist id="skill-codes">{[...new Set(catalogue.map(op => op.code))].map(code => <option key={code} value={code} />)}</datalist>
      <label>Skill machine<input name="machine" list="skill-machines" maxLength={90} required /></label>
      <datalist id="skill-machines">{[...new Set(catalogue.map(op => op.machine))].map(machine => <option key={machine} value={machine} />)}</datalist>
      <label>Qualification<select name="level" defaultValue="Qualified">
        {["In training", "Qualified", "Trainer", "Revoked"].map(level => <option key={level}>{level}</option>)}
      </select></label>
      <label>Assessment evidence<input name="evidence" maxLength={90} required /></label>
      <button disabled={busy || !workers.length}>Save qualification</button>
    </form>}
    <div className="scroll"><table><thead><tr>
      <th>Operator</th><th>Operation</th><th>Machine</th><th>Qualification</th><th>Evidence</th>
    </tr></thead><tbody>{skills.map(skill => {
      const worker = workers.find(row => row.id === skill.worker);
      return <tr key={skill.id}><td>{worker ? label(worker) : skill.worker}</td>
        <td>{skill.code}</td><td>{skill.machine}</td><td>{skill.level}</td><td>{skill.evidence}</td></tr>;
    })}</tbody></table></div>
    {!skills.length && <p>No qualifications recorded for this factory.</p>}
  </section>;
}

export function ShiftStations({ stage, states, draft, workers, skills, manual }: {
  stage: string; states: Values[]; draft?: Values; workers: Values[]; skills: Values[]; manual: React.ReactNode;
}) {
  const versions = (states.find(state => state.stage === stage)?.versions || []) as Values[];
  const [id, setID] = useState(Number(draft ? draft.bulletin ?? 0 : versions[0]?.id ?? 0));
  const selected = versions.find(row => row.id === id);
  return <>
    {versions.length > 0 && <label>Shift operation bulletin<select name="bulletin" value={id}
      onChange={event => setID(Number(event.target.value))}>
      <option value={0}>Manual station plan</option>
      {versions.map(row => <option key={row.id} value={row.id}>Approved revision {row.revision}</option>)}
    </select></label>}
    {selected ? <fieldset className="stack" key={selected.id}>
      <legend>Qualified staffing</legend>
      {selected.operations.map((op: Values) => {
        const assigned = draft?.bulletin === selected.id ? draft?.staffing?.[op.code] || [] : [];
        const qualified = workers.filter(worker => skills.some(skill => skill.worker === worker.id
          && skill.code === op.code && String(skill.machine).toLowerCase() === String(op.machine).toLowerCase()
          && ["Qualified", "Trainer"].includes(skill.level)));
        return <label key={op.code}>{op.name} operators Â· {op.machine} Â· SMV {op.smv}
          <select multiple name={"staff/" + op.code} aria-label={op.name + " operators"}
            defaultValue={assigned.map(String)} required>
            {qualified.map(worker => <option key={worker.id} value={worker.id}>{label(worker)}</option>)}
          </select>
          {!qualified.length && <span>No qualified operators at this factory</span>}
        </label>;
      })}
    </fieldset> : manual}
  </>;
}

export function StationHandoff({ bundle, shifts, workers, blocked, busy, save }: {
  bundle: Values; shifts: Values[]; workers: Values[]; blocked: boolean; busy: boolean; save: Submit;
}) {
  const route = bundle.route;
  const options = shifts.filter(shift => shift.bulletin && (!route || route.bulletin === shift.bulletin));
  const [selected, choose] = useState(0);
  const shift = options.find(option => option.id === selected) ?? options[0];
  const index = route?.next_index ?? 0;
  const next = shift?.stations[index];
  if (!options.length && !route) return null;
  return <section className="stack">
    <h4>Station handoff</h4>
    {!shift ? <p>Choose a reporting month with a started shift using this bulletin revision.</p> :
      <form className="row wrap-row" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        void save(route ? {
          kind: "Complete station", barcode: bundle.barcode, shift: shift.id, code: next?.code,
          worker: Number(fields.get("worker")), completed_at: fields.get("completed_at") || null,
        } : { kind: "Release to stations", barcode: bundle.barcode, shift: shift.id });
      }}>
        <label>Station shift<select value={shift.id} onChange={event => choose(Number(event.target.value))}>
          {options.map(option => <option key={option.id} value={option.id}>{option.name} Â· {option.start.replace("T", " ")}</option>)}
        </select></label>
        {route && next && <>
          <label>Station operator for {next.name}<select key={shift.id + "/" + index} name="worker" required defaultValue="">
            <option value="">Select operator</option>
            {workers.filter(worker => next.workers.includes(worker.id)).map(worker =>
              <option key={worker.id} value={worker.id}>{label(worker)}</option>)}
          </select></label>
          <label>Station completion (Dhaka, optional)<input key={shift.id + "/" + index} name="completed_at"
            type="datetime-local" min={shift.start} max={shift.end} /></label>
        </>}
        {!route ? <button disabled={blocked || busy}>Release to stations</button> :
          next ? <button disabled={blocked || busy}>Complete {next.name}</button> :
            <p>All stations complete. Record {bundle.next} output below.</p>}
        {route && !index && route.origin === shift.id && <button type="button" disabled={busy}
          onClick={() => void save({ kind: "Cancel station release", barcode: bundle.barcode, shift: shift.id })}>
          Cancel station release
        </button>}
      </form>}
  </section>;
}

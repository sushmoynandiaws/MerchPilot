import { useState, type FormEvent } from "react";
import type { Values } from "./data";
import { ShiftStations } from "./industrial";

export const productionStages = ["Cutting", "Sewing", "Finishing", "Packing"];

export function ShiftPlanning({ plans, jobs, order, line, today, allowed, supervisor, closing, busy, save, states, workers, skills }: {
  plans: Values[];
  jobs: Values[];
  order: number;
  line: number;
  today: string;
  allowed: boolean;
  supervisor: boolean;
  closing: Record<number, Values>;
  busy: boolean;
  save: (data: Values) => Promise<void>;
  states: Values[];
  workers: Values[];
  skills: Values[];
}) {
  const [revision, edit] = useState(0);
  const [stage, setStage] = useState("Sewing");
  const draft = plans.find(plan => plan.id === revision);
  const lines = [...new Set(jobs.map(job => String(job.work_line)))];
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const bulletin = Number(fields.get("bulletin")) || null;
    const staffing = Object.fromEntries([...new Set([...fields.keys()].filter(key => key.startsWith("staff/")))]
      .map(key => [key.slice(6), fields.getAll(key).map(Number)]));
    void save({
      kind: "Plan shift", order, line, replace: draft?.id ?? null,
      work_line: fields.get("work_line"), stage: fields.get("stage"), name: fields.get("name"),
      start: fields.get("start"), end: fields.get("end"),
      break_minutes: Number(fields.get("break_minutes")),
      ...(bulletin ? { bulletin, staffing } : { operators: Number(fields.get("operators")), smv: fields.get("smv") }),
      target_efficiency: fields.get("target_efficiency"),
      break_start: fields.get("break_start") || null,
      stations: fields.getAll("station_name").map((name, index) => ({
        name, operators: Number(fields.getAll("station_operators")[index]),
        smv: fields.getAll("station_smv")[index],
      })),
    });
  };
  return <div className="stack">
    {allowed && <section className="card sheet stack">
      <h3>{draft ? "Revise shift plan" : "Plan a line shift"}</h3>
      {!lines.length ? <p>Assign work to a production line under Bundles before planning its shifts.</p> :
        <form key={draft ? "edit-" + draft.id : "new-" + (plans.at(-1)?.id ?? 0)} className="stack" onSubmit={submit}>
          <div className="inputs">
            <label>Production line<select name="work_line" defaultValue={draft?.work_line} required>
              {lines.map(name => <option key={name}>{name}</option>)}
            </select></label>
            <label>Operation<select name="stage" value={stage} onChange={event => setStage(event.target.value)}>
              {productionStages.map(stage => <option key={stage}>{stage}</option>)}
            </select></label>
            <label>Shift name<input name="name" defaultValue={draft?.name} required maxLength={90} /></label>
            <label>Shift start (Dhaka)<input name="start" type="datetime-local"
              defaultValue={draft?.start ?? today + "T08:00"} required /></label>
            <label>Shift end (Dhaka)<input name="end" type="datetime-local"
              defaultValue={draft?.end ?? today + "T17:00"} required /></label>
            <label>Break minutes<input name="break_minutes" type="number" min={0} max={1439}
              defaultValue={draft?.break_minutes ?? 60} required /></label>
            <label>Scheduled break start (Dhaka, optional)<input name="break_start" type="datetime-local"
              defaultValue={draft?.break_start ?? ""} /></label>

            <label>Target efficiency %<input name="target_efficiency" type="number" min="0.01" max="150" step="0.01"
              defaultValue={draft?.target_efficiency ?? 100} required /></label>
          </div>
          <ShiftStations key={stage} stage={stage} states={states} draft={draft} workers={workers} skills={skills}
            manual={<>
              <div className="inputs">
                <label>Planned operators<input name="operators" type="number" min={1}
                  defaultValue={draft?.operators} required /></label>
                <label>SMV per piece<input name="smv" type="number" min="0.001" step="0.001"
                  defaultValue={draft?.smv} required /></label>
              </div>
              <Stations initial={draft?.bulletin ? [] : draft?.stations ?? []} />
            </>} />
          <div className="row">
            <button className="primary" disabled={busy}>Save shift plan</button>
            {draft && <button type="button" onClick={() => { edit(0); setStage("Sewing"); }}>Cancel edit</button>}
          </div>
        </form>}
    </section>}
    {plans.map(shift => <section className="card sheet stack" key={shift.id}>
      <h3>{shift.name} · {shift.work_line} · {shift.stage}</h3>
      <p>{shift.start.replace("T", " ")} to {shift.end.replace("T", " ")} Dhaka</p>
      <p>SMV {shift.smv} · {shift.operators} operators · {shift.break_minutes} min break</p>
      <p>Target {shift.target} pcs · After downtime {shift.adjusted_target} pcs · Actual {shift.actual} pcs · Variance {shift.variance} pcs</p>
      <p>{shift.earned_minutes} SMV minutes earned · {shift.work_minutes} recorded work minutes
        {shift.efficiency !== null && " · " + shift.efficiency + "% efficiency"}</p>
      <p>Downtime {shift.downtime_minutes} min · Rework {shift.rework_pieces} pcs · QA cleared {shift.cleared_pieces} pcs · Repair {shift.rework_minutes} min</p>
      {!!shift.downtime.length && <ul>{shift.downtime.map((stop: Values) => <li key={stop.id}>
        {stop.start.replace("T", " ")} to {stop.end.replace("T", " ")} · {stop.minutes} min · {stop.reason}{stop.station && " · " + stop.station} · {stop.note}
      </li>)}</ul>}
      <LinePerformance shift={shift} workers={workers} />
      {closing[shift.id] && <ShiftClosing shift={shift.id} state={closing[shift.id]}
        canCount={allowed} canClose={supervisor} busy={busy} save={save} />}
      {allowed && <>
        {!shift.actual && !shift.downtime.length && !shift.station_activity && !closing[shift.id]?.revision &&
          <button type="button" disabled={busy} onClick={() => { edit(shift.id); setStage(shift.stage); }}>Edit plan</button>}
        {shift.started && <form key={shift.downtime.length} className="row wrap-row" onSubmit={event => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          void save({ kind: "Log downtime", shift: shift.id, start: values.get("start"), end: values.get("end"),
            reason: values.get("reason"), note: values.get("note"), station: values.get("station") || null });
        }}>
          <label>Downtime start (Dhaka)<input name="start" type="datetime-local" min={shift.start} max={shift.end} required /></label>
          <label>Downtime end (Dhaka)<input name="end" type="datetime-local" min={shift.start} max={shift.end} required /></label>
          <label>Reason<select name="reason">
            {["Machine", "Material", "Power", "Changeover", "Quality", "Other"].map(reason => <option key={reason}>{reason}</option>)}
          </select></label>
          {!!shift.balance?.stations.length && <label>Station causing line stop<select name="station">
            <option value="">Unspecified</option>
            {shift.balance.stations.map((station: Values) => <option key={station.name}>{station.name}</option>)}
          </select></label>}
          <label>Stop note<input name="note" required maxLength={90} /></label>
          <button disabled={busy}>Log downtime</button>
        </form>}
      </>}
    </section>)}
    {!plans.length && <p>No shift plans for this PO line and month.</p>}
  </div>;
}

const closingFields = [
  ["opening", "Opening WIP"], ["received", "Received"], ["transferred", "Transferred out"],
  ["returned", "Returned"], ["rejected", "Rejected"], ["closing", "Closing WIP"], ["held", "Closing QC hold"],
];

function ShiftClosing({ shift, state, canCount, canClose, busy, save }: {
  shift: number; state: Values; canCount: boolean; canClose: boolean; busy: boolean;
  save: (data: Values) => Promise<void>;
}) {
  const locked = state.status === "Closed" || state.status === "Closed with variance";
  const observed = state.observed;
  const gap = observed && observed.closing - (
    observed.opening + observed.received - observed.transferred - observed.returned - observed.rejected
  );
  return <details>
    <summary>Shift closing · {state.ended ? state.status : "In progress"}</summary>
    <p>Opening WIP plus received, less transferred out, returned and rejected, equals closing WIP.
      QC hold is included in closing WIP.</p>
    {state.status === "Needs recheck" && <p role="status">Recorded movement changed after close. Recount and review this shift.</p>}
    {state.last && <p>{state.last.by} · {state.last.note}</p>}
    <form key={state.revision} className="stack" onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      void save({ kind: "Record shift count", shift, revision: state.revision, note: fields.get("note"),
        observed: Object.fromEntries(closingFields.map(([key]) => [key, Number(fields.get(key))])) });
    }}>
      <div className="scroll"><table>
        <thead><tr><th>Pieces</th><th>System</th><th>Counted</th><th>Variance</th></tr></thead>
        <tbody>{closingFields.map(([key, label]) => <tr key={key}>
          <th scope="row">{label}</th>
          <td>{state.expected[key]}</td>
          <td>{canCount && state.ended && !locked ?
            <input aria-label={"Counted " + label} name={key} type="number" min={0} step={1}
              defaultValue={observed?.[key] ?? ""} required disabled={busy} /> : observed?.[key] ?? "—"}</td>
          <td>{state.differences[key] ?? "—"}</td>
        </tr>)}</tbody>
      </table></div>
      {!!gap && <p role="status">Physical count does not balance by {gap} pcs.</p>}
      {canCount && state.ended && !locked && <div className="row wrap-row">
        <label>Count reference or note<input name="note" required maxLength={90} disabled={busy} /></label>
        <button disabled={busy}>Save closing count</button>
      </div>}
    </form>
    {canClose && state.ended && observed && !locked && state.status !== "Needs recheck" &&
      <form key={"close-" + state.revision} className="row wrap-row" onSubmit={event => {
        event.preventDefault();
        void save({ kind: "Close shift", shift, revision: state.revision, expected: state.expected,
          note: new FormData(event.currentTarget).get("note") });
      }}>
        <label>Supervisor decision note<input name="note" required maxLength={90} disabled={busy} /></label>
        <button className="primary" disabled={busy}>{state.variance ? "Approve variance and close" : "Close reconciled shift"}</button>
      </form>}
  </details>;
}

function Stations({ initial }: { initial: Values[] }) {
  const [rows, setRows] = useState(() => initial.map((station, index) => ({
    id: index + 1, name: String(station.name), operators: String(station.operators), smv: String(station.smv),
  })));
  return <fieldset className="stack">
    <legend>Line balancing (optional)</legend>
    <p>Enter the operations within this stage. Station SMVs and headcount must add up to the shift totals.</p>
    {rows.map((station, index) => <div className="row wrap-row" key={station.id}>
      <label>Station {index + 1} name<input name="station_name" defaultValue={station.name} maxLength={90} required /></label>
      <label>Station {index + 1} operators<input name="station_operators" type="number" min={1} max={2000}
        defaultValue={station.operators} required /></label>
      <label>Station {index + 1} SMV<input name="station_smv" type="number" min="0.001" max={1440} step="0.001"
        defaultValue={station.smv} required /></label>
      <button type="button" onClick={() => setRows(rows.filter(row => row.id !== station.id))}>Remove station {index + 1}</button>
    </div>)}
    <div><button type="button" disabled={rows.length >= 40} onClick={() => setRows([
      ...rows, { id: (rows.at(-1)?.id ?? 0) + 1, name: "", operators: "1", smv: "" },
    ])}>Add station</button></div>
  </fieldset>;
}

function LinePerformance({ shift, workers }: { shift: Values; workers: Values[] }) {
  const { balance, hours, shortfall, unallocated } = shift;
  if (!balance || !hours) return null;
  const peak = Math.max(1, ...hours.map((hour: Values) => Math.max(hour.target, hour.adjusted_target, hour.actual)));
  const suggestion = balance.suggestion;
  const candidate = workers.find(worker => worker.id === suggestion?.worker);
  const queue = balance.largest_queue;
  const available = queue ? queue.wip - queue.held_wip : 0;
  const time = (timestamp: string) => timestamp.replace("T", " ");
  return <>
    {balance.stations.length > 0 && <details open>
      <summary>Line balance · {balance.efficiency}%</summary>
      <p>Capacity bottleneck · {balance.bottlenecks.join(", ")}</p>
      {shift.bulletin && !!shift.held_ready && <p>{shift.held_ready} pcs on QC hold at output</p>}
      {shift.bulletin && <p>Bulletin revision {shift.bulletin_revision} · {shift.ready_for_output - shift.held_ready} pcs ready for output</p>}
      {available > 0 && <p>Largest station queue · {queue.name} · {available} pcs</p>}
      {!!balance.staffing_issues?.length && <p role="status">Check current qualifications · {balance.staffing_issues.join(", ")}</p>}
      {suggestion && <p>{candidate ? "Qualified operator " + candidate.name + ": move" : "If skills and equipment allow, move one operator"}
        {" "}from {suggestion.from} to {suggestion.to} for a projected {suggestion.pieces_per_hour} pcs/hour.</p>}
      <div className="scroll"><table><thead><tr>
        <th>Station</th><th>Operators</th><th>SMV</th><th>Min per piece</th><th>Capacity pcs/hour</th><th>Line stop min</th>
        {shift.bulletin && <><th>WIP pcs</th><th>QC hold pcs</th><th>Station completions</th></>}
      </tr></thead><tbody>{balance.stations.map((station: Values) => <tr key={station.name}>
        <th scope="row">{station.name}</th><td>{station.operators}</td><td>{station.smv}</td><td>{station.cycle}</td>
        <td>{station.pieces_per_hour}</td><td>{station.downtime_minutes}</td>
        {shift.bulletin && <><td>{station.wip}</td><td>{station.held_wip}</td><td>{station.completed}</td></>}
      </tr>)}</tbody></table></div>
    </details>}
    <details>
      <summary>Hourly target vs actual</summary>
      {!shift.break_start && shift.break_minutes > 0 && <p>Break minutes are spread proportionally across hours.</p>}
      {shortfall && <p>Largest completed-hour shortfall · {time(shortfall.start)} · {-shortfall.variance} pcs</p>}
      <div className="scroll"><table><thead><tr>
        <th>Hour (Dhaka)</th><th>Target</th><th>Adjusted target</th><th>Actual</th><th>Variance</th><th>Downtime</th><th>Status</th>
      </tr></thead><tbody>{hours.map((hour: Values) => <tr key={hour.start}>
        <th scope="row">{time(hour.start)}–{hour.end.slice(11)}</th>
        <td>{hour.target}</td>
        <td>{hour.adjusted_target} <progress aria-label="Adjusted target" value={hour.adjusted_target} max={peak} /></td>
        <td>{hour.actual} <progress aria-label="Actual output" value={hour.actual} max={peak} /></td>
        <td>{hour.variance ?? "—"}</td>
        <td>{hour.downtime_minutes ? hour.downtime_minutes + " min · " + hour.downtime_reasons : "—"}</td><td>{hour.status}</td>
      </tr>)}</tbody></table></div>
      {!!unallocated && <p>{unallocated} pcs have no completion hour. They are included in the shift total.</p>}
    </details>
  </>;
}

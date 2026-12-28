import { useState, type FormEvent } from "react";
import type { Values } from "./data";

export const productionStages = ["Cutting", "Sewing", "Finishing", "Packing"];

export function ShiftPlanning({ plans, jobs, order, line, today, allowed, busy, save }: {
  plans: Values[];
  jobs: Values[];
  order: number;
  line: number;
  today: string;
  allowed: boolean;
  busy: boolean;
  save: (data: Values) => Promise<void>;
}) {
  const [revision, edit] = useState(0);
  const draft = plans.find(plan => plan.id === revision);
  const lines = [...new Set(jobs.map(job => String(job.work_line)))];
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void save({
      kind: "Plan shift", order, line, replace: draft?.id ?? null,
      work_line: fields.get("work_line"), stage: fields.get("stage"), name: fields.get("name"),
      start: fields.get("start"), end: fields.get("end"), smv: fields.get("smv"),
      break_minutes: Number(fields.get("break_minutes")), operators: Number(fields.get("operators")),
      target_efficiency: fields.get("target_efficiency"),
    });
  };
  return <div className="stack">
    {allowed && <section className="card sheet stack">
      <h3>{draft ? "Revise shift plan" : "Plan a line shift"}</h3>
      {!lines.length ? <p>Assign work to a production line under Bundles before planning its shifts.</p> :
        <form key={draft?.id ?? plans.at(-1)?.id ?? 0} className="stack" onSubmit={submit}>
          <div className="inputs">
            <label>Production line<select name="work_line" defaultValue={draft?.work_line} required>
              {lines.map(name => <option key={name}>{name}</option>)}
            </select></label>
            <label>Operation<select name="stage" defaultValue={draft?.stage ?? "Sewing"}>
              {productionStages.map(stage => <option key={stage}>{stage}</option>)}
            </select></label>
            <label>Shift name<input name="name" defaultValue={draft?.name} required maxLength={90} /></label>
            <label>Shift start (Dhaka)<input name="start" type="datetime-local"
              defaultValue={draft?.start ?? today + "T08:00"} required /></label>
            <label>Shift end (Dhaka)<input name="end" type="datetime-local"
              defaultValue={draft?.end ?? today + "T17:00"} required /></label>
            <label>Break minutes<input name="break_minutes" type="number" min={0} max={1439}
              defaultValue={draft?.break_minutes ?? 60} required /></label>
            <label>Planned operators<input name="operators" type="number" min={1}
              defaultValue={draft?.operators} required /></label>
            <label>SMV per piece<input name="smv" type="number" min="0.001" step="0.001"
              defaultValue={draft?.smv} required /></label>
            <label>Target efficiency %<input name="target_efficiency" type="number" min="0.01" max="150" step="0.01"
              defaultValue={draft?.target_efficiency ?? 100} required /></label>
          </div>
          <div className="row">
            <button className="primary" disabled={busy}>Save shift plan</button>
            {draft && <button type="button" onClick={() => edit(0)}>Cancel edit</button>}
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
        {stop.start.replace("T", " ")} to {stop.end.replace("T", " ")} · {stop.minutes} min · {stop.reason} · {stop.note}
      </li>)}</ul>}
      {allowed && <>
        {!shift.actual && !shift.downtime.length &&
          <button type="button" disabled={busy} onClick={() => edit(shift.id)}>Edit plan</button>}
        {shift.started && <form key={shift.downtime.length} className="row wrap-row" onSubmit={event => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          void save({ kind: "Log downtime", shift: shift.id, start: values.get("start"), end: values.get("end"),
            reason: values.get("reason"), note: values.get("note") });
        }}>
          <label>Downtime start (Dhaka)<input name="start" type="datetime-local" min={shift.start} max={shift.end} required /></label>
          <label>Downtime end (Dhaka)<input name="end" type="datetime-local" min={shift.start} max={shift.end} required /></label>
          <label>Reason<select name="reason">
            {["Machine", "Material", "Power", "Changeover", "Quality", "Other"].map(reason => <option key={reason}>{reason}</option>)}
          </select></label>
          <label>Stop note<input name="note" required maxLength={90} /></label>
          <button disabled={busy}>Log downtime</button>
        </form>}
      </>}
    </section>)}
    {!plans.length && <p>No shift plans for this PO line and month.</p>}
  </div>;
}

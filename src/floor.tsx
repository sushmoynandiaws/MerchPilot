import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, apiURL, factoryName, fmt, updates, type Data, type Values } from "./data";
import { CuttingLays, FabricImpact } from "./traceability";
import { productionStages, ShiftPlanning } from "./shift-ops";
import { OperationRegister, SkillMatrix, StationHandoff } from "./industrial";
import { offlineKinds, projectBundles, useFloorSync } from "./floor-sync";
import { printTemporaryLabel } from "./temporary-label";
import { FloorSyncReview } from "./floor-sync-review";

const number = (form: FormData, key: string) => Number(form.get(key));
const text = (form: FormData, key: string) => String(form.get(key) ?? "");

export function FactoryFloor({ d, initial, login, reload, go }: {
  d: Data;
  login: string;
  initial: string;
  reload: () => Promise<unknown>;
  go: (path: string) => void;
}) {
  const refs = d.orders.flatMap(po => po.lines.map((line, i) => ({
    key: po.id + "-" + i, po, line, i, factory: factoryName(po, line),
  })));
  const [key, select] = useState((initial === "payroll" ? "" : initial) || refs[0]?.key || "");
  const [month, setMonth] = useState(d.today.slice(0, 7));
  const [panel, setPanel] = useState(initial === "payroll" ? "Payroll" : "Bundles");
  const [bulletinStage, setBulletinStage] = useState("Sewing");
  const [data, setData] = useState<Values>();
  const [error, fail] = useState("");
  const [notice, inform] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  const [barcode, setBarcode] = useState("");
  const [scanText, setScanText] = useState("");
  const [stock, setStock] = useState<"50x30" | "4x2">(() =>
    localStorage.getItem("merchpilot-bundle-label-stock") === "4x2" ? "4x2" : "50x30",
  );
  const scanner = useRef<HTMLInputElement>(null);
  const ref = refs.find(item => item.key === key);
  const route = "factory-floor?order=" + (ref?.po.id ?? 0) +
    "&line=" + (ref?.i ?? 0) + "&month=" + month + "-01";

  const sync = useFloorSync(login, async results => {
    const { result, entry } = [...results].reverse().find(row => row.result.replacements?.length) ?? results.at(-1)!;
    const state = await api(route);
    setData(state);
    if (result.replacements?.length) {
      if (barcode === entry.data.barcode || barcode === entry.data.other) setBarcode(result.replacements[0].barcode);
      inform("New bundle labels: " + result.replacements.map((row: Values) => row.barcode + " (" + row.quantity +
        " pcs" + (row.qc_hold ? ", QC hold" : "") + ")").join(", "));
    } else if (result.sync_discarded) {
      inform("Supervisor kept the recorded state for conflict #" + result.id);
      setBarcode(previous => state.allocations.some((job: Values) => job.bundles.some(
        (bundle: Values) => bundle.barcode === previous || bundle.temporary_barcode === previous,
      )) ? previous : "");
    } else inform(results.length === 1 ? result.kind + " saved" : results.length + " floor operations synced");
    updates?.postMessage("refresh");
    await reload();
  });

  useEffect(() => {
    if (sync.offline && data) return;
    let current = true;
    api(route).then(result => {
      if (current) {
        setData(result);
        fail("");
      }
    }).catch(err => {
      if (current && !data) fail(err.message);
    });
    return () => { current = false; };
  }, [route, revision, d.revision, sync.offline]);

  async function send(body: Values) {
    setBusy(true);
    fail("");
    inform("");
    try {
      if (login && offlineKinds.has(body.kind)) {
        await sync.enqueue(body, bundles, data?.scan_shifts || [], setBarcode);
        return;
      }
      if (sync.offline) throw Error("Reconnect to save this operation.");
      const saved = await api("factory-floor", { data: body });
      setData(await api(route));
      if (saved.replacements?.length) {
        setBarcode(saved.replacements[0].barcode);
        inform("New bundle labels: " + saved.replacements.map((row: Values) => row.barcode + " (" + row.quantity +
          " pcs" + (row.qc_hold ? ", QC hold" : "") + ")").join(", "));
      } else inform(saved.kind + " saved");
      if (body.kind === "Plan shift" &&
          (saved.start.slice(0, 7) > month || saved.end.slice(0, 7) < month)) setMonth(saved.start.slice(0, 7));
      await reload();
    } catch (err) {
      fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(transform: (form: FormData) => Values) {
    return (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      void send(transform(new FormData(event.currentTarget)));
    };
  }

  async function findBundle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const code = scanText.trim().toUpperCase().replace(/^\]C0/, "");
    fail("");
    inform("");
    setBarcode("");
    setScanText("");
    if (!/^(?:MPB-[1-9][0-9]{0,11}|9[0-9]{23})$/.test(code)) {
      fail("Scan or enter a MerchPilot bundle barcode.");
      return;
    }
    const localBundle = bundles.find(bundle => bundle.barcode === code || bundle.temporary_barcode === code);
    if (sync.offline || localBundle?.producer) {
      if (!localBundle) {
        fail("This barcode is outside the loaded line. Reconnect to look it up.");
      } else {
        setBarcode(localBundle.barcode);
        inform(code + " opened from the loaded line");
      }
      return;
    }
    setBusy(true);
    try {
      const match = await api("factory-floor/bundles/" + code);
      const next = match.order + "-" + match.line;
      if (next !== key) {
        setData(undefined);
        select(next);
      } else {
        setData(await api(route));
      }
      setBarcode(match.barcode || code);
      inform(match.superseded_by ? code + " has been replaced" :
        match.barcode ? code + " mapped to " + match.barcode : code + " opened");
    } catch (err) {
      if (err instanceof TypeError && localBundle) {
        setBarcode(localBundle.barcode);
        inform(code + " opened from the loaded line");
      } else fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!data) return error ? <p role="alert">{error}</p> : <p>Loading factory floor…</p>;
  const workers = data.workers as Values[];
  const access = data.access;
  const jobs = data.allocations as Values[];
  const lays = (data.lays || []) as Values[];
  const rawBundles: Values[] = jobs.flatMap(job => (job.bundles as Values[]).map(bundle => ({
    ...bundle, workLine: job.work_line, size: job.size,
  })));
  const bundles = projectBundles(rawBundles, sync.queue, data.scan_shifts || []);
  const current = bundles.find(bundle => bundle.barcode === barcode || bundle.temporary_barcode === barcode);
  const shifts = (data.shifts || []) as Values[];
  const stationJobs = jobs.map<Values>(job => ({ ...job, bundles: bundles.filter(bundle => bundle.allocation === job.id) }));
  const scanShifts = ((data.scan_shifts || []) as Values[]).filter(shift => current &&
    shift.work_line.toLowerCase() === current.workLine.toLowerCase() && shift.stage === current.next);
  const shiftRequired = scanShifts.some(shift => shift.end.slice(0, 10) >= d.today);
  const ticket = current?.rework;
  const canReshape = (bundle: Values) => !bundle.rejected && !bundle.pendingReplacement && !bundle.superseded_by?.length && bundle.next
    && !bundle.qc_hold && !bundle.held_rolls?.length && (!bundle.rework || bundle.rework.status === "Cleared");
  const mergeOptions = current && canReshape(current) ? bundles.filter(bundle => bundle.id !== current.id
    && canReshape(bundle) && bundle.allocation === current.allocation && bundle.lay === current.lay
    && bundle.next === current.next && bundle.sewing_shift === current.sewing_shift
    && bundle.route?.origin === current.route?.origin && bundle.route?.bulletin === current.route?.bulletin
    && bundle.route?.next_index === current.route?.next_index) : [];
  const bulletins = (data.bulletins || []) as Values[];
  const skills = (data.skills || []) as Values[];
  const operator = (id: number) => {
    const worker = workers.find(row => row.id === id);
    return worker ? worker.code + " · " + worker.name : "Operator #" + id;
  };
  const workerOptions = (available: Values[]) => available.map(worker =>
    <option key={worker.id} value={worker.id}>{operator(worker.id)}</option>
  );
  const factoryWorkers = workers.filter(worker => worker.factory === ref?.factory);
  return <div className="stack merch">
    <div className="row wrap-row">
      {["Bundles", "Shifts", "Bulletins", "Skill matrix", "Traceability", "Productivity", ...(access.hr ? ["Attendance"] : []),
        ...(access.sync_review ? ["Offline Sync Review Queue"] : []),
        ...(access.manager || access.finance ? ["Payroll"] : [])].map(name =>
        <button key={name} className={panel === name ? "primary" : ""} onClick={() => setPanel(name)}>{name}</button>
      )}
      <button onClick={() => refresh(revision + 1)}>Refresh floor</button>
      {panel === "Bundles" && ref && <button onClick={() => scanner.current?.focus()}>Focus scanner</button>}
    </div>
    <div role="status">{notice}</div>
    {login && (sync.offline || sync.queue.length > 0 || sync.message) && <section className="card sheet stack">
      <h3>Floor sync</h3>
      <p role="status">{sync.offline ? "Offline" : "Connected"} / {sync.queue.length} pending</p>
      {sync.message && <p>{sync.message}</p>}
      {sync.offline && <p>Scan barcodes on this loaded line. Reports and station totals reflect the last server update.</p>}
      <ul>{sync.queue.map(entry => <li key={entry.key}>
        {entry.data.kind} / {Object.keys(entry.sync.basis).join(" + ")}
        {entry.error && <><p role="alert">{entry.error}</p>
          {entry.conflict ? <small>Review #{entry.conflict}</small> :
            <button type="button" onClick={() => sync.discard(entry)}>Discard rejected operation</button>}</>}
      </li>)}</ul>
      {sync.queue.length > 0 && <div><button type="button" onClick={() => void sync.flush()}>Sync now</button></div>}
    </section>}
    {error && <p role="alert">{error}</p>}
    {["Bundles", "Shifts", "Bulletins", "Skill matrix", "Traceability", "Productivity", "Offline Sync Review Queue"].includes(panel) &&
      <label>Factory order line
        <select value={key} disabled={busy || sync.offline} onChange={event => {
          setData(undefined); setBarcode(""); setScanText(""); fail(""); select(event.target.value);
        }}>
          {!refs.length && <option value="">No orders</option>}
          {refs.map(({ key, po, line, factory }) =>
            <option key={key} value={key}>{po.ref} / {line.style} / {line.color} / {factory}</option>
          )}
        </select>
      </label>
    }
    {!["Bundles", "Traceability", "Bulletins", "Skill matrix", "Offline Sync Review Queue"].includes(panel) && <label>Reporting month
      <input type="month" value={month} max={panel === "Shifts" ? undefined : d.today.slice(0, 7)}
        onChange={event => { if (event.target.value) setMonth(event.target.value); }} />
    </label>}
    {panel === "Offline Sync Review Queue" && access.sync_review && (ref ?
      <FloorSyncReview key={key} order={ref.po.id} line={ref.i} offline={sync.offline} operator={operator}
        revision={revision + "/" + d.revision} onDecision={async () => {
          void sync.flush();
          setData(await api(route));
          await reload();
        }} /> : <p>Select a factory order line to review its offline conflicts.</p>)}
    {panel === "Traceability" && <>
      {ref && <CuttingLays key={key} order={ref.po.id} line={ref.i}
        sizes={Object.keys(ref.line.confirmed.sizes || {})} records={lays}
        version={d.revision} canPlan={access.plan} busy={busy} save={send} />}
      <FabricImpact open={row => go(d.masked ? "Orders/" + row.order + "/" + row.line + "/Production" :
        "Shipment Management/documents/" + row.order + "-" + row.line + "/" + row.booking)} />
    </>}
    {panel === "Shifts" && ref && <ShiftPlanning key={key} plans={shifts} jobs={jobs}
      order={ref.po.id} line={ref.i} today={d.today} allowed={access.plan}
      supervisor={access.close_shift} closing={data.shift_closing || {}}
      busy={busy || sync.offline} save={send}
      states={bulletins} workers={factoryWorkers} skills={skills} />}
    {panel === "Bulletins" && ref && <>
      <label>Bulletin stage<select value={bulletinStage} onChange={event => setBulletinStage(event.target.value)}>
        {productionStages.map(stage => <option key={stage}>{stage}</option>)}
      </select></label>
      <OperationRegister key={key + bulletinStage + (bulletins.find(row => row.stage === bulletinStage)?.latest?.id ?? "")}
        stage={bulletinStage} states={bulletins} order={ref.po.id} line={ref.i} style={ref.line.style}
        allowed={access.plan} approve={access.approve_bulletin} busy={busy} save={send} />
    </>}
    {panel === "Skill matrix" && ref &&
      <SkillMatrix workers={factoryWorkers} skills={skills} bulletins={bulletins}
        allowed={access.qualify} busy={busy} save={send} />}
    {panel === "Bundles" && ref && <>
      {ref.line.productionHold && <p role="status">{ref.line.productionHold}</p>}
      {access.plan && <form className="card sheet stack" onSubmit={submit(form => ({
        kind: "Allocate line", order: ref.po.id, line: ref.i, work_line: text(form, "line"),
        size: text(form, "size"), quantity: number(form, "qty"), target: text(form, "target"),
      }))}>
        <h3>Allocate work to a line</h3>
        <div className="inputs">
          <label>Production line<input name="line" required maxLength={90} placeholder="Sewing 04" /></label>
          <label>Size<select name="size" required defaultValue="">
            <option value="">Select size</option>
            {Object.entries(ref.line.confirmed.sizes || {}).map(([size, count]) =>
              <option key={size} value={size}>{size} / {String(count)} approved</option>
            )}
          </select></label>
          <label>Allocated pieces<input name="qty" type="number" min={1} required /></label>
          <label>Target date<input name="target" type="date" min={d.today} defaultValue={d.today} required /></label>
        </div>
        <button className="primary" disabled={busy || !!ref.line.productionHold}>Allocate line</button>
      </form>}
      <section className="card sheet stack">
        <h3>Line work and bundle labels</h3>
        <label>Thermal label size
          <select value={stock} onChange={event => {
            const size = event.target.value === "4x2" ? "4x2" : "50x30";
            setStock(size);
            localStorage.setItem("merchpilot-bundle-label-stock", size);
          }}>
            <option value="50x30">50 × 30 mm</option>
            <option value="4x2">4 × 2 in</option>
          </select>
        </label>
        {bundles.length > 0 && <p>Open Print label, select matching printer stock and use Actual size (100%).</p>}
        {stationJobs.map(job => {
          const active = (job.bundles as Values[]).filter(bundle => !bundle.superseded_by?.length && !bundle.pendingSuccessors?.length);
          const remaining = job.quantity - active.reduce((sum, bundle) => sum + bundle.quantity, 0);
          return <section key={job.id} className="stack">
            <h4>{job.work_line} · {job.size} · {fmt(job.quantity)} pcs · {job.target}</h4>
            <p>{fmt(remaining)} pcs available to bundle</p>
            {access.plan && remaining > 0 && <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Create bundle", allocation: job.id, quantity: number(form, "qty"),
              lay: number(form, "lay") || null,
            }))}>
              {lays.length > 0 && <label>Cutting lay<select name="lay" defaultValue="" required>
                <option value="">Select a lay</option>
                {lays.filter(lay => lay.sizes[job.size] && !lay.held_rolls.length).map(lay =>
                  <option key={lay.id} value={lay.id}>{lay.reference} · {lay.shade_lot}</option>)}
              </select></label>}
              <label>Bundle pieces <input name="qty" type="number" min={1} max={remaining} required /></label>
              <button disabled={busy || !!ref.line.productionHold}>Create bundle</button>
            </form>}
            <div className="scroll"><table><thead><tr>
              <th>Bundle</th><th>Pieces</th><th>Next operation</th><th>Label</th>
            </tr></thead><tbody>{active.map(bundle =>
              <tr key={bundle.id}>
                <td><button onClick={() => setBarcode(bundle.barcode)}>{bundle.barcode}</button></td>
                <td>{bundle.quantity}</td>
                <td>{bundle.rejected ? "Rejected" : bundle.pendingReplacement ? "Replacement pending" :
                  bundle.qc_hold || bundle.held_rolls?.length ? "QC hold" : bundle.next || "Packed"}
                  {bundle.projectedPending && !bundle.pendingReplacement && <small> / Pending sync</small>}
                  {!bundle.producer && bundle.temporary_barcode && <small> / Temporary {bundle.temporary_barcode}</small>}
                  {bundle.lay_reference && <small> · {bundle.lay_reference} / {bundle.shade_lot}</small>}</td>
                <td>{bundle.producer ? <button type="button" onClick={() => {
                  try {
                    printTemporaryLabel(bundle.barcode, bundle.quantity, bundle.qc_hold, stock);
                  } catch (err) {
                    fail((err as Error).message);
                  }
                }}>Print temporary label</button> : !sync.offline && !bundle.pendingReplacement && <div className="row wrap-row">
                  <a className="btn" href={apiURL("factory-floor/labels/" + bundle.id +
                    "?stock=" + stock + "&preview=true")} target="_blank" rel="noopener">Print label</a>
                  <a className="btn" href={apiURL("factory-floor/labels/" + bundle.id + "?stock=" + stock)}>Label PDF</a>
                </div>}</td>
              </tr>
            )}</tbody></table></div>
          </section>;
        })}
        {!jobs.length && <p>No work allocated to this order line.</p>}
      </section>
      <section className="card sheet stack">
        <h3>Scan a bundle</h3>
        <form className="row wrap-row" onSubmit={findBundle}>
          <label>Bundle barcode
            <input ref={scanner} value={scanText} onChange={event => setScanText(event.target.value)}
              readOnly={busy} autoComplete="off" autoCapitalize="off" spellCheck={false} maxLength={32} required />
          </label>
          <button disabled={busy}>Find bundle</button>
        </form>
        <p>Use a keyboard-mode scanner with an Enter suffix, or type a barcode and press Enter.</p>
        {current && <>
          <p>{current.barcode} · {current.workLine} · {current.quantity} pcs · {current.rejected ? "Rejected" : current.next || "Packed"}</p>
          {!!current.parents?.length && <div className="row wrap-row">
            Source labels {current.parents.map((ident: number) => <button type="button" key={ident}
              onClick={() => setBarcode("MPB-" + ident)}>Original MPB-{ident}</button>)}
          </div>}
          {current.superseded_by?.length ? <div className="row wrap-row" role="status">
            Barcode replaced. Open the current labels.
            {current.superseded_by.map((ident: number) => <button type="button" key={ident}
              onClick={() => setBarcode("MPB-" + ident)}>Open MPB-{ident}</button>)}
          </div> : current.pendingReplacement ? <div className="row wrap-row">
            {current.pendingSuccessors?.length ? <>Open the temporary labels.
              {current.pendingSuccessors.map((code: string) => <button key={code} type="button"
                onClick={() => setBarcode(code)}>Open {code}</button>)}</> : <p>Waiting for replacement labels.</p>}
          </div> : current.rejected ? <p role="status">QA rejected this bundle. Its pieces were removed from station WIP.</p> : <>
          {canReshape(current) && (access.qa || access.plan) && current.quantity > 1 && <details key={current.id + "/split"}>
            <summary>Split bundle</summary>
            <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Split bundle", barcode: current.barcode, moving_pieces: number(form, "moving"),
              hold_remainder: !access.plan || form.has("hold"), note: text(form, "note"),
            }))}>
              <label>Pieces to move<input type="number" name="moving" min={1} max={current.quantity - 1} required /></label>
              {access.qa && (access.plan ? <label><input type="checkbox" name="hold" defaultChecked /> QC hold remainder</label> :
                <p>The remainder goes on QC hold.</p>)}
              <label>Split reason<input name="note" maxLength={90} required /></label>
              <button disabled={busy}>Create split labels</button>
            </form>
          </details>}
          {access.plan && mergeOptions.length > 0 && <details key={current.id + "/merge"}>
            <summary>Merge bundles</summary>
            <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Merge bundles", barcode: current.barcode, other: text(form, "other"), note: text(form, "note"),
            }))}>
              <label>Bundle to merge<select name="other" required defaultValue="">
                <option value="">Select barcode</option>{mergeOptions.map(bundle => <option key={bundle.id}
                  value={bundle.barcode}>{bundle.barcode} / {bundle.quantity} pcs</option>)}
              </select></label>
              <label>Merge reason<input name="note" maxLength={90} required /></label>
              <button disabled={busy}>Create merged label</button>
            </form>
          </details>}
          {access.plan && productionStages.includes(current.next) && <StationHandoff
            key={"handoff/" + current.barcode + current.next} bundle={current} shifts={scanShifts} workers={factoryWorkers}
            blocked={!!ref.line.productionHold || current.qc_hold || !!current.held_rolls?.length}
            busy={busy} save={send} />}
          {access.plan && productionStages.includes(current.next) && <form key={"output/" + current.barcode + current.next} className="row wrap-row" onSubmit={submit(form => ({
            kind: "Scan output", barcode: current.barcode, stage: current.next, worker: number(form, "worker"),
            minutes: number(form, "minutes"), shift: number(form, "shift") || null,
            completed_at: text(form, "completed_at") || null,
          }))}>
            {scanShifts.length > 0 && <label>Production shift
              <select name="shift" defaultValue="" required={shiftRequired}>
                <option value="">Select a shift</option>
                {scanShifts.map(shift => <option key={shift.id} value={shift.id}>
                  {shift.name} · {shift.start.replace("T", " ")}
                </option>)}
              </select>
            </label>}
            {scanShifts.length > 0 && <label>Completion time (Dhaka, optional)
              <input name="completed_at" type="datetime-local" />
            </label>}
            <label>Operator<select name="worker" defaultValue="" required><option value="">Select operator</option>{workerOptions(factoryWorkers)}</select></label>
            <label>Work minutes<input name="minutes" type="number" min={1} max={1440} required /></label>
            <button className="primary" disabled={busy || !!ref.line.productionHold ||
              current.qc_hold || !!current.held_rolls?.length ||
              (scanShifts.length > 0 && scanShifts.every(shift => shift.bulletin) &&
                !scanShifts.some(shift => current.route?.bulletin === shift.bulletin &&
                  current.route.next_index === shift.stations.length))}>Record {current.next}</button>
          </form>}
          {!!current.held_rolls?.length && <p role="status">Fabric QC hold · {current.held_rolls.join(", ")}</p>}
          {access.qa && current.qc_hold && current.route && <details key={"reject/" + current.barcode}>
            <summary>Reject QC-held bundle</summary>
            <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Reject held bundle", barcode: current.barcode,
              shift: number(form, "reject_shift"), completed_at: text(form, "reject_time"), note: text(form, "reject_note"),
            }))}>
              <label>Reject shift<select name="reject_shift" required defaultValue="">
                <option value="">Choose a shift</option>
                {scanShifts.filter(shift => shift.bulletin === current.route.bulletin).map(shift =>
                  <option key={shift.id} value={shift.id}>{shift.name} · {shift.start.replace("T", " ")}</option>)}
              </select></label>
              <label>Reject time (Dhaka)<input name="reject_time" type="datetime-local" required /></label>
              <label>Reject reason<input name="reject_note" required maxLength={90} /></label>
              <button disabled={busy || sync.offline}>Reject {current.quantity} pcs</button>
            </form>
          </details>}
          {ticket && <p role="status">Rework · {ticket.status} · {ticket.pieces} pcs · {ticket.defect}</p>}
          {access.qa && current.qc_hold && (!ticket || ticket.status === "Cleared") &&
            <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Open rework", barcode: current.barcode, defect: text(form, "defect"),
              pieces: number(form, "pieces"), note: text(form, "note"),
            }))}>
              <label>Defect<input name="defect" required maxLength={90} /></label>
              <label>Pieces to rework<input name="pieces" type="number" min={1} max={current.quantity} required /></label>
              <label>Repair instructions<input name="note" required maxLength={90} /></label>
              <button disabled={busy}>Open rework</button>
            </form>}
          {access.plan && ticket?.status === "Awaiting repair" &&
            <form className="row wrap-row" onSubmit={submit(form => ({
              kind: "Complete rework", barcode: current.barcode, worker: number(form, "worker"),
              minutes: number(form, "minutes"), note: text(form, "note"),
            }))}>
              <label>Repair operator<select name="worker" defaultValue="" required>
                <option value="">Select operator</option>{workerOptions(factoryWorkers)}
              </select></label>
              <label>Repair minutes<input name="minutes" type="number" min={1} max={1440} required /></label>
              <label>Repair details<input name="note" required maxLength={90} /></label>
              <button disabled={busy}>Complete rework</button>
            </form>}
          {access.qa && ticket?.status !== "Awaiting repair" &&
            (current.partial_hold || !["Cutting", "Sewing"].includes(current.next)) && <form key={"qc/" + current.barcode + current.qc_revision} className="row wrap-row" onSubmit={submit(form => ({
            kind: "Bundle QC", barcode: current.barcode, result: text(form, "result"), note: text(form, "note"),
          }))}>
            <label>QC result<select name="result">
              {(current.next === "Bundle QC" || current.qc_hold) && <option>Pass</option>}<option>Hold</option>
            </select></label>
            <label>Inspection note<input name="note" required maxLength={90} /></label>
            <button className="primary" disabled={busy}>{ticket?.status === "Awaiting QA" ? "Save QA reinspection" : current.partial_hold ? "Save partial bundle QC" : "Save bundle QC"}</button>
          </form>}
          <ul>{current.events.map((event: Values) => <li key={event.id}>
            {event.day} · {event.stage} · {event.result}
            {event.worker ? " · " + operator(event.worker) : " · " + event.note}
            {event.station_code && " · " + event.station_code + " · " + operator(event.station_worker)}
            {event.repair_worker && " · " + operator(event.repair_worker) + " · " + event.repair_minutes + " min"}
          </li>)}</ul>
          </>}
        </>}
      </section>
    </>}
    {panel === "Productivity" && <section className="card sheet stack">
      <h3>Operator output by stage</h3>
      <div className="scroll"><table><thead><tr>
        <th>Operator</th><th>Line</th><th>Operation</th><th>Pieces</th><th>Minutes</th><th>Pieces/hour</th>
      </tr></thead><tbody>{data.output.map((row: Values) =>
        <tr key={row.worker + "/" + row.line + "/" + row.stage}>
          <td>{operator(row.worker)}</td><td>{row.line}</td><td>{row.stage}</td><td>{fmt(row.pieces)}</td>
          <td>{row.minutes}</td><td>{row.pieces_per_hour}</td>
        </tr>
      )}</tbody></table></div>
      {!data.output.length && <p>No recorded output for this order line and month.</p>}
    </section>}
    {panel === "Attendance" && access.hr && <>
      {access.manager && <form className="card sheet stack" onSubmit={submit(form => ({
        kind: "Register operator", code: text(form, "code"), name: text(form, "name"),
        factory: text(form, "factory"), hourly: text(form, "hourly"), overtime_hourly: text(form, "ot"),
      }))}>
        <h3>Register an operator</h3>
        <div className="inputs">
          <label>Operator code<input name="code" required maxLength={90} /></label>
          <label>Operator name<input name="name" required maxLength={90} /></label>
          <label>Factory<select name="factory" defaultValue="" required><option value="">Select factory</option>
            {d.partners.filter(p => p.kind === "Factory" && p.status === "Active").map(p =>
              <option value={p.name} key={p.id}>{p.display_name || p.name}</option>
            )}
          </select></label>
          <label>Hourly rate (BDT)<input name="hourly" type="number" step="0.01" min="0.01" required /></label>
          <label>Overtime hourly rate (BDT)<input name="ot" type="number" step="0.01" min="0.01" required /></label>
        </div>
        <button className="primary" disabled={busy}>Register operator</button>
      </form>}
      <form className="card sheet stack" onSubmit={submit(form => ({
        kind: "Attendance", worker: number(form, "worker"), day: text(form, "day"),
        status: text(form, "status"), regular: number(form, "regular"),
        overtime: number(form, "ot"), note: text(form, "note"),
      }))}>
        <h3>Daily attendance</h3>
        <div className="inputs">
          <label>Operator<select name="worker" defaultValue="" required><option value="">Select operator</option>{workerOptions(workers)}</select></label>
          <label>Attendance date<input name="day" type="date" defaultValue={d.today} max={d.today} required /></label>
          <label>Status<select name="status"><option>Present</option><option>Paid leave</option><option>Absent</option></select></label>
          <label>Regular paid minutes<input name="regular" type="number" min={0} max={1440} required /></label>
          <label>Overtime minutes<input name="ot" type="number" min={0} max={1440} defaultValue={0} required /></label>
          <label>Attendance note<input name="note" required maxLength={90} /></label>
        </div>
        <button className="primary" disabled={busy}>Save attendance</button>
      </form>
      <section className="card sheet scroll"><table><thead><tr>
        <th>Operator</th><th>Date</th><th>Status</th><th>Regular min</th><th>OT min</th><th>Review</th>
      </tr></thead><tbody>{data.attendance.map((row: Values) =>
        <tr key={row.id}>
          <td>{operator(row.worker)}</td><td>{row.day}</td><td>{row.status}</td>
          <td>{row.regular}</td><td>{row.overtime}</td>
          <td>{row.approved ? "Approved" : access.manager ?
            <button disabled={busy} onClick={() => void send({ kind: "Approve attendance", attendance: row.id })}>Approve attendance</button> :
            "Awaiting approval"}</td>
        </tr>
      )}</tbody></table></section>
    </>}
    {panel === "Payroll" && (access.manager || access.finance) && <>
      {access.manager && <form className="card sheet stack" onSubmit={submit(form => ({
        kind: "Revise pay rates", worker: number(form, "worker"), effective: text(form, "effective"),
        hourly: text(form, "hourly"), overtime_hourly: text(form, "ot"), note: text(form, "note"),
      }))}>
        <h3>Revise approved hourly rates</h3>
        <div className="inputs">
          <label>Operator<select name="worker" required defaultValue=""><option value="">Select operator</option>{workerOptions(workers)}</select></label>
          <label>Effective date<input name="effective" type="date" min={d.today} defaultValue={d.today} required /></label>
          <label>Hourly rate (BDT)<input name="hourly" type="number" step="0.01" min="0.01" required /></label>
          <label>Overtime hourly rate (BDT)<input name="ot" type="number" step="0.01" min="0.01" required /></label>
          <label>Reason<input name="note" required maxLength={90} /></label>
        </div>
        <button disabled={busy}>Save pay rates</button>
      </form>}
      {access.finance && <form className="card sheet stack" onSubmit={submit(form => ({
        kind: "Post payroll", worker: number(form, "worker"), start: text(form, "start"),
        end: text(form, "end"), posting: text(form, "posting"), allowance: text(form, "allowance"),
        deduction: text(form, "deduction"), note: text(form, "note"),
      }))}>
        <h3>Post payroll from approved attendance</h3>
        <div className="inputs">
          <label>Operator<select name="worker" defaultValue="" required><option value="">Select operator</option>{workerOptions(workers)}</select></label>
          <label>Period start<input name="start" type="date" defaultValue={month + "-01"} required /></label>
          <label>Period end<input name="end" type="date" max={d.today} required /></label>
          <label>Posting date<input name="posting" type="date" max={d.today} defaultValue={d.today} required /></label>
          <label>Approved allowance (BDT)<input name="allowance" type="number" step="0.01" min={0} defaultValue={0} required /></label>
          <label>Approved deduction (BDT)<input name="deduction" type="number" step="0.01" min={0} defaultValue={0} required /></label>
          <label>Approval reference<input name="note" required maxLength={90} /></label>
        </div>
        <button className="primary" disabled={busy}>Post payroll</button>
      </form>}
      <section className="card sheet stack">
        <h3>Payroll register</h3>
        <a className="btn" href="#Commercial%20%26%20Finance/ledger">Open General Ledger</a>
        {data.payroll.map((pay: Values) => <section key={pay.id} className="stack">
          <h4>PAY-{pay.id} · {operator(pay.worker)} · {pay.start} to {pay.end}</h4>
          <p>Regular BDT {pay.basic} · OT BDT {pay.overtime_pay} · Allowance BDT {pay.allowance} · Deduction BDT {pay.deduction} · Net BDT {pay.net}</p>
          <p>{pay.events[0]?.kind === "Pay payroll" ? "Paid" : pay.events.length ? "Reversed" : "Posted"} · {pay.note}</p>
          {access.finance && !pay.events.length && <form className="row wrap-row" onSubmit={submit(form => ({
            kind: text(form, "action"), payroll: pay.id, posting: text(form, "posting"),
            method: text(form, "method"), note: text(form, "note"),
          }))}>
            <label>Action<select name="action"><option>Pay payroll</option><option>Reverse payroll</option></select></label>
            <label>Posting date<input name="posting" type="date" min={pay.posting} max={d.today} defaultValue={d.today} required /></label>
            <label>Payment method<select name="method"><option>Bank</option><option>Cash</option></select></label>
            <label>Payment reference or reason<input name="note" required maxLength={90} /></label>
            <button disabled={busy}>Save payroll action</button>
          </form>}
        </section>)}
        {!data.payroll.length && <p>No payroll postings for this month.</p>}
      </section>
    </>}
  </div>;
}

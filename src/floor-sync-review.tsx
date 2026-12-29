import { useEffect, useState, type FormEvent } from "react";
import { api, fmt, type Values } from "./data";

export function FloorSyncReview({ order, line, offline, revision, operator, onDecision }: {
  order: number;
  line: number;
  offline: boolean;
  revision: string;
  operator: (id: number) => string;
  onDecision: () => Promise<void>;
}) {
  const path = "factory-floor/sync-review";
  const [conflicts, setConflicts] = useState<Values[]>();
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (offline) return;
    let active = true;
    api(path + "?order=" + order + "&line=" + line)
      .then(result => { if (active) setConflicts(result.conflicts); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [order, line, offline, revision, refresh]);

  async function decide(event: FormEvent<HTMLFormElement>, conflict: Values) {
    event.preventDefault();
    const action = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value;
    if (!action || offline || busy) return;
    const note = new FormData(event.currentTarget).get("note");
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(path + "/" + conflict.id, {
        action, note, events: Object.fromEntries(Object.entries(conflict.bundles as Record<string, Values>)
          .map(([code, bundle]) => [code, bundle.event.id])),
      });
      setConflicts(rows => rows?.filter(row => row.id !== conflict.id));
      setNotice("Conflict #" + conflict.id + " resolved.");
      await onDecision();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRefresh(value => value + 1);
      setBusy(false);
    }
  }

  return <section className="card sheet stack">
    <div className="row wrap-row">
      <h3>Offline Sync Review Queue</h3>
      <button disabled={offline || busy} onClick={() => {
        setError("");
        setRefresh(value => value + 1);
      }}>Refresh queue</button>
    </div>
    {offline && <p>Reconnect to review conflicts.</p>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
    {!conflicts && !offline && !error && <p>Loading conflicts…</p>}
    {conflicts?.length === 0 && <p>No unresolved conflicts for this order line.</p>}
    {conflicts?.map(conflict => {
      const data = conflict.data;
      const summary = [
        data.kind, data.stage, data.code, data.result,
        data.shift && "Shift #" + data.shift,
        data.worker && operator(data.worker),
        data.minutes && fmt(data.minutes) + " min",
        data.moving_pieces && fmt(data.moving_pieces) + " pcs to move",
        data.hold_remainder && "Hold remainder",
        data.completed_at && data.completed_at.replace("T", " ") + " Dhaka",
      ].filter(Boolean).join(" · ");
      return <form key={conflict.id} className="stack" onSubmit={event => void decide(event, conflict)}>
        <h4>Conflict #{conflict.id} · {summary}</h4>
        <p>{conflict.by} · {new Date(conflict.at).toLocaleString()}</p>
        {(data.note || data.reason) && <p>{data.note || data.reason}</p>}
        <div className="scroll"><table>
          <thead><tr><th>Scanned barcode</th><th>Recorded bundle</th><th>Scanned / current event</th></tr></thead>
          <tbody>{Object.entries(conflict.bundles as Record<string, Values>).map(([code, bundle]) => (
            <tr key={code}>
              <td>{code}</td>
              <td>{bundle.barcode} · {fmt(bundle.quantity)} pcs · {bundle.rejected ? "Rejected" : bundle.qc_hold ? "QC hold" : "No bundle QC hold"}
                {bundle.superseded_by.length ? " · Replaced by " + bundle.superseded_by.map((id: number) => "MPB-" + id).join(", ")
                  : " · " + (bundle.next || "Completed") + (bundle.route ? " · " + bundle.route.next_index + " stations completed" : "")}
              </td>
              <td>{conflict.expected[code]} / {bundle.event.id}
                {bundle.event.id > 0 && <small> · {bundle.event.stage} {bundle.event.result} · {bundle.event.by}</small>}
              </td>
            </tr>
          ))}</tbody>
        </table></div>
        <p>Keeping the recorded state discards this pending action and its dependent scans.
          {["Split bundle", "Merge bundles"].includes(data.kind) && " Retire any temporary labels printed for this action."}
          {Object.values(conflict.bundles as Record<string, Values>).some(bundle => bundle.superseded_by.length > 0) &&
            " Scan the replacement labels to record any remaining work."}
        </p>
        <label>Resolution note <input name="note" required maxLength={90} disabled={offline || busy || !conflict.can_keep} /></label>
        <div className="row wrap-row">
          <button type="submit" value="Keep recorded state" disabled={offline || busy || !conflict.can_keep}>
            Keep recorded state
          </button>
          <button type="submit" value="Apply pending action" disabled={offline || busy || !conflict.can_apply}>
            Apply pending action
          </button>
        </div>
      </form>;
    })}
  </section>;
}

import { useEffect, useState } from "react";
import { api, type Values } from "./data";

export function CuttingLays({ order, line, sizes, records, canPlan, busy, version, save }: {
  order: number;
  line: number;
  sizes: string[];
  records: Values[];
  canPlan: boolean;
  busy: boolean;
  version: string;
  save: (data: Values) => Promise<void>;
}) {
  const [rolls, setRolls] = useState<Values[]>([]);
  const [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    if (canPlan) api("factory-floor/rolls?order=" + order + "&line=" + line)
      .then(data => { if (active) { setRolls(data.rolls); fail(""); } })
      .catch(err => { if (active) fail(err.message); });
    return () => { active = false; };
  }, [order, line, canPlan, version]);

  const usable = rolls.filter(roll => roll.qc_status === "Pass" && Number(roll.remaining_metres) > 0);
  return <section className="card sheet stack">
    <h3>Cutting lays</h3>
    {error && <p role="alert">{error}</p>}
    {canPlan && !!usable.length && !!sizes.length && <form key={records.at(-1)?.id || 0}
      className="stack" onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const pieces = sizes.map(size => [size, Number(values.get("size:" + size))] as const)
          .filter(([, count]) => count > 0);
        const used = usable.flatMap(roll => {
          const key = roll.issue + "-" + roll.receipt;
          const metres = String(values.get("metres:" + key));
          if (!Number(metres)) return [];
          const quantity = values.get("quantity:" + key);
          return [{ issue: roll.issue, receipt: roll.receipt, metres, quantity: quantity || null }];
        });
        void save({ kind: "Cutting lay", order, line, reference: values.get("reference"),
          sizes: Object.fromEntries(pieces), rolls: used });
      }}>
      <label>Cutting lay reference<input name="reference" required maxLength={90} /></label>
      <div className="inputs">{sizes.map(size => <label key={size}>{size} pieces
        <input name={"size:" + size} type="number" min={0} />
      </label>)}</div>
      <div className="scroll"><table><thead><tr>
        <th>Issued roll</th><th>Shade lot</th><th>Unused issue</th><th>Metres consumed</th><th>Stock quantity used</th>
      </tr></thead><tbody>{usable.map(roll => {
        const key = roll.issue + "-" + roll.receipt;
        return <tr key={key}>
          <td>{roll.roll_id} · Issue {roll.issue}</td><td>{roll.shade_lot}</td>
          <td>{roll.remaining} {roll.unit} · {roll.remaining_metres} m on roll</td>
          <td><input aria-label={"Metres used from " + roll.roll_id + " issue " + roll.issue}
            name={"metres:" + key} min={0} step="0.001" type="number" /></td>
          <td>{roll.unit === "m" ? "Uses metres entered" :
            <input aria-label={"Stock used from " + roll.roll_id + " issue " + roll.issue}
              name={"quantity:" + key} min={0} step="0.000001" type="number" />}</td>
        </tr>;
      })}</tbody></table></div>
      <button className="primary" disabled={busy}>Save cutting lay</button>
    </form>}
    {canPlan && !usable.length && <p>Issue a QC-passed roll to this factory allocation in Procurement to create a lay.</p>}
    {records.map(lay => <div className="facts" key={lay.id}>
      <strong>{lay.reference} · {lay.shade_lot}</strong>
      <span>{Object.entries(lay.sizes).map(([size, count]) => size + " " + count).join(" / ")} pcs</span>
      <span>{lay.rolls.map((roll: Values) => roll.roll_id + " (" + roll.metres + " m)").join(", ")}</span>
      {lay.held_rolls.length > 0 && <b role="status">Fabric QC hold · {lay.held_rolls.join(", ")}</b>}
    </div>)}
  </section>;
}

export function FabricImpact({ open }: { open: (row: Values) => void }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<Values[]>();
  const [error, fail] = useState("");
  const [busy, setBusy] = useState(false);
  return <section className="card sheet stack">
    <h3>Find affected cartons</h3>
    <form className="row wrap-row" onSubmit={async event => {
      event.preventDefault();
      setBusy(true);
      fail("");
      setRows(undefined);
      try {
        setRows((await api("factory-floor/impact?" + new URLSearchParams({ query }))).cartons);
      } catch (err) {
        fail((err as Error).message);
      } finally {
        setBusy(false);
      }
    }}>
      <label>Roll ID, barcode or shade lot<input required maxLength={90} value={query}
        onChange={event => setQuery(event.target.value)} /></label>
      <button disabled={busy}>Find cartons</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {rows?.length === 0 && <p>No linked cartons found.</p>}
    {rows && rows.length > 0 && <div className="scroll"><table><thead><tr>
      <th>PO / factory</th><th>Shipment</th><th>Carton</th><th>Matching bundles</th><th>Status</th>
    </tr></thead><tbody>{rows.map(row =>
      <tr key={[row.order, row.line, row.booking, row.number].join("/")}>
        <td>{row.po} / {row.factory}</td>
        <td><button onClick={() => open(row)}>{row.consignment}</button></td>
        <td>{row.number}</td><td>{row.bundles.map((item: Values) => item.barcode).join(", ")}</td>
        <td>{row.dispatched ? "Dispatched" : "Booked"}{row.held ? " · QC hold" : ""}</td>
      </tr>
    )}</tbody></table></div>}
  </section>;
}

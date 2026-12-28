import { permits } from "./data";
import { useEffect, useState, type FormEvent } from "react";
import { api, fmt, type Values } from "./data";
import type { Panel } from "./work";

type Carton = {
  first: number;
  last: number;
  sizes: Record<string, number>;
  net_kg: string;
  gross_kg: string;
  marks: string;
  dimensions_cm: string;
};
type BundleLink = { carton: number; bundle: number; pieces: number };

const emptyCarton = (first = 1): Carton => ({
  first, last: first, sizes: {}, net_kg: "", gross_kg: "", marks: "", dimensions_cm: "",
});
const fields = [
  ["invoice_number", "Invoice number"],
  ["issued", "Invoice date", "date"],
  ["exporter", "Exporter name"],
  ["exporter_address", "Exporter address"],
  ["buyer_address", "Buyer address"],
  ["description", "Goods description"],
  ["origin", "Country of origin"],
  ["destination", "Destination"],
  ["trade_term", "Trade term and place"],
  ["hs_code", "HS code", "optional"],
  ["contract_reference", "Sales contract reference", "optional"],
];

function PackingForm({ data, save, busy, today }: {
  data: Values;
  save: (body: Values) => void;
  busy: boolean;
  today: string;
}) {
  const pack = data.pack || {};
  const [cartons, setCartons] = useState<Carton[]>(pack.cartons || [emptyCarton()]);
  const [links, setLinks] = useState<BundleLink[]>(pack.bundle_links || []);
  const [linkError, setLinkError] = useState("");
  const traced = !!data.trace?.required;
  function addLink(form: HTMLFormElement) {
    const fields = new FormData(form);
    const carton = Number(fields.get("traceCarton"));
    const barcode = String(fields.get("traceBarcode")).trim().toUpperCase().replace(/^\]C0/, "");
    const pieces = Number(fields.get("tracePieces"));
    if (!Number.isSafeInteger(carton) || carton < 1 || !/^MPB-[1-9][0-9]{0,11}$/.test(barcode) ||
        !Number.isSafeInteger(pieces) || pieces < 1) {
      setLinkError("Enter a carton number, bundle barcode and positive piece count.");
      return;
    }
    const bundle = Number(barcode.slice(4));
    const existing = links.findIndex(row => row.carton === carton && row.bundle === bundle);
    setLinks(existing < 0 ? [...links, { carton, bundle, pieces }] :
      links.map((row, i) => i === existing ? { carton, bundle, pieces } : row));
    setLinkError("");
    const entry = form.elements.namedItem("traceBarcode") as HTMLInputElement;
    entry.value = "";
    entry.focus();
  }
  const sizes = Object.keys(data.sizes);
  const total = cartons.reduce(
    (sum, row) => sum + Math.max(row.last - row.first + 1, 0) *
      Object.values(row.sizes).reduce((subtotal, quantity) => subtotal + quantity, 0),
    0,
  );
  const patch = (index: number, changes: Partial<Carton>) =>
    setCartons((items) => items.map((item, i) => i === index ? { ...item, ...changes } : item));
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    for (const key of ["traceCarton", "traceBarcode", "tracePieces"]) fields.delete(key);
    save({
      ...Object.fromEntries(fields),
      kind: "Export document pack",
      cartons: cartons.map((row) => ({
        ...row,
        sizes: Object.fromEntries(Object.entries(row.sizes).filter(([, quantity]) => quantity > 0)),
      })),
      bundle_links: links,
    });
  };
  return (
    <form className="card sheet stack" onSubmit={submit}>
      <h3>Packing list and commercial invoice</h3>
      <div className="inputs">
        {fields.map(([key, label, type]) => (
          <label key={key}>{label}
            <input name={key} type={type === "date" ? "date" : "text"}
              required={type !== "optional"}
              max={type === "date" ? today : undefined}
              maxLength={key.endsWith("_address") ? 240 : key === "hs_code" ? 25 : 90}
              defaultValue={pack[key] ?? (key === "issued" ? today : key === "origin" ? "Bangladesh" : "")} />
          </label>
        ))}
        <label>Export L/C
          <select name="credit" defaultValue={pack.credit || ""}>
            <option value="">No L/C selected</option>
            {data.credits.map((credit: Values) => (
              <option key={credit.key} value={credit.key}>{credit.reference} · {credit.currency} {credit.amount} · last shipment {credit.last_shipment}</option>
            ))}
          </select>
        </label>
      </div>
      <h3>Carton ranges</h3>
      <p>Use one row per carton or range of identical cartons. Enter sizes and weights per carton.</p>
      {sizes.length === 0 && <p role="alert">Approve a PO size breakdown to enter the packing list.</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>First carton</th><th>Last carton</th>
            {sizes.map((size) => <th key={size}>{size} / carton</th>)}
            <th>Net kg</th><th>Gross kg</th><th>Marks</th><th>Dimensions cm</th><th />
          </tr></thead>
          <tbody>
            {cartons.map((row, index) => (
              <tr key={index}>
                {(["first", "last"] as const).map((key) => (
                  <td key={key}><input aria-label={(key === "first" ? "First" : "Last") + " carton, row " + (index + 1)}
                    type="number" min="1" max="100000" value={row[key] || ""} required
                    onChange={(e) => patch(index, { [key]: Number(e.target.value) })} /></td>
                ))}
                {sizes.map((size) => (
                  <td key={size}><input aria-label={size + " per carton, row " + (index + 1)}
                    type="number" min="0" value={row.sizes[size] || ""}
                    onChange={(e) => patch(index, { sizes: { ...row.sizes, [size]: Number(e.target.value) } })} /></td>
                ))}
                {(["net_kg", "gross_kg", "marks", "dimensions_cm"] as const).map((key) => {
                  const weight = key.endsWith("_kg");
                  const label = { net_kg: "Net kg", gross_kg: "Gross kg", marks: "Marks", dimensions_cm: "Dimensions cm" }[key];
                  return <td key={key}><input aria-label={label + ", row " + (index + 1)}
                    type={weight ? "number" : "text"} required={weight}
                    min={weight ? "0.001" : undefined} step={weight ? "0.001" : undefined}
                    maxLength={key === "dimensions_cm" ? 40 : 90}
                    value={row[key]} onChange={(e) => patch(index, { [key]: e.target.value })} /></td>;
                })}
                <td>{cartons.length > 1 && <button type="button" aria-label={"Remove carton row " + (index + 1)}
                  onClick={() => setCartons((items) => items.filter((_, i) => i !== index))}>Remove</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="between">
        <b role="status">{fmt(total)} of {fmt(data.booking.quantity)} pieces in cartons</b>
        <button type="button" disabled={cartons.length >= 200}
          onClick={() => setCartons((items) => [...items, emptyCarton(items.at(-1)!.last + 1)])}>Add carton range</button>
      </div>
      {traced && <fieldset className="stack" disabled={!!data.dispatch || busy}>
        <legend>Assign bundles to cartons</legend>
        <div className="row wrap-row">
          <label>Carton number<input name="traceCarton" type="number" min={1} /></label>
          <label>Packed bundle barcode<input name="traceBarcode" maxLength={32} autoComplete="off"
            onKeyDown={event => {
              if (event.key === "Enter") { event.preventDefault(); if (event.currentTarget.form) addLink(event.currentTarget.form); }
            }} /></label>
          <label>Bundle pieces in carton<input name="tracePieces" type="number" min={1} /></label>
          <button type="button" onClick={event => { if (event.currentTarget.form) addLink(event.currentTarget.form); }}>Add bundle link</button>
        </div>
        {linkError && <p role="alert">{linkError}</p>}
        {links.map((row, i) => <div className="facts" key={row.carton + "/" + row.bundle}>
          <span>Carton {row.carton} · MPB-{row.bundle} · {row.pieces} pcs</span>
          <button type="button" onClick={() => setLinks(links.filter((_, index) => index !== i))}>Remove link</button>
        </div>)}
      </fieldset>}
      <button className="primary" disabled={busy || total !== data.booking.quantity || !sizes.length ||
        traced && links.reduce((sum, link) => sum + link.pieces, 0) !== total}>Save export documents</button>
    </form>
  );
}

function UDForm({ data, today, busy, save }: {
  data: Values;
  today: string;
  busy: boolean;
  save: (body: Values) => void;
}) {
  const submitted = data.ud?.state === "Submitted" && data.ud.pack_revision === data.pack?.revision;
  const [state, setState] = useState(submitted ? "Approved" : "Submitted");
  return (
    <form className="card sheet stack" onSubmit={(event) => {
      event.preventDefault();
      save({ ...Object.fromEntries(new FormData(event.currentTarget)), kind: "UD reference" });
    }}>
      <h3>Record UD portal reference</h3>
      <div className="inputs">
        <label>Authority
          <select name="authority" defaultValue={data.ud?.authority || "BGMEA"}>
            {["BGMEA", "BKMEA"].map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label>Status
          <select name="state" value={state} onChange={(event) => setState(event.target.value)}>
            {(submitted ? ["Approved", "Returned"] : ["Submitted"]).map((option) => <option key={option}>{option}</option>)}
          </select>
        </label>
        <label>Application reference<input name="application" required maxLength={90} defaultValue={submitted ? data.ud.application : ""} readOnly={submitted} /></label>
        {state === "Approved" && <label>Approved UD number<input name="approval" required maxLength={90} /></label>}
        <label>Reference date<input name="event_date" type="date" max={today} defaultValue={today} required /></label>
        <label>Portal receipt or evidence reference<input name="evidence" required maxLength={90} /></label>
      </div>
      <button className="primary" disabled={busy}>Save UD reference</button>
    </form>
  );
}

export function ExportDocs({ p, scopeKey, booking }: { p: Panel; scopeKey: string; booking: number }) {
  const [order, line] = scopeKey.split("-").map(Number);
  const scope = { order, line, booking };
  const [data, setData] = useState<Values>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const read = () => api("export-docs/read", scope);
  useEffect(() => {
    let active = true;
    read().then((result) => { if (active) { setData(result); setError(""); } })
      .catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [scopeKey, booking, p.d.revision]);

  const operate = async (operation: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The request could not be completed.");
    } finally {
      setBusy(false);
    }
  };
  const save = (values: Values) => operate(async () => {
    await api("export-docs/save", { ...scope, version: data!.version, revision: data!.revision, data: values });
    setData(await read());
    await p.reload();
    p.notify(values.kind === "Shipment release" ? "Shipment release signed off" :
      values.kind === "UD reference" ? "UD reference saved" : "Export documents saved");
  });
  const download = (document: string) => operate(async () => {
    const file = await api("export-docs/download", { ...scope, document }, true);
    const href = URL.createObjectURL(file);
    const anchor = window.document.createElement("a");
    anchor.href = href;
    anchor.download = document.toLowerCase().replaceAll(" ", "-") + "-" + order + "-" + booking +
      (document === "UD worksheet" ? ".xlsx" : ".pdf");
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(href), 60000);
  });
  const commercial = permits(p.id, "Commercial");
  const canTrack = commercial && data?.pack &&
    (data.pack.lc_reference || data.pack.contract_reference) &&
    (data.ud?.state !== "Approved" || data.ud.pack_revision !== data.pack.revision);
  return (
    <div className="merch stack">
      <div className="row">
        <button onClick={() => p.go("Shipment Management/" + scopeKey)}>Back to shipment</button>
        <button disabled={busy} onClick={() => operate(async () => setData(await read()))}>Refresh documents</button>
      </div>
      {error && <p className="card pad" role="alert">{error}</p>}
      {!data ? !error && <p>Loading export documents…</p> : <>
        <section className="card sheet stack">
          <h2>Export documents</h2>
          <div className="facts">
            <strong>{data.po} · {data.booking.consignment}</strong>
            <span>{data.factory} · {data.style} / {data.colour}</span>
            <span>{fmt(data.booking.quantity)} pcs · {data.dispatch ? "Dispatched " + data.dispatch.departed : "Planned for " + data.booking.etd}</span>
            {data.cancelled && <b>Cancelled</b>}
          </div>
          {data.pack && <div className="facts">
            <b>{data.pack.invoice_number}</b>
            <span>{data.pack.carton_count} cartons · {data.pack.net_kg} kg net · {data.pack.gross_kg} kg gross</span>
            <b>{data.pack.terms.currency} {data.pack.total}</b>
            <span>Revision {data.pack.revision}</span>
          </div>}
          {data.pack && !data.cancelled && <div className="row wrap-row">
            <button disabled={busy} onClick={() => download("Packing list")}>Packing list PDF</button>
            <button disabled={busy} onClick={() => download("Commercial invoice")}>Commercial invoice PDF</button>
            <button disabled={busy} onClick={() => download("UD worksheet")}>UD worksheet XLSX</button>
          </div>}
        </section>
        {data.trace?.required && <section className="card sheet stack">
          <h3>Carton traceability</h3>
          {data.trace.cartons.length === 0 && <p>Assign packed bundles to cartons in the packing list.</p>}
          {data.trace.cartons.map((carton: Values) => <div className="facts" key={carton.number}>
            <strong>Carton {carton.number} · {carton.held ? "QC hold" : "Clear"}</strong>
            {carton.bundles.map((item: Values) => <span key={item.bundle}>
              {item.barcode} · {item.pieces} pcs / {item.size} · {item.lay} · {item.shade_lot} · Rolls {item.rolls.join(", ")}
              {item.held_rolls.length > 0 && " · Held rolls " + item.held_rolls.join(", ")}
              {item.bundle_hold && " · Bundle hold"}
            </span>)}
          </div>)}
          {data.dispatch && data.trace.cartons.some((carton: Values) => carton.held) &&
            <p role="alert">Affected cartons are already dispatched.</p>}
        </section>}
        <section className="card sheet stack">
          <h3>Mandatory shipment release checklist</h3>
          <p>{data.released ? "Commercial release signed off" : "Waiting for shipment release"}</p>
          <ul>{data.checklist.map((check: Values) => (
            <li key={check.label}>{data.dispatch && data.released || check.ok ? "Ready" : "Pending"} · {check.label}</li>
          ))}</ul>
          {data.release && <p>Signed by {data.release.by} · {data.release.note}</p>}
          {commercial && !data.cancelled && !data.dispatch && (
            <>
              <form className="row wrap-row" key={String(data.policy.require_lc) + String(data.policy.require_ud)}
                onSubmit={event => {
                  event.preventDefault();
                  const values = new FormData(event.currentTarget);
                  operate(async () => {
                    await api("shipment-policy", {
                      buyer: data.buyer, require_lc: values.has("require_lc"), require_ud: values.has("require_ud"),
                    });
                    setData(await read());
                    p.notify("Buyer shipment policy saved");
                  });
                }}>
                <label><input type="checkbox" name="require_lc" defaultChecked={data.policy.require_lc} /> Require L/C for {data.buyer}</label>
                <label><input type="checkbox" name="require_ud" defaultChecked={data.policy.require_ud} /> Require approved UD</label>
                <button disabled={busy}>Save buyer shipment policy</button>
              </form>
              {!data.released && <form className="row wrap-row" onSubmit={event => {
                event.preventDefault();
                save({ kind: "Shipment release", note: new FormData(event.currentTarget).get("note") });
              }}>
                <label>Release note<input name="note" required maxLength={120} /></label>
                <button className="primary" disabled={busy || data.checklist.some((check: Values) => !check.ok)}>Sign off shipment release</button>
              </form>}
            </>
          )}
        </section>
        <section className="card sheet stack">
          <h3>LC discrepancy check</h3>
          {data.discrepancies.length ? <ul>
            {data.discrepancies.map((issue: Values) => <li key={issue.code}>{issue.message}</li>)}
          </ul> : <p>{data.pack?.credit ? "No discrepancy found in the recorded terms checked." : "No export L/C selected for this shipment."}</p>}
          <p>Review the full credit and required documents with the bank before presentation.</p>
        </section>
        {(p.can || commercial) && !data.cancelled && <PackingForm key={data.pack?.revision || "new"} {...{ data, busy, save }} today={p.d.today} />}
        <section className="card sheet stack">
          <h3>UD reference history</h3>
          <p>Use the worksheet to prepare the application in the relevant portal.</p>
          {data.ud_history.length ? data.ud_history.map((entry: Values) => (
            <div className="facts" key={entry.revision}>
              <strong>{entry.authority} · {entry.state}</strong>
              <span>{entry.application}{entry.approval && " · " + entry.approval}</span>
              <span>{entry.event_date} · {entry.evidence} · Export pack #{entry.pack_revision}</span>
            </div>
          )) : <p>No portal reference recorded.</p>}
        </section>
        {canTrack && !data.cancelled && <UDForm key={data.ud?.revision || "new"} {...{ data, busy, save }} today={p.d.today} />}
      </>}
    </div>
  );
}

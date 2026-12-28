import { useEffect, useState } from "react";
import { CheckCheck, Plus, ArrowRight, LockKeyhole } from "lucide-react";
import {
  api,
  type Order,
  type Line,
  type Data,
  type Values,
  type Issue,
  day,
  fmt,
  factoryName,
  display,
  timestamp,
  partnerContact,
  whatsappUrl,
} from "./data";
import { Badge, Empty, Meter } from "./shared";
type Props = {
  o: Order;
  l: Line;
  i: number;
  tab: string;
  d: Data;
  can: boolean;
  review: boolean;
  events: Values[];
  docId: number;
  busy: boolean;
  update: (a: Values) => void;
  split: (a: Values) => void;
  showModal: (s: string, a?: Values) => void;
  detail: (o: Order, i: number, t: string, id?: number) => void;
};
const PROD_KEYS = new Set([
  "pp",
  "allocation",
  "ref",
  "color",
  "clarify",
  "qty",
  "sizes",
  "gsm",
]);
function sourceFor(a: Issue, l: Line): "Buyer" | "Supplier" | "" {
  if (
    ["sizes", "pack"].includes(a.key) &&
    a.title !== "Size breakdown mismatch" &&
    a.title !== "Packaging mismatch"
  )
    return "Buyer";
  if (["ref", "color"].includes(a.key))
    return l.buyer[a.key] !== l.docs[0].values[a.key] ? "Buyer" : "Supplier";
  if (a.key === "clarify" || a.title === "Below cut quantity") return "Buyer";
  if (
    ["qty", "sizes", "delivery", "pack", "price", "currency", "gsm"].includes(
      a.key,
    )
  )
    return "Supplier";
  return "";
}
function shortcutLabel(a: Issue, kind: "Buyer" | "Supplier") {
  if (a.key === "sizes" && kind === "Buyer") return "Add Buyer size breakdown";
  if (a.key === "qty" && kind === "Supplier") return "Add Supplier reply";
  return `Add ${kind} evidence`;
}
function Revisions({
  o,
  l,
  i,
  d,
  detail,
}: Pick<Props, "o" | "l" | "i" | "d" | "detail">) {
  const [preview, setPreview] = useState<Values>();
  const [failure, setFailure] = useState("");
  const [quantity, simulate] = useState("");
  const [revision, select] = useState("current");
  useEffect(() => {
    let live = true;
    setFailure("");
    setPreview(undefined);
    api(
      "orders/" +
        o.id +
        "/revisions/" +
        i +
        (quantity ? "?quantity=" + quantity : ""),
    )
      .then((data) => {
        if (live) {
          if (data.version !== o.version)
            setFailure("Order changed. Refresh to review the latest version.");
          else setPreview(data);
        }
      })
      .catch((e) => {
        if (live) setFailure(e.message);
      });
    return () => {
      live = false;
    };
  }, [o.id, o.version, i, quantity]);
  if (failure) return <p role="alert">{failure}</p>;
  if (!preview) return <p role="status">Checking order changes…</p>;
  const revisions: Values[] = preview.revisions;
  const event = revisions.find((x) => String(x.version) === revision);
  const original = l.docs[0].values;
  const before = event ? event.before : preview.baseline;
  const after = event ? event.after : preview.proposed;
  const source = (n: number) => (
    <button
      type="button"
      className="link"
      onClick={() => detail(o, i, "Documents", n)}
    >
      #{n}
    </button>
  );
  const signed = (n: number | string) => (Number(n) > 0 ? "+" + n : String(n));
  const currency = preview.baseline.currency;
  return (
    <div className="stack merch revisions">
      <section className="card">
        <div className="heading">
          <h2>PO revisions</h2>
          <select
            value={revision}
            aria-label="Compare revision"
            onChange={(e) => select(e.target.value)}
          >
            <option value="current">Current proposal</option>
            {revisions.map((r) => (
              <option value={r.version} key={r.version}>
                Approved v{r.version} · {timestamp(r.at)}
              </option>
            ))}
          </select>
        </div>
        <div className="sheet">
          <strong>
            {o.ref} · {l.style} · {l.color}
          </strong>
          {event ? (
            <p>
              {event.reason} · {event.actor} · {timestamp(event.at)} Dhaka
            </p>
          ) : (
            <p>
              Compare the latest request with approved fields. Unapproved fields
              use the original PO. {quantity && "Quantity is simulated."}
            </p>
          )}
          <div className="row wrap-row">
            Original {source(1)}
            {l.docs
              .filter((x) => x.kind === "Buyer")
              .map((x) => (
                <span key={x.id}>
                  Buyer {source(x.id)} · {day(x.date, true)}{" "}
                  {x.rejected ? "· Rejected" : ""}
                </span>
              ))}
          </div>
        </div>
        <div className="scroll comparison">
          <table>
            <thead>
              <tr>
                {[
                  "Field",
                  "Original",
                  event ? "Before" : "Baseline",
                  event ? "Approved" : quantity ? "Scenario" : "Proposed",
                  "Evidence",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(d.labels)
                .filter(
                  ([k]) =>
                    original[k] != null ||
                    before[k] != null ||
                    after[k] != null,
                )
                .map(([k, label]) => {
                  const changed =
                    display(before[k], k, before) !==
                    display(after[k], k, after);
                  const ids = event
                    ? Object.values<number>(event.after._sources?.[k] || {})
                    : quantity && k === "qty"
                      ? []
                      : [l.links.Buyer[k], l.links.Supplier[k]].filter(Boolean);
                  return (
                    <tr key={k}>
                      <td>{label}</td>
                      <td data-label="Original">
                        {display(original[k], k, original)}
                      </td>
                      <td data-label={event ? "Before" : "Baseline"}>
                        {display(before[k], k, before)}
                      </td>
                      <td
                        data-label={
                          event
                            ? "Approved"
                            : quantity
                              ? "Scenario"
                              : "Proposed"
                        }
                      >
                        {changed ? (
                          <strong className="delta-value">
                            {display(after[k], k, after)}
                          </strong>
                        ) : (
                          display(after[k], k, after)
                        )}
                      </td>
                      <td data-label="Evidence">
                        {[...new Set(ids)].map((n) => (
                          <span key={n}>{source(n)} </span>
                        ))}
                        {!ids.length && "—"}
                      </td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
        <footer>
          {event
            ? "Approval reason and values are preserved in History."
            : "Open a document number to check the source before approving changes."}
          <button onClick={() => detail(o, i, "Verification")}>
            Open verification
          </button>
        </footer>
      </section>
      {!event && (
        <section className="card sheet stack">
          <div className="between">
            <h2>Change impact</h2>
            <Badge
              text={quantity ? "Simulation" : "Current proposal"}
              tone="blue"
            />
          </div>
          <form
            className="impact-form"
            onSubmit={(e) => {
              e.preventDefault();
              simulate(String(new FormData(e.currentTarget).get("qty")));
            }}
          >
            <label>
              Scenario quantity
              <input
                type="number"
                name="qty"
                required
                min={1}
                max={10000000}
                defaultValue={after.qty}
              />
            </label>
            <button className="primary">Calculate impact</button>
            {quantity && (
              <button type="button" onClick={() => simulate("")}>
                Reset
              </button>
            )}
          </form>
          <div className="impact-grid" aria-live="polite">
            {[
              ["Quantity change", signed(preview.quantityDelta) + " pcs"],
              [
                "Order value (excl. pack)",
                preview.valueDelta == null
                  ? "Reprice"
                  : currency + " " + signed(preview.valueDelta),
              ],
              [
                "Material cost change",
                preview.materialDelta == null
                  ? "No estimate"
                  : currency + " " + signed(preview.materialDelta),
              ],
              [
                "Total cost change",
                preview.costDelta == null
                  ? "No estimate"
                  : currency + " " + signed(preview.costDelta),
              ],
              [
                "Delivery target",
                day(preview.target, true) +
                  " (" +
                  signed(preview.daysDelta) +
                  "d)",
              ],
              [
                "Packing required",
                preview.daily == null
                  ? fmt(preview.remaining) + " pcs left"
                  : fmt(preview.daily) + " pcs/day",
              ],
            ].map(([k, v]) => (
              <div key={k}>
                <small>{k}</small>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          {!!preview.materials.length && (
            <>
              <h3>Material requirements</h3>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Material</th>
                      <th>Required</th>
                      <th>Change</th>
                      {preview.materials[0].ordered != null && (
                        <>
                          <th>Ordered</th>
                          <th>Committed</th>
                          <th>PO gap</th>
                        </>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.materials.map((m: Values) => (
                      <tr key={m.item + "/" + m.unit}>
                        <td>
                          {m.item} · {m.unit}
                        </td>
                        <td>{m.required}</td>
                        <td>{signed(m.delta)}</td>
                        {m.ordered != null && (
                          <>
                            <td>{m.ordered}</td>
                            <td>{m.committed}</td>
                            <td>{signed(m.gap)}</td>
                          </>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {preview.materials[0].ordered != null && (
                <small>
                  PO gap is required less ordered for this line. Committed stock
                  includes reserved and issued quantities. Review stock before
                  purchasing.
                </small>
              )}
            </>
          )}
          {!!preview.risks.length && (
            <div className="impact-notes">
              <h3>Review before approval</h3>
              <ul>
                {preview.risks.map((r: string) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
          <small>
            Estimates use the current BOM and unit costs, with calendar days
            including today. A simulation leaves orders, stock and accounts
            unchanged.
          </small>
        </section>
      )}
    </div>
  );
}

type Share = { factory: string; qty: number; sizes: Record<string, number> };

function FactorySplit({
  o, l, i, d, review, busy, split, detail,
}: Pick<Props, "o" | "l" | "i" | "d" | "review" | "busy" | "split" | "detail">) {
  const buyer = l.poBuyer || l.buyer;
  const sizes = Object.keys(buyer.sizes || {});
  const source = l.allocation?.source_line ?? i;
  const group = o.lines
    .map((item, index) => ({ item, index }))
    .filter(({ item, index }) => index === source || item.allocation?.source_line === source);
  const blank = { factory: "", qty: 0, sizes: {} };
  const [shares, setShares] = useState<Share[]>(() => {
    const initial = group.map(({ item }) => ({
      factory: item.factory || o.factory,
      qty: item.buyer.qty,
      sizes: { ...item.buyer.sizes },
    }));
    return l.allocation ? initial : [...initial, blank];
  });
  const [reason, setReason] = useState("");
  const totals = shares.reduce((sum, share) => sum + share.qty, 0);
  const factories = d.partners.filter((item) => item.kind === "Factory" && item.status === "Active");
  const valid = shares.length >= 2 && totals === buyer.qty &&
    shares.every((share) => share.factory && share.qty > 0 && (!sizes.length ||
      sizes.reduce((total, size) => total + (share.sizes[size] || 0), 0) === share.qty)) &&
    sizes.every((size) => shares.reduce((total, share) => total + (share.sizes[size] || 0), 0) === buyer.sizes[size]);
  const patch = (row: number, fields: Partial<Share>) =>
    setShares((items) => items.map((item, index) => index === row ? { ...item, ...fields } : item));

  return (
    <section className="card pad stack">
      <div className="between">
        <h2>Factory split</h2>
        <span>Buyer PO · {fmt(buyer.qty)} pcs</span>
      </div>
      {l.allocation && (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Factory</th><th>Allocated</th><th>Supplier</th><th>Approved</th><th>Packed</th><th>Shipped</th><th>QC</th><th>Shipment</th></tr></thead>
            <tbody>
              {group.map(({ item, index }) => (
                <tr key={index}>
                  <td><button className="link" onClick={() => detail(o, index, "Verification")}>{factoryName(o, item)}</button></td>
                  <td>{fmt(item.buyer.qty)}</td>
                  <td>{item.supplier.qty == null ? "Pending" : fmt(item.supplier.qty)}</td>
                  <td>{item.confirmed.qty == null ? "Pending" : fmt(item.confirmed.qty)}</td>
                  <td>{fmt(item.counts.Packing)}</td>
                  <td>{fmt(item.counts.Shipped)}</td>
                  <td><a href={"#Quality%20Control/" + o.id + "-" + index}>{item.qc_hold ? "On hold" : "Inspections"}</a></td>
                  <td><a href={"#Shipment%20Management/" + o.id + "-" + index}>Consignments</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {review && (
        <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          if (valid) split({
            reason,
            allocations: shares.map((share) => ({
              ...share,
              sizes: Object.fromEntries(sizes.map((size) => [size, share.sizes[size] || 0])),
            })),
          });
        }}>
          <p>Allocate the buyer quantity and every size. Record fresh supplier confirmation for each changed allocation.</p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Factory</th><th>Pieces</th>{sizes.map((size) => <th key={size}>{size} · {buyer.sizes[size]}</th>)}<th /></tr></thead>
              <tbody>
                {shares.map((share, row) => (
                  <tr key={row}>
                    <td>{row < group.length ? share.factory : (
                      <select aria-label={"Factory " + (row + 1)} required value={share.factory} onChange={(event) => patch(row, { factory: event.target.value })}>
                        <option value="">Select factory</option>
                        {factories.filter((item) => item.name === share.factory || !shares.some((other) => other.factory === item.name))
                          .map((item) => <option key={item.id}>{item.name}</option>)}
                      </select>
                    )}</td>
                    <td><input aria-label={"Pieces for allocation " + (row + 1)} type="number" min="1" max={buyer.qty} required
                      value={share.qty || ""} onChange={(event) => patch(row, { qty: Number(event.target.value) })} /></td>
                    {sizes.map((size) => (
                      <td key={size}><input aria-label={size + " for allocation " + (row + 1)} type="number" min="0" max={buyer.sizes[size]}
                        value={share.sizes[size] ?? ""} onChange={(event) => patch(row, { sizes: { ...share.sizes, [size]: Number(event.target.value) } })} /></td>
                    ))}
                    <td>{row >= group.length && shares.length > 2 && (
                      <button type="button" onClick={() => setShares((items) => items.filter((_, index) => index !== row))}>Remove</button>
                    )}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="between">
            <span role="status">{fmt(totals)} / {fmt(buyer.qty)} pieces allocated</span>
            <button type="button" disabled={shares.length >= 10 || shares.length >= factories.length}
              onClick={() => setShares((items) => [...items, blank])}>Add factory</button>
          </div>
          <label>Decision reason<input required maxLength={90} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
          <button className="primary" disabled={busy || !valid} type="submit">Save factory split</button>
        </form>
      )}
    </section>
  );
}

export function Detail({
  o,
  l,
  i,
  tab,
  d,
  can,
  review,
  events,
  docId,
  busy,
  update,
  split,
  showModal,
  detail,
}: Props) {
  const document = (n: number) => detail(o, i, "Documents", n);
  const recordEvidence = (kind: "Buyer" | "Supplier") =>
    showModal("Add evidence", { order: o, i, kind });
  const prodIssues = l.issues.filter((a) => PROD_KEYS.has(a.key));
  const globalBlockers = l.issues.filter((a) =>
    ["ref", "color", "clarify"].includes(a.key),
  );
  const qtyBlockers = l.issues.filter((a) =>
    ["ref", "color", "clarify", "qty", "sizes"].includes(a.key),
  );
  const fieldBlockers = l.issues.filter(
    (a) =>
      !a.key.startsWith("archive") &&
      a.category !== "Task" &&
      a.key !== "review",
  );
  const prodApprovalsReady =
    !prodIssues.length &&
    l.eligible.some((k) => ["qty", "sizes", "gsm"].includes(k));
  const docs = l.docs
    .slice()
    .sort((a, b) => a.date.localeCompare(b.date) || a.id - b.id);
  useEffect(() => {
    if (tab === "Documents" && docId) documentFocus(docId);
  }, [docId, tab]);
  function documentFocus(n: number) {
    window.document
      .getElementById("doc" + n)
      ?.scrollIntoView({ block: "center" });
  }
  if (tab === "Factory split")
    return <FactorySplit key={o.version + "/" + i} {...{ o, l, i, d, review, busy, split, detail }} />;
  if (tab === "PO revisions")
    return (
      <Revisions
        key={d.revision + "/" + o.id + "/" + i}
        {...{ o, l, i, d, detail }}
      />
    );
  if (tab === "Documents")
    return (
      <div className="stack">
        {docs.map((doc) => (
          <section
            key={doc.id}
            id={"doc" + doc.id}
            className={"card pad " + (doc.id === docId ? "focus" : "")}
          >
            <div className="between">
              <h2>
                #{doc.id} ·{" "}
                {doc.kind === "PO" ? "Original purchase order" :
                  doc.kind === "Supplier" && l.allocation && doc.id <= l.allocation.previous_source ?
                    "Supplier · prior to this allocation" : doc.kind} ·{" "}
                {day(doc.date, true)}
              </h2>
              <Badge
                text={
                  doc.rejected
                    ? "Rejected"
                    : doc.archived
                      ? "Archived"
                      : "Unarchived"
                }
                tone={doc.rejected ? "red" : doc.archived ? "green" : "gold"}
              />
            </div>
            <p>
              Recorded by {doc.by} · {timestamp(doc.at)}
            </p>
            <pre>{doc.text}</pre>
            <div className="row">
              {Object.entries(doc.values)
                .filter(([k]) => k !== "before")
                .map(([k, v]) => (
                  <span className="chip" key={k}>
                    {d.labels[k] || k} · {display(v, k, doc.values)}
                  </span>
                ))}
            </div>
            {doc.rejected && <p>Rejection reason · {doc.rejected}</p>}
            <div className="actions">
              {can && !doc.archived && (
                <button
                  disabled={busy}
                  onClick={() => update({ action: "archive", doc: doc.id })}
                >
                  Archive source
                </button>
              )}
              {review && doc.id > 1 && !doc.used && !doc.rejected && (
                <button
                  onClick={() =>
                    showModal("Reject evidence", {
                      action: "reject",
                      doc: doc.id,
                    })
                  }
                >
                  Reject evidence
                </button>
              )}
            </div>
          </section>
        ))}
      </div>
    );
  if (tab === "History")
    return (
      <section className="card">
        {events
          .filter(
            (e) => e.oid === o.id && (e.line === i || e.action === "create"),
          )
          .map((e) => (
            <details key={e.id} className="history">
              <summary>
                <b>
                  v{e.version} · {e.action}
                </b>{" "}
                — {e.reason}
                <small>
                  {e.actor} · {timestamp(e.at)} Dhaka
                </small>
              </summary>
              <div className="grid">
                <div>
                  Before<pre>{JSON.stringify(e.before, null, 2)}</pre>
                </div>
                <div>
                  After<pre>{JSON.stringify(e.after, null, 2)}</pre>
                </div>
              </div>
            </details>
          ))}
      </section>
    );
  if (tab === "Tasks")
    return (
      <section className="card">
        <div className="heading">
          <h2>Dependent tasks</h2>
          {can && (
            <button onClick={() => showModal("New task", { action: "task" })}>
              <Plus />
              New task
            </button>
          )}
        </div>
        {!l.tasks.length && <Empty>No manual tasks for this line.</Empty>}
        {l.tasks.map((t, j) => {
          let locked = t.depends && !l.tasks[t.depends - 1].done;
          return (
            <div className="issue" key={j}>
              <span className="grow">
                <strong>
                  {j + 1}. {t.next}
                </strong>
                <small>
                  {t.owner} · {day(t.due, true)}{" "}
                  {t.depends ? "· Depends on #" + t.depends : ""}{" "}
                  {t.done && "· " + t.done}
                </small>
              </span>
              {t.done ? (
                <Badge text="Completed" tone="green" />
              ) : (
                can && (
                  <button
                    disabled={!!locked}
                    onClick={() =>
                      showModal("Complete task", {
                        action: "complete",
                        doc: j + 1,
                      })
                    }
                  >
                    {locked ? "Blocked" : "Complete"}
                  </button>
                )
              )}
            </div>
          );
        })}
      </section>
    );
  if (tab === "Production")
    return (
      <div className="stack">
        <section className="card pad">
          <h2>Sample workflow</h2>
          <div className="steps">
            {[
              "Awaiting fabric",
              "Fabric approved",
              "Sample made",
              "Sent",
              "Received",
              "Approved",
            ].map((k) => (
              <span key={k} className={l.sample === k ? "current" : ""}>
                {k}
              </span>
            ))}
          </div>
          <p>Current status · {l.sample}</p>
          <div className="actions">
            {can &&
              !d.masked &&
              l.nextStages.map((stage) => (
                <button
                  className="primary"
                  key={stage}
                  disabled={
                    !review &&
                    ["Approved", "Changes needed", "Fabric approved"].includes(
                      stage,
                    )
                  }
                  onClick={() =>
                    showModal("Record sample step", { action: "sample", stage })
                  }
                >
                  {stage}
                  <ArrowRight />
                </button>
              ))}
          </div>
          {!review &&
            l.nextStages.some((s) =>
              ["Approved", "Fabric approved"].includes(s),
            ) && <p>Waiting for merchandiser review.</p>}
        </section>
        <section className="card">
          <div className="heading">
            <h2>Production progress</h2>
            <span>Approved · {fmt(l.confirmed.qty || 0)} pcs</span>
          </div>
          {l.productionHold && (
            <div className="pad guide">
              <p className="inline">
                <LockKeyhole /> <strong>{l.productionHold}</strong>
              </p>
              <ul className="checklist">
                {l.sample !== "Approved" && (
                  <li>
                    <span>✗ Sample not approved yet ({l.sample})</span>
                  </li>
                )}
                {prodIssues.map((a) => {
                  const kind = sourceFor(a, l);
                  return (
                    <li key={a.key}>
                      <span>
                        ✗ <strong>{a.title}</strong> — {a.detail}
                      </span>
                      {can && !d.masked && kind && (
                        <button onClick={() => recordEvidence(kind)}>
                          <Plus />
                          {shortcutLabel(a, kind)}
                        </button>
                      )}
                    </li>
                  );
                })}
                <li>
                  <span>
                    {prodApprovalsReady
                      ? "✓ Ready for Merchandiser approval"
                      : "Who approves: Merchandiser (Verification tab)"}
                  </span>
                  {can && !d.masked && (
                    <div className="row wrap-row">
                      {review && prodApprovalsReady && (
                        <button
                          className="primary"
                          onClick={() =>
                            showModal("Review fields", { action: "approve" })
                          }
                        >
                          <CheckCheck />
                          Approve now
                        </button>
                      )}
                      <button onClick={() => detail(o, i, "Verification")}>
                        Go to Verification
                      </button>
                    </div>
                  )}
                </li>
              </ul>
            </div>
          )}
          {l.shipmentHold && l.shipmentHold !== l.productionHold && (
            <p className="pad danger">
              <LockKeyhole /> {l.shipmentHold}
            </p>
          )}
          {l.consignments && (
            <p className="pad">Record dispatch in Shipment Management.</p>
          )}
          {l.floor_managed && <p className="pad">Production counts come from Factory floor bundle scans.</p>}
          {d.stages.map((k, j) => {
            let v = l.counts[k],
              m = (j ? l.counts[d.stages[j - 1]] : l.confirmed.qty) || 0;
            return (
              <div key={k} className="issue">
                <strong className="grow">{k}</strong>
                <span>
                  {fmt(v)} pcs
                  <small>{fmt((l.confirmed.qty || 0) - v)} remaining</small>
                </span>
                <Meter n={v} total={l.confirmed.qty} />
                {can && (
                  <button
                    disabled={
                      !!l.productionHold ||
                      !!l.floor_managed ||
                      v >= m ||
                      k === "Shipped"
                    }
                    onClick={() =>
                      showModal("Update production", {
                        action: "production",
                        stage: k,
                        min: v + 1,
                        max: m,
                      })
                    }
                  >
                    Update
                  </button>
                )}
              </div>
            );
          })}
        </section>
      </div>
    );
  return (
    <div className="stack">
      <section className="card">
        <div className="heading">
          <h2>Source comparison</h2>
          <div className="row wrap-row">
            <button onClick={() => detail(o, i, "PO revisions")}>
              Review change impact
            </button>
            {review && (
              <button
                onClick={() =>
                  showModal("Request clarification", { action: "clarify" })
                }
              >
                Request clarification
              </button>
            )}
            {review && !!l.eligible.length && (
              <button
                className="primary"
                onClick={() =>
                  showModal("Review fields", { action: "approve" })
                }
              >
                <CheckCheck />
                Review fields
              </button>
            )}
          </div>
        </div>
        {!l.eligible.length && !!fieldBlockers.length && (
          <div className="pad guide danger-box">
            <strong>
              {globalBlockers.length
                ? `Approval blocked for all fields: ${globalBlockers.map((a) => `${a.title} (${a.detail})`).join(" · ")}. Fix this first to unlock approval.`
                : `No fields ready for approval yet: ${fieldBlockers.map((a) => a.title).join(" · ")}.`}
            </strong>
          </div>
        )}
        {!!l.eligible.length && !review && can && (
          <div className="pad guide">
            <span>
              Ready for Merchandiser approval:{" "}
              {l.eligible.map((k) => d.labels[k]).join(", ")}. Switch to
              Merchandiser to approve.
            </span>
          </div>
        )}
        {!!l.eligible.length &&
          !l.confirmed.qty &&
          !l.eligible.includes("qty") &&
          !!qtyBlockers.length && (
            <div className="pad guide">
              <div className="between wrap-row">
                <span>
                  <strong>Quantity locked:</strong>{" "}
                  {qtyBlockers
                    .map((a) =>
                      a.title === "Quantity pending"
                        ? "supplier confirmation needed"
                        : a.title === "Size breakdown missing"
                          ? "size breakdown needed"
                          : a.title.toLowerCase(),
                    )
                    .join(" · ")}
                </span>
                {can && !d.masked && (
                  <div className="row wrap-row">
                    {qtyBlockers.map((a) => {
                      const kind = sourceFor(a, l);
                      return kind ? (
                        <button
                          key={a.key}
                          onClick={() => recordEvidence(kind)}
                        >
                          <Plus />
                          {shortcutLabel(a, kind)}
                        </button>
                      ) : null;
                    })}
                  </div>
                )}
              </div>
            </div>
          )}
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>
                  <button className="link" onClick={() => document(1)}>
                    Original PO ↗
                  </button>
                </th>
                <th>Buyer request</th>
                <th>Supplier reply</th>
                <th>Approved</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(d.labels).map(([k, name]) => {
                let conflict = l.issues.find((a) => a.key === k);
                return (
                  <tr key={k}>
                    <td>
                      <strong>{name}</strong>
                      {l.eligible.includes(k) && (
                        <small className="ok">Ready for review</small>
                      )}
                    </td>
                    {[l.docs[0].values, l.buyer, l.supplier, l.confirmed].map(
                      (obj, j) => {
                        let n =
                          j === 1
                            ? l.links.Buyer[k]
                            : j === 2
                              ? l.links.Supplier[k]
                              : 0;
                        return (
                          <td
                            key={j}
                            className={
                              j === 3
                                ? "approved"
                                : j > 0 && conflict
                                  ? "conflict"
                                  : ""
                            }
                          >
                            {display(obj[k], k, obj)}{" "}
                            {n && n > 1 ? (
                              <button
                                className="link"
                                onClick={() => document(n)}
                              >
                                #{n}
                              </button>
                            ) : null}
                          </td>
                        );
                      },
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <footer>
          Approved cost including packaging{" "}
          <strong>
            {l.total ? l.confirmed.currency + " " + l.total : "Pending"}
          </strong>
        </footer>
      </section>
      <section className="card">
        <div className="heading">
          <h2>
            Open issues and decisions <em>{l.issues.length}</em>
          </h2>
          {!review && can && <small>Approvals require a merchandiser</small>}
        </div>
        {l.issues.map((a) => (
          <div className="issue" key={a.key}>
            <Badge text={a.category} />
            <span className="grow">
              <strong>{a.title}</strong>
              <small>{a.detail}</small>
              {a.next !== a.detail && <p>{a.next}</p>}
            </span>
            <span>
              {a.owner}
              <small className={a.overdue ? "danger" : ""}>
                Due {day(a.due, true)}
              </small>
            </span>
            {a.key.startsWith("archive") ? (
              <button onClick={() => document(+a.key.slice(7))}>
                See source
              </button>
            ) : a.category === "Task" ? (
              <button onClick={() => detail(o, i, "Tasks")}>View tasks</button>
            ) : (
              can && (
                <div className="row wrap-row">
                  {sourceFor(a, l) && (
                    <button
                      onClick={() =>
                        recordEvidence(sourceFor(a, l) as "Buyer" | "Supplier")
                      }
                    >
                      Record evidence
                    </button>
                  )}
                  <button
                    onClick={() =>
                      showModal("Assign follow-up", {
                        action: "follow",
                        key: a.key,
                        issue: a,
                      })
                    }
                  >
                    Assign
                  </button>
                  <a
                    className="btn"
                    href={whatsappUrl(
                      `Follow-up on ${o.code} (${o.ref}) · ${l.style} / ${l.color}\n${a.title}: ${a.detail}\nNext: ${a.next}\nDue: ${day(a.due, true)}`,
                      partnerContact(
                        d,
                        sourceFor(a, l) === "Buyer" ? o.buyer : factoryName(o, l),
                      ),
                    )}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    WhatsApp
                  </a>
                </div>
              )
            )}
          </div>
        ))}
        {!l.issues.length && <Empty>All sources reconciled.</Empty>}
      </section>
    </div>
  );
}

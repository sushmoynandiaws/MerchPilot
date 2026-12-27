import { useEffect } from "react";
import { CheckCheck, Plus, ArrowRight, LockKeyhole } from "lucide-react";
import {
  type Order,
  type Line,
  type Data,
  type Values,
  type Issue,
  day,
  fmt,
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
  showModal: (s: string, a?: Values) => void;
  detail: (o: Order, i: number, t: string, id?: number) => void;
};
const PROD_KEYS = new Set([
  "pp",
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
                {doc.kind === "PO" ? "Original purchase order" : doc.kind} ·{" "}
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
                      v >= m ||
                      (k === "Shipped" && !!(l.shipmentHold || l.consignments))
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
          <div className="row">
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
                        sourceFor(a, l) === "Buyer" ? o.buyer : o.factory,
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

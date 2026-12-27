import { useEffect } from "react";
import { CheckCheck, Plus, ArrowRight, LockKeyhole } from "lucide-react";
import {
  type Order,
  type Line,
  type Data,
  type Values,
  day,
  fmt,
  display,
  timestamp,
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
            <p className="pad">
              <LockKeyhole /> {l.productionHold}
            </p>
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
              )
            )}
          </div>
        ))}
        {!l.issues.length && <Empty>All sources reconciled.</Empty>}
      </section>
    </div>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { api, type Values } from "./data";
import type { Panel } from "./work";
import "./merch.css";
import "./advanced.css";

const label = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase());
const text = (v: any): string =>
  v == null ? "-" : typeof v === "object" ? JSON.stringify(v) : String(v);
function Report({ rows, columns }: { rows: Values[]; columns?: string[] }) {
  const keys =
    columns ||
    Array.from(new Set(rows.flatMap(Object.keys))).filter(
      (k) => !["photo", "attachment"].includes(k),
    );
  return (
    <>
      {!rows.length ? (
        <p className="muted">No records yet.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {keys.map((k) => (
                  <th key={k}>{label(k)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {keys.map((k) => (
                    <td key={k}>{text(r[k])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
function CSV(rows: Values[], name: string) {
  if (!rows.length) return;
  const keys = Array.from(new Set(rows.flatMap(Object.keys))).filter(
    (k) => !["photo", "attachment"].includes(k),
  );
  const safe = (x: any) =>
    '"' +
    (/^\s*[=+@-]/.test(text(x)) ? "'" : "") +
    text(x).replaceAll('"', '""') +
    '"';
  const csv = [keys, ...rows.map((r) => keys.map((k) => r[k]))]
    .map((row) => row.map(safe).join(","))
    .join("\r\n");
  const u = URL.createObjectURL(
    new Blob(["\ufeff", csv], { type: "text/csv" }),
  );
  const a = document.createElement("a");
  a.href = u;
  a.download = name + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
function useLoad(path: string, revision?: string) {
  const [data, set] = useState<any>(),
    [error, fail] = useState("");
  const refresh = async () => {
    try {
      set(await api(path));
      fail("");
    } catch (e: any) {
      fail(e.message);
    }
  };
  useEffect(() => {
    let active = true;
    api(path)
      .then((result) => {
        if (active) {
          set(result);
          fail("");
        }
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [path, revision]);
  return { data, error, refresh };
}
function orderRefs(p: Panel) {
  return p.d.orders.flatMap((o) =>
    o.lines.map((l, i) => ({
      key: o.id + "-" + i,
      order: o.id,
      line: i,
      title: o.ref + " / " + l.style + " / " + l.color,
    })),
  );
}
export function Advanced(p: Panel) {
  if (p.screen === "BI Dashboard" || p.screen === "AI Copilot")
    return <Analytics key={p.screen} {...p} />;
  if (p.screen === "Partner Portals") return <PartnerAdmin {...p} />;
  if (p.screen === "Carrier Tracking") return <Carrier {...p} />;
  if (p.screen === "Company Workspace") return <Company />;
  return <Register key={p.screen} {...p} />;
}
function Register(p: Panel) {
  const proc = p.screen === "Procurement";
  const options = proc
    ? [
        "Supplier",
        "Purchase order",
        "Goods receipt",
        "Stock reservation",
        "Material issue",
        "Release reservation",
      ]
    : ["Milestone", "Milestone update", "Daily production"];
  const { data, error, refresh } = useLoad("advanced", p.d.revision),
    refs = orderRefs(p);
  const [, scopeKey, milestone] = decodeURIComponent(location.hash).split("/");
  const [kind, setKind] = useState(
      !proc && milestone ? "Milestone update" : options[0],
    ),
    [selected, pick] = useState(scopeKey || ""),
    [draft, setDraft] = useState<Values>(milestone ? { milestone } : {}),
    [materials, setMaterials] = useState<Values[]>([]);
  const ref = refs.find((x) => x.key === selected) || refs[0];
  const useScope = [
    "Purchase order",
    "Stock reservation",
    "Milestone",
    "Milestone update",
    "Daily production",
  ].includes(kind);
  useEffect(() => {
    if (!ref || !proc || kind !== "Purchase order") return;
    api("merch/read", { order: ref.order, line: ref.line })
      .then((x) =>
        setMaterials(
          x.rows
            .slice()
            .reverse()
            .find(
              (r: Values) => r.kind === "BOM" && r.revision === x.current_bom,
            )?.requirements || [],
        ),
      )
      .catch(() => setMaterials([]));
  }, [ref?.key, kind, p.d.revision]);
  if (error)
    return (
      <p role="alert">
        {error} <button onClick={refresh}>Retry</button>
      </p>
    );
  if (!data) return <p>Loading register...</p>;
  if (proc && !p.id.full)
    return <p>Central procurement is restricted to full-workspace accounts.</p>;
  const rows: Values[] = data.rows.filter((r: Values) =>
    options.includes(r.kind),
  );
  const schema = data.forms[kind];
  const currentRows = rows.filter(
    (r) => r.order === ref?.order && r.line === ref?.line,
  );
  const choose = (k: string) => {
    setKind(k);
    setDraft({});
  };
  const selectOptions = (k: string): [any, string][] | null => {
    if (k === "supplier" && kind === "Purchase order")
      return rows
        .filter((r) => r.kind === "Supplier")
        .map((r) => [r.name, r.name]);
    if (k === "item" && kind === "Purchase order" && materials.length)
      return materials.map((r) => [
        r.item,
        r.item + " / " + r.unit + " required " + r.required,
      ]);
    if (k === "purchase")
      return rows
        .filter((r) => r.kind === "Purchase order")
        .map((r) => [
          r.revision,
          "#" + r.revision + " " + r.reference + " / " + r.item,
        ]);
    if (k === "reservation")
      return rows
        .filter((r) => r.kind === "Stock reservation")
        .map((r) => [r.revision, "#" + r.revision + " / " + r.quantity]);
    if (k === "milestone")
      return currentRows
        .filter((r) => r.kind === "Milestone")
        .map((r) => [r.revision, r.code + " / " + r.title]);
    return null;
  };
  const fields = Object.entries<Values>(schema.properties).filter(
    ([k]) => !["kind", "order", "line"].includes(k),
  );
  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    p.run(async () => {
      const values = Object.fromEntries(
        new FormData(e.currentTarget),
      ) as Values;
      for (const k of Object.keys(values))
        if (values[k] === "") delete values[k];
      await api("advanced", {
        version: data.version,
        data: {
          kind,
          ...values,
          ...(useScope ? { order: ref.order, line: ref.line } : {}),
        },
      });
      setDraft({});
      await p.reload();
      await refresh();
      p.notify("Saved " + kind);
    });
  };
  return (
    <div className="stack merch advanced">
      <section className="card sheet stack">
        <h3>
          {proc
            ? "Material availability and procurement"
            : "Critical path and production targets"}
        </h3>
        <div className="row">
          {options.map((k) => (
            <button
              key={k}
              className={k === kind ? "primary" : ""}
              onClick={() => choose(k)}
            >
              {k}
            </button>
          ))}
          <button onClick={refresh}>Refresh</button>
        </div>
        {proc ? (
          <>
            <p>
              Stock is calculated from accepted receipts, issues, reservations
              and releases. Purchases and reservations must match a current
              order BOM.
            </p>
            <Report
              rows={data.stock}
              columns={[
                "supplier",
                "item",
                "unit",
                "ordered",
                "incoming",
                "received",
                "on_hand",
                "reserved",
                "available",
              ]}
            />
          </>
        ) : (
          <Gantt rows={data.schedule} />
        )}
      </section>
      {!proc && (
        <section className="card sheet">
          <h3>Daily target vs actual</h3>
          <Report
            rows={rows.filter((r) => r.kind === "Daily production")}
            columns={[
              "order_ref",
              "line",
              "stage",
              "event_date",
              "target",
              "actual",
              "reported_actual",
              "variance",
              "notes",
            ]}
          />
          <p>
            Planning log; actual quantities do not replace approved cumulative
            production records.
          </p>
        </section>
      )}
      {p.can && (!useScope || ref) && (
        <form
          key={kind + ref?.key + data.version}
          className="card sheet stack"
          onSubmit={save}
        >
          <h3>{kind}</h3>
          {useScope && (
            <label>
              Order reference
              <select
                aria-label="Order reference"
                value={ref.key}
                onChange={(e) => {
                  pick(e.target.value);
                  setDraft({});
                }}
              >
                {refs.map((r) => (
                  <option key={r.key} value={r.key}>
                    {r.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {kind === "Purchase order" && (
            <small>
              Current BOM:{" "}
              {materials.length
                ? materials
                    .map((r) => r.item + " / " + r.unit + " " + r.required)
                    .join(" · ")
                : "Save a current BOM for this line."}
            </small>
          )}
          {kind === "Daily production" && (
            <p>
              Enter the day's total for this stage. Previously recorded output
              is included. Leave actual at zero to set only a target.
            </p>
          )}
          {kind === "Milestone" && (
            <small>
              Dependencies: comma-separated existing milestone codes for this
              same line. Predecessors must finish by the planned start.
            </small>
          )}
          <div className="inputs">
            {fields.map(([k, f]) => {
              const t = f.anyOf?.[0] || f;
              const opts = selectOptions(k) || t.enum?.map((x: any) => [x, x]);
              const props = {
                name: k,
                required: schema.required?.includes(k),
                value: draft[k] ?? f.default ?? "",
                onChange: (e: any) =>
                  setDraft({ ...draft, [k]: e.target.value }),
              };
              return (
                <label key={k}>
                  {label(k)} {props.required ? "*" : ""}
                  {opts ? (
                    <select {...props}>
                      <option value="">Choose...</option>
                      {opts.map(([v, n]: [any, string]) => (
                        <option key={v} value={v}>
                          {n}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      {...props}
                      type={
                        t.format === "date"
                          ? "date"
                          : ["number", "integer"].includes(t.type)
                            ? "number"
                            : "text"
                      }
                      step={t.type === "number" ? "0.000001" : 1}
                      min={t.minimum}
                      max={t.maximum}
                      maxLength={t.maxLength}
                    />
                  )}
                </label>
              );
            })}
          </div>
          <button className="primary" disabled={p.busy}>
            Save {kind}
          </button>
        </form>
      )}
      <section className="card sheet stack">
        <div className="row">
          <h3>Revision history ({rows.length})</h3>
          <button onClick={() => CSV(rows, p.screen)} disabled={!rows.length}>
            Export CSV
          </button>
        </div>
        {rows
          .slice()
          .reverse()
          .map((r) => (
            <details key={r.revision}>
              <summary>
                #{r.revision} {r.kind} /{" "}
                {r.reference ||
                  r.title ||
                  r.item ||
                  r.name ||
                  r.order_ref ||
                  ""}
              </summary>
              <div className="inputs">
                {Object.entries(r).map(([k, v]) => (
                  <div key={k}>
                    <small>{label(k)}</small>
                    <strong>{text(v)}</strong>
                  </div>
                ))}
              </div>
            </details>
          ))}
      </section>
    </div>
  );
}
function Gantt({ rows }: { rows: Values[] }) {
  if (!rows.length) return <p>Create milestones to display the timeline.</p>;
  const low = Math.min(...rows.map((r) => Date.parse(r.start))),
    high = Math.max(...rows.map((r) => Date.parse(r.due))),
    span = Math.max(high - low + 86400000, 86400000);
  return (
    <div className="stack">
      <p>
        Critical path = longest defined sequence of dependent task durations,
        not a probabilistic forecast.
      </p>
      {rows.map((r) => (
        <div key={r.revision} className="gantt">
          <div>
            <b>
              {r.order_ref} / {r.title}
            </b>
            <small>
              {r.start} to {r.due} | {r.status}
              {r.overdue ? " / Overdue" : ""}
              {r.critical ? " / Critical" : ""}
            </small>
          </div>
          <div className="gantt-track">
            <span
              className={r.critical ? "critical" : ""}
              style={{
                left: ((Date.parse(r.start) - low) / span) * 100 + "%",
                width:
                  ((Date.parse(r.due) - Date.parse(r.start) + 86400000) /
                    span) *
                    100 +
                  "%",
              }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
function Analytics(p: Panel) {
  const { data, error, refresh } = useLoad("bi", p.d.revision);
  const [question, setQuestion] = useState(""),
    [ai, setAi] = useState(false),
    [answer, setAnswer] = useState<Values>();
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p>Loading analytics...</p>;
  const rows = data.lines as Values[];
  if (p.screen === "AI Copilot")
    return (
      <div className="merch stack">
        <form
          className="card sheet stack"
          onSubmit={(e) => {
            e.preventDefault();
            p.run(async () =>
              setAnswer(await api("copilot", { question, ai })),
            );
          }}
        >
          <h3>Evidence-grounded ERP Copilot</h3>
          <p>
            Ask about delays, delivery, QC, factory or invoices in Bangla or
            English. Answers use only visible database records.
          </p>
          <input
            aria-label="Question"
            required
            value={question}
            maxLength={400}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Which orders are at risk of delay?"
          />
          <div className="row">
            {[
              "Which orders are at risk?",
              "Show overdue receivables",
              "Show final QC results",
              "Factory scorecard",
            ].map((q) => (
              <button type="button" key={q} onClick={() => setQuestion(q)}>
                {q}
              </button>
            ))}
          </div>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={ai}
              onChange={(e) => setAi(e.target.checked)}
            />{" "}
            Use configured AI for question classification (sends only your
            question, not ERP records)
          </label>
          <button className="primary" disabled={p.busy}>
            Ask Copilot
          </button>
        </form>
        {answer && (
          <section className="card sheet stack">
            <h3>{label(answer.intent)}</h3>
            <p>
              {answer.mode} · {answer.summary}
            </p>
            <Report rows={answer.rows || []} />
            <button
              disabled={!answer.rows?.length}
              onClick={() => CSV(answer.rows, "MerchPilot-Copilot")}
            >
              Export evidence
            </button>
          </section>
        )}
      </div>
    );
  return (
    <div className="merch stack">
      <section className="card sheet stack">
        <h3>Management dashboard</h3>
        <div className="facts">
          <b>{rows.length} visible order lines</b>
          <span>Delivery risk {rows.filter((r) => r.risk).length}</span>
          <span>
            Final QC pass {rows.filter((r) => r.final_qc === "Pass").length}
          </span>
          <span>
            Known on-time shipments{" "}
            {rows.filter((r) => r.on_time === true).length}
          </span>
          <button onClick={refresh}>Refresh</button>
        </div>
        <h3>Buyer profitability and receivables (per currency)</h3>
        <Report rows={data.buyers || []} />
        <h3>Merchandiser workload</h3>
        <Report rows={data.owners || []} />
        <h3>Finance by currency</h3>
        <Report
          rows={Object.entries(data.totals).map(([currency, value]) => ({
            currency,
            ...(value as Values),
          }))}
        />
        <p>
          Only recorded invoices and settlements. No currency mixing; no
          invented historical results.
        </p>
      </section>
      <section className="card sheet stack">
        <h3>Factory performance</h3>
        <Report rows={data.factories} />
        {data.factories.map((r: Values) => (
          <div className="gantt" key={r.factory}>
            <b>
              {r.factory} / risk lines {r.due_risk}
            </b>
            <div className="gantt-track">
              <span
                className="critical"
                style={{
                  width: (100 * r.due_risk) / Math.max(r.lines, 1) + "%",
                }}
              />
            </div>
          </div>
        ))}
      </section>
      <section className="card sheet stack">
        <div className="row">
          <h3>Order-level evidence</h3>
          <button onClick={() => CSV(rows, "MerchPilot-BI")}>Export CSV</button>
        </div>
        <Report
          rows={rows}
          columns={[
            "reference",
            "line",
            "buyer",
            "factory",
            "style",
            "qty",
            "shipped",
            "due",
            "risk",
            "final_qc",
            "shipment_hold",
            "on_time",
          ]}
        />
        <h3>Milestone risks</h3>
        <Report
          rows={data.schedule.filter((r: Values) => r.overdue)}
          columns={["order_ref", "title", "owner", "due", "status"]}
        />
      </section>
    </div>
  );
}
function PartnerAdmin(p: Panel) {
  const { data, error, refresh } = useLoad("portal/review", p.d.revision);
  const [accounts, setAccounts] = useState<Values[]>([]),
    [edit, setEdit] = useState<Values>({
      role: "Buyer",
      active: true,
      version: 0,
    }),
    [reason, setReason] = useState("");
  const load = async () => {
    if (p.id.role === "manager" && !p.id.demo)
      setAccounts(await api("portal/admin"));
  };
  useEffect(() => {
    load().catch((e) => p.notify(e.message));
  }, [p.d.revision]);
  const save = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    p.run(async () => {
      const values = Object.fromEntries(new FormData(e.currentTarget));
      await api("portal/admin", {
        ...edit,
        ...values,
        active: edit.active,
        password: values.password || null,
      });
      setEdit({ role: "Buyer", active: true, version: 0 });
      await load();
      p.notify("Portal account saved");
    });
  };
  return (
    <div className="merch stack">
      <section className="card sheet stack">
        <h3>Buyer & Factory Portals</h3>
        <p>
          Each partner account sees only assigned orders with sanitized status.
          Buyer approval and factory progress submissions are queued for
          internal review.
        </p>
        <a href="?portal=1" target="_blank" rel="noreferrer">
          Open partner sign-in
        </a>
        <small>
          Opening the portal in the same browser profile will switch the
          authenticated session; use a separate profile for simultaneous
          internal/partner testing.
        </small>
      </section>
      {p.id.role === "manager" && (
        <section className="card sheet stack">
          <h3>Manage portal accounts</h3>
          {p.id.demo ? (
            <p>
              Protect this workspace in Security first; demo accounts cannot
              provision partner access.
            </p>
          ) : (
            <>
              <div className="row">
                {accounts.map((a) => (
                  <button key={a.login} onClick={() => setEdit({ ...a })}>
                    {a.login} / {a.active ? "Active" : "Disabled"}
                  </button>
                ))}
                <button
                  onClick={() =>
                    setEdit({ role: "Buyer", active: true, version: 0 })
                  }
                >
                  New account
                </button>
              </div>
              <form onSubmit={save} className="stack">
                <div className="inputs">
                  <label>
                    Login
                    <input
                      name="login"
                      required
                      value={edit.login || ""}
                      onChange={(e) =>
                        setEdit({ ...edit, login: e.target.value })
                      }
                      readOnly={!!edit.version}
                    />
                  </label>
                  <label>
                    Role
                    <select
                      name="role"
                      value={edit.role}
                      onChange={(e) =>
                        setEdit({ ...edit, role: e.target.value, partner: "" })
                      }
                    >
                      <option>Buyer</option>
                      <option>Factory</option>
                    </select>
                  </label>
                  <label>
                    Partner
                    <select
                      name="partner"
                      required
                      value={edit.partner || ""}
                      onChange={(e) =>
                        setEdit({ ...edit, partner: e.target.value })
                      }
                    >
                      <option value="">Choose...</option>
                      {p.d.partners
                        .filter((x) => x.kind === edit.role)
                        .map((x) => (
                          <option key={x.name}>{x.name}</option>
                        ))}
                    </select>
                  </label>
                  <label>
                    Name
                    <input
                      name="name"
                      required
                      value={edit.name || ""}
                      onChange={(e) =>
                        setEdit({ ...edit, name: e.target.value })
                      }
                    />
                  </label>
                  <label>
                    Password / reset
                    <input
                      name="password"
                      type="password"
                      minLength={12}
                      maxLength={160}
                      required={!edit.version}
                      autoComplete="new-password"
                    />
                  </label>
                  <label className="inline-check">
                    <input
                      type="checkbox"
                      checked={edit.active}
                      onChange={(e) =>
                        setEdit({ ...edit, active: e.target.checked })
                      }
                    />{" "}
                    Active
                  </label>
                </div>
                <button className="primary" disabled={p.busy}>
                  Save portal account
                </button>
              </form>
            </>
          )}
        </section>
      )}
      <section className="card sheet stack">
        <h3>Partner submission review</h3>
        {error && <p role="alert">{error}</p>}
        <label>
          Review reason
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Evidence verified"
          />
        </label>
        {(data || []).map((r: Values) => (
          <details key={r.id} open={r.status === "Pending"}>
            <summary>
              #{r.id} {r.kind} / {r.ref} / {r.partner} / {r.status}
            </summary>
            <p>
              {r.notes} | {r.stage || r.decision || ""} {r.count || ""} ·{" "}
              {r.event_date}
            </p>
            {r.photo && (
              <img
                className="evidence-photo"
                src={r.photo}
                alt="Partner QC evidence"
              />
            )}
            <p>{r.reason || ""}</p>
            {r.status === "Pending" && p.id.role === "reviewer" && (
              <div className="row">
                {["Accept", "Reject"].map((decision) => (
                  <button
                    key={decision}
                    disabled={!reason.trim() || p.busy}
                    onClick={() =>
                      p.run(async () => {
                        await api("portal/review", {
                          id: r.id,
                          decision,
                          reason,
                        });
                        setReason("");
                        await refresh();
                        await p.reload();
                        p.notify("Reviewed");
                      })
                    }
                  >
                    {decision}
                  </button>
                ))}
              </div>
            )}
          </details>
        ))}
      </section>
    </div>
  );
}
function Carrier(p: Panel) {
  const refs = orderRefs(p);
  const [, scopeKey, encodedBooking] = location.hash.split("/");
  const [selected, pick] = useState(scopeKey || ""),
    [booking, setBooking] = useState(
      encodedBooking ? decodeURIComponent(encodedBooking) : "",
    ),
    [bookings, setBookings] = useState<Values[]>([]),
    [result, setResult] = useState<Values>(),
    [error, fail] = useState("");
  const ref = refs.find((x) => x.key === selected) || refs[0];
  useEffect(() => {
    if (!ref) return;
    let active = true;
    setResult(undefined);
    fail("");
    api("merch/read", { order: ref.order, line: ref.line })
      .then((x) => {
        if (!active) return;
        const b = x.rows.filter((r: Values) => r.kind === "Booking");
        setBookings(b);
        setBooking((current) =>
          b.some((row: Values) => row.consignment === current)
            ? current
            : b[0]?.consignment || "",
        );
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [ref?.key, p.d.revision]);
  const retrieve = async (sync = false) => {
    try {
      setResult(
        await api(sync ? "carrier/sync" : "carrier/read", {
          order: ref.order,
          line: ref.line,
          consignment: booking,
        }),
      );
      fail("");
    } catch (e: any) {
      fail(e.message);
    }
  };
  return (
    <section className="card sheet stack merch">
      <h3>DCSA Carrier Tracking</h3>
      <p>
        Connect an authorized DCSA 2.2 events endpoint and token in server
        configuration. Events are linked to the stored booking and never
        automatically change shipment counts.
      </p>
      {ref && (
        <label>
          Order line
          <select value={ref.key} onChange={(e) => pick(e.target.value)}>
            {refs.map((r) => (
              <option key={r.key} value={r.key}>
                {r.title}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Consignment
        <select
          value={booking}
          onChange={(e) => {
            setBooking(e.target.value);
            setResult(undefined);
          }}
        >
          {bookings.map((b) => (
            <option key={b.consignment}>{b.consignment}</option>
          ))}
        </select>
      </label>
      <div className="row">
        <button
          disabled={!booking || p.busy}
          onClick={() => p.run(() => retrieve(false))}
        >
          View events
        </button>
        <button
          disabled={
            !booking ||
            p.busy ||
            !p.can ||
            !!(result && !result.configured && result.inserted == null)
          }
          onClick={() => p.run(() => retrieve(true))}
        >
          Fetch live carrier events
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          <p>
            {result.inserted != null
              ? "Matched " + result.matched + ", imported " + result.inserted
              : result.configured
                ? "Carrier configured"
                : "Not configured — no live data retrieved"}
          </p>
          <Report
            rows={result.events || []}
            columns={[
              "event_time",
              "classifier",
              "type",
              "code",
              "location",
              "container",
              "source",
            ]}
          />
        </>
      )}
    </section>
  );
}
function Company() {
  const { data, error } = useLoad("company");
  return (
    <section className="card sheet stack">
      <h3>Company workspace</h3>
      {error && <p>{error}</p>}
      {data && (
        <div className="facts">
          <b>{data.name}</b>
          <span>{data.slug}</span>
          <span>
            {data.isolated_company
              ? "Dedicated protected instance"
              : "Original default workspace"}
          </span>
        </div>
      )}
      <p>
        For a separate company, provision an isolated instance with the local
        tenants.py command. Each gets its own database, vault keys and session
        cookie. Do not share a database across companies.
      </p>
      <pre>
        python tenants.py create acme --name "Acme Buying House"{"\n"}python
        tenants.py serve acme --port 8129
      </pre>
      <p>
        Use distinct ports locally and distinct HTTPS origins behind a secured
        reverse proxy in production. No public hosting has been provisioned.
      </p>
    </section>
  );
}

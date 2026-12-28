import { useEffect, useRef, useState, type FormEvent } from "react";
import { apiURL, fmt, type Values } from "./data";
import "./advanced.css";
async function call(path: string, body?: unknown) {
  const r = await fetch(
    apiURL("portal/" + path),
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "x-merchpilot": "1", "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!r.ok) {
    const error = Error(
      (await r.json().catch(() => ({}))).detail || "Portal request failed",
    );
    throw Object.assign(error, { status: r.status });
  }
  return r.json();
}
const photoData = (f: File) =>
  new Promise<string>((resolve, reject) => {
    if (f.size > 500000 || f.type !== "image/jpeg")
      return reject(Error("Use a JPEG under 500 KB"));
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(Error("Cannot read image"));
    r.readAsDataURL(f);
  });
function DeliveryStatus({ delivery }: { delivery: Values }) {
  const date = (value: string, before?: boolean) => (before ? "Before " : "") + value;
  return (
    <div className="stack">
      <h3>Delivery dates</h3>
      <div className="facts">
        <span>Original request {date(delivery.original, delivery.original_before)}</span>
        <span>Current request {date(delivery.requested, delivery.requested_before)}</span>
        <b>Confirmed delivery {delivery.confirmed ? date(delivery.confirmed, delivery.confirmed_before) : "Pending"}</b>
        {delivery.previous && <span>Previous confirmed delivery {delivery.previous}</span>}
        {delivery.pending && <span>Requested revision {date(delivery.pending, delivery.pending_before)} awaiting review</span>}
        {delivery.needs_confirmation && !delivery.pending && <span>Delivery confirmation pending</span>}
      </div>
    </div>
  );
}

export function Portal() {
  const [data, set] = useState<Values>(),
    [ready, loaded] = useState(false),
    [err, fail] = useState(""),
    [selected, pick] = useState(""),
    [kind, setKind] = useState(""),
    [busy, setBusy] = useState(false);
  const latest = useRef(0);
  const refresh = async () => {
    const request = ++latest.current;
    try {
      const result = await call("data");
      if (request !== latest.current) return;
      set(result);
      fail("");
    } catch (e: any) {
      if (request !== latest.current) return;
      if (e.status === 401 || e.status === 403) set(undefined);
      else fail(e.message);
    } finally {
      loaded(true);
    }
  };
  useEffect(() => {
    refresh();
  }, []);
  useEffect(() => {
    if (!data?.account || busy) return;
    const check = () => {
      if (!document.hidden && !document.querySelector("form:focus-within"))
        refresh();
    };
    const timer = setInterval(check, 30000);
    window.addEventListener("focus", check);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [data?.account?.login, busy]);
  const refs = (data?.orders || []).flatMap((o: Values) =>
    o.lines.map((l: Values) => ({
      key: o.id + "-" + l.line,
      order: o.id,
      reference: o.reference,
      summary: o.summary,
      ...l,
    })),
  );
  const ref = refs.find((r: Values) => r.key === selected) || refs[0];
  const role = data?.account.role;
  const action =
    kind || (role === "Buyer" ? "Sample approval" : "Production update");
  const login = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    try {
      await call("login", Object.fromEntries(new FormData(e.currentTarget)));
      await refresh();
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  };
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    try {
      const f = new FormData(form);
      const payload: Values = {
        order: ref.order,
        line: ref.line,
        kind: action,
        event_date: f.get("event_date"),
        notes: f.get("notes"),
      };
      if (action === "Sample approval") {
        payload.sample_request = Number(f.get("sample_request"));
        payload.decision = f.get("decision");
      } else if (action === "Delivery revision") {
        payload.requested_delivery = f.get("requested_delivery");
        payload.before = f.has("before");
      } else if (action === "Production update") {
        payload.stage = f.get("stage");
        payload.count = Number(f.get("count"));
      }
      const photo = f.get("photo");
      if (photo instanceof File && photo.size)
        payload.photo = await photoData(photo);
      await call("submit", payload);
      form.reset();
      await refresh();
      fail("");
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  };
  if (!ready)
    return (
      <div className="portal-page">
        <p>Loading partner portal...</p>
      </div>
    );
  return (
    <div className="portal-page">
      <header className="portal-banner">
        <div>
          <h1>MerchPilot Partner Portal</h1>
          <p>Secure buyer and factory workspace</p>
        </div>
        {data && (
          <button
            onClick={async () => {
              await call("logout", {});
              latest.current++;
              set(undefined);
              setKind("");
            }}
          >
            Sign out
          </button>
        )}
      </header>
      {err && (
        <p role="alert" className="portal-error">
          {err}
        </p>
      )}
      {!data ? (
        <form className="card sheet stack portal-login" onSubmit={login}>
          <h2>Partner sign-in</h2>
          <label>
            Login
            <input name="login" required autoComplete="username" />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              required
              autoComplete="current-password"
            />
          </label>
          <button disabled={busy} className="primary">
            Sign in
          </button>
          <a href="/?login=1">Internal ERP sign-in</a>
        </form>
      ) : (
        <>
          <section className="card sheet stack">
            <h2>
              {data.account.partner} / {role}
            </h2>
            <p>Order status refreshes every 30 seconds while this page is active.</p>
            <button type="button" disabled={busy} onClick={refresh}>Refresh order status</button>
            <label>
              Order line
              <select
                value={ref?.key || ""}
                onChange={(e) => pick(e.target.value)}
              >
                {refs.map((r: Values) => (
                  <option key={r.key} value={r.key}>
                    {r.reference} / {r.style} / {r.color}{r.factory && " / " + r.factory}
                  </option>
                ))}
              </select>
            </label>
            {ref && (
              <>
                {ref.summary && <div className="facts" aria-label="Buyer PO totals">
                  <b>PO totals</b>
                  <span>{fmt(ref.summary.requested)} ordered</span>
                  <span>{fmt(ref.summary.packed)} packed</span>
                  <span>{fmt(ref.summary.shipped)} shipped</span>
                </div>}
                <div className="facts">
                  <b>{ref.reference}</b>
                  <span>
                    {ref.style} / {ref.color}{ref.factory && " / " + ref.factory}
                  </span>
                  <span>
                    {fmt(ref.quantity)} pcs{role !== "Buyer" && " due " + ref.delivery}
                  </span>
                  {ref.status && <strong>{ref.status}</strong>}
                  <span>Sample {ref.sample}</span>
                  <span>QC {ref.quality}</span>
                </div>
                <div className="facts">
                  {Object.entries(ref.counts).map(([k, v]) => (
                    <span key={k}>
                      {k}: {String(v)}
                    </span>
                  ))}
                </div>
                {ref.delivery_status && <DeliveryStatus delivery={ref.delivery_status} />}
                {ref.milestones?.length > 0 && <>
                  <h3>Order milestones</h3>
                  <div className="scroll"><table>
                    <thead><tr><th>Milestone</th><th>Due</th><th>Status</th></tr></thead>
                    <tbody>{ref.milestones.map((m: Values) => <tr key={m.stage}>
                      <td>{m.stage}</td><td>{m.due}</td><td>{m.done ? "Complete" : "Open"}</td>
                    </tr>)}</tbody>
                  </table></div>
                </>}
                <h3>Sample rounds</h3>
                {ref.samples.map((r: Values) => (
                  <div key={r.revision} className="facts">
                    {r.type} round {r.round} / {r.awaiting_review ? "Decision awaiting review" : r.status} / due {r.due}
                    {r.photo && (
                      <img
                        className="evidence-photo"
                        src={r.photo}
                        alt="Sample evidence"
                      />
                    )}
                  </div>
                ))}
                {ref.quality_report && (
                  <>
                    <h3>Final QC report</h3>
                    <div className="facts">
                      {Object.entries(ref.quality_report).map(([k, v]) => (
                        <span key={k}>
                          {k.replaceAll("_", " ")}: {String(v ?? "-")}
                        </span>
                      ))}
                    </div>
                  </>
                )}
                <h3>Shipments</h3>
                {ref.shipments.map((r: Values) => (
                  <div key={r.consignment} className="facts">
                    {r.consignment} / {r.quantity} pcs / {r.status} / ETA{" "}
                    {r.eta}
                  </div>
                ))}
              </>
            )}
          </section>
          {ref && (
            <form
              key={ref.key + action}
              className="card sheet stack"
              onSubmit={submit}
            >
              <h2>Submit update</h2>
              <label>
                Action
                <select
                  value={action}
                  onChange={(e) => setKind(e.target.value)}
                >
                  {(role === "Buyer"
                    ? ["Sample approval", "Delivery revision"]
                    : ["Production update", "QC evidence"]
                  ).map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
              {action === "Sample approval" ? (
                <>
                  <label>
                    Sample awaiting buyer decision
                    <select name="sample_request" required>
                      <option value="">Choose...</option>
                      {ref.samples
                        .filter((r: Values) => r.ready_for_buyer)
                        .map((r: Values) => (
                          <option key={r.revision} value={r.revision}>
                            {r.type} / round {r.round}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label>
                    Decision
                    <select name="decision">
                      <option>Approved</option>
                      <option>Changes needed</option>
                    </select>
                  </label>
                </>
              ) : action === "Delivery revision" ? (
                <>
                  {ref.delivery_status?.pending && <p role="status">A delivery request is already awaiting review.</p>}
                  <label>Requested delivery date<input name="requested_delivery" type="date" required /></label>
                  <label className="inline"><input name="before" type="checkbox" /> Delivery must be before this date</label>
                </>
              ) : action === "Production update" ? (
                <>
                  <label>
                    Stage
                    <select name="stage">
                      {["Cutting", "Sewing", "Finishing", "Packing"].map(
                        (x) => (
                          <option key={x}>{x}</option>
                        ),
                      )}
                    </select>
                  </label>
                  <label>
                    Cumulative completed pieces
                    <input name="count" type="number" min="1" required />
                  </label>
                </>
              ) : (
                <label>
                  QC photo
                  <input
                    name="photo"
                    type="file"
                    accept="image/jpeg"
                    capture="environment"
                    required
                  />
                </label>
              )}
              <label>
                Event date
                <input
                  name="event_date"
                  type="date"
                  required
                  defaultValue={new Date().toISOString().slice(0, 10)}
                />
              </label>
              <label>
                Evidence / feedback
                <textarea name="notes" maxLength={500} required />
              </label>
              <button className="primary" disabled={busy ||
                (action === "Sample approval" && !ref.samples.some((r: Values) => r.ready_for_buyer)) ||
                (action === "Delivery revision" && !!ref.delivery_status?.pending)}>
                Submit for review
              </button>
            </form>
          )}
          <section className="card sheet stack">
            <h3>Your submissions</h3>
            {data.submissions.map((r: Values) => (
              <div className="facts" key={r.id}>
                <b>
                  #{r.id} {r.kind}
                </b>
                <span>{r.ref}</span>
                {r.requested_delivery && <span>{r.before ? "Before " : ""}{r.requested_delivery}</span>}
                <span>{r.status}</span>
                <span>{r.reason || r.notes}</span>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}

import { useEffect, useState } from "react";
import { api, factoryName, timestamp, type Values } from "./data";
import { permits } from "./data";
import { ExportDocs } from "./export-docs";
import type { Panel } from "./work";
import { FinanceTools, GeneralLedger, Planning } from "./advanced";
import "./merch.css";

const labels: Values = {
  cm: "Cutting & making",
  consumption: "Net use / garment",
  available: "Available stock",
  rate: "Rate per unit",
  offer: "Offer / piece (0 = FOB)",
  plan: "AQL plan / code",
  accept_major: "Major acceptance number",
  accept_minor: "Minor acceptance number",
  photo: "Defect JPEG (<500 KB)",
  attachment: "PDF (<1 MB)",
  measurement: "Measurement point & unit",
  capacity: "Capacity in window",
  booked: "External booked pieces",
  rating: "Performance (1-5)",
  expiry: "Certificate expiry",
  price: "Quoted price / piece",
  waste_pct: "Wastage %",
};
const label = (k: string) =>
  labels[k] ||
  k
    .replaceAll("_", " ")
    .replace("pct", "%")
    .replace(/^./, (x) => x.toUpperCase());
const amount = (n: number) =>
  n.toLocaleString("en-US", { maximumFractionDigits: 4 });
function download(content: string, name: string) {
  const a = document.createElement("a");
  a.href = content;
  a.download = name;
  a.click();
}
function exportRows(rows: Values[], name: string) {
  const keys = Array.from(new Set(rows.flatMap(Object.keys))).filter(
    (k) => !["photo", "attachment"].includes(k),
  );
  const csv = [
    keys,
    ...rows.map((r) =>
      keys.map((k) =>
        typeof r[k] == "object" ? JSON.stringify(r[k]) : String(r[k] ?? ""),
      ),
    ),
  ]
    .map((row) =>
      row
        .map(
          (x) =>
            '"' +
            (/^[\s]*[=+@-]/.test(x) ? "'" : "") +
            x.replaceAll('"', '""') +
            '"',
        )
        .join(","),
    )
    .join("\r\n");
  download(
    "data:text/csv;charset=utf-8," + encodeURIComponent("\ufeff" + csv),
    name + ".csv",
  );
}
function fileData(f: File) {
  return new Promise<string>((resolve, reject) => {
    if (f.size > (f.type === "image/jpeg" ? 500000 : 1000000))
      return reject(Error("File exceeds the size limit"));
    const reader = new FileReader();
    reader.onerror = () => reject(Error("Unable to read file"));
    reader.onload = () => resolve(String(reader.result));
    reader.readAsDataURL(f);
  });
}

export function Merch(p: Panel) {
  const route = location.hash.split("/");
  if (
    p.screen === "Factory Sourcing" &&
    p.id.full &&
    route[1] === "capacity-plan"
  )
    return <Planning p={p} view="capacity" />;
  if (p.screen === "Shipment Management" && route[1] === "documents")
    return <ExportDocs key={route.slice(2).join("/")} p={p} scopeKey={route[2]} booking={Number(route[3])} />;
  if (p.screen === "Shipment Management" && route[1] === "prediction")
    return <Planning p={p} view="delivery" scope={route[2]} />;
  if (
    p.screen === "Commercial & Finance" &&
    p.id.full &&
    location.hash.endsWith("/financial-operations")
  )
    return <FinanceTools {...p} />;
  if (
    p.screen === "Commercial & Finance" &&
    p.id.full &&
    location.hash.endsWith("/ledger")
  )
    return <GeneralLedger {...p} />;
  return <Workspace key={p.screen} {...p} />;
}
function Workspace(p: Panel) {
  const { d, w, id, screen } = p;
  const sourcing = screen === "Factory Sourcing",
    finance = [
      "BOM",
      "Costing",
      "Commercial & Finance",
      "Tech Pack",
      "Sample Management",
    ].includes(screen);
  const options = sourcing
    ? [...(id.full ? ["Capacity"] : []), "Quotation", "Select quote"]
    : ["Quality Control", "Mobile QC"].includes(screen)
      ? ["Inspection"]
      : screen === "Shipment Management"
        ? [
            "Booking",
            "Tracking",
            "Document",
            "Dispatch",
            "Delivery",
            "Cancel booking",
          ]
        : screen === "Commercial & Finance"
          ? [
              "Proforma invoice",
              "Letter of credit",
              "LC amendment",
              "Financial invoice",
              "Settlement",
              "Reverse settlement",
              "Void invoice",
            ]
          : screen === "Tech Pack"
            ? ["Tech pack", "Approve tech pack", "Generate BOM"]
            : screen === "Sample Management"
              ? [
                  "Sample request",
                  "Sample update",
                  "Sample decision",
                  "Release production",
                ]
              : [screen];
  const [kind, choose] = useState(
      location.hash.endsWith("/release") && screen === "Sample Management"
        ? "Release production"
        : options[0],
    ),
    [selected, pick] = useState(location.hash.split("/")[1] || "");
  const scopes: Values[] = [
    ...(sourcing || finance
      ? w.inquiries.map((i: Values) => ({
          key: "I" + i.id,
          scope: { inquiry: i.id },
          name: ["IN-" + i.id, i.buyer, i.style, i.stage].join(" / "),
          info: i,
        }))
      : []),
    ...(!sourcing
      ? d.orders.flatMap((o) =>
          o.lines.map((l, i) => ({
            key: o.id + "-" + i,
            scope: { order: o.id, line: i },
            buyer: o.buyer,
            name: [o.ref, o.buyer, l.style, l.color, factoryName(o, l), i + 1].join(" / "),
            info: { ...l.buyer, ...l.confirmed },
            line: l,
          })),
        )
      : []),
  ];
  const ref =
    kind === "Capacity"
      ? { key: "Factories", scope: {}, name: "Factory availability", info: {} }
      : selected
        ? scopes.find((s) => s.key === selected)
        : scopes[0];
  return (
    <div
      className={"stack merch " + (screen === "Mobile QC" ? "mobile-qc" : "")}
    >
      <div className="row">
        {screen === "Commercial & Finance" && id.full && (
          <button onClick={() => p.go("Commercial & Finance/ledger")}>
            General ledger
          </button>
        )}
        {options.map((k) => (
          <button
            key={k}
            className={k === kind ? "primary" : ""}
            onClick={() => choose(k)}
          >
            {k}
          </button>
        ))}
      </div>
      {kind !== "Capacity" && (
        <select
          aria-label="Reference"
          value={ref?.key || ""}
          onChange={(e) => pick(e.target.value)}
        >
          {!ref && (
            <option value="" disabled>
              Select an available reference
            </option>
          )}
          {scopes.map((s) => (
            <option key={s.key} value={s.key}>
              {s.name}
            </option>
          ))}
        </select>
      )}
      {ref ? (
        <Sheet
          key={kind + ref.key}
          {...p}
          subject={ref}
          kind={kind}
          options={options}
        />
      ) : (
        <section className="card">
          {scopes.length
            ? "Reference unavailable. Select another record."
            : sourcing
              ? "Create an inquiry first."
              : "Create a purchase order first."}
        </section>
      )}
    </div>
  );
}

function Profit({
  scope,
  current,
  revision,
}: {
  scope: Values;
  current?: number;
  revision: string;
}) {
  const [values, setValues] = useState<Values>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    if (current)
      api("merch/simulate", scope)
        .then((v) => {
          if (active) {
            setValues(v);
            setError("");
          }
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [current, revision]);
  const estimate = values?.scenario;
  const base = values?.baseline;
  return (
    <section className="card sheet stack">
      <h3>Profit simulator</h3>
      {!current ? (
        <p>
          Save a current BOM and costing for this reference to calculate a
          scenario.
        </p>
      ) : (
        <>
          {error && <p role="alert">{error}</p>}
          {estimate && (
            <>
              <form
                className="stack"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const form = new FormData(e.currentTarget);
                  const { scenario_quantity, ...scenario } = Object.fromEntries(
                    [...form].filter(([, v]) => v !== ""),
                  );
                  setBusy(true);
                  try {
                    setValues(
                      await api("merch/simulate", {
                        ...scope,
                        ...scenario,
                        quantity: scenario_quantity
                          ? Number(scenario_quantity)
                          : undefined,
                      }),
                    );
                    setError("");
                  } catch (e: any) {
                    setError(e.message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <div className="inputs">
                  <label>
                    Scenario quantity
                    <input
                      name="scenario_quantity"
                      type="number"
                      step="1"
                      min="1"
                      max="10000000"
                      defaultValue={estimate.quantity}
                    />
                  </label>
                  <label>
                    Selling price per piece
                    <input
                      name="price"
                      type="number"
                      step="0.0001"
                      min="0.0001"
                      defaultValue={estimate.price}
                    />
                  </label>
                  <label>
                    Cost per piece
                    <input
                      name="unit_cost"
                      type="number"
                      step="0.0001"
                      min="0.0001"
                      defaultValue={estimate.unit_cost}
                    />
                  </label>
                  <label>
                    Commission %
                    <input
                      name="commission_pct"
                      type="number"
                      step="0.0001"
                      min="0"
                      max="99.9999"
                      defaultValue={estimate.commission_pct}
                    />
                  </label>
                </div>
                <button className="primary" disabled={busy}>
                  Calculate profit
                </button>
              </form>
              <div className="impact-grid" aria-live="polite">
                {[
                  ["Baseline profit", values!.currency + " " + base.profit],
                  ["Scenario profit", values!.currency + " " + estimate.profit],
                  [
                    "Profit change",
                    values!.currency + " " + values!.profit_change,
                  ],
                  ["Scenario margin", estimate.margin_pct + "%"],
                  [
                    "Break-even price per piece",
                    values!.currency + " " + estimate.break_even,
                  ],
                  [
                    "Scenario revenue",
                    values!.currency + " " + estimate.revenue,
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <small>{label}</small>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              <p>
                Scenario cost {estimate.cost} · Commission {estimate.commission}{" "}
                · BOM #{values!.bom_revision} · Costing #{values!.cost_revision}
                .
              </p>
              <p>
                Margin uses gross scenario revenue. Use this estimate before tax
                when comparing prices or costs.
              </p>
            </>
          )}
        </>
      )}
    </section>
  );
}

function Sheet({
  subject: s,
  kind,
  options,
  go,
  d,
  id,
  can,
  run,
  busy,
  notify,
  reload,
  screen,
}: Panel & { subject: Values; kind: string; options: string[] }) {
  const [data, set] = useState<Values>(),
    [draft, edit] = useState<Values>({}),
    [refresh, bump] = useState(0),
    [error, fail] = useState("");
  useEffect(() => {
    let live = true;
    api("merch/read", s.scope)
      .then((x) => {
        if (live) {
          set(x);
          fail("");
        }
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [refresh, d.revision]);
  if (error)
    return <button onClick={() => bump(refresh + 1)}>{error} / Retry</button>;
  if (!data) return <p>Loading records...</p>;
  const rows: Values[] = data.rows,
    info = s.info,
    counts = s.line?.counts;
  const last = (k: string) =>
    rows
      .slice()
      .reverse()
      .find((r) => r.kind === k);
  const bom = last("BOM"),
    cost = last("Costing"),
    qc = last("Inspection");
  const quotes = rows.filter(
    (r) => r.kind === "Quotation" && r.currency === info.currency,
  );
  const bookings = rows.filter((r) => r.kind === "Booking");
  const group = (r: Values) =>
    rows.filter((t) => t.consignment === r.consignment);
  const pack = last("Tech pack");
  const techs = rows.filter((r) => r.kind === "Tech pack");
  const samples = rows.filter((r) => r.kind === "Sample request");
  const cancelled = new Set(
    rows
      .filter((r) => ["Void invoice", "Reverse settlement"].includes(r.kind))
      .map((r) => r.target_revision),
  );
  const invoices = rows.filter(
    (r) => r.kind === "Financial invoice" && !cancelled.has(r.revision),
  );
  const credits = rows.filter((r) => r.kind === "Letter of credit");
  const financeByCurrency = Object.values(
    data.finance_by_currency || {},
  ) as Values[];
  const visible = rows
    .filter(
      (r) =>
        options.includes(r.kind) ||
        (screen === "Tech Pack" && r.kind === "BOM" && r.tech_revision),
    )
    .reverse();
  const materials: Values[] = draft.materials ||
    (kind === "Tech pack" ? pack?.materials : bom?.materials) || [{}];
  const measurements: Values[] = draft.measurements ||
    pack?.measurements || [{}];
  const values =
    kind === "Costing"
      ? { ...cost, ...draft }
      : kind === "Tech pack"
        ? { ...pack, ...draft }
        : draft;
  const schema = data.forms[kind];
  const fields = (model: Values, v: Values, update: (x: Values) => void) =>
    Object.entries<Values>(model.properties).map(([k, f]) => {
      if (["kind", "materials", "measurements"].includes(k)) return null;
      const t = f.anyOf?.[0] || f;
      const opts =
        t.enum ||
        (k === "factory"
          ? d.partners
              .filter(
                (x) =>
                  x.kind === "Factory" &&
                  (x.status === "Active" || s.scope.order),
              )
              .map((x) => x.name)
          : k === "quotation"
            ? quotes.map((x) => x.revision)
            : k === "consignment" && kind !== "Booking"
              ? bookings.map((x) => x.consignment)
              : k === "tech_revision"
                ? [
                    ...(kind === "Sample request" ? [0] : []),
                    ...techs.map((x) => x.revision),
                  ]
                : k === "sample_request"
                  ? samples.map((x) => x.revision)
                  : k === "lc_revision"
                    ? credits.map((x) => x.revision)
                    : k === "invoice_revision"
                      ? invoices.map((x) => x.revision)
                      : k === "target_revision"
                        ? (kind === "Void invoice"
                            ? invoices
                            : rows.filter(
                                (x) =>
                                  x.kind === "Settlement" &&
                                  !cancelled.has(x.revision),
                              )
                          ).map((x) => x.revision)
                        : null);
      const numeric = ["number", "integer"].includes(t.type);
      const props = {
        name: k,
        required: model.required?.includes(k),
        value: v[k] ?? f.default ?? "",
        onChange: (e: any) => update({ ...v, [k]: e.target.value }),
      };
      if (kind === "Inspection" && ["template", "checks"].includes(k)) return null;
      if (kind === "Inspection" && selectedPlan &&
          ["plan", "sample", "major_aql", "minor_aql", "accept_major", "accept_minor"].includes(k))
        return <label key={k}>{label(k)}<input readOnly name={k} value={k === "plan" ? selectedPlan.name : selectedPlan[k]} /></label>;
      return (
        <label key={k}>
          {label(k)}
          {props.required ? " *" : ""}
          {["photo", "attachment"].includes(k) ? (
            <input
              type="file"
              name={k}
              accept={k === "photo" ? "image/jpeg" : "application/pdf"}
              capture={
                k === "photo" && screen === "Mobile QC"
                  ? "environment"
                  : undefined
              }
            />
          ) : opts ? (
            <select {...props}>
              <option value="">Choose...</option>
              {opts.map((x: string) => (
                <option key={x} value={x}>
                  {k === "quotation"
                    ? "#" +
                      x +
                      " " +
                      quotes.find((q) => q.revision === x)?.factory
                    : k === "tech_revision"
                      ? String(x) === "0"
                        ? "No tech pack"
                        : "#" +
                          x +
                          " " +
                          techs.find((q) => q.revision === x)?.title
                      : k === "sample_request"
                        ? "#" +
                          x +
                          " " +
                          samples.find((q) => q.revision === x)?.sample_type +
                          " / round " +
                          samples.find((q) => q.revision === x)?.round
                        : k === "lc_revision"
                          ? "#" +
                            x +
                            " " +
                            credits.find((q) => q.revision === x)?.reference
                          : k === "invoice_revision"
                            ? "#" +
                              x +
                              " " +
                              invoices.find((q) => q.revision === x)?.reference
                            : x}
                </option>
              ))}
            </select>
          ) : (
            <input
              {...props}
              type={numeric ? "number" : t.format === "date" ? "date" : "text"}
              min={t.minimum}
              max={t.maximum}
              step={t.type === "number" ? "0.000001" : 1}
              maxLength={t.maxLength}
            />
          )}
        </label>
      );
    });
  const val = (k: string) =>
    Number(values[k] ?? schema.properties[k]?.default ?? 0);
  const base =
    Number(bom?.materials_cost || 0) +
    Object.keys(schema.properties)
      .filter(
        (k) => !["kind", "offer", "commission_pct", "margin_pct"].includes(k),
      )
      .reduce((n, k) => n + val(k), 0);
  const fob = (base * 100) / (100 - val("margin_pct") - val("commission_pct"));
  const qcStage = String(draft.stage || "");
  const plans: Values[] = (data.qc_templates || []).filter((plan: Values) => plan.stage === qcStage);
  const selectedPlan = plans.find(plan => String(plan.id) === String(draft.qc_template));
  const qcAllowed = permits(id, "QA") || can;
  const commercial = permits(id, "Commercial");
  const allowed = s.info.stage !== "Converted" && (
    kind === "Inspection" ? qcAllowed :
    ["Financial invoice", "Settlement", "Reverse settlement", "Void invoice"].includes(kind)
      ? permits(id, "Finance") :
    ["Letter of credit", "LC amendment", "Dispatch", "Cancel booking"].includes(kind)
      ? commercial :
    ["Booking", "Tracking", "Document", "Delivery", "Proforma invoice"].includes(kind)
      ? commercial || can :
    can && (!["Select quote", "Approve tech pack", "Sample decision", "Release production"].includes(kind)
      || id.role === "reviewer")
  );
  const windows: Values[] = data.capacity || [];
  const ranked: Values[] = quotes
    .map((q) => {
      const a = windows.find(
        (x) =>
          x.factory === (data.factory_aliases?.[q.factory] || q.factory) &&
          !x.overlap &&
          x.start <= q.delivery &&
          x.end >= q.delivery,
      );
      const fit =
        a &&
        a.expiry >= q.delivery &&
        a.available >= info.qty &&
        (!info.delivery || q.delivery <= info.delivery);
      return {
        ...q,
        fit,
        free: a?.available,
        rating: a?.rating,
        score: fit
          ? a.rating * 10 +
            (50 * Math.min(...quotes.map((x) => Number(x.price)))) /
              Number(q.price)
          : 0,
      };
    })
    .sort((a, b) => b.score - a.score);
  return (
    <>
      <section className="card facts">
        <strong>{s.name}</strong>
        {info.qty && (
          <span>
            {amount(info.qty)} pcs / {info.currency} / Due{" "}
            {info.delivery || "TBC"}
          </span>
        )}
        {counts && (
          <span>
            Packed {counts.Packing} / Shipped {counts.Shipped} / Remaining{" "}
            {info.qty - counts.Shipped}
          </span>
        )}
        {s.line?.shipmentHold && <b role="status">{s.line.shipmentHold}</b>}
        {s.line?.qc_hold ? (
          <b role="alert">QC hold / Reviewer final pass required</b>
        ) : (
          qc && (
            <b>
              {qc.stage} / {qc.result}
            </b>
          )
        )}
        <button onClick={() => bump(refresh + 1)}>Refresh</button>
        {screen === "Quality Control" && s.line?.floor_managed && !id.public_demo &&
          <button onClick={() => go("Factory floor/" + s.key)}>Bundle QC on factory floor</button>}
      </section>
      {screen === "Commercial & Finance" && data.supplier_bills?.length > 0 && (
        <section className="card sheet stack">
          <h3>Material supplier balances</h3>
          {data.supplier_bills.map((bill: Values) => (
            <div className="facts" key={bill.bill}>
              <strong>
                {bill.reference} · {bill.supplier}
              </strong>
              <span>
                {bill.currency} {bill.balance} outstanding · Due {bill.due}
              </span>
              {Number(bill.credited) > 0 && (
                <span>
                  Credit {bill.currency} {bill.credited}
                </span>
              )}
            </div>
          ))}
          <button onClick={() => go("Procurement")}>
            Open supplier bills in Procurement
          </button>
        </section>
      )}
      {kind === "Costing" && (
        <section className="card facts">
          <b>
            {bom
              ? "BOM #" +
                bom.revision +
                " / " +
                (data.current_bom
                  ? amount(+bom.materials_cost)
                  : "Revision required")
              : "Save a BOM first"}
          </b>
          {cost && !data.current_cost && (
            <strong>Saved costing needs recalculation</strong>
          )}
          <span>Estimated cost {amount(base)}</span>
          <span>FOB {fob > 0 ? amount(fob) : "Check rates"}</span>
          <span>
            Profit / pc{" "}
            {amount(
              (val("offer") || fob) * (1 - val("commission_pct") / 100) - base,
            )}
          </span>
        </section>
      )}
      {screen === "Factory Sourcing" && id.full && (
        <button onClick={() => go("Factory Sourcing/capacity-plan")}>
          Factory capacity plan
        </button>
      )}
      {screen === "Shipment Management" && s.scope.order && (
        <button onClick={() => go("Shipment Management/prediction/" + s.key)}>
          Delivery prediction
        </button>
      )}
      {["Costing", "Commercial & Finance"].includes(screen) &&
        (s.scope.order || s.scope.inquiry) && (
          <Profit
            key={s.key + "/" + data.current_cost + "/" + d.revision}
            scope={s.scope}
            current={data.current_cost}
            revision={d.revision}
          />
        )}
      {screen === "Commercial & Finance" &&
        financeByCurrency.map((financeSummary) => (
          <section className="card sheet stack" key={financeSummary.currency}>
            <h3>
              Order commercial overview /{" "}
              {financeSummary.currency || "Currency not confirmed"}
            </h3>
            <div className="facts">
              <span>Sales invoiced {financeSummary.sales}</span>
              <span>Commission {financeSummary.commission}</span>
              <span>Factory & other expenses {financeSummary.expenses}</span>
              <span>
                Planned profit {financeSummary.planned_profit ?? "Not costed"}
              </span>
              <b>
                Invoiced contribution {financeSummary.invoiced_contribution}
              </b>
              <span>Cash received {financeSummary.received}</span>
              <span>Cash paid {financeSummary.paid}</span>
              <b>
                Receivable {financeSummary.receivable} / overdue{" "}
                {financeSummary.overdue_receivable}
              </b>
              <b>
                Payable {financeSummary.payable} / overdue{" "}
                {financeSummary.overdue_payable}
              </b>
            </div>
            <p>
              Contribution uses only recorded invoices; avoid billing the same
              commission twice. This is not a general ledger.
            </p>
            <h3>Receivable aging</h3>
            <div className="facts">
              {Object.entries(financeSummary.aging || {}).map(([k, v]) => (
                <span key={k}>
                  {k}: <b>{String(v)}</b>
                </span>
              ))}
            </div>
            <h3>Open invoices</h3>
            {(financeSummary.outstanding_items || []).map(
              (r: Values, i: number) => (
                <div className="facts" key={i}>
                  <b>
                    {r.reference} / {r.party}
                  </b>
                  <span>{r.type}</span>
                  <span>Due {r.due}</span>
                  <span>Open {r.remaining}</span>
                  <span>
                    {r.days_overdue
                      ? "Overdue " + r.days_overdue + " days"
                      : "Current"}
                  </span>
                </div>
              ),
            )}
            <h3>L/C register</h3>
            {credits
              .filter((lc) => lc.currency === financeSummary.currency)
              .map((lc) => {
                const last =
                  rows
                    .slice()
                    .reverse()
                    .find(
                      (x) =>
                        x.kind === "LC amendment" &&
                        x.lc_revision === lc.revision,
                    ) || lc;
                return (
                  <div className="facts" key={lc.revision}>
                    <b>
                      {lc.reference} / {lc.lc_type}
                    </b>
                    <span>{lc.bank}</span>
                    <span>
                      {last.amount} {last.currency}
                    </span>
                    <span>Shipment {last.last_shipment}</span>
                    <span>
                      Expiry {last.expiry}{" "}
                      {last.expiry < d.today ? "/ Expired" : ""}
                    </span>
                  </div>
                );
              })}
          </section>
        ))}
      {screen === "Tech Pack" && (
        <section className="card facts">
          <b>
            {pack
              ? pack.title + " / version " + pack.pack_version
              : "No tech pack yet"}
          </b>
          <span>
            {pack &&
            rows.some(
              (x) =>
                x.kind === "Approve tech pack" &&
                x.tech_revision === pack.revision,
            )
              ? "Latest revision approved"
              : "Awaiting approval"}
          </span>
          {bom?.tech_revision && (
            <span>BOM generated from tech revision #{bom.tech_revision}</span>
          )}
        </section>
      )}
      {screen === "Tech Pack" && pack && techs.length > 1 && (
        <section className="card sheet stack">
          <h3>Compare last two tech-pack revisions</h3>
          <p>
            Version {techs[techs.length - 2].pack_version} → {pack.pack_version}
          </p>
          {[
            "title",
            "season",
            "garment_type",
            "fabric",
            "gsm",
            "colorway",
            "sizes",
            "construction",
            "care",
            "measurements",
            "materials",
          ]
            .filter(
              (k) =>
                JSON.stringify(techs[techs.length - 2][k]) !==
                JSON.stringify(pack[k]),
            )
            .map((k) => (
              <details key={k}>
                <summary>{label(k)} changed</summary>
                <div className="inputs">
                  <div>
                    <small>Previous</small>
                    <p>
                      {typeof techs[techs.length - 2][k] === "object"
                        ? JSON.stringify(techs[techs.length - 2][k])
                        : String(techs[techs.length - 2][k])}
                    </p>
                  </div>
                  <div>
                    <small>Current</small>
                    <p>
                      {typeof pack[k] === "object"
                        ? JSON.stringify(pack[k])
                        : String(pack[k])}
                    </p>
                  </div>
                </div>
              </details>
            ))}
        </section>
      )}
      {screen === "Sample Management" && (
        <section className="card sheet stack">
          <h3>Sample tracker</h3>
          {samples.map((req) => {
            const event = rows
              .slice()
              .reverse()
              .find(
                (r) =>
                  r.sample_request === req.revision &&
                  [
                    "Sample update",
                    "Sample decision",
                    "Release production",
                  ].includes(r.kind),
              );
            const state =
              event?.decision ||
              event?.status ||
              (event?.kind === "Release production" ? "Released" : "Requested");
            return (
              <div className="facts" key={req.revision}>
                <b>
                  {req.sample_type} / round {req.round}
                </b>
                <span>
                  {req.factory} / {req.quantity} pcs
                </span>
                <span>Due {req.due}</span>
                <b>
                  {state}{" "}
                  {req.due < d.today &&
                  !["Approved", "Released", "Changes needed"].includes(state)
                    ? "/ Overdue"
                    : ""}
                </b>
              </div>
            );
          })}
        </section>
      )}
      {ranked.length > 0 && (
        <section className="card sheet">
          <h3>Quote comparison / {info.currency}</h3>
          <p>
            Ranking weights price and rating equally. Requires capacity and
            valid certification at delivery.
          </p>
          {ranked.map((q, i) => (
            <div className="facts" key={q.revision}>
              <b>
                #{q.revision} {q.factory}
              </b>
              <span>
                {q.price} / {q.delivery}
              </span>
              <span>
                Free {q.free ?? "-"} / Rating {q.rating ?? "-"}
              </span>
              <strong>
                {q.fit
                  ? i
                    ? "Eligible"
                    : "Recommended"
                  : "Review availability"}
              </strong>
            </div>
          ))}
        </section>
      )}
      {screen === "BOM" && bom && (
        <section className="card sheet stack">
          <h3>Material requirements and available stock</h3>
          {!data.current_bom && (
            <p role="status">
              Update this BOM to match the order and current tech pack.
            </p>
          )}
          {(data.availability || []).map((m: Values, i: number) => (
            <div className="facts" key={i}>
              <b>{m.item}</b>
              <span>
                Required {amount(+m.required)} {m.unit}
              </span>
              <span>
                Available to reserve {amount(+m.available)} {m.unit}
                {m.shade_lot ? " / shade " + m.shade_lot : m.single_shade ? " / within one shade" : ""}
                {Number(m.qc_unavailable) > 0 && " / QC pending or held " + amount(+m.qc_unavailable) + " " + m.unit}
              </span>
            </div>
          ))}
        </section>
      )}
      {screen === "BOM" && data.lots?.length > 0 && (
        <section className="card sheet stack">
          <h3>Matching lots and bins</h3>
          {data.lots.map((lot: Values) => (
            <div className="facts" key={lot.receipt + "-" + lot.bin}>
              <strong>
                {lot.item} · {lot.lot}
              </strong>
              <span>{lot.bin}</span>
              <span>
                {lot.allocatable ?? lot.available} {lot.unit} available{" "}
                {lot.roll_id && " / Roll " + lot.roll_id + " / Shade " + lot.shade_lot + " / QC " + lot.qc_status}
                {lot.expired ? "· Expired" : ""}
              </span>
            </div>
          ))}
          <button onClick={() => go("Procurement")}>
            Open warehouse register
          </button>
        </section>
      )}
      {bookings.length > 0 && (
        <section className="card sheet">
          <h3>Consignment tracker</h3>
          {bookings.map((b) => {
            const g = group(b),
              eta = g
                .slice()
                .reverse()
                .find((x) => x.eta)?.eta,
              del = g.some((x) => x.kind === "Delivery"),
              sent = g.some((x) => x.kind === "Dispatch"),
              ud = g.filter((x) => x.kind === "UD reference").at(-1),
              cancelled = g.some((x) => x.kind === "Cancel booking");
            return (
              <div className="facts" key={b.revision}>
                <b>
                  {b.consignment} / {b.quantity} pcs
                </b>
                <span>
                  {b.forwarder} / {b.mode}
                </span>
                <span>
                  ETD {b.etd} / ETA {eta}
                </span>
                <strong>
                  {cancelled
                    ? "Cancelled"
                    : del
                      ? "Delivered"
                      : sent
                        ? "In transit"
                        : "Booked"}{" "}
                  {!cancelled && !del && (sent ? eta : b.etd) < d.today
                    ? " / Late"
                    : ""}
                </strong>
                <span>{g.filter((x) => x.document).length} documents</span>
                {data.carrier?.[b.consignment] && (
                  <span>
                    Carrier {data.carrier[b.consignment].code} ·{" "}
                    {data.carrier[b.consignment].location} ·{" "}
                    {data.carrier[b.consignment].event_time}
                  </span>
                )}
                <button
                  onClick={() =>
                    go(
                      "Carrier Tracking/" +
                        s.key +
                        "/" +
                        encodeURIComponent(b.consignment),
                    )
                  }
                >
                  Carrier events
                </button>
                <button onClick={() => go("Shipment Management/documents/" + s.key + "/" + b.revision)}>
                  Export documents
                </button>
                {g.some((r) => r.kind === "Export document pack") && <span>Packing list and invoice saved</span>}
                {ud && <span>UD {ud.state}</span>}
              </div>
            );
          })}
        </section>
      )}

      {allowed && (
        <form
          key={data.rows.length}
          className="card sheet stack"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            run(async () => {
              const payload: Values = { kind };
              for (const k of Object.keys(schema.properties)) {
                const x = form.get(k);
                if (x instanceof File) {
                  if (x.size) payload[k] = await fileData(x);
                } else if (x) payload[k] = x;
              }
              if (kind === "BOM" || kind === "Tech pack")
                payload.materials = materials.map((m) => ({
                  available: 0,
                  waste_pct: 0,
                  ...m,
                }));
              if (kind === "Tech pack") payload.measurements = measurements;
              if (kind === "Inspection" && selectedPlan) {
                delete payload.qc_template;
                payload.template = selectedPlan.id;
                payload.checks = Object.fromEntries(
                  selectedPlan.checklist.map((item: string, index: number) =>
                    [item, form.get("qc-check-" + index) === "Pass"]),
                );
              }
              await api("merch/save", {
                ...s.scope,
                version: data.version,
                revision: rows.length,
                data: payload,
              });
              edit({});
              bump(refresh + 1);
              notify(kind + " saved");
              await reload();
            });
          }}
        >
          <h3>{kind === "BOM" ? "Material requirements" : kind}</h3>
          {kind === "Costing" && (
            <p>
              Additional costs per piece in {info.currency}. Exclude charges
              already in the BOM. Commission and margin are percentages of
              selling price.
            </p>
          )}
          {kind === "Inspection" && plans.length > 0 && (
            <>
              <label>Buyer QC template
                <select required name="qc_template" value={draft.qc_template || ""}
                  onChange={event => edit({ ...draft, qc_template: event.target.value })}>
                  <option value="">Choose a template</option>
                  {plans.map(plan => <option key={plan.id} value={plan.id}>{plan.name} · #{plan.id}</option>)}
                </select>
              </label>
              {selectedPlan?.checklist.map((item: string, index: number) => (
                <label key={item}>{item}
                  <select name={"qc-check-" + index} required defaultValue="">
                    <option value="">Record result</option><option>Pass</option><option>Fail</option>
                  </select>
                </label>
              ))}
            </>
          )}
          {kind === "Inspection" && (
            <p>
              Use the buyer's sampling plan and acceptance numbers. Critical
              defects or measurements outside tolerance fail inspection. Only
              QA can sign off a final inspection.
            </p>
          )}
          {kind === "Select quote" && (
            <p>
              Selection replaces the inquiry quotation and clears any previous
              agreed price.
            </p>
          )}
          {kind === "Tech pack" && (
            <>
              <p>
                Save a new version of the technical specification. Approval and
                BOM generation are separate, auditable actions.
              </p>
              <div className="inputs">{fields(schema, values, edit)}</div>
              <h3>Measurement and size specification</h3>
              {measurements.map((m, i) => (
                <fieldset key={i}>
                  <legend>Measurement {i + 1}</legend>
                  <div className="inputs">
                    {fields(data.forms.Measurement, m, (x) =>
                      edit({
                        ...draft,
                        measurements: measurements.map((a, j) =>
                          i === j ? x : a,
                        ),
                      }),
                    )}
                  </div>
                  {measurements.length > 1 && (
                    <button
                      type="button"
                      onClick={() =>
                        edit({
                          ...draft,
                          measurements: measurements.filter((_, j) => j !== i),
                        })
                      }
                    >
                      Remove measurement
                    </button>
                  )}
                </fieldset>
              ))}
              <button
                type="button"
                onClick={() =>
                  edit({ ...draft, measurements: [...measurements, {}] })
                }
              >
                Add measurement
              </button>
              <h3>Material specification</h3>
            </>
          )}
          {kind === "BOM" || kind === "Tech pack" ? (
            <>
              {materials.map((m, i) => {
                const gross =
                  Number(m.consumption || 0) *
                  (1 + Number(m.waste_pct || 0) / 100);
                return (
                  <fieldset key={i}>
                    <legend>Material {i + 1}</legend>
                    <div className="inputs">
                      {fields(data.forms.Material, m, (x) =>
                        edit({
                          ...draft,
                          materials: materials.map((a, j) => (i === j ? x : a)),
                        }),
                      )}
                    </div>
                    <div className="facts">
                      <b>
                        Required {amount(gross * info.qty)} {m.unit}
                      </b>
                      <span>
                        Short{" "}
                        {amount(
                          Math.max(0, gross * info.qty - (m.available || 0)),
                        )}
                      </span>
                      <span>Cost / pc {amount(gross * (m.rate || 0))}</span>
                      {materials.length > 1 && (
                        <button
                          type="button"
                          onClick={() =>
                            edit({
                              ...draft,
                              materials: materials.filter((_, j) => j !== i),
                            })
                          }
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </fieldset>
                );
              })}
              <button
                type="button"
                onClick={() =>
                  edit({ ...draft, materials: [...materials, {}] })
                }
              >
                Add material
              </button>
            </>
          ) : (
            <div className="inputs">{fields(schema, values, edit)}</div>
          )}
          <div className="row">
            <button className="primary" disabled={busy}>
              Save {kind}
            </button>
          </div>
        </form>
      )}
      {kind === "Inspection" && s.buyer && permits(id, "QA") && !id.public_demo && (
        <form className="card sheet stack" onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const values = Object.fromEntries(new FormData(form));
          const checklist = String(values.checklist || "").split(/\r?\n/).map(item => item.trim()).filter(Boolean);
          run(async () => {
            await api("qc-templates", { ...values, buyer: s.buyer, checklist });
            form.reset();
            edit({});
            bump(refresh + 1);
            notify("Buyer QC template published");
          });
        }}>
          <h3>Publish buyer QC template</h3>
          <p>{s.buyer}. Use the same name and stage to publish a new revision.</p>
          <div className="inputs">
            <label>Template name<input name="name" required maxLength={120} /></label>
            <label>Inspection stage<select name="stage"><option>Inline</option><option>Final</option></select></label>
            {[
              ["sample", "Sample size", "1"], ["major_aql", "Major AQL", "0.1"],
              ["minor_aql", "Minor AQL", "0.1"], ["accept_major", "Accept major", "1"],
              ["accept_minor", "Accept minor", "1"],
            ].map(([key, caption, step]) => (
              <label key={key}>{caption}<input name={key} type="number" required min={key === "sample" ? 1 : 0} step={step} /></label>
            ))}
          </div>
          <label>Checklist items, one per line<textarea name="checklist" rows={3} /></label>
          <button className="primary" disabled={busy}>Publish template</button>
        </form>
      )}
      <section className="card sheet stack">
        <div className="row">
          <h3>Record history ({visible.length})</h3>
          <button
            disabled={!visible.length}
            onClick={() =>
              exportRows(
                visible.map((r) => ({ reference: s.name, ...r })),
                screen,
              )
            }
          >
            Export CSV
          </button>
          <button onClick={() => window.print()}>Print report</button>
        </div>
        {visible.map((r) => (
          <details key={r.revision} open={r === visible[0]}>
            <summary>
              #{r.revision} / {r.kind}{" "}
              {r.factory || r.consignment || r.result || ""} / {timestamp(r.at)}{" "}
              / {r.by}
            </summary>
            <div className="inputs">
              {Object.entries(r)
                .filter(
                  ([k, v]) =>
                    v !== "" &&
                    ![
                      "by",
                      "at",
                      "kind",
                      "revision",
                      "attachment",
                      "photo",
                    ].includes(k),
                )
                .map(([k, v]) => (
                  <div key={k}>
                    <small>{label(k)}</small>
                    {Array.isArray(v) ? (
                      v.map((m, i) => (
                        <p key={i}>
                          {Object.entries(m)
                            .map(([a, b]) => label(a) + " " + b)
                            .join(" / ")}
                        </p>
                      ))
                    ) : (
                      <strong>{String(v ?? "-")}</strong>
                    )}
                  </div>
                ))}
            </div>
            {r.photo && (
              <img width="220" src={r.photo} alt="Inspection defect" />
            )}
            {["Proforma invoice", "Financial invoice"].includes(r.kind) && (
              <button
                onClick={() =>
                  run(async () => {
                    const pdf = await api(
                      "merch/print",
                      { ...s.scope, revision: r.revision },
                      true,
                    );
                    const url = URL.createObjectURL(pdf);
                    download(url, r.kind + "-" + r.revision + ".pdf");
                    setTimeout(() => URL.revokeObjectURL(url), 1000);
                  })
                }
              >
                Download invoice PDF
              </button>
            )}
            {r.attachment && (
              <button
                onClick={() =>
                  download(r.attachment, "document-" + r.revision + ".pdf")
                }
              >
                Download PDF
              </button>
            )}
          </details>
        ))}
      </section>
    </>
  );
}

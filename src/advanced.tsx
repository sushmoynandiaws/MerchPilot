import { useEffect, useState, type FormEvent } from "react";
import { api, factoryName, type Values } from "./data";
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
      title: o.ref + " / " + l.style + " / " + l.color + " / " + factoryName(o, l),
    })),
  );
}
export function GeneralLedger(p: Panel) {
  const [end, setEnd] = useState(p.d.today),
    [start, setStart] = useState(""),
    [currency, setCurrency] = useState(""),
    [section, choose] = useState("Trial balance"),
    [mode, setMode] = useState("Journal"),
    [lines, setLines] = useState([
      { account: "", debit: "", credit: "" },
      { account: "", debit: "", credit: "" },
    ]);
  const params = new URLSearchParams({ end });
  if (start) params.set("start", start);
  const { data, error, refresh } = useLoad("ledger?" + params, p.d.revision);
  const names = {
    "Trial balance": "trial",
    "Account journal": "journal",
    "Profit and loss": "pnl",
    "Balance sheet": "summary",
    "Chart of accounts": "accounts",
    "Posting history": "history",
  } as const;
  const columnSets: Record<string, string[]> = {
    "Trial balance": ["currency", "account", "name", "type", "debit", "credit"],
    "Account journal": [
      "date",
      "source",
      "reference",
      "order",
      "line",
      "currency",
      "account",
      "name",
      "debit",
      "credit",
      "net_debit",
      "memo",
    ],
    "Profit and loss": ["currency", "account", "name", "type", "amount"],
    "Balance sheet": [
      "currency",
      "assets",
      "liabilities",
      "equity",
      "inventory",
      "period_profit",
      "balance_check",
    ],
    "Chart of accounts": ["code", "name", "type", "control"],
    "Posting history": [
      "id",
      "kind",
      "date",
      "through",
      "reference",
      "by",
      "memo",
    ],
  };
  const [account, selectAccount] = useState("");
  const canWrite = p.id.role === "reviewer" || p.id.role === "manager";
  const formTypes =
    p.id.role === "reviewer"
      ? ["Journal", "Reverse journal", "Account"]
      : ["Close period", "Account"];
  const posting = formTypes.includes(mode) ? mode : formTypes[0];
  const rows = (data?.[names[section as keyof typeof names]] || []) as Values[];
  const shown = rows.filter(
    (x) =>
      (!currency || !x.currency || x.currency === currency) &&
      (!account || section !== "Account journal" || x.account === account),
  );
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    p.run(async () => {
      await api("ledger", {
        data: {
          kind: posting,
          ...values,
          ...(posting === "Journal"
            ? {
                lines: lines.map((x) => ({
                  account: x.account,
                  debit: x.debit || "0",
                  credit: x.credit || "0",
                })),
              }
            : {}),
        },
      });
      form.reset();
      setLines([
        { account: "", debit: "", credit: "" },
        { account: "", debit: "", credit: "" },
      ]);
      await p.reload();
      await refresh();
      p.notify("Ledger record posted");
    });
  };
  return (
    <div className="stack merch">
      <section className="card sheet stack">
        <div className="row">
          <h3>General ledger</h3>
          <button onClick={() => p.go("Commercial & Finance")}>
            Order finance
          </button>
          <button onClick={() => p.go("Procurement")}>Procurement</button>
          <button
            onClick={() => p.go("Commercial & Finance/financial-operations")}
          >
            FX, tax & bank feeds
          </button>
        </div>
        <p>
          {data?.closed_through
            ? "Posting closed through " + data.closed_through
            : "Posting periods are open"}
        </p>
        <div className="inputs">
          <label>
            From date
            <input
              type="date"
              value={start}
              max={end}
              onChange={(e) => setStart(e.target.value)}
            />
          </label>
          <label>
            As of
            <input
              type="date"
              value={end}
              max={p.d.today}
              onChange={(e) => setEnd(e.target.value || p.d.today)}
            />
          </label>
          <label>
            Currency
            <select
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              <option value="">All currencies</option>
              {data?.summary.map((r: Values) => (
                <option key={r.currency}>{r.currency}</option>
              ))}
            </select>
          </label>
          {section === "Account journal" && (
            <label>
              Account
              <select
                value={account}
                onChange={(e) => selectAccount(e.target.value)}
              >
                <option value="">All accounts</option>
                {data?.accounts.map((a: Values) => (
                  <option key={a.code} value={a.code}>
                    {a.code} · {a.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        <div className="row">
          {Object.keys(names).map((x) => (
            <button
              className={x === section ? "primary" : ""}
              key={x}
              onClick={() => choose(x)}
            >
              {x}
            </button>
          ))}
          <button
            disabled={!shown.length}
            onClick={() => CSV(shown, "MerchPilot-" + section)}
          >
            Export CSV
          </button>
        </div>
        {error ? (
          <p role="alert">
            {error} <button onClick={refresh}>Retry</button>
          </p>
        ) : data ? (
          <Report rows={shown} columns={columnSets[section]} />
        ) : (
          <p>Loading ledger…</p>
        )}
      </section>
      {data && canWrite && (
        <form key={posting} className="card sheet stack" onSubmit={submit}>
          <h3>Ledger posting</h3>
          <label>
            Operation
            <select value={posting} onChange={(e) => setMode(e.target.value)}>
              {formTypes.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </label>
          <div className="inputs">
            {posting === "Account" ? (
              <>
                <label>
                  Code
                  <input name="code" pattern="[1-9][0-9]{3,7}" required />
                </label>
                <label>
                  Account name
                  <input name="name" required maxLength={90} />
                </label>
                <label>
                  Type
                  <select name="type">
                    {["Asset", "Liability", "Equity", "Income", "Expense"].map(
                      (x) => (
                        <option key={x}>{x}</option>
                      ),
                    )}
                  </select>
                </label>
              </>
            ) : (
              <>
                <label>
                  {posting === "Close period"
                    ? "Close through"
                    : "Posting date"}
                  <input
                    name={posting === "Close period" ? "through" : "date"}
                    type="date"
                    defaultValue={p.d.today}
                    max={p.d.today}
                    required
                  />
                </label>
                {posting !== "Close period" && (
                  <label>
                    Reference
                    <input name="reference" required maxLength={90} />
                  </label>
                )}
                <label>
                  Memo
                  <input name="memo" required maxLength={90} />
                </label>
                {posting === "Reverse journal" && (
                  <label>
                    Original journal
                    <select name="journal" required>
                      <option value="">Choose…</option>
                      {data.history
                        .filter(
                          (r: Values) =>
                            r.kind === "Journal" &&
                            !data.history.some(
                              (x: Values) => x.reversal_of === r.id,
                            ),
                        )
                        .map((r: Values) => (
                          <option key={r.id} value={r.id}>
                            {r.reference}
                          </option>
                        ))}
                    </select>
                  </label>
                )}
                {posting === "Journal" && (
                  <label>
                    Currency
                    <input
                      name="currency"
                      placeholder="USD"
                      pattern="[A-Z]{3}"
                      required
                    />
                  </label>
                )}
              </>
            )}
          </div>
          {posting === "Journal" && (
            <>
              {lines.map((line, i) => (
                <div key={i} className="inputs">
                  <label>
                    Account {i + 1}
                    <select
                      value={line.account}
                      required
                      onChange={(e) =>
                        setLines(
                          lines.map((r, n) =>
                            n === i ? { ...r, account: e.target.value } : r,
                          ),
                        )
                      }
                    >
                      <option value="">Choose…</option>
                      {data.accounts
                        .filter((a: Values) => !a.control)
                        .map((a: Values) => (
                          <option key={a.code} value={a.code}>
                            {a.code} · {a.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  {(["debit", "credit"] as const).map((k) => (
                    <label key={k}>
                      {label(k)} {i + 1}
                      <input
                        type="number"
                        value={line[k]}
                        min="0"
                        step="0.00000001"
                        onChange={(e) =>
                          setLines(
                            lines.map((r, n) =>
                              n === i ? { ...r, [k]: e.target.value } : r,
                            ),
                          )
                        }
                      />
                    </label>
                  ))}
                  {lines.length > 2 && (
                    <button
                      type="button"
                      onClick={() => setLines(lines.filter((_, n) => i !== n))}
                    >
                      Remove line {i + 1}
                    </button>
                  )}
                </div>
              ))}
              <button
                type="button"
                disabled={lines.length >= 40}
                onClick={() =>
                  setLines([...lines, { account: "", debit: "", credit: "" }])
                }
              >
                Add journal line
              </button>
            </>
          )}
          {posting === "Close period" && (
            <p>Closing locks all posting dates through the selected day.</p>
          )}
          <button className="primary" disabled={p.busy}>
            Save {posting.toLowerCase()}
          </button>
        </form>
      )}
    </div>
  );
}

export function FinanceTools(p: Panel) {
  const [tab, setTab] = useState("FX");
  const [start, setStart] = useState(p.d.today.slice(0, 8) + "01");
  const [end, setEnd] = useState(p.d.today);
  const [base, setBase] = useState("BDT");
  const [currency, setCurrency] = useState("BDT");
  const [operation, setOperation] = useState("");
  const [transaction, setTransaction] = useState("");
  const [statement, setStatement] = useState("");
  const opts: string[] =
    tab === "FX"
      ? p.id.role === "manager"
        ? ["FX rate", "FX exchange"]
        : ["FX exchange"]
      : tab === "Tax filings"
        ? p.id.role === "manager"
          ? ["Tax rate", "Tax filing"]
          : ["Tax payment"]
        : ["Bank import", "Bank sync", "Bank match"];
  const kind = opts.includes(operation) ? operation : opts[0];
  const can = p.id.role === "reviewer" || p.id.role === "manager";
  const canPost = can;
  const [filters, setFilters] = useState({
    base: "BDT",
    currency: "BDT",
    start,
    end,
  });
  const { data, error, refresh } = useLoad(
    "finance-ops?" + new URLSearchParams(filters),
    p.d.revision,
  );
  const field = (name: string, type = "text", initial = "") => (
    <label key={name}>
      {label(name)}
      <input
        name={name}
        type={type}
        defaultValue={initial}
        required
        {...(type === "date" ? { max: p.d.today } : {})}
        {...(type === "number" ? { step: "any", min: "0" } : {})}
        {...(["currency", "base", "sold", "bought"].includes(name)
          ? { pattern: "[A-Z]{3}" }
          : {})}
      />
    </label>
  );
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const template = e.currentTarget;
    const values = Object.fromEntries(new FormData(template));
    p.run(async () => {
      const result = await api("finance-ops", { data: { kind, ...values } });
      template.reset();
      setStatement("");
      setTransaction("");
      await p.reload();
      await refresh();
      p.notify(
        kind === "Bank import" || kind === "Bank sync"
          ? result.imported + " imported · " + result.skipped + " duplicates"
          : "Saved " + kind.toLowerCase(),
      );
    });
  };
  const unmatched = (data?.bank || []).filter((r: Values) => !r.matched_source);
  const selected = unmatched.find((r: Values) => r.id === Number(transaction));
  const candidates = (data?.unmatched_books || []).filter(
    (r: Values) =>
      selected &&
      r.currency === selected.currency &&
      Number(r.amount) === Number(selected.amount) &&
      Math.abs(Date.parse(r.date) - Date.parse(selected.date)) <= 7 * 86400000,
  );
  const taxRows = (data?.tax || []) as Values[];
  return (
    <div className="stack merch">
      <section className="card sheet stack">
        <div className="row">
          <h3>Financial operations</h3>
          <button onClick={() => p.go("Commercial & Finance/ledger")}>
            General ledger
          </button>
          <button onClick={() => p.go("Procurement")}>Procurement</button>
        </div>
        <div className="row">
          {["FX", "Tax filings", "Bank feeds"].map((x) => (
            <button
              key={x}
              className={x === tab ? "primary" : ""}
              onClick={() => {
                setTab(x);
                setOperation("");
              }}
            >
              {x}
            </button>
          ))}
        </div>
        {tab !== "Bank feeds" && (
          <form
            className="inputs"
            onSubmit={(e) => {
              e.preventDefault();
              setFilters({ start, end, currency, base });
            }}
          >
            <label>
              From
              <input
                type="date"
                required
                value={start}
                max={end}
                onChange={(e) => setStart(e.target.value)}
              />
            </label>
            <label>
              Through
              <input
                type="date"
                required
                value={end}
                max={p.d.today}
                onChange={(e) => setEnd(e.target.value)}
              />
            </label>
            {tab === "FX" ? (
              <label>
                Reporting currency
                <input
                  value={base}
                  pattern="[A-Z]{3}"
                  required
                  onChange={(e) => setBase(e.target.value.toUpperCase())}
                />
              </label>
            ) : (
              <label>
                Filing currency
                <input
                  value={currency}
                  pattern="[A-Z]{3}"
                  required
                  onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                />
              </label>
            )}
            <button>Run report</button>
          </form>
        )}
        {error && (
          <p role="alert">
            {error} <button onClick={refresh}>Retry</button>
          </p>
        )}
        {data && tab === "FX" && (
          <>
            <h3>
              Converted balances through {filters.end} · {data.fx.base}
            </h3>
            {data.fx.complete ? (
              <Report
                rows={data.fx.balances}
                columns={["account", "net_debit"]}
              />
            ) : (
              <>
                <p role="status">
                  Rates are missing for these posting dates. Add rates to
                  calculate the complete balances.
                </p>
                <Report rows={data.fx.missing} />
              </>
            )}
            <h3>Dated FX rates</h3>
            <Report
              rows={data.rates.filter((r: Values) => r.kind === "FX rate")}
              columns={["date", "currency", "base", "rate", "reference"]}
            />
          </>
        )}
        {data && tab === "Tax filings" && (
          <>
            <div className="row">
              <h3>Filing worksheet · {filters.currency}</h3>
              <button
                disabled={!taxRows.length}
                onClick={() =>
                  CSV(
                    taxRows.map((row) => ({
                      ...row,
                      currency: filters.currency,
                      start: filters.start,
                      end: filters.end,
                    })),
                    "MerchPilot-tax-worksheet",
                  )
                }
              >
                Export worksheet
              </button>
            </div>
            <Report
              rows={taxRows}
              columns={[
                "code",
                "sales_base",
                "purchase_base",
                "output",
                "input",
                "net_tax",
              ]}
            />
            <h3>Filed periods</h3>
            <Report
              rows={data.filings}
              columns={[
                "currency",
                "start",
                "end",
                "reference",
                "tax_totals",
                "balance",
                "by",
              ]}
            />
            <h3>Effective tax codes</h3>
            <Report
              rows={data.rates.filter((r: Values) => r.kind === "Tax rate")}
              columns={["code", "date", "rate", "decimals", "reference"]}
            />
          </>
        )}
        {data && tab === "Bank feeds" && (
          <>
            <h3>Statement transactions</h3>
            <p>{unmatched.length} unmatched statement transactions</p>
            <Report
              rows={data.bank}
              columns={[
                "bank",
                "currency",
                "transaction_id",
                "date",
                "amount",
                "description",
                "matched_source",
              ]}
            />
            <h3>Unmatched bank movements in the ledger</h3>
            <Report
              rows={data.unmatched_books}
              columns={["source", "currency", "date", "amount", "reference"]}
            />
          </>
        )}
      </section>
      {data && canPost && (
        <form className="card sheet stack" key={kind} onSubmit={submit}>
          <h3>{kind}</h3>
          <label>
            Operation
            <select value={kind} onChange={(e) => setOperation(e.target.value)}>
              {opts.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <div className="inputs">
            {kind === "FX rate" && [
              field("date", "date", p.d.today),
              field("currency"),
              field("base", "text", base),
              field("rate", "number"),
              field("reference"),
            ]}
            {kind === "FX exchange" && [
              field("date", "date", p.d.today),
              field("sold"),
              field("bought"),
              field("sold_amount", "number"),
              field("bought_amount", "number"),
              field("reference"),
            ]}
            {kind === "Tax rate" && [
              field("code"),
              field("date", "date", p.d.today),
              field("rate", "number"),
              field("decimals", "number", "2"),
              field("reference"),
            ]}
            {kind === "Tax filing" && [
              field("start", "date", filters.start),
              field("end", "date", filters.end),
              field("currency", "text", filters.currency),
              field("reference"),
            ]}
            {kind === "Tax payment" && (
              <>
                <label>
                  Filing
                  <select name="filing" required>
                    <option value="">Choose…</option>
                    {data.filings
                      .filter((r: Values) => Number(r.balance) > 0)
                      .map((r: Values) => (
                        <option key={r.id} value={r.id}>
                          {r.reference} · {r.currency} {r.balance}
                        </option>
                      ))}
                  </select>
                </label>
                {field("date", "date", p.d.today)}
                {field("amount", "number")}
                {field("reference")}
              </>
            )}
            {kind === "Bank import" && [
              field("bank"),
              field("currency", "text", currency),
            ]}
            {kind === "Bank sync" && (
              <label>
                Connected bank
                <select name="bank" required>
                  <option value="">Choose…</option>
                  {data.feeds.map((x: string) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
            )}
            {kind === "Bank match" && (
              <>
                <label>
                  Transaction
                  <select
                    name="transaction"
                    required
                    value={transaction}
                    onChange={(e) => setTransaction(e.target.value)}
                  >
                    <option value="">Choose…</option>
                    {unmatched.map((r: Values) => (
                      <option value={r.id} key={r.id}>
                        {r.bank} · {r.date} · {r.currency} {r.amount} ·{" "}
                        {r.transaction_id}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Ledger movement
                  <select name="source" required>
                    <option value="">Choose…</option>
                    {candidates.map((r: Values) => (
                      <option key={r.source} value={r.source}>
                        {r.reference} · {r.date} · {r.source}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
          </div>
          {kind === "Tax filing" && (
            <p>
              Enter the authority acknowledgment reference after submitting the
              worksheet on the relevant portal.
            </p>
          )}
          {kind === "Bank import" && (
            <>
              <label>
                Statement CSV file
                <input
                  type="file"
                  accept=".csv,text/csv"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (file && file.size <= 200000)
                      setStatement(await file.text());
                    else if (file) p.notify("Use a CSV under 200 KB");
                  }}
                />
              </label>
              <label>
                Statement CSV
                <textarea
                  name="csv"
                  required
                  value={statement}
                  onChange={(e) => setStatement(e.target.value)}
                  placeholder="transaction_id,date,amount,description"
                />
              </label>
            </>
          )}
          {kind === "Bank sync" && !data.feeds.length && (
            <p>Configure a read-only statement feed to sync a bank.</p>
          )}
          <button
            className="primary"
            disabled={p.busy || (kind === "Bank sync" && !data.feeds.length)}
          >
            Save {kind.toLowerCase()}
          </button>
        </form>
      )}
    </div>
  );
}

export function Advanced(p: Panel) {
  if (
    p.screen === "Procurement" &&
    location.hash.endsWith("/supplier-performance")
  )
    return <Planning p={p} view="suppliers" />;
  if (
    p.screen === "BI Dashboard" &&
    location.hash.endsWith("/delivery-prediction")
  )
    return <Planning p={p} view="delivery" />;
  if (p.screen === "AI Copilot") return <Copilot {...p} />;
  if (p.screen === "BI Dashboard") return <Analytics {...p} />;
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
        "Warehouse bin",
        "Goods receipt",
        "Fabric roll QC",
        "Stock reservation",
        "Bin transfer",
        "Stock adjustment",
        "Material return",
        "Supplier bill",
        "Supplier credit note",
        "Supplier payment",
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
    [materials, setMaterials] = useState<Values[]>([]),
    [rollQuery, searchRoll] = useState("");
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
      .then((x) => {
        const bom = x.rows.find(
          (r: Values) => r.kind === "BOM" && r.revision === x.current_bom,
        );
        setMaterials(bom?.requirements.map((r: Values, i: number) => ({
          ...r, category: bom.materials[i].category,
        })) || []);
      })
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
    if (["bin", "from_bin", "to_bin"].includes(k))
      return data.bins.map((bin: string) => [bin, bin]);
    if (k === "issue")
      return rows
        .filter((r) => r.kind === "Material issue")
        .map((r) => [
          r.revision,
          "#" + r.revision + " · " + r.quantity + " issued",
        ]);
    if (["track_rolls", "manual_hold"].includes(k))
      return [["false", "No"], ["true", "Yes"]];
    if (k === "receipt") {
      const source = rows.find(
        (r) =>
          r.revision ===
          Number(kind === "Material return" ? draft.issue : draft.purchase),
      );
      return data.receipts
        .filter((r: Values) => {
          if (kind === "Fabric roll QC") return !!r.roll_id;
          if (kind === "Stock reservation") {
            if (!data.lots.some((lot: Values) => lot.receipt === r.receipt && Number(lot.available) > 0)) return false;
            if (source?.track_rolls && !r.roll_id) return false;
          }
          if (!source) return true;
          if (kind === "Material return")
            return source.allocations?.some(
              (a: Values) => a.receipt === r.receipt,
            );
          if (kind === "Stock reservation")
            return ["item", "unit", "supplier"].every(
              (key) => source[key] === r[key],
            );
          return true;
        })
        .map((r: Values) => [
          r.receipt,
          "#" + r.receipt + " / " + (r.roll_id ? r.roll_id + " / shade " + r.shade_lot + " / " + r.qc_status : r.lot) + " / " + r.item,
        ]);
    }
    if (k === "bill")
      return data.supplier_balances
        .filter((r: Values) => Number(r.balance) > 0)
        .map((r: Values) => [
          r.bill,
          r.reference + " · " + r.currency + " " + r.balance,
        ]);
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
  const rollNeedle = rollQuery.trim().toLowerCase();
  const visibleLots: Values[] = data.lots.filter((lot: Values) => !rollNeedle ||
    [lot.barcode, lot.roll_id, lot.shade_lot, lot.lot].some((value) => value?.toLowerCase().includes(rollNeedle)));
  const labelRolls = data.receipts.filter((lot: Values) => rollNeedle && lot.roll_id &&
    [lot.barcode, lot.roll_id].some((value) => value.toLowerCase() === rollNeedle));
  const submittedPurchase = rows.find((row) => row.kind === "Purchase order" && row.revision === Number(draft.purchase));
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
            <button onClick={() => p.go("Procurement/supplier-performance")}>
              Supplier performance
            </button>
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
                "expired",
                "qc_unavailable",
              ]}
            />
            <div className="row">
              <h3>Lot and bin balances</h3>
              <label>Scan or search fabric barcode
                <input type="search" value={rollQuery} onChange={(event) => searchRoll(event.target.value)} />
              </label>
              {labelRolls.map((lot: Values) => (
                <a key={lot.receipt} className="btn" href={"/api/warehouse/roll-label/" + lot.receipt}>
                  Download label / {lot.roll_id}
                </a>
              ))}
              <button
                disabled={!visibleLots.length}
                onClick={() => CSV(visibleLots, "Warehouse-lots")}
              >
                Export lot balances
              </button>
            </div>
            <Report
              rows={visibleLots}
              columns={[
                "receipt",
                "lot",
                "roll_id",
                "barcode",
                "shade_lot",
                "qc_status",
                "qc_points",
                "bin",
                "item",
                "supplier",
                "unit",
                "expiry",
                "on_hand",
                "reserved",
                "available",
                "currency",
                "value",
              ]}
            />
            <h3>Supplier bills and payments</h3>
            <Report
              rows={data.supplier_balances}
              columns={[
                "bill",
                "reference",
                "supplier",
                "currency",
                "due",
                "amount",
                "paid",
                "credited",
                "balance",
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
      {kind === "Fabric roll QC" && p.id.role !== "reviewer" &&
        <p className="card pad">A merchandiser can sign off fabric roll inspections.</p>}
      {p.can && (!useScope || ref) && (kind !== "Fabric roll QC" || p.id.role === "reviewer") && (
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
          {kind === "Goods receipt" && submittedPurchase?.track_rolls &&
            <p>Receive one roll per line. Enter its ID, shade lot, measured length and usable width. Leave Barcode empty to use its roll ID.</p>}
          {kind === "Fabric roll QC" && <p>
            Count inspected linear yards once at their capped score of 1 to 4 points.
            A full-roll inspection within the entered limit releases it for reservation.
          </p>}
          {kind === "Stock reservation" && <p>
            Scan a roll barcode or select eligible stock. A fabric allocation keeps one shade lot per material.
          </p>}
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
                value: draft[k] ??
                  (k === "track_rolls"
                    ? String(materials.some((item) => item.item === draft.item && item.category === "Fabric"))
                    : k === "manual_hold" ? "false" : f.default ?? ""),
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
function Sources({
  p,
  rows,
  tab = "Verification",
}: {
  p: Panel;
  rows: Values[];
  tab?: string;
}) {
  const unique = [
    ...new Map(rows.map((r) => [r.order + "/" + r.line, r])).values(),
  ];
  return (
    unique.length > 0 && (
      <div className="row wrap-row">
        {unique.map((r) => {
          const o = p.d.orders.find((o) => o.id === r.order);
          return (
            o && (
              <button
                key={r.order + "/" + r.line}
                onClick={() => p.detail(o, r.line, tab)}
              >
                {r.reference} · {o.lines[r.line]?.style} /{" "}
                {o.lines[r.line]?.color}
              </button>
            )
          );
        })}
      </div>
    )
  );
}
export function Planning({
  p,
  view,
  scope,
}: {
  p: Panel;
  view: "capacity" | "suppliers" | "delivery";
  scope?: string;
}) {
  const [period, setPeriod] = useState("30");
  const [filter, setFilter] = useState("");
  const [order, line] = scope?.split("-") || [];
  const path =
    "planning/" +
    view +
    "?" +
    new URLSearchParams(order ? { order, line: line || "0" } : { period });
  const { data, error } = useLoad(path, p.d.revision);
  const title = {
    capacity: "Factory capacity",
    suppliers: "Supplier performance",
    delivery: "Delivery prediction",
  }[view];
  const back = {
    capacity: "Factory Sourcing",
    suppliers: "Procurement",
    delivery: "Shipment Management" + (scope ? "/" + scope : ""),
  }[view];
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading {title.toLowerCase()}…</p>;
  const rows: Values[] =
    view === "capacity"
      ? data.windows
      : view === "suppliers"
        ? data.scorecard
        : data.predictions;
  const key = view === "suppliers" ? "supplier" : "factory";
  const names = [...new Set<string>(rows.map((r) => r[key]))].sort();
  const show = (r: Values) => !filter || r[key] === filter;
  const display = rows.filter(show);
  return (
    <div className="merch stack">
      <section className="card sheet stack">
        <div className="between">
          <h3>{title}</h3>
          <button onClick={() => p.go(back)}>
            Open {view === "delivery" ? "shipments" : back}
          </button>
        </div>
        <div className="row wrap-row">
          {!scope && (
            <label>
              {label(key)}
              <select
                aria-label={label(key)}
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="">All</option>
                {names.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
          )}
          {view === "suppliers" && (
            <label>
              PO due period
              <select
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
              >
                <option value="7">Last 7 days</option>
                <option value="30">Last 30 days</option>
                <option value="90">Last 90 days</option>
                <option value="last-month">Previous calendar month</option>
              </select>
            </label>
          )}
          {(view === "suppliers" ? data.evidence : rows).length > 0 && (
            <a className="btn" href={"/api/" + path + "&format=xlsx"}>
              Export register
            </a>
          )}
        </div>
        {view === "capacity" && (
          <>
            <p>
              Available pieces equal window capacity less external bookings and
              unpacked pieces from approved ERP orders. Load follows the
              inspection plan or order target.
            </p>
            <Report
              rows={display}
              columns={[
                "factory",
                "start",
                "end",
                "capacity",
                "booked",
                "load",
                "available",
                "expiry",
                "overlap",
              ]}
            />
            {display
              .filter((r) => r.lines.length)
              .map((r) => (
                <details key={r.revision}>
                  <summary>
                    {r.factory} · {r.start} to {r.end} ·{" "}
                    {r.load.toLocaleString()} ERP pieces
                  </summary>
                  <Sources p={p} rows={r.lines} />
                </details>
              ))}
          </>
        )}
        {view === "suppliers" && (
          <>
            <p>
              {data.start} to {data.end} · On time in full means the supplier’s
              accepted quantity reached the PO quantity by its due date.
            </p>
            <Report
              rows={display}
              columns={[
                "supplier",
                "due_lines",
                "otif",
                "otif_pct",
                "late_completed",
                "incomplete",
                "receipts_with_quality",
                "rejected_receipts",
              ]}
            />
          </>
        )}
        {view === "delivery" && (
          <>
            <p>
              Projected dispatch uses packing movements over the last 14
              completed days, active bookings and the T&A plan. Forecasts use
              calendar days.
            </p>
            {display.map((r) => (
              <article className="planning-record" key={r.order + "/" + r.line}>
                <div className="between">
                  <strong>
                    {r.reference} · {r.style} / {r.color}
                  </strong>
                  <b>{r.status}</b>
                </div>
                <div className="facts">
                  <span>
                    Shipment target {r.target}
                    {!r.confirmed_target && " · pending approval"}
                  </span>
                  <span>Projected dispatch {r.projected_dispatch || "—"}</span>
                  <span>
                    Latest recorded consignment ETA{" "}
                    {r.latest_consignment_eta || "—"}
                  </span>
                </div>
                <div className="facts">
                  <span>Unshipped {r.remaining ?? "Pending approval"}</span>
                  <span>Booked {r.booked_pieces} pcs</span>
                  <span>
                    Average packing{" "}
                    {r.packing_rate == null
                      ? "Insufficient history"
                      : Number(r.packing_rate).toLocaleString(undefined, {
                          maximumFractionDigits: 1,
                        }) + " pcs/day"}
                  </span>
                  <span>
                    {r.packing_days_observed} days with packing activity
                  </span>
                </div>
                {r.notes && <p>{r.notes}</p>}
                <Sources p={p} rows={[r]} />
              </article>
            ))}
            {!display.length && <p>No order lines in this selection.</p>}
          </>
        )}
      </section>
      {view === "capacity" && (
        <section className="card sheet stack">
          <h3>Demand without an allocation</h3>
          <Report
            rows={data.uncovered.filter(show)}
            columns={["reference", "factory", "planned", "remaining", "reason"]}
          />
          <Sources p={p} rows={data.uncovered.filter(show)} />
        </section>
      )}
      {view === "suppliers" && (
        <section className="card sheet stack">
          <h3>Purchase and receipt evidence</h3>
          <Report
            rows={data.evidence.filter(show)}
            columns={[
              "supplier",
              "reference",
              "item",
              "due",
              "ordered",
              "accepted_by_due",
              "accepted",
              "rejected",
              "unit",
              "unit_price",
              "currency",
              "status",
            ]}
          />
          <Sources p={p} rows={data.evidence.filter(show)} />
        </section>
      )}
    </div>
  );
}

function Copilot(p: Panel) {
  const [question, setQuestion] = useState("");
  const [ai, setAi] = useState(false);
  const [turns, setTurns] = useState<Values[]>([]);
  const last = turns.at(-1);
  return (
    <div className="merch stack">
      <form
        className="card sheet stack"
        onSubmit={(e) => {
          e.preventDefault();
          const payload = {
            question,
            ai: ai && !!p.w.cloud,
            focus: last?.focus,
          };
          p.run(async () => {
            const result = await api("copilot", payload);
            setTurns([
              ...turns.slice(-5),
              { ...result, question, payload, revision: p.d.revision },
            ]);
            setQuestion("");
          });
        }}
      >
        <div className="between">
          <h3>Evidence-grounded ERP Copilot</h3>
          <button
            type="button"
            disabled={p.busy || !last}
            onClick={() => {
              setTurns([]);
              setQuestion("");
            }}
          >
            New conversation
          </button>
        </div>
        <label>
          Question
          <input
            required
            value={question}
            maxLength={400}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={last ? "Ask a follow-up…" : "Ask in Bangla or English"}
          />
        </label>
        <div className="row wrap-row">
          {[
            "Which orders are at risk?",
            "Top five priority orders",
            "Which factory had the most delays last month?",
            "Show overdue receivables",
            "Show final QC results",
            "Predict delivery for PO-7801",
          ].map((q) => (
            <button type="button" key={q} onClick={() => setQuestion(q)}>
              {q}
            </button>
          ))}
        </div>
        {p.w.cloud && (
          <label className="inline-check">
            <input
              type="checkbox"
              checked={ai}
              onChange={(e) => setAi(e.target.checked)}
            />{" "}
            Use configured AI to classify the question
          </label>
        )}
        <button className="primary" disabled={p.busy}>
          Ask Copilot
        </button>
      </form>
      {turns.slice(0, -1).map((turn, i) => (
        <details className="card sheet" key={i}>
          <summary>{turn.question}</summary>
          <p>{turn.summary}</p>
          <Report rows={turn.rows} />
        </details>
      ))}
      {last && (
        <section className="card sheet stack" aria-label="Copilot answer">
          <div>
            <small>{last.mode}</small>
            <h3>{last.question}</h3>
            <p>{last.summary}</p>
          </div>
          {last.calculation && <p className="facts">{last.calculation}</p>}
          {last.intent === "delivery_rank" && last.rows.length > 0 && (
            <div
              className="production-bars"
              role="img"
              aria-label="Late completions by factory. Exact counts in the table below."
            >
              <small>Late completions by factory</small>
              {last.rows.slice(0, 10).map((row: Values) => (
                <div className="production-bar" key={row.factory}>
                  <small>
                    {row.factory} · {row.late}
                  </small>
                  <span
                    style={{
                      width:
                        (100 * row.late) / Math.max(1, last.rows[0].late) + "%",
                    }}
                  />
                </div>
              ))}
            </div>
          )}
          <Report
            rows={last.rows}
            columns={
              last.rows.length
                ? Object.keys(last.rows[0]).filter(
                    (k) => !["order", "line"].includes(k),
                  )
                : undefined
            }
          />
          {!!last.sources?.length && (
            <>
              <h4>Source order lines</h4>
              <Sources
                p={p}
                rows={last.sources}
                tab={last.intent === "impact" ? "PO revisions" : "Verification"}
              />
            </>
          )}
          {!!last.next_steps?.length && (
            <>
              <h4>Next steps</h4>
              <ul>
                {last.next_steps.map((s: string) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </>
          )}
          {last.revision !== p.d.revision && (
            <p role="status">
              Workspace updated since this answer. Ask again for the latest
              figures.
            </p>
          )}
          {!!last.rows.length && (
            <div className="row wrap-row">
              <button onClick={() => CSV(last.rows, "MerchPilot-Copilot")}>
                Export evidence
              </button>
              {["xlsx", "pdf"].map((ext) => (
                <button
                  key={ext}
                  disabled={p.busy}
                  onClick={() =>
                    p.run(async () => {
                      const blob = await api(
                        "copilot",
                        { ...last.payload, format: ext },
                        true,
                      );
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = "MerchPilot-Copilot." + ext;
                      a.click();
                      setTimeout(() => URL.revokeObjectURL(url), 60000);
                    })
                  }
                >
                  Export {ext.toUpperCase()}
                </button>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function Trends(p: Panel) {
  const [period, setPeriod] = useState("30");
  const [factory, setFactory] = useState("");
  const [buyer, setBuyer] = useState("");
  const [owner, setOwner] = useState("");
  const [view, setView] = useState("production");
  const q = new URLSearchParams({
    period,
    factory,
    buyer,
    owner,
    view,
  }).toString();
  const path = "bi/trends?" + q;
  const { data, error } = useLoad(path, p.d.revision);
  const current =
    data &&
    ["period", "factory", "buyer", "owner"].every(
      (k) => data.filters[k] === new URLSearchParams(q).get(k),
    );
  const rows: Values[] = current ? data[view] : [];
  const max = Math.max(
    1,
    ...rows.flatMap((r) => [r.packed || 0, r.shipped || 0]),
  );
  const shipping = rows.filter((r) => r.packed || r.shipped);
  return (
    <section className="card sheet stack">
      <h3>Advanced analytics</h3>
      <div className="inputs">
        <label>
          Period
          <select value={period} onChange={(e) => setPeriod(e.target.value)}>
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
            <option value="last-month">Previous calendar month</option>
          </select>
        </label>
        {[
          ["Factory", factory, setFactory],
          ["Buyer", buyer, setBuyer],
          ["Owner", owner, setOwner],
        ].map(([key, value, set]) => (
          <label key={String(key)}>
            {String(key)}
            <select
              value={String(value)}
              onChange={(e) => (set as (v: string) => void)(e.target.value)}
            >
              <option value="">All</option>
              {(data?.options[String(key).toLowerCase()] || []).map(
                (x: string) => (
                  <option key={x}>{x}</option>
                ),
              )}
            </select>
          </label>
        ))}
        <label>
          Analysis
          <select value={view} onChange={(e) => setView(e.target.value)}>
            <option value="production">Production & shipping</option>
            <option value="deliveries">Factory delivery performance</option>
            <option value="receivables">Buyer receivables</option>
          </select>
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {!error && !current && <p role="status">Loading selected analytics…</p>}
      {current && (
        <>
          <div className="between">
            <p>
              {view === "receivables"
                ? "Current balances by invoice currency"
                : data.start + " to " + data.end + " · Dhaka"}
            </p>
            {!!rows.length && (
              <div className="row wrap-row">
                {["csv", "xlsx", "pdf"].map((ext) => (
                  <a
                    className="btn"
                    key={ext}
                    href={"/api/" + path + "&format=" + ext}
                  >
                    Export {ext.toUpperCase()}
                  </a>
                ))}
              </div>
            )}
          </div>
          {view === "production" && (
            <>
              <div className="facts">
                <span>
                  Packed{" "}
                  {rows.reduce((n, r) => n + r.packed, 0).toLocaleString()}
                </span>
                <span>
                  Shipped{" "}
                  {rows.reduce((n, r) => n + r.shipped, 0).toLocaleString()}
                </span>
              </div>
              {shipping.length > 0 && (
                <div
                  role="img"
                  aria-label="Daily packed and shipped quantities. Exact figures in the table."
                  className="production-bars"
                >
                  <small>Packed · green &nbsp; Shipped · blue</small>
                  {shipping.map((r) => (
                    <div className="production-bar" key={r.date}>
                      <small>{r.date}</small>
                      <div>
                        <span
                          style={{
                            width: Math.max(0, (r.packed / max) * 100) + "%",
                          }}
                        />
                        <span
                          style={{
                            width: Math.max(0, (r.shipped / max) * 100) + "%",
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
          <Report rows={rows} />
          <h4>Delivery risk in this selection</h4>
          <Sources p={p} rows={data.risks} />
          {!data.risks.length && (
            <p>No lines due within seven days with shipment outstanding.</p>
          )}
        </>
      )}
    </section>
  );
}

function Analytics(p: Panel) {
  const { data, error, refresh } = useLoad("bi", p.d.revision);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading analytics…</p>;
  const rows = data.lines as Values[];

  return (
    <div className="merch stack">
      <section className="card sheet stack">
        <div className="between">
          <h3>Management dashboard</h3>
          <div className="row wrap-row">
            {p.id.full && (
              <button onClick={() => p.go("Factory Sourcing/capacity-plan")}>
                Factory capacity
              </button>
            )}
            {p.id.full && (
              <button onClick={() => p.go("Procurement/supplier-performance")}>
                Supplier performance
              </button>
            )}
            <button onClick={() => p.go("BI Dashboard/delivery-prediction")}>
              Delivery prediction
            </button>
          </div>
        </div>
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
        <h3>Follow-up priorities</h3>
        <div className="facts">
          <button onClick={() => p.go("Follow-ups/overdue")}>
            Escalated · {p.d.signals?.escalated || 0}
          </button>
          <button onClick={() => p.go("Follow-ups/upcoming")}>
            Due within 3 days · {p.d.signals?.upcoming || 0}
          </button>
          {p.id.full && (
            <>
              <button onClick={() => p.go("Follow-ups/reminders")}>
                Reminders due · {p.d.signals?.reminders || 0}
              </button>
              <button onClick={() => p.go("Follow-ups/replies")}>
                Replies to review · {p.d.signals?.replies || 0}
              </button>
            </>
          )}
        </div>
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
      <Trends {...p} />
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
      {p.id.full && (
        <section className="card sheet stack">
          <div className="row">
            <h3>Ledger and warehouse reconciliation</h3>
            <button onClick={() => p.go("Commercial & Finance/ledger")}>
              General ledger
            </button>
          </div>
          {data.finance_activity && (
            <div className="facts">
              <span>
                Unmatched bank transactions{" "}
                {data.finance_activity.unmatched_bank}
              </span>
              <span>
                Filed tax periods {data.finance_activity.filed_tax_periods}
              </span>
              <span>
                {data.fx_summary?.complete
                  ? "BDT COGS " + data.fx_summary.cogs
                  : "BDT report needs dated FX rates"}
              </span>
              <button
                onClick={() =>
                  p.go("Commercial & Finance/financial-operations")
                }
              >
                FX, tax & bank feeds
              </button>
            </div>
          )}
          <Report
            rows={data.accounting}
            columns={[
              "currency",
              "assets",
              "liabilities",
              "equity",
              "period_profit",
              "inventory",
              "warehouse_value",
              "inventory_difference",
              "wip",
              "cogs",
              "supplier_credits",
              "filed_tax_balance",
              "balance_check",
            ]}
          />
        </section>
      )}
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
                        .filter(
                          (x) =>
                            x.kind === edit.role &&
                            (x.status === "Active" || x.name === edit.partner),
                        )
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
              {r.notes} | {r.stage || r.decision || r.requested_delivery || ""} {r.count || ""} ·{" "}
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

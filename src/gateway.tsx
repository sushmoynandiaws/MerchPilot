import { useState, useRef } from "react";
import {
  Activity,
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  History,
  KeyRound,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  Waypoints,
} from "lucide-react";
import { api, timestamp, type Values } from "./data";
import { Badge, Empty } from "./shared";
import type { Panel } from "./automation";
import "./gateway.css";

const prompts = {
  "Quick ping": "Reply with just the word Ready.",
  "Bangla reply":
    "বাংলায় এক বাক্যে একজন ক্রেতাকে জানাও যে তার নমুনা অনুমোদনের অপেক্ষায় আছে।",
  "Short summary":
    "Summarize in one sentence. The buyer requested 1,200 pieces. The supplier confirmed 1,000. The shipment date is still pending.",
};
const name = (v: string) => (v === "Gemini" ? "Google Gemini" : v);
const ms = (n?: number) => (n == null ? "—" : n.toLocaleString() + " ms");
const sum = (rows: Values[], k: string) =>
  rows.reduce((a, r) => a + (r[k] ?? 0), 0);
const period = (days: number) => (days === 1 ? "24 hours" : days + " days");
function usage(rows: Values[]) {
  const known = sum(rows, "reported"),
    all = sum(rows, "attempts");
  return !all
    ? "0"
    : !known
      ? "Unknown"
      : sum(rows, "tokens").toLocaleString() + (known < all ? "+" : "");
}
function Model({ r, edit }: { r: Values; edit?: () => void }) {
  return (
    <div className="gw-model">
      <span aria-hidden className={"gw-icon " + r.provider}>
        {r.provider === "Compatible" && <Waypoints />}
      </span>
      <div>
        <strong>{name(r.provider)}</strong>
        {r.label && r.label !== r.provider && <small>{r.label}</small>}
        {r.provider === "OpenAI" && r.base !== "https://api.openai.com/v1" && (
          <small>{r.base}</small>
        )}
        <code>{r.model}</code>
        {edit && (
          <button className="gw-link" onClick={edit}>
            Edit
          </button>
        )}
      </div>
    </div>
  );
}
function state(r: Values) {
  return r.cooldown > 0
    ? "Cooling down"
    : r.inFlight
      ? "Busy"
      : r.outcome && r.outcome !== "OK"
        ? "Degraded"
        : r.verified
          ? "Active"
          : "Unverified";
}
export function Gateway(
  props: Panel & { days: number; range: (days: number) => void },
) {
  const {
    admin,
    busy,
    dialog,
    work,
    refresh,
    notify,
    settings: s,
    days,
    range,
  } = props;
  const [provider, choose] = useState(""),
    [models, select] = useState<string[]>([]),
    [query, search] = useState("");
  const [prompt, write] = useState(""),
    [skip, skipFirst] = useState(false),
    [response, show] = useState<Values>(),
    [testing, test] = useState(false);
  const sandbox = useRef<HTMLElement>(null);
  const routes: Values[] = s.items,
    totals: Values[] = s.totals ?? [],
    activity: Values[] = s.activity;
  const primary = routes[0],
    backups = routes.slice(1).filter((r) => state(r) === "Active").length;
  const sources = [...routes, ...totals, ...activity];
  const providers = Array.from(
    new Set([
      ...Object.keys(s.providers),
      ...sources.map((r) => r.provider as string),
    ]),
  );
  const catalog = Array.from(
    new Set([
      ...sources
        .filter((r) => !provider || provider === r.provider)
        .map(
          (r) =>
            (r.reported && typeof r.reported === "string"
              ? r.reported
              : r.model) as string,
        ),
      ...models,
    ]),
  ).sort();
  const match = (r: Values) =>
    (!provider || provider === r.provider) &&
    (!models.length ||
      models.includes(typeof r.reported === "string" ? r.reported : r.model));
  const stats = totals.filter(match);
  const active = routes.filter((r) => state(r) === "Active").length;
  const first = routes[Number(skip && routes.length > 1)];
  const count = (n: number, unit: string) =>
    n.toLocaleString() + " " + unit + (n === 1 ? "" : "s");
  const shown = routes.filter((r) =>
    [name(r.provider), r.label, r.model, r.base]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  const edit = (id: string, action: string) =>
    work(async () => {
      try {
        await api("gateway/edit", { id, action });
        notify(action === "ping" ? "Generation verified" : "Routing updated");
      } finally {
        await refresh();
      }
    });
  const canTest = admin && !busy && !!routes.length;
  function run(text: string, backup: boolean) {
    if (!canTest || !text.trim() || (backup && routes.length < 2)) return;
    show(undefined);
    test(true);
    work(async () => {
      try {
        show(await api("gateway/benchmark", { text, skip: backup }));
      } catch (e: any) {
        show({ mode: e.message, attempts: [] });
      } finally {
        test(false);
        await refresh();
      }
    });
  }
  const attempts: Values[] = response?.attempts ?? [];
  const success = attempts.find((x) => x.result === "OK");
  return (
    <div className="gateway">
      <div className="gw-tools">
        <label>
          Activity range
          <select
            disabled={busy}
            value={days}
            onChange={(e) => range(+e.target.value)}
          >
            {[1, 7, 30, 90].map((n) => (
              <option key={n} value={n}>
                {period(n)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Provider
          <select
            value={provider}
            onChange={(e) => {
              choose(e.target.value);
              select([]);
            }}
          >
            <option value="">All providers</option>
            {providers.map((v) => (
              <option key={v} value={v}>
                {name(v)}
              </option>
            ))}
          </select>
        </label>
        <div className="gw-select">
          <span>Models</span>
          <details
            onBlur={(e) => {
              if (
                e.relatedTarget &&
                !e.currentTarget.contains(e.relatedTarget as Node)
              )
                e.currentTarget.open = false;
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") e.currentTarget.open = false;
            }}
          >
            <summary>
              {models.length ? models.length + " selected" : "All models"}{" "}
              <ChevronDown />
            </summary>
            <div className="card">
              <button onClick={() => select([])}>
                All models{!models.length && <Check />}
              </button>
              {catalog.map((m) => (
                <label key={m} className="inline">
                  <input
                    type="checkbox"
                    checked={models.includes(m)}
                    onChange={() =>
                      select(
                        models.includes(m)
                          ? models.filter((x) => x !== m)
                          : [...models, m],
                      )
                    }
                  />
                  {m}
                </label>
              ))}
            </div>
          </details>
        </div>
        <div className="row">
          <button
            aria-label="Refresh routes"
            title="Refresh routes"
            disabled={busy}
            onClick={() => work(refresh)}
          >
            <RefreshCw />
          </button>
          {admin && (
            <>
              <button
                disabled={busy || !routes.length}
                onClick={() => dialog("Cloud processing")}
              >
                Cloud processing
              </button>
              <button
                className="primary"
                aria-label="Add provider"
                disabled={busy || routes.length >= 5}
                title={
                  routes.length >= 5
                    ? "Five routes configured"
                    : "Add provider key"
                }
                onClick={() => dialog("Add provider")}
              >
                <Plus />
                Add provider key
              </button>
            </>
          )}
        </div>
      </div>
      <section className="card pad stack" aria-label="AI request monitoring">
        <div className="between">
          <h2>AI request monitoring</h2>
          <small>{period(days)}</small>
        </div>
        {s.monitoring?.sampled && (
          <p>Showing the most recent 5,000 requests in this period.</p>
        )}
        {s.monitoring?.rows?.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Workflow",
                    "Requests",
                    "Primary",
                    "Fallback",
                    "Unavailable",
                    "Busy",
                    "Limited",
                    "Provider attempts",
                    "P95 latency",
                  ].map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {s.monitoring.rows.map((x: Values) => (
                  <tr key={x.purpose}>
                    <th scope="row">{x.purpose}</th>
                    {[
                      "requests",
                      "primary",
                      "fallback",
                      "unavailable",
                      "busy",
                      "limited",
                      "attempts",
                    ].map((k) => (
                      <td key={k}>{x[k]}</td>
                    ))}
                    <td>{ms(x.p95_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No workflow requests in this period.</Empty>
        )}
        <small>
          Counts one request across primary and backup routes. Provider tests
          appear in the activity log.
        </small>
      </section>
      <div className="gw-stats">
        <article className="card">
          <div className="gw-caption">
            Primary provider <span>{primary ? "Primary route" : "Local"}</span>
          </div>
          {primary ? <Model r={primary} /> : <b>Local rules</b>}
          <small>
            {primary
              ? ms(primary.ms) + " · " + state(primary)
              : "No external calls"}
          </small>
        </article>
        <article className="card">
          <div className="gw-caption">
            Configured keys <span>{routes.length} registered</span>
          </div>
          <b>{count(active, "active key")}</b>
          <small>
            {primary ? 1 : 0} primary · {Math.max(routes.length - 1, 0)}{" "}
            fallback
          </small>
        </article>
        <article className="card">
          <div className="gw-caption">
            Gateway activity <span>{period(s.days)}</span>
          </div>
          <b>
            {sum(stats, "messages").toLocaleString()} <small>AI messages</small>
          </b>
          <small>
            {usage(stats)} tokens · {count(sum(stats, "attempts"), "attempt")}
          </small>
        </article>
        <article className="card">
          <div className="gw-caption">
            Gateway resilience <span>{backups} ready</span>
          </div>
          <b>
            {backups
              ? state(primary) === "Active"
                ? "Primary + backups"
                : "Backup available"
              : primary
                ? state(primary) === "Active"
                  ? "Primary only"
                  : "No ready route"
                : "No routes"}
          </b>
          <small>
            {primary
              ? backups + " of " + (routes.length - 1) + " backups available"
              : "Add a verified key to start"}
          </small>
        </article>
      </div>
      <section className="card gw-vault">
        <div className="gw-head">
          <div>
            <h2>
              <KeyRound />
              Registered API Keys Vault ({routes.length})
            </h2>
            <p>
              Activity filters change usage totals only. Routes run in the order
              below.
            </p>
          </div>
          <label className="gw-search">
            <Search />
            <input
              type="search"
              aria-label="Search provider or model"
              placeholder="Search provider or model…"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
        </div>
        {shown.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Provider &amp; model</th>
                  {admin && <th>Masked API key</th>}
                  <th>Latency</th>
                  <th>{s.days === 1 ? "24h" : s.days + "d"} activity</th>
                  <th>Status</th>
                  {admin && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => {
                  const rows = stats.filter((a) => a.route === r.id),
                    status = state(r);
                  return (
                    <tr key={r.id}>
                      <td>
                        <Model
                          r={r}
                          edit={
                            admin ? () => dialog("Change model", r) : undefined
                          }
                        />
                      </td>
                      {admin && (
                        <td>
                          <code className="gw-mask">{r.masked}</code>
                        </td>
                      )}
                      <td>
                        <code>{ms(r.ms)}</code>
                        <small>{r.inFlight} in flight</small>
                      </td>
                      <td>
                        <code>{count(sum(rows, "attempts"), "attempt")}</code>
                        <small>{usage(rows)} tokens</small>
                      </td>
                      <td>
                        <Badge
                          text={status}
                          tone={
                            status === "Active"
                              ? "green"
                              : status === "Busy"
                                ? "blue"
                                : "gold"
                          }
                        />
                        {r.cooldown > 0 && (
                          <small>{r.cooldown}s remaining</small>
                        )}
                      </td>
                      {admin && (
                        <td>
                          <div className="gw-actions">
                            {primary === r ? (
                              <span>
                                <Sparkles />
                                Primary
                              </span>
                            ) : (
                              <button
                                disabled={busy}
                                onClick={() => edit(r.id, "promote")}
                              >
                                Make primary
                              </button>
                            )}
                            <button
                              disabled={busy}
                              onClick={() => edit(r.id, "ping")}
                            >
                              <Activity /> Ping
                            </button>
                            <button
                              aria-label={"Remove " + r.label + " " + r.model}
                              title="Remove provider"
                              disabled={busy}
                              onClick={() => dialog("Remove provider", r)}
                            >
                              <Trash2 />
                            </button>
                          </div>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="gw-zero">
            <KeyRound />
            <div>
              <strong>
                {routes.length
                  ? "No matching keys"
                  : "No provider keys registered"}
              </strong>
              <p>
                {routes.length
                  ? "Try a different provider or model."
                  : admin
                    ? "Add an OpenAI or Gemini key to verify your first model."
                    : "A manager can connect a provider in a protected workspace."}
              </p>
            </div>
            {routes.length > 0 && (
              <button onClick={() => search("")}>Clear search</button>
            )}
          </div>
        )}
        <footer>
          <span>
            Manual documents ·{" "}
            {s.documents
              ? "Cloud enabled"
              : s.ollama
                ? "Ollama + rules"
                : "Local rules"}
          </span>
          <span>New mail · {s.mail ? "Cloud enabled" : "Local rules"}</span>
        </footer>
      </section>
      <section className="card">
        <div className="gw-head">
          <div>
            <h2>
              <ShieldCheck />
              Automated Failover Hierarchy
            </h2>
            <p>
              Busy or cooling routes are skipped. The next available backup
              handles the request.
            </p>
          </div>
          {admin && (
            <button
              className="gw-fallback"
              disabled={!canTest || routes.length < 2}
              title="Makes a real request using a backup key. Provider charges may apply."
              onClick={() => {
                const text = prompts["Quick ping"];
                write(text);
                skipFirst(true);
                sandbox.current?.scrollIntoView({ behavior: "smooth" });
                run(text, true);
              }}
            >
              <Activity />
              Test fallback route
            </button>
          )}
        </div>
        {routes.length ? (
          <div className="gw-hierarchy">
            {routes.map((r, i) => {
              const ok = state(r) === "Active";
              return (
                <article
                  key={r.id}
                  className={!ok ? "gw-warn" : i ? "" : "gw-first"}
                >
                  <div className="gw-caption">
                    <span>
                      {i + 1}. {i ? "Fallback " + i : "Primary route"}
                    </span>
                    {ms(r.ms)}
                  </div>
                  <Model r={r} />
                  <small>
                    {r.lastCheck
                      ? "Last check · " + timestamp(r.lastCheck)
                      : "No checks yet"}
                    {r.outcome && r.outcome !== "OK" ? " · " + r.outcome : ""}
                  </small>
                  {admin && i > 0 && (
                    <div className="gw-actions">
                      <button
                        disabled={busy || i === 1}
                        onClick={() => edit(r.id, "up")}
                      >
                        <ArrowUp />
                        Earlier
                      </button>
                      <button
                        disabled={busy || i === routes.length - 1}
                        onClick={() => edit(r.id, "down")}
                      >
                        <ArrowDown />
                        Later
                      </button>
                    </div>
                  )}
                  <div className="gw-bottom">
                    <Badge
                      tone={ok ? "green" : "gold"}
                      text={
                        ok
                          ? i
                            ? "Verified backup"
                            : "Verified primary"
                          : state(r)
                      }
                    />
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="gw-zero">
            <Waypoints />
            <div>
              <strong>Provider routing</strong>
              <p>
                Your first verified model becomes primary. Add another to enable
                failover.
              </p>
            </div>
          </div>
        )}
      </section>
      {admin && (
        <section className="card" ref={sandbox}>
          <div className="gw-head">
            <div>
              <h2>
                <Sparkles />
                Gateway Latency &amp; Routing Sandbox
              </h2>
              <p>
                Inspect the response, token usage and actual route without
                changing orders.
              </p>
            </div>
            <div className="gw-actions">
              {Object.entries(prompts).map(([title, text]) => (
                <button
                  key={title}
                  disabled={testing}
                  onClick={() => {
                    write(text);
                    show(undefined);
                  }}
                >
                  {title}
                </button>
              ))}
            </div>
          </div>
          <div className="gw-test">
            <div>
              <div className="gw-caption">
                Prompt input{" "}
                <code>{first ? name(first.provider) : "No route"}</code>
              </div>
              <textarea
                aria-label="Prompt input"
                rows={6}
                maxLength={10000}
                value={prompt}
                placeholder="Enter a benchmark test prompt…"
                disabled={testing}
                onChange={(e) => {
                  write(e.target.value);
                  show(undefined);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    run(prompt, skip && routes.length > 1);
                  }
                }}
              />
              <label className="inline">
                <input
                  type="checkbox"
                  checked={skip && routes.length > 1}
                  disabled={routes.length < 2 || testing}
                  onChange={(e) => {
                    skipFirst(e.target.checked);
                    show(undefined);
                  }}
                />
                Skip primary for this test
              </label>
              <button
                className="primary"
                disabled={!canTest || !prompt.trim()}
                onClick={() => run(prompt, skip && routes.length > 1)}
              >
                <Send />
                {testing ? "Running…" : "Run live test"}
              </button>
              <small>
                Ctrl / ⌘ + Enter · Live requests may incur provider charges.
              </small>
            </div>
            <div aria-live="polite">
              <div className="gw-caption">
                Provider response{" "}
                {response?.ms != null && <code>{ms(response.ms)}</code>}
              </div>
              {response ? (
                <>
                  <strong>{response.mode}</strong>
                  {response.reply && <pre>{response.reply}</pre>}
                  {success && (
                    <small>
                      {success.reported || success.model} ·{" "}
                      {success.tokens ?? "Unknown"} tokens
                    </small>
                  )}
                  {attempts.map((a, i) => (
                    <div className="gw-step" key={i}>
                      <span>
                        {i + 1}. {a.label} · {a.model}
                      </span>
                      <span>
                        {a.result} · {ms(a.ms)}
                      </span>
                    </div>
                  ))}
                </>
              ) : (
                <div className="gw-wait">
                  <Activity />
                  {testing
                    ? "Waiting for a provider…"
                    : primary
                      ? "Run a prompt to see the provider response."
                      : "Connect a provider to run a live test."}
                </div>
              )}
            </div>
          </div>
        </section>
      )}
      <details className="card gw-log">
        <summary>
          <History />
          Route activity · Last 40 events
        </summary>
        <p>
          Dhaka time. Checks are excluded from activity totals. A + indicates
          incomplete token reporting.
        </p>
        {!activity.length ? (
          <Empty>No events in this period.</Empty>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Time",
                    "Provider / model",
                    "Purpose",
                    "Result",
                    "Latency",
                    "Tokens",
                  ].map((t) => (
                    <th key={t}>{t}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {activity.map((a, i) => (
                  <tr key={i}>
                    <td>{timestamp(a.at)}</td>
                    <td>
                      {a.label}
                      <small>{a.reported || a.model}</small>
                    </td>
                    <td>{a.purpose}</td>
                    <td>{a.result}</td>
                    <td>{ms(a.ms)}</td>
                    <td>{a.tokens ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}

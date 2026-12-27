import { Inbox } from "./inbox";
import {
  useState,
  useEffect,
  useRef,
  type ComponentType,
  type ReactNode,
} from "react";
import {
  ShieldCheck,
  Waypoints,
  ArrowDown,
  ArrowUp,
  KeyRound,
  Plus,
  RefreshCw,
  Play,
  LockKeyhole,
  FlaskConical,
  History,
  Server,
} from "lucide-react";
import {
  api,
  timestamp,
  roles,
  type Order,
  type Identity,
  type Data,
  type Values,
} from "./data";
import { Badge, Empty } from "./shared";

type Props = {
  setPendingMail: (n: number) => void;
  id: Identity;
  d: Data;
  screen: string;
  showModal: (title: string, props: Values) => void;
  go: (s: string) => void;
  detail: (o: Order) => void;
  notify: (s: string) => void;
  Modal: ComponentType<{
    title: string;
    children: ReactNode;
    close: () => void;
  }>;
};
export type Panel = Props & {
  settings: Values;
  admin: boolean;
  work: (cb: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
  dialog: (title: string, v?: Values) => void;
  refresh: () => Promise<void>;
};
const sample =
  "PO: PO-7801\nWe confirm 1,200 pieces at USD 4.65. Delivery on 2027-03-25.";
const modes = {
  rules: "Local rules",
  sandbox: "Test primary",
  backup: "Test fallback",
};
const secretInput = {
  type: "password",
  required: true,
  autoComplete: "new-password",
};
function Hints({ fields, d }: { fields: Values; d: Data }) {
  return (
    <div className="hints">
      {Object.entries(fields).map(([k, item]) => (
        <div key={k}>
          <strong>
            {d.labels[k] || k} · {String(item.value)}
          </strong>
          <small>
            p. {item.page} · {item.quote}
          </small>
        </div>
      ))}
      {!Object.keys(fields).length && (
        <small>No reliable fields found. Review manually.</small>
      )}
    </div>
  );
}
export function Automation(props: Props) {
  const { id, screen, d, Modal, notify } = props;
  const [settings, set] = useState<Values>(),
    [title, open] = useState(""),
    [picked, select] = useState<Values>({}),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const mailbox = screen === "Mailbox",
    admin = id.role === "manager" && !id.demo;
  const refresh = async () => {
    set(await api(mailbox ? "mail" : "gateway"));
  };
  const work = async (cb: () => Promise<unknown>) => {
    wait(true);
    fail("");
    try {
      await cb();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  };
  const dialog = (t: string, v: Values = {}) => {
    select(v);
    fail("");
    open(t);
  };
  useEffect(() => {
    work(refresh);
  }, [d]);
  if (!settings)
    return error ? (
      <p role="alert">
        {error} <button onClick={() => work(refresh)}>Retry</button>
      </p>
    ) : (
      <Empty>Loading automation…</Empty>
    );
  const panel = { ...props, settings, admin, busy, work, dialog, refresh };
  const done = async (message: string) => {
    await refresh();
    dialog("");
    notify(message);
  };
  return (
    <div className="auto stack">
      {error && !title && <p role="alert">{error}</p>}
      {id.demo && (
        <div className="notice">
          <span className="tile green">
            <ShieldCheck />
          </span>
          <div className="grow">
            <strong>Demo workspace</strong>
            <small>
              {id.role === "manager"
                ? "Set passwords before adding live connections."
                : "Switch to Manager from the profile menu to protect the workspace and connect live services."}
            </small>
          </div>
          {id.role === "manager" && (
            <button onClick={() => dialog("Protect workspace")}>
              <LockKeyhole />
              Set passwords
            </button>
          )}
        </div>
      )}
      {mailbox ? <Inbox {...panel} /> : <Gateway {...panel} />}
      {title && (
        <Modal
          title={title}
          close={() => {
            if (!busy) dialog("");
          }}
        >
          <div className="pad stack">
            {error && <p role="alert">{error}</p>}
            {title === "Protect workspace" && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  work(async () => {
                    if (f.get("repeat") !== f.get("manager"))
                      throw Error("Manager passwords do not match");
                    f.delete("repeat");
                    await api("secure", Object.fromEntries(f));
                    location.reload();
                  });
                }}
              >
                <p>
                  Choose three different passwords of at least 12 characters.
                  This turns off demo switching and signs everyone out. Save the
                  passwords securely. Your orders will stay in this workspace.
                </p>
                {Object.entries(roles).map(([k, v]) => (
                  <label key={k}>
                    {v} password
                    <input
                      {...secretInput}
                      minLength={12}
                      maxLength={160}
                      name={k}
                    />
                  </label>
                ))}
                <label>
                  Confirm manager password
                  <input {...secretInput} name="repeat" />
                </label>
                <button className="primary" disabled={busy}>
                  Protect and sign out
                </button>
              </form>
            )}
            {title === "Connect mailbox" && (
              <Connector {...panel} done={done} />
            )}
            {title === "Disconnect mailbox" && (
              <>
                <p>
                  Stop automatic sync and remove the stored connection. Existing
                  messages and linked evidence stay in MerchPilot. Revoke the
                  app's access in your account settings if needed.
                </p>
                <button
                  disabled={busy}
                  onClick={() =>
                    work(async () => {
                      await api("mail/control/disconnect", {});
                      await done("Mailbox disconnected");
                    })
                  }
                >
                  Disconnect
                </button>
              </>
            )}
            {(title === "Add provider" || title === "Change model") && (
              <Provider {...panel} item={picked} done={done} />
            )}
            {title === "Remove provider" && (
              <>
                <p>
                  Remove {picked.label} and its saved key? The next route takes
                  priority.
                </p>
                <button
                  disabled={busy}
                  onClick={() =>
                    work(async () => {
                      await api("gateway/edit", {
                        action: "delete",
                        id: picked.id,
                      });
                      await done("Route removed");
                    })
                  }
                >
                  Remove route
                </button>
              </>
            )}
            {title === "Cloud processing" && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  work(async () => {
                    await api("gateway/policy", {
                      documents: f.has("documents"),
                      mail: f.has("mail"),
                    });
                    await done("Routing preferences saved");
                  });
                }}
              >
                <p>
                  Only enable a source if its data may be processed by every
                  provider in the fallback chain. The first 10,000 characters,
                  including PDF text, may leave this device. Generation charges
                  may apply.
                </p>
                <label className="inline choice">
                  <input
                    type="checkbox"
                    name="documents"
                    defaultChecked={settings.documents}
                  />
                  Manual emails and uploaded documents
                </label>
                <label className="inline choice">
                  <input
                    type="checkbox"
                    name="mail"
                    defaultChecked={settings.mail}
                  />
                  Automatically process newly synced emails
                </label>
                <button disabled={busy} className="primary">
                  Save processing settings
                </button>
              </form>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
type Done = { done: (msg: string) => Promise<void> };
function Connector({ work, busy, settings, done }: Panel & Done) {
  const [provider, choose] = useState(settings.google ? "Google" : "Gmail");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.currentTarget));
        work(async () => {
          if (provider === "Google") {
            location.assign(
              (await api("google/start", { folder: f.folder })).url,
            );
            return;
          }
          await api("mail/connect", { ...f, provider, allow_send: f.allow_send === "on" });
          await done("Connected. First sync starts shortly.");
        });
      }}
    >
      <label>
        Connection
        <select value={provider} onChange={(e) => choose(e.target.value)}>
          <option value="Google">Gmail · Google sign-in</option>
          {Object.entries(settings.hosts).map(([name, host]) => (
            <option key={name} value={name}>
              {name} · {String(host)} (IMAP)
            </option>
          ))}
        </select>
      </label>
      {provider === "Google" && !settings.google && (
        <div className="notice">
          <div>
            <strong>Google web client required</strong>
            <p>
              Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the server.
              Register {location.origin}/api/google/callback or choose Gmail
              IMAP with an app password.
            </p>
          </div>
        </div>
      )}
      {provider !== "Google" && (
        <>
          <label>
            Mailbox email
            <input
              name="email"
              required
              type="email"
              autoComplete="off"
              placeholder="orders@example.com"
            />
          </label>
          <label>
            App password
            <input {...secretInput} name="password" />
          </label>
          <small>
            Use a dedicated app password. Do not enter your usual account
            password.
          </small>
        </>
      )}
      <label>
        Existing {provider === "IMAP" ? "folder" : "Gmail label"}
        <input required name="folder" defaultValue="MerchPilot" />
      </label>
      <p>
        Use a dedicated order folder. The first sync reads up to 20 recent
        messages. The server checks for new mail every {settings.syncMinutes || 5} minutes.
        Team members can read imported messages. Sync never deletes messages or marks them as read.
      </p>
      {provider === "Gmail" && (
        <label>
          <input type="checkbox" name="allow_send" />
          Allow the manager to send approved reports and follow-ups via this Gmail account.
          Leave unchecked for read-only sync.
        </label>
      )}
      <p>
        {provider === "Google"
          ? "Google grants read-only mailbox access. MerchPilot filters by the chosen label."
          : "IMAP uses TLS and read-only mode."}{" "}
        {settings.cloud
          ? "Cloud processing is enabled for email."
          : "Cloud processing is off for email."}
      </p>
      <button
        className="primary"
        disabled={busy || (provider === "Google" && !settings.google)}
      >
        {busy
          ? "Connecting…"
          : provider === "Google"
            ? "Continue to Google"
            : "Verify and connect"}
      </button>
    </form>
  );
}
function Provider({
  work,
  busy,
  settings,
  item,
  done,
}: Panel & Done & { item: Values }) {
  const [provider, choose] = useState(item.provider || "OpenAI"),
    [catalog, list] = useState<string[]>([]),
    [model, select] = useState(item.model || "");
  const key = useRef<HTMLInputElement>(null);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const label = new FormData(e.currentTarget).get("label");
        work(async () => {
          if (item.id)
            await api("gateway/edit", { id: item.id, action: "model", model });
          else
            await api("gateway/add", {
              secret: key.current!.value,
              model,
              provider,
              label,
            });
          await done("Verified and saved");
        });
      }}
    >
      {!item.id && (
        <>
          <div className="grid">
            <label>
              Provider
              <select
                disabled={busy}
                value={provider}
                onChange={(e) => {
                  choose(e.target.value);
                  list([]);
                  select("");
                  key.current!.value = "";
                }}
              >
                {Object.keys(settings.providers).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label>
              Route label
              <input
                name="label"
                maxLength={50}
                placeholder="Primary extraction"
              />
            </label>
          </div>
          <small>{settings.providers[provider]}</small>
          <label>
            API key
            <input
              {...secretInput}
              minLength={8}
              disabled={busy}
              ref={key}
              onChange={() => {
                list([]);
                select("");
              }}
            />
          </label>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              work(async () => {
                const models = await api("gateway/models", {
                  provider,
                  secret: key.current!.value,
                });
                list(models);
                if (!models.length)
                  throw Error("Empty catalog. Type an exact model ID.");
              })
            }
          >
            <RefreshCw />
            Load models
          </button>
        </>
      )}
      <label>
        Model ID
        <input
          list="models"
          placeholder="Select or enter a model ID"
          value={model}
          required
          onChange={(e) => select(e.target.value)}
        />
        <datalist id="models">
          {catalog.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
      </label>
      <small>
        Saving makes a short live JSON generation request. Only verified models
        enter routing. Credentials stay encrypted on the server.{" "}
        {settings.mail || settings.documents
          ? "This model may immediately receive enabled sources."
          : "Cloud processing is off until you enable a source."}
      </small>
      <button className="primary" disabled={busy}>
        {busy ? "Checking…" : "Verify and save"}
      </button>
    </form>
  );
}
function Gateway({
  id,
  settings: s,
  d,
  admin,
  work,
  busy,
  dialog,
  refresh,
  notify,
}: Panel) {
  const [input, write] = useState(id.demo ? sample : ""),
    [result, hint] = useState<Values>(),
    [which, pick] = useState("rules");
  const routes: Values[] = s.items;
  const edit = (id: string, action: string) =>
    work(async () => {
      try {
        await api("gateway/edit", { id, action });
        notify(action === "ping" ? "Generation verified" : "Routing updated");
      } finally {
        await refresh();
      }
    });
  return (
    <>
      <div className="autoheads">
        <div className="card pad">
          <span className="tile green">
            <Waypoints />
          </span>
          <div>
            <small>Primary model</small>
            <strong>{routes[0]?.model || "Local rules"}</strong>
          </div>
        </div>
        <div className="card pad">
          <span className="tile blue">
            <Server />
          </span>
          <div>
            <small>Verified routes</small>
            <strong>{routes.length} / 5</strong>
          </div>
        </div>
        <div className="card pad">
          <span className="tile purple">
            <ShieldCheck />
          </span>
          <div>
            <small>Email processing</small>
            <strong>{s.mail ? "Cloud enabled" : "Local only"}</strong>
          </div>
        </div>
      </div>
      <section className="card">
        <div className="heading">
          <h2>Provider routing</h2>
          <div className="row">
            {admin && (
              <>
                <button
                  disabled={!routes.length}
                  onClick={() => dialog("Cloud processing")}
                >
                  Cloud processing
                </button>
                <button
                  className="primary"
                  onClick={() => dialog("Add provider")}
                >
                  <Plus />
                  Add provider
                </button>
              </>
            )}
            <button title="Refresh routes" onClick={() => work(refresh)}>
              <RefreshCw />
            </button>
          </div>
        </div>
        {!routes.length && (
          <div className="pad emptyroute">
            <KeyRound />
            <div>
              <strong>No external provider connected</strong>
              <p>
                Add an OpenAI or Gemini model as Manager. If a verified route
                fails, the next backup is tried automatically. Local rules stay
                available.
              </p>
            </div>
          </div>
        )}
        {routes.map((r, i) => (
          <div className="issue" key={r.id}>
            <Badge
              text={i ? "Backup " + i : "Primary"}
              tone={i ? "blue" : "green"}
            />
            <span className="grow">
              <strong>
                {r.label} · {r.model}
              </strong>
              <small>
                {r.provider} · Verified {timestamp(r.verified)}{" "}
                {r.cooldown > 0 ? "· Cooling down " + r.cooldown + "s" : ""}
              </small>
            </span>
            {admin && (
              <div className="row">
                {i > 0 && (
                  <>
                    <button
                      disabled={busy}
                      onClick={() => edit(r.id, "promote")}
                    >
                      Make primary
                    </button>
                    {i > 1 && (
                      <button title="Move up" onClick={() => edit(r.id, "up")}>
                        <ArrowUp />
                      </button>
                    )}
                    {i < routes.length - 1 && (
                      <button
                        title="Move down"
                        onClick={() => edit(r.id, "down")}
                      >
                        <ArrowDown />
                      </button>
                    )}
                  </>
                )}
                <button disabled={busy} onClick={() => edit(r.id, "ping")}>
                  Ping
                </button>
                <button onClick={() => dialog("Change model", r)}>Edit</button>
                <button onClick={() => dialog("Remove provider", r)}>
                  Remove
                </button>
              </div>
            )}
          </div>
        ))}
        <footer>
          Manual files ·{" "}
          {s.documents
            ? "Cloud enabled"
            : s.ollama
              ? "Ollama + rules"
              : "Local rules"}
          <span>New mail · {s.mail ? "Cloud enabled" : "Local rules"}</span>
        </footer>
      </section>
      <div className="card">
        <div className="heading">
          <h2>
            <FlaskConical /> Extraction sandbox
          </h2>
          <Badge text="No order changes" tone="green" />
        </div>
        <div className="sandbox">
          <div className="stack">
            <textarea
              aria-label="Sandbox source"
              rows={5}
              value={input}
              maxLength={10000}
              onChange={(e) => {
                write(e.target.value);
                hint(undefined);
              }}
            />
            <div className="row">
              <select
                aria-label="Test route"
                value={which}
                onChange={(e) => pick(e.target.value)}
              >
                {Object.entries(modes).map(([v, t]) => (
                  <option
                    key={v}
                    value={v}
                    disabled={
                      v !== "rules" &&
                      (!admin ||
                        !routes.length ||
                        (v === "backup" && routes.length < 2))
                    }
                  >
                    {t}
                  </option>
                ))}
              </select>
              <button
                className="primary"
                disabled={busy || !input.trim()}
                onClick={() =>
                  work(async () => {
                    hint(
                      await api("gateway/test", { text: input, mode: which }),
                    );
                    await refresh();
                  })
                }
              >
                <Play />
                {busy ? "Working…" : "Run test"}
              </button>
            </div>
            {which !== "rules" && (
              <small>
                This sends the test text to live providers and may incur
                charges.
              </small>
            )}
          </div>
          <div>
            {result ? (
              <>
                <Badge text={result.mode} tone="green" />
                <Hints fields={result.fields} d={d} />
              </>
            ) : (
              <Empty>Test output and supporting quotes appear here.</Empty>
            )}
          </div>
        </div>
      </div>
      <section className="card">
        <div className="heading">
          <h2>
            <History /> Route activity
          </h2>
          <small>Last 40 attempts · Dhaka time</small>
        </div>
        {!s.activity.length ? (
          <Empty>
            Provider calls will appear here without keys or message content.
          </Empty>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Time",
                    "Model",
                    "Purpose",
                    "Result",
                    "Latency",
                    "Tokens",
                  ].map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {s.activity.map((a: Values, i: number) => (
                  <tr key={i}>
                    <td>{timestamp(a.at)}</td>
                    <td>{a.model}</td>
                    <td>{a.purpose}</td>
                    <td>{a.result}</td>
                    <td>{a.ms} ms</td>
                    <td>{a.tokens ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

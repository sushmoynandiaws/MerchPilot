import { Gateway } from "./gateway";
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
  RefreshCw,
  Play,
  LockKeyhole,
  FlaskConical,
} from "lucide-react";
import {
  api,
  roles,
  type Order,
  type Identity,
  type Data,
  type Values,
} from "./data";
import { Badge, Empty } from "./shared";

type Props = {
  reload: () => Promise<Data>;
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
    [days, range] = useState(1),
    [title, open] = useState(""),
    [picked, select] = useState<Values>({}),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const mailbox = screen === "Mailbox",
    admin = id.role === "manager" && !id.demo;
  const sequence = useRef(0);
  const refresh = async () => {
    const ticket = ++sequence.current;
    const response = await api(mailbox ? "mail" : "gateway?days=" + days);
    if (ticket === sequence.current) set(response);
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
  }, [d, days]);
  const configured = !!settings?.items?.length;
  useEffect(() => {
    if (mailbox || title || busy || !configured) return;
    const timer = setInterval(() => {
      if (!document.hidden)
        refresh().catch(() =>
          fail(
            "Could not update usage. Showing the last result. Refresh to retry.",
          ),
        );
    }, 15000);
    return () => clearInterval(timer);
  }, [mailbox, title, busy, configured, days]);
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
              {id.public_demo
                ? "Review fictional email in your temporary demo workspace."
                : id.role === "manager"
                ? "Set passwords before adding live connections."
                : "Switch to Manager from the profile menu to protect the workspace and connect live services."}
            </small>
          </div>
          {id.role === "manager" && !id.public_demo && (
            <button onClick={() => dialog("Protect workspace")}>
              <LockKeyhole />
              Set passwords
            </button>
          )}
        </div>
      )}
      {mailbox ? (
        <Inbox {...panel} />
      ) : (
        <>
          <Gateway {...panel} days={days} range={range} />
          <Extraction {...panel} />
        </>
      )}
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
                      daily_attempts: Number(f.get("daily_attempts")),
                      max_provider_attempts: Number(
                        f.get("max_provider_attempts"),
                      ),
                    });
                    await done("Routing preferences saved");
                  });
                }}
              >
                <p>
                  Only enable a source if its data may be processed by every
                  provider in the fallback chain. The first 10,000 characters,
                  including PDF text, may leave this device. Manual OCR sends
                  the uploaded image or up to 4 scanned pages. Generation charges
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
                <label>
                  Attempt budget per rolling 24 hours
                  <input
                    type="number"
                    name="daily_attempts"
                    min={0}
                    max={50000}
                    defaultValue={settings.daily_attempts ?? 0}
                    required
                  />
                </label>
                <small>
                  0 allows unlimited attempts. Recorded attempts in the last 24
                  hours · {settings.attemptsLast24Hours ?? 0}
                </small>
                <label>
                  Maximum provider attempts per request
                  <input
                    type="number"
                    name="max_provider_attempts"
                    min={1}
                    max={8}
                    defaultValue={settings.max_provider_attempts ?? 4}
                    required
                  />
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
          await api("mail/connect", {
            ...f,
            provider,
            allow_send: f.allow_send === "on",
          });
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
        messages. The server checks for new mail every{" "}
        {settings.syncMinutes || 5} minutes. Team members can read imported
        messages. Sync never deletes messages or marks them as read.
      </p>
      {provider === "Gmail" && (
        <label>
          <input type="checkbox" name="allow_send" />
          Allow the manager to send approved reports and follow-ups via this
          Gmail account. Leave unchecked for read-only sync.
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
  const [provider, choose] = useState<string>(item.provider || "OpenAI"),
    [base, setBase] = useState(""),
    [catalog, list] = useState<string[]>([]),
    [model, select] = useState<string>(item.model || ""),
    [status, setStatus] = useState(""),
    [revision, reload] = useState(0);
  const key = useRef<HTMLInputElement>(null);
  function reset() {
    list([]);
    select("");
    setStatus("");
    reload((n) => n + 1);
  }
  useEffect(() => {
    const secret = key.current?.value.trim() || "";
    if (!item.id && (secret.length < 8 || base.trim())) return;
    let stale = false;
    const timer = setTimeout(
      async () => {
        setStatus("Loading models…");
        try {
          const models = await api(
            item.id ? "gateway/models/" + item.id : "gateway/models",
            item.id ? undefined : { provider, secret },
          );
          if (!stale) {
            list(models);
            setStatus(
              models.length ? "" : "No models returned. Enter an exact ID.",
            );
          }
        } catch (e: any) {
          if (!stale) setStatus(e.message);
        }
      },
      item.id ? 0 : 650,
    );
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [provider, revision, item.id, base]);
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
              base,
            });
          await done("Verified and saved");
        });
      }}
    >
      {!item.id ? (
        <>
          <div className="grid">
            <label>
              Provider
              <select
                disabled={busy}
                value={provider}
                onChange={(e) => {
                  choose(e.target.value);
                  setBase("");
                  key.current!.value = "";
                  reset();
                }}
              >
                {Object.keys(settings.providers).map((k) => (
                  <option key={k} value={k}>
                    {k === "Gemini" ? "Google Gemini" : k}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Route label
              <input name="label" maxLength={50} placeholder="Optional name" />
            </label>
          </div>
          {provider === "OpenAI" && (
            <label>
              Gateway / Base URL (optional)
              <input
                type="url"
                maxLength={512}
                disabled={busy}
                placeholder={settings.providers.OpenAI}
                value={base}
                onChange={(e) => {
                  setBase(e.target.value);
                  key.current!.value = "";
                  reset();
                }}
              />
            </label>
          )}
          <small>
            {base
              ? "Only use a trusted endpoint. Load models and verification send the key to this address."
              : "Provider endpoint · " + settings.providers[provider]}
          </small>
          <label>
            API key
            <input
              {...secretInput}
              minLength={8}
              maxLength={1024}
              disabled={busy}
              ref={key}
              onChange={(e) => {
                const value = e.target.value.trim();
                if (!base && provider !== "Compatible") {
                  if (value.startsWith("AIza")) choose("Gemini");
                  if (value.startsWith("sk-")) choose("OpenAI");
                }
                reset();
              }}
            />
          </label>
        </>
      ) : (
        <strong>
          {item.provider} · {item.label}
        </strong>
      )}
      <div className="row between">
        <small role="status">
          {status ||
            (catalog.length
              ? catalog.length + " models available"
              : "Enter a model ID or load the catalog.")}
        </small>
        <button
          type="button"
          disabled={busy || status === "Loading models…"}
          onClick={() => {
            if (!base) {
              reload((n) => n + 1);
              return;
            }
            work(async () => {
              const models = await api("gateway/models", {
                provider,
                base,
                secret: key.current!.value,
              });
              list(models);
              setStatus(
                models.length ? "" : "No models returned. Enter an exact ID.",
              );
            });
          }}
        >
          <RefreshCw />
          Load models
        </button>
      </div>
      {catalog.length > 0 && (
        <label>
          Available models
          <select
            value={catalog.includes(model) ? model : ""}
            onChange={(e) => select(e.target.value)}
          >
            <option value="">Select a model</option>
            {catalog.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </label>
      )}
      <label>
        Model ID
        <input
          placeholder="Exact model ID"
          maxLength={160}
          value={model}
          required
          onChange={(e) => select(e.target.value)}
        />
      </label>
      <small>
        Saving runs a live JSON generation check and may incur charges. Keys are
        encrypted on the server.{" "}
        {settings.mail || settings.documents
          ? "This model may receive data from enabled sources."
          : "Cloud processing is off until you enable a source."}
      </small>
      <button className="primary" disabled={busy}>
        {busy ? "Checking…" : "Verify and save"}
      </button>
    </form>
  );
}

function Extraction({ id, settings: s, d, admin, work, busy, refresh }: Panel) {
  const [input, write] = useState(id.demo ? sample : ""),
    [result, hint] = useState<Values>(),
    [which, pick] = useState("rules");
  const routes: Values[] = s.items;
  return (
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
                  hint(await api("gateway/test", { text: input, mode: which }));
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
              This sends the test text to live providers and may incur charges.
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
  );
}

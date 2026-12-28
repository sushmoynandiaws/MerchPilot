import { useEffect, useState } from "react";
import {
  Mail,
  Mailbox,
  Archive,
  ArrowRight,
  RefreshCw,
  Unplug,
  Play,
  Pause,
  Paperclip,
  RotateCcw,
  FilePlus2,
  ChevronLeft,
  ChevronRight,
  Plus,
  TriangleAlert,
} from "lucide-react";
import { api, day, timestamp, display, type Values } from "./data";
import { Badge, Empty, MailReview } from "./shared";
import type { Panel } from "./automation";

export function Inbox({
  setPendingMail,
  work,
  busy,
  d,
  id,
  settings,
  admin,
  dialog,
  notify,
  showModal,
  detail,
  go,
  refresh,
  reload,
}: Panel) {
  const direct = Number(location.hash.split("/")[1]) || undefined;
  const [status, select] = useState("Pending"),
    [offset, page] = useState(0),
    [box, list] = useState(settings),
    [selected, choose] = useState<number | undefined>(direct),
    [item, read] = useState<Values>(),
    [error, fail] = useState(""),
    [tick, bump] = useState(0),
    [query, search] = useState(""),
    [term, applySearch] = useState("");
  const info = box.account,
    items: Values[] = box.items,
    mid =
      direct && selected === direct
        ? direct
        : items.some((m) => m.id === selected)
          ? selected
          : items[0]?.id;
  const [callback, code] = location.hash.slice(1).split("/");
  const can = id.role !== "manager";
  const order = d.orders.find((o) => o.id === item?.matched);
  const line = order?.lines[item?.line];
  const linked = d.orders.find((o) => o.id === item?.linked);
  const fetchList = async () => {
    await Promise.all([refresh(), reload()]);
    bump((t) => t + 1);
  };
  useEffect(() => {
    const t = setInterval(() => {
      if (!document.hidden) bump((n) => n + 1);
    }, 30000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    const timer = setTimeout(() => {
      applySearch(query);
      page(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [query]);
  useEffect(() => {
    let active = true;
    api(
      "mail?" +
        new URLSearchParams({ status, offset: String(offset), q: term }),
    )
      .then((data) => {
        if (active) {
          if (offset && !data.items.length) {
            page(0);
            return;
          }
          list(data);
          setPendingMail(data.counts.Pending || 0);
          fail("");
        }
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [status, offset, settings, tick, term]);
  useEffect(() => {
    let active = true;
    if (mid)
      api("mail/" + mid)
        .then((v) => {
          if (active) {
            read(v);
            if (direct === mid) select(v.status);
          }
        })
        .catch((e) => {
          if (active) fail(e.message);
        });
    return () => {
      active = false;
    };
  }, [mid, settings, tick]);
  const run = (path: string) =>
    work(async () => {
      try {
        const r = await api("mail/" + path, {});
        if (path === "demo" || path === "sync") {
          select("Pending");
          page(0);
          notify(r.added + " new messages");
        } else {
          if (!path.includes("/ocr/")) choose(undefined);
          notify("Mailbox updated");
        }
      } finally {
        await fetchList();
      }
    });
  const selectStatus = (v: string) => {
    select(v);
    page(0);
    choose(undefined);
  };
  return (
    <>
      {callback === "Mailbox" && code && !direct && (
        <div className="notice">
          {code === "connected"
            ? "Google connected. The first sync starts shortly."
            : "Could not connect Google. Check the selected label, client and consent."}
          <button onClick={() => go("Mailbox")}>Dismiss</button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <section className="card">
        <div className="heading">
          <div className="row">
            <span className="tile green">
              <Mailbox />
            </span>
            <div>
              <h2>{info.email || "Order mailbox"}</h2>
              <small>
                {info.email
                  ? info.folder +
                    " · " +
                    (info.paused
                      ? "Sync paused"
                      : `${info.allow_send ? "Manager-approved sending" : "Read only"} · every ${box.syncMinutes || 5} minutes`)
                  : id.public_demo
                    ? "Sample emails"
                    : id.demo
                    ? "Connect a dedicated folder or try three sample emails."
                    : "Connect a dedicated mailbox folder."}
              </small>
              {admin && box.lastScheduledCheck && (
                <div>
                  <small>
                    Last scheduler check · {timestamp(box.lastScheduledCheck)}
                  </small>
                </div>
              )}
            </div>
          </div>
          <div className="row">
            {can && id.demo && !id.public_demo && !info.email && (
              <button
                disabled={busy}
                className="primary"
                onClick={() => run("demo")}
              >
                <Mail />
                Load sample mail
              </button>
            )}
            {!info.email && (
              <button
                onClick={() => dialog("Connect mailbox")}
                disabled={!admin}
                title={
                  !admin
                    ? "Requires a protected manager account"
                    : "Connect email"
                }
              >
                <Plus />
                Connect mailbox
              </button>
            )}
            {info.email && admin && (
              <>
                <button
                  className="primary"
                  disabled={busy || info.paused}
                  onClick={() => run("sync")}
                >
                  <RefreshCw />
                  {busy ? "Working…" : "Sync now"}
                </button>
                <button
                  disabled={busy}
                  onClick={() =>
                    run(info.paused ? "control/resume" : "control/pause")
                  }
                >
                  {info.paused ? (
                    <>
                      <Play />
                      Resume
                    </>
                  ) : (
                    <>
                      <Pause />
                      Pause
                    </>
                  )}
                </button>
                <button
                  disabled={busy}
                  aria-label="Disconnect"
                  onClick={() => dialog("Disconnect mailbox")}
                >
                  <Unplug />
                </button>
              </>
            )}
            <button
              title="Refresh list"
              disabled={busy}
              onClick={() => work(fetchList)}
            >
              <RefreshCw />
            </button>
          </div>
        </div>
        {info.email && (
          <footer>
            {info.last
              ? "Last check · " +
                timestamp(info.last) +
                " · " +
                info.added +
                " new · " +
                info.skipped +
                " skipped"
              : "First sync scheduled"}
            <Badge
              text={box.cloud ? "Cloud processing" : "Local processing"}
              tone="green"
            />
          </footer>
        )}
        {info.error && <p role="alert">{info.error}</p>}
      </section>
      <section className="card">
        <div className="heading">
          <input
            type="search"
            aria-label="Search mailbox"
            placeholder="Subject or sender"
            value={query}
            maxLength={120}
            onChange={(e) => {
              choose(undefined);
              search(e.target.value);
            }}
          />
          {term && <small>{box.matches ?? 0} matches</small>}
        </div>
        <div className="tabs">
          {["Pending", "Linked", "Dismissed"].map((s) => (
            <button
              key={s}
              onClick={() => selectStatus(s)}
              className={s === status ? "on" : ""}
            >
              {s} <em>{box.counts[s] || 0}</em>
            </button>
          ))}
        </div>
        {!items.length && !mid ? (
          <div className="blankmail">
            <span className="tile green">
              <Mail />
            </span>
            <h2>
              {status === "Pending"
                ? term
                  ? "No matching pending mail"
                  : "No mail waiting for review"
                : "No " + status.toLowerCase() + " messages"}
            </h2>
            <p>
              {status === "Pending"
                ? "Synced emails appear here with matching orders and suggested fields."
                : "Use the Pending tab to review incoming mail."}
            </p>
          </div>
        ) : (
          <div className="mailgrid">
            <div className="mailitems">
              {items.map((m) => (
                <button
                  key={m.id}
                  className={"letter " + (m.id === mid ? "reading" : "")}
                  onClick={() => choose(m.id)}
                >
                  <div className="between">
                    <span>{m.sender || "Unknown sender"}</span>
                    <small>{day(m.date)}</small>
                  </div>
                  <strong>{m.subject}</strong>
                  <div className="row">
                    <Badge
                      text={m.match}
                      tone={m.line != null ? "green" : "gold"}
                    />
                    <small>
                      {m.count} {m.count === 1 ? "field" : "fields"}
                    </small>
                    {m.files.length > 0 && <Paperclip />}
                  </div>
                </button>
              ))}
              {(box.matches ?? box.counts[status]) > 25 && (
                <footer>
                  <button disabled={!offset} onClick={() => page(offset - 25)}>
                    <ChevronLeft />
                  </button>
                  {offset + 1}–{offset + items.length}
                  <button
                    disabled={
                      offset + items.length >=
                      (box.matches ?? box.counts[status])
                    }
                    onClick={() => page(offset + 25)}
                  >
                    <ChevronRight />
                  </button>
                </footer>
              )}
            </div>
            {item && item.id === mid ? (
              <div className="reader">
                <div className="between">
                  <Badge
                    text={item.demo ? "Sample email" : "Incoming email"}
                    tone="blue"
                  />
                  <small>
                    {day(item.date, true)} · {item.mode}
                  </small>
                </div>
                <h2>{item.subject}</h2>
                <p>
                  {item.sender} · {item.kind || "Check sender"}
                </p>
                <pre>{item.text}</pre>
                {item.files.map((f: string, i: number) => {
                  const a = item.attachments?.[i];
                  return (
                    <div key={i} className="row wrap-row">
                      <span className="chip">
                        <Paperclip />
                        {f}
                      </span>
                      {a && (
                        <small>
                          {a.status}
                          {a.page && " · Part " + a.page}
                        </small>
                      )}
                      {a?.status === "OCR pending" &&
                        can &&
                        item.status === "Pending" &&
                        (box.manualCloud ? (
                          <button
                            disabled={busy}
                            onClick={() => run(item.id + "/ocr/" + a.part)}
                          >
                            Read with cloud OCR
                          </button>
                        ) : (
                          <small>Enable manual cloud processing for OCR.</small>
                        ))}
                    </div>
                  );
                })}
                {item.conversation && item.status !== "Dismissed" && (
                  <Conversation
                    key={
                      item.id +
                      "-" +
                      item.conversation.timeline
                        .map((x: Values) => x.id + x.status)
                        .join("-") +
                      "-" +
                      item.acted
                    }
                    item={item}
                    cloud={box.manualCloud}
                    work={work}
                    go={go}
                    busy={busy}
                    can={can}
                  />
                )}
                {line?.mailReview && item.status === "Pending" && (
                  <MailReview review={line.mailReview} go={go} />
                )}
                {item.warnings.map((w: string, i: number) => (
                  <p className="caution" key={i}>
                    <TriangleAlert /> {w}
                  </p>
                ))}
                <div className="between">
                  <strong>Suggested values</strong>
                  {order && (
                    <button className="link" onClick={() => detail(order)}>
                      {order.code} · {order.buyer}
                      <ArrowRight />
                    </button>
                  )}
                </div>
                {!item.count ? (
                  <Empty>
                    No confident fields. Review the message manually.
                  </Empty>
                ) : (
                  <div className="hints">
                    {Object.entries(item.fields as Record<string, Values>)
                      .filter(([k]) => k !== "before")
                      .map(([k, v]) => {
                        const curObj =
                          line && line.confirmed[k] != null
                            ? line.confirmed
                            : line && line.buyer[k] != null
                              ? line.buyer
                              : line?.docs[0]?.values;
                        const curVal = curObj?.[k];
                        const changed =
                          curVal != null &&
                          (display(curVal, k, curObj) !==
                            display(v.value, k, {
                              before: item.fields.before?.value,
                            }) ||
                            (k === "delivery" &&
                              Boolean(item.fields.before?.value) !==
                                Boolean(curObj?.before)));
                        return (
                          <div key={k}>
                            <div className="between">
                              <strong>{d.labels[k] || k}</strong>
                              <span>
                                {changed && (
                                  <span className="old">
                                    {display(curVal, k, curObj)} →{" "}
                                  </span>
                                )}
                                <b>
                                  {display(v.value, k, {
                                    before: item.fields.before?.value,
                                  })}
                                </b>
                              </span>
                            </div>
                            <small>
                              Part {v.page} · {v.quote}
                            </small>
                          </div>
                        );
                      })}
                  </div>
                )}
                <div className="actions">
                  <button onClick={() => go("AI assistant/" + item.id)}>
                    Analyse message
                  </button>
                  {item.status === "Pending" && can && !id.public_demo && (
                    <button onClick={() => go("Inquiries/" + item.id)}>
                      Create inquiry
                    </button>
                  )}
                </div>
                {item.status === "Pending" && can && (
                  <div className="actions">
                    <button
                      className="primary"
                      disabled={!d.orders.length}
                      onClick={() =>
                        showModal("Add evidence", {
                          mail: item,
                          order,
                          i: item.line,
                        })
                      }
                    >
                      Review & link
                      <ArrowRight />
                    </button>
                    <button
                      onClick={() =>
                        showModal("New purchase order", { mail: item })
                      }
                    >
                      <FilePlus2 />
                      Create PO
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => run(item.id + "/dismiss")}
                    >
                      <Archive />
                      Dismiss
                    </button>
                  </div>
                )}
                {item.status === "Dismissed" && can && (
                  <button
                    disabled={busy}
                    onClick={() => run(item.id + "/restore")}
                  >
                    <RotateCcw />
                    Restore
                  </button>
                )}
                {item.status !== "Pending" && (
                  <p>
                    {item.status} by {item.by} · {timestamp(item.acted)}{" "}
                    {item.inquiry && (
                      <button
                        className="link"
                        onClick={() => go("Inquiries/record/" + item.inquiry)}
                      >
                        Open Inquiry
                      </button>
                    )}
                    {linked && (
                      <button className="link" onClick={() => detail(linked)}>
                        {linked.code}
                        <ArrowRight />
                      </button>
                    )}
                  </p>
                )}
                {item.status === "Pending" && !can && (
                  <p>
                    Switch to a reporting assistant or merchandiser to file
                    evidence.
                  </p>
                )}
              </div>
            ) : (
              <Empty>Opening message…</Empty>
            )}
          </div>
        )}
      </section>
    </>
  );
}
function Conversation({
  item,
  cloud,
  work,
  go,
  busy,
  can,
}: {
  item: Values;
  cloud: boolean;
  work: Panel["work"];
  go: Panel["go"];
  busy: boolean;
  can: boolean;
}) {
  const [review, setReview] = useState<Values>(item.conversation);
  const turns: Values[] = review.timeline;
  const latest = turns.filter((m) => m.sender === item.sender).at(-1);
  const latestTurn = turns.at(-1);
  const prior = turns
    .slice(0, -1)
    .reverse()
    .find(
      (m) =>
        m.sender === latestTurn?.sender &&
        m.matched === latestTurn?.matched &&
        m.values.qty != null,
    );
  return (
    <section className="mail-review stack">
      <div className="between">
        <strong>Conversation · {turns.length}</strong>
        <small>{review.mode}</small>
      </div>
      {turns.length > 1 && latestTurn && (
        <div>
          <strong>
            Latest message #{latestTurn.id} · {latestTurn.sender}
          </strong>
          {prior &&
            latestTurn.values.qty != null &&
            prior.values.qty !== latestTurn.values.qty && (
              <p>
                Quantity mentioned · {display(prior.values.qty, "qty")} (#
                {prior.id}) → {display(latestTurn.values.qty, "qty")} (#
                {latestTurn.id})
              </p>
            )}
          {["Requested", "Conditional", "Confirmed"].map(
            (label) =>
              latestTurn.groups[label]?.length > 0 && (
                <p key={label}>
                  <Badge text={label} /> {latestTurn.groups[label][0]}
                </p>
              ),
          )}
        </div>
      )}
      {review.limited && (
        <small>
          Showing up to 30 active messages. AI sees the most recent 10,000
          characters.
        </small>
      )}
      {turns.map((m) => (
        <details key={m.id}>
          <summary>
            #{m.id} · {day(m.date, true)} · {m.kind || m.sender || "Unknown"}{" "}
            {m.id === item.id ? "· Selected" : ""}
          </summary>
          <p>
            {m.subject} · {m.status}
          </p>
          {Object.entries(m.groups as Record<string, string[]>).map(
            ([label, quotes]) =>
              quotes.length > 0 && (
                <div key={label}>
                  <Badge text={label} />
                  {quotes.map((q, i) => (
                    <p key={i}>{q}</p>
                  ))}
                </div>
              ),
          )}
          {m.id !== item.id && (
            <button onClick={() => go("Mailbox/" + m.id)}>
              Open message #{m.id}
            </button>
          )}
        </details>
      ))}
      <div className="row wrap-row">
        {cloud && (
          <button
            disabled={busy}
            onClick={() =>
              work(async () =>
                setReview(await api("mail/" + item.id + "/analyse-thread", {})),
              )
            }
          >
            Analyse thread with AI
          </button>
        )}
        {can && latest && item.sender && (
          <button
            className="primary"
            disabled={busy}
            onClick={() => go("Follow-ups/reply/" + latest.id)}
          >
            Smart reply{latest.id !== item.id ? " to #" + latest.id : ""}
          </button>
        )}
      </div>
      <small>
        {cloud ? "Cloud analysis shares thread text with your provider. " : ""}
        Replies require manager approval.
      </small>
    </section>
  );
}

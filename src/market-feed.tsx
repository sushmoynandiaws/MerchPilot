import { useEffect, useRef, useState } from "react";
import { Bell, BellRing, RefreshCw, Radio } from "lucide-react";
import { when } from "./lab-learning";

export type Listing = {
  key: string;
  kind: "Yarn" | "Fabric";
  material: string;
  currency: "USD" | "BDT";
  unit: string;
  source: string;
  url: string;
  points: { date: string; value: number }[];
  checked: number;
  status: "current" | "cached" | "dated";
};
type Change = { key: string; at: number; id: number; before: number; value: number; date: string };
type Feed = { prices: Listing[]; changes: Change[]; attempt: number | null; seq: number; expected: number };
const store = "merchpilot.market.";
function get(key: string) {
  try {
    return localStorage.getItem(store + key);
  } catch {
    return null;
  }
}
function remember(key: string, v: number) {
  try {
    localStorage.setItem(store + key, String(v));
  } catch {
    /* Private browsing may limit storage. */
  }
}
function supported() {
  return typeof Notification !== "undefined" && typeof Notification.requestPermission === "function";
}
function desktop() {
  return supported() && Notification.permission === "granted" && get("desktop") === "1";
}
const line = (r: Change, p: Listing) =>
  p.material + " · " + r.before.toFixed(2) + " → " + r.value.toFixed(2) + " " + p.currency + "/" + p.unit;

export function useFeed() {
  const [data, set] = useState<Feed>();
  const [loading, load] = useState(true);
  const [offline, fail] = useState(false);
  const [attempt, retry] = useState(0);
  const [read, seen] = useState<number | null>(() => (get("read") === null ? null : Number(get("read"))));
  const [enabled, toggle] = useState(desktop);
  const [problem, warn] = useState("");
  const last = useRef(0);
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    async function poll() {
      if (busy) return;
      busy = true;
      load(true);
      try {
        const response = await fetch("/api/lab/market/feed", {
          credentials: "omit",
          cache: "no-store",
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        });
        if (!response.ok) throw Error();
        const next: Feed = await response.json();
        if (!next.attempt || !Array.isArray(next.prices) || !Array.isArray(next.changes)) throw Error();
        if (controller.signal.aborted || next.seq < last.current) return;
        fail(false);
        set(next);
        if (get("read") === null) remember("read", next.seq);
        seen((v) => v ?? next.seq);
        const previous = Math.max(last.current, Number(get("delivered") ?? next.seq));
        last.current = next.seq;
        remember("delivered", next.seq);
        if (desktop() && next.seq > previous) {
          const fresh = next.changes.filter((r) => r.id > previous);
          const item = next.prices.find((p) => p.key === fresh[0]?.key);
          if (item) {
            try {
              const note = new Notification(
                "MerchPilot · " + fresh.length + " price change" + (fresh.length === 1 ? "" : "s"),
                { body: line(fresh[0], item), tag: "market-" + next.seq, icon: "/mark.svg" },
              );
              note.onclick = () => {
                window.focus();
                note.close();
              };
            } catch {
              remember("desktop", 0);
              toggle(false);
              warn("Desktop notifications unavailable. Check this inbox for changes.");
            }
          }
        }
      } catch {
        if (!controller.signal.aborted) fail(true);
      } finally {
        busy = false;
        if (!controller.signal.aborted) load(false);
      }
    }
    function visible() {
      if (!document.hidden) void poll();
    }
    function sync(e: StorageEvent) {
      if (e.key === store + "read") seen(Number(e.newValue));
      if (e.key === store + "desktop") toggle(desktop());
    }
    void poll();
    const timer = setInterval(poll, 60000);
    document.addEventListener("visibilitychange", visible);
    window.addEventListener("storage", sync);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
      window.removeEventListener("storage", sync);
    };
  }, [attempt]);
  async function permission() {
    warn("");
    if (enabled) {
      remember("desktop", 0);
      toggle(false);
      return;
    }
    try {
      if (!supported() || (await Notification.requestPermission()) !== "granted") {
        warn("Allow notifications in your browser settings to receive desktop alerts.");
        return;
      }
      remember("desktop", 1);
      if (!desktop()) throw Error();
      toggle(true);
    } catch {
      warn("Desktop alerts are unavailable here. Use this inbox for updates.");
    }
  }
  const changes = (data?.changes ?? []).filter((r) => data?.prices.some((p) => p.key === r.key));
  const unread = changes.filter((r) => r.id > (read ?? 0));
  function mark() {
    if (data) {
      remember("read", data.seq);
      seen(data.seq);
    }
  }
  return {
    data,
    loading,
    offline,
    update: () => retry((n) => n + 1),
    enabled,
    permission,
    problem,
    mark,
    changes,
    unread,
  };
}
type FeedState = ReturnType<typeof useFeed>;

export function FeedBar({ feed, open }: { feed: FeedState; open: (page: string) => void }) {
  const { data, loading, offline, unread } = feed;
  const yarn = data?.prices.filter((p) => p.kind === "Yarn").length ?? 0;
  const fabrics = (data?.prices.length ?? 0) - yarn;
  const old = data?.prices.filter((p) => p.status !== "current").length ?? 0;
  const first = unread[0];
  return (
    <div className="feed-bar">
      <div className="spread">
        <div>
          <b>
            <Radio /> Bangladesh price feed
          </b>
          <small>
            {data?.attempt
              ? "Last check " + when(data.attempt)
              : loading
                ? "Checking sources…"
                : "Sources unavailable"}
          </small>
        </div>
        <div className="feed-links">
          <button onClick={() => open("prices")}>
            {yarn} yarn · {fabrics} fabric
          </button>
          <button onClick={() => open("alerts")}>
            {unread.length ? <BellRing /> : <Bell />} Price alerts{" "}
            {unread.length > 0 && <strong>{unread.length}</strong>}
          </button>
          <button aria-label="Refresh market feed" disabled={loading} onClick={feed.update}>
            <RefreshCw />
          </button>
        </div>
      </div>
      {offline ? (
        <p className="error">
          Feed unavailable. {data ? "Showing the last snapshot." : "Historical prices remain available."} Retrying
          automatically.
        </p>
      ) : (
        data &&
        (old > 0 || data.prices.length < data.expected) && (
          <p>
            {old} older or cached · {data.expected - data.prices.length} unavailable. Check dates before costing.
          </p>
        )
      )}
      <div aria-live="polite">
        {first && (
          <button className="alert-line" onClick={() => open("alerts")}>
            Price change ·{" "}
            {line(
              first,
              data!.prices.find((p) => p.key === first.key)!,
            )}
          </button>
        )}
      </div>
    </div>
  );
}

export function PriceList({
  feed,
  select,
  alerts,
}: {
  feed: FeedState;
  select: (p: Listing) => void;
  alerts: boolean;
}) {
  const { data, changes, unread } = feed;
  if (alerts)
    return (
      <>
        <p>
          All published feed price changes appear here, including changes since your last visit. This browser keeps
          your read status. The newest 100 changes are available.
        </p>
        <div className="spread">
          {supported() && (
            <button onClick={() => void feed.permission()}>
              {feed.enabled ? "Disable desktop alerts" : "Enable desktop alerts"}
            </button>
          )}
          <button disabled={!unread.length} onClick={feed.mark}>
            Mark all read
          </button>
        </div>
        <p>
          Desktop alerts require permission and an open Market Intelligence tab. Your private quotes stay separate.
        </p>
        {feed.problem && (
          <p role="status" className="error">
            {feed.problem}
          </p>
        )}
        {!changes.length && <p className="notice">No changes recorded yet. The first price sets the baseline.</p>}
        {changes.map((r) => {
          const item = data!.prices.find((p) => p.key === r.key)!;
          return (
            <button key={r.id} className="price-item" onClick={() => select(item)}>
              <span>
                {unread.includes(r) && <b>New · </b>}
                {line(r, item)}
                <small>{when(r.at)}</small>
              </span>
              <strong>{((r.value / r.before - 1) * 100).toFixed(2)}%</strong>
            </button>
          );
        })}
      </>
    );
  return (
    <>
      <p>
        Bangladesh mill LC prices from Arista’s weekly publication and individual Fabricology retail listings.
        Sources are checked every 15–30 minutes. Open tabs check for updates every minute.
      </p>
      {!data?.prices.length && <p role="status">No verified prices available yet.</p>}
      {data?.prices.map((item) => {
        const price = item.points.at(-1)!;
        return (
          <button key={item.key} className="price-item" onClick={() => select(item)}>
            <span>
              {item.material}
              <small>
                {item.kind === "Yarn" ? "Published" : "Observed"} {price.date}
                {item.status !== "current" && " · " + item.status}
              </small>
            </span>
            <strong>
              {price.value.toFixed(2)} {item.currency}/{item.unit}
            </strong>
          </button>
        );
      })}
    </>
  );
}

import { useEffect, useRef, useState } from "react";
import { apiURL, type Values } from "./data";

export const offlineKinds = new Set([
  "Scan output", "Release to stations", "Complete station", "Cancel station release",
  "Bundle QC", "Split bundle", "Merge bundles",
]);

type Basis = { event: number } | { request: string };
type Entry = {
  key: string;
  data: Values;
  sync: { request: string; login: string; basis: Record<string, Basis> };
  error?: string;
};
type Saved = { entry: Entry; result: Values };

export function loadQueue(prefix: string): Entry[] {
  return Object.keys(localStorage).filter(key => key.startsWith(prefix)).sort().map(key =>
    JSON.parse(localStorage.getItem(key)!) as Entry);
}

function dhakaMinute() {
  const fields = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Dhaka", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(new Date());
  const date = Object.fromEntries(fields.map(field => [field.type, field.value]));
  return date.year + "-" + date.month + "-" + date.day + "T" + date.hour + ":" + date.minute;
}

export function useFloorSync(login: string, saved: (results: Saved[]) => Promise<void>) {
  const prefix = "mp-floor/" + encodeURIComponent(apiURL("factory-floor")) + "/" + encodeURIComponent(login) + "/";
  const [queue, setQueue] = useState<Entry[]>([]);
  const [offline, setOffline] = useState(!navigator.onLine);
  const [message, setMessage] = useState("");
  const sending = useRef(false);
  const callback = useRef(saved);
  callback.current = saved;

  const refresh = () => setQueue(loadQueue(prefix));
  async function flush() {
    if (!login || sending.current || !navigator.onLine) return;
    sending.current = true;
    const sent: Saved[] = [];
    const replay = async () => {
      for (const entry of loadQueue(prefix)) {
        if (entry.error) break;
        let response: Response;
        let result: Values | null;
        try {
          response = await fetch(apiURL("factory-floor"), {
            method: "POST", credentials: "same-origin", cache: "no-store",
            signal: AbortSignal.timeout(10000),
            headers: { "x-merchpilot": "1", "Content-Type": "application/json" },
            body: JSON.stringify({ data: entry.data, sync: entry.sync }),
          });
          result = await response.json().catch(() => null);
        } catch {
          setOffline(true);
          setMessage("Reconnecting. Pending operations are saved on this device.");
          break;
        }
        if (response.status >= 500 || response.status === 429 || (response.ok && !result)) {
          setOffline(true);
          setMessage("Waiting for the server. Pending operations are saved on this device.");
          break;
        }
        setOffline(!navigator.onLine);
        if (response.status === 401) {
          setMessage("Sign in with the same account to sync pending operations.");
          break;
        }
        if (!response.ok) {
          entry.error = typeof result?.detail === "string" ? result.detail : "Review this operation in Factory floor.";
          localStorage.setItem(entry.key, JSON.stringify(entry));
          setMessage("Sync paused. Review the blocked operation before continuing.");
          break;
        }
        localStorage.removeItem(entry.key);
        sent.push({ entry, result: result! });
        setMessage("");
      }
    };
    try {
      if (navigator.locks) await navigator.locks.request(prefix, { ifAvailable: true }, async lock => {
        if (lock) await replay();
      });
      else await replay();
      if (sent.length) await callback.current(sent);
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      if (!navigator.onLine) setOffline(true);
      sending.current = false;
      refresh();
    }
  }

  useEffect(() => {
    if (!login) return;
    const update = () => { refresh(); void flush(); };
    const disconnect = () => setOffline(true);
    const reconnect = () => { setOffline(false); update(); };
    const changed = (event: StorageEvent) => {
      if (!event.key || event.key.startsWith(prefix)) update();
    };
    update();
    const timer = window.setInterval(update, 6000);
    window.addEventListener("offline", disconnect);
    window.addEventListener("online", reconnect);
    window.addEventListener("storage", changed);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("offline", disconnect);
      window.removeEventListener("online", reconnect);
      window.removeEventListener("storage", changed);
    };
  }, [prefix]);

  async function enqueue(body: Values, bundles: Values[], shifts: Values[]) {
    const pending = loadQueue(prefix);
    if (pending.length >= 200) throw Error("Sync pending operations before adding more.");
    const request = crypto.randomUUID();
    const basis: Record<string, Basis> = {};
    if (pending.some(entry => JSON.stringify(entry.data) === JSON.stringify(body))) return;
    for (const code of new Set([body.barcode, body.other].filter(Boolean))) {
      const previous = [...pending].reverse().find(entry => Object.hasOwn(entry.sync.basis, code));
      const bundle = bundles.find(row => row.barcode === code);
      if (!bundle) throw Error("Scan a barcode from the loaded factory line.");
      if (previous && (previous.error || ["Split bundle", "Merge bundles"].includes(previous.data.kind))) {
        throw Error("Sync or review the pending operation for this barcode first.");
      }
      basis[code] = previous ? { request: previous.sync.request } : { event: bundle.events.at(-1)?.id ?? 0 };
    }
    const last = Number(pending.at(-1)?.key.slice(prefix.length, prefix.length + 13)) || 0;
    const entry = {
      key: prefix + Math.max(Date.now(), last + 1) + "/" + request,
      data: { ...body },
      sync: { request, login, basis },
    };
    if (!entry.data.completed_at && (body.kind === "Complete station" || (body.kind === "Scan output" && body.shift))) {
      const when = dhakaMinute();
      const shift = shifts.find(row => row.id === body.shift);
      if (shift && shift.start <= when && when < shift.end) entry.data.completed_at = when;
    }
    localStorage.setItem(entry.key, JSON.stringify(entry));
    refresh();
    await flush();
  }

  function discard(entry: Entry) {
    if (!entry.error || !confirm("Discard this rejected operation and any operations that depend on it?")) return;
    const removed = new Set([entry.sync.request]);
    for (const item of loadQueue(prefix)) {
      if (item.key !== entry.key && !Object.values(item.sync.basis).some(base =>
        "request" in base && removed.has(base.request))) continue;
      localStorage.removeItem(item.key);
      removed.add(item.sync.request);
    }
    setMessage("");
    refresh();
    void flush();
  }
  return { queue, offline, message, flush, enqueue, discard };
}

export function pendingBundle(bundle: Values, queue: Entry[], shifts: Values[]) {
  const view = { ...bundle };
  const sequence = ["Cutting", "Sewing", "Bundle QC", "Finishing", "Packing"];
  for (const entry of queue) {
    const basis = entry.sync.basis[bundle.barcode];
    if (entry.error || !basis) continue;
    if ("event" in basis && basis.event !== (bundle.events.at(-1)?.id ?? 0)) break;
    const { data } = entry;
    view.projectedPending = true;
    if (["Split bundle", "Merge bundles"].includes(data.kind)) {
      view.pendingReplacement = true;
    } else if (data.kind === "Bundle QC") {
      view.qc_hold = data.result === "Hold";
      if (data.result === "Pass" && !view.partial_hold && view.next === "Bundle QC") view.next = "Finishing";
      if (data.result === "Pass") view.partial_hold = false;
    } else if (data.kind === "Release to stations") {
      const shift = shifts.find(row => row.id === data.shift);
      if (shift?.bulletin) view.route = { origin: shift.id, bulletin: shift.bulletin, next_index: 0 };
    } else if (data.kind === "Complete station" && view.route) {
      view.route = { ...view.route, next_index: view.route.next_index + 1 };
    } else if (data.kind === "Cancel station release") {
      view.route = null;
    } else if (data.kind === "Scan output") {
      view.route = null;
      view.next = sequence[sequence.indexOf(data.stage) + 1] || "";
    }
  }
  return view;
}

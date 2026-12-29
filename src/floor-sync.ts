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
  sync: { request: string; login: string; basis: Record<string, Basis>; temporary_labels?: boolean; occurred_at?: string };
  error?: string;
  conflict?: number;
  acknowledged?: Values;
};
type Saved = { entry: Entry; result: Values };

export function loadQueue(prefix: string): Entry[] {
  return Object.keys(localStorage).filter(key => key.startsWith(prefix)).sort().map(key =>
    JSON.parse(localStorage.getItem(key)!) as Entry);
}

const changesLabels = (kind: string) => kind === "Split bundle" || kind === "Merge bundles";

function temporaryCodes(request: string, kind: string) {
  const serial = BigInt("0x" + request.replaceAll("-", "").slice(0, 18)).toString().padStart(22, "0");
  const first = "9" + serial + "1";
  return kind === "Split bundle" ? [first, "9" + serial + "2"] : [first];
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
  function removeChain(entry: Entry) {
    const removed = new Set([entry.sync.request]);
    for (const item of loadQueue(prefix)) {
      if (item.key !== entry.key && !Object.values(item.sync.basis).some(base =>
        "request" in base && removed.has(base.request))) continue;
      localStorage.removeItem(item.key);
      removed.add(item.sync.request);
    }
  }

  async function flush() {
    if (!login || sending.current || !navigator.onLine) return;
    sending.current = true;
    const sent: Saved[] = [];
    const replay = async () => {
      const blocked = new Set<string>();
      setMessage("");
      for (const entry of loadQueue(prefix)) {
        if (!localStorage.getItem(entry.key)) continue;
        if (Object.values(entry.sync.basis).some(base => "request" in base && blocked.has(base.request))) {
          blocked.add(entry.sync.request);
          continue;
        }
        if (entry.error && !entry.conflict && !entry.error.includes("changed since it was scanned")) {
          setMessage("Sync paused. Review the blocked operation before continuing.");
          break;
        }
        if (entry.acknowledged) {
          sent.push({ entry, result: entry.acknowledged });
          continue;
        }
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
          entry.conflict = result?.conflict_id;
          localStorage.setItem(entry.key, JSON.stringify(entry));
          setMessage(entry.conflict
            ? "Waiting for a supervisor to resolve the conflict."
            : "Sync paused. Review the blocked operation before continuing.");
          if (entry.conflict) {
            blocked.add(entry.sync.request);
            continue;
          }
          break;
        }
        if (result!.sync_discarded) {
          removeChain(entry);
          sent.push({ entry, result: result! });
          setMessage("Supervisor kept the recorded state. Dependent scans and temporary labels were discarded.");
          continue;
        }
        delete entry.error;
        delete entry.conflict;
        entry.acknowledged = result!;
        localStorage.setItem(entry.key, JSON.stringify(entry));
        sent.push({ entry, result: result! });
      }
    };
    try {
      if (navigator.locks) await navigator.locks.request(prefix, { ifAvailable: true }, async lock => {
        if (lock) await replay();
      });
      else await replay();
      if (sent.length) {
        await callback.current(sent);
        for (const { entry } of sent) localStorage.removeItem(entry.key);
      }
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

  async function enqueue(body: Values, bundles: Values[], shifts: Values[], select: (code: string) => void) {
    const pending = loadQueue(prefix);
    if (pending.length >= 200) throw Error("Sync pending operations before adding more.");
    const request = crypto.randomUUID();
    const basis: Record<string, Basis> = {};
    if (pending.some(entry => JSON.stringify(entry.data) === JSON.stringify(body))) return;
    for (const code of new Set([body.barcode, body.other].filter(Boolean))) {
      const bundle = bundles.find(row => row.barcode === code);
      const previous = [...pending].reverse().find(entry =>
        Object.hasOwn(entry.sync.basis, code) ||
        (bundle?.temporary_barcode && Object.hasOwn(entry.sync.basis, bundle.temporary_barcode)));
      if (!bundle) throw Error("Scan a barcode from the loaded factory line.");
      if (previous && (previous.error || changesLabels(previous.data.kind))) {
        throw Error("Sync or review the pending operation for this barcode first.");
      }
      const dependency = previous?.sync.request || bundle.producer;
      basis[code] = dependency ? { request: dependency } : { event: bundle.events.at(-1)?.id ?? 0 };
    }
    const last = Number(pending.at(-1)?.key.slice(prefix.length, prefix.length + 13)) || 0;
    const entry = {
      key: prefix + Math.max(Date.now(), last + 1) + "/" + request,
      data: { ...body },
      sync: {
        request, login, basis, temporary_labels: changesLabels(body.kind),
        occurred_at: body.kind === "Complete station" || body.kind === "Scan output" ? undefined : dhakaMinute(),
      },
    };
    if (!entry.data.completed_at && (body.kind === "Complete station" || (body.kind === "Scan output" && body.shift))) {
      const when = dhakaMinute();
      const shift = shifts.find(row => row.id === body.shift);
      if (shift && shift.start <= when && when < shift.end) entry.data.completed_at = when;
    }
    localStorage.setItem(entry.key, JSON.stringify(entry));
    refresh();
    if (entry.sync.temporary_labels) select(temporaryCodes(request, body.kind)[0]);
    await flush();
  }

  function discard(entry: Entry) {
    if (!entry.error || entry.conflict || !confirm("Discard this rejected operation and any operations that depend on it?")) return;
    removeChain(entry);
    setMessage("");
    refresh();
    void flush();
  }
  return { queue, offline, message, flush, enqueue, discard };
}

export function projectBundles(bundles: Values[], queue: Entry[], shifts: Values[]) {
  const views = bundles.map(bundle => ({ ...bundle }));
  const lookup = new Map<string, Values>();
  for (const bundle of views) {
    lookup.set(bundle.barcode, bundle);
    if (bundle.temporary_barcode) lookup.set(bundle.temporary_barcode, bundle);
  }
  const sequence = ["Cutting", "Sewing", "Bundle QC", "Finishing", "Packing"];
  const blocked = new Set<string>();
  for (const entry of queue) {
    if (entry.error || Object.values(entry.sync.basis).some(base =>
      "request" in base && blocked.has(base.request))) {
      blocked.add(entry.sync.request);
      continue;
    }
    const { data } = entry;
    const sources = Object.entries(entry.sync.basis).map(([code, basis]) => {
      const bundle = lookup.get(code);
      if (!bundle || bundle.pendingReplacement || bundle.superseded_by?.length) return undefined;
      if ("event" in basis && basis.event !== (bundle.events.at(-1)?.id ?? 0)) return undefined;
      return bundle;
    });
    if (sources.some(source => !source)) {
      blocked.add(entry.sync.request);
      continue;
    }
    const view = lookup.get(data.barcode)!;
    if (entry.acknowledged && view.events.some((event: Values) => event.id === entry.acknowledged?.id)) continue;
    if (changesLabels(data.kind)) {
      const codes = entry.sync.temporary_labels ? temporaryCodes(entry.sync.request, data.kind) : [];
      if (codes.some(code => lookup.has(code))) continue;
      for (const source of sources) {
        source!.pendingReplacement = true;
        source!.pendingSuccessors = codes;
      }
      const count = data.kind === "Split bundle" ? data.moving_pieces :
        view.quantity + lookup.get(data.other)!.quantity;
      codes.forEach((code, index) => {
        const held = index === 1 && !!data.hold_remainder;
        const child = {
          ...view, id: code, barcode: code, temporary_barcode: code, producer: entry.sync.request,
          quantity: index === 0 ? count : view.quantity - count,
          events: [], parents: [], superseded_by: [], pendingReplacement: false, pendingSuccessors: [],
          projectedPending: true, qc_hold: held, partial_hold: held, rework: null,
        };
        lookup.set(code, child);
        views.push(child);
      });
      continue;
    }
    view.projectedPending = true;
    if (data.kind === "Bundle QC") {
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
  return views;
}

import { useEffect, useState, type FormEvent } from "react";
import { api, type Order, type Values } from "./data";
import type { Panel } from "./work";

export function TATemplates({ p, order, line }: { p: Panel; order?: Order; line?: number }) {
  const [data, setData] = useState<Values>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, choose] = useState(0);
  const load = async () => setData(await api("ta-templates"));
  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, []);
  const selected = data?.templates.find((t: Values) => t.id === chosen);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (order && line != null) {
        await api("ta-templates/apply", {
          oid: order.id, line, version: order.version, template: chosen,
          template_version: selected?.version || 0,
          all_allocations: values.has("all_allocations"),
        });
        await p.reload();
        p.notify("T&A plan updated");
        p.dialog();
      } else {
        const result = await api("ta-templates", {
          id: selected?.id || 0, version: selected?.version || 0,
          buyer: selected?.buyer || values.get("buyer"), name: values.get("name"),
          offsets: Object.fromEntries(Object.keys(data!.defaults).map((stage) => [stage, Number(values.get(stage))])),
        });
        await load();
        choose(result.id);
        p.notify("Buyer template saved");
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const options = (data?.templates || []).filter((t: Values) => !order || t.buyer === order.buyer);
  return (
    <div className="stack pad">
      {error && <p role="alert">{error}</p>}
      {!data ? !error && <p>Loading templates...</p> : (
        <form className="stack" onSubmit={submit} key={selected ? selected.id + "/" + selected.version : "0"}>
          <label>Template
            <select aria-label="T&A template" value={chosen} onChange={(e) => choose(Number(e.target.value))}>
              <option value={0}>{order ? "Workspace default" : "New buyer template"}</option>
              {options.map((t: Values) => <option key={t.id} value={t.id}>{order ? t.name : t.buyer + " / " + t.name}</option>)}
            </select>
          </label>
          {order && line != null ? (
            <>
              <p>{order.ref} / {order.buyer} / Line {line + 1}. Applying recalculates milestone dates from the delivery target.</p>
              {order.lines[line].allocation && <label className="inline">
                <input type="checkbox" name="all_allocations" defaultChecked /> Apply to all factory allocations for this PO line
              </label>}
            </>
          ) : (
            <>
              <label>Buyer
                {selected ? <input value={selected.buyer} readOnly /> : (
                  <select name="buyer" aria-label="Template buyer" required defaultValue="">
                    <option value="">Select buyer</option>
                    {p.d.partners.filter((item) => item.kind === "Buyer" && item.status === "Active")
                      .map((item) => <option key={item.id}>{item.name}</option>)}
                  </select>
                )}
              </label>
              <label>Template name<input name="name" required maxLength={90} defaultValue={selected?.name} /></label>
            </>
          )}
          <fieldset>
            <legend>Calendar days before delivery</legend>
            <div className="grid">
              {Object.keys(data.defaults).map((stage) => (
                <label key={stage}>{stage}<input name={stage} type="number" required min="0" max="365"
                  readOnly={!!order || stage === "Shipment"}
                  defaultValue={(selected?.offsets || data.defaults)[stage]} /></label>
              ))}
            </div>
          </fieldset>
          <button className="primary" disabled={busy}>{order ? "Apply template" : "Save buyer template"}</button>
        </form>
      )}
    </div>
  );
}

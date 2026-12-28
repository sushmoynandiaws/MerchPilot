import { useState, type FormEvent } from "react";
import { Plus, Sparkles, X, Check, FileUp } from "lucide-react";
import {
  api,
  display,
  factoryName,
  type Data,
  type Line,
  type Order,
  type Values,
  type Identity,
} from "./data";
type Props = {
  modal: string;
  selected: Values;
  d: Data;
  id: Identity;
  busy: boolean;
  l?: Line;
  attempt: (f: () => Promise<any>) => void;
  save: (p: string, b: Values) => Promise<void>;
  change: (a: Values, o?: Order, i?: number) => Promise<void>;
};
const keys = [
  "ref",
  "color",
  "qty",
  "gsm",
  "price",
  "pack",
  "currency",
  "delivery",
  "sizes",
  "condition",
];
function sizes(text: string) {
  let obj: Values = {};
  for (let p of text.split(",")) {
    const m = p.trim().match(/^([^:,]+?)\s*:\s*(\d+)$/);
    if (!m || Object.hasOwn(obj, m[1]) || m[1] === "__proto__")
      throw Error("Use unique size labels, e.g. S:100, M:200");
    obj[m[1]] = Number(m[2]);
  }
  return obj;
}
function values(f: FormData, prefix: string) {
  let v: Values = {};
  for (let k of keys) {
    const val = String(f.get(prefix + k) || "").trim();
    if (val)
      v[k] =
        k === "sizes"
          ? sizes(val)
          : ["qty", "gsm"].includes(k)
            ? Number(val)
            : k === "currency"
              ? val.toUpperCase()
              : val;
  }
  if (f.has(prefix + "before")) v.before = true;
  return v;
}
function Fields({
  d,
  prefix = "",
  po = false,
  kind = "",
  hints = {},
  currentRef = "",
}: {
  d: Data;
  prefix?: string;
  po?: boolean;
  kind?: string;
  hints?: Values;
  currentRef?: string;
}) {
  const [manualRef, setEditRef] = useState<boolean>();
  const editRef =
    manualRef ?? Boolean(hints.ref?.value && hints.ref.value !== currentRef);
  const [refVal, setRefVal] = useState(String(hints.ref?.value || ""));
  const refMismatch =
    !po &&
    editRef &&
    Boolean(currentRef) &&
    Boolean(refVal.trim()) &&
    refVal.trim() !== currentRef;
  return (
    <div className="grid">
      {po && (
        <label>
          Style
          <input required name={prefix + "style"} placeholder="Classic Polo" />
        </label>
      )}
      {keys
        .filter(
          (k) => !(k === "ref" || (k === "condition" && kind !== "Supplier")),
        )
        .map((k) => (
          <label
            key={k}
            className={k === "sizes" || k === "condition" ? "wide" : ""}
          >
            {k === "condition"
              ? "Condition (keeps this reply unconfirmed)"
              : k === "pack"
                ? "Packaging / pc (0 if included)"
                : d.labels[k]}
            {po &&
              ["color", "qty", "price", "currency", "delivery"].includes(k) &&
              " *"}
            <input
              name={prefix + k}
              required={
                po &&
                ["color", "qty", "price", "currency", "delivery"].includes(k)
              }
              type={
                k === "delivery"
                  ? "date"
                  : ["qty", "gsm", "price", "pack"].includes(k)
                    ? "number"
                    : "text"
              }
              min={k === "qty" || k === "gsm" ? 1 : 0}
              step={["price", "pack"].includes(k) ? "0.01" : 1}
              defaultValue={
                k === "sizes" &&
                hints[k]?.value &&
                typeof hints[k].value === "object"
                  ? Object.entries(hints[k].value)
                      .map(([s, q]) => `${s}:${q}`)
                      .join(", ")
                  : (hints[k]?.value ?? (k === "currency" && po ? "USD" : ""))
              }
              placeholder={
                (
                  {
                    sizes: "S:150, M:250, L:300, XL:200",
                    color: "Navy",
                    currency: "USD",
                    condition: "Subject to yarn availability",
                  } as Values
                )[k]
              }
            />
            {hints[k] && (
              <small>
                p. {hints[k].page} · {hints[k].quote}
              </small>
            )}
          </label>
        ))}
      {!po && (
        <div className="wide stack">
          <label className="inline">
            <input
              type="checkbox"
              checked={editRef}
              onChange={(e) => {
                setEditRef(e.target.checked);
                if (!e.target.checked) setRefVal("");
              }}
            />
            Change PO reference? (leave unchecked unless the PO number changed)
          </label>
          {editRef && (
            <label>
              {d.labels.ref}
              <input
                name={prefix + "ref"}
                value={refVal}
                onChange={(e) => setRefVal(e.target.value)}
                placeholder={currentRef || "PO-7801"}
              />
              {hints.ref && (
                <small>
                  p. {hints.ref.page} · {hints.ref.quote}
                </small>
              )}
              {refMismatch && (
                <small className="danger">
                  Does not match original PO ({currentRef}) — saving a different
                  PO reference blocks all field approvals until fixed.
                </small>
              )}
            </label>
          )}
        </div>
      )}
      {kind !== "Supplier" && (
        <label className="inline wide">
          <input
            type="checkbox"
            name={prefix + "before"}
            defaultChecked={hints.before?.value}
          />
          Delivery strictly before this date
        </label>
      )}
    </div>
  );
}
export function Forms({
  modal,
  selected: s,
  d,
  id,
  attempt,
  busy,
  l,
  change,
  save,
}: Props) {
  const [oid, set] = useState(s.order?.id || (s.mail ? "" : d.orders[0]?.id)),
    [line, lineSet] = useState<number>(s.mail ? (s.i ?? -1) : s.i || 0),
    [kind, type] = useState(
      s.kind || s.mail?.kind || (s.mail ? "" : "Supplier"),
    ),
    [evidence, text] = useState<string>(s.mail?.text || ""),
    [result, hint] = useState<Values | undefined>(s.mail),
    [rev, refresh] = useState(0),
    [ids, lines] = useState([0]);
  const order = d.orders.find((o) => o.id === oid);
  const po = modal === "New purchase order",
    add = modal === "Add evidence",
    partner = modal === "Add partner",
    assign = ["task", "follow"].includes(s.action);
  function parse(file?: File) {
    attempt(async () => {
      let f = new FormData();
      if (file) f.set("file", file);
      else f.set("text", evidence);
      let r = await api("extract", f);
      text(r.text);
      hint(r);
      refresh(rev + 1);
    });
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    let f = new FormData(e.currentTarget),
      obj = Object.fromEntries(f);
    attempt(async () => {
      if (partner) return save("partners", obj);
      if (po)
        return save("orders", {
          ref: obj.ref,
          mail_id: s.mail?.id,
          buyer: obj.buyer,
          factory: obj.factory,
          owner: obj.owner,
          date: obj.date,
          text: evidence,
          lines: ids.map((n) => ({
            ...values(f, n + "-"),
            style: obj[n + "-style"],
          })),
        });
      if (add) {
        if (!order) throw Error("Create an order first");
        return change(
          {
            action: "document",
            mail_id: s.mail?.id,
            kind,
            date: obj.date,
            text: evidence,
            values: kind === "Note" ? {} : values(f, ""),
          },
          order,
          line,
        );
      }
      let a: Values = {
        action: s.action,
        reason: obj.reason,
        stage: s.stage,
        doc: s.doc,
        key: s.key,
      };
      if (assign)
        Object.assign(a, {
          owner: obj.owner,
          due: obj.due,
          depends: Number(obj.depends || 0),
        });
      if (s.action === "approve") a.fields = f.getAll("fields");
      if (s.action === "sample") a.date = obj.date;
      if (s.action === "production") a.count = Number(obj.count);
      return change(a);
    });
  }
  const dates = (
    <label>
      Source date
      <input
        type="date"
        name="date"
        required
        defaultValue={
          s.mail ? (s.mail.date <= d.today ? s.mail.date : "") : d.today
        }
        max={d.today}
      />
    </label>
  );
  const owners = (
    <label>
      Owner
      <input
        list="staff"
        name="owner"
        required
        defaultValue={s.issue?.owner || id.users[d.role]}
      />
      <datalist id="staff">
        {Object.values(id.users).map((u) => (
          <option key={u}>{u}</option>
        ))}
      </datalist>
    </label>
  );
  const importer = s.mail ? (
    <div className="importer">
      <strong>
        Mailbox #{s.mail.id} · {s.mail.sender}
      </strong>
      <pre>{evidence}</pre>
      <small>
        Check the extracted text, source type, values and original date before
        saving.
      </small>
    </div>
  ) : (
    <div className="importer">
      <label>
        {po ? "PO source text (optional)" : "Evidence text"}
        <textarea
          value={evidence}
          required={!po}
          placeholder="Paste a source email or load a text PDF"
          rows={4}
          onChange={(e) => text(e.target.value)}
          maxLength={60000}
        />
      </label>
      <div className="between">
        <label className="file">
          <FileUp />
          Load PDF / Image
          <input
            aria-label="Load PDF or Image"
            type="file"
            accept="application/pdf,image/png,image/jpeg,image/webp"
            onChange={(e) => {
              if (e.target.files?.length) parse(e.target.files[0]);
              e.target.value = "";
            }}
          />
        </label>
        <button
          type="button"
          disabled={!evidence || busy}
          onClick={() => parse()}
        >
          <Sparkles />
          Suggest fields
        </button>
      </div>
      {id.full && (
        <small>
          When manual cloud processing is on, suggestions may send the first
          10,000 characters or up to 4 scanned pages to a configured provider.
        </small>
      )}
      {result?.warnings?.map((warning: string) => (
        <p key={warning} className="danger">
          {warning}
        </p>
      ))}
      {result && (
        <p>
          {result.mode} · {Object.keys(result.fields).length} suggestions.
          Verify every field against the source before saving.
        </p>
      )}
    </div>
  );
  return (
    <form onSubmit={submit}>
      {partner && (
        <>
          <label>
            Partner type
            <select name="kind">
              <option>Buyer</option>
              <option>Factory</option>
            </select>
          </label>
          <label>
            Name
            <input name="name" required />
          </label>
          <label>
            Contact
            <input name="contact" placeholder="Contact name or email" />
          </label>
        </>
      )}
      {po && (
        <>
          {importer}
          <div className="grid">
            <label>
              PO reference
              <input
                key={rev}
                name="ref"
                defaultValue={result?.fields.ref?.value}
                required
              />
            </label>
            {dates}
            {["Buyer", "Factory"].map((k) => (
              <label key={k}>
                {k}
                <select name={k.toLowerCase()} required>
                  <option value="">Select {k.toLowerCase()}</option>
                  {d.partners
                    .filter((a) => a.kind === k && a.status === "Active")
                    .map((a) => (
                      <option key={a.name}>{a.name}</option>
                    ))}
                </select>
              </label>
            ))}
            {owners}
          </div>
          {ids.map((n, index) => (
            <fieldset key={n}>
              <legend>Line {index + 1}</legend>
              {index > 0 && (
                <button
                  type="button"
                  onClick={() => lines(ids.filter((x) => x !== n))}
                >
                  <X />
                  Remove
                </button>
              )}
              <Fields
                key={index === 0 ? rev : 0}
                d={d}
                prefix={n + "-"}
                po
                hints={index === 0 ? result?.fields : {}}
              />
            </fieldset>
          ))}
          <button
            type="button"
            disabled={ids.length >= 40}
            onClick={() => lines([...ids, Math.max(...ids) + 1])}
          >
            <Plus />
            Add line
          </button>
        </>
      )}
      {add && (
        <>
          <div className="grid">
            <label>
              Order
              <select
                required
                value={oid}
                onChange={(e) => {
                  set(+e.target.value);
                  lineSet(s.mail ? -1 : 0);
                }}
              >
                {s.mail && <option value="">Choose an order</option>}
                {d.orders.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.code} · {o.buyer}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Order line
              <select
                required
                value={line < 0 ? "" : line}
                onChange={(e) =>
                  lineSet(e.target.value === "" ? -1 : +e.target.value)
                }
              >
                {s.mail && <option value="">Choose a line</option>}
                {order?.lines.map((l, i) => (
                  <option key={i} value={i}>
                    {l.style} / {l.color}{l.allocation && " / " + factoryName(order!, l)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Source
              <select
                required
                value={kind}
                onChange={(e) => type(e.target.value)}
              >
                {s.mail && <option value="">Verify sender type</option>}
                <option>Supplier</option>
                <option>Buyer</option>
                <option>Note</option>
              </select>
            </label>
            {dates}
          </div>
          {importer}
          {s.mail &&
            order &&
            line >= 0 &&
            order.lines[line] &&
            Object.keys(result?.fields || {}).some((k) => k !== "before") &&
            (() => {
              const sel = order.lines[line];
              const entries = Object.entries(
                (result?.fields || {}) as Record<string, Values>,
              ).filter(([k]) => k !== "before");
              return (
                <div className="diff-box">
                  <strong>
                    Side-by-side diff · {order.code} ({sel.style} / {sel.color})
                  </strong>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Field</th>
                          <th>Current ERP</th>
                          <th>This email</th>
                        </tr>
                      </thead>
                      <tbody>
                        {entries.map(([k, v]) => {
                          const curObj =
                            sel.confirmed[k] != null
                              ? sel.confirmed
                              : sel.buyer[k] != null
                                ? sel.buyer
                                : sel.docs[0].values;
                          const cur = curObj[k];
                          const mailObj = {
                            before: result?.fields?.before?.value,
                          };
                          const same =
                            cur != null &&
                            display(cur, k, curObj) ===
                              display(v.value, k, mailObj);
                          return (
                            <tr key={k}>
                              <td>
                                <strong>{d.labels[k] || k}</strong>
                              </td>
                              <td>
                                {display(cur, k, curObj)}
                                {cur != null && (
                                  <small>
                                    {sel.confirmed[k] != null
                                      ? "Approved"
                                      : "Unapproved"}
                                  </small>
                                )}
                              </td>
                              <td className={same ? "ok" : "conflict"}>
                                {display(v.value, k, mailObj)}
                                <small>
                                  {same ? "Matches ERP" : "Changed / new"}
                                </small>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              );
            })()}
          {kind !== "Note" && (
            <>
              <p>
                Only enter the fields this message updates.{" "}
                {s.mail
                  ? "Clear any values that do not apply."
                  : "Re-running suggestions replaces the entries below."}
              </p>
              <Fields
                d={d}
                key={rev}
                hints={result?.fields}
                kind={kind}
                currentRef={order?.ref}
              />
            </>
          )}
        </>
      )}
      {s.action === "approve" && l && (
        <>
          <p>
            Compare the approved value with each proposal. Quantities and sizes
            are linked, as are currency and costs.
          </p>
          {l.eligible.map((k) => (
            <label className="inline choice" key={k}>
              <input type="checkbox" defaultChecked value={k} name="fields" />
              {d.labels[k]} · {display(l.confirmed[k], k, l.confirmed)} →{" "}
              {display(l.proposed[k], k, l.proposed)}
            </label>
          ))}
        </>
      )}
      {s.stage && <h2>{s.stage}</h2>}
      {s.action === "production" && (
        <label>
          Cumulative pieces ({s.min}–{s.max})
          <input required name="count" type="number" min={s.min} max={s.max} />
        </label>
      )}
      {s.action === "sample" && dates}
      {assign && (
        <div className="grid">
          {owners}
          <label>
            Due date
            <input
              type="date"
              required
              name="due"
              defaultValue={s.issue?.due || d.today}
            />
          </label>
          {s.action === "task" && (
            <label className="wide">
              Depends on
              <select name="depends">
                <option value={0}>None</option>
                {l?.tasks.map((t, n) => (
                  <option key={n} value={n + 1}>
                    {n + 1}. {t.next}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      {s.action && (
        <label>
          {assign ? "Next action" : "Reason / details"}
          <textarea
            name="reason"
            required={s.action !== "production"}
            rows={3}
            maxLength={500}
            defaultValue={s.issue?.next}
          />
        </label>
      )}
      <button className="primary submit" disabled={busy}>
        <Check />
        {busy
          ? "Working…"
          : po
            ? "Create order"
            : add
              ? "Save evidence"
              : s.action === "approve"
                ? "Approve selected"
                : "Save"}
      </button>
    </form>
  );
}

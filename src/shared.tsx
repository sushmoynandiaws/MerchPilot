import { type Values, display, day } from "./data";
import { type ReactNode } from "react";
export const tones: Record<string, string> = {
  Flagged: "red",
  "In review": "gold",
  Shipped: "green",
  "In production": "blue",
  Sampling: "purple",
  Conflict: "red",
  Missing: "gold",
  Task: "blue",
  Approval: "purple",
};
export function Badge({ text, tone }: { text: string; tone?: string }) {
  return (
    <span className={"badge " + (tone || tones[text] || "gray")}>
      <i />
      {text}
    </span>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
export function Meter({ n, total }: { n: number; total: number }) {
  let p = total ? Math.round((n / total) * 100) : 0;
  return (
    <span className="meter">
      <span>
        <i style={{ width: Math.min(100, p) + "%" }} />
      </span>
      {p}%
    </span>
  );
}
export function MailReview({
  review,
  go,
}: {
  review: Values;
  go: (path: string) => void;
}) {
  return (
    <section className="mail-review stack">
      <div className="between">
        <strong>Incoming changes</strong>
        <Badge text="Needs review" tone="gold" />
      </div>
      <div>{review.detail}</div>
      {review.comparisons.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Buyer</th>
                <th>Supplier</th>
                <th>Approved</th>
              </tr>
            </thead>
            <tbody>
              {review.comparisons.map((r: Values) => (
                <tr key={r.label}>
                  <th>{r.label}</th>
                  {["buyer", "supplier", "approved"].map((k) => (
                    <td
                      key={k}
                      data-label={k[0].toUpperCase() + k.slice(1)}
                      className={
                        r.mismatch && k !== "approved" ? "conflict" : ""
                      }
                    >
                      {display(r[k], r.key, {
                        before: k === "buyer" && r.before,
                      })}
                      {r[k + "Mail"] ? (
                        <button
                          className="link"
                          onClick={() => go("Mailbox/" + r[k + "Mail"])}
                        >
                          Mail #{r[k + "Mail"]}
                        </button>
                      ) : (
                        r[k] != null && <small>ERP</small>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <small>
        Unverified mail suggestions only · {review.owner} · Due{" "}
        {day(review.due, true)}
      </small>
      <div className="row wrap-row">
        {review.ids.map((mid: number) => (
          <button key={mid} onClick={() => go("Mailbox/" + mid)}>
            Review #{mid}
          </button>
        ))}
      </div>
    </section>
  );
}

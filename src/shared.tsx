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

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, apiURL, companyQuery, companySlug, day, fmt, type CompanyInfo, type Identity } from "./data";
import "./saas.css";

type BillingSettings = { price?: number; payee?: string; instructions?: string };
type Invoice = {
  id: number;
  number: string;
  company: string;
  amount: number;
  reference: string | null;
  status: string;
  info: {
    issued: string; due: string; name: string; payee: string; instructions: string;
    period_start?: string; period_end?: string;
    history: { status: string; at: string; note: string }[];
  };
};
type AdminView = {
  billing: BillingSettings;
  companies: (CompanyInfo & { email: string })[];
  invoices: Invoice[];
};
type BillingView = {
  company: CompanyInfo;
  plans: { name: string; days: number; price: number | null }[];
  invoices: Invoice[];
};
type Action = (work: () => Promise<unknown>, message?: string) => void;

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

export function ActivateCompany() {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const token = new URLSearchParams(location.hash.slice(1)).get("invite");
  async function activate(event: FormEvent<HTMLFormElement>) {
    const data = fields(event);
    if (data.get("password") !== data.get("confirm")) {
      setError("The passwords must match.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api("saas/activate", { slug: companySlug, token, password: data.get("password") });
      location.replace(result.url);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <div className="login">
    <section className="card">
      <h1>Activate your company</h1>
      <p>Set the password for the Manager account.</p>
      {error && <p role="alert">{error}</p>}
      {token && companySlug ? <form onSubmit={activate}>
        <label>Company URL<input value={companySlug} readOnly /></label>
        <label>Manager password<input required name="password" minLength={12} maxLength={160} type="password" autoComplete="new-password" /></label>
        <label>Confirm password<input required name="confirm" minLength={12} maxLength={160} type="password" autoComplete="new-password" /></label>
        <button className="primary" disabled={busy}>Activate workspace</button>
      </form> : <p role="alert">Open the complete invitation link from MerchPilot.</p>}
    </section>
  </div>;
}

function InvoiceList({ invoices, renderActions }: { invoices: Invoice[]; renderActions: (invoice: Invoice) => ReactNode }) {
  if (!invoices.length) return <p>No invoices yet.</p>;
  return <div className="scroll"><table>
    <thead><tr><th>Invoice</th><th>Company</th><th>Amount</th><th>Due</th><th>Status</th><th>Bank reference</th><th>Action</th></tr></thead>
    <tbody>{invoices.map(invoice => <tr key={invoice.id}>
      <td>{invoice.number}</td>
      <td>{invoice.info.name}</td>
      <td>BDT {fmt(invoice.amount)}</td>
      <td>{day(invoice.info.due, true)}</td>
      <td>{invoice.status}</td>
      <td>{invoice.reference || "—"}</td>
      <td>{renderActions(invoice)}</td>
    </tr>)}</tbody>
  </table></div>;
}

function PaymentReview({ invoice, busy, run }: { invoice: Invoice; busy: boolean; run: Action }) {
  if (invoice.status !== "Open" && invoice.status !== "Submitted") return null;
  return <form className="saas-row" onSubmit={event => {
    const data = fields(event);
    run(() => api("saas/admin/invoices/" + invoice.id, { decision: data.get("decision"), note: data.get("note") }), "Invoice updated.");
  }}>
    <label className="sr-only" htmlFor={"decision-" + invoice.id}>Decision for {invoice.number}</label>
    <select name="decision" id={"decision-" + invoice.id}>
      {invoice.status === "Submitted" ? <>
        <option value="confirm">Confirm verified transfer</option>
        <option value="reject">Reject transfer</option>
      </> : <option value="void">Void unpaid invoice</option>}
    </select>
    <input name="note" aria-label={"Decision note for " + invoice.number} placeholder="Decision note" required maxLength={120} />
    <button disabled={busy}>Save</button>
  </form>;
}

function Platform({ view, busy, run }: { view: AdminView; busy: boolean; run: Action }) {
  const [invite, setInvite] = useState("");
  async function showInvite(path: string, payload: object) {
    const result = await api(path, payload);
    setInvite(new URL(result.link, location.origin).href);
  }
  return <>
    <section className="card sheet stack">
      <h3>Customer onboarding</h3>
      <form className="stack" onSubmit={event => {
        const data = fields(event);
        run(() => showInvite("saas/admin/invite", Object.fromEntries(data)), "Invitation created.");
      }}>
        <div className="inputs">
          <label>Company name<input name="name" required maxLength={120} /></label>
          <label>Company URL slug<input name="slug" required pattern={String.raw`[a-z][a-z0-9\-]{1,39}`} placeholder="acme-textiles" /></label>
          <label>Billing email<input name="email" required type="email" maxLength={254} /></label>
        </div>
        <button className="primary" disabled={busy}>Create company invite</button>
      </form>
      {invite && <div className="saas-invite">
        <label>One-time activation link<input readOnly value={invite} onFocus={event => event.target.select()} /></label>
        <button onClick={() => run(() => navigator.clipboard.writeText(invite), "Invitation copied.")}>Copy link</button>
        <p>The recipient sets their own password using this link. It expires after three days.</p>
      </div>}
      <div className="scroll"><table>
        <thead><tr><th>Company</th><th>Billing email</th><th>Plan</th><th>Status</th><th>Access until</th><th>Action</th></tr></thead>
        <tbody>{view.companies.map(company => <tr key={company.slug}>
          <td>{company.name} <small>{company.slug}</small></td><td>{company.email}</td><td>{company.plan}</td><td>{company.status}</td>
          <td>{company.active_until ? day(company.active_until, true) : "—"}</td>
          <td>{company.active_until
            ? <a href={"/?company=" + encodeURIComponent(company.slug) + "&login=1"} target="_blank" rel="noreferrer">Company sign-in</a>
            : <button disabled={busy} onClick={() =>
              run(() => showInvite("saas/admin/reissue/" + company.slug, {}), "New link created. The earlier link has expired.")
            }>Replace invite</button>}</td>
        </tr>)}</tbody>
      </table></div>
    </section>
    <section className="card sheet stack">
      <h3>Standard plan billing</h3>
      <form className="stack" onSubmit={event => {
        const data = fields(event);
        run(() => api("saas/admin/settings", { ...Object.fromEntries(data), price: Number(data.get("price")) }), "Billing settings saved.");
      }}>
        <div className="inputs">
          <label>Price per 30 days (BDT)<input type="number" name="price" min="1" max="1000000" required defaultValue={view.billing.price} /></label>
          <label>Payee name<input name="payee" required maxLength={120} defaultValue={view.billing.payee} /></label>
          <label>Bank transfer instructions<textarea name="instructions" required maxLength={600} defaultValue={view.billing.instructions} /></label>
        </div>
        <button className="primary" disabled={busy}>Save billing settings</button>
      </form>
    </section>
    <section className="card sheet stack">
      <h3>Subscription invoices</h3>
      <p>Confirm only after matching the amount and reference with your bank statement.</p>
      <InvoiceList invoices={view.invoices} renderActions={invoice => <PaymentReview invoice={invoice} busy={busy} run={run} />} />
    </section>
  </>;
}

function Customer({ view, busy, run }: { view: BillingView; busy: boolean; run: Action }) {
  const [selected, setSelected] = useState<number>();
  const invoice = view.invoices.find(item => item.id === selected);
  const standard = view.plans.find(plan => plan.name === "Standard");
  const open = view.invoices.find(item => item.status === "Open" || item.status === "Submitted");
  return <>
    <section className="card sheet stack">
      <h3>{view.company.name}</h3>
      <div className="facts">
        <span>{view.company.plan} · {view.company.status}</span>
        {view.company.active_until && <span>Access until {day(view.company.active_until, true)}</span>}
      </div>
      <div className="saas-plans">{view.plans.map(plan => <div className="saas-plan" key={plan.name}>
        <h4>{plan.name}</h4>
        <p>{plan.price === null ? "Contact MerchPilot for pricing" : "BDT " + fmt(plan.price) + " / " + plan.days + " days"}</p>
      </div>)}</div>
      <div className="saas-row">
        <a href={"/" + companyQuery + (companyQuery ? "&" : "?") + "portal=1"} target="_blank" rel="noreferrer">Partner sign-in</a>
        <button className="primary" disabled={busy || (!open && !standard?.price)} onClick={() =>
          open ? setSelected(open.id) : run(async () => {
            const result = await api("saas/billing/invoices", {});
            setSelected(result.id);
          }, "Invoice ready.")
        }>{open ? "View current invoice" : "Request Standard invoice"}</button>
      </div>
    </section>
    <section className="card sheet stack">
      <h3>Invoices and payments</h3>
      <InvoiceList invoices={view.invoices} renderActions={item => <button onClick={() => setSelected(item.id)}>View invoice</button>} />
      {invoice && <div className="saas-plan stack">
        <div className="saas-row">
          <h4>{invoice.number} · BDT {fmt(invoice.amount)}</h4>
          <a href={apiURL("saas/billing/invoices/" + invoice.id + "/pdf")}>Download invoice PDF</a>
        </div>
        {invoice.info.period_start && invoice.info.period_end && <p>
          Coverage {day(invoice.info.period_start, true)} to {day(invoice.info.period_end, true)}
        </p>}
        {invoice.status === "Open" && <>
          <p><strong>Payee</strong> {invoice.info.payee}</p>
          <p className="saas-instructions">{invoice.info.instructions}</p>
          <form className="saas-row" onSubmit={event => {
            const data = fields(event);
            run(() => api("saas/billing/invoices/" + invoice.id, Object.fromEntries(data)), "Transfer submitted for review.");
          }}>
            <label>Bank transaction reference<input name="reference" required minLength={4} maxLength={80} /></label>
            <button className="primary" disabled={busy}>Submit transfer</button>
          </form>
        </>}
        {invoice.status === "Submitted" && <p>Waiting for MerchPilot to verify your transfer.</p>}
        {invoice.info.history.some(entry => entry.note) && <ul>
          {invoice.info.history.filter(entry => entry.note).map((entry, i) => <li key={i}>{entry.note}</li>)}
        </ul>}
      </div>}
    </section>
  </>;
}

export function CompanyWorkspace({ id }: { id: Identity }) {
  const [admin, setAdmin] = useState<AdminView>(), [billing, setBilling] = useState<BillingView>();
  const [message, setMessage] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const platform = id.role === "manager" && !id.company && id.company_admin;
  const customer = id.role === "manager" && !!id.company;
  async function refresh() {
    if (platform) setAdmin(await api("saas/admin"));
    if (customer) setBilling(await api("saas/billing"));
  }
  useEffect(() => {
    refresh().catch(failure => setError(failure.message));
  }, [platform, customer]);
  const run: Action = async (work, notice) => {
    setMessage("");
    setError("");
    setBusy(true);
    try {
      await work();
      await refresh();
      setMessage(notice || "");
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return <div className="stack saas">
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {platform && admin && <Platform view={admin} busy={busy} run={run} />}
    {customer && billing && <>
      {id.company?.status === "Expired" && billing.company.status !== "Expired" &&
        <p><a className="btn" href={"/" + companyQuery}>Return to workspace</a></p>}
      <Customer view={billing} busy={busy} run={run} />
    </>}
    {!platform && !customer && <section className="card sheet stack">
      <h3>{id.company?.name || "Company workspace"}</h3>
      {id.company?.status === "Expired"
        ? <p>Your company subscription has expired. Ask your company Manager to renew access.</p>
        : <p>Company Managers manage invitations and subscription invoices.</p>}
    </section>}
    {(platform && !admin || customer && !billing) && !error && <p>Loading company details…</p>}
    {id.company?.status === "Expired" && customer && <button disabled={busy} onClick={() => run(refresh)}>Refresh billing status</button>}
  </div>;
}

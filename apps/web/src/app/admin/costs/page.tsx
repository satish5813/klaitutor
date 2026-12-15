"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, inlineInputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, rupees, useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Bud = { id: string; scope: string; scope_ref: string; period: string; cap_paise: number; committed_paise: string; settled_paise: string; alerted: number[]; kill_switch: boolean; utilisation_pct: number };
type Costs = {
  labels: Record<string, string>; planning: { per_learner_year_paise: number; note: string }; budgets: Bud[]; provider_names: string[];
  providers: { provider: string; calls: number; actual_paise: string; estimate_paise: string; verified_paise: string; unverified_paise: string; estimated_paise: string; fixture_paise: string }[];
  courses: { course_id: string; code: string; title: string; planned_paise: string; shared_paise: string; learner_paise: string; actual_paise: string; beneficiaries: number; shared_per_learner_paise: string | null }[];
  learners: { user_id: string; learner: string; direct_paise: string; shared_paise: string; total_paise: string; allowance_paise: number | null }[]; learner_count: number;
  attention: { id: string; status: string; provider: string; purpose: string; reserved_paise: number; created_at: string }[];
  alerts: { threshold: number; scope: string; scope_ref: string; at: string }[];
  statements: { id: string; provider: string; period: string; amount_paise: string; ledger_paise: string; difference_paise: string; reference: string; status: string }[];
};
const r = (x: string | number | null) => (x === null ? "—" : rupees(Number(x)));
const SCOPE: Record<string, string> = { global: "Whole institution", course: "Course", provider: "Provider", learner_allowance: "Per learner allowance" };

function BudgetRow({ b, courses, onDone, canEdit }: { b: Bud; courses: Costs["courses"]; onDone: () => void; canEdit: boolean }) {
  const [cap, setCap] = useState(String(b.cap_paise / 100));
  const [err, setErr] = useState<ApiErr>();
  const save = async (kill: boolean) => {
    try { await call("PUT", "/api/v1/admin/budgets", { scope: b.scope, scope_ref: b.scope_ref, period: b.period, cap_paise: Math.round(Number(cap) * 100), kill_switch: kill }); onDone(); }
    catch (e) { setErr(e as ApiErr); }
  };
  const name = b.scope === "course" ? courses.find((c) => c.course_id === b.scope_ref)?.code ?? b.scope_ref : b.scope_ref;
  return (
    <tr className="border-t border-line align-top">
      <td className="py-1.5">{SCOPE[b.scope] ?? b.scope}{name ? ` · ${name}` : ""}<span className="block text-xs text-muted">{b.period}</span></td>
      <td>{r(b.committed_paise)}<span className="block text-xs text-muted">{b.utilisation_pct}%{b.alerted.length ? ` · alerted at ${b.alerted.join(", ")}%` : ""}</span></td>
      <td>{canEdit ? <input aria-label="Cap in rupees" className={`${inlineInputCls} w-28`} inputMode="decimal" value={cap} onChange={(e) => setCap(e.target.value)} /> : r(b.cap_paise)}</td>
      <td>{b.kill_switch ? <Badge tone="warn">Spending off</Badge> : <Badge tone="teal">On</Badge>}</td>
      {canEdit && <td className="space-x-1 whitespace-nowrap"><Button size="sm" variant="ghost" onClick={() => save(b.kill_switch)}>Save cap</Button>
        <Button size="sm" variant={b.kill_switch ? "secondary" : "danger"} onClick={() => save(!b.kill_switch)}>{b.kill_switch ? "Turn on" : "Switch off"}</Button>
        {err && <span className="block text-xs text-st-support">{err.message}</span>}</td>}
    </tr>
  );
}

function NewBudget({ c, onDone }: { c: Costs; onDone: () => void }) {
  const [scope, setScope] = useState("provider");
  const [err, setErr] = useState<ApiErr>();
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    try { await call("PUT", "/api/v1/admin/budgets", { scope, scope_ref: f.scope_ref ?? "", cap_paise: Math.round(Number(f.cap) * 100), kill_switch: false }); onDone(); }
    catch (x) { setErr(x as ApiErr); }
  }
  return (
    <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2 text-sm">
      <select aria-label="Scope" className={`${inlineInputCls} w-auto`} value={scope} onChange={(e) => setScope(e.target.value)}>{Object.entries(SCOPE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      {scope === "provider" && <select aria-label="Provider" name="scope_ref" className={`${inlineInputCls} w-auto`}>{c.provider_names.map((p) => <option key={p}>{p}</option>)}</select>}
      {scope === "course" && <select aria-label="Course" name="scope_ref" className={`${inlineInputCls} w-auto`}>{c.courses.map((x) => <option key={x.course_id} value={x.course_id}>{x.code}</option>)}</select>}
      <input aria-label="Cap in rupees" name="cap" required inputMode="decimal" placeholder="Cap (₹)" className={`${inlineInputCls} w-28`} />
      <Button size="sm" type="submit">Add or update budget</Button>{err && <span className="text-st-support">{err.message}</span>}
    </form>
  );
}

function Statement({ c, onDone }: { c: Costs; onDone: () => void }) {
  const [msg, setMsg] = useState<string>();
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    try {
      const x = await call<{ status: string; difference_paise: string }>("POST", "/api/v1/admin/statements", { ...f, amount_paise: String(Math.round(Number(f.amount) * 100)) });
      setMsg(x.status === "matched" ? "Matched: these costs are now verified." : `Does not match the ledger (difference ${r(x.difference_paise)}). Costs stay unverified.`); onDone();
    } catch (x) { setMsg((x as ApiErr).message); }
  }
  return (
    <form onSubmit={submit} className="mt-2 flex flex-wrap items-end gap-2 text-sm">
      <select aria-label="Provider" name="provider" className={`${inlineInputCls} w-auto`}>{c.provider_names.map((p) => <option key={p}>{p}</option>)}</select>
      <input aria-label="Month" name="period" type="month" required className={`${inlineInputCls} w-auto`} />
      <input aria-label="Amount in rupees" name="amount" required inputMode="decimal" placeholder="Invoice amount (₹)" className={`${inlineInputCls} w-36`} />
      <input aria-label="Invoice reference" name="reference" required minLength={3} placeholder="Invoice reference" className={`${inlineInputCls} w-auto`} />
      <Button size="sm" type="submit">Check against ledger</Button>{msg && <p className="w-full text-sm" role="status">{msg}</p>}
    </form>
  );
}

function Reconcile({ id, onDone }: { id: string; onDone: () => void }) {
  const [amt, setAmt] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const go = async () => {
    try { await call("POST", `/api/v1/admin/reservations/${id}/reconcile`, { actual_paise: amt ? String(Math.round(Number(amt) * 100)) : null, note: amt ? "Amount from provider console" : "No provider record; kept at upper bound" }); onDone(); }
    catch (e) { setErr(e as ApiErr); }
  };
  return <span className="flex flex-wrap items-center gap-1"><input aria-label="Actual amount in rupees" className={`${inlineInputCls} w-24`} placeholder="₹ if known" value={amt} onChange={(e) => setAmt(e.target.value)} />
    <Button size="sm" onClick={go}>{amt ? "Settle" : "Keep upper bound"}</Button>{err && <span className="text-xs text-st-support">{err.message}</span>}</span>;
}

export default function Page() {
  const q = useQuery("costs", () => call<Costs>("GET", "/api/v1/admin/costs"));
  const { me } = useSession();
  const admin = hasRole(me, "admin");
  if (q.loading) return <AdminShell><Loading /></AdminShell>;
  if (q.error) return <AdminShell><ErrorState error={q.error} onRetry={q.reload} /></AdminShell>;
  const c = q.data!;
  return (
    <AdminShell>
      <PageHeader eyebrow="Budget" title="Costs and budgets" />
      <p className="mb-4 rounded-xl bg-canvas p-3 text-sm">When a cap is reached or spending is switched off, learners keep unlimited practice, approved material and the faculty queue. Only optional model calls stop.</p>
      <div className="space-y-4">
        <Card aria-label="Budgets"><h2 className="font-bold">Budgets and kill switches</h2>
          <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Scope</th><th>Committed</th><th>Cap</th><th>Spending</th>{admin && <th />}</tr></thead>
            <tbody>{c.budgets.map((b) => <BudgetRow key={b.id} b={b} courses={c.courses} onDone={q.reload} canEdit={admin} />)}</tbody></table></div>
          {!c.budgets.length && <p className="mt-2 text-sm text-muted">No budget is set, so paid model calls stay disabled.</p>}
          {admin && <NewBudget c={c} onDone={q.reload} />}
          {!!c.alerts.length && <ul className="mt-3 text-xs text-muted">{c.alerts.map((a, k) => <li key={k}>{ist(a.at)}: {SCOPE[a.scope] ?? a.scope} {a.scope_ref} reached {a.threshold}%</li>)}</ul>}
        </Card>
        <Card aria-label="By provider"><h2 className="font-bold">Estimate versus actual by provider</h2>
          <ul className="mt-1 text-xs text-muted">{Object.entries(c.labels).map(([k, v]) => <li key={k}><b>{k}</b>: {v}</li>)}</ul>
          <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Provider</th><th>Calls</th><th>Reserved estimate</th><th>Actual</th><th>Verified</th><th>Unverified</th><th>Estimated</th></tr></thead>
            <tbody>{c.providers.map((p) => <tr key={p.provider} className="border-t border-line"><td className="py-1">{p.provider}{p.provider === "fixture" && <span className="text-xs text-muted"> (test, no spend)</span>}</td><td>{p.calls}</td>
              <td>{r(p.estimate_paise)}</td><td>{r(p.actual_paise)}</td><td>{r(p.verified_paise)}</td><td>{Number(p.unverified_paise) ? <Badge tone="warn">{r(p.unverified_paise)}</Badge> : r(0)}</td><td>{r(p.estimated_paise)}</td></tr>)}</tbody></table></div>
          {!c.providers.length && <p className="mt-2 text-sm text-muted">No model usage yet.</p>}
          <h3 className="mt-3 text-sm font-semibold">Match a provider invoice</h3>{admin ? <Statement c={c} onDone={q.reload} /> : <p className="text-sm text-muted">Admins enter provider statements.</p>}
          {!!c.statements.length && <ul className="mt-2 text-sm">{c.statements.map((s) => <li key={s.id}>{s.provider} {s.period} · {s.reference}: invoice {r(s.amount_paise)} vs ledger {r(s.ledger_paise)} · <Badge tone={s.status === "matched" ? "teal" : "warn"}>{s.status}</Badge></li>)}</ul>}
        </Card>
        {!!c.attention.length && <Card aria-label="Needs reconciliation"><h2 className="font-bold">Calls with an unknown outcome</h2><p className="text-xs text-muted">Each must be settled before it is retried. Without a provider record it counts at the reserved upper bound and stays labelled estimated.</p>
          <ul className="mt-2 space-y-1 text-sm">{c.attention.map((a) => <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-1"><span>{ist(a.created_at)} · {a.provider || "—"} · {a.purpose} · reserved {r(a.reserved_paise)} · {a.status}</span>{admin && <Reconcile id={a.id} onDone={q.reload} />}</li>)}</ul></Card>}
        <Card aria-label="By course"><h2 className="font-bold">Estimate versus actual by course</h2><p className="text-xs text-muted">Shared course creation is charged once and split across distinct learners in all its sections.</p>
          <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Course</th><th>Planned</th><th>Shared actual</th><th>Learner actual</th><th>Learners</th><th>Shared per learner</th></tr></thead>
            <tbody>{c.courses.map((x) => <tr key={x.course_id} className="border-t border-line"><td className="py-1">{x.code}</td><td>{r(x.planned_paise)}</td><td>{r(x.shared_paise)}</td><td>{r(x.learner_paise)}</td><td>{x.beneficiaries}</td><td>{r(x.shared_per_learner_paise)}</td></tr>)}</tbody></table></div></Card>
        <Card aria-label="By learner"><h2 className="font-bold">Cost per learner</h2><p className="text-xs text-muted">Planning figure {r(c.planning.per_learner_year_paise)} per learner per year. {c.planning.note}</p>
          <div className="max-h-80 overflow-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Learner</th><th>Own requests</th><th>Share of course creation</th><th>Total</th><th>Allowance</th></tr></thead>
            <tbody>{c.learners.map((l) => <tr key={l.user_id} className="border-t border-line"><td className="py-1">{l.learner}</td><td>{r(l.direct_paise)}</td><td>{r(l.shared_paise)}</td><td>{r(l.total_paise)}</td><td>{r(l.allowance_paise)}</td></tr>)}</tbody></table></div>
          {c.learner_count > c.learners.length && <p className="text-xs text-muted">Showing the {c.learners.length} highest of {c.learner_count}.</p>}</Card>
      </div>
    </AdminShell>
  );
}

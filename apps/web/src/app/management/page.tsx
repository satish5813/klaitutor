"use client";
import Link from "next/link";
import { AdminShell } from "@/components/shell";
import { Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { rupees, useQuery } from "@/lib/hooks";

type M = {
  planning: { per_learner_year_paise: number; note: string }; learners: number;
  spend: { actual_paise: string; unverified_paise: string; per_learner_paise: string | null; verified_skills: number; per_verified_skill_paise: string | null; note: string };
  reuse: { answers_from_approved_material: number; answers_drafted_by_ai: number; sent_to_faculty: number; reusable_share_pct: number | null; approved_assets: number };
  backlog: Record<string, number>; retention: Record<string, number>; interventions: Record<string, number>;
};
const r = (x: string | number | null) => (x === null ? "—" : rupees(Number(x)));
const BACKLOG: Record<string, string> = { doubts_waiting: "Questions waiting for a teacher", submissions_to_grade: "Submissions to grade", content_to_review: "Material to review",
  vivas_to_approve: "Vivas to approve", session_reviews_open: "Session reviews open", interventions_open: "Inbox items open" };
const RET: Record<string, string> = { schedules: "Concepts on a recall schedule", due_now: "Recalls due now", overdue_week: "Overdue by a week or more", reminders_30d: "Reminders in the last 30 days" };

function Tile({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return <div className="rounded-xl border border-line bg-surface p-3"><p className="text-xs text-muted">{label}</p><p className="mt-1 text-2xl font-bold">{value}</p>{hint && <p className="text-xs text-muted">{hint}</p>}</div>;
}

export default function Page() {
  const q = useQuery("management", () => call<M>("GET", "/api/v1/management"));
  if (q.loading) return <AdminShell><Loading /></AdminShell>;
  if (q.error) return <AdminShell><ErrorState error={q.error} onRetry={q.reload} /></AdminShell>;
  const m = q.data!;
  const ints = Object.entries(m.interventions);
  return (
    <AdminShell>
      <PageHeader eyebrow="Management" title="Spending, workload and retention"><Link className="text-teal underline" href="/admin/costs">Cost details →</Link></PageHeader>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Model spend so far" value={r(m.spend.actual_paise)} hint={Number(m.spend.unverified_paise) ? `${r(m.spend.unverified_paise)} not yet matched to an invoice` : "All matched to invoices"} />
        <Tile label="Per active learner" value={r(m.spend.per_learner_paise)} hint={`${m.learners} learners · planning figure ${r(m.planning.per_learner_year_paise)} a year`} />
        <Tile label="Per verified skill" value={r(m.spend.per_verified_skill_paise)} hint={`${m.spend.verified_skills} verified concept skills`} />
        <Tile label="Answers from approved material" value={m.reuse.reusable_share_pct === null ? "—" : `${m.reuse.reusable_share_pct}%`}
          hint={`${m.reuse.answers_from_approved_material} reused · ${m.reuse.answers_drafted_by_ai} AI drafts · ${m.reuse.sent_to_faculty} to a teacher`} />
      </div>
      {m.spend.note && <p className="mt-2 text-xs text-muted">{m.spend.note}</p>}
      <p className="mt-1 text-xs text-muted">{m.planning.note}</p>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card aria-label="Backlog"><h2 className="font-bold">Backlog</h2><ul className="mt-2 text-sm">{Object.entries(m.backlog).map(([k, v]) => <li key={k} className="flex justify-between border-t border-line py-1"><span>{BACKLOG[k] ?? k}</span><b>{v}</b></li>)}</ul></Card>
        <Card aria-label="Retention"><h2 className="font-bold">Retention</h2><ul className="mt-2 text-sm">{Object.entries(m.retention).map(([k, v]) => <li key={k} className="flex justify-between border-t border-line py-1"><span>{RET[k] ?? k}</span><b>{v}</b></li>)}</ul></Card>
        <Card aria-label="Interventions"><h2 className="font-bold">Interventions</h2>{ints.length ? <ul className="mt-2 text-sm">{ints.map(([k, v]) => <li key={k} className="flex justify-between border-t border-line py-1"><span>{k.replace("_", " ").replace(":", " · ")}</span><b>{v}</b></li>)}</ul>
          : <p className="mt-1 text-sm text-muted">None yet.</p>}<p className="mt-2 text-xs text-muted">Approved reusable assets: {m.reuse.approved_assets}</p></Card>
      </div>
    </AdminShell>
  );
}

"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Loading, PageHeader, STATUS, type Status, StatusPill } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Cohort = {
  offering: { id: string; title: string }; learners: number; note: string; suppression: { min_cohort: number };
  heatmap: { nodes: { id: string; name: string }[]; learners: { learner_id: string; learner: string; cells: Status[] }[]; counts: Record<string, number>[] };
  btl: { node: string; name: string; levels: { btl: number; answers: number; correct: number; learners: number }[] }[];
  questions: { item_id: string; external_id: string; type: string; node: string | null; n: number; facility: number; discrimination: number | null; flags: string[] }[];
  error_clusters: { node: string; name: string; tag: string; learners: number; share_pct: number }[];
  method_gains: { method: string; pairs: number; gain_points: number | null; status: string }[];
  co_gap: { co: string; status: string; attainment_pct: number | null; target_pct: number; gap: number | null; coverage_pct: number | null; reason: string | null }[];
  inbox: { id: string; kind: string; title: string; status: string; note: string | null; learner_id: string | null; created_at: string }[];
};
type Learner = { learner: { name: string }; nodes: { id: string; name: string; status: Status; evidence: number }[];
  timeline: { id: string; kind: string; status: string; node: string | null; title: string | null; started_at: string; answers: number; correct: number; hinted: number; marks: string | null; released: boolean | null }[];
  recalls: { node: string; stage: number; due_at: string }[] };
const FLAG: Record<string, string> = { very_easy: "very easy", very_hard: "very hard", negative_discrimination: "stronger learners miss it more", weak_discrimination: "does not separate well", insufficient_responses: "too few answers" };
const KIND: Record<string, string> = { content_review: "Content review", learner_support: "Learner support", overdue_recall: "Overdue recall" };
const CO_STATUS: Record<string, string> = { meets_target: "Meets target", below_target: "Below target", suppressed: "Suppressed (small group)", insufficient_evidence: "Insufficient evidence" };

function LearnerPanel({ o, id }: { o: string; id: string }) {
  const q = useQuery(`flearner:${o}:${id}`, () => call<Learner>("GET", `/api/v1/faculty/cohorts/${o}/learners/${id}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  return (
    <Card aria-label={`Learner ${d.learner.name}`}>
      <h2 className="font-bold">{d.learner.name}</h2>
      <div className="mt-2 flex flex-wrap gap-1">{d.nodes.map((n) => <span key={n.id} title={`${n.name}: ${STATUS[n.status]?.label} · ${n.evidence} answers`}><StatusPill status={n.status} compact /></span>)}</div>
      <h3 className="mt-3 text-sm font-semibold">Attempt timeline</h3>
      <ol className="mt-1 max-h-64 overflow-y-auto text-sm">{d.timeline.map((t) => (
        <li key={t.id} className="flex flex-wrap gap-x-3 border-t border-line py-1"><span className="w-36 text-muted">{ist(t.started_at)}</span><span className="w-20">{t.kind}</span>
          <span>{t.title ?? t.node ?? ""}</span><span className="text-muted">{t.correct}/{t.answers} correct{t.hinted ? ` · ${t.hinted} hinted` : ""}{t.marks ? ` · ${t.marks}${t.released ? "" : " (not released)"}` : ""}</span></li>))}</ol>
      {!!d.recalls.length && <p className="mt-2 text-sm text-muted">Recalls: {d.recalls.map((r) => `${r.node} next ${ist(r.due_at)}`).join(" · ")}</p>}
    </Card>
  );
}

function Inbox({ items, onChange }: { items: Cohort["inbox"]; onChange: () => void }) {
  const [err, setErr] = useState<ApiErr>();
  const set = async (id: string, status: string) => { try { await call("PUT", `/api/v1/faculty/interventions/${id}`, { status }); onChange(); } catch (e) { setErr(e as ApiErr); } };
  return (
    <Card aria-label="Intervention inbox"><h2 className="font-bold">Inbox</h2>
      {!items.length ? <p className="mt-1 text-sm text-muted">Nothing needs attention.</p> : <ul className="mt-2 space-y-2">{items.map((i) => (
        <li key={i.id} className={`rounded-lg border border-line p-2 text-sm ${i.status !== "open" ? "opacity-60" : ""}`}>
          <p><Badge tone={i.kind === "content_review" ? "lavender" : "neutral"}>{KIND[i.kind] ?? i.kind}</Badge> {i.title}</p>
          {i.status === "open" ? <div className="mt-1 flex gap-2"><Button size="sm" onClick={() => set(i.id, "done")}>Done</Button><Button size="sm" variant="ghost" onClick={() => set(i.id, "dismissed")}>Dismiss</Button></div>
            : <p className="text-xs text-muted">{i.status}</p>}</li>))}</ul>}
      {err && <ErrorState error={err} />}
    </Card>
  );
}

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery(`cohort:${id}`, () => call<Cohort>("GET", `/api/v1/faculty/cohorts/${id}`));
  const [sel, setSel] = useState<string>();
  if (q.loading) return <AdminShell><Loading /></AdminShell>;
  if (q.error) return <AdminShell><ErrorState error={q.error} onRetry={q.reload} /></AdminShell>;
  const c = q.data!;
  return (
    <AdminShell>
      <PageHeader eyebrow="Class" title={c.offering.title}><Link className="text-teal underline" href={`/reports/attainment?offering=${c.offering.id}`}>Attainment report →</Link></PageHeader>
      <p className="mb-4 rounded-xl bg-canvas p-3 text-sm">{c.note}</p>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-4">
          <Card aria-label="Heatmap"><h2 className="font-bold">Concept heatmap · {c.learners} learners</h2>
            <div className="mt-2 overflow-x-auto"><table className="text-xs"><thead><tr><th className="sticky left-0 bg-surface pr-2 text-left">Learner</th>
              {c.heatmap.nodes.map((n) => <th key={n.id} className="px-0.5"><span className="block w-6 truncate" title={n.name}>{n.id}</span></th>)}</tr></thead>
              <tbody>{c.heatmap.learners.map((l) => (
                <tr key={l.learner_id}><td className="sticky left-0 whitespace-nowrap bg-surface pr-2"><button className="text-left text-teal underline" onClick={() => setSel(l.learner_id)}>{l.learner}</button></td>
                  {l.cells.map((s, k) => <td key={k} className="p-0.5"><span aria-label={`${c.heatmap.nodes[k].name}: ${STATUS[s]?.label}`} title={`${c.heatmap.nodes[k].name}: ${STATUS[s]?.label}`}
                    className={`block h-5 w-6 rounded border text-center leading-5 ${STATUS[s]?.cls}`}>{STATUS[s]?.icon}</span></td>)}</tr>))}</tbody></table></div>
          </Card>
          {sel && <LearnerPanel key={sel} o={c.offering.id} id={sel} />}
          <Card aria-label="CO target gap"><h2 className="font-bold">Course outcome targets</h2><ul className="mt-2 text-sm">{c.co_gap.map((g) => (
            <li key={g.co} className="flex flex-wrap justify-between gap-2 border-t border-line py-1"><span className="font-medium">{g.co}</span>
              <span>{g.attainment_pct !== null ? `${g.attainment_pct}% vs target ${g.target_pct}% (gap ${g.gap})` : g.reason} · coverage {g.coverage_pct ?? 0}% · {CO_STATUS[g.status]}</span></li>))}</ul></Card>
          <Card aria-label="Question quality"><h2 className="font-bold">Question quality</h2><p className="text-xs text-muted">Facility = share correct on first answers. Discrimination compares the top and bottom 27% of learners.</p>
            <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Question</th><th>Answers</th><th>Facility</th><th>Discrimination</th><th>Check</th></tr></thead>
              <tbody>{c.questions.map((x) => <tr key={x.item_id} className="border-t border-line"><td className="py-1">{x.external_id}</td><td>{x.n}</td><td>{x.facility}</td><td>{x.discrimination ?? "—"}</td>
                <td className="text-xs">{x.flags.map((fl) => FLAG[fl] ?? fl).join(", ")}</td></tr>)}</tbody></table></div></Card>
          <Card aria-label="Thinking levels"><h2 className="font-bold">Evidence by thinking level (BTL)</h2><ul className="mt-2 text-sm">{c.btl.map((b) => (
            <li key={b.node} className="border-t border-line py-1"><span className="font-medium">{b.name}</span>: {b.levels.map((l) => `L${l.btl} ${l.correct}/${l.answers} (${l.learners} learners)`).join(" · ")}</li>))}</ul></Card>
        </div>
        <div className="space-y-4">
          <Inbox items={c.inbox} onChange={q.reload} />
          <Card aria-label="Common errors"><h2 className="font-bold">Common error patterns</h2>{c.error_clusters.length ? <ul className="mt-2 text-sm">{c.error_clusters.map((e) => (
            <li key={e.node + e.tag} className="border-t border-line py-1">{e.name}: <b>{e.tag}</b> · {e.learners} learners ({e.share_pct}%)</li>))}</ul> : <p className="mt-1 text-sm text-muted">No shared pattern yet.</p>}</Card>
          <Card aria-label="Method gains"><h2 className="font-bold">Which ways of learning helped</h2>{c.method_gains.length ? <ul className="mt-2 text-sm">{c.method_gains.map((m) => (
            <li key={m.method} className="border-t border-line py-1">{m.method}: {m.gain_points === null ? `not enough evidence (${m.pairs})` : `${m.gain_points > 0 ? "+" : ""}${m.gain_points} points over ${m.pairs} learner-concepts`}</li>))}</ul>
            : <p className="mt-1 text-sm text-muted">Not enough evidence yet.</p>}</Card>
        </div>
      </div>
    </AdminShell>
  );
}

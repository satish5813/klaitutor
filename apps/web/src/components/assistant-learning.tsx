"use client";
import { Brain, Download } from "lucide-react";
import { Card } from "@/components/ui";
import { MannerView, type Manner } from "@/components/manner-card";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Learning = {
  approved: number; drafts: number; doubts: number; waiting: number;
  weak: { id: string; question: string; helpful: number; not_helpful: number }[];
  repeated: { question: string; count: number; node_id: string | null }[];
  training: { pairs: number; wanted: number; ready: boolean };
  model: { local: string | null; paid: string };
  students: { shown: boolean; learners: number; note?: string } & Partial<Manner>;
};

const Stat = ({ n, label }: { n: number; label: string }) => <li className="rounded-2xl bg-canvas p-3"><b className="block text-2xl tabular">{n}</b><span className="text-sm text-muted">{label}</span></li>;

/** How the Ask Teacher assistant improves, and how learners are answering. Teachers teach it by approving answers; no model learns on its own. */
export function AssistantLearning({ o }: { o: string }) {
  const q = useQuery(`assistant:${o}`, () => call<Learning>("GET", `/api/v1/faculty/offerings/${o}/assistant`));
  if (!q.data) return null;
  const d = q.data, t = d.training, pct = Math.min(100, Math.round((100 * t.pairs) / t.wanted));
  return (
    <Card aria-label="Assistant learning" className="mb-6">
      <h2 className="flex items-center gap-2 font-bold"><Brain aria-hidden="true" size={18} className="text-teal" />How the assistant learns</h2>
      <p className="mt-1 text-sm text-muted">It learns from answers you approve: the next learner who asks the same thing gets that answer straight away. Nothing is trained from learners&apos; questions on its own.
        Drafts come from {d.model.local ? <>the local model <b>{d.model.local}</b> on this server (free, private)</> : d.model.paid === "on" ? "the paid model" : "no model (AI is off)"}.</p>
      <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat n={d.approved} label="approved answers it knows" /><Stat n={d.waiting} label="questions waiting for you" />
        <Stat n={d.drafts} label="drafts to check" /><Stat n={d.repeated.length} label="asked again and again" /></ul>
      {d.repeated.length > 0 && <div className="mt-4"><h3 className="text-sm font-bold">Asked more than once, no approved answer yet</h3>
        <ul className="mt-1 divide-y divide-line text-sm">{d.repeated.map((r) => <li key={r.question} className="flex justify-between gap-3 py-1.5"><span>{r.question}</span><b className="tabular">×{r.count}</b></li>)}</ul>
        <p className="mt-1 text-xs text-muted">Answer one below and choose “share as an FAQ” to teach the assistant.</p></div>}
      {d.weak.length > 0 && <div className="mt-4"><h3 className="text-sm font-bold">Answers learners found unhelpful</h3>
        <ul className="mt-1 text-sm">{d.weak.map((w) => <li key={w.id}>{w.question} <span className="text-muted">({w.not_helpful} not helpful, {w.helpful} helpful)</span></li>)}</ul></div>}
      <div className="mt-4 rounded-2xl border border-line p-3">
        <p className="flex flex-wrap items-center justify-between gap-2 text-sm"><span><b>Training set:</b> {t.pairs} of {t.wanted} approved answers
          {t.ready ? " — enough to try a fine-tune" : ""}</span>
          <a className="inline-flex items-center gap-1 font-semibold text-teal underline" href={`/api/v1/faculty/offerings/${o}/assistant/training-set`}><Download aria-hidden="true" size={14} />Download (JSONL)</a></p>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Training set size"><span className="block h-full rounded-full bg-teal" style={{ width: `${pct}%` }} /></div>
        <p className="mt-1 text-xs text-muted">Only approved, name-free answers go in. Fine-tuning changes how it writes, not what the course says.</p>
      </div>
      <h3 className="mt-5 font-bold">How learners are answering</h3>
      {d.students.shown ? <><p className="text-sm text-muted">Class totals from {d.students.learners} learners&apos; practice and quiz answers. No names.</p><MannerView m={d.students as Manner} /></>
        : <p className="text-sm text-muted">{d.students.note}</p>}
    </Card>
  );
}

"use client";
import { Lightbulb } from "lucide-react";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

export type Manner = {
  answers: number; accuracy: number | null; hint_rate: number | null; right_with_hint: number | null; right_without_hint: number | null;
  active_days_14: number; enough: boolean; by_level: { level: string; answers: number; percent: number }[];
  errors: { pattern: string; count: number }[]; tips: { key: string; saw: string; try: string }[];
};

function Bar({ label, value, note }: { label: string; value: number | null; note?: string }) {
  return (
    <li className="grid grid-cols-[7rem_minmax(0,1fr)_2.5rem] items-center gap-2 text-sm">
      <span className="truncate text-muted">{label}</span>
      <span className="h-2.5 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value ?? 0} aria-label={`${label} ${value ?? 0}%`}>
        <span className="block h-full rounded-full bg-teal motion-safe:transition-[width] motion-safe:duration-700" style={{ width: `${value ?? 0}%` }} /></span>
      <span className="text-right font-semibold tabular">{value === null ? "-" : `${value}%`}</span>
      {note && <span className="sr-only">{note}</span>}
    </li>
  );
}

/** Class or learner answering pattern: counts and plain tips, never a guess about feelings. */
export function MannerView({ m }: { m: Manner }) {
  if (!m.enough) return <p className="mt-1 text-sm text-muted">Answer {Math.max(0, 10 - m.answers)} more questions in practice or quizzes and this will show how you answer.</p>;
  return (
    <>
      <ul className="mt-3 space-y-2">
        <Bar label="Right answers" value={m.accuracy} />
        <Bar label="Right, no hint" value={m.right_without_hint} />
        <Bar label="Right, with hint" value={m.right_with_hint} />
        <Bar label="Hints opened" value={m.hint_rate} />
      </ul>
      {m.by_level.length > 0 && <>
        <h3 className="mt-4 text-sm font-bold">By kind of question</h3>
        <ul className="mt-2 space-y-2">{m.by_level.map((l) => <Bar key={l.level} label={`${l.level} (${l.answers})`} value={l.percent} />)}</ul></>}
      {m.errors.length > 0 && <p className="mt-4 text-sm"><b>Common slips:</b> {m.errors.map((e) => `${e.pattern} (${e.count})`).join(", ")}</p>}
      {m.tips.map((t) => (
        <div key={t.key} className="mt-3 rounded-2xl bg-teal-soft p-3 text-sm">
          <p className="flex items-start gap-2"><Lightbulb aria-hidden="true" size={16} className="mt-0.5 shrink-0 text-teal-strong" /><span>{t.saw}</span></p>
          <p className="mt-1 pl-6 font-semibold">{t.try}</p>
        </div>))}
    </>
  );
}

/** "How you answer" on the learner's Progress page. */
export function MannerCard({ o }: { o: string }) {
  const q = useQuery(`manner:${o}`, () => call<Manner>("GET", `/api/v1/me/manner?offering_id=${o}`));
  if (!q.data) return null;
  return (
    <section aria-label="How you answer" className="rounded-3xl border border-line bg-surface p-5">
      <h2 className="font-bold">How you answer</h2>
      <p className="text-sm text-muted">From your practice and quiz answers. Only you see this; it never changes a mark.</p>
      <MannerView m={q.data} />
    </section>
  );
}

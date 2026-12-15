"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { type ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type Crit = { id: string; text: string; max: number; levels?: string[] };
type Row = { id: string; learner: string; topic: string; level: number; level_name: string; question: string; answer: string; solution: string;
  criteria: Crit[]; marking: { total: number; out_of: number; note: string } | null; created_at: string };

function Marker({ r, onSaved }: { r: Row; onSaved: () => void }) {
  const [scores, setScores] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const outOf = r.criteria.reduce((t, c) => t + Number(c.max), 0);
  const total = r.criteria.reduce((t, c) => t + (Number(scores[c.id]) || 0), 0);
  const save = async () => {
    setErr(undefined);
    try {
      await call("PUT", `/api/v1/faculty/responses/${r.id}/mark`, { criteria: r.criteria.map((c) => ({ id: c.id, score: Number(scores[c.id]) || 0 })), note });
      onSaved();
    } catch (e) { setErr(e as ApiErr); }
  };
  return (
    <Card>
      <p className="text-sm text-muted">{r.learner}, {ist(r.created_at)}</p>
      <h2 className="font-bold">{r.topic}: Level {r.level} ({r.level_name})</h2>
      <p className="mt-2 whitespace-pre-wrap">{r.question}</p>
      <p className="mt-3 text-sm font-semibold">Answer</p>
      <p className="mt-1 whitespace-pre-wrap rounded-xl bg-canvas p-3">{r.answer}</p>
      {r.solution && <details className="mt-3 text-sm"><summary className="cursor-pointer font-semibold">Model solution from the course page</summary><p className="mt-1 whitespace-pre-wrap">{r.solution}</p></details>}
      {r.marking ? <p className="mt-3"><Badge tone="teal">Marked {r.marking.total} of {r.marking.out_of}</Badge> {r.marking.note}</p> : (
        <div className="mt-4 space-y-3">
          {r.criteria.map((c) => (
            <div key={c.id} className="grid gap-2 sm:grid-cols-[1fr_7rem] sm:items-start">
              <label htmlFor={`${r.id}-${c.id}`} className="text-sm"><span className="font-semibold">{c.text}</span>
                {c.levels && <span className="mt-0.5 block text-xs text-muted">Excellent: {c.levels[0]}. Good: {c.levels[1]}. Needs work: {c.levels[2]}.</span>}</label>
              <input id={`${r.id}-${c.id}`} inputMode="decimal" className={inputCls} placeholder={`of ${c.max}`} value={scores[c.id] ?? ""}
                onChange={(e) => setScores({ ...scores, [c.id]: e.target.value })} />
            </div>
          ))}
          <label className="block text-sm"><span className="font-semibold">Note to the student (optional)</span>
            <textarea rows={2} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          {err && <ErrorState error={err} />}
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={save}>Save mark: {total} of {outOf}</Button>
            <span className="text-sm text-muted">{total >= 0.6 * outOf ? "The level passes (60% or more)." : "Below 60%: the student is sent to revise."}</span>
          </div>
        </div>
      )}
    </Card>
  );
}

export default function WrittenAnswersPage() {
  const offs = useQuery("faculty-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const [marked, setMarked] = useState(false);
  const off = pick ?? offs.data?.[0]?.id;
  const rows = useQuery(off ? `written:${off}:${marked}` : null, () => call<Row[]>("GET", `/api/v1/faculty/offerings/${off}/written-answers?marked=${marked}`));
  return (
    <AdminShell>
      <PageHeader eyebrow="Topic exams" title="Written answers to mark">
        <p className="max-w-2xl text-muted">Answers at the higher levels of a topic exam are written. Score them with the course page rubric; the student&apos;s exam continues once you save.</p>
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        {offs.data && offs.data.length > 1 && <select aria-label="Class" className="rounded-xl border border-line bg-white px-3 py-2" value={off} onChange={(e) => setPick(e.target.value)}>
          {offs.data.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}</select>}
        <div role="group" aria-label="Show" className="flex rounded-xl border border-line bg-white p-0.5 text-sm">
          {([[false, "Waiting"], [true, "Marked"]] as const).map(([v, l]) => <button key={l} aria-pressed={marked === v} onClick={() => setMarked(v)}
            className={`rounded-lg px-3 py-1 font-semibold ${marked === v ? "bg-ink text-white" : ""}`}>{l}</button>)}</div>
      </div>
      {offs.error ? <ErrorState error={offs.error} onRetry={offs.reload} /> : rows.error ? <ErrorState error={rows.error} onRetry={rows.reload} />
        : !rows.data ? <Loading /> : rows.data.length === 0 ? <Empty title={marked ? "Nothing marked yet" : "Nothing waiting"}>Written answers from topic exams appear here.</Empty>
          : <div className="space-y-4">{rows.data.map((r) => <Marker key={r.id} r={r} onSaved={rows.reload} />)}</div>}
    </AdminShell>
  );
}

"use client";
import { ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { type Criterion, RunResult, type Sub } from "@/components/work";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type QRow = { id: string; assignment: string; kind: string; learner: string; revision: number; status: string; submitted_at: string | null };
type Staff = Sub & { learner: { name: string }; assignment: { title: string; kind: string; brief: string; criteria: Criterion[]; viva: boolean }; suggested: Record<string, number>; earlier: Sub[] };
type Ann = { criterion: string | null; quote: string; comment: string };

function Grader({ s, onSaved }: { s: Staff; onSaved: () => void }) {
  const crit = s.assignment.criteria;
  const g = s.grade;
  const [scores, setScores] = useState<Record<string, { score: string; comment: string }>>(() => Object.fromEntries(crit.map((c) => {
    const had = g?.criteria.find((x) => x.id === c.id);
    return [c.id, { score: String(had?.score ?? s.suggested[c.id] ?? ""), comment: had?.comment ?? "" }];
  })));
  const [anns, setAnns] = useState<Ann[]>(g?.annotations ?? []);
  const [feedback, setFeedback] = useState(g?.feedback ?? "");
  const [release, setRelease] = useState(g?.status === "released");
  const [revise, setRevise] = useState(false);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState<string>();
  const total = crit.reduce((t, c) => t + (Number(scores[c.id]?.score) || 0), 0);
  const save = async () => {
    setErr(undefined); setMsg(undefined);
    try {
      await call("PUT", `/api/v1/faculty/submissions/${s.id}/grade`, { criteria: crit.map((c) => ({ id: c.id, score: Number(scores[c.id].score) || 0, comment: scores[c.id].comment })),
        annotations: anns.filter((a) => a.comment.trim()), feedback, release, allow_revision: revise, reason: reason || null });
      setMsg(release ? "Saved and released to the learner." : "Draft saved. The learner cannot see it yet."); onSaved();
    } catch (e) { setErr(e as ApiErr); }
  };
  return (
    <Card aria-label="Grade">
      <h3 className="font-bold">Grade · {total} / {crit.reduce((t, c) => t + c.max, 0)}</h3>
      <div className="mt-2 space-y-3">{crit.map((c) => (
        <fieldset key={c.id} className="rounded-lg border border-line p-2"><legend className="px-1 text-sm font-semibold">{c.text}</legend>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label>Score <input type="number" min={0} max={c.max} step={0.5} className={`${inputCls} inline w-20`} value={scores[c.id].score}
              onChange={(e) => setScores({ ...scores, [c.id]: { ...scores[c.id], score: e.target.value } })} /> / {c.max}</label>
            {s.suggested[c.id] !== undefined && <Badge>Checks suggest {s.suggested[c.id]}</Badge>}
          </div>
          <label className="sr-only" htmlFor={`c-${c.id}`}>Comment on {c.text}</label>
          <input id={`c-${c.id}`} className={`${inputCls} mt-1`} placeholder="Comment for the learner" value={scores[c.id].comment} onChange={(e) => setScores({ ...scores, [c.id]: { ...scores[c.id], comment: e.target.value } })} />
        </fieldset>))}</div>
      <div className="mt-3"><p className="text-sm font-semibold">Notes on the work</p>
        {anns.map((a, i) => (
          <div key={i} className="mt-1 grid gap-1 sm:grid-cols-[140px_1fr_1fr_auto]">
            <select aria-label="Criterion" className={inputCls} value={a.criterion ?? ""} onChange={(e) => setAnns(anns.map((x, j) => j === i ? { ...x, criterion: e.target.value || null } : x))}>
              <option value="">General</option>{crit.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}</select>
            <input aria-label="Quoted text" className={inputCls} placeholder="Quote from the work" value={a.quote} onChange={(e) => setAnns(anns.map((x, j) => j === i ? { ...x, quote: e.target.value } : x))} />
            <input aria-label="Note" className={inputCls} placeholder="Your note" value={a.comment} onChange={(e) => setAnns(anns.map((x, j) => j === i ? { ...x, comment: e.target.value } : x))} />
            <Button size="sm" variant="ghost" onClick={() => setAnns(anns.filter((_, j) => j !== i))}>Remove</Button>
          </div>))}
        <Button size="sm" className="mt-1" onClick={() => setAnns([...anns, { criterion: null, quote: "", comment: "" }])}>Add a note</Button></div>
      <label className="mt-3 block text-sm font-semibold" htmlFor="fb">Overall feedback</label>
      <textarea id="fb" className={`${inputCls} mt-1 min-h-20`} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      <div className="mt-2 space-y-1 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={release} disabled={g?.status === "released"} onChange={(e) => setRelease(e.target.checked)} /> Release to the learner</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={revise} onChange={(e) => setRevise(e.target.checked)} /> Allow a revision</label>
        {g?.status === "released" && <label className="block">Reason for changing a released grade<input className={`${inputCls} mt-1`} value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
      </div>
      <Button className="mt-3" variant="primary" onClick={save}>Save grade</Button>
      {msg && <p className="mt-2 text-sm" role="status">{msg}</p>}
      {err && <ErrorState error={err} />}
    </Card>
  );
}

function Detail({ id, onSaved }: { id: string; onSaved: () => void }) {
  const q = useQuery(`fsub:${id}`, () => call<Staff>("GET", `/api/v1/faculty/submissions/${id}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const s = q.data!;
  return (
    <div className="space-y-4">
      <Card>
        <p className="text-xs text-muted">{s.learner.name} · revision {s.revision} · submitted {s.submitted_at && ist(s.submitted_at)}</p>
        <h2 className="text-lg font-bold">{s.assignment.title}</h2>
        {s.assignment.viva && <p className="text-xs text-muted">Viva required for this work.</p>}
        {s.text && <p className="mt-2 whitespace-pre-wrap rounded-lg bg-canvas p-3 text-sm">{s.text}</p>}
        {!!s.files.length && <ul className="mt-2 text-sm">{s.files.map((f) => <li key={f.id}><a className="text-teal underline" href={`/api/v1/submissions/${s.id}/files/${f.id}`}>{f.name}</a></li>)}</ul>}
        {s.runs.filter((r) => r.final).map((r) => <div key={r.id} className="mt-3"><p className="text-sm font-semibold">Task {r.task_id}</p><pre className="overflow-x-auto rounded-lg bg-canvas p-2 text-xs">{r.query}</pre><RunResult r={r} /></div>)}
        {s.ai_feedback && <p className="mt-2 text-xs text-muted">The learner asked for advisory AI suggestions on a draft. They are not part of the grade.</p>}
      </Card>
      <Grader key={s.grade?.updated_at ?? "new"} s={s} onSaved={() => { q.reload(); onSaved(); }} />
    </div>
  );
}

type VRow = { id: string; learner: string; assignment: string; status: string; turns: number; audio_seconds: number; at: string };
type VTurn = { id: string; n: number; level: string; prompt_kind: string; prompt: string; answer: string | null; auto_correct: boolean | null; confidence: number | null; corrected: boolean };

function VivaReview({ id, onSaved }: { id: string; onSaved: () => void }) {
  const q = useQuery(`fviva:${id}`, () => call<{ status: string; learner: string; turns: VTurn[]; result: { marks?: number; total?: number } | null }>("GET", `/api/v1/faculty/viva/${id}`));
  const [marks, setMarks] = useState<Record<string, boolean>>({});
  const [note, setNote] = useState("");
  const [err, setErr] = useState<ApiErr>();
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const v = q.data!;
  const done = v.status === "approved";
  return (
    <div className="space-y-2">
      <p className="text-sm">{v.learner} · {done ? `approved: ${v.result?.marks} / ${v.result?.total}` : "waiting for your review — nothing counts until you approve"}</p>
      <ol className="space-y-2">{v.turns.map((t) => (
        <li key={t.id} className="rounded-lg border border-line p-2 text-sm"><p className="text-xs text-muted">{t.level}{t.prompt_kind === "follow_up" ? " · follow-up" : ""}{t.confidence !== null ? ` · transcript confidence ${Math.round(t.confidence * 100)}%` : " · typed"}{t.corrected ? " · corrected by learner" : ""}</p>
          <p className="text-muted">{t.prompt}</p><p>{t.answer || <i>Skipped</i>}</p>
          <label className="mt-1 flex items-center gap-2 text-xs"><input type="checkbox" disabled={done} checked={marks[t.id] ?? !!t.auto_correct} onChange={(e) => setMarks({ ...marks, [t.id]: e.target.checked })} />
            Covers the key ideas {t.auto_correct !== null && <span className="text-muted">(word check: {t.auto_correct ? "yes" : "no"})</span>}</label></li>))}</ol>
      {!done && <form className="space-y-2" onSubmit={async (e) => { e.preventDefault(); setErr(undefined);
        try { await call("POST", `/api/v1/faculty/viva/${id}/approve`, { turns: Object.entries(marks).map(([tid, correct]) => ({ id: tid, correct })), note }); q.reload(); onSaved(); } catch (x) { setErr(x as ApiErr); } }}>
        <label className="block text-sm">Note to the learner<textarea rows={2} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <Button variant="primary">Approve viva</Button></form>}
      {err && <ErrorState error={err} />}
    </div>
  );
}

function Vivas({ o }: { o: string }) {
  const q = useQuery(`fvivas:${o}`, () => call<VRow[]>("GET", `/api/v1/faculty/viva?offering_id=${o}`));
  const [sel, setSel] = useState<string>();
  if (q.loading || !q.data?.length) return null;
  return (
    <Card aria-label="Vivas" className="mt-4"><h2 className="font-bold">Vivas</h2>
      <div className="mt-2 grid gap-4 lg:grid-cols-[300px_1fr]">
        <ul className="space-y-1">{q.data.map((r) => (<li key={r.id}><button aria-current={sel === r.id} onClick={() => setSel(r.id)} className={`w-full rounded-lg p-2 text-left text-sm hover:bg-canvas ${sel === r.id ? "bg-canvas font-semibold" : ""}`}>
          {r.learner} · {r.assignment} <Badge>{r.status === "approved" ? "Approved" : "To review"}</Badge><span className="block text-xs font-normal text-muted">{r.turns} answers · {ist(r.at)}</span></button></li>))}</ul>
        {sel ? <VivaReview key={sel} id={sel} onSaved={q.reload} /> : <p className="text-sm text-muted">Choose a viva.</p>}
      </div>
    </Card>
  );
}

export default function Page() {
  const offs = useQuery("faculty-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const [status, setStatus] = useState("submitted");
  const [sel, setSel] = useState<string>();
  const o = pick ?? offs.data?.[0]?.id;
  const queue = useQuery(o ? `grading:${o}:${status}` : null, () => call<QRow[]>("GET", `/api/v1/faculty/grading?offering_id=${o}&status=${status}`));
  return (
    <AdminShell>
      <PageHeader eyebrow="Teaching" title="Grading" lead="Mark submitted coursework against its rubric. Marks are yours; nothing is marked automatically.">
        <div className="flex gap-2">
          {(offs.data?.length ?? 0) > 1 && <select aria-label="Offering" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>{offs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
          <select aria-label="Show" className="rounded-lg border border-line bg-white px-2 py-1" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="submitted">To grade</option><option value="returned">Returned</option><option value="graded">Graded</option><option value="">All</option></select>
        </div>
      </PageHeader>
      {offs.loading || queue.loading ? <Loading /> : !o ? <Empty title="No offerings" /> : queue.error ? <ErrorState error={queue.error} /> : (
        !queue.data!.length ? <Empty icon={ClipboardCheck} title={status === "submitted" ? "Nothing to grade" : "No submissions here"}>Submitted assignments and labs appear here. You mark them against the rubric and return them with feedback.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <Card aria-label="Queue" className="rounded-3xl"><ul className="space-y-1">{queue.data!.map((r) => (
            <li key={r.id}><button aria-current={sel === r.id} onClick={() => setSel(r.id)} className={`w-full rounded-xl p-2.5 text-left text-sm hover:bg-canvas ${sel === r.id ? "bg-teal-soft font-semibold" : ""}`}>
              {r.learner} · {r.assignment}<span className="block text-xs font-normal text-muted">rev {r.revision} · {r.submitted_at && ist(r.submitted_at)}</span></button></li>))}</ul></Card>
          {sel ? <Detail key={sel} id={sel} onSaved={queue.reload} /> : <p className="grid place-items-center rounded-3xl border border-dashed border-line p-8 text-muted">Choose a submission on the left to mark it.</p>}
        </div>
      ))}
      {o && <Vivas o={o} />}
    </AdminShell>
  );
}

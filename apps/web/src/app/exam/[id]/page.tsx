"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Capture, ProctorBanner, type Proctoring } from "@/components/proctor";
import type { QuestionView } from "@/components/question";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, Dialog, ErrorState, inputCls, Loading } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { ACTION_TEXT, reason } from "@/lib/reasons";
import { Figure } from "@/components/lesson-view";
import { M } from "@/components/math";

type Q = QuestionView & { marks: number | null; saved: { value: unknown } | null; explanation: string | null };
type ItemResult = { item_id: string; node: string; answered: boolean; correct: boolean | null; marks: number; out_of: number; repeat?: boolean; hints?: number; solution?: string | null; your_answer?: { value: unknown } };
type Result = { marks?: number; total?: number; percent?: number; xp?: number; pending_marks?: number; items?: ItemResult[]; repeats?: number; released?: boolean; message?: string;
  evaluation?: { nodes: { node: string; action: string; reason: string; target: string }[] } };
type Session = { id: string; kind: "set" | "exam"; status: string; blueprint: { id: string; title: string; kind: string; controlled: boolean }; offering_id: string;
  remaining_s: number | null; deadline: string | null; questions?: Q[]; result?: Result; flagged: string[]; auto_submitted?: boolean; accommodations?: { extra_time_pct?: number }; proctoring?: Proctoring };

function Input({ q, value, onChange }: { q: Q; value: unknown; onChange: (v: unknown) => void }) {
  const id = `q-${q.id}`;
  if (q.stem.options) {
    const sel = (Array.isArray(value) ? value : []) as number[];
    return (
      <fieldset className="space-y-2"><legend className="sr-only">Options</legend>
        {q.stem.options.map((o, i) => {
          const on = sel.includes(i);
          return (
            <label key={i} className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border-2 px-3 py-2 ${on ? "border-teal bg-teal/5" : "border-line bg-white"}`}>
              <input type={q.type === "multi" ? "checkbox" : "radio"} name={id} checked={on}
                onChange={(e) => onChange(q.type === "multi" ? (e.target.checked ? [...sel, i] : sel.filter((x) => x !== i)) : [i])} />
              <span><M t={o} /></span>
            </label>
          );
        })}
      </fieldset>
    );
  }
  const text = typeof value === "string" ? value : "";
  if (q.type === "numeric") return <input aria-label="Your answer" inputMode="decimal" className={`${inputCls} max-w-xs`} value={text} onChange={(e) => onChange(e.target.value)} />;
  return <textarea aria-label="Your answer" rows={q.type === "coding" ? 7 : 5} spellCheck={q.type !== "coding"} className={`${inputCls} ${q.type === "coding" ? "font-mono text-sm" : ""}`}
    placeholder={q.type === "coding" ? "select …" : ""} value={text} onChange={(e) => onChange(e.target.value)} />;
}

function Timer({ until, onZero }: { until: number; onZero: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const h = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(h); }, []);
  const left = Math.max(0, Math.round((until - now) / 1000));
  const fired = useRef(false);
  useEffect(() => { if (left === 0 && !fired.current) { fired.current = true; onZero(); } }, [left, onZero]);
  const m = Math.floor(left / 60), s = left % 60;
  return <span role="timer" aria-live={left <= 60 ? "assertive" : "off"} className={`font-mono text-lg font-bold ${left <= 300 ? "text-red-700" : ""}`}>{m}:{String(s).padStart(2, "0")}</span>;
}

function Runner({ s, onDone }: { s: Session; onDone: (s: Session) => void }) {
  const qs = s.questions!;
  const [i, setI] = useState(0);
  const [vals, setVals] = useState<Record<string, unknown>>(() => Object.fromEntries(qs.map((q) => [q.id, q.saved?.value])));
  const [expl, setExpl] = useState<Record<string, string>>(() => Object.fromEntries(qs.map((q) => [q.id, q.explanation ?? ""])));
  const [flagged, setFlagged] = useState<string[]>(s.flagged);
  const [hints, setHints] = useState<Record<string, string>>({});
  const [save, setSave] = useState<{ state: "idle" | "saving" | "saved" | "error"; at?: string }>({ state: "idle" });
  const [until, setUntil] = useState(() => (s.remaining_s === null ? null : Date.now() + s.remaining_s * 1000));
  const [confirm, setConfirm] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [big, setBig] = useState(false);
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});
  const pending = useRef<Record<string, Record<string, unknown>>>({});  // answers typed but not yet sent
  const seen = useRef(0);
  const q = qs[i];

  const persist = useCallback(async (id: string, body: Record<string, unknown>) => {
    setSave({ state: "saving" });
    const spent = seen.current ? Date.now() - seen.current : 0; seen.current = Date.now();
    try {
      const r = await call<{ saved_at: string; remaining_s: number | null }>("PUT", `/api/v1/sessions/${s.id}/answers`, { item_id: id, time_ms: Math.min(spent, 3_600_000), ...body });
      setSave({ state: "saved", at: r.saved_at });
      if (r.remaining_s !== null) setUntil(Date.now() + r.remaining_s * 1000);  // resync with server time
    } catch (e) {
      const x = e as ApiErr;
      if (x.code === "time_up" || x.code === "session_closed") onDone(await call<Session>("GET", `/api/v1/sessions/${s.id}`));
      else setSave({ state: "error" });
    }
  }, [s.id, onDone]);

  const later = (id: string, body: Record<string, unknown>, ms: number) => {
    clearTimeout(timers.current[id]);
    pending.current[id] = body;
    timers.current[id] = setTimeout(() => { delete pending.current[id]; persist(id, body); }, ms);
  };
  const submit = useCallback(async () => {
    const waiting = Object.entries(pending.current);  // save the last answers before submitting, so a quick Submit never loses one
    pending.current = {};
    waiting.forEach(([id]) => clearTimeout(timers.current[id]));
    await Promise.all(waiting.map(([id, body]) => persist(id, body)));
    try { onDone(await call<Session>("POST", `/api/v1/sessions/${s.id}/submit`)); } catch (e) { setErr(e as ApiErr); }
  }, [s.id, onDone, persist]);
  const change = (id: string, v: unknown) => {
    setVals((x) => ({ ...x, [id]: v }));
    later(id, { answer: { value: v }, explanation: expl[id] || null }, 700);
  };
  const changeExpl = (id: string, t: string) => {
    setExpl((x) => ({ ...x, [id]: t }));
    if (vals[id] !== undefined) later(id, { answer: { value: vals[id] }, explanation: t }, 900);
    else clearTimeout(timers.current[id]);
  };
  const flag = (id: string) => {
    const on = !flagged.includes(id);
    setFlagged(on ? [...flagged, id] : flagged.filter((x) => x !== id));
    if (vals[id] !== undefined) persist(id, { answer: { value: vals[id] }, flagged: on });
  };

  useEffect(() => {  // active time and breaks: study evidence, never a penalty
    let visibleSince = Date.now();
    const post = (type: string, active_ms = 0) => call("POST", `/api/v1/sessions/${s.id}/events`, { type, active_ms: Math.min(active_ms, 600_000) }).catch(() => {});
    const vis = () => {
      if (document.hidden) { post("blur", Date.now() - visibleSince); }
      else { visibleSince = Date.now(); post("focus"); }
    };
    const beat = setInterval(() => { if (!document.hidden) { post("heartbeat", Date.now() - visibleSince); visibleSince = Date.now(); } }, 30_000);
    document.addEventListener("visibilitychange", vis);
    return () => { document.removeEventListener("visibilitychange", vis); clearInterval(beat); };
  }, [s.id]);

  const answered = qs.filter((x) => vals[x.id] !== undefined && vals[x.id] !== "" && !(Array.isArray(vals[x.id]) && !(vals[x.id] as unknown[]).length)).length;
  const getHint = async () => {
    try { const r = await call<{ hint: string }>("POST", `/api/v1/sessions/${s.id}/events`, { type: "hint", item_id: q.id }); setHints((h) => ({ ...h, [q.id]: r.hint })); }
    catch (e) { setErr(e as ApiErr); }
  };

  return (
    <div className={big ? "text-lg" : ""}>
      <div className="sticky top-0 z-10 -mx-4 mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-line bg-canvas/95 px-4 py-2 backdrop-blur">
        <div><p className="font-bold">{s.blueprint.title}</p><p className="text-xs text-muted">{answered} of {qs.length} answered ·{" "}
          <span aria-live="polite">{save.state === "saving" ? "Saving…" : save.state === "saved" ? "All changes saved" : save.state === "error" ? "Not saved — check your connection" : "Answers save as you go"}</span></p></div>
        <div className="flex items-center gap-3">
          <Button size="sm" variant="ghost" aria-pressed={big} onClick={() => setBig(!big)}>{big ? "Normal text" : "Larger text"}</Button>
          {until !== null && <Timer until={until} onZero={submit} />}
          <Button size="sm" variant="primary" onClick={() => setConfirm(true)}>Submit</Button>
        </div>
      </div>
      {s.proctoring && <div className="mb-3"><ProctorBanner p={s.proctoring} /></div>}
      {s.proctoring?.client && <Capture sessionId={s.id} p={s.proctoring} />}
      <nav aria-label="Questions" className="mb-4 flex flex-wrap gap-2">
        {qs.map((x, n) => {
          const done = vals[x.id] !== undefined && vals[x.id] !== "";
          return <button key={x.id} aria-current={n === i ? "step" : undefined} aria-label={`Question ${n + 1}${done ? ", answered" : ""}${flagged.includes(x.id) ? ", flagged" : ""}`}
            onClick={() => setI(n)} className={`relative size-10 rounded-lg border-2 text-sm font-semibold ${n === i ? "border-teal" : "border-line"} ${done ? "bg-teal/10" : "bg-white"}`}>
            {n + 1}{flagged.includes(x.id) && <span aria-hidden className="absolute -right-1 -top-1 text-xs">⚑</span>}</button>;
        })}
      </nav>
      <Card aria-label={`Question ${i + 1}`}>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          <span>Question {i + 1} of {qs.length}{q.marks ? ` · ${q.marks} mark${q.marks === 1 ? "" : "s"}` : ""}</span>
          <label className="flex items-center gap-1"><input type="checkbox" checked={flagged.includes(q.id)} onChange={() => flag(q.id)} /> Flag to review</label>
        </div>
        <p className="whitespace-pre-wrap text-lg font-medium"><M t={q.stem.text} /></p>
        {q.stem.media?.map((m, k) => <Figure key={k} src={m.src} caption={m.alt} />)}
        {q.stem.schema && <p className="my-2 rounded-lg bg-canvas px-3 py-2 font-mono text-sm">Tables: {q.stem.schema}</p>}
        <div className="mt-3"><Input key={q.id} q={q} value={vals[q.id]} onChange={(v) => change(q.id, v)} /></div>
        <label className="mt-3 block text-sm font-semibold" htmlFor={`ex-${q.id}`}>Explain your reasoning <span className="font-normal text-muted">(optional)</span></label>
        <textarea id={`ex-${q.id}`} rows={2} className={`${inputCls} mt-1`} value={expl[q.id]} maxLength={2000} onChange={(e) => changeExpl(q.id, e.target.value)} />
        {s.kind === "set" && <div className="mt-3">{hints[q.id] ? <p className="rounded-lg bg-canvas p-2 text-sm">Hint: {hints[q.id]}</p>
          : <Button size="sm" variant="ghost" onClick={getHint}>Show a hint</Button>}</div>}
        <div className="mt-4 flex justify-between">
          <Button disabled={i === 0} onClick={() => setI(i - 1)}>← Previous</Button>
          {i < qs.length - 1 ? <Button variant="primary" onClick={() => setI(i + 1)}>Next →</Button> : <Button variant="primary" onClick={() => setConfirm(true)}>Review and submit</Button>}
        </div>
      </Card>
      {err && <ErrorState error={err} />}
      <Dialog open={confirm} onClose={() => setConfirm(false)} title="Submit your answers?">
        <div className="space-y-3 text-sm">
          <p>{answered} of {qs.length} answered{flagged.length ? `, ${flagged.length} flagged to review` : ""}.{answered < qs.length && " Unanswered questions score zero."}</p>
          <p>{s.kind === "exam" ? "You cannot change answers after submitting." : "You can try this set again afterwards."}</p>
          <div className="flex justify-end gap-2"><Button onClick={() => setConfirm(false)}>Keep working</Button><Button variant="primary" onClick={submit}>Submit</Button></div>
        </div>
      </Dialog>
    </div>
  );
}

function ResultView({ s }: { s: Session }) {
  const router = useRouter();
  const r = s.result ?? {};
  const [busy, setBusy] = useState(false);
  if (r.released === false) {
    return <Card><h2 className="text-xl font-bold">Submitted</h2><p className="mt-1">{r.message}</p>
      {s.auto_submitted && <p className="mt-1 text-sm text-muted">Time ran out, so your saved answers were submitted.</p>}
      <Link className="mt-3 inline-block text-teal underline" href={`/practice?offering=${s.offering_id}`}>Back to practice</Link></Card>;
  }
  const again = async () => {
    setBusy(true);
    const n = await call<{ id: string }>("POST", "/api/v1/sessions", { offering_id: s.offering_id, blueprint_id: s.blueprint.id });
    router.push(`/exam/${n.id}`);
  };
  return (
    <div className="space-y-4">
      <Card>
        <p className="text-xs font-bold uppercase text-teal">{s.blueprint.title}</p>
        <p className="mt-1 flex flex-wrap items-center gap-3 text-3xl font-bold">{r.percent}%
          {r.xp !== undefined && <span className="rounded-full bg-marker px-3 py-1 text-base font-bold text-ink motion-safe:animate-[rise_500ms_ease-out_both]">{r.xp ? `+${r.xp} XP` : "No new XP: these were answered before"}</span>}</p>
        <p className="text-sm text-muted">{r.marks} of {r.total} marks{r.pending_marks ? ` · ${r.pending_marks} awaiting your teacher's marking` : ""}{s.auto_submitted ? " · submitted when time ran out" : ""}</p>
        {!!r.repeats && <p className="mt-2 rounded-lg bg-canvas p-2 text-sm">{r.repeats} question(s) were exactly ones you had answered before. They still score here, but do not count as new evidence of learning.</p>}
        {s.kind === "set" && s.blueprint.kind === "readiness" && <div className="mt-3 flex gap-2">
          <Link className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong" href={`/learn?offering=${s.offering_id}`}>See what to study first</Link></div>}
        {s.kind === "set" && s.blueprint.kind !== "readiness" && (() => { const quiz = s.blueprint.kind === "topic" || s.blueprint.kind === "module"; return <div className="mt-3 flex gap-2">
          <Button variant="primary" disabled={busy} onClick={again}>{quiz ? "Try the quiz again" : "Try another set"}</Button>
          <Link className="inline-flex min-h-11 items-center rounded-xl border border-line px-4 font-semibold" href={`/${quiz ? "quizzes" : "practice"}?offering=${s.offering_id}`}>{quiz ? "Back to quizzes" : "Back to practice"}</Link></div>; })()}
      </Card>
      {!!r.evaluation?.nodes.length && <Card aria-label="What next"><h2 className="font-bold">What next</h2><ul className="mt-2 space-y-2 text-sm">{r.evaluation.nodes.map((n) => (
        <li key={n.node}><b>{ACTION_TEXT[n.action] ?? n.action}</b> · {reason(n.reason)} <Link className="text-teal underline" href={`/study/${s.offering_id}?node=${n.target}`}>open</Link></li>))}</ul></Card>}
      {r.items && <Card aria-label="Question by question"><h2 className="font-bold">Question by question</h2><ol className="mt-2 divide-y divide-line">{r.items.map((it, n) => (
        <li key={it.item_id} className="py-3 text-sm">
          <p className="flex flex-wrap items-center gap-2"><b>Q{n + 1}</b>
            <Badge tone={it.correct === null ? "lavender" : it.correct ? "teal" : "warn"}>{!it.answered ? "Not answered" : it.correct === null ? "Teacher marks this" : it.correct ? "Right" : "Not yet"}</Badge>
            <span className="text-muted">{it.marks}/{it.out_of}{it.hints ? ` · ${it.hints} hint(s)` : ""}{it.repeat ? " · seen before" : ""}</span></p>
          {it.solution && <p className="mt-1 whitespace-pre-wrap rounded-lg bg-canvas p-2">Worked solution: {it.solution}</p>}
        </li>))}</ol></Card>}
    </div>
  );
}

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery(`session:${id}`, () => call<Session>("GET", `/api/v1/sessions/${id}`));
  const [done, setDone] = useState<Session>();
  const s = done ?? q.data;
  return (
    <StudentShell>
      {q.loading && !s ? <Loading /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : s!.status === "in_progress" ? <Runner s={s!} onDone={setDone} /> : <ResultView s={s!} />}
    </StudentShell>
  );
}

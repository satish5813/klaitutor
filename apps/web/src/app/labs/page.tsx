"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";
import { FlaskConical } from "lucide-react";
import { CourseworkTabs } from "@/components/coursework-tabs";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, DemoLabel, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { type Criterion, GradeView, RunResult, type RunData, STATUS_TEXT, type Sub } from "@/components/work";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Task = { id: string; prompt: string; schema: string | null; groups: { id: string; label: string; visible: boolean; setup?: string }[] };
type Runner = { available: boolean; reason: string | null };
type Lab = { id: string; title: string; brief: string; criteria: Criterion[]; tasks: Task[]; runner: Runner; submissions: Sub[]; can_revise: boolean; is_demo: boolean; settings: { viva?: boolean } };
type Enr = { offering_id: string };

function TaskPanel({ o, lab, t, initial, last, editable, onSaved }: { o: string; lab: Lab; t: Task; initial: string; last?: RunData; editable: boolean; onSaved: () => void }) {
  const [q, setQ] = useState(initial);
  const [res, setRes] = useState<RunData | undefined>(last);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const run = async () => {
    setBusy(true); setErr(undefined);
    try { setRes(await call<RunData>("POST", `/api/v1/assignments/${lab.id}/runs`, { offering_id: o, task_id: t.id, query: q })); onSaved(); }
    catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  const visible = t.groups.find((g) => g.visible);
  return (
    <Card aria-label={`Task ${t.id}`}>
      <p className="font-semibold">{t.prompt}</p>
      {t.schema && <p className="mt-1 rounded-lg bg-canvas px-3 py-2 font-mono text-sm">Tables: {t.schema}</p>}
      {visible?.setup && <details className="mt-2 text-sm"><summary className="cursor-pointer text-teal">See the visible check data</summary>
        <pre className="mt-1 overflow-x-auto rounded-lg bg-canvas p-2 text-xs">{visible.setup}</pre></details>}
      <p className="mt-1 text-xs text-muted">{t.groups.length} checks: {t.groups.filter((g) => g.visible).length} visible, {t.groups.filter((g) => !g.visible).length} hidden (you see only pass or fail).</p>
      <label className="sr-only" htmlFor={`sql-${t.id}`}>Your SQL for this task</label>
      <textarea id={`sql-${t.id}`} rows={6} spellCheck={false} readOnly={!editable} className={`${inputCls} mt-2 font-mono text-sm`} value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="select …" onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && editable && lab.runner.available) run(); }} />
      {editable && <div className="mt-2 flex items-center gap-2"><Button variant="primary" disabled={busy || !q.trim() || !lab.runner.available} aria-busy={busy} onClick={run}>{busy ? "Running…" : "Run checks"}</Button>
        <span className="text-xs text-muted">Ctrl/⌘ + Enter</span></div>}
      {err && <ErrorState error={err} />}
      {res && <div className="mt-3"><RunResult r={res} lessonHref={(n, m) => `/study/${o}/lesson/${n}?format=${m}`} /></div>}
    </Card>
  );
}

function Note({ o, lab, initial, editable }: { o: string; lab: Lab; initial: string; editable: boolean }) {
  const [text, setText] = useState(initial);
  const [state, setState] = useState("");
  const t = useRef<ReturnType<typeof setTimeout>>(undefined);
  return (
    <Card aria-label="Your note">
      <label htmlFor="note" className="font-semibold">Your note</label>
      <p className="text-xs text-muted">Explain why your join keeps (or drops) the rows it does. {state}</p>
      <textarea id="note" rows={3} readOnly={!editable} className={`${inputCls} mt-1`} value={text} maxLength={4000} onChange={(e) => {
        const v = e.target.value; setText(v); clearTimeout(t.current);
        t.current = setTimeout(() => { setState("Saving…"); call("PUT", `/api/v1/assignments/${lab.id}/draft`, { offering_id: o, text: v }).then(() => setState("Saved"), () => setState("Not saved")); }, 800);
      }} />
    </Card>
  );
}

function Workspace({ o, id }: { o: string; id: string }) {
  const q = useQuery(`lab:${o}:${id}`, () => call<Lab>("GET", `/api/v1/assignments/${id}?offering_id=${o}`));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [revising, setRevising] = useState(false);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const lab = q.data!;
  const last = lab.submissions.at(-1);
  const editable = !last || last.status === "draft" || revising;
  const lastRun = (task: string) => last?.runs.find((r) => r.task_id === task);
  const submit = async () => {
    setBusy(true); setErr(undefined);
    try {
      const s = await call<Sub>("PUT", `/api/v1/assignments/${lab.id}/draft`, { offering_id: o });
      await call("POST", `/api/v1/submissions/${s.id}/submit`); setRevising(false); q.reload();
    } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold">{lab.title}</h2>{lab.is_demo && <DemoLabel />}{last && <Badge>{STATUS_TEXT[last.status]}</Badge>}</div>
        <p className="mt-2">{lab.brief}</p>
        {!lab.runner.available && <p role="alert" className="mt-2 rounded-lg bg-amber-50 p-2 text-sm">Running queries is off: {lab.runner.reason} You can still write and save your answers.</p>}
        {lab.settings.viva && <p className="mt-2 text-sm text-muted">A short individual viva follows this lab. <Link className="text-teal underline" href={`/viva?offering=${o}`}>Go to vivas</Link></p>}
      </Card>
      {lab.tasks.map((t) => <TaskPanel key={`${t.id}:${last?.id}`} o={o} lab={lab} t={t} initial={last?.answers[t.id] ?? ""} last={lastRun(t.id)} editable={editable} onSaved={() => {}} />)}
      <Note key={last?.id ?? "new"} o={o} lab={lab} initial={last?.text ?? ""} editable={editable} />
      {editable && <Card><p className="text-sm">Submitting runs every check once more and sends your queries to your teacher.</p>
        <Button className="mt-2" variant="primary" disabled={busy || !lab.runner.available} onClick={submit}>{busy ? "Submitting…" : "Submit lab"}</Button>{err && <ErrorState error={err} />}</Card>}
      {lab.can_revise && !revising && <Button variant="primary" onClick={() => setRevising(true)}>Start a revision</Button>}
      {[...lab.submissions].reverse().filter((s) => s.grade).map((s) => <Card key={s.id}><p className="mb-2 text-xs font-bold uppercase text-teal">Feedback · revision {s.revision}</p><GradeView g={s.grade!} criteria={lab.criteria} /></Card>)}
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const enr = useQuery("enrollments", () => call<Enr[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  const list = useQuery(o ? `labs:${o}` : null, () => call<{ runner: Runner | null; items: { id: string; title: string; status: string; node_ids: string[] }[] }>("GET", `/api/v1/offerings/${o}/assignments?kind=lab`));
  const id = sp.get("id") ?? list.data?.items[0]?.id;
  return (
    <StudentShell wide>
      <PageHeader title="Coursework" lead="Work your teacher sets and marks: assignments, labs and short spoken vivas." />
      <CourseworkTabs current="/labs" o={o} />
      {enr.loading || list.loading ? <Loading /> : !o ? <Empty title="No courses yet" /> : list.error ? <ErrorState error={list.error} /> : !id ? <Empty icon={FlaskConical} title="No labs yet">Labs your teacher opens appear here. You write and run code in the page.</Empty> : (
        <>
          {list.data!.items.length > 1 && <nav aria-label="Labs" className="mb-3 flex flex-wrap gap-2">{list.data!.items.map((l) => (
            <Link key={l.id} aria-current={l.id === id ? "page" : undefined} href={`/labs?offering=${o}&id=${l.id}`} className={`rounded-lg border px-3 py-1 text-sm ${l.id === id ? "border-teal" : "border-line"}`}>{l.title}</Link>))}</nav>}
          <Workspace key={id} o={o} id={id} />
        </>
      )}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

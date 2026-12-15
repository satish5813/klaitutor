"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { ClipboardList } from "lucide-react";
import { CourseworkTabs } from "@/components/coursework-tabs";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, DemoLabel, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { type Criterion, GradeView, STATUS_TEXT, type Sub } from "@/components/work";
import { ApiErr, call, upload } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Row = { id: string; title: string; kind: string; status: string; revision: number; grade: { total: number; out_of: number } | null; is_demo: boolean };
type Detail = { id: string; title: string; kind: string; brief: string; criteria: Criterion[]; settings: { ai_feedback?: boolean; viva?: boolean; file_types?: string[]; max_files?: number; ai_on: boolean };
  max_revisions: number; is_demo: boolean; submissions: Sub[]; can_revise: boolean };
type Enr = { offering_id: string; course_code: string; course_title: string };
const KIND: Record<string, string> = { written: "Written", file: "File", case: "Case", spreadsheet: "Spreadsheet", project: "Project" };

function Editor({ o, d, s, onChange }: { o: string; d: Detail; s: Sub | null; onChange: () => void }) {
  const [text, setText] = useState(s?.text ?? "");
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const [sub, setSub] = useState<Sub | null>(s);
  const t = useRef<ReturnType<typeof setTimeout>>(undefined);
  const save = async (v: string) => {
    setState("saving");
    try { setSub(await call<Sub>("PUT", `/api/v1/assignments/${d.id}/draft`, { offering_id: o, text: v })); setState("saved"); } catch { setState("error"); }
  };
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(undefined);
    try { await fn(); onChange(); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  return (
    <Card aria-label="Your work">
      <div className="flex items-center justify-between"><h2 className="font-bold">Your work{sub && sub.revision > 1 ? ` · revision ${sub.revision}` : ""}</h2>
        <span className="text-xs text-muted" aria-live="polite">{state === "saving" ? "Saving…" : state === "saved" ? "Draft saved" : state === "error" ? "Not saved — check your connection" : `${words} words`}</span></div>
      <label htmlFor="work" className="sr-only">Your answer</label>
      <textarea id="work" className={`${inputCls} mt-2 min-h-56`} value={text} maxLength={20000}
        onChange={(e) => { setText(e.target.value); clearTimeout(t.current); const v = e.target.value; t.current = setTimeout(() => save(v), 800); }} />
      {!!d.settings.file_types?.length && (
        <div className="mt-3">
          <p className="text-sm font-semibold">Files <span className="font-normal text-muted">({d.settings.file_types.join(", ")}, up to {d.settings.max_files ?? 3}, 10 MB each)</span></p>
          <ul className="mt-1 space-y-1 text-sm">{sub?.files.map((f) => (
            <li key={f.id} className="flex items-center gap-2"><a className="text-teal underline" href={`/api/v1/submissions/${sub.id}/files/${f.id}`}>{f.name}</a><span className="text-xs text-muted">{Math.ceil(f.size / 1024)} KB</span>
              <Button size="sm" variant="ghost" onClick={() => act(async () => setSub(await call<Sub>("DELETE", `/api/v1/submissions/${sub.id}/files/${f.id}`)))}>Remove</Button></li>))}</ul>
          <input type="file" aria-label="Attach a file" className="mt-1 text-sm" accept={d.settings.file_types.map((x) => `.${x}`).join(",")} onChange={async (e) => {
            const f = e.target.files?.[0]; e.target.value = "";
            if (!f) return;
            await act(async () => {
              const cur = sub ?? await call<Sub>("PUT", `/api/v1/assignments/${d.id}/draft`, { offering_id: o, text });
              const fd = new FormData(); fd.append("file", f);
              setSub(await upload<Sub>(`/api/v1/submissions/${cur.id}/files`, fd));
            });
          }} />
        </div>
      )}
      {sub?.ai_feedback?.data && (
        <div className="mt-3 rounded-lg border border-dashed border-line p-3 text-sm">
          <p className="font-semibold">Suggestions <Badge tone="warn">Advisory · not a mark</Badge></p>
          {sub.ai_feedback.data.missing_steps.length > 0 && <ul className="mt-1 list-disc pl-5">{sub.ai_feedback.data.missing_steps.map((m, i) => <li key={i}>{m}</li>)}</ul>}
          <p className="mt-1">{sub.ai_feedback.data.coaching_question}</p>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="primary" disabled={busy || (!text.trim() && !sub?.files.length)} onClick={() => act(async () => {
          const cur = await call<Sub>("PUT", `/api/v1/assignments/${d.id}/draft`, { offering_id: o, text });
          await call("POST", `/api/v1/submissions/${cur.id}/submit`);
        })}>Submit to my teacher</Button>
        {d.settings.ai_feedback && <Button disabled={busy || !sub || !d.settings.ai_on} title={d.settings.ai_on ? undefined : "AI services are turned off on this server"}
          onClick={() => act(async () => setSub(await call<Sub>("POST", `/api/v1/submissions/${sub!.id}/ai-feedback`)))}>Get suggestions</Button>}
      </div>
      {d.settings.ai_feedback && !d.settings.ai_on && <p className="mt-1 text-xs text-muted">Suggestions are unavailable: AI services are turned off on this server.</p>}
      {err && <ErrorState error={err} />}
    </Card>
  );
}

function View({ o, id }: { o: string; id: string }) {
  const q = useQuery(`asg:${o}:${id}`, () => call<Detail>("GET", `/api/v1/assignments/${id}?offering_id=${o}`));
  const [revising, setRevising] = useState(false);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  const last = d.submissions.at(-1) ?? null;
  const editing = !last || last.status === "draft" || revising;
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold">{d.title}</h2><Badge>{KIND[d.kind] ?? d.kind}</Badge>{d.is_demo && <DemoLabel />}</div>
        <p className="mt-2 whitespace-pre-wrap">{d.brief}</p>
        {d.criteria.length > 0 && <div className="mt-3"><p className="text-sm font-semibold">How it is marked</p><ul className="mt-1 text-sm">{d.criteria.map((c) => <li key={c.id}>{c.text} <span className="text-muted">({c.max})</span></li>)}</ul></div>}
        {d.settings.viva && <p className="mt-2 text-sm text-muted">A short individual viva follows this work. <Link className="text-teal underline" href={`/viva?offering=${o}`}>Go to vivas</Link></p>}
      </Card>
      {editing ? <Editor key={last?.id ?? "new"} o={o} d={d} s={last?.status === "draft" ? last : null} onChange={() => { setRevising(false); q.reload(); }} />
        : last?.status === "submitted" && <Card><p className="font-semibold">Submitted {last.submitted_at && ist(last.submitted_at)}</p><p className="text-sm text-muted">Your teacher has it. You will see feedback here.</p></Card>}
      {d.can_revise && !revising && <Button variant="primary" onClick={() => setRevising(true)}>Start a revision</Button>}
      {[...d.submissions].reverse().filter((s) => s.grade).map((s) => (
        <Card key={s.id} aria-label={`Feedback on revision ${s.revision}`}><p className="mb-2 text-xs font-bold uppercase text-teal">Feedback · revision {s.revision} · {STATUS_TEXT[s.status]}</p><GradeView g={s.grade!} criteria={d.criteria} /></Card>))}
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const enr = useQuery("enrollments", () => call<Enr[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  const list = useQuery(o ? `asgs:${o}` : null, () => call<{ items: Row[] }>("GET", `/api/v1/offerings/${o}/assignments?kind=work`));
  const id = sp.get("id");
  useEffect(() => { if (!id && list.data?.items.length && window.matchMedia("(min-width: 1024px)").matches) router.replace(`/assignments?offering=${o}&id=${list.data.items[0].id}`); }, [id, list.data, o, router]);
  return (
    <StudentShell wide>
      <PageHeader title="Coursework" lead="Work your teacher sets and marks: assignments, labs and short spoken vivas." />
      <CourseworkTabs current="/assignments" o={o} />
      {enr.loading || list.loading ? <Loading /> : !o ? <Empty title="No courses yet" /> : list.error ? <ErrorState error={list.error} /> : !list.data!.items.length ? <Empty icon={ClipboardList} title="No assignments yet">When your teacher sets one, it appears here with its due date and how it is marked.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
          <Card aria-label="Assignments" className={id ? "hidden lg:block" : ""}><ul className="space-y-1">{list.data!.items.map((a) => (
            <li key={a.id}><Link aria-current={a.id === id ? "page" : undefined} href={`/assignments?offering=${o}&id=${a.id}`} className={`block rounded-lg p-2 text-sm hover:bg-canvas ${a.id === id ? "bg-canvas font-semibold" : ""}`}>
              {a.title}<span className="block text-xs font-normal text-muted">{STATUS_TEXT[a.status] ?? a.status}{a.grade ? ` · ${a.grade.total}/${a.grade.out_of}` : ""}</span></Link></li>))}</ul></Card>
          {id ? <div>{<Link className="mb-2 inline-block text-sm text-teal underline lg:hidden" href={`/assignments?offering=${o}`}>← All assignments</Link>}<View key={id} o={o} id={id} /></div> : <p className="hidden text-muted lg:block">Choose an assignment.</p>}
        </div>
      )}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

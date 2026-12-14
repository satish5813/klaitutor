"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { type Answer, Question, type QuestionView } from "@/components/question";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import { ACTION_TEXT } from "@/lib/reasons";

type Row = { id: string; node: string; name: string; due_at: string; due: boolean; overdue_days: number; stage: number; interval_days: number;
  last: { correct: boolean; hinted: boolean; at: string } | null; question?: QuestionView & { hints_used: number } };
type Due = { due: Row[]; upcoming: Row[]; reminders: number; paused: boolean; note: string; intervals: number[] };
type Done = { correct: boolean; hinted: boolean; solution: string | null; interval_days: number; next_due_at: string; message: string;
  next: { action: string; reason: string; method: string | null } };

function Recall({ o, r, onDone }: { o: string; r: Row; onDone: () => void }) {
  const [hint, setHint] = useState<string>();
  const [res, setRes] = useState<Done>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const send = async (a: Answer) => {
    setBusy(true); setErr(undefined);
    try { setRes(await call<Done>("POST", `/api/v1/review/${r.id}/complete`, { answer: a })); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  return (
    <Card aria-label={`Recall ${r.name}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">{r.name}</h2>
        {r.overdue_days ? <Badge tone="warn">Overdue {r.overdue_days} day{r.overdue_days > 1 ? "s" : ""}</Badge> : <Badge tone="teal">Due today</Badge>}
      </div>
      {res ? (
        <div className="mt-2 space-y-2 text-sm" role="status">
          <p className="font-semibold">{res.correct ? "✓ Correct" : "✗ Not this time"}</p>
          <p>{res.message}</p>
          {!res.correct && res.solution && <p className="text-muted">Key idea: {res.solution}</p>}
          <p className="text-muted">Next review in {res.interval_days} day{res.interval_days > 1 ? "s" : ""} ({ist(res.next_due_at)}).</p>
          {!res.correct && <Link className="text-teal underline" href={`/study/${o}?node=${r.node}`}>{ACTION_TEXT[res.next.action] ?? "Open this concept"} →</Link>}
          <div><Button size="sm" onClick={onDone}>Done</Button></div>
        </div>
      ) : r.question ? (
        <div className="mt-2 space-y-2">
          <p className="text-xs text-muted">Answer from memory if you can. A hint is fine; the review then stays at the same distance.</p>
          <Question q={r.question} onSubmit={send} busy={busy} submitLabel="Check my answer" />
          {hint ? <p className="rounded-lg bg-canvas p-2 text-sm">Hint: {hint}</p>
            : <button className="text-sm text-teal underline" onClick={async () => { try { setHint((await call<{ hint: string }>("POST", `/api/v1/review/${r.id}/hint`)).hint); } catch (e) { setErr(e as ApiErr); } }}>Show a hint</button>}
        </div>
      ) : <p className="mt-2 text-sm text-muted">No recall question is available yet. <Link className="text-teal underline" href={`/study/${o}?node=${r.node}`}>Open the notes</Link>.</p>}
      {err && <ErrorState error={err} />}
    </Card>
  );
}

function Inner() {
  const t = useT();
  const sp = useSearchParams();
  const enr = useQuery("enrollments", () => call<{ offering_id: string }[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  const q = useQuery(o ? `due:${o}` : null, () => call<Due>("GET", `/api/v1/me/due?offering_id=${o}`));
  return (
    <StudentShell>
      <PageHeader eyebrow={t("Revise")} title={t("Revise")} />
      {enr.loading || q.loading ? <Loading /> : !o ? <Empty title="No courses yet" /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : (
        <div className="space-y-4">
          <p className="text-sm text-muted">Short recalls keep what you learned. Remembering without help spaces the next one further out ({q.data!.intervals.join(", ")} days); a miss brings it closer and reopens just that concept. {q.data!.note}</p>
          {q.data!.paused ? <Card><p>Reviews pause while you have a test open.</p></Card>
            : q.data!.due.length ? q.data!.due.map((r) => <Recall key={r.id + r.due_at} o={o} r={r} onDone={q.reload} />)
              : <Empty title="Nothing due right now">Concepts you verify are scheduled here automatically.</Empty>}
          {!!q.data!.upcoming.length && <Card aria-label="Coming up"><h2 className="font-bold">Coming up</h2><ul className="mt-2 divide-y divide-line text-sm">{q.data!.upcoming.map((r) => (
            <li key={r.id} className="flex justify-between gap-2 py-2"><Link className="hover:underline" href={`/study/${o}?node=${r.node}`}>{r.name}</Link>
              <span className="text-muted">{ist(r.due_at)} · every {r.interval_days} day{r.interval_days > 1 ? "s" : ""}{r.last ? ` · last ${r.last.correct ? (r.last.hinted ? "with a hint" : "remembered") : "missed"}` : ""}</span></li>))}</ul></Card>}
        </div>
      )}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

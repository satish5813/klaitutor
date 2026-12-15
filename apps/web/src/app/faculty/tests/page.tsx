"use client";
import { ClipboardList } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AdminShell } from "@/components/shell";
import type { Retake } from "@/components/test-row";
import { Badge, Button, Card, Empty, ErrorState, inlineInputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type T = { id: string; ref?: string; title: string; kind: string; in_progress: number; submitted: number; released: number };
type Row = { user_id: string; name: string; attempts: number; in_progress: boolean; percent: number | null; released: boolean; retake: Retake | null };
type Res = { id: string; title: string; max_attempts: number | null; rule: { pass_percent: number; quiz_percent: number } | null; learners: Row[] };

function Status({ r }: { r: Row }) {
  if (r.in_progress) return <Badge>Taking it now</Badge>;
  const s = r.retake?.state;
  if (!r.released) return <Badge tone="lavender">Waiting for release</Badge>;
  if (s === "passed") return <Badge tone="teal">Passed</Badge>;
  if (s === "ready") return <Badge tone="teal">{r.retake!.unlocked_by_teacher ? "Retake opened by you" : "Prepared · retake open"}</Badge>;
  if (s === "prepare") { const p = r.retake!.prepare; return <Badge tone="warn">Preparing · {p.filter((x) => x.done).length} of {p.length} topics</Badge>; }
  return <Badge>Released</Badge>;
}

function Unlock({ o, t, r, onDone }: { o: string; t: string; r: Row; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState("");
  const [err, setErr] = useState<ApiErr>();
  if (r.retake?.state !== "prepare") return null;
  if (!open) return <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>Open the retake</Button>;
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={async (e) => { e.preventDefault(); setErr(undefined);
      try { await call("POST", `/api/v1/faculty/offerings/${o}/tests/${t}/learners/${r.user_id}/unlock`, { reason: why }); onDone(); } catch (x) { setErr(x as ApiErr); } }}>
      <label className="sr-only" htmlFor={`why-${r.user_id}`}>Reason</label>
      <input id={`why-${r.user_id}`} className={`${inlineInputCls} w-56`} placeholder="Reason, e.g. unwell on the day" value={why} onChange={(e) => setWhy(e.target.value)} />
      <Button size="sm" variant="primary" disabled={why.trim().length < 3}>Open</Button>
      {err && <span className="text-xs text-red-700">{err.message}</span>}
    </form>
  );
}

function Results({ o, t }: { o: string; t: string }) {
  const q = useQuery(`ftres:${o}:${t}`, () => call<Res>("GET", `/api/v1/faculty/offerings/${o}/tests/${t}/results`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  return (
    <Card aria-label={`Results: ${d.title}`}>
      <h2 className="font-bold">{d.title}</h2>
      {d.rule && <p className="text-sm text-muted">Pass mark {d.rule.pass_percent}%. Below it, a learner prepares with the topic quiz ({d.rule.quiz_percent}% or more) for each topic they
        missed, and then the retake opens. You can open it directly with a reason. {d.max_attempts ? `${d.max_attempts} attempts in all.` : ""}</p>}
      {!d.learners.length ? <p className="mt-3 text-sm text-muted">Nobody has taken this test yet.</p> : (
        <div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr className="text-xs text-muted"><th className="py-1">Learner</th><th>Attempts</th><th>Last result</th><th>Status</th><th>Topics to prepare</th><th /></tr></thead>
          <tbody>{d.learners.map((r) => (
            <tr key={r.user_id} className="border-t border-line align-top">
              <td className="py-2 font-medium">{r.name}</td><td className="tabular">{r.attempts}</td>
              <td className="tabular">{r.percent === null ? "—" : `${r.percent}%`}</td><td><Status r={r} /></td>
              <td className="text-xs">{r.retake?.prepare.map((x) => <span key={x.node} className="mr-2 inline-block">{x.done ? "✓" : "○"} {x.name}{x.best !== null ? ` (${x.best}%)` : ""}</span>)}</td>
              <td><Unlock o={o} t={t} r={r} onDone={q.reload} /></td>
            </tr>))}</tbody></table></div>)}
    </Card>
  );
}

function Inner() {
  const sp = useSearchParams();
  const offs = useQuery("faculty-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? sp.get("offering") ?? offs.data?.[0]?.id;
  const tests = useQuery(o ? `ftests:${o}` : null, () => call<T[]>("GET", `/api/v1/faculty/offerings/${o}/tests`));
  const [sel, setSel] = useState<string>();
  const [busy, setBusy] = useState<string>();
  const [err, setErr] = useState<ApiErr>();
  const release = async (t: T) => {
    setBusy(t.id); setErr(undefined);
    try { await call("POST", `/api/v1/faculty/offerings/${o}/tests/${t.id}/release`); tests.reload(); setSel(t.id); } catch (e) { setErr(e as ApiErr); } finally { setBusy(undefined); }
  };
  const list = [...(tests.data ?? [])].sort((a, b) => (a.ref ?? a.title).localeCompare(b.ref ?? b.title, undefined, { numeric: true }));
  const cur = sel ?? list.find((t) => t.submitted)?.id;
  return (
    <AdminShell>
      <PageHeader eyebrow="Teaching" title="Tests & results" lead="Release results when everyone has finished, see who passed, and who is preparing for a retake.">
        {(offs.data?.length ?? 0) > 1 && <select aria-label="Offering" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => { setPick(e.target.value); setSel(undefined); }}>
          {offs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
      </PageHeader>
      {offs.loading || tests.loading ? <Loading /> : !o ? <Empty title="No offerings" /> : tests.error ? <ErrorState error={tests.error} /> : !list.length
        ? <Empty icon={ClipboardList} title="No timed tests in this course">Module tests appear here once they are added to the course.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
          <Card aria-label="Tests" className="rounded-3xl"><ul className="space-y-1">{list.map((t) => {
            const toRelease = t.submitted - t.released;
            return (
              <li key={t.id} className={`rounded-xl p-2.5 ${cur === t.id ? "bg-teal-soft" : "hover:bg-canvas"}`}>
                <button className="w-full text-left text-sm font-semibold" aria-current={cur === t.id} onClick={() => setSel(t.id)}>{t.title}</button>
                <p className="text-xs text-muted">{t.submitted} submitted · {t.released} released{t.in_progress ? ` · ${t.in_progress} taking it now` : ""}</p>
                {toRelease > 0 && <Button className="mt-1.5" size="sm" variant="primary" disabled={busy === t.id} onClick={() => release(t)}>Release {toRelease} result{toRelease === 1 ? "" : "s"}</Button>}
              </li>); })}</ul></Card>
          <div className="space-y-3">{err && <ErrorState error={err} />}{cur ? <Results key={`${cur}:${tests.data?.find((t) => t.id === cur)?.released}`} o={o} t={cur} />
            : <Empty title="Pick a test">Its results and retakes show here.</Empty>}</div>
        </div>)}
    </AdminShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

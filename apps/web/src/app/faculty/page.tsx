"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AssistantLearning } from "@/components/assistant-learning";
import { AdminShell } from "@/components/shell";
import { StudentsCard } from "@/components/students-card";
import { Badge, Button, Card, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Msg = { role: string; text: string; source?: string; at: string };
type Doubt = { id: string; node_id: string | null; language: string; status: string; messages: Msg[]; learner: string | null; created_at: string; model_calls: number };
type Draft = { id: string; question: string; answer: string; citations: { id: string; label?: string }[]; node_id: string | null; language: string };
type Off = { id: string; title: string; waiting: number };

function Reply({ d, onDone }: { d: Doubt; onDone: () => void }) {
  const [text, setText] = useState("");
  const [share, setShare] = useState(false);
  const [pq, setPq] = useState(d.messages.find((m) => m.role === "learner")?.text ?? "");
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true); setErr(undefined);
    try { await call("POST", `/api/v1/faculty/doubts/${d.id}/answer`, { text, publish_question: share ? pq : null }); onDone(); }
    catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  return (
    <form className="mt-2 space-y-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
      <label className="sr-only" htmlFor={`a-${d.id}`}>Your answer</label>
      <textarea id={`a-${d.id}`} className={`${inputCls} min-h-20`} value={text} onChange={(e) => setText(e.target.value)} placeholder="Your answer to the learner" />
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} /> Also share as a checked answer for this course</label>
      {share && <div><label className="text-sm font-semibold" htmlFor={`q-${d.id}`}>Shared question wording (no names, emails or roll numbers)</label>
        <input id={`q-${d.id}`} className={inputCls} value={pq} onChange={(e) => setPq(e.target.value)} /></div>}
      <Button variant="primary" disabled={busy || text.trim().length < 2}>Send answer</Button>
      {err && <ErrorState error={err} />}
    </form>
  );
}

function Approve({ f, onDone }: { f: Draft; onDone: () => void }) {
  const [q, setQ] = useState(f.question);
  const [a, setA] = useState(f.answer);
  const [err, setErr] = useState<ApiErr>();
  return (
    <form className="space-y-2" onSubmit={async (e) => {
      e.preventDefault(); setErr(undefined);
      try { await call("POST", `/api/v1/faculty/faqs/${f.id}/approve`, { question: q, answer: a }); onDone(); } catch (x) { setErr(x as ApiErr); }
    }}>
      <label className="block text-sm font-semibold">Question<input className={`${inputCls} mt-1 font-normal`} value={q} onChange={(e) => setQ(e.target.value)} /></label>
      <label className="block text-sm font-semibold">Answer<textarea className={`${inputCls} mt-1 min-h-20 font-normal`} value={a} onChange={(e) => setA(e.target.value)} /></label>
      <p className="text-xs text-muted">Sources: {f.citations.map((c) => c.label ?? c.id).join(" · ") || "none"}</p>
      <Button variant="primary">Approve and share</Button>
      {err && <ErrorState error={err} />}
    </form>
  );
}

function Desk({ o }: { o: string }) {
  const [status, setStatus] = useState("awaiting_faculty");
  const q = useQuery(`fdesk:${o}:${status}`, () => call<{ doubts: Doubt[]; drafts: Draft[] }>("GET", `/api/v1/faculty/doubts?offering_id=${o}${status ? `&status=${status}` : ""}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const { doubts, drafts } = q.data!;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card aria-label="Learner questions">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-bold">Learner questions</h2>
          <select aria-label="Show" className="rounded-lg border border-line bg-white px-2 py-1 text-sm" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="awaiting_faculty">Waiting for you</option><option value="answered">Answered</option><option value="">All</option>
          </select>
        </div>
        {!doubts.length ? <Empty title="Nothing waiting">Questions the material cannot answer appear here.</Empty> : (
          <ul className="mt-2 divide-y divide-line">{doubts.map((d) => (
            <li key={d.id} className="py-3">
              <p className="text-xs text-muted">{d.learner} · {d.node_id ?? "whole course"} · {d.language === "te" ? "Telugu" : "English"} · {ist(d.created_at)}</p>
              {d.messages.map((m, i) => <p key={i} className={`mt-1 text-sm ${m.role === "learner" ? "font-semibold" : "text-muted"}`}>{m.role === "learner" ? "Q: " : m.role === "faculty" ? "You: " : "Tutor: "}{m.text}</p>)}
              {d.status === "awaiting_faculty" && <Reply d={d} onDone={q.reload} />}
            </li>))}</ul>
        )}
      </Card>
      <Card aria-label="Draft answers">
        <h2 className="font-bold">Draft answers to check</h2>
        <p className="text-xs text-muted">Generated answers stay private to the learner who asked until you edit out personal details and approve them. Answers without course sources cannot be shared.</p>
        {!drafts.length ? <p className="mt-2 text-sm text-muted">No drafts.</p> : <ul className="mt-2 space-y-4">{drafts.map((f) => <li key={f.id}><Badge tone="warn">Draft</Badge> <span className="text-xs text-muted">{f.node_id}</span><Approve f={f} onDone={q.reload} /></li>)}</ul>}
      </Card>
    </div>
  );
}

function Classes() {
  const q = useQuery("faculty-cohorts", () => call<{ id: string; title: string; course: string; learners: number; open_interventions: number }[]>("GET", "/api/v1/faculty/cohorts"));
  if (!q.data?.length) return null;
  return (
    <Card aria-label="Your classes" className="mb-4"><h2 className="font-bold">Your classes</h2>
      <ul className="mt-2 divide-y divide-line">{q.data.map((c) => (
        <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><Link className="font-medium text-teal underline" href={`/faculty/cohorts/${c.id}`}>{c.title}</Link>
          <span className="text-muted">{c.learners} learners{c.open_interventions ? ` · ${c.open_interventions} in inbox` : ""} · <Link className="underline" href={`/reports/attainment?offering=${c.id}`}>attainment</Link></span></li>))}</ul>
    </Card>
  );
}

function Inner() {
  const offs = useQuery("faculty-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const linked = useSearchParams().get("offering");
  const o = pick ?? linked ?? offs.data?.[0]?.id;  // the dashboard links here with ?offering=
  return (
    <AdminShell>
      <PageHeader eyebrow="Teaching" title="Questions from learners" lead="Questions the course material could not answer, draft answers to check before learners see them, and how the assistant is learning.">
        {(offs.data?.length ?? 0) > 1 && <select aria-label="Offering" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>
          {offs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}{x.waiting ? ` (${x.waiting} waiting)` : ""}</option>)}</select>}
      </PageHeader>
      <div className="mb-4 max-w-md"><StudentsCard href="/faculty/students" /></div>
      <Classes />
      {offs.loading ? <Loading /> : offs.error ? <ErrorState error={offs.error} /> : !o ? <Empty title="No offerings">You are not assigned to any offering.</Empty> : <><AssistantLearning key={`al:${o}`} o={o} /><Desk key={o} o={o} /></>}
    </AdminShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

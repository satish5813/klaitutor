"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { type Answer, Question, type QuestionView } from "@/components/question";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { type ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Step = { node: string; action: string; reason: string };
type Result = { earliest_gap: string[]; steps: Step[]; skip: { node: string; reason: string }[]; nodes: { id: string; name: string; result: string; prior: string }[]; return_to: { node: string; format?: string } };
type Att = { id: string; status: string; target: string; target_name: string; progress: { answered: number; max: number }; question: (QuestionView & { node: string; purpose: string }) | null; result: Result | null };
type Overview = { target: string; name: string; chain: { id: string; name: string; prior: string; questions: number }[]; in_progress: string | null; last: Result | null };

const RESULT: Record<string, [string, "teal" | "warn" | "lavender" | "neutral"]> = {
  correct: ["Shown", "teal"], confirmed: ["Earlier learning confirmed", "teal"], known: ["Already shown", "teal"], mixed: ["Partly shown", "lavender"],
  gap: ["Needs support", "warn"], unassessed: ["No questions yet", "neutral"], not_asked: ["Not needed", "neutral"], pending: ["Waiting for marking", "neutral"],
};
const PRIOR: Record<string, string> = {
  unknown: "No earlier record", absent: "Earlier course: not yet shown", stale: "Earlier record is too old to rely on", claimed: "Earlier course: shown — a quick question confirms it",
  confirmed: "Earlier learning confirmed", not_confirmed: "Earlier record not confirmed today",
};
const ACTION: Record<string, string> = { support: "Get support", learn: "Learn", practice: "Practise" };

function link(o: string, s: Step) {
  if (s.action === "practice") return `/practice?offering=${o}&node=${s.node}`;
  return `/study/${o}/lesson/${s.node}`;
}

function ResultView({ o, r, names }: { o: string; r: Result; names: Record<string, string> }) {
  const back = `/study/${o}/lesson/${r.return_to.node}${r.return_to.format ? `?format=${r.return_to.format}` : ""}`;
  return (
    <div className="space-y-4">
      <Card>
        <h2 className="text-lg font-bold">Your plan</h2>
        <ol className="mt-3 space-y-3">{r.steps.map((s, i) => (
          <li key={i} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-white p-3">
            <span className="grid size-8 place-items-center rounded-full bg-ink font-bold text-white">{i + 1}</span>
            <div className="min-w-0 flex-1"><p className="font-semibold">{ACTION[s.action]}: {names[s.node] ?? s.node}</p><p className="text-sm text-muted">{s.reason}</p></div>
            <Link href={link(o, s)} className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong">{i === 0 ? "Start" : "Open"} →</Link>
          </li>))}</ol>
        {r.skip.length > 0 && <div className="mt-4 text-sm"><h3 className="font-semibold">You can skip</h3><ul className="mt-1 list-disc pl-5">{r.skip.map((s) => <li key={s.node}>{names[s.node] ?? s.node} — {s.reason}</li>)}</ul></div>}
      </Card>
      <Card>
        <h2 className="font-bold">What the check showed</h2>
        <table className="mt-2 w-full text-sm"><thead><tr className="text-left text-muted"><th className="py-1">Concept</th><th>Today</th><th>Earlier record</th></tr></thead>
          <tbody>{r.nodes.map((n) => <tr key={n.id} className="border-t border-line"><td className="py-2">{n.name}</td><td><Badge tone={RESULT[n.result]?.[1] ?? "neutral"}>{RESULT[n.result]?.[0] ?? n.result}</Badge></td><td className="text-muted">{PRIOR[n.prior] ?? n.prior}</td></tr>)}</tbody></table>
        <p className="mt-3 text-xs text-muted">This check is not graded. It only chooses where to start, and you can still open any notes.</p>
      </Card>
      <div className="flex flex-wrap gap-2"><Link href={back} className="inline-flex min-h-11 items-center rounded-xl border border-line bg-white px-4 font-semibold">Back to {names[r.return_to.node] ?? r.return_to.node}</Link>
        <Link href={`/study/${o}?node=${r.return_to.node}`} className="inline-flex min-h-11 items-center rounded-xl px-4 font-semibold text-teal">See all topics</Link></div>
    </div>
  );
}

function Diagnostic() {
  const params = useSearchParams();
  const router = useRouter();
  const o = params.get("offering") ?? "";
  const node = params.get("node") ?? "";
  const ov = useQuery(o && node ? `diag:${o}:${node}` : null, () => call<Overview>("GET", `/api/v1/diagnostic?offering_id=${o}&node=${encodeURIComponent(node)}`));
  const [att, setAtt] = useState<Att>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [showLast, setShowLast] = useState(false);
  const act = async (fn: () => Promise<Att>) => { setBusy(true); setErr(undefined); try { setAtt(await fn()); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); } };
  if (!o || !node) return <Empty title="Choose a concept first">Open a check from a concept on your map.</Empty>;
  if (ov.loading) return <Loading />;
  if (ov.error) return <ErrorState error={ov.error} onRetry={ov.reload} />;
  const d = ov.data!;
  const names = Object.fromEntries(d.chain.map((c) => [c.id, c.name]));
  const start = () => act(() => call<Att>("POST", "/api/v1/attempts", { offering_id: o, node_id: node, kind: "diagnostic", return_to: { node, ...(params.get("format") ? { format: params.get("format") } : {}) } }));
  return (
    <>
      <PageHeader eyebrow="Check what I know" title={d.name} />
      {err && <div className="mb-4"><ErrorState error={err} /></div>}
      {att?.status === "finished" && att.result ? <ResultView o={o} r={att.result} names={names} />
        : att?.question ? (
          <Card>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="font-semibold text-teal">{att.question.purpose}: {names[att.question.node] ?? att.question.node}</span>
              <span className="text-muted" aria-live="polite">Question {att.progress.answered + 1} · at most {att.progress.max}</span>
            </div>
            <div aria-hidden="true" className="mb-5 h-1.5 overflow-hidden rounded-full bg-canvas"><div className="h-full bg-teal" style={{ width: `${(att.progress.answered / att.progress.max) * 100}%` }} /></div>
            <Question key={att.question.id} q={att.question} busy={busy} submitLabel="Save and continue" onSubmit={(a: Answer) => act(() => call<Att>("POST", `/api/v1/attempts/${att.id}/responses`, { item_id: att.question!.id, answer: a }))} />
            <div className="mt-6 flex flex-wrap gap-2 border-t border-line pt-4 text-sm">
              <Button variant="ghost" onClick={() => router.push(`/study/${o}?node=${node}`)}>Save and leave</Button>
              <Button variant="ghost" disabled={busy} onClick={() => act(() => call<Att>("POST", `/api/v1/attempts/${att.id}/finish`))}>Finish now and see my plan</Button>
            </div>
            <p className="mt-2 text-xs text-muted">Answers are saved as you go. Right or wrong is not shown during the check; your plan appears at the end.</p>
          </Card>
        ) : att ? (
          <Card><p>That was the last question.</p><Button className="mt-3" variant="primary" disabled={busy} onClick={() => act(() => call<Att>("POST", `/api/v1/attempts/${att.id}/finish`))}>See my plan</Button></Card>
        ) : (
          <div className="space-y-4">
            <Card>
              <p>A few short questions on {d.name} and what it builds on. If something is missing, the check follows it back to where the gap starts, so you begin at the right place.</p>
              <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted"><li>Not graded. Nothing here counts towards marks.</li><li>At most 12 questions, usually fewer.</li><li>You can leave and continue later.</li></ul>
              <h3 className="mt-4 text-sm font-semibold">What may be checked</h3>
              <ul className="mt-1 space-y-1 text-sm">{d.chain.map((c) => <li key={c.id} className="flex flex-wrap justify-between gap-2"><span>{c.name}</span><span className="text-muted">{c.questions ? PRIOR[c.prior] : "No check questions yet"}</span></li>)}</ul>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button variant="primary" disabled={busy} onClick={start}>{d.in_progress ? "Continue where I stopped" : "Start the check"}</Button>
                {d.last && <Button variant="ghost" onClick={() => setShowLast((x) => !x)}>{showLast ? "Hide" : "See"} my last result</Button>}
              </div>
            </Card>
            {showLast && d.last && <ResultView o={o} r={d.last} names={names} />}
          </div>
        )}
    </>
  );
}

export default function Page() {
  return <StudentShell><Suspense fallback={<Loading />}><Diagnostic /></Suspense></StudentShell>;
}

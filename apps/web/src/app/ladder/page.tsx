"use client";
import { Check, Hourglass, Lock, type LucideIcon, Play, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ExamCheck, ExamGuard, type ExamProctoring } from "@/components/exam-guard";
import { type Answer, Question, type QuestionView } from "@/components/question";
import { StudentShell } from "@/components/shell";
import { Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { type ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Level = { btl: number; name: string; questions: number; written: number; passed: boolean };
type LevelRes = { btl: number; name: string; status: string; right: number | null; total: number | null };
type TopicRes = { verdict: string; stopped_at: number | null; levels: LevelRes[]; study: { node: string; why: string }[] };
type PreRes = { verdict: string; prerequisites: { node: string; status: string; right: number; total: number }[]; revise: string[] };
type Overview = { node: string; name: string; levels: Level[]; step: string; targets?: string[]; names: Record<string, string>;
  in_progress: { id: string; mode: string } | null; last: TopicRes | null; prereq: PreRes | null;
  proctoring: ExamProctoring; proctor_service: { available: boolean; reason: string | null } };
type Att = { id: string; status: string; mode: string; progress: { answered: number; max: number }; question: (QuestionView & { purpose: string; btl: number }) | null;
  proctoring: ExamProctoring | null };

const MARK: Record<string, [string, string, LucideIcon]> = {
  passed: ["Passed", "border-teal bg-teal text-white", Check], failed: ["Stopped here", "border-st-support bg-white text-st-support", X],
  pending: ["Waiting for your teacher", "border-lavender-strong bg-lavender text-ink", Hourglass], in_progress: ["Started", "border-ink bg-white text-ink", Play],
  not_reached: ["Not reached", "border-line bg-white text-muted", Lock],
};

/** The levels drawn as steps that climb, so "level by level" reads at a glance. */
function Ladder({ ov }: { ov: Overview }) {
  const last = new Map((ov.last?.levels ?? []).map((l) => [l.btl, l]));
  const n = ov.levels.length;
  return (
    <ol aria-label="Levels" className="grid gap-2 sm:flex sm:items-end">
      {ov.levels.map((l, i) => {
        const r = last.get(l.btl);
        const st = l.passed ? "passed" : r?.status ?? "not_reached";
        const [label, cls, I] = MARK[st] ?? MARK.not_reached;
        return (
          <li key={l.btl} className={`rounded-2xl border-2 p-3 sm:flex-1 ${cls}`} style={{ ["--rise" as string]: `${(i + 1) * 4.5 / n}rem` }}>
            <div className="sm:min-h-[var(--rise)]">
              <p className="flex items-center justify-between text-sm font-semibold opacity-80">Level {l.btl}<I aria-hidden="true" size={16} /></p>
              <p className="text-lg font-bold">{l.name}</p>
            </div>
            <p className="mt-1 text-sm opacity-80">{l.questions} question{l.questions === 1 ? "" : "s"}{l.written ? `, ${l.written} written` : ""}</p>
            <p className="mt-2 text-sm font-semibold">{label}{r?.total ? ` (${r.right} of ${r.total})` : ""}</p>
          </li>
        );
      })}
    </ol>
  );
}

function Runner({ att, busy, onAnswer, onFinish }: { att: Att; busy: boolean; onAnswer: (a: Answer) => void; onFinish: () => void }) {
  const q = att.question!;
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="font-semibold text-teal">{q.purpose}</span>
        <span className="text-muted" aria-live="polite">Question {att.progress.answered + 1}, at most {att.progress.max}</span>
      </div>
      <div aria-hidden="true" className="mb-5 h-1.5 overflow-hidden rounded-full bg-canvas"><div className="h-full bg-teal" style={{ width: `${(att.progress.answered / Math.max(1, att.progress.max)) * 100}%` }} /></div>
      <Question key={q.id} q={q} busy={busy} submitLabel="Save and continue" onSubmit={onAnswer} />
      <div className="mt-6 border-t border-line pt-4 text-sm">
        <Button variant="ghost" disabled={busy} onClick={onFinish}>Stop here and see where I stand</Button>
        <p className="mt-2 text-xs text-muted">Right or wrong is not shown during the exam. Written answers are marked by your teacher.</p>
      </div>
    </Card>
  );
}

function Exam() {
  const params = useSearchParams();
  const o = params.get("offering") ?? "";
  const node = params.get("node") ?? "";
  const ov = useQuery(o && node ? `ladder:${o}:${node}` : null, () => call<Overview>("GET", `/api/v1/ladder?offering_id=${o}&node=${encodeURIComponent(node)}`));
  const [att, setAtt] = useState<Att>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [checking, setChecking] = useState(false);
  const act = async (fn: () => Promise<Att>) => {
    setBusy(true); setErr(undefined);
    try {
      let a = await fn();
      if (a.status !== "finished" && !a.question) a = await call<Att>("POST", `/api/v1/attempts/${a.id}/finish`);  // the exam stopped: show the result
      if (a.status === "finished") { setAtt(undefined); ov.reload(); } else setAtt(a);
      return true;
    } catch (e) { setErr(e as ApiErr); return false; } finally { setBusy(false); }
  };
  if (!o || !node) return <Empty title="Choose a topic first">Open the topic exam from a topic in your syllabus.</Empty>;
  if (ov.loading && !ov.data) return <Loading />;
  if (ov.error) return <ErrorState error={ov.error} onRetry={ov.reload} />;
  const d = ov.data!;
  const name = (id: string) => d.names[id] ?? id;
  const notes = (id: string) => `/study/${o}/lesson/${id}`;
  const begin = (mode: "topic" | "prereq") => {
    if (mode === "topic" && d.proctoring.mode !== "off") { setErr(undefined); setChecking(true); return; }  // notice and device check first
    return act(() => call<Att>("POST", "/api/v1/attempts", { offering_id: o, node_id: node, kind: "ladder", mode }));
  };
  const startProctored = async (devices: "granted" | "denied") => {
    if (await act(() => call<Att>("POST", "/api/v1/attempts", { offering_id: o, node_id: node, kind: "ladder", mode: "topic", notice_accepted: true, devices }))) setChecking(false);
  };
  const stopped = d.last?.stopped_at;
  if (att?.question) {
    return (<><PageHeader eyebrow={att.mode === "prereq" ? "Prerequisite check" : "Topic exam"} title={d.name} />
      {err && <div className="mb-4"><ErrorState error={err} /></div>}
      {(() => {
        const run = <Runner att={att} busy={busy} onAnswer={(a) => act(() => call<Att>("POST", `/api/v1/attempts/${att.id}/responses`, { item_id: att.question!.id, answer: a }))}
          onFinish={() => act(() => call<Att>("POST", `/api/v1/attempts/${att.id}/finish`))} />;
        return att.proctoring ? <ExamGuard attemptId={att.id} p={att.proctoring}>{run}</ExamGuard> : run;
      })()}</>);
  }
  if (checking) {
    return (<><PageHeader eyebrow="Topic exam" title={d.name} />
      {err && <div className="mb-4"><ErrorState error={err} /></div>}
      <ExamCheck p={d.proctoring} service={d.proctor_service} busy={busy} onStart={startProctored} onCancel={() => setChecking(false)} /></>);
  }

  const step: Record<string, React.ReactNode> = {
    start: <><p>Questions go level by level, from remembering the idea up to applying, analysing and evaluating it. Each level needs two thirds right; the exam stops at the first level that does not pass, and shows you what to read.</p>
      <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin("topic")}>Start the topic exam</Button></>,
    resume: <><p>Your teacher marked your written answer and the level passed. Carry on with the next level.</p>
      <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin("topic")}>Continue the exam</Button></>,
    revise_topic: <><p>Level {stopped} did not pass. Read the notes for this topic again, then retake from Level {stopped}. Levels you passed stay passed.</p>
      <div className="mt-4 flex flex-wrap gap-2"><Link href={notes(node)} className="inline-flex min-h-11 items-center rounded-xl border border-line bg-white px-4 font-semibold">Read the notes</Link>
        <Button variant="primary" disabled={busy} onClick={() => begin("topic")}>Retake from Level {stopped}</Button></div></>,
    prereq_check: <><p>Level {stopped} builds on what you learned earlier. Read these notes, then take a short check on them. When it passes, you retake the topic exam from Level {stopped}.</p>
      <ul className="mt-3 space-y-2">{(d.targets ?? []).map((t) => (
        <li key={t} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-white p-3"><span className="font-semibold">{name(t)}</span>
          <Link href={notes(t)} className="text-sm font-semibold text-teal hover:underline">Read the notes</Link></li>))}</ul>
      <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin("prereq")}>Take the prerequisite check</Button></>,
    read_prereqs: <><p>Level {stopped} builds on what you learned earlier. There are no check questions for these yet, so read the notes and then retake from Level {stopped}.</p>
      <ul className="mt-3 space-y-2">{(d.targets ?? []).map((t) => (
        <li key={t} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-white p-3"><span className="font-semibold">{name(t)}</span>
          <Link href={notes(t)} className="text-sm font-semibold text-teal hover:underline">Read the notes</Link></li>))}</ul>
      <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin("topic")}>I have read them: retake from Level {stopped}</Button></>,
    retake: <><p>The prerequisite check passed. Retake the topic exam from Level {stopped}.</p>
      <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin("topic")}>Retake from Level {stopped}</Button></>,
    wait: <p>Your written answer at Level {stopped} is waiting for your teacher&apos;s mark. The exam continues from there once it is marked.</p>,
    done: <p className="font-semibold text-teal-strong">Every level of this topic is passed.</p>,
    no_questions: <p>This topic has no approved questions yet.</p>,
  };
  return (
    <>
      <PageHeader eyebrow="Topic exam, level by level" title={d.name} lead="Climb one level at a time. Each level needs two thirds right." />
      {err && <div className="mb-4"><ErrorState error={err} /></div>}
      <Ladder ov={d} />
      <Card className="mt-6 rounded-3xl">
        <h2 className="mb-2 text-lg font-bold">What to do now</h2>
        {d.in_progress ? <><p>You have an unfinished {d.in_progress.mode === "prereq" ? "prerequisite check" : "topic exam"}.</p>
          <Button className="mt-4" variant="primary" disabled={busy} onClick={() => begin(d.in_progress!.mode as "topic" | "prereq")}>Continue where I stopped</Button></> : step[d.step]}
      </Card>
      {d.prereq && (
        <Card className="mt-4">
          <h2 className="font-bold">Last prerequisite check</h2>
          <ul className="mt-2 space-y-1 text-sm">{d.prereq.prerequisites.map((p) => (
            <li key={p.node} className="flex flex-wrap justify-between gap-2 border-t border-line pt-1"><span>{name(p.node)}</span>
              <span className={p.status === "passed" ? "font-semibold text-teal-strong" : p.status === "failed" ? "font-semibold text-st-support" : "text-muted"}>
                {p.status === "no_questions" ? "No check questions yet" : `${p.right} of ${p.total} right`}</span></li>))}</ul>
        </Card>
      )}
      <p className="mt-4 text-xs text-muted">This exam shows where to study next. Levels are decided by fixed rules (two thirds right; written answers by your teacher&apos;s rubric). No AI marks your answers.</p>
    </>
  );
}

export default function Page() {
  return <StudentShell><Suspense fallback={<Loading />}><Exam /></Suspense></StudentShell>;
}

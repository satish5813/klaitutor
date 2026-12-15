"use client";
import { useState } from "react";
import type { Suggestion } from "@/components/help-dialog";
import { Question, type QuestionView } from "@/components/question";
import { GapReport, type GapReportT } from "@/components/gap-report";
import { Button, Card, ErrorState } from "@/components/ui";
import { type ApiErr, call } from "@/lib/api";

type Feedback = { correct: boolean | null; hint?: string; solution?: string; message?: string; moved_on?: boolean; suggest?: Suggestion };
type Att = { id: string; status: string; question: QuestionView | null; feedback?: Feedback; result?: { answered: number; correct: number; report?: GapReportT } | null };

/** Independent check: practice questions with hints after a miss and a method suggestion after repeated misses. */
export function PracticePanel({ offering, node, onSuggest }: { offering: string; node: string; onSuggest: (s: Suggestion) => void }) {
  const [att, setAtt] = useState<Att>();
  const [fb, setFb] = useState<Feedback>();
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<Att>) => {
    setBusy(true); setErr(undefined);
    try {
      const a = await fn();
      setAtt(a); setFb(a.feedback);
      if (a.feedback?.suggest && !a.feedback.suggest.hold) onSuggest({ ...a.feedback.suggest, hold: false });
    } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  const start = (override = false) => run(() => call<Att>("POST", "/api/v1/attempts", { offering_id: offering, node_id: node, kind: "practice", override, return_to: { node, format: "check" } }));
  const gap = err?.code === "prerequisite_gap";
  return (
    <Card>
      {!att ? (
        <div>
          <p>Questions go up a pyramid: <b>Easy</b> first, then <b>Medium</b>, then <b>Hard</b> (theory and written answers). Each step needs two thirds right;
            if a step falls short you stop there and get a report of what to revise. A wrong answer gets a hint, not the answer. Nothing here counts towards marks.</p>
          {gap && <p className="mt-2 rounded-lg bg-canvas p-2 text-sm">{err!.message}</p>}
          {err && !gap && <ErrorState error={err} />}
          <div className="mt-3 flex flex-wrap gap-2"><Button variant="primary" disabled={busy} onClick={() => start(false)}>Start</Button>
            {gap && <Button disabled={busy} onClick={() => start(true)}>Practise anyway</Button>}</div>
        </div>
      ) : att.status === "finished" ? (
        <div className="space-y-3">
          <p>Done: {att.result?.correct ?? 0} of {att.result?.answered ?? 0} right.</p>
          {att.result?.report && <GapReport r={att.result.report} topicHref={(n) => `/study/${offering}/lesson/${encodeURIComponent(n)}`} />}
        </div>
      ) : (
        <div className="space-y-4">
          {fb && (
            <div role="status" className={`rounded-xl p-3 text-sm ${fb.correct ? "bg-green-50 text-green-900" : fb.correct === false ? "bg-amber-50 text-amber-900" : "bg-canvas"}`}>
              {fb.correct === true && <p><b>Right.</b> {fb.solution}</p>}
              {fb.correct === false && <p><b>Not yet.</b> Hint: {fb.hint}{fb.moved_on ? " Let's try a different question." : ""}</p>}
              {fb.correct === null && <p>{fb.message}</p>}
              {fb.suggest && <Button size="sm" className="mt-2" onClick={() => onSuggest({ ...fb.suggest!, hold: false })}>See another way in</Button>}
            </div>
          )}
          {att.question?.stage && <ol aria-label="Pyramid" className="flex gap-1 text-xs font-semibold">{(["easy", "medium", "hard"] as const).map((s, i, all) => {
            const at = all.indexOf(att.question!.stage!);
            return <li key={s} className={`rounded-full px-3 py-1 ${i === at ? "bg-teal text-white" : i < at ? "bg-teal-soft text-teal-strong" : "bg-canvas text-muted"}`}>{i < at ? "✓ " : ""}{({ easy: "Easy", medium: "Medium", hard: "Hard" } as const)[s]}</li>;
          })}</ol>}
          {att.question ? <Question key={`${att.question.id}:${fb?.hint ?? ""}`} q={att.question} busy={busy} submitLabel="Check my answer"
            onSubmit={(a) => run(() => call<Att>("POST", `/api/v1/attempts/${att.id}/responses`, { item_id: att.question!.id, answer: a }))} />
            : <p className="rounded-lg bg-canvas p-3">That is the end of this topic&rsquo;s questions. Press <b>See my report</b> to see how each step went and what to revise.</p>}
          {err && <ErrorState error={err} />}
          <Button variant={att.question ? "ghost" : "primary"} disabled={busy} onClick={() => run(async () => { const a = await call<Att>("POST", `/api/v1/attempts/${att.id}/finish`); await call("POST", `/api/v1/attempts/${att.id}/evaluate`); return a; })}>{att.question ? "Finish" : "See my report"}</Button>
        </div>
      )}
    </Card>
  );
}

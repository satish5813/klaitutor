import Link from "next/link";
import { Check, Circle, Video } from "lucide-react";
import { Badge, Button } from "@/components/ui";

export type Retake = { pass_percent: number; quiz_percent: number; state: "not_taken" | "awaiting_release" | "passed" | "prepare" | "ready"; percent: number | null;
  prepare: { node: string; name: string; quiz_id: string | null; best: number | null; done: boolean }[]; unlocked_by_teacher: boolean };
export type Item = { id: string; ref?: string; title: string; kind: string; controlled: boolean; questions: number; nodes: string[]; duration_min: number | null; max_attempts: number | null;
  used: number; in_progress: string | null; last: number | null; last_id: string | null; awaiting_release: boolean; proctoring?: { mode: string; camera?: boolean; screen?: boolean };
  retake?: Retake | null };

export const KIND: Record<string, string> = { micro: "Micro-check", topic: "Topic quiz", module: "Module quiz", major: "Major test", final: "Final exam" };
const TEST_KIND: Record<string, string> = { topic: "Topic test", module: "Module test", major: "Major test", final: "Final exam" };
const BLOCKED = new Set(["awaiting_release", "passed", "prepare"]);

/** Where a learner is on prepare-then-retake: the pass mark, a pass, or the topics to prepare before the retake opens. */
function RetakeNote({ r, quizHref }: { r: Retake; quizHref?: (id: string) => string }) {
  if (r.state === "not_taken") return <p className="text-xs text-muted">Pass mark {r.pass_percent}%.</p>;
  if (r.state === "passed") return <p className="text-xs"><Badge tone="teal">Passed</Badge> {r.percent}% (pass mark {r.pass_percent}%)</p>;
  if (r.state === "ready") return <p className="text-xs"><Badge tone="teal">Retake open</Badge> {r.unlocked_by_teacher ? "Your teacher opened the retake." : "You prepared on every topic you missed."}</p>;
  if (r.state !== "prepare") return null;
  return (
    <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm">
      <p><b>{r.percent}%</b>, below the pass mark of {r.pass_percent}%. Prepare on these topics, then the retake opens:</p>
      <ul className="mt-1.5 space-y-1">{r.prepare.map((x) => (
        <li key={x.node} className="flex flex-wrap items-center gap-2">
          {x.done ? <Check aria-label="Done" size={16} className="text-teal" /> : <Circle aria-label="Not yet" size={14} className="text-amber-700" />}
          <span>{x.name}</span>
          {x.quiz_id ? <span className="text-xs text-muted">topic quiz {r.quiz_percent}% or more{x.best !== null ? ` · your best ${x.best}%` : ""}</span>
            : <span className="text-xs text-muted">no quiz yet: read the notes</span>}
          {x.quiz_id && !x.done && quizHref && <Link className="text-xs font-semibold text-teal underline" href={quizHref(x.quiz_id)}>Open the quiz</Link>}
        </li>))}</ul>
    </div>
  );
}

/** One test or quiz: what it covers, tries left, last result, and the one button that starts or continues it. */
export function TestRow({ it, name, onStart, busy, quizHref }: { it: Item; name: (n: string) => string; onStart: (it: Item) => void; busy: boolean; quizHref?: (id: string) => string }) {
  const left = it.max_attempts === null ? null : it.max_attempts - it.used;
  const r = it.retake;
  const blocked = !!r && BLOCKED.has(r.state);
  const watched = it.proctoring && it.proctoring.mode !== "off";
  return (
    <li id={`t-${it.id}`} className="flex scroll-mt-24 flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{it.title} <Badge tone={it.controlled ? "lavender" : "teal"}>{(it.controlled ? TEST_KIND[it.kind] : KIND[it.kind]) ?? it.kind}</Badge></p>
        <p className="text-xs text-muted">{it.nodes.length > 2 ? `${it.nodes.length} topics` : it.nodes.map(name).join(" · ")} · {it.questions} question{it.questions === 1 ? "" : "s"}
          {it.duration_min ? ` · ${it.duration_min} min` : " · untimed"}{left === null ? " · unlimited tries" : ` · ${left} of ${it.max_attempts} attempt(s) left`}</p>
        {watched && <p className="flex items-center gap-1 text-xs text-muted"><Video aria-hidden="true" size={13} />Proctored: {[it.proctoring!.camera && "camera", it.proctoring!.screen && "entire screen"].filter(Boolean).join(" and ") || "session events"}, checked before you start</p>}
        {it.last !== null && <p className="text-xs">Last result: <b>{it.last}%</b> {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>review</Link>}</p>}
        {it.awaiting_release && <p className="text-xs">Submitted · results after your teacher releases them {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>view</Link>}</p>}
        {r && <RetakeNote r={r} quizHref={quizHref} />}
      </div>
      {it.in_progress ? <Link href={`/exam/${it.in_progress}`} className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong">Continue</Link>
        : left === 0 ? <span className="text-sm text-muted">No attempts left</span>
        : blocked ? null
        : <Button variant={it.controlled ? "secondary" : "primary"} disabled={busy} onClick={() => onStart(it)}>{r?.state === "ready" ? "Start the retake" : it.used && !it.controlled ? "Try again" : "Start"}</Button>}
    </li>
  );
}

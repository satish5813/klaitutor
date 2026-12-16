"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { Ring } from "@/components/ring";
import { Button, ErrorState } from "@/components/ui";
import { type ApiErr, call } from "@/lib/api";

type Topic = { node: string; name: string; result: "ready" | "weak" | "gap" | null; done: boolean };
type Subject = { id: string; name: string; blueprint_id: string; questions: number; state: "not_taken" | "prepare" | "ready";
  in_progress: string | null; percent: number | null; topics: Topic[] };
export type Readiness = { policy: string; state: "not_needed" | "not_taken" | "prepare" | "ready" | "waived"; subjects: Subject[]; waived: { reason: string } | null;
  knowledge_percent: number | null };

const lesson = (o: string, node: string, check?: boolean) => `/study/${o}/lesson/${encodeURIComponent(node)}${check ? "?format=check" : ""}`;

/** The prerequisite check before the course, and the topics it found to study first. Null once nothing is pending. */
export const pending = (r?: Readiness) => r?.state === "not_taken" || r?.state === "prepare";

export function ReadinessCard({ o, r }: { o: string; r?: Readiness }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string>();
  const [err, setErr] = useState<ApiErr>();
  if (!r || r.state === "not_needed") return null;
  if (!pending(r)) return (
    <p className="mb-4 flex items-center gap-2 rounded-2xl border border-teal/30 bg-teal-soft px-4 py-2.5 text-sm text-teal-strong">
      <CheckCircle2 aria-hidden="true" size={16} />
      {r.state === "waived" ? "Your teacher has let you start the course without the prerequisite check."
        : `Prerequisites done${r.knowledge_percent !== null ? ` (check: ${r.knowledge_percent}%)` : ""}. The whole course is open.`}
    </p>
  );
  const start = async (s: Subject) => {
    if (s.in_progress) return router.push(`/exam/${s.in_progress}`);
    setBusy(s.id); setErr(undefined);
    try { const x = await call<{ id: string }>("POST", "/api/v1/sessions", { offering_id: o, blueprint_id: s.blueprint_id }); router.push(`/exam/${x.id}`); }
    catch (e) { setErr(e as ApiErr); setBusy(undefined); }
  };
  const left = r.subjects.flatMap((s) => s.topics).filter((t) => t.result !== null && !t.done).length;
  return (
    <section aria-labelledby="ready-title" className="mb-6 overflow-hidden rounded-[28px] border border-line bg-surface">
      <div className="relative bg-ink p-5 text-white sm:p-8">
        <div aria-hidden="true" className="pointer-events-none absolute -right-16 -top-20 size-72 rounded-full bg-[radial-gradient(circle,rgb(255_224_138/.2),transparent_65%)]" />
        <div className="relative grid grid-cols-[minmax(0,1fr)] items-center gap-6 sm:grid-cols-[minmax(0,1fr)_auto]">
          <div className="min-w-0">
            <p className="text-sm font-semibold text-white/70">Before the course</p>
            <h2 id="ready-title" className="mt-1 text-[28px] font-bold leading-tight tracking-tight sm:text-[34px]">
              {r.state === "not_taken" ? "First, let's see what you already know" : "Fix these few topics, then you're in"}</h2>
            <p className="mt-2 text-[15px] text-white/75">
              {r.state === "not_taken"
                ? "A short, untimed check on each subject this course builds on. No marks, no pressure: it only decides where you start."
                : `Study the ${left} topic${left === 1 ? "" : "s"} below the way you study any course topic: read the notes, then practise until you get it.`}</p>
            <ol aria-label="Steps" className="mt-5 flex flex-wrap items-center gap-2 text-sm font-semibold">
              {[["Take the checks", r.state !== "not_taken"], ["Study weak topics", false], ["Course opens", false]].map(([label, ok], i) => {
                const now = (r.state === "not_taken" && i === 0) || (r.state === "prepare" && i === 1);
                return (
                  <li key={String(label)} className="flex items-center gap-2">
                    {i > 0 && <span aria-hidden="true" className="h-px w-5 bg-white/25" />}
                    <span className={`flex items-center gap-1.5 rounded-full px-3 py-1 ${ok ? "bg-teal text-white" : now ? "bg-marker text-ink" : "bg-white/10 text-white/60"}`}
                      aria-current={now ? "step" : undefined}>
                      {ok ? <CheckCircle2 aria-hidden="true" size={15} /> : <span className="tabular">{i + 1}</span>}{label as string}</span>
                  </li>);
              })}
            </ol>
          </div>
          <Ring value={(r.knowledge_percent ?? 0) / 100} size={132} label={r.knowledge_percent === null ? "Prerequisite knowledge not checked yet" : `Prerequisite knowledge ${r.knowledge_percent}%`}>
            <span>{r.knowledge_percent === null ? <b className="block text-[28px] font-bold leading-none">?</b> : <b className="block text-[32px] font-bold leading-none tabular">{r.knowledge_percent}%</b>}
              <span className="text-xs text-white/70">what you know</span></span>
          </Ring>
        </div>
      </div>
      <div className="p-6 pt-4 sm:px-8">
        <p className="text-xs text-muted">Notes for every course topic stay open meanwhile.</p>
      {err && <div className="mt-3"><ErrorState error={err} /></div>}
      <ul className="mt-2 divide-y divide-line">
        {r.subjects.map((s) => (
          <li key={s.id} className="py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <Ring value={(s.percent ?? 0) / 100} size={48} stroke={5} track="var(--color-line)" color={s.state === "ready" ? "var(--color-teal)" : "var(--color-marker-strong)"}
                  label={s.percent === null ? "Not checked yet" : `${s.percent}% right`}>
                  <span className="text-[11px] font-bold tabular">{s.percent === null ? "—" : `${s.percent}%`}</span>
                </Ring>
                <div className="min-w-0">
                <p className="font-semibold">{s.name}</p>
                <p className="text-xs text-muted">{s.topics.length} topics · {s.questions} questions · untimed
                </p>
                </div>
              </div>
              {s.state === "not_taken"
                ? <Button variant="primary" className="rounded-full px-5" disabled={busy === s.id} onClick={() => start(s)}>{s.in_progress ? "Continue the check" : "Take the check"}</Button>
                : s.state === "ready" ? <span className="flex items-center gap-1 text-sm font-semibold text-teal-strong"><CheckCircle2 aria-hidden="true" size={16} />Ready</span> : null}
            </div>
            {s.state === "prepare" && (
              <ul className="mt-2 space-y-1.5">
                {s.topics.filter((t) => t.result !== "ready").map((t) => (
                  <li key={t.node} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    {t.done ? <CheckCircle2 aria-label="Done" size={16} className="text-teal" /> : <Circle aria-label="To do" size={16} className="text-amber-600" />}
                    <span className={t.done ? "text-muted line-through" : "font-medium"}>{t.name}</span>
                    {!t.done && <span className="text-xs text-muted">{t.result === "weak" ? "one of two right" : "both missed"}</span>}
                    {!t.done && <><Link className="text-xs font-semibold text-teal underline" href={lesson(o, t.node)}>Read the notes</Link>
                      <Link className="text-xs font-semibold text-teal underline" href={lesson(o, t.node, true)}>Practise</Link></>}
                  </li>))}
              </ul>)}
          </li>))}
      </ul>
      </div>
    </section>
  );
}

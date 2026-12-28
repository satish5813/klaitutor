"use client";
import Link from "next/link";
import { useEffect, useState, type ComponentType } from "react";
import { ArrowRight, Check, CircleHelp, Layers, Network, NotebookText, Presentation } from "lucide-react";
import { STEP_ICON, stepHref, type Steps } from "@/components/course-steps";
import type { Board } from "@/components/topic-board";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

type Icon = ComponentType<{ className?: string; "aria-hidden"?: boolean | "true"; strokeWidth?: number }>;
const STEP_NAME: Record<string, string> = { structure: "Sources", outcomes: "Outcomes", prerequisites: "Prerequisites", material: "Material", bank: "Questions", review: "Publish" };
const PARTS: [keyof Board["count"], string, Icon][] = [["notes", "Notes", NotebookText], ["slides", "Slides", Presentation], ["mindmap", "Mind maps", Network], ["quiz", "Quizzes", CircleHelp]];

/** A ring that draws itself once on arrival. The number is the share of pieces (notes, slides, mind map, quiz) that exist for every topic. */
function Ring({ value, size = 148 }: { value: number; size?: number }) {
  const r = (size - 16) / 2, c = 2 * Math.PI * r;
  const [on, setOn] = useState(false);
  useEffect(() => { const t = requestAnimationFrame(() => setOn(true)); return () => cancelAnimationFrame(t); }, []);
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} aria-label="Course material ready">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(255 255 255 / 0.12)" strokeWidth="10" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#5eead4" strokeWidth="10" strokeLinecap="round" strokeDasharray={c}
          strokeDashoffset={on ? c * (1 - value / 100) : c} style={{ transition: "stroke-dashoffset 1.4s cubic-bezier(.2,.8,.2,1)" }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <p className="text-5xl font-semibold leading-none tabular-nums tracking-tight">{value}<span className="text-xl text-white/60">%</span>
          <span className="mt-1 block text-xs font-medium tracking-wide text-white/60">material ready</span></p>
      </div>
    </div>
  );
}

/** The top of a course: its name, how much material exists, the six-step route with where you are on it, and the one thing to do next. */
export function CourseHero({ course, versionId, versionLabel, status, demo, steps, live }: {
  course: Course; versionId: string; versionLabel: string; status: string; demo: boolean; steps: Steps; live: boolean;
}) {
  const board = useQuery(`hero-board:${versionId}`, () => call<Board>("GET", `/api/v1/versions/${versionId}/topic-board`));
  const { reload } = board;
  useEffect(() => {
    if (!live) return;
    const t = setInterval(reload, 6000);
    return () => clearInterval(t);
  }, [live, reload]);
  const b = board.data;
  const next = steps.steps.find((s) => s.key === steps.next?.key);
  const allDone = steps.done === steps.steps.length;
  return (
    <section aria-label={`${course.title} overview`} className="relative mb-6 overflow-hidden rounded-[28px] bg-brand-strong text-white shadow-[0_24px_60px_-28px_rgb(19_33_60/0.9)]">
      <div aria-hidden="true" className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-teal/30 blur-3xl" />
      <div aria-hidden="true" className="pointer-events-none absolute -bottom-32 left-1/3 h-72 w-72 rounded-full bg-lavender-strong/25 blur-3xl" />
      <div className="relative grid gap-8 p-6 sm:p-8 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-full bg-white/10 px-3 py-1 font-semibold tracking-wide ring-1 ring-white/20">{course.code}</span>
            <span className="rounded-full bg-white/10 px-3 py-1 ring-1 ring-white/20">{versionLabel.toLowerCase().includes(status) ? versionLabel : `${versionLabel} · ${status}`}</span>
            {demo && <span className="rounded-full bg-marker px-3 py-1 font-semibold text-brand-strong">Demo</span>}
          </p>
          <h1 className="mt-4 text-3xl font-semibold leading-[1.1] tracking-tight sm:text-4xl xl:text-5xl">{course.title}</h1>
          <p className="mt-3 max-w-xl text-white/70">
            {b ? <>{b.topics.length} topics, {b.done} of {b.total} pieces of material ready. </> : null}
            {allDone ? "Every step is done. Review the material and publish it when you are happy." : next ? <>Next up: <b className="text-white">{steps.next?.action || next.title}</b>.</> : null}
          </p>
          {(next || allDone) && (
            <Link href={stepHref(allDone ? "review" : next!.key, course.id, versionId)}
              className="group mt-6 inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-brand-strong shadow-lg shadow-black/20 transition hover:-translate-y-0.5 hover:bg-teal-soft active:translate-y-0">
              {allDone ? "Review & publish" : `Continue: ${next!.title}`}
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" aria-hidden="true" />
            </Link>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-6 lg:flex-col lg:items-stretch lg:gap-5">
          <div className="mx-auto lg:mx-0 lg:self-center"><Ring value={b?.percent ?? 0} /></div>
          {b && (
            <dl className="grid min-w-[14rem] flex-1 grid-cols-2 gap-2">
              {PARTS.map(([k, label, I]) => (
                <div key={k} className="rounded-2xl bg-white/[0.07] px-3 py-2 ring-1 ring-white/10 transition hover:bg-white/[0.12]">
                  <dt className="flex items-center gap-1.5 text-xs text-white/65"><I className="h-3.5 w-3.5" aria-hidden="true" />{label}</dt>
                  <dd className="text-lg font-semibold tabular-nums">{b.count[k]}<span className="text-sm font-normal text-white/50"> / {b.topics.length}</span></dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </div>

      <nav aria-label="Course steps" className="relative border-t border-white/10 bg-black/15 px-4 py-5 sm:px-8">
        <ol className="grid grid-cols-3 gap-y-5 sm:grid-cols-6">
          {steps.steps.map((s, i) => {
            const I = STEP_ICON[s.key] ?? Layers, done = s.state === "done", isNext = steps.next?.key === s.key;
            return (
              <li key={s.key} className="relative flex justify-center">
                {i > 0 && <span aria-hidden="true" className={`absolute right-1/2 top-5 hidden h-0.5 w-full sm:block ${steps.steps[i - 1].state === "done" ? "bg-teal" : "bg-white/15"}`} />}
                <Link href={stepHref(s.key, course.id, versionId)} title={s.summary} className="group relative flex flex-col items-center gap-2 rounded-xl px-2 text-center">
                  <span className={`relative grid h-10 w-10 place-items-center rounded-full transition group-hover:scale-110 ${done ? "bg-teal text-white" : isNext ? "bg-white text-brand-strong" : "bg-white/10 text-white/60 ring-1 ring-white/20"}`}>
                    {isNext && <span aria-hidden="true" className="absolute inset-0 animate-ping rounded-full bg-white/40" />}
                    {done ? <Check className="relative h-5 w-5" strokeWidth={3} aria-hidden="true" /> : <I className="relative h-5 w-5" aria-hidden="true" />}
                  </span>
                  <span className={`text-xs font-semibold sm:text-sm ${done || isNext ? "text-white" : "text-white/60"}`}>{STEP_NAME[s.key] ?? s.title}
                    <span className="sr-only">{done ? " (done)" : isNext ? " (next)" : " (to do)"}</span></span>
                </Link>
              </li>
            );
          })}
        </ol>
        <p className="mt-4 text-center text-xs text-white/60">{steps.done} of {steps.steps.length} steps done</p>
      </nav>
    </section>
  );
}

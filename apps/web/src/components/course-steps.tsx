"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentType } from "react";
import { Check, CircleHelp, FileText, GitBranch, Layers, Rocket, Target } from "lucide-react";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

export type Step = { key: string; title: string; state: "done" | "todo"; summary: string; next: string };
export type AutoRun = { state: "running" | "done" | "waiting_for_ai" | "paused" | "stopped" | "failed"; started: string; finished?: string; error?: string;
  log: { step: string; text: string; at: string }[] };
export type Steps = { version_id: string; status: string; is_demo: boolean; steps: Step[]; done: number; next: { key: string; title: string; action: string } | null;
  autopilot?: AutoRun | null };

/** Where each course step is worked on. Every page keeps the course version in ?version=. */
export function stepHref(key: string, courseId: string, versionId: string, sub?: string) {
  const q = `?version=${versionId}`;
  const page: Record<string, string> = { structure: `/admin/courses/${courseId}/structure`, outcomes: "/admin/outcomes", prerequisites: `/admin/courses/${courseId}/map`,
    material: `/admin/${sub ?? "build"}`, bank: "/admin/bank", review: "/admin/review" };
  return page[key] + q;
}

const PATH_STEP: [RegExp, string][] = [[/\/structure$/, "structure"], [/^\/admin\/outcomes/, "outcomes"], [/(^\/admin\/graph|\/map$)/, "prerequisites"],
  [/^\/admin\/(build|material|studio)/, "material"], [/^\/admin\/bank/, "bank"], [/^\/admin\/review/, "review"]];
export const STEP_ICON: Record<string, ComponentType<{ className?: string; strokeWidth?: number }>> = { structure: FileText, outcomes: Target, prerequisites: GitBranch, material: Layers, bank: CircleHelp, review: Rocket };
const SHORT: Record<string, string> = { structure: "Sources", outcomes: "Outcomes", prerequisites: "Prerequisites", material: "Material", bank: "Questions",
  review: "Publish" };
const MATERIAL = [["build", "Build"], ["material", "Lessons"], ["studio", "Slides"]];

export const useSteps = (versionId?: string) => useQuery(versionId ? `steps:${versionId}` : null, () => call<Steps>("GET", `/api/v1/versions/${versionId}/steps`));

/** The six steps of a course, in order, each marked done or to do. Shown on every course screen. `embedded` sits inside the course bar (no back link of its own). */
export function CourseSteps({ courseId, courseCode, versionId, embedded }: { courseId: string; courseCode: string; versionId: string; embedded?: boolean }) {
  const path = usePathname();
  const q = useSteps(versionId);
  const current = PATH_STEP.find(([re]) => re.test(path))?.[1];
  const steps = q.data?.steps ?? [];
  return (
    <nav aria-label="Course steps" className={embedded ? "" : "mb-6"}>
      {!embedded && (
        <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
          <Link href={`/admin/courses/${courseId}?version=${versionId}`} className="font-semibold text-teal hover:underline">Back to {courseCode}</Link>
          {q.data && <span className="text-muted">{q.data.done} of 6 steps done</span>}
        </div>
      )}
      <ol className="flex items-center">
        {steps.map((s, i) => {
          const on = s.key === current, done = s.state === "done", I = done ? Check : STEP_ICON[s.key] ?? Layers;
          return (
            <li key={s.key} className={`flex items-center ${i ? "min-w-0 flex-1" : ""}`}>
              {i > 0 && <span aria-hidden="true" className="relative mx-1 h-0.5 min-w-2 flex-1 overflow-hidden rounded bg-line"><span className={`absolute inset-y-0 left-0 bg-teal transition-all duration-500 ${steps[i - 1].state === "done" ? "w-full" : "w-0"}`} /></span>}
              <Link href={stepHref(s.key, courseId, versionId)} aria-current={on ? "step" : undefined} title={s.summary}
                className={`group flex shrink-0 items-center gap-2 rounded-full py-1 pl-1 text-sm font-semibold transition-all ${on ? "bg-brand-strong pr-4 text-white shadow-md shadow-brand/25" : "pr-1 hover:bg-canvas lg:pr-3"}`}>
                <span aria-hidden="true" className={`grid h-8 w-8 place-items-center rounded-full transition group-hover:scale-110 ${done ? "bg-teal text-white" : on ? "bg-white text-brand-strong" : "border border-muted/40 text-muted"}`}>
                  <I className="h-4 w-4" strokeWidth={done ? 3 : 2} /></span>
                <span className={on ? "" : "hidden lg:inline"}>{SHORT[s.key] ?? s.title}</span>
                <span className="sr-only">{done ? " (done)" : " (to do)"}</span>
              </Link>
            </li>
          );
        })}
        {q.data && <li className="ml-3 hidden shrink-0 text-xs text-muted xl:block">{q.data.done} of 6 done</li>}
      </ol>
      {current === "material" && (
        <div className="mt-4 inline-flex gap-1 rounded-full bg-canvas p-1 text-sm" aria-label="Material pages">
          {MATERIAL.map(([k, label]) => {
            const on = path.startsWith(`/admin/${k}`);
            return <Link key={k} href={stepHref("material", courseId, versionId, k)} aria-current={on ? "page" : undefined}
              className={`rounded-full px-4 py-1.5 font-semibold transition-all ${on ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink"}`}>{label}</Link>;
          })}
        </div>
      )}
      {current && q.data && (() => {
        const s = q.data.steps.find((x) => x.key === current)!;
        return <p className="mt-3 max-w-3xl text-sm text-muted">{s.summary}{s.next && <> <span className="font-semibold text-ink">Next: {s.next}</span></>}</p>;
      })()}
    </nav>
  );
}

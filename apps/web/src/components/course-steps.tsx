"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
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
const SHORT: Record<string, string> = { structure: "Sources", outcomes: "Outcomes", prerequisites: "Prerequisites", material: "Material", bank: "Questions",
  review: "Publish" };
const MATERIAL = [["build", "Build"], ["material", "Lessons"], ["studio", "Slides"]];

export const useSteps = (versionId?: string) => useQuery(versionId ? `steps:${versionId}` : null, () => call<Steps>("GET", `/api/v1/versions/${versionId}/steps`));

/** The six steps of a course, in order, each marked done or to do. Shown on every course screen. */
export function CourseSteps({ courseId, courseCode, versionId }: { courseId: string; courseCode: string; versionId: string }) {
  const path = usePathname();
  const q = useSteps(versionId);
  const current = PATH_STEP.find(([re]) => re.test(path))?.[1];
  return (
    <nav aria-label="Course steps" className="mb-6">
      <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
        <Link href={`/admin/courses/${courseId}?version=${versionId}`} className="font-semibold text-teal hover:underline">Back to {courseCode}</Link>
        {q.data && <span className="text-muted">{q.data.done} of 6 steps done</span>}
      </div>
      <ol className="flex flex-wrap items-center gap-y-2">
        {(q.data?.steps ?? []).map((s, i) => {
          const on = s.key === current, done = s.state === "done";
          return (
            <li key={s.key} className="flex shrink-0 items-center">
              {i > 0 && <span aria-hidden="true" className={`mx-1.5 h-0.5 w-4 rounded lg:w-8 ${done ? "bg-teal" : "bg-line"}`} />}
              <Link href={stepHref(s.key, courseId, versionId)} aria-current={on ? "step" : undefined} title={s.summary}
                className={`flex items-center gap-2 rounded-full py-1.5 pl-1.5 pr-3.5 text-sm font-semibold ${on ? "bg-ink text-white" : "hover:bg-surface"}`}>
                <span aria-hidden="true" className={`grid h-6 w-6 place-items-center rounded-full text-xs ${done ? "bg-teal text-white" : on ? "bg-white text-ink" : "border border-muted/40 text-muted"}`}>
                  {done ? "✓" : i + 1}</span>
                {SHORT[s.key] ?? s.title}<span className="sr-only">{done ? " (done)" : " (to do)"}</span>
              </Link>
            </li>
          );
        })}
      </ol>
      {current === "material" && (
        <div className="mt-3 inline-flex gap-1 rounded-full border border-line bg-surface p-1 text-sm" aria-label="Material pages">
          {MATERIAL.map(([k, label]) => {
            const on = path.startsWith(`/admin/${k}`);
            return <Link key={k} href={stepHref("material", courseId, versionId, k)} aria-current={on ? "page" : undefined}
              className={`rounded-full px-4 py-1 font-semibold ${on ? "bg-teal text-white" : "text-muted hover:text-ink"}`}>{label}</Link>;
          })}
        </div>
      )}
      {current && q.data && (() => {
        const s = q.data.steps.find((x) => x.key === current)!;
        return <p className="mt-3 max-w-3xl text-sm text-muted">{s.summary}{s.next && <><br /><span className="font-semibold text-ink">Next: {s.next}</span></>}</p>;
      })()}
    </nav>
  );
}

"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

export type Step = { key: string; title: string; state: "done" | "todo"; summary: string; next: string };
export type Steps = { version_id: string; status: string; is_demo: boolean; steps: Step[]; done: number; next: { key: string; title: string; action: string } | null };

/** Where each course step is worked on. Every page keeps the course version in ?version=. */
export function stepHref(key: string, courseId: string, versionId: string, sub?: string) {
  const q = `?version=${versionId}`;
  const page: Record<string, string> = { structure: `/admin/courses/${courseId}/structure`, outcomes: "/admin/outcomes", prerequisites: "/admin/graph",
    material: `/admin/${sub ?? "build"}`, bank: "/admin/bank", review: "/admin/review" };
  return page[key] + q;
}

const PATH_STEP: [RegExp, string][] = [[/\/structure$/, "structure"], [/^\/admin\/outcomes/, "outcomes"], [/^\/admin\/graph/, "prerequisites"],
  [/^\/admin\/(build|material|studio)/, "material"], [/^\/admin\/bank/, "bank"], [/^\/admin\/review/, "review"]];
const MATERIAL = [["build", "Build"], ["material", "Lessons"], ["studio", "Slides"]];

export const useSteps = (versionId?: string) => useQuery(versionId ? `steps:${versionId}` : null, () => call<Steps>("GET", `/api/v1/versions/${versionId}/steps`));

/** The six steps of a course, in order, each marked done or to do. Shown on every course screen. */
export function CourseSteps({ courseId, courseCode, versionId }: { courseId: string; courseCode: string; versionId: string }) {
  const path = usePathname();
  const q = useSteps(versionId);
  const current = PATH_STEP.find(([re]) => re.test(path))?.[1];
  return (
    <nav aria-label="Course steps" className="mb-5">
      <div className="mb-2 flex items-center gap-3 text-sm">
        <Link href={`/admin/courses/${courseId}?version=${versionId}`} className="font-semibold text-teal">← {courseCode} overview</Link>
        {q.data && <span className="text-muted">{q.data.done} of 6 steps done</span>}
      </div>
      <ol className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-6">
        {(q.data?.steps ?? []).map((s, i) => {
          const on = s.key === current;
          return (
            <li key={s.key}>
              <Link href={stepHref(s.key, courseId, versionId)} aria-current={on ? "step" : undefined} title={s.summary}
                className={`flex h-full items-start gap-2 rounded-xl border px-2.5 py-2 text-sm ${on ? "border-teal bg-teal-soft" : "border-line bg-surface hover:border-teal"}`}>
                <span aria-hidden="true" className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-bold ${s.state === "done" ? "bg-teal text-white" : "border border-line text-muted"}`}>
                  {s.state === "done" ? "✓" : i + 1}</span>
                <span className="leading-tight"><span className="font-semibold">{s.title}</span>
                  <span className="sr-only">{s.state === "done" ? " (done)" : " (to do)"}</span></span>
              </Link>
            </li>
          );
        })}
      </ol>
      {current === "material" && (
        <div className="mt-2 flex gap-1 text-sm" aria-label="Material pages">
          {MATERIAL.map(([k, label]) => {
            const on = path.startsWith(`/admin/${k}`);
            return <Link key={k} href={stepHref("material", courseId, versionId, k)} aria-current={on ? "page" : undefined}
              className={`rounded-lg px-3 py-1 ${on ? "bg-ink text-white" : "text-muted hover:text-ink"}`}>{label}</Link>;
          })}
        </div>
      )}
      {current && q.data && (() => {
        const s = q.data.steps.find((x) => x.key === current)!;
        return <p className="mt-2 text-sm text-muted">{s.summary}{s.next && <> · <b className="text-ink">Next: {s.next}</b></>}</p>;
      })()}
    </nav>
  );
}

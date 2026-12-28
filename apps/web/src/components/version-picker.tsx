"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";
import { CourseSteps } from "./course-steps";
import { Badge, ErrorState, Loading } from "./ui";

/** Course + version selector kept in the URL (?version=). Returns the chosen version id via render prop. */
export function VersionPicker({ children }: { children: (versionId: string, course: Course) => React.ReactNode }) {
  const router = useRouter();
  const params = useSearchParams();
  const q = useQuery("courses", () => call<Course[]>("GET", "/api/v1/courses"));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const courses = q.data ?? [];
  const all = courses.flatMap((c) => c.versions.map((v) => ({ c, v })));
  const chosen = all.find((x) => x.v.id === params.get("version")) ?? all.find((x) => x.v.status === "draft")
    ?? all.filter((x) => x.c.id === all[0]?.c.id).reduce<typeof all[0] | undefined>((a, b) => (!a || b.v.number > a.v.number ? b : a), undefined);
  if (!chosen) return <p className="text-muted">Create a course first.</p>;
  return (
    <>
      <div className="mb-6 rounded-2xl border border-line bg-surface p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href={`/admin/courses/${chosen.c.id}?version=${chosen.v.id}`} className="group flex min-w-0 items-center gap-2 font-semibold hover:text-teal">
            <ArrowLeft className="h-4 w-4 shrink-0 transition-transform group-hover:-translate-x-1" aria-hidden="true" />
            <span className="truncate">{chosen.c.code} · {chosen.c.title}</span>
            <span className="sr-only">Back to the course</span>
          </Link>
          <div className="flex items-center gap-2">
            <label htmlFor="ver" className="sr-only">Course version</label>
            <select id="ver" className="rounded-xl border border-line bg-white px-3 py-1.5 text-sm" value={chosen.v.id}
              onChange={(e) => router.replace(`?version=${e.target.value}`)}>
              {all.filter(({ c }) => c.id === chosen.c.id).map(({ c, v }) => <option key={v.id} value={v.id}>{c.code} · {v.label || `Version ${v.number}`} ({v.status})</option>)}
            </select>
            <Badge tone={chosen.v.status === "draft" ? "warn" : "teal"}>{chosen.v.status}</Badge>
            {chosen.v.is_demo && <Badge tone="demo">Demo</Badge>}
          </div>
        </div>
        <div className="mt-4 border-t border-line pt-4">
          <CourseSteps embedded courseId={chosen.c.id} courseCode={chosen.c.code} versionId={chosen.v.id} />
        </div>
      </div>
      {children(chosen.v.id, chosen.c)}
    </>
  );
}

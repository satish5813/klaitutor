"use client";
import Link from "next/link";
import { stepHref, useSteps } from "@/components/course-steps";
import { Badge, Card, Empty, ErrorState, Loading } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

const working = (c: Course) => [...c.versions].reverse().find((v) => v.status === "draft") ?? c.versions.at(-1);

function CourseCard({ c }: { c: Course }) {
  const v = working(c);
  const s = useSteps(v?.id);
  return (
    <li>
      <Card className="flex h-full flex-col gap-2">
        <div className="flex items-start justify-between gap-2">
          <Link href={`/admin/courses/${c.id}`} className="min-w-0"><span className="font-mono text-xs text-muted">{c.code}</span><span className="block font-bold">{c.title}</span></Link>
          {v && <Badge tone={v.status === "draft" ? "warn" : "teal"}>{v.status}</Badge>}
        </div>
        {s.loading && <Loading />}
        {s.data && (
          <>
            <div className="flex items-center gap-2 text-sm text-muted">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line" aria-hidden="true"><div className="h-full bg-teal" style={{ width: `${(s.data.done / 6) * 100}%` }} /></div>
              {s.data.done}/6 steps
            </div>
            {s.data.next ? (
              <Link href={stepHref(s.data.next.key, c.id, v!.id)} className="mt-auto text-sm"><span className="text-muted">Next · {s.data.next.title}:</span> <b className="text-teal">{s.data.next.action || "open"} →</b></Link>
            ) : <p className="mt-auto text-sm font-semibold text-teal">All steps done</p>}
          </>
        )}
      </Card>
    </li>
  );
}

/** Every course with its progress through the six steps and the next thing to do. */
export function CourseCards() {
  const q = useQuery("courses", () => call<Course[]>("GET", "/api/v1/courses"));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (!q.data?.length) return <Empty title="No courses yet">Start with New course and upload the course PDF.</Empty>;
  return <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{q.data.map((c) => <CourseCard key={c.id} c={c} />)}</ul>;
}

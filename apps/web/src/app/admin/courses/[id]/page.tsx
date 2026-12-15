"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { SpendCard } from "@/components/ai-meter";
import { AdminShell } from "@/components/shell";
import { stepHref, useSteps } from "@/components/course-steps";
import { Badge, Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

/** A course's working version: draft if there is one, else the latest release. */
const workingVersion = (c: Course) => [...c.versions].reverse().find((v) => v.status === "draft") ?? c.versions.at(-1);

function Overview() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const course = useQuery(`course:${id}`, () => call<Course>("GET", `/api/v1/courses/${id}`));
  const v = course.data && (course.data.versions.find((x) => x.id === params.get("version")) ?? workingVersion(course.data));
  const steps = useSteps(v?.id);
  if (course.loading || steps.loading) return <Loading />;
  if (course.error) return <ErrorState error={course.error} onRetry={course.reload} />;
  if (!v) return <Card>This course has no version yet.</Card>;
  const c = course.data!;
  const s = steps.data;
  return (
    <>
      <PageHeader eyebrow={`Course · ${c.code}`} title={c.title}>
        <span className="flex items-center gap-2 text-sm">{v.label || `Version ${v.number}`} <Badge tone={v.status === "draft" ? "warn" : "teal"}>{v.status}</Badge>
          {v.is_demo && <Badge tone="demo">Demo</Badge>}</span>
      </PageHeader>
      {steps.error && <ErrorState error={steps.error} onRetry={steps.reload} />}
      {s && (
        <>
          <Card className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm text-muted">{s.done} of 6 steps done</p>
              <div className="mt-1 h-2 w-64 max-w-full overflow-hidden rounded-full bg-line" aria-hidden="true"><div className="h-full bg-teal" style={{ width: `${(s.done / 6) * 100}%` }} /></div>
              {s.next ? <p className="mt-2 font-semibold">Next: {s.next.action || s.next.title}</p> : <p className="mt-2 font-semibold">All steps are done.</p>}
            </div>
            {s.next && <Link href={stepHref(s.next.key, c.id, v.id)} className="rounded-xl bg-teal px-4 py-2 font-semibold text-white">Continue: {s.next.title} →</Link>}
          </Card>
          <ol className="grid gap-3 md:grid-cols-2">
            {s.steps.map((x, i) => (
              <li key={x.key}>
                <Link href={stepHref(x.key, c.id, v.id)} className="flex h-full gap-3 rounded-2xl border border-line bg-surface p-4 hover:border-teal">
                  <span aria-hidden="true" className={`grid h-8 w-8 shrink-0 place-items-center rounded-full font-bold ${x.state === "done" ? "bg-teal text-white" : "border border-line text-muted"}`}>
                    {x.state === "done" ? "✓" : i + 1}</span>
                  <span className="min-w-0">
                    <span className="flex flex-wrap items-center gap-2"><b>{x.title}</b><Badge tone={x.state === "done" ? "teal" : "neutral"}>{x.state === "done" ? "Done" : "To do"}</Badge></span>
                    <span className="mt-1 block text-sm text-muted">{x.summary}</span>
                    {x.next && <span className="mt-1 block text-sm font-semibold">{x.next}</span>}
                  </span>
                </Link>
              </li>
            ))}
          </ol>
          <div className="mt-4"><SpendCard courseId={c.id} /></div>
        </>
      )}
    </>
  );
}

export default function CoursePage() {
  return <AdminShell><Suspense><Overview /></Suspense></AdminShell>;
}

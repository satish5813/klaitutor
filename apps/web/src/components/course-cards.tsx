"use client";
import Link from "next/link";
import { stepHref, useSteps } from "@/components/course-steps";
import { useState } from "react";
import { Badge, Button, Card, Empty, ErrorState, Loading } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";
import type { Course } from "@/lib/types";

const working = (c: Course) => [...c.versions].reverse().find((v) => v.status === "draft") ?? c.versions.at(-1);

const hidden = (c: Course) => Boolean(c.settings?.hidden);

function CourseCard({ c, onHide }: { c: Course; onHide?: (hide: boolean) => void }) {
  const v = working(c);
  const s = useSteps(v?.id);
  return (
    <li>
      <Card className="flex h-full flex-col gap-2">
        <div className="flex items-start justify-between gap-2">
          <Link href={`/admin/courses/${c.id}`} className="min-w-0"><span className="font-mono text-xs text-muted">{c.code}</span><span className="block font-bold">{c.title}</span></Link>
          <span className="flex shrink-0 gap-1">{hidden(c) && <Badge>hidden</Badge>}{v && <Badge tone={v.status === "draft" ? "warn" : "teal"}>{v.status}</Badge>}</span>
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
        {onHide && <Button size="sm" variant="ghost" className="self-start" onClick={() => onHide(!hidden(c))}>{hidden(c) ? "Show again" : "Hide this course"}</Button>}
      </Card>
    </li>
  );
}

/** Every course with its progress through the six steps and the next thing to do. Hidden courses only on request. */
export function CourseCards({ manage = false }: { manage?: boolean }) {
  const { me } = useSession();
  const q = useQuery("courses", () => call<Course[]>("GET", "/api/v1/courses"));
  const [showHidden, setShowHidden] = useState(false);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const all = q.data ?? [];
  const shown = all.filter((c) => showHidden || !hidden(c));
  const nHidden = all.filter(hidden).length;
  const canHide = manage && hasRole(me, "admin", "coordinator");
  const hide = async (c: Course, h: boolean) => { await call("POST", `/api/v1/courses/${c.id}/hide`, { hidden: h }); q.reload(); };
  return (
    <>
      {manage && nHidden > 0 && <label className="mb-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} /> Show hidden courses ({nHidden})</label>}
      {shown.length ? <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{shown.map((c) => <CourseCard key={c.id} c={c} onHide={canHide ? (h) => hide(c, h) : undefined} />)}</ul>
        : <Empty title="No courses yet">Start with New course and upload the course handout PDF.</Empty>}
    </>
  );
}

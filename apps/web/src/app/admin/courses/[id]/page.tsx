"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef } from "react";
import { SpendCard } from "@/components/ai-meter";
import { AdminShell } from "@/components/shell";
import { CourseHero } from "@/components/course-hero";
import { stepHref, useSteps, type AutoRun } from "@/components/course-steps";
import { TopicBoard } from "@/components/topic-board";
import { VoiceCard } from "@/components/voice-card";
import { Badge, Button, Card, ErrorState, Loading } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

const RUN_TEXT: Record<AutoRun["state"], string> = { running: "Working…", done: "Finished", waiting_for_ai: "Waiting for the AI key", paused: "Paused: AI budget or limit reached",
  stopped: "Stopped", failed: "Stopped with an error" };

/** Every step runs by itself after the handout upload; staff only review at the end. Starts on its own for a new course. */
function AutoSetup({ versionId, run, fresh, reload, courseId }: { versionId: string; run?: AutoRun | null; fresh: boolean; reload: () => void; courseId: string }) {
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current || !(run ? run.state === "waiting_for_ai" : fresh)) return;
    asked.current = true;
    call<AutoRun>("POST", `/api/v1/versions/${versionId}/autopilot`).then(reload, () => undefined);  // roles that cannot run it just see the steps
  }, [versionId, run, fresh, reload]);
  useEffect(() => {
    if (run?.state !== "running") return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [run?.state, reload]);
  if (!run) return null;
  const last = run.log.at(-1);
  const tone = run.state === "done" ? "teal" : run.state === "running" ? "lavender" : "warn";
  return (
    <Card aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2"><b>Automatic setup</b><Badge tone={tone}>{run.state === "running" && <span className="mr-1 inline-block h-2 w-2 animate-ping rounded-full bg-lavender-strong" />}{RUN_TEXT[run.state]}</Badge></p>
          <p className="mt-1 text-sm text-muted">{run.error ?? last?.text ?? "Starting…"}</p>
        </div>
        <div className="flex gap-2">
          {(run.state === "paused" || run.state === "failed") && <Button variant="primary" onClick={() => call<AutoRun>("POST", `/api/v1/versions/${versionId}/autopilot`).then(reload, reload)}>Continue</Button>}
          {run.state === "waiting_for_ai" && <Link href="/admin/settings" className="rounded-xl bg-teal px-4 py-2 font-semibold text-white">Add the Gemini key →</Link>}
          {run.state === "done" && <Link href={stepHref("review", courseId, versionId)} className="rounded-xl bg-teal px-4 py-2 font-semibold text-white">Review &amp; publish →</Link>}
        </div>
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer font-semibold text-teal">What it did ({run.log.length} steps)</summary>
        <ol className="mt-2 space-y-1 border-l-2 border-line pl-3">{run.log.map((x, i) => <li key={i}>✓ {x.text}</li>)}</ol>
      </details>
    </Card>
  );
}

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
      {steps.error && <ErrorState error={steps.error} onRetry={steps.reload} />}
      {s && <CourseHero course={c} versionId={v.id} versionLabel={v.label || `Version ${v.number}`} status={v.status} demo={v.is_demo} steps={s} live={s.autopilot?.state === "running"} />}
      {s && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem] xl:items-start">
          <div className="min-w-0"><TopicBoard versionId={v.id} bare /></div>
          <aside aria-label="Course tools" className="space-y-4 xl:sticky xl:top-4">
            <VoiceCard courseId={c.id} saved={c.settings?.voice as { seconds: number; saved_at: string } | undefined} pick={c.settings?.voice_pick as string | undefined} onSaved={course.reload} />
            <AutoSetup versionId={v.id} run={s.autopilot} fresh={v.status === "draft" && !v.is_demo && s.done === 0} reload={steps.reload} courseId={c.id} />
            <SpendCard courseId={c.id} />
          </aside>
        </div>
      )}
    </>
  );
}

export default function CoursePage() {
  return <AdminShell><Suspense><Overview /></Suspense></AdminShell>;
}

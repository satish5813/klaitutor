"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ArrowRight, BookOpen, CalendarClock, ChevronDown, Map as MapIcon, MessageCircleQuestion, PencilLine } from "lucide-react";
import { Ladder, STATE_LABEL } from "@/components/ladder";
import { StudentShell } from "@/components/shell";
import { DemoLabel, Empty, ErrorState, Loading } from "@/components/ui";
import { api, call, unwrap } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import { type Home, ProgressCard } from "@/components/course-progress";
import { useSession } from "@/lib/session";

function greeting(name?: string) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name.split(" ")[0]}` : part;
}

function lessonHref(o: string, node: string, format?: string) {
  return `/study/${o}/lesson/${encodeURIComponent(node)}${format ? `?format=${format}` : ""}`;
}

function ContinueCard({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const c = h.continue;
  const target = c ?? (h.next && { ...h.next, format: "lesson" });
  if (!target) return null;
  const topic = h.weeks.flatMap((w) => w.topics).find((x) => x.node === target.node);
  return (
    <section aria-labelledby="continue-title" className="relative overflow-hidden rounded-3xl bg-ink p-6 text-white sm:p-8">
      <p className="text-sm font-semibold text-white/70">{c ? "Continue where you left off" : t("Start here")}</p>
      <p className="mt-4 inline-block rounded bg-marker px-1.5 text-sm font-bold text-ink">{target.week}</p>
      <h2 id="continue-title" className="mt-2 max-w-xl text-[26px] font-bold leading-tight sm:text-[32px]">{target.name}</h2>
      <div className="mt-4 flex items-center gap-3 text-[15px] text-white/80">
        <Ladder size="lg" tone="dark" passed={topic?.passed} stopped={topic?.stopped_at} />
        <span>{topic ? STATE_LABEL[topic.status] : ""}</span>
      </div>
      <div className="mt-6 flex flex-wrap gap-3">
        <Link href={lessonHref(o, target.node, c?.format)} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-marker px-6 font-bold text-ink hover:bg-marker-strong">
          {t(topic?.status === "not_started" ? "Start" : "Continue")}<ArrowRight aria-hidden="true" size={18} />
        </Link>
        <Link href={lessonHref(o, target.node, "check")} className="inline-flex min-h-12 items-center gap-2 rounded-full border border-white/25 px-5 font-semibold text-white hover:bg-white/10">
          <PencilLine aria-hidden="true" size={17} />{t("Practise this topic")}
        </Link>
      </div>
    </section>
  );
}

function SideLinks({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const row = "flex items-center gap-3 rounded-2xl px-3 py-3 hover:bg-canvas";
  return (
    <nav aria-label="Shortcuts" className="rounded-3xl border border-line bg-surface p-2">
      {h.next && h.continue && (
        <Link href={lessonHref(o, h.next.node)} className={row}>
          <BookOpen aria-hidden="true" size={20} className="shrink-0 text-teal" />
          <span className="min-w-0 flex-1"><span className="block text-sm text-muted">{t("Up next")} · {h.next.week}</span><span className="block truncate font-semibold">{h.next.name}</span></span>
        </Link>
      )}
      <Link href="/revise" className={row}>
        <CalendarClock aria-hidden="true" size={20} className="shrink-0 text-teal" />
        <span className="flex-1"><span className="block font-semibold">Revision</span><span className="block text-sm text-muted">{h.due ? `${h.due} topic${h.due === 1 ? "" : "s"} due today` : "Nothing due today"}</span></span>
      </Link>
      <Link href={`/ask?offering=${o}`} className={row}>
        <MessageCircleQuestion aria-hidden="true" size={20} className="shrink-0 text-teal" />
        <span className="flex-1"><span className="block font-semibold">{t("Ask Teacher")}</span><span className="block text-sm text-muted">Ask about any topic</span></span>
      </Link>
      <Link href={`/study/${o}/syllabus`} className={row}>
        <MapIcon aria-hidden="true" size={20} className="shrink-0 text-teal" />
        <span className="flex-1"><span className="block font-semibold">Syllabus by CO</span><span className="block text-sm text-muted">What each topic needs first</span></span>
      </Link>
    </nav>
  );
}

function Weeks({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const here = new Set([h.continue?.week, h.next?.week].filter(Boolean));
  return (
    <section aria-labelledby="weeks-title" className="mt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="weeks-title" className="text-xl font-bold">{t("Your course, week by week")}</h2>
        <Link href={`/study/${o}`} className="text-sm font-semibold text-teal hover:underline">Open the course map</Link>
      </div>
      <ul className="mt-3 space-y-2">
        {h.weeks.map((w) => {
          const done = w.topics.filter((x) => x.status === "strong" || x.status === "developing").length;
          return (
            <li key={w.id}>
              <details open={here.has(w.name)} className="group rounded-2xl border border-line bg-surface">
                <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
                  <span className="min-w-0 flex-1">
                    <span className="block font-bold">{w.name}</span>
                    <span className="block truncate text-sm text-muted">{w.module}</span>
                  </span>
                  <span className="tabular shrink-0 text-sm text-muted">{done}/{w.topics.length} past Medium</span>
                  <ChevronDown aria-hidden="true" size={18} className="shrink-0 text-muted transition-transform group-open:rotate-180" />
                </summary>
                <ul className="border-t border-line px-2 py-1">
                  {w.topics.map((x) => (
                    <li key={x.node}>
                      <Link href={lessonHref(o, x.node)} className="flex items-center gap-3 rounded-xl px-2 py-2.5 hover:bg-canvas">
                        <Ladder passed={x.passed} stopped={x.stopped_at} />
                        <span className="min-w-0 flex-1 font-medium">{x.name}</span>
                        <span className={`shrink-0 text-sm ${x.status === "weak" ? "font-semibold text-amber-800" : "text-muted"}`}>{STATE_LABEL[x.status]}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function CourseHome({ o }: { o: string }) {
  const q = useQuery(`home:${o}`, () => call<Home>("GET", `/api/v1/me/home?offering_id=${o}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const h = q.data!;
  return (
    <>
      <p className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="font-medium text-ink">{h.offering.title}</span>
        {h.is_demo && <DemoLabel />}
      </p>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0">
          <ContinueCard o={o} h={h} />
          <Weeks o={o} h={h} />
        </div>
        <aside className="space-y-4">
          <ProgressCard h={h} />
          <SideLinks o={o} h={h} />
        </aside>
      </div>
    </>
  );
}

function LearnHome() {
  const { me } = useSession();
  const params = useSearchParams();
  const router = useRouter();
  const enr = useQuery("enrollments", () => unwrap(api.GET("/api/v1/enrollments")));
  if (enr.loading) return <Loading />;
  if (enr.error) return <ErrorState error={enr.error} onRetry={enr.reload} />;
  const live = (enr.data ?? []).filter((e) => e.version_id);
  const o = params.get("offering") ?? live[0]?.offering_id;
  return (
    <>
      <h1 className="text-[28px] font-bold tracking-tight sm:text-[34px]">{greeting(me?.display_name)}</h1>
      {live.length > 1 && (
        <div role="tablist" aria-label="Your courses" className="mt-4 flex gap-2 overflow-x-auto">
          {live.map((e) => (
            <button key={e.offering_id} role="tab" aria-selected={e.offering_id === o} onClick={() => router.replace(`/learn?offering=${e.offering_id}`)}
              className={`shrink-0 rounded-full border px-4 py-2 text-sm font-semibold ${e.offering_id === o ? "border-ink bg-ink text-white" : "border-line bg-surface hover:border-ink"}`}>
              {e.course_title}
            </button>
          ))}
        </div>
      )}
      <div className="mt-5">
        {o ? <CourseHome key={o} o={o} /> : <Empty title="No courses yet">When your institution enrols you, your courses appear here.</Empty>}
      </div>
    </>
  );
}

export default function Learn() {
  return <StudentShell><Suspense fallback={<Loading />}><LearnHome /></Suspense></StudentShell>;
}

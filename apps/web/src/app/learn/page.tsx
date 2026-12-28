"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ArrowRight, BookOpen, CalendarClock, ChevronDown, ListTree, MessageCircleQuestion, PencilLine } from "lucide-react";
import { DailyQuest, LevelBar, Badges } from "@/components/game-ui";
import { Streak } from "@/components/student-hero";
import { Ring } from "@/components/ring";
import { Ladder, STATE_LABEL } from "@/components/ladder";
import { StudentShell } from "@/components/shell";
import { DemoLabel, Empty, ErrorState, Loading } from "@/components/ui";
import { api, call, unwrap } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import { type Home, ProgressCard } from "@/components/course-progress";
import { useSession } from "@/lib/session";
import { pending, type Readiness, ReadinessCard } from "@/components/readiness-card";

function greeting(name?: string) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name.split(" ")[0]}` : part;
}

function lessonHref(o: string, node: string, format?: string) {
  return `/study/${o}/lesson/${encodeURIComponent(node)}${format ? `?format=${format}` : ""}`;
}

/** The course at a glance: where to pick up, how much is done, and the days you showed up this week. */
function TodayHero({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const c = h.continue;
  const target = c ?? (h.next && { ...h.next, format: "lesson" });
  const topic = target && h.weeks.flatMap((w) => w.topics).find((x) => x.node === target.node);
  const done = h.counts.strong + h.counts.developing;
  const pct = h.counts.total ? Math.round((100 * done) / h.counts.total) : 0;
  const act = h.activity;
  return (
    <section aria-labelledby="today-title" className="relative overflow-hidden rounded-[28px] bg-ink text-white">
      <div aria-hidden="true" className="pointer-events-none absolute -right-16 -top-20 size-72 rounded-full bg-[radial-gradient(circle,rgb(255_224_138/.22),transparent_65%)]" />
      <div className="relative grid grid-cols-[minmax(0,1fr)] gap-6 p-5 sm:p-8 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-white/70">{c ? "Pick up where you left off" : t("Start here")}</p>
          {target ? <>
            <p className="mt-3 inline-block rounded-md bg-marker px-2 py-0.5 text-sm font-bold text-ink">{target.week}</p>
            <h2 id="today-title" className="mt-2 max-w-xl text-[26px] font-bold leading-[1.12] tracking-tight sm:text-[32px]">{target.name}</h2>
            <div className="mt-4 flex items-center gap-3 text-[15px] text-white/80">
              <Ladder size="lg" tone="dark" passed={topic?.passed} stopped={topic?.stopped_at} />
              <span>{topic ? STATE_LABEL[topic.status] : ""}</span>
            </div>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href={lessonHref(o, target.node, c?.format)} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-marker px-6 font-bold text-ink transition-transform hover:bg-marker-strong active:scale-[.97]">
                {t(topic?.status === "not_started" ? "Start" : "Continue")}<ArrowRight aria-hidden="true" size={18} />
              </Link>
              <Link href={lessonHref(o, target.node, "check")} className="inline-flex min-h-12 items-center gap-2 rounded-full border border-white/25 px-5 font-semibold text-white hover:bg-white/10">
                <PencilLine aria-hidden="true" size={17} />{t("Practise this topic")}
              </Link>
            </div>
          </> : <h2 id="today-title" className="mt-2 text-[28px] font-bold">Every topic is done. Revise to keep it fresh.</h2>}
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-x-6 gap-y-4 md:flex-col md:flex-nowrap md:gap-4 md:border-l md:border-white/10 md:pl-8">
          <Ring value={done / (h.counts.total || 1)} size={128} label={`${done} of ${h.counts.total} topics past Medium`}>
            <span><b className="block text-[32px] font-bold leading-none tabular">{pct}%</b><span className="text-xs text-white/70">{done}/{h.counts.total} topics</span></span>
          </Ring>
          {h.game && <LevelBar g={h.game} />}
          {act && <Streak streak={act.streak} week={act.week} />}
        </div>
      </div>
    </section>
  );
}

function SideLinks({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const row = "lift flex items-center gap-3 rounded-2xl px-3 py-3 hover:bg-canvas";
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
        <ListTree aria-hidden="true" size={20} className="shrink-0 text-teal" />
        <span className="flex-1"><span className="block font-semibold">Syllabus by CO</span><span className="block text-sm text-muted">What each topic needs first</span></span>
      </Link>
    </nav>
  );
}

const CHIP: Record<string, string> = {
  strong: "bg-teal text-white", developing: "bg-teal-soft text-teal-strong", weak: "bg-marker text-ink", opened: "bg-brand-soft text-brand", not_started: "text-muted",
};

function Weeks({ o, h }: { o: string; h: Home }) {
  const t = useT();
  const here = new Set([h.continue?.week, h.next?.week].filter(Boolean));
  return (
    <section aria-labelledby="weeks-title" className="mt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="weeks-title" className="text-xl font-bold">{t("Your course, week by week")}</h2>
        <Link href={`/study/${o}`} className="text-sm font-semibold text-teal hover:underline">See all topics as a list</Link>
      </div>
      <ul className="mt-3 space-y-2">
        {h.weeks.map((w) => {
          const done = w.topics.filter((x) => x.status === "strong" || x.status === "developing").length;
          return (
            <li key={w.id}>
              <details open={here.has(w.name)} className="group rounded-2xl border border-line bg-surface open:shadow-[0_10px_30px_-22px_rgb(19_33_60/.5)]">
                <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
                  <Ring value={done / w.topics.length} size={44} stroke={5} track="var(--color-line)" color="var(--color-teal)" label={`${done} of ${w.topics.length} topics past Medium`}>
                    <span className="text-xs font-bold tabular">{done}/{w.topics.length}</span>
                  </Ring>
                  <span className="min-w-0 flex-1">
                    <span className="block font-bold">{w.name}</span>
                    <span className="block truncate text-sm text-muted">{w.module}</span>
                  </span>
                  {w.topics.some((x) => x.demo_media) && <span className="shrink-0 rounded-full bg-violet-700 px-2.5 py-0.5 text-xs font-bold text-white">Demo ×{w.topics.filter((x) => x.demo_media).length}</span>}
                  {done === w.topics.length && <span className="shrink-0 rounded-full bg-teal-soft px-2.5 py-0.5 text-xs font-bold text-teal-strong">Week done</span>}
                  <ChevronDown aria-hidden="true" size={18} className="shrink-0 text-muted transition-transform group-open:rotate-180" />
                </summary>
                <ul className="border-t border-line px-2 py-1">
                  {w.topics.map((x) => (
                    <li key={x.node}>
                      <Link href={lessonHref(o, x.node)} className="flex items-center gap-3 rounded-xl px-2 py-2.5 hover:bg-canvas">
                        <Ladder passed={x.passed} stopped={x.stopped_at} />
                        <span className="min-w-0 flex-1 font-medium">{x.name}</span>
                        {x.demo_media && <span className="shrink-0 rounded-full bg-violet-700 px-2.5 py-0.5 text-xs font-bold text-white" title="Demo videos and pictures in this topic">
                          Demo{x.demo_media.videos ? ` ▶ ${x.demo_media.videos}` : ""}{x.demo_media.pictures ? ` 🖼 ${x.demo_media.pictures}` : ""}</span>}
                        <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold ${CHIP[x.status]}`}>{STATE_LABEL[x.status]}</span>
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
  const rd = useQuery(`readiness:${o}`, () => call<Readiness>("GET", `/api/v1/offerings/${o}/readiness`));
  if (q.loading || rd.loading) return <Loading />;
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
          <ReadinessCard o={o} r={rd.data} />
          {!pending(rd.data) && <TodayHero o={o} h={h} />}
          <Weeks o={o} h={h} />
        </div>
        <aside className="space-y-4">
          {h.game && <DailyQuest g={h.game} />}
          <ProgressCard h={h} />
          {h.game && <Badges g={h.game} />}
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

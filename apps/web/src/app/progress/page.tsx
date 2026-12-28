"use client";
import Link from "next/link";
import { useState } from "react";
import { StudentShell } from "@/components/shell";
import { ArrowRight, CalendarClock, ChevronDown, Compass, History, RotateCcw } from "lucide-react";
import { type Home, ProgressCard } from "@/components/course-progress";
import { Ladder, STATE_LABEL } from "@/components/ladder";
import { Badges, LevelBar } from "@/components/game-ui";
import { MannerCard } from "@/components/manner-card";
import { LearningRecord } from "@/components/learning-record";
import { MistakesCard } from "@/components/mistakes-card";
import { Ring } from "@/components/ring";
import { StudentHero } from "@/components/student-hero";
import { Empty, ErrorState, Loading, StatusPill } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import type { MapData } from "@/lib/map";
import { ACTION_TEXT, reason } from "@/lib/reasons";

type Next = { action: string; reason: string; target: string; return_node: string; method: string | null; mastery: { status: string; score: number | null; coverage: number } };
type Plan = { goal: string | null; due: string[]; support: string[]; next: Next | null; recent: { id: string; node: string; action: string; reason: string; policy: string; at: string }[] };
type Dec = { id: string; node: string; action: string; reason: string; policy: string; evidence_ids: string[]; target: string | null; review_at: string | null; replay: { matches: boolean } | null; at: string };

function DecisionDetail({ id }: { id: string }) {
  const q = useQuery(`dec:${id}`, () => call<Dec>("GET", `/api/v1/me/decisions/${id}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  return (
    <div className="mt-2 rounded-lg bg-canvas p-3 text-sm">
      <p>{reason(d.reason)}</p>
      <p className="mt-1 text-xs text-muted">Based on {d.evidence_ids.length} answer(s) · rules {d.policy}{d.review_at ? ` · review from ${new Date(d.review_at).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" })}` : ""}</p>
      {d.replay && <p className="mt-1 text-xs">{d.replay.matches ? "✓ Re-running the same rules on the same answers gives the same decision." : "The rules have changed since this decision."}</p>}
    </div>
  );
}

type Gain = { nodes: { node: string; name: string; comparable_pairs: number; gain_points: number | null; post_unaided: number; new_context: { answered: number; correct: number };
  hinted_share: number; recalls: { done: number; kept: number }; methods: string[] }[]; note: string };

function LearningGain({ o }: { o: string }) {
  const q = useQuery(`gain:${o}`, () => call<Gain>("GET", `/api/v1/me/learning-gain?offering_id=${o}`));
  if (q.loading || q.error || !q.data!.nodes.length) return null;
  return (
    <>
      <h3 className="mt-6 font-semibold">How you changed since you started</h3>
      <p className="text-sm text-muted">{q.data!.note}</p>
      <ul className="mt-2 divide-y divide-line text-sm">{q.data!.nodes.map((n) => (
        <li key={n.node} className="py-2.5">
          <Link className="font-semibold hover:underline" href={`/study/${o}/lesson/${encodeURIComponent(n.node)}`}>{n.name}</Link>
          <p className="mt-0.5 text-muted">
            {n.gain_points === null ? "Needs a later question of the same kind to compare" : `${n.gain_points > 0 ? "+" : ""}${n.gain_points} points from your first to your latest answer`}
            {" · "}hints on {n.hinted_share}% of answers
            {n.new_context.answered ? ` · ${n.new_context.correct} of ${n.new_context.answered} right in new situations` : ""}
            {n.recalls.done ? ` · kept ${n.recalls.kept} of ${n.recalls.done} recalls` : ""}
            {n.methods.length ? ` · studied with ${n.methods.join(", ")}` : ""}</p>
        </li>))}</ul>
    </>
  );
}

const lessonHref = (o: string, node: string) => `/study/${o}/lesson/${encodeURIComponent(node)}`;

/** Every topic, week by week, with its Easy · Medium · Hard ladder. */
function WeekGrid({ o, h }: { o: string; h: Home }) {
  return (
    <section aria-labelledby="wk" className="rounded-3xl border border-line bg-surface p-5">
      <h2 id="wk" className="text-lg font-bold">Week by week</h2>
      <p className="mt-0.5 text-sm text-muted">Each topic shows the levels you passed in practice. Open one to read or practise it.</p>
      <ol className="mt-4 space-y-5">
        {h.weeks.map((w) => (
          <li key={w.id}>
            <p className="flex items-baseline justify-between gap-3"><span className="font-semibold">{w.name}</span>
              <span className="tabular text-sm text-muted">{w.topics.filter((t) => t.status === "strong" || t.status === "developing").length}/{w.topics.length} past Medium</span></p>
            <ul className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {w.topics.map((t) => (
                <li key={t.node}>
                  <Link href={lessonHref(o, t.node)} className={`flex min-h-14 items-center gap-3 rounded-2xl border px-3 py-2 hover:border-ink ${t.status === "weak" ? "border-marker-strong bg-marker/25" : "border-line"}`}>
                    <Ladder passed={t.passed} stopped={t.stopped_at} />
                    <span className="min-w-0 flex-1"><span className="block truncate font-semibold leading-snug">{t.name}</span>
                      <span className="block text-sm text-muted">{STATE_LABEL[t.status]}</span></span>
                  </Link>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </section>
  );
}

function CoursePlan({ o, picker }: { o: string; picker?: React.ReactNode }) {
  const t = useT();
  const home = useQuery(`home:${o}`, () => call<Home>("GET", `/api/v1/me/home?offering_id=${o}`));
  const map = useQuery(`map:${o}`, () => call<MapData>("GET", `/api/v1/offerings/${o}/my-map`));
  const plan = useQuery(`plan:${o}`, () => call<Plan>("GET", `/api/v1/me/plan?offering_id=${o}`));
  const [open, setOpen] = useState<string>();
  if (home.loading || map.loading || plan.loading) return <Loading />;
  const err = home.error ?? map.error ?? plan.error;
  if (err) return <ErrorState error={err} onRetry={() => { home.reload(); map.reload(); plan.reload(); }} />;
  const h = home.data!, m = map.data!, p = plan.data!;
  const name = (id: string) => m.nodes.find((n) => n.id === id)?.name ?? id;
  const shown = m.nodes.filter((n) => n.status && n.status !== "unknown");
  const again = h.weeks.flatMap((w) => w.topics).filter((t) => t.status === "weak");
  const card = "rounded-3xl border border-line bg-surface p-5";
  const done = h.counts.strong + h.counts.developing;
  return (
    <div className="space-y-6">
      <StudentHero kicker={t("Progress")} title={h.game ? `Level ${h.game.level}: ${h.game.name}` : "Your progress"}
        lead={`${done} of ${h.counts.total} topics past Medium${h.activity?.streak ? ` · ${h.activity.streak}-day streak` : ""}`}
        aside={<>
          <Ring value={done / (h.counts.total || 1)} size={112} stroke={11} label={`${done} of ${h.counts.total} topics past Medium`}>
            <span><b className="block text-[26px] font-bold leading-none tabular">{Math.round((100 * done) / (h.counts.total || 1))}%</b><span className="text-xs text-white/70">of the course</span></span></Ring>
          {h.game && <LevelBar g={h.game} />}
        </>}>{picker}</StudentHero>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
        <WeekGrid o={o} h={h} />
        <aside className="space-y-4">
          <ProgressCard h={h} />
          {h.game && <Badges g={h.game} />}
          <MannerCard o={o} />
          <MistakesCard o={o} />
          {p.next && p.goal && (
            <section className="rounded-3xl bg-ink p-5 text-white">
              <p className="flex items-center gap-2 text-sm font-semibold text-marker"><Compass aria-hidden="true" size={16} />Suggested next</p>
              <p className="mt-2 text-lg font-bold leading-snug">{ACTION_TEXT[p.next.action] ?? p.next.action}: {name(p.next.target)}</p>
              <p className="mt-1 text-sm text-white/75">{reason(p.next.reason)}</p>
              <Link href={lessonHref(o, p.next.target)} className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-full bg-marker px-5 font-semibold text-ink hover:bg-marker-strong">Open<ArrowRight aria-hidden="true" size={17} /></Link>
            </section>
          )}
          <section className={card}>
            <h2 className="flex items-center gap-2 font-bold"><CalendarClock aria-hidden="true" size={18} className="text-teal" />Revision</h2>
            {p.due.length ? <><p className="mt-1 text-sm text-muted">{p.due.length} topic{p.due.length > 1 ? "s are" : " is"} due for a short recall.</p>
              <Link href={`/revise?offering=${o}`} className="mt-3 inline-flex min-h-10 items-center rounded-full bg-teal px-4 text-sm font-semibold text-white hover:bg-teal-strong">Revise now</Link></>
              : <p className="mt-1 text-sm text-muted">Nothing due. Topics you master come back here for a quick recall.</p>}
          </section>
          {(again.length > 0 || p.support.length > 0) && (
            <section className={card}>
              <h2 className="flex items-center gap-2 font-bold"><RotateCcw aria-hidden="true" size={18} className="text-teal" />Practise again</h2>
              <ul className="mt-2 space-y-1.5 text-sm">{[...new Set([...again.map((t) => t.node), ...p.support])].map((n) => (
                <li key={n}><Link href={`/practice?offering=${o}&node=${encodeURIComponent(n)}`} className="font-semibold text-teal-strong hover:underline">{name(n)}</Link></li>))}</ul>
            </section>
          )}
        </aside>
      </div>
      <details className="group rounded-3xl border border-line bg-surface p-5">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 font-bold [&::-webkit-details-marker]:hidden">
          <span className="flex items-center gap-2"><History aria-hidden="true" size={18} className="text-teal" />Detailed record</span>
          <ChevronDown aria-hidden="true" size={18} className="text-muted transition-transform group-open:rotate-180" /></summary>
        <p className="mt-1 text-sm text-muted">What your answers show for each topic, how you changed since you started, and why each suggestion was made. Test marks are kept separately.</p>
        <h3 className="mt-5 font-semibold">What your answers show</h3>
        <p className="text-sm text-muted">{m.summary.verified} verified · {m.summary.developing + m.summary.learning} in progress · {m.summary.support} need support · {m.summary.unknown} not yet checked</p>
        {shown.length ? <ul className="mt-2 divide-y divide-line">{shown.map((n) => <li key={n.id} className="flex items-center justify-between gap-2 py-2 text-sm"><Link href={lessonHref(o, n.id)} className="hover:underline">{n.name}</Link><span className="flex items-center gap-2 text-muted">{n.evidence} answer{n.evidence === 1 ? "" : "s"}<StatusPill status={n.status!} /></span></li>)}</ul>
          : <p className="mt-2 text-sm text-muted">No answers yet.</p>}
        <LearningGain o={o} />
        <div className="mt-6"><LearningRecord o={o} /></div>
        {p.recent.length > 0 && <>
          <h3 className="mt-6 font-semibold">Why each suggestion was made</h3>
          <ul className="mt-2 space-y-2">{p.recent.map((d) => (
            <li key={d.id}><button className="flex w-full flex-wrap items-center justify-between gap-2 text-left text-sm" aria-expanded={open === d.id} onClick={() => setOpen(open === d.id ? undefined : d.id)}>
              <span><b>{name(d.node)}</b> · {ACTION_TEXT[d.action] ?? d.action}</span><span className="tabular text-muted">{new Date(d.at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</span></button>
              {open === d.id && <DecisionDetail id={d.id} />}</li>))}</ul></>}
      </details>
    </div>
  );
}

export default function Page() {
  const enr = useQuery("enrollments", () => call<{ offering_id: string; course_code: string; course_title: string }[]>("GET", "/api/v1/me/enrollments"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? enr.data?.[0]?.offering_id;
  return (
    <StudentShell wide>
      {enr.loading ? <Loading /> : !o ? <Empty title="No courses yet">You will see progress once you are enrolled.</Empty>
        : <CoursePlan key={o} o={o} picker={(enr.data?.length ?? 0) > 1 && <select aria-label="Course" className="rounded-lg border border-white/20 bg-white px-2 py-1 text-ink" value={o} onChange={(e) => setPick(e.target.value)}>{enr.data!.map((x) => <option key={x.offering_id} value={x.offering_id}>{x.course_code} · {x.course_title}</option>)}</select>} />}
    </StudentShell>
  );
}

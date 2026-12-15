"use client";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { type CoGroup, CoTopicChart, Legend, StudentTopicGrid, TopicVerdicts } from "@/components/performance-charts";

type Stage = "easy" | "medium" | "hard";
type Group = "needs_support" | "on_track" | "strong" | "not_started";
type TopicRow = { node: string; name: string; status: "weak" | "developing" | "strong"; passed: number; stopped_at: Stage | null; attempts: number; earlier_best: number | null; recovered: boolean };
type Learner = { id: string; name: string; group: Group; topics_practised: number; funnel: Record<Stage, number>; first_answers: Record<Stage, { right: number; total: number }>;
  weak: string[]; strong: string[]; recovered: string[]; revise_first: { node: string; name: string; missed: number }[]; topics: TopicRow[] };
type Perf = { offering: { title: string }; policy: string; note: string; groups: { group: Group; rule: string; count: number }[];
  funnel: { practised: number } & Record<Stage, number>; learners: Learner[];
  topics: { node: string; name: string; learners: number; easy: number; medium: number; hard: number; passed_all: number }[]; by_co: CoGroup[] };

const STAGES: Stage[] = ["easy", "medium", "hard"];
const CAP: Record<Stage, string> = { easy: "Easy", medium: "Medium", hard: "Hard" };
const GROUP: Record<Group, { label: string; tone: "warn" | "neutral" | "teal" | "lavender" }> = {
  needs_support: { label: "Needs support", tone: "warn" }, on_track: { label: "On track", tone: "lavender" },
  strong: { label: "Strong", tone: "teal" }, not_started: { label: "Not started", tone: "neutral" } };
const pct = (a: number, b: number) => (b ? Math.round((a * 100) / b) : 0);
const few = (xs: string[]) => (xs.length > 3 ? `${xs.slice(0, 3).join(" · ")} · and ${xs.length - 3} more` : xs.join(" · "));

function result(t: TopicRow) {
  if (t.passed === 3) return "Passed all three levels";
  if (t.stopped_at) return `Stopped at ${CAP[t.stopped_at]}`;
  return `${CAP[STAGES[t.passed - 1]]} passed; ${CAP[STAGES[t.passed]]} not tried yet`;
}

/** Easy → Medium → Hard as three bars: how many of the topics practised got past each level. */
function Funnel({ f, of, compact }: { f: Record<Stage, number>; of: number; compact?: boolean }) {
  return (
    <div className={compact ? "flex min-w-40 items-end gap-1" : "grid gap-2"}>
      {STAGES.map((s) => compact ? (
        <div key={s} className="flex-1" title={`${CAP[s]} passed in ${f[s]} of ${of} topics`}>
          <div className="h-2 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-teal" style={{ width: `${pct(f[s], of)}%` }} /></div>
          <p className="mt-0.5 text-center text-[11px] tabular-nums text-muted">{CAP[s][0]} {f[s]}/{of}</p>
        </div>
      ) : (
        <div key={s} className="grid grid-cols-[8rem_1fr_6rem] items-center gap-3 text-sm">
          <span className="font-semibold">{CAP[s]} passed</span>
          <div className="h-3 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-teal" style={{ width: `${pct(f[s], of)}%` }} /></div>
          <span className="tabular-nums text-muted">{f[s]} of {of} ({pct(f[s], of)}%)</span>
        </div>
      ))}
    </div>
  );
}

function Detail({ l }: { l: Learner }) {
  return (
    <div className="grid gap-4 bg-canvas p-4 lg:grid-cols-[2fr_1fr]">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th className="py-1">Topic</th><th>Latest practice</th><th>Tries</th><th /></tr></thead>
          <tbody>{l.topics.map((t) => (
            <tr key={t.node} className="border-t border-line align-top">
              <td className="py-1.5 pr-3">{t.name}</td>
              <td className={t.status === "weak" ? "font-semibold text-st-support" : t.status === "strong" ? "font-semibold text-teal-strong" : ""}>{result(t)}</td>
              <td className="tabular-nums">{t.attempts}</td>
              <td>{t.recovered && <Badge tone="teal">Recovered</Badge>}</td>
            </tr>))}</tbody></table>
      </div>
      <div className="space-y-3 text-sm">
        <div><h4 className="font-semibold">First answers right, by level</h4>
          <ul className="mt-1">{STAGES.map((s) => { const a = l.first_answers[s]; return <li key={s} className="tabular-nums">{CAP[s]}: {a.right} of {a.total}{a.total ? ` (${pct(a.right, a.total)}%)` : ""}</li>; })}</ul></div>
        {!!l.revise_first.length && <div><h4 className="font-semibold">Earlier topics to revise first</h4>
          <ul className="mt-1 list-disc pl-5">{l.revise_first.map((g) => <li key={g.node}>{g.name} <span className="text-muted">(missed {g.missed} harder question{g.missed > 1 ? "s" : ""})</span></li>)}</ul></div>}
        {!!l.strong.length && <div><h4 className="font-semibold">Strong in</h4><p>{l.strong.join(" · ")}</p></div>}
      </div>
    </div>
  );
}

function Report({ o }: { o: string }) {
  const q = useQuery(`perf:${o}`, () => call<Perf>("GET", `/api/v1/faculty/cohorts/${o}/performance`));
  const [only, setOnly] = useState<Group>();
  const [open, setOpen] = useState<string>();
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const r = q.data!;
  const rows = r.learners.filter((l) => !only || l.group === only);
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {r.groups.map((g) => (
          <button key={g.group} type="button" aria-pressed={only === g.group} onClick={() => setOnly(only === g.group ? undefined : g.group)}
            className={`rounded-xl border bg-surface p-4 text-left transition ${only === g.group ? "border-ink ring-2 ring-ink" : "border-line hover:border-ink/40"}`}>
            <div className="flex items-baseline justify-between"><Badge tone={GROUP[g.group].tone}>{GROUP[g.group].label}</Badge><span className="text-3xl font-bold tabular-nums">{g.count}</span></div>
            <p className="mt-2 text-xs text-muted">{g.rule}</p>
          </button>))}
      </div>

      <Card aria-label="Topics by CO">
        <h2 className="font-bold">Topics by CO</h2>
        <p className="mb-3 text-sm text-muted">Every topic in syllabus order. Each bar is the whole class: how many students are weak, developing or strong in it, from their latest practice.</p>
        <CoTopicChart groups={r.by_co} />
      </Card>

      <TopicVerdicts groups={r.by_co} />

      <Card aria-label="Class funnel">
        <h2 className="font-bold">Class funnel</h2>
        <p className="mb-3 text-sm text-muted">{r.funnel.practised} topic practices by all students. How many got past each level.</p>
        {r.funnel.practised ? <Funnel f={r.funnel} of={r.funnel.practised} /> : <p className="text-sm text-muted">No practice yet.</p>}
      </Card>

      <Card aria-label="Students">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-bold">Students{only ? `: ${GROUP[only].label}` : ""}</h2>
          {only && <button type="button" className="text-sm text-teal-strong underline" onClick={() => setOnly(undefined)}>Show everyone</button>}
        </div>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead><tr className="text-xs text-muted"><th className="py-1">Student</th><th>Group</th><th>Topics</th><th>Funnel (topics passed)</th><th>Weak topics</th><th>Recovered</th></tr></thead>
            <tbody>{rows.map((l) => (
              <Fragment key={l.id}>
                <tr className="border-t border-line align-top">
                  <td className="py-2 pr-3"><button type="button" className="font-semibold text-teal-strong underline" aria-expanded={open === l.id}
                    onClick={() => setOpen(open === l.id ? undefined : l.id)} disabled={!l.topics_practised}>{l.name}</button></td>
                  <td className="pr-3"><Badge tone={GROUP[l.group].tone}>{GROUP[l.group].label}</Badge></td>
                  <td className="pr-3 tabular-nums">{l.topics_practised}</td>
                  <td className="pr-3">{l.topics_practised ? <Funnel f={l.funnel} of={l.topics_practised} compact /> : <span className="text-muted">-</span>}</td>
                  <td className="max-w-72 pr-3">{l.weak.length ? few(l.weak) : <span className="text-muted">None</span>}</td>
                  <td className="max-w-56">{l.recovered.length ? few(l.recovered) : <span className="text-muted">-</span>}</td>
                </tr>
                {open === l.id && <tr><td colSpan={6}><Detail l={l} /></td></tr>}
              </Fragment>))}</tbody>
          </table>
          {!rows.length && <p className="py-4 text-sm text-muted">No students in this group.</p>}
        </div>
      </Card>

      <Card aria-label="Students by topic">
        <h2 className="font-bold">Students by topic</h2>
        <p className="mb-3 text-sm text-muted">Each square is one student&apos;s latest practice of one topic. Point at a square for the topic name.</p>
        <div className="mb-3"><Legend /></div>
        <StudentTopicGrid groups={r.by_co} learners={r.learners} />
      </Card>
      <p className="text-xs text-muted">{r.note} Rules: {r.policy}.</p>
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const cs = useQuery("faculty-cohorts", () => call<{ id: string; title: string }[]>("GET", "/api/v1/faculty/cohorts"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? sp.get("offering") ?? cs.data?.[0]?.id;
  return (
    <AdminShell>
      <PageHeader eyebrow="Reports" title="Student performance">
        {(cs.data?.length ?? 0) > 1 && <select aria-label="Class" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>{cs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
      </PageHeader>
      {cs.loading ? <Loading /> : cs.error ? <ErrorState error={cs.error} /> : !o ? <Empty title="No classes">You are not assigned to any class.</Empty> : <Report key={o} o={o} />}
    </AdminShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

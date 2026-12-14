"use client";
import Link from "next/link";
import { useState } from "react";
import { StudentShell } from "@/components/shell";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, StatusPill } from "@/components/ui";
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
  if (q.loading) return <Loading />;
  if (q.error || !q.data!.nodes.length) return null;
  return (
    <Card aria-label="Learning gain">
      <h2 className="font-bold">What changed since you started</h2>
      <p className="text-xs text-muted">{q.data!.note}</p>
      <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th className="py-1">Concept</th><th>First → latest</th><th>New situations</th><th>Hints used</th><th>Recalls kept</th><th>Ways you studied</th></tr></thead>
        <tbody>{q.data!.nodes.map((n) => (
          <tr key={n.node} className="border-t border-line"><td className="py-1.5 pr-2"><Link className="hover:underline" href={`/study/${o}?node=${n.node}`}>{n.name}</Link></td>
            <td className="pr-2">{n.gain_points === null ? <span className="text-muted">needs a later comparable question</span> : `${n.gain_points > 0 ? "+" : ""}${n.gain_points} points (${n.comparable_pairs} pair${n.comparable_pairs > 1 ? "s" : ""})`}</td>
            <td className="pr-2">{n.new_context.answered ? `${n.new_context.correct} of ${n.new_context.answered}` : "—"}</td><td className="pr-2">{n.hinted_share}%</td>
            <td className="pr-2">{n.recalls.done ? `${n.recalls.kept} of ${n.recalls.done}` : "—"}</td><td>{n.methods.join(", ") || "—"}</td></tr>))}</tbody></table></div>
    </Card>
  );
}

function CoursePlan({ o }: { o: string }) {
  const map = useQuery(`map:${o}`, () => call<MapData>("GET", `/api/v1/offerings/${o}/my-map`));
  const plan = useQuery(`plan:${o}`, () => call<Plan>("GET", `/api/v1/me/plan?offering_id=${o}`));
  const [open, setOpen] = useState<string>();
  if (map.loading || plan.loading) return <Loading />;
  if (map.error) return <ErrorState error={map.error} onRetry={map.reload} />;
  if (plan.error) return <ErrorState error={plan.error} onRetry={plan.reload} />;
  const m = map.data!, p = plan.data!;
  const name = (id: string) => m.nodes.find((n) => n.id === id)?.name ?? id;
  const shown = m.nodes.filter((n) => n.status && n.status !== "unknown");
  return (
    <div className="space-y-4">
      {p.next && p.goal && (
        <Card>
          <p className="text-xs font-bold uppercase text-teal">Next for {name(p.goal)}</p>
          <p className="mt-1 text-lg font-semibold">{ACTION_TEXT[p.next.action] ?? p.next.action}{p.next.target !== p.goal ? `: ${name(p.next.target)}` : ""}</p>
          <p className="text-sm text-muted">{reason(p.next.reason)}</p>
          <Link href={`/study/${o}?node=${p.next.target}`} className="mt-3 inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong">Open on the map →</Link>
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <Card><h2 className="font-bold">Due for recall <Link className="text-sm font-normal text-teal underline" href={`/revise?offering=${o}`}>Revise →</Link></h2>{p.due.length ? <ul className="mt-2 text-sm">{p.due.map((n) => <li key={n}><Link className="text-teal underline" href={`/study/${o}?node=${n}`}>{name(n)}</Link></li>)}</ul> : <p className="mt-1 text-sm text-muted">Nothing due.</p>}</Card>
        <Card><h2 className="font-bold">Needs support</h2>{p.support.length ? <ul className="mt-2 text-sm">{p.support.map((n) => <li key={n}><Link className="text-teal underline" href={`/study/${o}?node=${n}`}>{name(n)}</Link></li>)}</ul> : <p className="mt-1 text-sm text-muted">Nothing flagged.</p>}</Card>
      </div>
      <Card>
        <h2 className="font-bold">Evidence by concept</h2>
        <p className="text-xs text-muted">{m.summary.verified} verified · {m.summary.developing + m.summary.learning} in progress · {m.summary.support} need support · {m.summary.unknown} not yet checked. Marks from tests are separate and not shown here.</p>
        {shown.length ? <ul className="mt-2 divide-y divide-line">{shown.map((n) => <li key={n.id} className="flex items-center justify-between gap-2 py-2 text-sm"><Link href={`/study/${o}?node=${n.id}`} className="hover:underline">{n.name}</Link><span className="flex items-center gap-2 text-xs text-muted">{n.evidence} answer(s)<StatusPill status={n.status!} /></span></li>)}</ul>
          : <Empty title="No evidence yet">Take a check from any concept on the map.</Empty>}
      </Card>
      <LearningGain o={o} />
      {p.recent.length > 0 && (
        <Card>
          <h2 className="font-bold">Why the tutor suggested what it did</h2>
          <ul className="mt-2 space-y-2">{p.recent.map((d) => (
            <li key={d.id}><button className="flex w-full flex-wrap items-center justify-between gap-2 text-left text-sm" aria-expanded={open === d.id} onClick={() => setOpen(open === d.id ? undefined : d.id)}>
              <span><b>{name(d.node)}</b> · {ACTION_TEXT[d.action] ?? d.action}</span><Badge>{new Date(d.at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</Badge></button>
              {open === d.id && <DecisionDetail id={d.id} />}</li>))}</ul>
        </Card>
      )}
    </div>
  );
}

export default function Page() {
  const t = useT();
  const enr = useQuery("enrollments", () => call<{ offering_id: string; course_code: string; course_title: string }[]>("GET", "/api/v1/me/enrollments"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? enr.data?.[0]?.offering_id;
  return (
    <StudentShell>
      <PageHeader eyebrow={t("Progress")} title={t("Progress")} />
      {enr.loading ? <Loading /> : !o ? <Empty title="No courses yet">You will see progress once you are enrolled.</Empty> : <>
        {(enr.data?.length ?? 0) > 1 && <select aria-label="Course" className="mb-4 rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>{enr.data!.map((x) => <option key={x.offering_id} value={x.offering_id}>{x.course_code} · {x.course_title}</option>)}</select>}
        <CoursePlan key={o} o={o} />
      </>}
    </StudentShell>
  );
}

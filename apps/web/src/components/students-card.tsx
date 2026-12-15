"use client";
import Link from "next/link";
import { Card } from "./ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Groups = { offering: { title: string }; groups: { group: string; count: number }[] };
/** Same colours as the learner's own progress: teal for strong, light teal on track, marker yellow for support, grey not started. */
const GROUP: Record<string, [string, string]> = {
  needs_support: ["Need support", "#f5c542"], on_track: ["On track", "#6fb8ab"], strong: ["Strong", "#0f766e"], not_started: ["Not started", "#dfe5e3"] };

/** The newest class at a glance: how many students need support, from their practice. */
export function StudentsCard({ href = "/reports/students" }: { href?: string }) {
  const cs = useQuery("faculty-cohorts", () => call<{ id: string; title: string }[]>("GET", "/api/v1/faculty/cohorts"));
  const o = cs.data?.[0]?.id;
  const q = useQuery(o ? `perf-home:${o}` : null, () => call<Groups>("GET", `/api/v1/faculty/cohorts/${o}/performance`));
  if (!o || !q.data) return null;
  const total = q.data.groups.reduce((a, g) => a + g.count, 0) || 1;
  return (
    <Card aria-label="Students" className="rounded-3xl">
      <div className="flex items-baseline justify-between gap-2"><h2 className="text-lg font-bold">Students</h2>
        <Link href={`${href}?offering=${o}`} className="text-sm font-semibold text-teal-strong hover:underline">Open report</Link></div>
      <p className="text-sm text-muted">{q.data.offering.title}</p>
      <div className="mt-4 flex h-3 gap-[2px] overflow-hidden rounded-full" role="img" aria-label={q.data.groups.map((g) => `${g.count} ${GROUP[g.group]?.[0] ?? g.group}`).join(", ")}>
        {q.data.groups.filter((g) => g.count).map((g) => <span key={g.group} style={{ width: `${(g.count * 100) / total}%`, background: GROUP[g.group]?.[1] ?? "#ccc" }} />)}
      </div>
      <ul className="mt-4 space-y-2 text-sm">{q.data.groups.map((g) => (
        <li key={g.group} className="flex items-center gap-2"><span aria-hidden="true" className="size-2.5 rounded-full" style={{ background: GROUP[g.group]?.[1] ?? "#ccc" }} />
          <span className="flex-1">{GROUP[g.group]?.[0] ?? g.group}</span><span className="tabular font-semibold">{g.count}</span></li>))}</ul>
    </Card>
  );
}

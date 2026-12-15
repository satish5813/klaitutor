"use client";
import Link from "next/link";
import { Badge, Card } from "./ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Groups = { offering: { title: string }; groups: { group: string; count: number }[] };
const GROUP: Record<string, [string, "warn" | "lavender" | "teal" | "neutral"]> = {
  needs_support: ["Need support", "warn"], on_track: ["On track", "lavender"], strong: ["Strong", "teal"], not_started: ["Not started", "neutral"] };

/** The newest class at a glance: how many students need support, from their practice. */
export function StudentsCard({ href = "/reports/students" }: { href?: string }) {
  const cs = useQuery("faculty-cohorts", () => call<{ id: string; title: string }[]>("GET", "/api/v1/faculty/cohorts"));
  const o = cs.data?.[0]?.id;
  const q = useQuery(o ? `perf-home:${o}` : null, () => call<Groups>("GET", `/api/v1/faculty/cohorts/${o}/performance`));
  if (!o || !q.data) return null;
  return (
    <Card aria-label="Students">
      <div className="flex items-baseline justify-between gap-2"><h2 className="font-bold">Students</h2>
        <Link href={`${href}?offering=${o}`} className="text-sm font-semibold text-teal">Open report</Link></div>
      <p className="text-xs text-muted">{q.data.offering.title}</p>
      <ul className="mt-2 divide-y divide-line text-sm">{q.data.groups.map((g) => (
        <li key={g.group} className="flex items-center justify-between py-2"><Badge tone={GROUP[g.group]?.[1] ?? "neutral"}>{GROUP[g.group]?.[0] ?? g.group}</Badge>
          <span className="text-lg font-bold tabular-nums">{g.count}</span></li>))}</ul>
    </Card>
  );
}

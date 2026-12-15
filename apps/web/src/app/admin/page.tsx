"use client";
import Link from "next/link";
import { ClipboardCheck, ClipboardList, type LucideIcon, MessageCircleQuestion, PenLine, ShieldCheck } from "lucide-react";
import { CourseCards } from "@/components/course-cards";
import { StudentsCard } from "@/components/students-card";
import { AdminShell } from "@/components/shell";
import { Badge, Card, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Ai = { mode: string; live_ready: boolean };
const MODE: Record<string, string> = { off: "AI off", fixture: "Sample drafts", live: "AI on" };

function Setup() {
  const ai = useQuery("ai", () => call<Ai>("GET", "/api/v1/admin/ai"));
  const units = useQuery("units", () => call<{ departments: unknown[]; programmes: unknown[] }>("GET", "/api/v1/admin/units"));
  const classes = useQuery("classes", () => call<{ learners: number; faculty: unknown[] }[]>("GET", "/api/v1/admin/classes"));
  const rows: [string, string, boolean | undefined, string][] = [
    ["AI", ai.data ? MODE[ai.data.mode] ?? ai.data.mode : "…", ai.data && ai.data.mode !== "off", "/admin/settings"],
    ["Departments & programmes", units.data ? `${units.data.departments.length} · ${units.data.programmes.length}` : "…", !!units.data?.programmes.length, "/admin/directory"],
    ["Classes", classes.data ? `${classes.data.length} classes · ${classes.data.reduce((a, c) => a + c.learners, 0)} students` : "…", !!classes.data?.length, "/admin/directory"],
  ];
  return (
    <Card aria-label="Setup">
      <h2 className="font-bold">Setup</h2>
      <ul className="mt-2 divide-y divide-line text-sm">
        {rows.map(([label, value, ok, href]) => (
          <li key={label} className="flex items-center justify-between gap-2 py-2">
            <Link href={href} className="font-semibold text-teal">{label}</Link>
            <span className="flex items-center gap-2">{value}<Badge tone={ok ? "teal" : "neutral"}>{ok ? "set" : "to do"}</Badge></span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** What needs a teacher today, for the newest class: each tile opens the queue. */
function Waiting() {
  const cs = useQuery("faculty-cohorts", () => call<{ id: string; title: string }[]>("GET", "/api/v1/faculty/cohorts"));
  const o = cs.data?.[0]?.id;
  const doubts = useQuery(o ? `w-d:${o}` : null, () => call<{ doubts: unknown[]; drafts: unknown[] }>("GET", `/api/v1/faculty/doubts?offering_id=${o}&status=awaiting_faculty`));
  const written = useQuery(o ? `w-w:${o}` : null, () => call<unknown[]>("GET", `/api/v1/faculty/offerings/${o}/written-answers?marked=false`));
  const grading = useQuery(o ? `w-g:${o}` : null, () => call<unknown[]>("GET", `/api/v1/faculty/grading?offering_id=${o}&status=submitted`));
  const tests = useQuery(o ? `w-t:${o}` : null, () => call<{ submitted: number; released: number }[]>("GET", `/api/v1/faculty/offerings/${o}/tests`));
  const reviews = useQuery(o ? `w-r:${o}` : null, () => call<{ incidents: unknown[]; access_requests: unknown[] }>("GET", `/api/v1/faculty/incidents?offering_id=${o}`));
  if (!o) return null;
  const tiles: [string, string, number | undefined, LucideIcon][] = [
    ["Learner questions", `/faculty?offering=${o}`, doubts.data && doubts.data.doubts.length + doubts.data.drafts.length, MessageCircleQuestion],
    ["Written answers to mark", `/faculty/written?offering=${o}`, written.data?.length, PenLine],
    ["Coursework to grade", `/faculty/grading?offering=${o}`, grading.data?.length, ClipboardCheck],
    ["Test results to release", `/faculty/tests?offering=${o}`, tests.data?.reduce((n, t) => n + t.submitted - t.released, 0), ClipboardList],
    ["Test sessions to review", `/faculty/incidents?offering=${o}`, reviews.data && reviews.data.incidents.length + reviews.data.access_requests.length, ShieldCheck],
  ];
  return (
    <section aria-labelledby="wait" className="mb-8">
      <h2 id="wait" className="mb-3 text-lg font-bold">Waiting for you</h2>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {tiles.map(([label, href, n, I]) => (
          <li key={label}>
            <Link href={href} className={`flex h-full items-center gap-4 rounded-3xl border p-4 hover:border-ink ${n ? "border-marker-strong bg-marker/25" : "border-line bg-surface"}`}>
              <span className={`grid size-11 shrink-0 place-items-center rounded-2xl ${n ? "bg-ink text-marker" : "bg-canvas text-muted"}`}><I aria-hidden="true" size={20} /></span>
              <span><span className="tabular block text-2xl font-bold leading-none">{n ?? "…"}</span><span className="mt-1 block text-sm text-muted">{label}</span></span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function Home() {
  const { me } = useSession();
  return (
    <AdminShell>
      <PageHeader title={`Welcome, ${me?.display_name ?? ""}`} lead="What needs you first, then your courses and how your students are doing.">
        {hasRole(me, "admin", "coordinator") && <Link href="/admin/courses/new" className="rounded-full bg-teal px-5 py-2.5 font-semibold text-white hover:bg-teal-strong">New course</Link>}
      </PageHeader>
      {hasRole(me, "faculty", "coordinator", "admin") && <Waiting />}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section aria-label="Your courses">
          <h2 className="mb-3 text-lg font-bold">Your courses and their next step</h2>
          <CourseCards />
        </section>
        <div className="space-y-4">
          {hasRole(me, "admin", "coordinator", "auditor") && <Setup />}
          <StudentsCard />
        </div>
      </div>
    </AdminShell>
  );
}

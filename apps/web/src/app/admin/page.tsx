"use client";
import Link from "next/link";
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

export default function Home() {
  const { me } = useSession();
  return (
    <AdminShell>
      <PageHeader eyebrow="Staff workspace" title={`Welcome, ${me?.display_name ?? ""}`}>
        {hasRole(me, "admin", "coordinator") && <Link href="/admin/courses/new" className="rounded-xl bg-teal px-4 py-2 font-semibold text-white">New course</Link>}
      </PageHeader>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-label="Your courses">
          <h2 className="mb-2 font-bold">Your courses and their next step</h2>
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

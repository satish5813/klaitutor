"use client";
import Link from "next/link";
import { AdminShell } from "@/components/shell";
import { CourseCards } from "@/components/course-cards";
import { PageHeader } from "@/components/ui";
import { hasRole, useSession } from "@/lib/session";

export default function Courses() {
  const { me } = useSession();
  return (
    <AdminShell>
      <PageHeader eyebrow="Courses" title="Courses">
        {hasRole(me, "admin", "coordinator") && <Link href="/admin/courses/new" className="rounded-xl bg-teal px-4 py-2 font-semibold text-white">New course</Link>}
      </PageHeader>
      <CourseCards manage />
    </AdminShell>
  );
}

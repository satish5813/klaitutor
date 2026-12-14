"use client";
import { CourseTiles } from "@/components/course-tiles";
import { StudentShell } from "@/components/shell";
import { PageHeader } from "@/components/ui";
import { useT } from "@/lib/i18n";

export default function Learn() {
  const t = useT();
  return (
    <StudentShell>
      <PageHeader eyebrow="Learn" title={t("Your courses")} />
      <p className="mb-6 max-w-2xl text-muted">Open a course to see its full concept map first. Pick any concept to see what it needs, what it unlocks and your next step.</p>
      <CourseTiles />
    </StudentShell>
  );
}

"use client";
import { CourseTiles } from "@/components/course-tiles";
import { StudentShell } from "@/components/shell";
import { PageHeader } from "@/components/ui";
import { useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";

export default function Home() {
  const t = useT();
  const { me } = useSession();
  return (
    <StudentShell>
      <PageHeader eyebrow={me ? `Welcome, ${me.display_name}` : undefined} title={t("Your courses")} />
      <CourseTiles />
    </StudentShell>
  );
}

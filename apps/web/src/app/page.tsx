"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CourseTiles } from "@/components/course-tiles";
import { pending, type Readiness } from "@/components/readiness-card";
import { StudentShell } from "@/components/shell";
import { Loading, PageHeader } from "@/components/ui";
import { api, call, unwrap } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";

/** A learner with a prerequisite check still to do goes straight to it: it comes before the course. */
function useCheckFirst() {
  const router = useRouter();
  const [looking, setLooking] = useState(true);
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        for (const e of await unwrap(api.GET("/api/v1/enrollments"))) {
          if (!e.version_id) continue;
          if (pending(await call<Readiness>("GET", `/api/v1/offerings/${e.offering_id}/readiness`))) {
            if (live) router.replace(`/learn?offering=${e.offering_id}`);
            return;
          }
        }
      } catch { /* the course list below shows any error */ }
      if (live) setLooking(false);
    })();
    return () => { live = false; };
  }, [router]);
  return looking;
}

export default function Home() {
  const t = useT();
  const { me } = useSession();
  const looking = useCheckFirst();
  return (
    <StudentShell>
      {looking ? <Loading /> : <>
        <PageHeader eyebrow={me ? `Welcome, ${me.display_name}` : undefined} title={t("Your courses")} />
        <CourseTiles />
      </>}
    </StudentShell>
  );
}

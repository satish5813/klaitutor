"use client";
import Link from "next/link";
import { api, unwrap } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import { Badge, Card, Empty, ErrorState, Loading } from "./ui";

export function CourseTiles() {
  const t = useT();
  const q = useQuery("enrollments", () => unwrap(api.GET("/api/v1/enrollments")));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (!q.data?.length) return <Empty title="No courses yet">When your institution enrols you, your courses appear here.</Empty>;
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {q.data.map((e) => (
        <li key={e.offering_id}>
          <Card as="article" className="flex h-full flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-xs text-muted">{e.course_code}</span>
              {e.is_demo && <Badge tone="demo">Demo</Badge>}
            </div>
            <h2 className="text-lg font-bold leading-snug">{e.course_title}</h2>
            <p className="text-sm text-muted">{e.offering_title}{e.version_label ? ` · ${e.version_label}` : ""}</p>
            <div className="mt-auto pt-2">
              {e.version_id ? (
                <Link href={`/study/${e.offering_id}/syllabus`} className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 py-2.5 font-semibold text-white hover:bg-teal-strong">
                  {t("Study course")} →
                </Link>
              ) : (
                <p className="text-sm text-muted">The course release has not been published yet.</p>
              )}
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}

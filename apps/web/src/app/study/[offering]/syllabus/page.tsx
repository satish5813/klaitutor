"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { StudentShell } from "@/components/shell";
import type { Lesson } from "@/components/lesson-view";
import { SyllabusMap, type SyllabusMapT } from "@/components/syllabus-map";
import { ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Data = SyllabusMapT & { course: { code: string; title: string } };
type Assets = { lessons: { level: string; language: string; content: Lesson }[] };

export default function SyllabusPage() {
  const { offering } = useParams<{ offering: string }>();
  const q = useQuery(`syllabus-map:${offering}`, () => call<Data>("GET", `/api/v1/offerings/${offering}/syllabus-map`));
  return (
    <StudentShell wide>
      <PageHeader eyebrow={q.data ? `${q.data.course.code} ${q.data.course.title}` : undefined} title="Your syllabus">
        <p className="max-w-3xl text-muted">Week by week, under the outcome (CO) it serves. Each column lists what to know first from earlier courses.
          Choose a topic to see what it needs and read those notes; then open its notes and take its topic exam.{" "}
          <Link className="font-semibold text-teal hover:underline" href={`/study/${offering}`}>All topics as a list</Link></p>
      </PageHeader>
      {q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : !q.data ? <Loading />
        : <SyllabusMap data={q.data} topicHref={(n) => `/study/${offering}/lesson/${n}`}
          examHref={(n) => `/ladder?offering=${offering}&node=${encodeURIComponent(n)}`}
          notesFor={(n) => call<Assets>("GET", `/api/v1/nodes/${encodeURIComponent(n)}/assets?offering_id=${offering}&language=en`)
            .then((d) => (d.lessons.find((l) => l.language === "en" && l.level === "standard") ?? d.lessons[0])?.content ?? null)} />}
    </StudentShell>
  );
}

"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { StudentShell } from "@/components/shell";
import { SyllabusMap, type SyllabusMapT } from "@/components/syllabus-map";
import { ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Data = SyllabusMapT & { course: { code: string; title: string } };

export default function SyllabusPage() {
  const { offering } = useParams<{ offering: string }>();
  const q = useQuery(`syllabus-map:${offering}`, () => call<Data>("GET", `/api/v1/offerings/${offering}/syllabus-map`));
  return (
    <StudentShell wide>
      <PageHeader eyebrow={q.data ? `${q.data.course.code} ${q.data.course.title}` : undefined} title="Your syllabus by CO">
        <p className="max-w-3xl text-muted">The syllabus exactly as your course page gives it. Choose a topic to see what to know first.{" "}
          <Link className="font-semibold text-teal hover:underline" href={`/study/${offering}`}>Back to study</Link></p>
      </PageHeader>
      {q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : !q.data ? <Loading />
        : <SyllabusMap data={q.data} topicHref={(n) => `/study/${offering}/lesson/${n}`}
          examHref={(n) => `/ladder?offering=${offering}&node=${encodeURIComponent(n)}`} />}
    </StudentShell>
  );
}

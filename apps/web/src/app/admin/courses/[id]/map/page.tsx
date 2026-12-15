"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { CourseSteps } from "@/components/course-steps";
import { AdminShell } from "@/components/shell";
import { SyllabusMap, type SyllabusMapT } from "@/components/syllabus-map";
import { ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

export default function CourseMapPage() {
  return <Suspense><CourseMap /></Suspense>;
}

function CourseMap() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const course = useQuery(`course:${id}`, () => call<Course>("GET", `/api/v1/courses/${id}`));
  const versionId = params.get("version") ?? course.data?.versions.at(-1)?.id;
  const map = useQuery(versionId ? `course-map:${versionId}` : null, () => call<SyllabusMapT>("GET", `/api/v1/versions/${versionId}/course-map`));
  return (
    <AdminShell>
      {course.data && versionId && <CourseSteps courseId={id} courseCode={course.data.code} versionId={versionId} />}
      <PageHeader eyebrow={course.data?.code} title="Syllabus and prerequisites by CO">
        <p className="max-w-3xl text-muted">Every topic is a line of the course page syllabus, in its CO and week. Choose a topic to see what it needs first and why;
          each link quotes the course page. {map.data && <>{map.data.links} links{map.data.evidence_missing ? `, ${map.data.evidence_missing} without evidence` : ""}.</>}{" "}
          <Link className="font-semibold text-teal hover:underline" href={`/admin/graph?version=${versionId ?? ""}`}>Edit links</Link></p>
      </PageHeader>
      {map.error ? <ErrorState error={map.error} onRetry={map.reload} /> : !map.data ? <Loading /> : <SyllabusMap data={map.data} />}
    </AdminShell>
  );
}

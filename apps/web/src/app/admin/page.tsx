"use client";
import Link from "next/link";
import { AdminShell } from "@/components/shell";
import { Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api, unwrap } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Org = { courses: { id: string; code: string; title: string }[]; offerings: { id: string; external_id: string; title: string; current_version_id: string | null }[] };

export default function AdminHome() {
  const q = useQuery("org", () => unwrap(api.GET("/api/v1/admin/org")) as Promise<Org>);
  return (
    <AdminShell>
      <PageHeader eyebrow="Staff workspace" title="Courses and offerings" />
      {q.loading && <Loading />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="font-bold">Courses</h2>
            <ul className="mt-3 divide-y divide-line">
              {q.data.courses.map((c) => (
                <li key={c.id} className="flex items-center justify-between py-2">
                  <span><span className="font-mono text-xs text-muted">{c.code}</span> {c.title}</span>
                  <Link className="text-sm font-semibold text-teal" href={`/admin/courses/${c.id}/structure`}>Structure</Link>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <h2 className="font-bold">Offerings</h2>
            <ul className="mt-3 divide-y divide-line">
              {q.data.offerings.map((o) => (
                <li key={o.id} className="py-2"><span className="font-mono text-xs text-muted">{o.external_id}</span> {o.title} {o.current_version_id ? "" : <span className="text-xs text-st-developing">· no published release</span>}</li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </AdminShell>
  );
}

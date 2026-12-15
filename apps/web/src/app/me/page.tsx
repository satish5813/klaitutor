"use client";
import { StudentShell } from "@/components/shell";
import { Badge, Card, PageHeader } from "@/components/ui";
import { useSession } from "@/lib/session";

export default function MePage() {
  const { me } = useSession();
  return (
    <StudentShell>
      <PageHeader eyebrow="Account" title={me?.display_name ?? ""} />
      <Card>
        <dl className="grid gap-3 sm:grid-cols-2">
          <div><dt className="text-sm text-muted">Email</dt><dd>{me?.email}</dd></div>
          <div><dt className="text-sm text-muted">Institution</dt><dd>{me?.tenant}</dd></div>
          <div><dt className="text-sm text-muted">Roles</dt><dd className="flex flex-wrap gap-1">{me?.roles.length ? me.roles.map((r, i) => <Badge key={i}>{r.role}{r.offering_id || r.cohort_id ? " (scoped)" : ""}</Badge>) : <Badge>learner</Badge>}</dd></div>
          {me?.is_demo && <div><dt className="text-sm text-muted">Account type</dt><dd><Badge tone="demo">Demo account</Badge></dd></div>}
        </dl>
      </Card>
    </StudentShell>
  );
}

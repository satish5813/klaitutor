"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { FeedPreview, type Preview } from "@/components/feed-preview";
import { Badge, Button, Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Status = { status: { provider: string; available: boolean; label: string }; writes_to_erp: boolean;
  runs: { id: string; source: string; counts: Record<string, number>; conflicts: unknown[]; created_at: string }[] };

function Run({ x }: { x: Status["runs"][number] }) {
  const changed = Object.entries(x.counts).filter(([, v]) => v);
  return (
    <li className="flex flex-wrap justify-between gap-2 border-t border-line py-2">
      <span><span className="tabular">{ist(x.created_at)}</span> · {x.source}</span>
      <span className="text-muted">{changed.length ? changed.map(([k, v]) => `${v} ${k}`).join(" · ") : "no changes"}</span>
    </li>
  );
}

export default function Page() {
  const st = useQuery("erp", () => call<Status>("GET", "/api/v1/integrations/erp"));
  const { me } = useSession();
  const [feed, setFeed] = useState<unknown>();
  const [fileName, setFileName] = useState<string>();
  const [pv, setPv] = useState<Preview>();
  const [err, setErr] = useState<ApiErr>();
  const [done, setDone] = useState<string>();
  const run = async () => {
    setErr(undefined); setDone(undefined);
    try { setPv(await call<Preview>("POST", "/api/v1/integrations/erp/preview", feed ? { feed } : {})); } catch (e) { setErr(e as ApiErr); }
  };
  const apply = async () => {
    if (!pv || !window.confirm(`Apply ${pv.counts.create + pv.counts.link + pv.counts.update} changes? Conflicts are skipped and nothing is deleted.`)) return;
    try {
      const r = await call<{ replayed: boolean }>("POST", "/api/v1/integrations/erp/sync", { feed_hash: pv.feed_hash, ...(feed ? { feed } : {}) });
      setDone(r.replayed ? "This feed was already applied; nothing was repeated." : "Applied."); setPv(undefined); st.reload();
    } catch (e) { setErr(e as ApiErr); }
  };
  const load = async (f?: File) => {
    if (!f) return;
    try { setFeed(JSON.parse(await f.text())); setFileName(f.name); setPv(undefined); } catch { setErr(new ApiErr(400, "bad_file", "That file is not a JSON feed.")); }
  };
  if (st.loading) return <AdminShell><Loading /></AdminShell>;
  if (st.error) return <AdminShell><ErrorState error={st.error} onRetry={st.reload} /></AdminShell>;
  const s = st.data!;
  return (
    <AdminShell>
      <PageHeader eyebrow="Integrations" title="ERP sync preview" />
      <Card aria-label="Source">
        <p className="text-sm"><Badge tone={s.status.provider === "fixture" ? "demo" : s.status.available ? "teal" : "neutral"}>{s.status.provider}</Badge> {s.status.label}</p>
        <p className="mt-1 text-xs text-muted">No ERP connection is needed: staff can enter students, faculty, classes and enrolments under <a className="underline" href="/admin/directory">Students &amp; classes</a>. Read-only: this never writes to the ERP and never deletes people or enrolments here. Records missing from the feed are listed for you to decide.</p>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <label className="text-teal underline">Upload an exported feed (JSON)<input type="file" accept="application/json,.json" className="sr-only" onChange={(e) => load(e.target.files?.[0])} /></label>
          {fileName && <span>{fileName} <button className="underline" onClick={() => { setFeed(undefined); setFileName(undefined); setPv(undefined); }}>clear</button></span>}
          <Button onClick={run} disabled={!hasRole(me, "admin", "coordinator") || (!feed && !s.status.available)}>Preview{feed ? " uploaded feed" : ""}</Button>
        </div>
        {err && <div className="mt-2"><ErrorState error={err} /></div>}
        {done && <p role="status" className="mt-2 text-sm">{done}</p>}
      </Card>
      {pv && <FeedPreview pv={pv} canApply={hasRole(me, "admin")} onApply={apply} idLabel="ERP record" />}
      <Card aria-label="Sync history" className="mt-4"><h2 className="font-bold">Sync history</h2>{s.runs.length ? <><ul className="mt-2 text-sm">{s.runs.slice(0, 8).map((x) => <Run key={x.id} x={x} />)}</ul>
        {s.runs.length > 8 && <details className="text-sm"><summary className="cursor-pointer py-2 font-semibold text-teal-strong">Show {s.runs.length - 8} older syncs</summary>
          <ul>{s.runs.slice(8).map((x) => <Run key={x.id} x={x} />)}</ul></details>}</> : <p className="mt-1 text-sm text-muted">No syncs yet.</p>}</Card>
    </AdminShell>
  );
}

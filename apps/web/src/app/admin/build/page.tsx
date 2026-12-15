"use client";
import { Suspense, useState } from "react";
import { rupees } from "@/components/ai-meter";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Job, KNode } from "@/lib/types";

type Estimate = { nodes: number; jobs: number; tokens: { input: number; output: number }; ai_mode: string; cost_paise: string | null; notes: string[]; added_prerequisites?: string[] };
type BuildT = { id: string; status: string; options: { node_ids: string[]; formats: string[] }; totals: { jobs: number; by_status: Record<string, number>; model_calls: number; usage_paise: string; settled_paise: string; reconciled: boolean }; jobs?: (Job & { payload: Record<string, string> })[] };

function Builder({ versionId }: { versionId: string }) {
  const outline = useQuery(`ol:${versionId}`, () => call<{ nodes: KNode[]; version: { status: string } }>("GET", `/api/v1/versions/${versionId}/outline`));
  const list = useQuery(`builds:${versionId}`, () => call<BuildT[]>("GET", `/api/v1/builds?version_id=${versionId}`));
  const [picked, setPicked] = useState<string[]>([]);
  const [formats, setFormats] = useState(["lesson", "slides", "mindmap"]);
  const [prereq, setPrereq] = useState(true);
  const [language, setLanguage] = useState("en");
  const [depth, setDepth] = useState("standard");
  const [est, setEst] = useState<Estimate>();
  const [open, setOpen] = useState<BuildT>();
  const [err, setErr] = useState<ApiErr>();
  const body = { version_id: versionId, node_ids: picked, formats, language, depth, prerequisites: prereq };
  const act = async (fn: () => Promise<unknown>) => { setErr(undefined); try { await fn(); } catch (x) { setErr(x as ApiErr); } };
  if (outline.loading) return <Loading />;
  if (outline.error) return <ErrorState error={outline.error} onRetry={outline.reload} />;
  const concepts = outline.data!.nodes.filter((n) => n.kind === "concept" || n.kind === "foundation");
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <h2 className="font-bold">Plan a build</h2>
        <p className="mt-1 text-sm text-muted">Extraction → approved structure → estimate → draft material → dependent assets → checks. Human approval and release happen in Release review. Teaching videos are never generated.</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" onClick={() => act(() => call("POST", `/api/v1/versions/${versionId}/approve-structure`))}>Approve structure</Button>
          <Button size="sm" variant="ghost" onClick={() => setPicked(concepts.slice(0, 3).map((c) => c.id))}>Pick a 3-concept pilot</Button>
        </div>
        <fieldset className="mt-3"><legend className="text-sm font-semibold">Concepts ({picked.length} selected)</legend>
          <ul className="mt-2 grid max-h-64 grid-cols-1 gap-1 overflow-auto text-sm sm:grid-cols-2">
            {concepts.map((n) => (
              <li key={n.id}><label className="flex items-center gap-2"><input type="checkbox" checked={picked.includes(n.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, n.id] : picked.filter((x) => x !== n.id))} /><span className="font-mono text-xs text-muted">{n.id}</span> {n.name}</label></li>
            ))}
          </ul>
        </fieldset>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          <Field id="lang" label="Language"><select id="lang" className={inputCls} value={language} onChange={(e) => setLanguage(e.target.value)}><option value="en">English</option><option value="te">Telugu</option></select></Field>
          <Field id="depth" label="Depth"><select id="depth" className={inputCls} value={depth} onChange={(e) => setDepth(e.target.value)}><option>foundation</option><option>standard</option><option>advanced</option></select></Field>
          <fieldset><legend className="text-sm font-semibold">Formats</legend>{([["lesson", "Lesson"], ["slides", "Slides (PPTX)"], ["mindmap", "Mind map"]] as const).map(([f, label]) => <label key={f} className="mr-3 block text-sm"><input type="checkbox" checked={formats.includes(f)} onChange={(e) => { setEst(undefined); setFormats(e.target.checked ? [...formats, f] : formats.filter((x) => x !== f)); }} /> {label}</label>)}</fieldset>
        </div>
        <label className="mt-3 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={prereq} onChange={(e) => { setEst(undefined); setPrereq(e.target.checked); }} />
          <span><b>Also prepare prerequisite material</b><span className="block text-muted">Adds every topic these need first, including topics from earlier courses, foundations first.</span></span></label>
        <p className="mt-2 text-xs text-muted">Each lesson is written at its topic&apos;s knowledge level (L1–L6 from the CO–PO step). Slides download as PPTX from the Slides page.</p>
        {err && <div className="mt-3"><ErrorState error={err} /></div>}
        <div className="mt-4 flex gap-2">
          <Button disabled={!picked.length} onClick={() => act(async () => setEst(await call("POST", "/api/v1/builds/estimate", body)))}>Estimate</Button>
          <Button variant="primary" disabled={!picked.length || !est} onClick={() => act(async () => { setOpen(await call("POST", "/api/v1/builds", body)); list.reload(); })}>Start build</Button>
        </div>
        {est && (
          <div className="mt-4 rounded-xl bg-canvas p-3 text-sm">
            {!!est.added_prerequisites?.length && <p>Prerequisites added: <b>{est.added_prerequisites.join(", ")}</b></p>}
            <p><b>{est.jobs}</b> jobs for {est.nodes} concept(s) · ~{est.tokens.input.toLocaleString()} input / {est.tokens.output.toLocaleString()} output tokens</p>
            <p className="text-base"><b>Meter: {est.cost_paise === null ? "₹ unknown (no price set)" : `about ${rupees(est.cost_paise)}`}</b> · AI mode <Badge>{est.ai_mode}</Badge></p>
            {est.notes.map((n) => <p key={n} className="text-st-developing">{n}</p>)}
          </div>
        )}
      </Card>
      <Card>
        <h2 className="font-bold">Builds</h2>
        {list.loading && <Loading />}
        <ul className="mt-2 divide-y divide-line text-sm">
          {list.data?.map((b) => (
            <li key={b.id} className="flex flex-wrap items-center gap-2 py-2">
              <Badge tone={b.status === "done" ? "teal" : b.status === "failed" ? "warn" : "lavender"}>{b.status}</Badge>
              <span>{b.options.node_ids.length} concept(s) · {b.totals.jobs} jobs · {b.totals.model_calls} model calls · spent {rupees(b.totals.usage_paise)}</span>
              {!b.totals.reconciled && <Badge tone="warn">not reconciled</Badge>}
              <Button size="sm" variant="ghost" onClick={async () => setOpen(await call("GET", `/api/v1/builds/${b.id}`))}>Details</Button>
            </li>
          ))}
        </ul>
        {open && (
          <div className="mt-4">
            <div className="flex flex-wrap gap-2">
              {(["pause", "resume", "cancel"] as const).map((a) => <Button key={a} size="sm" onClick={() => act(async () => { setOpen(await call("POST", `/api/v1/builds/${open.id}/${a}`)); list.reload(); })}>{a}</Button>)}
            </div>
            <table className="mt-3 w-full text-sm"><thead className="text-left text-muted"><tr><th>Job</th><th>Concept</th><th>Status</th><th></th></tr></thead>
              <tbody>{open.jobs?.map((j) => (
                <tr key={j.id} className="border-t border-line"><td className="py-1">{j.kind}{j.payload.template ? ` (${j.payload.template})` : ""}</td><td>{j.payload.node}</td><td>{j.status}{j.error ? ` — ${j.error}` : ""}</td>
                  <td>{["failed", "blocked", "cancelled"].includes(j.status) && <Button size="sm" onClick={() => act(async () => { await call("POST", `/api/v1/jobs/${j.id}/retry`); setOpen(await call("GET", `/api/v1/builds/${open.id}`)); })}>Retry</Button>}</td></tr>
              ))}</tbody></table>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function BuildPage() {
  return <AdminShell><PageHeader eyebrow="Generation control" title="Build material" /><Suspense><VersionPicker>{(v) => <Builder key={v} versionId={v} />}</VersionPicker></Suspense></AdminShell>;
}

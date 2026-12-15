"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { rupees } from "@/components/ai-meter";
import { useSteps } from "@/components/course-steps";
import { type Board, TopicBoard } from "@/components/topic-board";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Dialog, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Job } from "@/lib/types";

type Estimate = { nodes: number; jobs: number; tokens: { input: number; output: number }; ai_mode: string; cost_paise: string | null; notes: string[]; added_prerequisites?: string[] };
type BuildT = { id: string; status: string; options: { node_ids: string[]; formats: string[] }; totals: { jobs: number; by_status: Record<string, number>; model_calls: number; usage_paise: string; settled_paise: string; reconciled: boolean }; jobs?: (Job & { payload: Record<string, string> })[] };

const FORMATS = [["lesson", "Notes"], ["slides", "Slides (PPTX)"], ["mindmap", "Mind map"]] as const;
const RUN: Record<string, { label: string; tone: "teal" | "lavender" | "warn" | "neutral" }> = {
  done: { label: "Finished", tone: "teal" }, running: { label: "Running", tone: "lavender" }, queued: { label: "Starting", tone: "lavender" },
  paused: { label: "Paused", tone: "warn" }, failed: { label: "Finished with problems", tone: "warn" }, cancelled: { label: "Cancelled", tone: "neutral" } };

function runPct(b: BuildT) {
  const by = b.totals.by_status, end = (by.succeeded ?? 0) + (by.failed ?? 0) + (by.blocked ?? 0) + (by.cancelled ?? 0);
  return b.totals.jobs ? Math.round((100 * end) / b.totals.jobs) : 0;
}

function Builder({ versionId }: { versionId: string }) {
  const board = useQuery(`board:${versionId}`, () => call<Board>("GET", `/api/v1/versions/${versionId}/topic-board`));
  const list = useQuery(`builds:${versionId}`, () => call<BuildT[]>("GET", `/api/v1/builds?version_id=${versionId}`));
  const steps = useSteps(versionId);
  const [picked, setPicked] = useState<string[]>([]);
  const [formats, setFormats] = useState<string[]>(["lesson", "slides", "mindmap"]);
  const [prereq, setPrereq] = useState(true);
  const [language, setLanguage] = useState("en");
  const [depth, setDepth] = useState("standard");
  const [find, setFind] = useState("");
  const [est, setEst] = useState<Estimate>();
  const [open, setOpen] = useState<BuildT>();
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const running = (list.data ?? []).some((b) => ["queued", "running"].includes(b.status));
  const { reload } = list;
  useEffect(() => {  // runs go on in the background: keep the list and the open run fresh
    if (!running) return;
    const t = setInterval(async () => { reload(); if (open) setOpen(await call<BuildT>("GET", `/api/v1/builds/${open.id}`)); }, 3000);
    return () => clearInterval(t);
  }, [running, reload, open]);
  const body = useMemo(() => ({ version_id: versionId, node_ids: picked, formats, language, depth, prerequisites: prereq }), [versionId, picked, formats, language, depth, prereq]);
  useEffect(() => {  // the cost is shown as soon as topics are chosen
    if (!picked.length || !formats.length) return;  // the old estimate is hidden while nothing is chosen
    const t = setTimeout(() => call<Estimate>("POST", "/api/v1/builds/estimate", body).then(setEst, () => setEst(undefined)), 350);
    return () => clearTimeout(t);
  }, [body, picked.length, formats.length]);
  const act = async (fn: () => Promise<unknown>) => { setErr(undefined); setBusy(true); try { await fn(); } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); } };
  if (board.loading && !board.data) return <Loading />;
  if (board.error) return <ErrorState error={board.error} onRetry={board.reload} />;
  const topics = board.data!.topics;
  const approved = steps.data?.steps[0]?.state === "done";
  const q = find.trim().toLowerCase();
  const visible = topics.filter((t) => !q || t.name.toLowerCase().includes(q) || t.group.toLowerCase().includes(q));
  const groups = [...new Set(visible.map((t) => t.group))];
  const toggle = (ids: string[], on: boolean) => setPicked(on ? [...new Set([...picked, ...ids])] : picked.filter((x) => !ids.includes(x)));
  const start = () => act(async () => { const b = await call<BuildT>("POST", "/api/v1/builds", body); setPicked([]); setOpen(b); list.reload(); board.reload(); });
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {!approved && steps.data && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-lavender px-5 py-4">
          <p><b>The course structure is not accepted yet.</b> Material is written only for an accepted list of topics.</p>
          <Button variant="primary" onClick={() => act(async () => { await call("POST", `/api/v1/versions/${versionId}/approve-structure`); steps.reload(); })}>Accept the structure</Button>
        </div>
      )}

      <section className="rounded-2xl border border-line bg-surface">
        <div className="p-5 sm:p-6">
          <h2 className="text-lg font-semibold">Choose topics</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">Choose the topics. Notes are written at each topic&apos;s level, then slides and a mind map from the notes. A tick means the topic is already complete.</p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <input type="search" aria-label="Find a topic" placeholder="Find a topic or module" value={find} onChange={(e) => setFind(e.target.value)} className={`${inputCls} max-w-sm`} />
            <span className="text-sm text-muted">{picked.length} chosen</span>
            {picked.length > 0 && <button type="button" className="text-sm font-semibold text-teal hover:underline" onClick={() => setPicked([])}>Clear</button>}
          </div>
          <div className="mt-4 max-h-[26rem] space-y-4 overflow-y-auto pr-1">
            {groups.map((g) => {
              const ids = visible.filter((t) => t.group === g).map((t) => t.id), all = ids.every((id) => picked.includes(id));
              return (
                <fieldset key={g}>
                  <legend className="flex w-full flex-wrap items-center justify-between gap-2 text-sm font-semibold">
                    <span>{visible.find((t) => t.group === g)?.kind === "foundation" && <span className="font-normal text-muted">Earlier course: </span>}{g}</span>
                    <button type="button" className="font-semibold text-teal hover:underline" onClick={() => toggle(ids, !all)}>{all ? "Clear module" : "Choose all"}</button>
                  </legend>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {visible.filter((t) => t.group === g).map((t) => {
                      const on = picked.includes(t.id);
                      return (
                        <button key={t.id} type="button" aria-pressed={on} onClick={() => toggle([t.id], !on)}
                          className={`rounded-full px-3.5 py-1.5 text-left text-sm ${on ? "bg-teal text-white" : "bg-canvas text-ink ring-1 ring-line hover:ring-teal"}`}>
                          {t.done === 4 && <span aria-label="complete" className={on ? "mr-1" : "mr-1 text-teal"}>✓</span>}{t.name}
                        </button>
                      );
                    })}
                  </div>
                </fieldset>
              );
            })}
          </div>
        </div>
        <div className="grid gap-4 border-t border-line p-5 sm:grid-cols-2 sm:p-6 lg:grid-cols-4">
          <fieldset><legend className="text-sm font-semibold">What to make</legend>
            <div className="mt-2 flex flex-wrap gap-2">{FORMATS.map(([f, label]) => {
              const on = formats.includes(f);
              return <button key={f} type="button" aria-pressed={on} onClick={() => setFormats(on ? formats.filter((x) => x !== f) : [...formats, f])}
                className={`rounded-full px-3 py-1 text-sm font-semibold ${on ? "bg-ink text-white" : "ring-1 ring-line"}`}>{label}</button>;
            })}</div>
          </fieldset>
          <Field id="lang" label="Language"><select id="lang" className={inputCls} value={language} onChange={(e) => setLanguage(e.target.value)}><option value="en">English</option><option value="te">Telugu</option></select></Field>
          <Field id="depth" label="Depth"><select id="depth" className={inputCls} value={depth} onChange={(e) => setDepth(e.target.value)}><option value="foundation">Foundation</option><option value="standard">Standard</option><option value="advanced">Advanced</option></select></Field>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={prereq} onChange={(e) => setPrereq(e.target.checked)} />
            <span><b>Include what they build on</b><span className="block text-muted">Also prepares the earlier topics these need.</span></span></label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-b-2xl border-t border-line bg-canvas px-5 py-4 sm:px-6">
          <p className="text-sm">
            {!picked.length ? <span className="text-muted">Choose at least one topic.</span>
              : est ? <><b>About {est.cost_paise === null ? "an unknown amount (no price set)" : rupees(est.cost_paise)}</b> for {est.nodes} topics{est.added_prerequisites?.length ? `, including ${est.added_prerequisites.length} earlier topics` : ""}
                {est.notes.map((n) => <span key={n} className="block text-st-developing">{n}</span>)}</> : <span className="text-muted">Working out the cost…</span>}
          </p>
          <Button variant="primary" disabled={!picked.length || !formats.length || busy || !approved} onClick={start}>
            {busy ? "Starting…" : `Make material for ${picked.length || ""} topic${picked.length === 1 ? "" : "s"}`}</Button>
        </div>
        {err && <div className="px-5 pb-5 sm:px-6"><ErrorState error={err} /></div>}
      </section>

      <section className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <h2 className="text-lg font-semibold">Runs</h2>
        {list.loading && !list.data && <Loading />}
        {!list.data?.length && !list.loading && <p className="mt-2 text-muted">Nothing made yet. Choose topics above to start.</p>}
        <ul className="mt-3 divide-y divide-line">
          {list.data?.map((b) => {
            const r = RUN[b.status] ?? { label: b.status, tone: "neutral" as const }, pct = runPct(b);
            return (
              <li key={b.id} className="grid items-center gap-x-6 gap-y-2 py-3 sm:grid-cols-[9rem_1fr_7rem_auto]">
                <Badge tone={r.tone}>{r.label}</Badge>
                <div className="min-w-0">
                  <p className="text-sm"><b>{b.options.node_ids.length} topics</b> <span className="text-muted">({pct}% done)</span></p>
                  <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-line"><div className={`h-full rounded-full ${b.status === "running" ? "animate-pulse bg-lavender-strong" : "bg-teal"}`} style={{ width: `${pct}%` }} /></div>
                </div>
                <p className="text-sm tabular-nums">{rupees(b.totals.usage_paise)}</p>
                <Button size="sm" onClick={async () => setOpen(await call<BuildT>("GET", `/api/v1/builds/${b.id}`))}>Open</Button>
              </li>
            );
          })}
        </ul>
      </section>

      {open && (
        <Dialog open wide onClose={() => setOpen(undefined)} title={`Run of ${open.options.node_ids.length} topics`}
          sub={<p className="text-sm text-muted">{(RUN[open.status] ?? { label: open.status }).label}, {runPct(open)}% done, {rupees(open.totals.usage_paise)} spent</p>}>
          <div className="mb-4 flex flex-wrap gap-2">
            {open.status === "running" && <Button size="sm" onClick={() => act(async () => { setOpen(await call("POST", `/api/v1/builds/${open.id}/pause`)); list.reload(); })}>Pause</Button>}
            {open.status === "paused" && <Button size="sm" variant="primary" onClick={() => act(async () => { setOpen(await call("POST", `/api/v1/builds/${open.id}/resume`)); list.reload(); })}>Resume</Button>}
            {["running", "paused", "queued"].includes(open.status) && <Button size="sm" variant="ghost" onClick={() => act(async () => { setOpen(await call("POST", `/api/v1/builds/${open.id}/cancel`)); list.reload(); })}>Cancel run</Button>}
          </div>
          <TopicBoard key={open.id} versionId={versionId} only={open.options.node_ids} title="Material in this run" />
          <details className="mt-6 text-sm">
            <summary className="cursor-pointer font-semibold text-teal">Every job in this run</summary>
            <table className="mt-3 w-full"><thead className="text-left text-muted"><tr><th className="py-1">Job</th><th>Topic</th><th>Status</th><th /></tr></thead>
              <tbody>{open.jobs?.map((j) => (
                <tr key={j.id} className="border-t border-line"><td className="py-1.5">{j.payload.template ?? j.kind}</td><td>{topics.find((t) => t.id === j.payload.node)?.name ?? j.payload.node}</td>
                  <td>{j.status}{j.error ? `: ${j.error}` : ""}</td>
                  <td>{["failed", "blocked", "cancelled"].includes(j.status) && <Button size="sm" onClick={() => act(async () => { await call("POST", `/api/v1/jobs/${j.id}/retry`); setOpen(await call("GET", `/api/v1/builds/${open.id}`)); })}>Try again</Button>}</td></tr>
              ))}</tbody></table>
          </details>
        </Dialog>
      )}
    </div>
  );
}

export default function BuildPage() {
  return <AdminShell><PageHeader title="Make material" /><Suspense><VersionPicker>{(v) => <Builder key={v} versionId={v} />}</VersionPicker></Suspense></AdminShell>;
}

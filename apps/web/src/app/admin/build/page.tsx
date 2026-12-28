"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { Check, ChevronDown, ChevronRight, Film, Network, NotebookText, Presentation, Search, X } from "lucide-react";
import { rupees } from "@/components/ai-meter";
import { useSteps } from "@/components/course-steps";
import { type Board, TopicBoard } from "@/components/topic-board";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Collapse, Dialog, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Job } from "@/lib/types";

type Estimate = { nodes: number; jobs: number; tokens: { input: number; output: number }; ai_mode: string; cost_paise: string | null; notes: string[]; added_prerequisites?: string[] };
type BuildT = { id: string; status: string; options: { node_ids: string[]; formats: string[] }; totals: { jobs: number; by_status: Record<string, number>; model_calls: number; usage_paise: string; settled_paise: string; reconciled: boolean }; jobs?: (Job & { payload: Record<string, string> })[] };

const FORMATS = [["lesson", "Notes", "", NotebookText], ["slides", "Slides (PPTX)", "", Presentation], ["mindmap", "Mind map", "", Network],
  ["media", "Picture and video", "A whiteboard explainer from the notes, made on this server at no cost. Your review comes before learners see it.", Film]] as const;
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
  const [formats, setFormats] = useState<string[]>(["lesson", "slides", "mindmap", "media"]);
  const [prereq, setPrereq] = useState(true);
  const [language, setLanguage] = useState("en");
  const [depth, setDepth] = useState("standard");
  const [find, setFind] = useState("");
  const [todo, setTodo] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [est, setEst] = useState<Estimate>();
  const [open, setOpen] = useState<BuildT>();
  const [err, setErr] = useState<ApiErr>();
  const [estErr, setEstErr] = useState("");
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
    const t = setTimeout(() => call<Estimate>("POST", "/api/v1/builds/estimate", body)
      .then((x) => { setEst(x); setEstErr(""); }, (e: ApiErr) => { setEst(undefined); setEstErr(e?.message || "The cost could not be worked out."); }), 350);
    return () => clearTimeout(t);
  }, [body, picked.length, formats.length]);
  const act = async (fn: () => Promise<unknown>) => { setErr(undefined); setBusy(true); try { await fn(); } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); } };
  if (board.loading && !board.data) return <Loading />;
  if (board.error) return <ErrorState error={board.error} onRetry={board.reload} />;
  const topics = board.data!.topics;
  const approved = steps.data?.steps[0]?.state === "done";
  const q = find.trim().toLowerCase();
  const visible = topics.filter((t) => (!q || t.name.toLowerCase().includes(q) || t.group.toLowerCase().includes(q)) && !(todo && t.done === 4));
  const groups = [...new Set(visible.map((t) => t.group))];
  const toggle = (ids: string[], on: boolean) => setPicked(on ? [...new Set([...picked, ...ids])] : picked.filter((x) => !ids.includes(x)));
  const start = () => act(async () => { const b = await call<BuildT>("POST", "/api/v1/builds", body); setPicked([]); setOpen(b); list.reload(); board.reload(); });
  const unfinished = topics.filter((t) => t.done < 4).map((t) => t.id);
  const defaultOpen = groups.find((g) => visible.some((t) => t.group === g && t.done < 4)) ?? groups[0];
  const isOpen = (g: string) => !!q || (expanded[g] ?? g === defaultOpen);
  const chosen = picked.map((id) => topics.find((t) => t.id === id)).filter((t): t is NonNullable<typeof t> => !!t);
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {!approved && steps.data && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-lavender px-5 py-4">
          <p><b>The course structure is not accepted yet.</b> Material is written only for an accepted list of topics.</p>
          <Button variant="primary" onClick={() => act(async () => { await call("POST", `/api/v1/versions/${versionId}/approve-structure`); steps.reload(); })}>Accept the structure</Button>
        </div>
      )}

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <section aria-label="Choose topics" className="overflow-hidden rounded-3xl border border-line bg-surface">
          <div className="p-5 sm:p-6">
            <h2 className="flex items-center gap-3 text-lg font-semibold"><Num n={1} />Choose topics</h2>
            <p className="mt-1 text-sm text-muted">Open a module and tick what to write. Notes come first, then slides, a mind map, a picture and a video.</p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <label className="relative block w-full sm:w-72">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
                <input type="search" aria-label="Find a topic" placeholder="Find a topic or module" value={find} onChange={(e) => setFind(e.target.value)}
                  className="w-full rounded-full border border-line bg-canvas py-2 pl-10 pr-4 text-sm focus:border-teal focus:bg-white" />
              </label>
              <button type="button" role="switch" aria-checked={todo} onClick={() => setTodo(!todo)}
                className="group flex items-center gap-2 rounded-full py-1 pr-3 text-sm">
                <span aria-hidden="true" className={`relative h-6 w-10 rounded-full transition-colors ${todo ? "bg-teal" : "bg-line"}`}>
                  <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${todo ? "left-[1.1rem]" : "left-0.5"}`} /></span>
                Hide finished topics</button>
              <Button size="sm" disabled={!unfinished.length} onClick={() => toggle(unfinished, true)}>Pick every unfinished topic ({unfinished.length})</Button>
            </div>
          </div>
          <div className="max-h-[36rem] overflow-y-auto border-t border-line">
            {!groups.length && <p className="p-5 text-sm text-muted">No topics match.</p>}
            {groups.map((g) => {
              const rows = visible.filter((t) => t.group === g), ids = rows.map((t) => t.id), n = ids.filter((id) => picked.includes(id)).length;
              const ready = rows.filter((t) => t.done === 4).length, open = isOpen(g);
              return (
                <div key={g} className="border-b border-line last:border-b-0">
                  <div className={`flex items-center gap-1 px-3 transition-colors sm:px-4 ${open ? "bg-canvas" : "hover:bg-canvas/60"}`}>
                    <TriCheck on={n === ids.length} some={n > 0 && n < ids.length} label={`Choose every topic in ${g}`} onChange={(v) => toggle(ids, v)} />
                    <button type="button" aria-expanded={open} onClick={() => setExpanded({ ...expanded, [g]: !open })}
                      className="flex min-w-0 flex-1 items-center gap-3 rounded-xl px-2 py-3.5 text-left">
                      <ChevronDown className={`h-4 w-4 shrink-0 text-muted transition-transform duration-300 ${open ? "" : "-rotate-90"}`} aria-hidden="true" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-semibold">{rows[0].kind === "foundation" && <span className="font-normal text-muted">Earlier course · </span>}{g}</span>
                        <span className="mt-1 flex items-center gap-2 text-xs text-muted">
                          <span aria-hidden="true" className="h-1.5 w-20 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full bg-teal transition-all duration-500" style={{ width: `${(100 * ready) / rows.length}%` }} /></span>
                          {ready} of {rows.length} ready</span>
                      </span>
                      {n > 0 && <span key={n} className="pop shrink-0 rounded-full bg-teal px-2.5 py-0.5 text-xs font-semibold text-white">{n} chosen</span>}
                    </button>
                  </div>
                  <Collapse open={open}>
                    <ul className="px-3 pb-3 pt-1 sm:px-4">
                      {rows.map((t) => (
                        <li key={t.id}>
                          <label className="flex cursor-pointer items-center gap-3 rounded-xl py-2.5 pl-12 pr-3 text-sm transition-colors hover:bg-canvas has-[:checked]:bg-teal-soft">
                            <input type="checkbox" className="h-4 w-4 shrink-0 accent-teal" checked={picked.includes(t.id)} onChange={(e) => toggle([t.id], e.target.checked)} />
                            <span className="min-w-0 flex-1">{t.name}</span>
                            {t.done === 4 ? <span className="flex shrink-0 items-center gap-1 text-xs font-semibold text-teal-strong"><Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden="true" />Ready</span>
                              : <span className="shrink-0 text-xs text-muted">{t.done} of 4 parts</span>}
                          </label>
                        </li>
                      ))}
                    </ul>
                  </Collapse>
                </div>
              );
            })}
          </div>
        </section>

        <aside aria-label="Make material" className="space-y-4 xl:sticky xl:top-4">
          <section className="rounded-3xl border border-line bg-surface p-5">
            <h2 className="flex items-center gap-3 text-lg font-semibold"><Num n={2} />What to make</h2>
            <ul className="mt-4 grid grid-cols-2 gap-2">
              {FORMATS.map(([f, label, hint, I]) => (
                <li key={f}>
                  <label title={hint || undefined} className="relative flex h-full cursor-pointer flex-col gap-2 rounded-2xl border border-line p-3 text-sm font-semibold transition-all hover:-translate-y-0.5 hover:border-teal has-[:checked]:border-teal has-[:checked]:bg-teal-soft has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-lavender-strong">
                    <input type="checkbox" className="peer sr-only" checked={formats.includes(f)} onChange={(e) => setFormats(e.target.checked ? [...formats, f] : formats.filter((x) => x !== f))} />
                    <I className="h-5 w-5 text-muted transition-colors peer-checked:text-teal" aria-hidden="true" />
                    {label}
                    <span aria-hidden="true" className="absolute right-2.5 top-2.5 grid h-5 w-5 scale-0 place-items-center rounded-full bg-teal text-white transition-transform peer-checked:scale-100"><Check className="h-3 w-3" strokeWidth={3} /></span>
                  </label>
                </li>))}
            </ul>
            {formats.includes("media") && <p className="mt-2 text-xs text-muted">{FORMATS[3][2]}</p>}
            <div className="mt-4 grid grid-cols-2 gap-3">
              <Field id="lang" label="Language"><select id="lang" className={inputCls} value={language} onChange={(e) => setLanguage(e.target.value)}><option value="en">English</option><option value="te">Telugu</option></select></Field>
              <Field id="depth" label="Depth"><select id="depth" className={inputCls} value={depth} onChange={(e) => setDepth(e.target.value)}><option value="foundation">Foundation</option><option value="standard">Standard</option><option value="advanced">Advanced</option></select></Field>
            </div>
            <label className="mt-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 h-4 w-4 accent-teal" checked={prereq} onChange={(e) => setPrereq(e.target.checked)} />
              <span>Include what they build on<span className="block text-xs text-muted">Also prepares the earlier topics these need.</span></span></label>
          </section>

          <section className="rounded-3xl bg-brand-strong p-5 text-white">
            <h2 className="flex items-center gap-3 text-lg font-semibold"><Num n={3} dark />Review and start</h2>
            <p className="mt-3 text-sm text-white/70"><b className="text-white tabular-nums">{picked.length}</b> topic{picked.length === 1 ? "" : "s"} chosen
              {picked.length > 0 && <button type="button" className="ml-3 font-semibold text-teal-soft underline-offset-2 hover:underline" onClick={() => setPicked([])}>Clear</button>}</p>
            <Collapse open={chosen.length > 0}>
              <ul className="flex flex-wrap gap-1.5 pt-3" aria-label="Chosen topics">
                {chosen.slice(0, 6).map((t) => (
                  <li key={t.id} className="pop">
                    <button type="button" onClick={() => toggle([t.id], false)} className="flex max-w-[14rem] items-center gap-1.5 rounded-full bg-white/10 py-1 pl-3 pr-2 text-xs hover:bg-white/20">
                      <span className="truncate">{t.name}</span><X className="h-3 w-3 shrink-0" aria-label="Remove" /></button>
                  </li>))}
                {chosen.length > 6 && <li className="py-1 text-xs text-white/60">+ {chosen.length - 6} more</li>}
              </ul>
            </Collapse>
            <div className="mt-4 rounded-2xl bg-white/[0.07] p-4" aria-live="polite">
              {!picked.length ? <p className="text-sm text-white/60">Choose at least one topic.</p>
                : est ? <>
                  <p className="text-sm text-white/70">Estimated cost</p>
                  <p className="text-3xl font-semibold tabular-nums">{est.cost_paise === null ? "No price set" : rupees(est.cost_paise)}</p>
                  <p className="mt-1 text-xs text-white/60">{est.nodes} topics{est.added_prerequisites?.length ? `, including ${est.added_prerequisites.length} earlier topics` : ""}</p>
                  {est.notes.map((n) => <p key={n} className="mt-2 text-xs text-marker">{n}</p>)}</>
                  : estErr ? <p className="text-sm text-marker">{estErr}</p> : <p className="text-sm text-white/60">Working out the cost…</p>}
            </div>
            <Button variant="primary" className="mt-4 w-full !bg-white !text-brand-strong hover:!bg-teal-soft" disabled={!picked.length || !formats.length || busy || !approved} onClick={start}>
              {busy ? "Starting…" : `Make material for ${picked.length || ""} topic${picked.length === 1 ? "" : "s"}`}</Button>
            {err && <div className="mt-3 text-ink"><ErrorState error={err} /></div>}
          </section>
        </aside>
      </div>

      <section className="rounded-3xl border border-line bg-surface p-5 sm:p-6">
        <h2 className="text-lg font-semibold">Runs</h2>
        {list.loading && !list.data && <Loading />}
        {!list.data?.length && !list.loading && <p className="mt-2 text-muted">Nothing made yet. Choose topics above to start.</p>}
        <ul className="mt-3 space-y-2">
          {list.data?.map((b) => {
            const r = RUN[b.status] ?? { label: b.status, tone: "neutral" as const }, pct = runPct(b);
            return (
              <li key={b.id}>
                <button type="button" onClick={async () => setOpen(await call<BuildT>("GET", `/api/v1/builds/${b.id}`))} aria-label={`Open the run of ${b.options.node_ids.length} topics, ${r.label}`}
                  className="group grid w-full items-center gap-x-6 gap-y-2 rounded-2xl border border-line p-4 text-left transition-all hover:-translate-y-0.5 hover:border-teal hover:shadow-md sm:grid-cols-[9rem_1fr_7rem_auto]">
                  <Badge tone={r.tone}>{r.label}</Badge>
                  <div className="min-w-0">
                    <p className="text-sm"><b>{b.options.node_ids.length} topics</b> <span className="text-muted">({pct}% done)</span></p>
                    <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-line"><div className={`h-full rounded-full transition-all duration-700 ${b.status === "running" ? "animate-pulse bg-lavender-strong" : "bg-teal"}`} style={{ width: `${pct}%` }} /></div>
                  </div>
                  <p className="text-sm tabular-nums">{rupees(b.totals.usage_paise)}</p>
                  <ChevronRight className="hidden h-5 w-5 text-muted transition-transform group-hover:translate-x-1 sm:block" aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      {open && (
        <Dialog open side onClose={() => setOpen(undefined)} title={`Run of ${open.options.node_ids.length} topics`}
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

function Num({ n, dark }: { n: number; dark?: boolean }) {
  return <span aria-hidden="true" className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-sm font-bold ${dark ? "bg-white text-brand-strong" : "bg-brand-strong text-white"}`}>{n}</span>;
}

/** A checkbox that shows "some chosen" with a dash. */
function TriCheck({ on, some, label, onChange }: { on: boolean; some: boolean; label: string; onChange: (v: boolean) => void }) {
  return <input type="checkbox" aria-label={label} className="mx-2 h-4 w-4 shrink-0 accent-teal" checked={on} ref={(el) => { if (el) el.indeterminate = some; }} onChange={(e) => onChange(e.target.checked)} />;
}

export default function BuildPage() {
  return <AdminShell><PageHeader title="Make material" /><Suspense><VersionPicker>{(v) => <Builder key={v} versionId={v} />}</VersionPicker></Suspense></AdminShell>;
}

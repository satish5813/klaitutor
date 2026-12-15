"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { AiReading } from "@/components/ai-reading";
import { CourseSteps } from "@/components/course-steps";
import { SourceUpload } from "@/components/source-upload";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Dialog, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course, KNode, Source } from "@/lib/types";

type ParseResult = { concepts: number; modules: number; weeks: number; outcomes: number; conflicts: string[];
  ambiguous_blocks: { page: number; excerpt: string }[]; skipped_sources: { filename: string; status: string }[] };
type Outline = { version: { id: string; status: string; label: string }; nodes: KNode[]; counts: Record<string, number>; pending: number; inferred: number };

export default function StructurePage() {
  return <Suspense><Structure /></Suspense>;
}

function Structure() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const course = useQuery(`course:${id}`, () => call<Course>("GET", `/api/v1/courses/${id}`));
  const [vid, setVid] = useState<string>();
  const versionId = vid ?? params.get("version") ?? course.data?.versions.at(-1)?.id;
  const outline = useQuery(versionId ? `outline:${versionId}` : null, () => call<Outline>("GET", `/api/v1/versions/${versionId}/outline`));
  const sources = useQuery(`sources:${id}`, () => call<Source[]>("GET", `/api/v1/courses/${id}/sources`));
  const [edits, setEdits] = useState<Record<string, Partial<KNode>>>({});
  const [selected, setSelected] = useState<string[]>([]);
  const [focus, setFocus] = useState<string>();
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  const [split, setSplit] = useState(false);
  const [diff, setDiff] = useState<{ added: string[]; removed: string[]; changed: string[] }>();
  const [parsed, setParsed] = useState<ParseResult>();

  const nodes = useMemo(() => (outline.data?.nodes ?? []).map((n) => ({ ...n, ...edits[n.id] })), [outline.data, edits]);
  const children = useMemo(() => {
    const m: Record<string, KNode[]> = {};
    for (const n of nodes) (m[n.parent ?? "__root"] ??= []).push(n);
    for (const k in m) m[k].sort((a, b) => a.position - b.position);
    return m;
  }, [nodes]);
  const draft = outline.data?.version.status === "draft";

  async function run(fn: () => Promise<unknown>, ok: string) {
    setErr(undefined); setMsg("");
    try { await fn(); setMsg(ok); setEdits({}); setSelected([]); outline.reload(); } catch (x) { setErr(x as ApiErr); }
  }
  const save = () => run(() => call("PUT", `/api/v1/versions/${versionId}/outline`, { nodes }), "Structure saved.");
  const move = (n: KNode, dir: -1 | 1) => {
    const sib = children[n.parent ?? "__root"];
    const i = sib.findIndex((x) => x.id === n.id), j = i + dir;
    if (j < 0 || j >= sib.length) return;
    setEdits({ ...edits, [n.id]: { ...edits[n.id], position: sib[j].position }, [sib[j].id]: { ...edits[sib[j].id], position: n.position } });
  };

  function Row({ n, depth }: { n: KNode; depth: number }) {
    const pending = (n.attrs.pending as string[] | undefined) ?? [];
    return (
      <li>
        <div className={`flex items-center gap-2 rounded-lg py-1 pr-2 ${focus === n.id ? "bg-lavender" : ""}`} style={{ paddingLeft: depth * 18 }}>
          <input type="checkbox" aria-label={`Select ${n.name}`} checked={selected.includes(n.id)} disabled={!draft}
            onChange={(e) => setSelected(e.target.checked ? [...selected, n.id].slice(-2) : selected.filter((x) => x !== n.id))} />
          <span className="w-16 shrink-0 font-mono text-xs text-muted">{n.id}</span>
          <input aria-label={`Name of ${n.id}`} className="min-w-0 flex-1 rounded-md border border-transparent bg-transparent px-1 py-0.5 hover:border-line focus:border-teal"
            value={n.name} disabled={!draft} onFocus={() => setFocus(n.id)}
            onChange={(e) => setEdits({ ...edits, [n.id]: { ...edits[n.id], name: e.target.value } })} />
          <span className="hidden text-xs text-muted sm:inline">{n.kind}</span>
          {!!pending.length && <Badge tone="warn">{pending.length} pending</Badge>}
          {!!(n.attrs.inferred as string[] | undefined)?.length && <Badge tone="lavender">inferred</Badge>}
          {draft && <span className="flex gap-0.5"><button aria-label={`Move ${n.name} up`} className="px-1" onClick={() => move(n, -1)}>↑</button><button aria-label={`Move ${n.name} down`} className="px-1" onClick={() => move(n, 1)}>↓</button></span>}
        </div>
        {!!children[n.id]?.length && <ul>{children[n.id].map((c) => <Row key={c.id} n={c} depth={depth + 1} />)}</ul>}
      </li>
    );
  }

  const focused = nodes.find((n) => n.id === focus);
  return (
    <AdminShell>
      <PageHeader eyebrow={course.data?.code} title="Course structure">
        <div className="flex flex-wrap gap-2">
          <select aria-label="Version" className="rounded-xl border border-line bg-white px-3 py-2" value={versionId ?? ""} onChange={(e) => setVid(e.target.value)}>
            {course.data?.versions.map((v) => <option key={v.id} value={v.id}>{v.label || `Version ${v.number}`} ({v.status})</option>)}
          </select>
          {!draft && <Button onClick={() => run(() => call("POST", `/api/v1/courses/${id}/versions`), "New draft created.").then(course.reload)}>New draft version</Button>}
        </div>
      </PageHeader>
      {course.data && versionId && <CourseSteps courseId={id} courseCode={course.data.code} versionId={versionId} />}
      {course.data && (
        <details className="mb-4 rounded-2xl border border-line bg-surface p-4" open={sources.data !== undefined && !sources.data.length}>
          <summary className="cursor-pointer font-bold">Course files · {sources.data?.length ?? 0}</summary>
          <div className="mt-3"><SourceUpload courseId={id} courseCode={course.data.code} sources={sources.data ?? []} onAdded={() => sources.reload()} /></div>
        </details>
      )}
      {versionId && outline.data && <AiReading key={versionId} versionId={versionId} canWrite={draft} onApplied={() => outline.reload()} />}
      {(course.loading || outline.loading) && <Loading />}
      {(course.error || outline.error) && <ErrorState error={course.error ?? outline.error} onRetry={() => { course.reload(); outline.reload(); }} />}
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      {msg && <p role="status" className="mb-3 text-sm text-st-verified">{msg}</p>}
      {parsed && (
        <Card className="mb-4 text-sm">
          <h2 className="font-bold">What the parser found</h2>
          <p className="mt-1">{parsed.modules} modules · {parsed.weeks} weeks · {parsed.concepts} topics · {parsed.outcomes} course outcomes. Check every topic below before approving the structure.</p>
          {parsed.concepts === 0 && <p className="mt-2 font-semibold text-st-developing">No topics were recognised. Add them by hand below, upload the course page or handout as HTML or PDF with a week, session or unit table, or import a mapping JSON.</p>}
          {parsed.conflicts.length > 0 && <p className="mt-2 text-st-developing">Course outcomes with two different statements: {parsed.conflicts.join(", ")}.</p>}
          {parsed.skipped_sources.length > 0 && <p className="mt-2 text-muted">Not used (review these sources first): {parsed.skipped_sources.map((x) => `${x.filename} (${x.status.replace("_", " ")})`).join(", ")}.</p>}
          {parsed.ambiguous_blocks.length > 0 && (
            <details className="mt-2"><summary className="cursor-pointer font-semibold">{parsed.ambiguous_blocks.length} lines did not fit a pattern</summary>
              <ul className="mt-1 list-disc pl-5 text-muted">{parsed.ambiguous_blocks.map((b, i) => <li key={i}>Page {b.page}: {b.excerpt}</li>)}</ul></details>
          )}
        </Card>
      )}
      {outline.data && (
        <>
          <div className="mb-4 flex flex-wrap gap-2 text-sm">
            {Object.entries(outline.data.counts).filter(([, v]) => v).map(([k, v]) => <Badge key={k}>{v} {k}</Badge>)}
            <Badge tone="warn">{outline.data.pending} with pending fields</Badge>
            <Badge tone="lavender">{outline.data.inferred} inferred</Badge>
          </div>
          {draft && (
            <div className="mb-4 flex flex-wrap gap-2">
              <Button variant="primary" onClick={save} disabled={!Object.keys(edits).length}>Save edits</Button>
              <Button disabled={selected.length !== 2} onClick={() => run(() => call("POST", `/api/v1/versions/${versionId}/outline/merge`, { keep: selected[0], remove: selected[1] }), `Merged ${selected[1]} into ${selected[0]}.`)}>Merge selected (keep first)</Button>
              <Button disabled={selected.length !== 1} onClick={() => setSplit(true)}>Split selected</Button>
              <Button onClick={() => run(async () => setParsed(await call<ParseResult>("POST", `/api/v1/versions/${versionId}/outline/parse`, {})), "Parsed from reviewed sources.")}>Parse from sources</Button>
              <label className="inline-flex min-h-11 cursor-pointer items-center rounded-xl border border-line bg-surface px-4 font-semibold hover:border-teal">
                Import mapping JSON
                <input type="file" accept="application/json" className="sr-only" onChange={async (e) => {
                  const f = e.target.files?.[0]; if (!f) return;
                  const spec = JSON.parse(await f.text());
                  await run(() => call("POST", `/api/v1/versions/${versionId}/outline/import`, spec), "Imported proposed mapping.");
                }} />
              </label>
            </div>
          )}
          {course.data && course.data.versions.length > 1 && (
            <div className="mb-4 flex items-center gap-2 text-sm">
              <span>Compare with</span>
              {course.data.versions.filter((v) => v.id !== versionId).map((v) => (
                <Button key={v.id} size="sm" onClick={async () => setDiff(await call(`GET`, `/api/v1/versions/${versionId}/outline/diff?against=${v.id}`))}>{v.label || v.number}</Button>
              ))}
              {diff && <span className="text-muted">+{diff.added.length} added · −{diff.removed.length} removed · {diff.changed.length} changed</span>}
            </div>
          )}
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Card><ul aria-label="Outline">{(children.__root ?? []).map((n) => <Row key={n.id} n={n} depth={0} />)}</ul></Card>
            <Card className="xl:sticky xl:top-4 xl:self-start">
              <h2 className="font-bold">Source comparison</h2>
              {!focused && <p className="mt-2 text-sm text-muted">Focus a node to see where it came from.</p>}
              {focused && (
                <div className="mt-2 space-y-2 text-sm">
                  <p><span className="font-mono text-xs">{focused.id}</span> · {focused.kind}</p>
                  {((focused.attrs.sources as { page: number; excerpt: string }[] | undefined) ?? []).map((s, i) => (
                    <blockquote key={i} className="border-l-4 border-lavender-strong bg-lavender/50 p-2">p.{s.page}: “{s.excerpt}”</blockquote>
                  ))}
                  {!(focused.attrs.sources as unknown[] | undefined)?.length && <p className="text-st-developing">No source page recorded — this item is from the proposed mapping and needs a citation.</p>}
                  {!!(focused.attrs.pending as string[] | undefined)?.length && <p>Pending: {(focused.attrs.pending as string[]).join(", ")}</p>}
                </div>
              )}
              <h3 className="mt-4 text-sm font-bold">Course sources</h3>
              <ul className="mt-1 text-sm">{sources.data?.map((s) => <li key={s.id}><Link className="text-teal" href={`/admin/sources/${s.id}`}>{s.filename}</Link> <span className="text-muted">({s.status})</span></li>)}</ul>
            </Card>
          </div>
          <Dialog open={split} onClose={() => setSplit(false)} title={`Split ${selected[0] ?? ""}`}>
            <form onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const parts = [{ id: selected[0], name: String(f.get("a")) }, { id: String(f.get("bid")), name: String(f.get("b")) }];
              setSplit(false);
              void run(() => call("POST", `/api/v1/versions/${versionId}/outline/split`, { node: selected[0], parts }), "Split done; review inherited links.");
            }} className="flex flex-col gap-3">
              <Field id="a" label="First part name (keeps the ID)"><input id="a" name="a" required className={inputCls} /></Field>
              <Field id="bid" label="Second part ID"><input id="bid" name="bid" required pattern="[A-Za-z0-9._\-:]+" className={inputCls} /></Field>
              <Field id="b" label="Second part name"><input id="b" name="b" required className={inputCls} /></Field>
              <div className="flex justify-end gap-2"><Button type="button" onClick={() => setSplit(false)}>Cancel</Button><Button variant="primary" type="submit">Split</Button></div>
            </form>
          </Dialog>
        </>
      )}
    </AdminShell>
  );
}

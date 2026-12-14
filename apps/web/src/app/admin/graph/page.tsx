"use client";
import { Suspense, useMemo, useState } from "react";
import { EdgeLegend, KnowledgeFlow } from "@/components/knowledge-flow";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { KEdge, KNode } from "@/lib/types";

type Graph = { version: { status: string }; nodes: KNode[]; edges: KEdge[] };
const TYPES = ["requires", "recommended", "related", "applies", "assesses"];

function Editor({ versionId }: { versionId: string }) {
  const q = useQuery(`graph:${versionId}`, () => call<Graph>("GET", `/api/v1/versions/${versionId}/graph`));
  const [history, setHistory] = useState<KEdge[][]>([]);
  const [local, setLocal] = useState<KEdge[] | null>(null);
  const [focus, setFocus] = useState<string>();
  const [search, setSearch] = useState("");
  const [type, setType] = useState("requires");
  const [src, setSrc] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const [problems, setProblems] = useState<{ code: string; path?: string[]; edge?: KEdge; missing?: string }[]>([]);
  const [saved, setSaved] = useState(false);
  const edges = useMemo(() => local ?? (q.data?.edges.filter((e) => e.type !== "contains") ?? []), [local, q.data]);
  const nodes = useMemo(() => (q.data?.nodes ?? []).filter((n) => ["concept", "foundation", "competency", "topic"].includes(n.kind)), [q.data]);
  const name = (id: string) => q.data?.nodes.find((n) => n.id === id)?.name ?? id;
  const draft = q.data?.version.status === "draft";

  const change = (next: KEdge[]) => { setHistory([...history, edges]); setLocal(next); setSaved(false); };
  const add = (source: string, target: string) => {
    if (!source || !target) return;
    change([...edges, { source_id: source, target_id: target, type, min_btl: null, evidence: "added in graph editor", status: "proposed" }]);
  };
  async function save() {
    setErr(undefined); setProblems([]);
    try {
      await call("PUT", `/api/v1/versions/${versionId}/graph`, { edges });
      setSaved(true); setHistory([]); setLocal(null); q.reload();
    } catch (x) {
      const e = x as ApiErr; setErr(e);
      setProblems((e.details?.problems as typeof problems) ?? []);
    }
  }

  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const hits = nodes.filter((n) => `${n.id} ${n.name}`.toLowerCase().includes(search.toLowerCase())).slice(0, 12);
  const neighbourhood = new Set<string>(focus ? [focus] : []);
  if (focus) for (const e of edges) { if (e.source_id === focus) neighbourhood.add(e.target_id); if (e.target_id === focus) neighbourhood.add(e.source_id); }
  const shown = focus ? nodes.filter((n) => neighbourhood.has(n.id)) : nodes;
  const shownIds = new Set(shown.map((n) => n.id));
  const cyclePath = problems.find((p) => p.code === "hard_cycle")?.path ?? [];

  return (
    <div className="grid gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
      <div className="flex flex-col gap-4">
        <Card>
          <Field id="search" label="Find a node"><input id="search" className={inputCls} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="ID or name" /></Field>
          <ul className="mt-2 max-h-60 overflow-auto text-sm">
            {hits.map((n) => (
              <li key={n.id}><button className={`w-full rounded-md px-2 py-1 text-left hover:bg-teal-soft ${focus === n.id ? "bg-teal-soft font-semibold" : ""}`} onClick={() => setFocus(n.id)}>
                <span className="font-mono text-xs text-muted">{n.id}</span> {n.name}</button></li>
            ))}
          </ul>
          {focus && <Button size="sm" variant="ghost" onClick={() => setFocus(undefined)}>Show all nodes</Button>}
        </Card>
        {draft && (
          <Card>
            <h2 className="font-bold">Add a link</h2>
            <p className="mt-1 text-xs text-muted">Hard prerequisites point from the foundation to the dependent concept. You can also drag from one node edge to another.</p>
            <div className="mt-3 flex flex-col gap-2">
              <Field id="etype" label="Link type"><select id="etype" className={inputCls} value={type} onChange={(e) => setType(e.target.value)}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
              <Field id="esrc" label="From (prerequisite)"><select id="esrc" className={inputCls} value={src} onChange={(e) => setSrc(e.target.value)}><option value="">Choose…</option>{nodes.map((n) => <option key={n.id} value={n.id}>{n.id} · {n.name}</option>)}</select></Field>
              <Button disabled={!src || !focus} onClick={() => add(src, focus!)}>Link to focused node {focus ? `(${focus})` : ""}</Button>
            </div>
          </Card>
        )}
        {focus && (
          <Card>
            <h2 className="font-bold">Links of {name(focus)}</h2>
            <ul className="mt-2 space-y-1 text-sm">
              {edges.map((e, i) => (e.source_id === focus || e.target_id === focus) && (
                <li key={i} className="flex items-center justify-between gap-2">
                  <span>{name(e.source_id)} <span className="text-muted">—{e.type}→</span> {name(e.target_id)}</span>
                  {draft && <button aria-label={`Remove link ${e.source_id} to ${e.target_id}`} className="text-st-support" onClick={() => change(edges.filter((_, j) => j !== i))}>✕</button>}
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {draft ? <>
            <Button variant="primary" onClick={save} disabled={local === null}>Save graph</Button>
            <Button onClick={() => { const prev = history.at(-1); if (prev) { setLocal(prev); setHistory(history.slice(0, -1)); } }} disabled={!history.length}>Undo</Button>
          </> : <Badge tone="teal">Published release · read only</Badge>}
          {saved && <span role="status" className="text-sm text-st-verified">Saved.</span>}
          <span className="ml-auto"><EdgeLegend types={["requires", "recommended", "related", "applies", "assesses"]} /></span>
        </div>
        {err && <ErrorState error={err} />}
        {!!cyclePath.length && <p className="text-sm text-st-support">Cycle: {cyclePath.join(" → ")}</p>}
        <div className="h-[70vh] rounded-2xl border border-line bg-surface">
          <KnowledgeFlow ariaLabel="Dependency graph editor" fitKey={focus ?? "all"} selected={focus} onSelect={setFocus}
            onConnect={draft ? (c) => add(c.source, c.target) : undefined}
            nodes={shown.map((n) => ({ id: n.id, label: n.name, kind: n.kind, sub: n.id, highlight: cyclePath.includes(n.id) }))}
            edges={edges.filter((e) => shownIds.has(e.source_id) && shownIds.has(e.target_id)).map((e) => ({ source: e.source_id, target: e.target_id, type: e.type }))} />
        </div>
      </div>
    </div>
  );
}

export default function GraphPage() {
  return (
    <AdminShell>
      <PageHeader eyebrow="Knowledge dependencies" title="Graph editor" />
      <Suspense><VersionPicker>{(vid) => <Editor key={vid} versionId={vid} />}</VersionPicker></Suspense>
    </AdminShell>
  );
}

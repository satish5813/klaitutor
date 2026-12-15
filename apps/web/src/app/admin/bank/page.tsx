"use client";
import { Suspense, useState } from "react";
import { AiMeter } from "@/components/ai-meter";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, inputCls } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

type Item = { id: string; external_id: string; revision: number; type: string; knowledge_ids: string[]; co_code: string | null; btl: number; difficulty: number; marks: number; mode: string; status: string; stem: { text: string; options?: string[]; schema?: string }; scoring: Record<string, unknown>; hints: string[]; rubric_id: string | null; variant_of: string | null; is_demo: boolean; is_transfer: boolean; context: string; dimension: string };
type Problem = { code: string; message: string };
type Bp = { id: string; external_id: string; title: string; kind: string; controlled: boolean; cells: Record<string, unknown>[]; total_marks: number; duration_min: number; max_attempts: number | null; problems: Problem[] };
type Rub = { id: string; external_id: string; title: string; criteria: { id: string; text: string; max: number }[]; total: number };
const omit = (o: object, keys: string[]) => Object.fromEntries(Object.entries(o).filter(([k]) => !keys.includes(k)));
const TYPES = ["mcq", "multi", "short", "numeric", "coding", "case", "assignment", "oral"];
const TEMPLATE: Record<string, object> = {
  mcq: { stem: { text: "", options: ["", "", ""] }, scoring: { key: [0], solution: "", distractor_tags: {} } },
  multi: { stem: { text: "", options: ["", "", "", ""] }, scoring: { key: [0, 1], solution: "" } },
  short: { stem: { text: "" }, scoring: { accept: [""], solution: "" } },
  numeric: { stem: { text: "" }, scoring: { answer: 0, tolerance: 0, solution: "", distractor_values: {} } },
  coding: { stem: { text: "", schema: "", language: "sql" }, scoring: { setup_sql: "", expected_query: "", compare: "rows_unordered" } },
  case: { stem: { text: "" }, scoring: { solution: "" }, rubric_id: "R-CASE" },
  assignment: { stem: { text: "" }, scoring: { solution: "" }, rubric_id: "R-CASE" },
  oral: { stem: { text: "" }, scoring: { solution: "" }, rubric_id: "R-EXPLAIN" },
};

function Problems({ err }: { err?: ApiErr }) {
  if (!err) return null;
  const ps = (err.details as { problems?: Problem[] } | undefined)?.problems;
  return ps ? <ul role="alert" className="mt-2 space-y-1 rounded-xl bg-red-50 p-3 text-sm text-st-support">{ps.map((p, i) => <li key={i}><b>{p.code}</b>: {p.message}</li>)}</ul> : <ErrorState error={err} />;
}

function ItemEditor({ versionId, item, onDone }: { versionId: string; item?: Item; onDone: () => void }) {
  const [type, setType] = useState(item?.type ?? "mcq");
  const base = item ? omit(item, ["id", "revision", "status", "variant_of", "is_demo", "version_id"])
    : { external_id: "", type, knowledge_ids: [""], co_code: "CO1", btl: 2, difficulty: 2, marks: 1, mode: "both", hints: [], ...TEMPLATE[type] };
  const [text, setText] = useState(JSON.stringify(base, null, 2));
  const [err, setErr] = useState<ApiErr>();
  const save = async () => {
    setErr(undefined);
    let body: unknown;
    try { body = JSON.parse(text); } catch { setErr(new ApiErr(0, "json", "This is not valid JSON")); return; }
    try { await (item ? call("PUT", `/api/v1/items/${item.id}`, body) : call("POST", `/api/v1/versions/${versionId}/items`, body)); onDone(); } catch (x) { setErr(x as ApiErr); }
  };
  return (
    <div>
      {!item && <label className="text-sm font-semibold">Type <select className={`${inputCls} ml-2 inline max-w-40`} value={type} onChange={(e) => { setType(e.target.value); setText(JSON.stringify({ ...JSON.parse(text), type: e.target.value, ...TEMPLATE[e.target.value] }, null, 2)); }}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></label>}
      <p className="mt-2 text-xs text-muted">The student sees only <code>stem</code>. Keys, solutions and distractor tags live in <code>scoring</code> and stay on the server.</p>
      <textarea aria-label="Item JSON" className={`${inputCls} mt-2 h-80 font-mono text-xs`} value={text} onChange={(e) => setText(e.target.value)} />
      <Problems err={err} />
      <div className="mt-2 flex gap-2"><Button variant="primary" size="sm" onClick={save}>{item ? "Save new revision" : "Create item"}</Button><Button size="sm" variant="ghost" onClick={onDone}>Cancel</Button></div>
    </div>
  );
}

function ItemDetail({ it, versionId, reload }: { it: Item; versionId: string; reload: () => void }) {
  const [edit, setEdit] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiErr>();
  if (edit) return <ItemEditor versionId={versionId} item={it} onDone={() => { setEdit(false); reload(); }} />;
  const params = (it.scoring.params ?? null) as Record<string, unknown> | null;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-sm font-bold">{it.external_id}</span><Badge>r{it.revision}</Badge><Badge tone={it.status === "approved" ? "teal" : "lavender"}>{it.status}</Badge><Badge>{it.type}</Badge><Badge>{it.mode}</Badge>{it.is_transfer && <Badge tone="lavender">transfer · {it.context}</Badge>}{it.is_demo && <Badge tone="demo">Demo</Badge>}</div>
      <p className="mt-2 text-xs text-muted">{it.knowledge_ids.join(", ")} · {it.co_code ?? "no CO"} · BTL {it.btl} · difficulty {it.difficulty} · {it.marks} mark(s) · {it.dimension}{it.rubric_id ? ` · rubric ${it.rubric_id}` : ""}{it.variant_of ? ` · variant of ${it.variant_of}` : ""}</p>
      <h3 className="mt-4 text-xs font-bold uppercase text-teal">Student sees</h3>
      <div className="mt-1 rounded-xl border border-line bg-white p-3"><p>{it.stem.text}</p>{it.stem.schema && <p className="mt-1 font-mono text-xs">{it.stem.schema}</p>}{it.stem.options && <ol className="mt-2 list-[upper-alpha] pl-6">{it.stem.options.map((o, i) => <li key={i}>{o}</li>)}</ol>}</div>
      <h3 className="mt-4 text-xs font-bold uppercase text-st-developing">Scoring (staff only)</h3>
      <pre className="mt-1 max-h-64 overflow-auto rounded-xl bg-canvas p-3 text-xs">{JSON.stringify({ scoring: it.scoring, hints: it.hints }, null, 2)}</pre>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => setEdit(true)}>Edit</Button>
        {params && <Button size="sm" onClick={async () => { setErr(undefined); try { const r = await call<{ created: Item[]; rejected: unknown[] }>("POST", `/api/v1/items/${it.id}/variants`, { count: 5 }); setMsg(`${r.created.length} variants created as drafts, ${r.rejected.length} rejected by validators.`); reload(); } catch (x) { setErr(x as ApiErr); } }}>Make 5 variants</Button>}
      </div>
      {msg && <p role="status" className="mt-2 text-sm text-teal">{msg}</p>}
      <Problems err={err} />
    </div>
  );
}

function Items({ versionId }: { versionId: string }) {
  const [filter, setFilter] = useState({ node: "", type: "", mode: "" });
  const qs = new URLSearchParams(Object.entries(filter).filter(([, v]) => v)).toString();
  const q = useQuery(`items:${versionId}:${qs}`, () => call<Item[]>("GET", `/api/v1/versions/${versionId}/items?${qs}`));
  const [sel, setSel] = useState<string>();
  const [creating, setCreating] = useState(false);
  const [gen, setGen] = useState<{ msg?: string; err?: ApiErr }>({});
  const it = q.data?.find((x) => x.id === sel);
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <Card>
        <div className="flex flex-wrap gap-2">
          <input aria-label="Filter by concept" placeholder="Concept e.g. W3.1" className={`${inputCls} max-w-36`} value={filter.node} onChange={(e) => setFilter({ ...filter, node: e.target.value.trim() })} />
          <select aria-label="Filter by type" className={`${inputCls} max-w-32`} value={filter.type} onChange={(e) => setFilter({ ...filter, type: e.target.value })}><option value="">All types</option>{TYPES.map((t) => <option key={t}>{t}</option>)}</select>
          <select aria-label="Filter by mode" className={`${inputCls} max-w-36`} value={filter.mode} onChange={(e) => setFilter({ ...filter, mode: e.target.value })}><option value="">Practice + tests</option><option value="practice">Practice</option><option value="controlled">Controlled tests</option></select>
          <Button size="sm" variant="primary" onClick={() => { setCreating(true); setSel(undefined); }}>New item</Button>
          <Button size="sm" variant="ghost" onClick={async () => { setGen({}); try { const r = await call<{ created: Item[]; rejected: unknown[] }>("POST", `/api/v1/versions/${versionId}/items/generate`, { knowledge_id: filter.node || "W3.1", count: 3 }); setGen({ msg: `${r.created.length} model drafts saved for review; ${r.rejected.length} rejected by validators.` }); q.reload(); } catch (x) { setGen({ err: x as ApiErr }); } }}>Draft with AI</Button>
          <AiMeter template="bank" />
        </div>
        {gen.msg && <p role="status" className="mt-2 text-sm text-teal">{gen.msg}</p>}
        {gen.err && <div className="mt-2"><ErrorState error={gen.err} /></div>}
        {q.loading && <Loading />}
        {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
        {q.data && !q.data.length && <Empty title="No items match" />}
        <div className="mt-3 max-h-[65vh] overflow-auto">
          <table className="w-full text-sm"><thead className="sticky top-0 bg-surface text-left text-xs text-muted"><tr><th>ID</th><th>Type</th><th>Concepts</th><th>BTL</th><th>Mode</th><th>Status</th></tr></thead>
            <tbody>{q.data?.map((x) => (
              <tr key={x.id} onClick={() => { setSel(x.id); setCreating(false); }} className={`cursor-pointer border-t border-line hover:bg-canvas ${x.id === sel ? "bg-teal/10" : ""}`}>
                <td className="py-1.5"><button className="font-mono text-xs underline-offset-2 hover:underline" onClick={() => setSel(x.id)}>{x.external_id}</button></td><td>{x.type}</td><td className="text-xs">{x.knowledge_ids.join(", ")}</td><td>{x.btl}</td><td className="text-xs">{x.mode}</td>
                <td><span className={x.status === "approved" ? "text-teal" : "text-st-developing"}>{x.status}</span></td></tr>))}</tbody></table>
        </div>
      </Card>
      <Card>{creating ? <ItemEditor versionId={versionId} onDone={() => { setCreating(false); q.reload(); }} /> : it ? <ItemDetail key={`${it.id}:${it.revision}`} it={it} versionId={versionId} reload={q.reload} /> : <Empty title="Select an item">Validators reject duplicate options, invalid keys, missing rubrics, impossible totals and leaked answers.</Empty>}</Card>
    </div>
  );
}

function Blueprints({ versionId }: { versionId: string }) {
  const q = useQuery(`bps:${versionId}`, () => call<Bp[]>("GET", `/api/v1/versions/${versionId}/blueprints`));
  const [text, setText] = useState("");
  const [err, setErr] = useState<ApiErr>();
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-3">{q.data?.map((b) => (
        <Card key={b.id}>
          <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-sm font-bold">{b.external_id}</span><span>{b.title}</span><Badge>{b.kind}</Badge><Badge tone={b.controlled ? "warn" : "teal"}>{b.controlled ? `controlled · ${b.max_attempts} attempt(s)` : "practice"}</Badge></div>
          <p className="mt-1 text-xs text-muted">{b.duration_min} min{b.total_marks ? ` · ${b.total_marks} marks` : ""}</p>
          <ul className="mt-2 text-sm">{b.cells.map((c, i) => <li key={i}>{String(c.knowledge_id)} × {String(c.count)}{c.marks ? ` (${String(c.marks)} marks)` : ""}</li>)}</ul>
          {b.problems.length ? <ul className="mt-2 text-sm text-st-developing">{b.problems.map((p, i) => <li key={i}>⚠ {p.message}</li>)}</ul> : <p className="mt-2 text-sm text-teal">✓ Feasible with approved items</p>}
          <Button size="sm" variant="ghost" className="mt-2" onClick={() => setText(JSON.stringify(omit(b, ["id", "problems", "version_id"]), null, 2))}>Edit</Button>
        </Card>))}</div>
      <Card>
        <h2 className="font-bold">Blueprint editor</h2>
        <textarea aria-label="Blueprint JSON" className={`${inputCls} mt-2 h-72 font-mono text-xs`} value={text} placeholder='{"external_id": "MOD-3", "title": "...", "kind": "module", "controlled": true, "max_attempts": 1, "duration_min": 30, "total_marks": 10, "cells": [{"knowledge_id": "W7.2", "count": 4, "marks": 10}]}' onChange={(e) => setText(e.target.value)} />
        <Problems err={err} />
        <Button size="sm" variant="primary" className="mt-2" onClick={async () => { setErr(undefined); try { await call("POST", `/api/v1/versions/${versionId}/blueprints`, JSON.parse(text)); q.reload(); setText(""); } catch (x) { setErr(x instanceof ApiErr ? x : new ApiErr(0, "json", "This is not valid JSON")); } }}>Save blueprint</Button>
      </Card>
    </div>
  );
}

function Rubrics({ versionId }: { versionId: string }) {
  const q = useQuery(`rubs:${versionId}`, () => call<Rub[]>("GET", `/api/v1/versions/${versionId}/rubrics`));
  return <div className="grid gap-3 md:grid-cols-2">{q.data?.map((r) => (
    <Card key={r.id}><p className="font-mono text-sm font-bold">{r.external_id} <span className="font-sans font-normal">{r.title}</span></p>
      <table className="mt-2 w-full text-sm"><tbody>{r.criteria.map((c) => <tr key={c.id} className="border-t border-line"><td className="py-1">{c.text}</td><td className="text-right tabular-nums">{c.max}</td></tr>)}<tr className="border-t border-line font-bold"><td className="py-1">Total</td><td className="text-right">{r.total}</td></tr></tbody></table></Card>))}</div>;
}

function Settings({ course }: { course: Course }) {
  const q = useQuery(`as:${course.id}`, () => call<{ discipline: string; weights: Record<string, number>; disabled_types: string[] }>("GET", `/api/v1/courses/${course.id}/assessment-settings`));
  const [w, setW] = useState<Record<string, number>>();
  const [off, setOff] = useState<string[]>();
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  if (q.loading) return <Loading />;
  const weights = w ?? q.data?.weights ?? {};
  const disabled = off ?? q.data?.disabled_types ?? [];
  const sum = Object.values(weights).reduce((a, b) => a + (Number(b) || 0), 0);
  return (
    <Card className="max-w-xl">
      <h2 className="font-bold">Assessment mix for this course</h2>
      <p className="text-sm text-muted">Discipline: {q.data?.discipline}. Weights by item type must add to 100. Disable types the discipline does not use (for example, Law can disable coding).</p>
      <table className="mt-3 w-full text-sm"><tbody>{TYPES.map((t) => (
        <tr key={t} className="border-t border-line"><td className="py-1.5">{t}</td>
          <td><input type="number" min={0} max={100} aria-label={`${t} weight`} disabled={disabled.includes(t)} className={`${inputCls} max-w-24`} value={weights[t] ?? 0} onChange={(e) => setW({ ...weights, [t]: Number(e.target.value) })} /></td>
          <td><label className="text-xs"><input type="checkbox" checked={disabled.includes(t)} onChange={(e) => { setOff(e.target.checked ? [...disabled, t] : disabled.filter((x) => x !== t)); if (e.target.checked) setW({ ...weights, [t]: 0 }); }} /> disabled</label></td></tr>))}</tbody></table>
      <p className={`mt-2 text-sm font-semibold ${sum === 100 ? "text-teal" : "text-st-developing"}`}>Total {sum} / 100</p>
      <Problems err={err} />
      {msg && <p role="status" className="text-sm text-teal">{msg}</p>}
      <Button className="mt-2" variant="primary" disabled={sum !== 100} onClick={async () => { setErr(undefined); try { await call("PUT", `/api/v1/courses/${course.id}/assessment-settings`, { weights: Object.fromEntries(Object.entries(weights).filter(([, v]) => v > 0)), disabled_types: disabled }); setMsg("Saved."); } catch (x) { setErr(x as ApiErr); } }}>Save</Button>
    </Card>
  );
}

function Bank({ versionId, course }: { versionId: string; course: Course }) {
  const [tab, setTab] = useState("items");
  return (
    <>
      <div role="tablist" className="mb-4 flex gap-2">{[["items", "Items"], ["blueprints", "Blueprints"], ["rubrics", "Rubrics"], ["settings", "Discipline mix"]].map(([k, l]) => (
        <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded-full border px-3 py-1.5 text-sm font-semibold ${tab === k ? "border-teal bg-teal text-white" : "border-line bg-white"}`}>{l}</button>))}</div>
      {tab === "items" && <Items versionId={versionId} />}
      {tab === "blueprints" && <Blueprints versionId={versionId} />}
      {tab === "rubrics" && <Rubrics versionId={versionId} />}
      {tab === "settings" && <Settings course={course} />}
    </>
  );
}

export default function BankPage() {
  return <AdminShell><PageHeader eyebrow="Assessment authoring" title="Question bank" /><Suspense><VersionPicker>{(v, c) => <Bank key={v} versionId={v} course={c} />}</VersionPicker></Suspense></AdminShell>;
}

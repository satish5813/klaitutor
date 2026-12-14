"use client";
import { Suspense, useState } from "react";
import { LessonEditor } from "@/components/lesson-editor";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, inputCls } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Row = { id: string; key: string; node_id: string; kind: string; level: string; language: string; method: string; status: string; origin: string; version: number; title: string; is_demo: boolean };
type CheckRes = { passed: number; failed: number; results: { claim: string; ok: boolean; got?: unknown; expect?: unknown; error?: string }[] };
type Full = Row & { content: Record<string, unknown>; checks: CheckRes | Record<string, never>; variants?: { id: string; level: string; language: string; status: string }[] };
type Cat = { misconceptions: { id: string; node: string; text: string }[]; alternatives: { asset_id: string; node: string; method: string; title: string; duration_min: number }[] };

const tone = (s: string) => (s === "approved" ? "teal" : s === "stale" || s === "rejected" ? "warn" : "lavender") as "teal" | "warn" | "lavender";

function Detail({ id, onChanged, onSelect }: { id: string; onChanged: () => void; onSelect: (id: string) => void }) {
  const q = useQuery(`lesson:${id}`, () => call<Full>("GET", `/api/v1/lessons/${id}`));
  const hist = useQuery(`hist:${id}`, () => call<{ number: number; note: string; created_at: string }[]>("GET", `/api/v1/assets/${id}/versions`));
  const [edit, setEdit] = useState<string>();
  const [form, setForm] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const a = q.data!;
  const checks = "results" in a.checks ? (a.checks as CheckRes) : undefined;
  const run = async (fn: () => Promise<void>) => { setErr(undefined); setMsg(""); try { await fn(); q.reload(); hist.reload(); onChanged(); } catch (x) { setErr(x as ApiErr); } };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={tone(a.status)}>{a.status}</Badge><Badge>{a.level}</Badge><Badge>{a.language === "te" ? "Telugu" : "English"}</Badge>
        <Badge>{a.origin}</Badge>{a.is_demo && <Badge tone="demo">Demo</Badge>}<span className="break-all text-xs text-muted">v{a.version} · {a.key}</span>
      </div>
      {!!a.variants?.length && (
        <nav aria-label="Variants" className="mt-3 flex flex-wrap gap-1 text-sm">
          {a.variants.map((v) => <button key={v.id} onClick={() => onSelect(v.id)} aria-pressed={v.id === a.id} className={`rounded-full border px-2 py-0.5 ${v.id === a.id ? "border-teal bg-teal/10" : "border-line"}`}>{v.language} · {v.level}</button>)}
        </nav>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => run(async () => { const r = await call<CheckRes>("POST", `/api/v1/assets/${a.id}/verify`); setMsg(`${r.passed} passed, ${r.failed} failed`); })}>Re-run checks</Button>
        {a.kind === "lesson" && <Button size="sm" variant="primary" onClick={() => { setEdit(undefined); setForm(true); }}>Edit lesson</Button>}
        <Button size="sm" variant="ghost" onClick={() => { setForm(false); setEdit(JSON.stringify(a.content, null, 2)); }}>{a.kind === "lesson" ? "Edit as JSON" : "Edit"}</Button>
      </div>
      {msg && <p role="status" className="mt-2 text-sm">{msg}</p>}
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
      {checks && (
        <Card className="mt-4">
          <h3 className="font-bold">Code checks <span className="font-normal text-muted">({checks.passed} passed, {checks.failed} failed)</span></h3>
          <ul className="mt-2 space-y-1 text-sm">{checks.results.map((r, i) => <li key={i} className={r.ok ? "" : "text-st-revision"}>{r.ok ? "✓" : "✗"} {r.claim} — got {JSON.stringify(r.got ?? r.error)}{r.ok ? "" : `, expected ${JSON.stringify(r.expect)}`}</li>)}</ul>
        </Card>
      )}
      {Boolean(a.content.skeleton) && !form && <p className="mt-3 rounded-xl border border-dashed border-line p-3 text-sm">This lesson is an empty template{a.content.reason ? ` (${String(a.content.reason)})` : ""}. Use <strong>Edit lesson</strong> to write it; the course pages that mention this topic are shown beside the form.</p>}
      {form ? (
        <LessonEditor content={a.content} onCancel={() => setForm(false)} onSave={(c) => run(async () => {
          const r = await call<{ invalidated: string[] }>("PUT", `/api/v1/assets/${a.id}`, { content: c, note: "edited in lesson editor" });
          setForm(false); setMsg(r.invalidated.length ? `Saved. Marked stale: ${r.invalidated.join(", ")}` : "Saved as a new draft version. Send it for review when ready.");
        })} />
      ) : edit !== undefined ? (
        <div className="mt-4">
          <label htmlFor="json" className="text-sm font-semibold">Content (JSON)</label>
          <textarea id="json" className={`${inputCls} h-96 font-mono text-xs`} value={edit} onChange={(e) => setEdit(e.target.value)} />
          <div className="mt-2 flex gap-2">
            <Button variant="primary" size="sm" onClick={() => run(async () => {
              const r = await call<{ invalidated: string[] }>("PUT", `/api/v1/assets/${a.id}`, { content: JSON.parse(edit), note: "edited in material editor" });
              setEdit(undefined); setMsg(r.invalidated.length ? `Saved. Marked stale: ${r.invalidated.join(", ")}` : "Saved as a new draft version.");
            })}>Save new version</Button>
            <Button size="sm" variant="ghost" onClick={() => setEdit(undefined)}>Cancel</Button>
          </div>
        </div>
      ) : a.kind === "lesson" ? <div className="mt-5"><LessonView lesson={a.content as Lesson} lang={a.language} /></div>
        : <pre className="mt-4 overflow-auto rounded-xl bg-canvas p-3 text-xs">{JSON.stringify(a.content, null, 2)}</pre>}
      <h3 className="mt-6 font-bold">History</h3>
      <ul className="text-sm text-muted">{hist.data?.map((h) => <li key={h.number}>v{h.number} · {ist(h.created_at)} · {h.note}</li>)}</ul>
    </div>
  );
}

function Material({ versionId }: { versionId: string }) {
  const [kind, setKind] = useState("lesson");
  const [lang, setLang] = useState("");
  const [sel, setSel] = useState<string>();
  const rows = useQuery(`assets:${versionId}:${kind}:${lang}`, () => call<Row[]>("GET", `/api/v1/versions/${versionId}/assets?kind=${kind}${lang ? `&language=${lang}` : ""}`));
  const cat = useQuery(`cat:${versionId}`, () => call<Cat>("GET", `/api/v1/versions/${versionId}/catalogue`));
  const byNode = Object.entries((rows.data ?? []).reduce<Record<string, Row[]>>((m, r) => ((m[r.node_id] ??= []).push(r), m), {}));
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
      <Card aria-label="Material list">
        <div className="grid grid-cols-2 gap-2">
          <select aria-label="Kind" className={inputCls} value={kind} onChange={(e) => { setKind(e.target.value); setSel(undefined); }}>
            {["lesson", "alternative", "slide", "tts_script", "misconception"].map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}
          </select>
          <select aria-label="Language" className={inputCls} value={lang} onChange={(e) => setLang(e.target.value)}>
            <option value="">All languages</option><option value="en">English</option><option value="te">Telugu</option>
          </select>
        </div>
        {rows.loading && <Loading />}
        {rows.error && <ErrorState error={rows.error} onRetry={rows.reload} />}
        {rows.data && !rows.data.length && <Empty title="No material yet">Run a build or add curated content.</Empty>}
        <ul className="mt-3 max-h-[70vh] space-y-3 overflow-auto">
          {byNode.map(([node, list]) => (
            <li key={node}><p className="font-mono text-xs font-bold text-muted">{node}</p>
              <ul>{list.map((r) => (
                <li key={r.id}><button onClick={() => setSel(r.id)} aria-current={sel === r.id} className={`w-full rounded-lg px-2 py-1 text-left text-sm hover:bg-canvas ${sel === r.id ? "bg-teal/10" : ""}`}>
                  <span className="block truncate">{r.title || r.key}</span>
                  <span className="text-xs text-muted">{r.method || r.level} · {r.language} · <span className={r.status === "approved" ? "text-teal" : "text-st-developing"}>{r.status}</span></span>
                </button></li>))}</ul></li>
          ))}
        </ul>
      </Card>
      <div className="min-w-0 space-y-4">
        <Card>{sel ? (kind === "lesson" ? <Detail key={sel} id={sel} onChanged={rows.reload} onSelect={setSel} /> : <AssetRaw id={sel} rows={rows.data ?? []} />) : <Empty title="Select material">Lessons show their code checks: every numeric and SQL claim is recomputed, not trusted.</Empty>}</Card>
        {cat.data && (
          <Card>
            <h2 className="font-bold">Misconception catalogue</h2>
            <ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2">{cat.data.misconceptions.map((m) => <li key={m.id}><span className="font-mono text-xs text-muted">{m.node} · {m.id}</span><br />{m.text}</li>)}</ul>
            <h2 className="mt-4 font-bold">Teaching alternatives</h2>
            <ul className="mt-2 flex flex-wrap gap-2 text-sm">{cat.data.alternatives.map((a) => <li key={a.asset_id}><Badge tone="lavender">{a.node} · {a.method}</Badge></li>)}</ul>
          </Card>
        )}
      </div>
    </div>
  );
}

function AssetRaw({ id, rows }: { id: string; rows: Row[] }) {
  const hist = useQuery(`raw:${id}`, () => call<{ number: number; content: unknown }[]>("GET", `/api/v1/assets/${id}/versions`));
  const r = rows.find((x) => x.id === id);
  return <div><h2 className="font-bold">{r?.title || r?.key}</h2><p className="text-xs text-muted">{r?.key} · {r?.status}</p>{hist.loading ? <Loading /> : <pre className="mt-3 max-h-[60vh] overflow-auto rounded-xl bg-canvas p-3 text-xs">{JSON.stringify(hist.data?.[0]?.content, null, 2)}</pre>}</div>;
}

export default function MaterialPage() {
  return <AdminShell><PageHeader eyebrow="Curated lessons" title="Material" /><Suspense><VersionPicker>{(v) => <Material key={v} versionId={v} />}</VersionPicker></Suspense></AdminShell>;
}

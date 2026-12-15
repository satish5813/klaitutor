"use client";
import { Suspense, useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Row = { knowledge_id: string; name: string; co: string | null; btl: number | null; required: boolean; items: Record<string, number>; source: string };
type M = {
  version: { status: string; is_demo: boolean };
  cos: { code: string; text: string; target_btl: number | null; official: boolean; source: string }[];
  pos: { kind: string; code: string; text: string; official: boolean; source: string }[];
  links: { co: string; po: string; strength: number; approved: boolean }[];
  rows: Row[]; uncovered_cos: string[]; unassessed_concepts: string[];
  blockers: { code: string; ref: string; detail: string }[];
};

function Matrix({ versionId }: { versionId: string }) {
  const { me } = useSession();
  const q = useQuery(`map:${versionId}`, () => call<M>("GET", `/api/v1/versions/${versionId}/mappings`));
  const [err, setErr] = useState<ApiErr>();
  const [coText, setCoText] = useState<Record<string, string>>({});
  const [src, setSrc] = useState("");
  if (q.loading) return <Loading />;
  if (q.error || !q.data) return <ErrorState error={q.error} onRetry={q.reload} />;
  const m = q.data;
  const draft = m.version.status === "draft";
  const put = async (body: unknown) => { setErr(undefined); try { await call("PUT", `/api/v1/versions/${versionId}/mappings`, body); q.reload(); } catch (x) { setErr(x as ApiErr); } };
  const link = (co: string, po: string) => m.links.find((l) => l.co === co && l.po === po);
  const admin = draft && hasRole(me, "admin");
  const pending = m.pos.filter((p) => !p.official);
  const confirm = (ps: M["pos"]) => put({ outcomes: ps.map((p) => ({ kind: p.kind, code: p.code, text: p.text, official: true, source: src.trim() })) });
  const waiting = m.links.filter((l) => !l.approved);
  return (
    <div className="flex flex-col gap-4">
      {m.version.is_demo && <p className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm">Demo release: proposed mapping only. Official PO/PSO codes are never inferred — they must be entered from a cited institutional document.</p>}
      {err && <ErrorState error={err} />}
      <Card>
        <h2 className="font-bold">Release blockers for an official publication ({m.blockers.length})</h2>
        <ul className="mt-2 max-h-40 overflow-auto text-sm">{m.blockers.map((b, i) => <li key={i}><Badge tone="warn">{b.code.replaceAll("_", " ")}</Badge> {b.ref} — {b.detail}</li>)}</ul>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="font-bold">Course outcomes</h2>
          <ul className="mt-2 space-y-2">
            {m.cos.map((c) => (
              <li key={c.code} className="flex flex-col gap-1">
                <div className="flex items-center gap-2"><span className="font-mono text-sm font-bold">{c.code}</span><Badge>target L{c.target_btl ?? "?"}</Badge>{m.uncovered_cos.includes(c.code) && <Badge tone="warn">no concept mapped</Badge>}</div>
                <div className="flex gap-2">
                  <input aria-label={`${c.code} statement`} className={inputCls} disabled={!draft} value={coText[c.code] ?? c.text} placeholder="Statement pending faculty review" onChange={(e) => setCoText({ ...coText, [c.code]: e.target.value })} />
                  {draft && coText[c.code] !== undefined && <Button size="sm" onClick={() => put({ outcomes: [{ kind: "CO", code: c.code, text: coText[c.code], target_btl: c.target_btl, source: "edited in outcomes matrix" }] })}>Save</Button>}
                </div>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <h2 className="font-bold">Programme outcomes</h2>
          {!m.pos.length && <p className="mt-2 text-sm text-muted">No PO/PSO codes entered. Add them from the institution&apos;s approved document.</p>}
          {admin && pending.length > 0 && (
            <div className="mt-3 rounded-xl border border-line bg-canvas p-3 text-sm">
              <Field id="confirm-src" label="Source document and page" hint="The department document these codes are checked against, for example: MBA curriculum book 2024, p. 5">
                <input id="confirm-src" className={inputCls} value={src} onChange={(e) => setSrc(e.target.value)} /></Field>
              <p className="mt-2 text-muted">Confirm a code only after checking its statement against that document.</p>
              <Button className="mt-2" size="sm" disabled={!src.trim()} onClick={() => confirm(pending)}>Confirm all {pending.length} as official</Button>
            </div>
          )}
          <ul className="mt-2 space-y-2 text-sm">{m.pos.map((p) => (
            <li key={p.code} className="flex flex-wrap items-start gap-2">
              <div className="min-w-0 flex-1"><span className="font-mono font-bold">{p.code}</span> {p.text}{" "}
                {p.official ? <Badge tone="teal">official · {p.source}</Badge> : <><Badge tone="warn">unconfirmed</Badge>{p.source && <span className="block text-xs text-muted">{p.source}</span>}</>}</div>
              {admin && !p.official && <Button size="sm" disabled={!src.trim()} title={src.trim() ? undefined : "Enter the source document first"} onClick={() => confirm([p])}>Confirm</Button>}
            </li>))}</ul>
          {admin && (
            <form className="mt-3 grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); void put({ outcomes: [{ kind: f.get("kind"), code: f.get("code"), text: f.get("text"), official: f.get("official") === "on", source: f.get("source") }] }); }}>
              <Field id="pkind" label="Kind"><select id="pkind" name="kind" className={inputCls}><option>PO</option><option>PSO</option></select></Field>
              <Field id="pcode" label="Code"><input id="pcode" name="code" required className={inputCls} /></Field>
              <Field id="ptext" label="Statement"><input id="ptext" name="text" className={inputCls} /></Field>
              <Field id="psrc" label="Source document and page" hint="Required to mark official"><input id="psrc" name="source" className={inputCls} /></Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="official" /> Confirmed official</label>
              <Button type="submit">Add outcome</Button>
            </form>
          )}
        </Card>
      </div>
      {!!m.pos.length && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold">CO → PO links</h2>
            {draft && waiting.length > 0 && <Button size="sm" onClick={() => put({ links: waiting.map((l) => ({ ...l, approved: true })) })}>Approve all {waiting.length} links</Button>}
          </div>
          {draft && waiting.length > 0 && <p className="mt-1 text-sm text-muted">Check each strength (1 low, 2 medium, 3 high) before approving.</p>}
          <div className="mt-2 overflow-x-auto">
            <table className="text-sm"><thead><tr><th className="p-2 text-left">CO</th>{m.pos.map((p) => <th key={p.code} className="p-2">{p.code}</th>)}</tr></thead>
              <tbody>{m.cos.map((c) => (
                <tr key={c.code} className="border-t border-line"><th className="p-2 text-left font-mono">{c.code}</th>
                  {m.pos.map((p) => { const l = link(c.code, p.code); return (
                    <td key={p.code} className="p-1 text-center">
                      <select aria-label={`${c.code} to ${p.code} strength`} disabled={!draft} className="rounded border border-line p-1" value={l?.strength ?? 0}
                        onChange={(e) => Number(e.target.value) && put({ links: [{ co: c.code, po: p.code, strength: Number(e.target.value), approved: l?.approved ?? false }] })}>
                        <option value={0}>–</option><option value={1}>1</option><option value={2}>2</option><option value={3}>3</option></select>
                      {l && <label className="ml-1 text-xs"><input type="checkbox" disabled={!draft} checked={l.approved} onChange={(e) => put({ links: [{ ...l, approved: e.target.checked }] })} /> ok</label>}
                    </td>); })}
                </tr>))}</tbody></table>
          </div>
        </Card>
      )}
      <Card>
        <h2 className="font-bold">Concept mapping matrix</h2>
        <p className="mt-1 text-sm text-muted">Each concept → CO and target Bloom level, with mapped slides, exercises, questions and rubric criteria. Empty cells are gaps.</p>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-muted"><tr><th className="p-2">Concept</th>{m.cos.map((c) => <th key={c.code} className="p-2 text-center">{c.code}</th>)}<th className="p-2">BTL</th><th className="p-2">Slides</th><th className="p-2">Exercises</th><th className="p-2">Questions</th><th className="p-2">Rubric</th></tr></thead>
            <tbody>
              {m.rows.map((r) => (
                <tr key={r.knowledge_id} className="border-t border-line">
                  <td className="p-2"><span className="font-mono text-xs text-muted">{r.knowledge_id}</span> {r.name}</td>
                  {m.cos.map((c) => <td key={c.code} className="p-2 text-center">{r.co === c.code ? <span aria-label="mapped">●</span> : ""}</td>)}
                  <td className="p-2">{r.btl ? `L${r.btl}` : <Badge tone="warn">missing</Badge>}</td>
                  {(["slide", "exercise", "question", "rubric_criterion"] as const).map((k) => <td key={k} className={`p-2 ${r.items[k] ? "" : "bg-amber-50 text-st-developing"}`}>{r.items[k] || "gap"}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export default function Outcomes() {
  return (
    <AdminShell>
      <PageHeader eyebrow="Outcomes" title="CO / PO mapping" />
      <Suspense><VersionPicker>{(vid) => <Matrix key={vid} versionId={vid} />}</VersionPicker></Suspense>
    </AdminShell>
  );
}

"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Source } from "@/lib/types";

export default function SourcePreview() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery(`src:${id}`, () => call<Source>("GET", `/api/v1/sources/${id}`));
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState<Record<number, string>>({});
  const [err, setErr] = useState<ApiErr>();
  const [note, setNote] = useState("");
  if (q.loading) return <AdminShell><Loading /></AdminShell>;
  if (q.error || !q.data) return <AdminShell><ErrorState error={q.error} onRetry={q.reload} /></AdminShell>;
  const s = q.data;
  const pg = s.pages?.find((p) => p.page_no === page);
  async function save() {
    try { await call("PUT", `/api/v1/sources/${id}/pages/${page}`, { corrected_text: draft[page] }); q.reload(); } catch (x) { setErr(x as ApiErr); }
  }
  async function resolve() {
    try { await call("POST", `/api/v1/sources/${id}/resolve`, { note }); q.reload(); } catch (x) { setErr(x as ApiErr); }
  }
  return (
    <AdminShell>
      <PageHeader eyebrow={`Source · ${s.kind}`} title={s.filename}>
        <Badge tone={s.status === "extracted" ? "teal" : "warn"}>{s.status.replace("_", " ")}</Badge>
      </PageHeader>
      {err && <ErrorState error={err} />}
      {!!s.flags.length && (
        <Card className="mb-4 border-amber-300 bg-amber-50">
          <h2 className="font-bold text-st-developing">Needs review before use</h2>
          <ul className="mt-2 list-disc pl-5 text-sm">{s.flags.map((f) => <li key={f}>{f.replaceAll("_", " ")}</li>)}</ul>
          {s.status === "needs_review" && !s.flags.includes("password_protected") && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field id="note" label="Review note"><input id="note" className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
              <Button onClick={resolve} disabled={note.length < 3}>Accept after review</Button>
            </div>
          )}
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-[200px_minmax(0,1fr)_minmax(0,1fr)]">
        <Card>
          <h2 className="mb-2 text-sm font-bold">Pages</h2>
          <ul className="flex flex-wrap gap-1 lg:flex-col">
            {s.pages?.map((p) => (
              <li key={p.page_no}><button onClick={() => setPage(p.page_no)} aria-current={p.page_no === page ? "true" : undefined}
                className={`w-full rounded-lg px-2 py-1 text-left text-sm ${p.page_no === page ? "bg-teal-soft font-semibold" : ""}`}>
                Page {p.page_no} {p.flags.length ? "⚠" : ""}{p.corrected_text ? " ✎" : ""}</button></li>
            ))}
          </ul>
        </Card>
        <Card>
          <h2 className="mb-2 text-sm font-bold">Extracted text {pg?.method === "none" && <Badge tone="warn">needs OCR</Badge>}</h2>
          {pg?.flags.length ? <p className="mb-2 text-xs text-st-developing">{pg.flags.join(", ")}</p> : null}
          <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-3 text-sm">{pg?.text || "(no text)"}</pre>
          {!!pg?.tables.length && <p className="mt-2 text-xs text-muted">{pg.tables.length} table(s) detected</p>}
        </Card>
        <Card>
          <Field id="fix" label="Correction" hint="Used instead of the extracted text when parsing the structure.">
            <textarea id="fix" rows={14} className={inputCls} value={draft[page] ?? pg?.corrected_text ?? pg?.text ?? ""} onChange={(e) => setDraft({ ...draft, [page]: e.target.value })} />
          </Field>
          <Button className="mt-3" variant="primary" onClick={save} disabled={draft[page] === undefined}>Save correction</Button>
        </Card>
      </div>
    </AdminShell>
  );
}

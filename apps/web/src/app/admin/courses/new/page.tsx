"use client";
import Link from "next/link";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, PageHeader } from "@/components/ui";
import { ApiErr, call, upload } from "@/lib/api";
import type { Course, Source } from "@/lib/types";

const KINDS = [["handout", "Course handout (required)"], ["syllabus", "Syllabus"], ["slm", "Self-learning material"], ["notes", "Notes"], ["book", "Approved book"], ["pptx", "Slides (PPTX)"], ["lab", "Lab manual"], ["rubric", "Rubrics"], ["past_paper", "Past papers"], ["other", "Other"]];
const RIGHTS = [["owned", "Institution owns it"], ["licensed", "Licensed for teaching"], ["open", "Openly licensed"], ["permission_pending", "Permission pending"], ["unknown", "Unknown"]];

export default function NewCourse() {
  const [course, setCourse] = useState<Course>();
  const [sources, setSources] = useState<Source[]>([]);
  const [cos, setCos] = useState([{ code: "CO1", text: "", target_btl: 3 }]);
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);

  async function createCourse(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const num = (k: string) => (f.get(k) ? Number(f.get(k)) : null);
    setBusy(true); setErr(undefined);
    try {
      setCourse(await call<Course>("POST", "/api/v1/courses", {
        code: f.get("code"), title: f.get("title"), credits: num("credits"), ltps: f.get("ltps") || null, weeks: num("weeks"),
        language: f.get("language"), discipline: f.get("discipline") || "general",
        outcomes: cos.filter((c) => c.code.trim()),
        assessment: f.get("assessment") ? { notes: String(f.get("assessment")) } : {},
      }));
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }

  async function addSource(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!course) return;
    const form = new FormData(e.currentTarget);
    setBusy(true); setErr(undefined);
    try {
      const s = await upload<Source>(`/api/v1/courses/${course.id}/sources`, form);
      setSources((xs) => [...xs, s]);
      e.currentTarget?.reset();
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }

  return (
    <AdminShell>
      <PageHeader eyebrow="Course intake" title="New course" />
      <ol className="mb-6 flex gap-2 text-sm" aria-label="Wizard steps">
        <li><Badge tone={course ? "teal" : "lavender"}>1 · Course details</Badge></li>
        <li><Badge tone={course ? "lavender" : "neutral"}>2 · Sources</Badge></li>
        <li><Badge tone="neutral">3 · Structure</Badge></li>
      </ol>
      {err && <div className="mb-4"><ErrorState error={err} /></div>}
      {!course ? (
        <Card>
          <form onSubmit={createCourse} className="grid gap-4 md:grid-cols-2">
            <Field id="code" label="Course code"><input id="code" name="code" required pattern="[A-Za-z0-9\-_.]+" className={inputCls} /></Field>
            <Field id="title" label="Title"><input id="title" name="title" required className={inputCls} /></Field>
            <Field id="credits" label="Credits"><input id="credits" name="credits" type="number" step="0.5" min="0" className={inputCls} /></Field>
            <Field id="ltps" label="L-T-P-S" hint="e.g. 2-0-2-0"><input id="ltps" name="ltps" pattern="[0-9]+(-[0-9]+){0,3}" className={inputCls} /></Field>
            <Field id="weeks" label="Weeks"><input id="weeks" name="weeks" type="number" min="1" max="52" className={inputCls} /></Field>
            <Field id="language" label="Teaching language"><select id="language" name="language" className={inputCls}><option value="en">English</option><option value="te">Telugu</option></select></Field>
            <Field id="discipline" label="Discipline" hint="Any discipline: management, law, engineering, arts…"><input id="discipline" name="discipline" className={inputCls} /></Field>
            <Field id="assessment" label="Assessment settings (optional)"><input id="assessment" name="assessment" className={inputCls} placeholder="e.g. 40 internal / 60 end exam" /></Field>
            <fieldset className="md:col-span-2">
              <legend className="text-sm font-semibold">Course outcomes</legend>
              <div className="mt-2 flex flex-col gap-2">
                {cos.map((c, i) => (
                  <div key={i} className="grid grid-cols-[90px_1fr_90px] gap-2">
                    <input aria-label={`Outcome ${i + 1} code`} className={inputCls} value={c.code} onChange={(e) => setCos(cos.map((x, j) => j === i ? { ...x, code: e.target.value } : x))} />
                    <input aria-label={`Outcome ${i + 1} statement`} className={inputCls} value={c.text} placeholder="Statement from the handout" onChange={(e) => setCos(cos.map((x, j) => j === i ? { ...x, text: e.target.value } : x))} />
                    <select aria-label={`Outcome ${i + 1} target Bloom level`} className={inputCls} value={c.target_btl} onChange={(e) => setCos(cos.map((x, j) => j === i ? { ...x, target_btl: Number(e.target.value) } : x))}>
                      {[1, 2, 3, 4, 5, 6].map((l) => <option key={l} value={l}>L{l}</option>)}
                    </select>
                  </div>
                ))}
              </div>
              <Button type="button" size="sm" variant="ghost" className="mt-2" onClick={() => setCos([...cos, { code: `CO${cos.length + 1}`, text: "", target_btl: 3 }])}>Add outcome</Button>
            </fieldset>
            <div className="md:col-span-2"><Button variant="primary" type="submit" disabled={busy}>Create course</Button></div>
          </form>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="font-bold">Add a source for {course.code}</h2>
            <p className="mt-1 text-sm text-muted">The handout alone is enough to start. Everything else is optional. Files are treated as data, never instructions.</p>
            <form onSubmit={addSource} className="mt-4 flex flex-col gap-3">
              <Field id="file" label="File" hint="PDF, HTML (saved course page), PPTX, DOCX, TXT, MD or CSV. Unsupported or unsafe files are quarantined."><input id="file" name="file" type="file" required className={inputCls} /></Field>
              <Field id="kind" label="What is it?"><select id="kind" name="kind" className={inputCls}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field id="rights" label="Usage rights"><select id="rights" name="rights" className={inputCls}>{RIGHTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field id="rights_note" label="Rights note (optional)"><input id="rights_note" name="rights_note" className={inputCls} /></Field>
              <Button variant="primary" type="submit" disabled={busy}>{busy ? "Uploading…" : "Upload and extract"}</Button>
            </form>
          </Card>
          <Card>
            <h2 className="font-bold">Sources</h2>
            {!sources.length && <p className="mt-2 text-sm text-muted">No sources yet.</p>}
            <ul className="mt-3 divide-y divide-line">
              {sources.map((s) => (
                <li key={s.id} className="py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{s.filename}</span>
                    <Badge tone={s.status === "extracted" ? "teal" : s.status === "quarantined" ? "warn" : "lavender"}>{s.status.replace("_", " ")}</Badge>
                    {s.reused_from && <Badge>reused extraction</Badge>}
                  </div>
                  {!!s.flags.length && <p className="mt-1 text-xs text-st-developing">Flags: {s.flags.join(", ")}</p>}
                  {s.job && <p className="mt-1 text-xs text-muted">Extraction job: {s.job.status}{s.job.error ? ` — ${s.job.error}` : ""}</p>}
                  {s.status !== "quarantined" && <Link href={`/admin/sources/${s.id}`} className="text-sm font-semibold text-teal">Preview and correct →</Link>}
                </li>
              ))}
            </ul>
            <Link href={`/admin/courses/${course.id}/structure`} className="mt-4 inline-block font-semibold text-teal">Continue to structure →</Link>
          </Card>
        </div>
      )}
    </AdminShell>
  );
}

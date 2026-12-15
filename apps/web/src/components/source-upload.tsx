"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card, ErrorState, Field, inputCls } from "@/components/ui";
import { ApiErr, upload } from "@/lib/api";
import type { Source } from "@/lib/types";

const KINDS = [["handout", "Course handout"], ["syllabus", "Syllabus"], ["slm", "Self-learning material (course page)"], ["notes", "Notes"], ["book", "Approved book"], ["pptx", "Slides (PPTX)"], ["lab", "Lab manual"], ["rubric", "Rubrics"], ["past_paper", "Past papers"], ["other", "Other"]];
const RIGHTS = [["owned", "Institution owns it"], ["licensed", "Licensed for teaching"], ["open", "Openly licensed"], ["permission_pending", "Permission pending"], ["unknown", "Unknown"]];

/** Upload a course file (handout, course page, notes…) with its rights, and list the course's files. */
export function SourceUpload({ courseId, courseCode, sources, onAdded }: { courseId: string; courseCode: string; sources: Source[]; onAdded: (s: Source) => void }) {
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  async function addSource(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const el = e.currentTarget;
    setBusy(true); setErr(undefined);
    try { onAdded(await upload<Source>(`/api/v1/courses/${courseId}/sources`, new FormData(el))); el.reset(); }
    catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }
  return (
    <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="font-bold">Add a source for {courseCode}</h2>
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
          </Card>
      {err && <div className="lg:col-span-2"><ErrorState error={err} /></div>}
    </div>
  );
}

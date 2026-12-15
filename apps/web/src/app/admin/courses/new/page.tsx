"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, PageHeader } from "@/components/ui";
import { SourceUpload } from "@/components/source-upload";
import { ApiErr, call, upload } from "@/lib/api";
import type { Course, Source } from "@/lib/types";

type Found = { page: number | null; excerpt: string; scan?: boolean };
type Preview = { code?: string; title?: string; credits?: number; ltps?: string; weeks?: number; department?: string; prerequisite?: string;
  outcomes?: { code: string; text: string; btl: number | null; pos: string[] }[]; found: Record<string, Found>; pages: number; ai_used: boolean; scanned_pages: number;
  existing_course_id?: string };


export default function NewCourse() {
  const [course, setCourse] = useState<Course>();
  const [sources, setSources] = useState<Source[]>([]);
  const [cos, setCos] = useState<{ code: string; text: string; target_btl: number; pos?: string[] }[]>([{ code: "CO1", text: "", target_btl: 3 }]);
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const [file, setFile] = useState<File>();
  const [pre, setPre] = useState<Preview>();
  const from = (k: string) => pre?.found[k] && (pre.found[k].scan
    ? <span className="font-semibold text-st-developing">Read from a scanned page {pre.found[k].page}: check it</span>
    : <span className="text-teal">✓ from the handout{pre.found[k].page ? `, page ${pre.found[k].page}` : ""}</span>);

  async function readHandout(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const picked = f.get("handout") as File;
    setBusy(true); setErr(undefined);
    try {
      const fd = new FormData();
      fd.append("file", picked);
      const r = await upload<Preview>("/api/v1/courses/handout-preview", fd);
      setPre(r); setFile(picked);
      if (r.outcomes?.length) setCos(r.outcomes.map((o) => ({ code: o.code, text: o.text, target_btl: o.btl ?? 3, pos: o.pos })));
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }

  async function createCourse(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const num = (k: string) => (f.get(k) ? Number(f.get(k)) : null);
    setBusy(true); setErr(undefined);
    try {
      const c = await call<Course>("POST", "/api/v1/courses", {
        code: f.get("code"), title: f.get("title"), credits: num("credits"), ltps: f.get("ltps") || null, weeks: num("weeks"),
        language: f.get("language"), discipline: f.get("discipline") || "general",
        outcomes: cos.filter((c) => c.code.trim()).map((c) => ({ ...c, pos: c.pos ?? [] })),
        assessment: f.get("assessment") ? { notes: String(f.get("assessment")) } : {},
        prerequisite: f.get("prerequisite") || "", from_handout: !!pre,
      });
      setCourse(c);
      if (file) {  // the same file becomes the course handout; the course page then runs every step by itself
        const fd = new FormData();
        fd.append("file", file); fd.append("kind", "handout"); fd.append("rights", "owned");
        setSources([await upload<Source>(`/api/v1/courses/${c.id}/sources`, fd)]);
        router.push(`/admin/courses/${c.id}`);
      }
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
      {!course && (
        <Card className="mb-4">
          <h2 className="font-bold">1. Upload the course handout PDF</h2>
          <p className="mt-1 text-sm text-muted">The course code, title, L-T-P-S, credits and course outcomes are read from it and filled in below. Check them, then create the course; the same PDF is attached as the handout.</p>
          <form onSubmit={readHandout} className="mt-3 flex flex-wrap items-end gap-3">
            <Field id="handout" label="Handout file" hint="PDF, or a saved course page (HTML)"><input id="handout" name="handout" type="file" required accept=".pdf,.html,.htm,.docx,.txt" className={inputCls} /></Field>
            <Button variant="primary" type="submit" disabled={busy}>{busy ? "Reading…" : "Read the handout"}</Button>
          </form>
          {pre && <p role="status" className="mt-3 text-sm">Read {pre.pages} pages: found {Object.keys(pre.found).filter((k) => !["department", "prerequisite"].includes(k)).join(", ") || "nothing"}{pre.ai_used ? " (AI filled the gaps)" : ""}. Anything blank below was not in the handout: type it in.
            {pre.scanned_pages > 0 && <b className="block text-st-developing">{pre.scanned_pages} page(s) were scanned pictures and were read with text recognition (OCR). Check every value; course outcomes are not filled from scanned tables, so type them or let Read with AI propose them in step 2.</b>}</p>}
          {pre?.existing_course_id && <p className="mt-2 text-sm font-semibold text-st-developing">Course {pre.code} already exists. <Link className="underline" href={`/admin/courses/${pre.existing_course_id}`}>Open it</Link> instead, or change the code.</p>}
        </Card>
      )}
      {!course ? (
        <Card>
          <h2 className="mb-3 font-bold">{pre ? "2. Check the details and create the course" : "Or type the details"}</h2>
          <form key={pre ? JSON.stringify(pre.found) : "blank"} onSubmit={createCourse} className="grid gap-4 md:grid-cols-2">
            <Field id="code" label="Course code" hint={from("code")}><input id="code" name="code" required pattern="[A-Za-z0-9\-_.]+" defaultValue={pre?.code} className={inputCls} /></Field>
            <Field id="title" label="Title" hint={from("title")}><input id="title" name="title" required defaultValue={pre?.title} className={inputCls} /></Field>
            <Field id="credits" label="Credits" hint={from("credits")}><input id="credits" name="credits" type="number" step="0.5" min="0" defaultValue={pre?.credits} className={inputCls} /></Field>
            <Field id="ltps" label="L-T-P-S" hint={from("ltps") || "e.g. 2-0-2-0"}><input id="ltps" name="ltps" pattern="[0-9]+(-[0-9]+){0,3}" defaultValue={pre?.ltps} className={inputCls} /></Field>
            <Field id="weeks" label="Weeks" hint={from("weeks")}><input id="weeks" name="weeks" type="number" min="1" max="52" defaultValue={pre?.weeks} className={inputCls} /></Field>
            <Field id="prerequisite" label="Pre-requisite (as printed)" hint={from("prerequisite")}><input id="prerequisite" name="prerequisite" defaultValue={pre?.prerequisite} className={inputCls} /></Field>
            <Field id="language" label="Teaching language"><select id="language" name="language" className={inputCls}><option value="en">English</option><option value="te">Telugu</option></select></Field>
            <Field id="discipline" label="Discipline" hint={from("department") || "Any discipline: management, law, engineering, arts…"}><input id="discipline" name="discipline" defaultValue={pre?.department} className={inputCls} /></Field>
            <Field id="assessment" label="Assessment settings (optional)"><input id="assessment" name="assessment" className={inputCls} placeholder="e.g. 40 internal / 60 end exam" /></Field>
            <fieldset className="md:col-span-2">
              <legend className="text-sm font-semibold">Course outcomes {from("outcomes")}</legend>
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
          <div>
            <SourceUpload courseId={course.id} courseCode={course.code} sources={sources} onAdded={(x) => setSources((xs) => [...xs, x])} />
            <Link href={`/admin/courses/${course.id}`} className="mt-4 inline-block font-semibold text-teal">Continue to the course steps →</Link>
          </div>
      )}
    </AdminShell>
  );
}

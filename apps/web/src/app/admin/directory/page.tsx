"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { FeedPreview, type Preview } from "@/components/feed-preview";
import { Badge, Button, Card, Dialog, Empty, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call, upload } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Kind = "departments" | "programmes" | "faculty" | "students" | "classes" | "enrolments";
export type Unit = { id: string; code: string; name: string; people: number; department: string | null; programmes: number };
type Sheet = { kind: Kind; rows: number; errors: { row: number; error: string }[]; error_count: number; feed: Feed };
type Feed = { units?: unknown[]; people?: unknown[]; offerings?: unknown[]; enrolments?: unknown[]; teaching?: unknown[] };
type Klass = { id: string; external_id: string; title: string; course_code: string; course_title: string; term: string | null; learners: number;
  faculty: { id: string; name: string }[]; published: boolean };
type Member = { id: string; display_name: string; status: string; email: string; institution_id: string; section: string; is_demo: boolean };
type Temp = { name: string; email: string; institution_id: string; password: string };

const KINDS: { kind: Kind; label: string; cols: string; note: string }[] = [
  { kind: "departments", label: "1 · Departments", cols: "code, name", note: "Short code (used in other sheets) and full name." },
  { kind: "programmes", label: "2 · Programmes", cols: "code, name, department", note: "Department by its code or name." },
  { kind: "faculty", label: "3 · Faculty", cols: "employee_id, name, email, department", note: "People who teach. Department must be on the list (code or name)." },
  { kind: "students", label: "4 · Students", cols: "roll_no, name, email, programme, year, section", note: "Roll number is the student's ID everywhere. Programme must be on the list; its department is filled in." },
  { kind: "classes", label: "5 · Classes", cols: "course_code, term, section, faculty_id", note: "One row per section. The course must exist here first. Several faculty: separate IDs with ;" },
  { kind: "enrolments", label: "6 · Enrolments", cols: "roll_no, course_code, term, section", note: "Which students are in which class." },
];
const classKey = (course: string, term: string, section: string) => [course, term, section].filter((x) => x.trim()).map((x) => x.replace(/\s+/g, "").toUpperCase()).join("-");

export default function Directory() {
  const { me } = useSession();
  const admin = hasRole(me, "admin");
  const canEdit = hasRole(me, "admin", "coordinator");
  const classes = useQuery("classes", () => call<Klass[]>("GET", "/api/v1/admin/classes"));
  const units = useQuery("units", () => call<{ departments: Unit[]; programmes: Unit[] }>("GET", "/api/v1/admin/units"));
  const courses = useQuery("org", () => call<{ courses: { id: string; code: string; title: string }[] }>("GET", "/api/v1/admin/org"));
  const [kind, setKind] = useState<Kind>("students");
  const [sheet, setSheet] = useState<Sheet>();
  const [feed, setFeed] = useState<Feed>();
  const [pv, setPv] = useState<Preview>();
  const [err, setErr] = useState<ApiErr>();
  const [done, setDone] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [addClass, setAddClass] = useState(false);
  const [open, setOpen] = useState<Klass>();
  const [temps, setTemps] = useState<{ title: string; people: Temp[] }>();

  const reset = () => { setErr(undefined); setDone(undefined); setPv(undefined); };
  async function preview(f: Feed) {
    setFeed(f);
    setPv(await call<Preview>("POST", "/api/v1/integrations/erp/preview", { feed: f, source: "spreadsheet" }));
  }
  async function read(file?: File) {
    if (!file) return;
    reset(); setSheet(undefined); setBusy(true);
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);
    try {
      const s = await upload<Sheet>("/api/v1/admin/directory/sheet", form);
      setSheet(s);
      await preview(s.feed);
    } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  }
  async function apply() {
    if (!pv || !feed) return;
    try {
      const r = await call<{ replayed: boolean; counts: Record<string, number> }>("POST", "/api/v1/integrations/erp/sync", { feed, source: "spreadsheet", feed_hash: pv.feed_hash });
      setDone(r.replayed ? "Already applied; nothing was repeated." : `Saved: ${r.counts.create} created, ${r.counts.update + r.counts.link} updated, ${r.counts.conflict} skipped.`);
      setPv(undefined); setSheet(undefined); setFeed(undefined); classes.reload(); units.reload();
    } catch (e) { setErr(e as ApiErr); }
  }
  async function newClass(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const [course, term, section] = ["course", "term", "section"].map((k) => String(f.get(k) ?? "").trim());
    const id = classKey(course, term, section);
    const faculty = String(f.get("faculty") ?? "").split(/[;,]/).map((x) => x.trim()).filter(Boolean);
    reset(); setSheet(undefined); setAddClass(false);
    try { await preview({ offerings: [{ id, course, term, section }], teaching: faculty.map((person) => ({ person, offering: id })) }); } catch (x) { setErr(x as ApiErr); }
  }
  async function passwords(k: Klass) {
    if (!window.confirm(`Create temporary passwords for students in ${k.title} who cannot sign in yet? They are shown once; share them privately.`)) return;
    try {
      const r = await call<{ people: Temp[] }>("POST", "/api/v1/admin/people/passwords", { offering_id: k.id, only_without_password: true });
      setTemps({ title: k.title, people: r.people });
    } catch (e) { setErr(e as ApiErr); }
  }

  const info = KINDS.find((k) => k.kind === kind)!;
  return (
    <AdminShell>
      <PageHeader eyebrow="Institution data" title="Students & classes">
        {canEdit && <Button onClick={() => { setAddClass(true); }}>Add class</Button>}
      </PageHeader>
      <p className="-mt-2 mb-4 max-w-3xl text-sm text-muted">Enter your institution&apos;s records here; no ERP connection is needed. Upload sheets in the order shown. Every upload is previewed first, problems are listed row by row, and nothing is deleted.</p>

      {canEdit && (
        <Card aria-label="Import a spreadsheet">
          <h2 className="font-bold">Import a spreadsheet</h2>
          <div className="mt-3 flex flex-wrap gap-2" role="tablist" aria-label="Sheet type">
            {KINDS.map((k) => (
              <button key={k.kind} role="tab" aria-selected={kind === k.kind} onClick={() => { setKind(k.kind); setSheet(undefined); reset(); }}
                className={`rounded-lg border px-3 py-1.5 text-sm ${kind === k.kind ? "border-teal bg-teal/10 font-semibold" : "border-line"}`}>{k.label}</button>
            ))}
          </div>
          <p className="mt-3 text-sm">Columns: <code className="rounded bg-surface px-1">{info.cols}</code></p>
          <p className="text-xs text-muted">{info.note} Column names can vary (Roll No, Regd No, Email ID …). Excel (.xlsx) or CSV, first sheet, first row = column names.</p>
          <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
            <label className="cursor-pointer rounded-xl bg-teal px-4 py-2 font-semibold text-white">{busy ? "Reading…" : "Choose file"}
              <input type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="sr-only" disabled={busy}
                onChange={(e) => { void read(e.target.files?.[0]); e.target.value = ""; }} /></label>
            <a className="text-teal underline" href={`/api/v1/admin/directory/template/${kind}`} download>Download a template</a>
          </div>
          {sheet && (
            <div className="mt-3 text-sm" role="status">
              <p><b>{sheet.rows}</b> {sheet.rows === 1 ? "row" : "rows"} read{sheet.error_count ? <>, <b className="text-warn">{sheet.error_count}</b> with problems (left out)</> : ", no problems"}.</p>
              {!!sheet.errors.length && <ul className="mt-1 max-h-40 overflow-auto rounded-lg border border-line p-2 text-xs">{sheet.errors.map((x, i) => <li key={i}>Row {x.row}: {x.error}</li>)}</ul>}
            </div>
          )}
          {err && <div className="mt-3"><ErrorState error={err} /></div>}
          {done && <p role="status" className="mt-3 text-sm font-semibold text-teal">{done}</p>}
        </Card>
      )}
      {pv && <FeedPreview pv={pv} canApply={admin} onApply={apply} idLabel="ID" />}

      <UnitsCard data={units.data} error={units.error} reload={units.reload} admin={admin} canEdit={canEdit}
        onAdd={async (u) => { reset(); setSheet(undefined); try { await preview({ units: [u] }); } catch (x) { setErr(x as ApiErr); } }} />

      <Card aria-label="Classes" className="mt-4">
        <h2 className="font-bold">Classes</h2>
        {classes.loading && <Loading />}
        {classes.error && <ErrorState error={classes.error} onRetry={classes.reload} />}
        {classes.data && !classes.data.length && <Empty title="No classes yet">Upload a classes sheet or use Add class.</Empty>}
        {!!classes.data?.length && (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-left text-sm [&_td]:pr-3 [&_th]:pr-3">
              <thead className="text-xs text-muted"><tr><th className="py-2">Class</th><th>Course</th><th>Term</th><th>Faculty</th><th>Students</th><th>Release</th><th /></tr></thead>
              <tbody className="divide-y divide-line">
                {classes.data.map((k) => (
                  <tr key={k.id}>
                    <td className="py-2"><button className="font-semibold text-teal underline" onClick={() => setOpen(k)}>{k.external_id}</button><div className="text-xs text-muted">{k.title}</div></td>
                    <td>{k.course_code}</td><td>{k.term ?? "—"}</td>
                    <td>{k.faculty.map((x) => x.name).join(", ") || <span className="text-warn">none</span>}</td>
                    <td>{k.learners}</td>
                    <td>{k.published ? <Badge tone="teal">published</Badge> : <Badge>not yet</Badge>}</td>
                    <td className="text-right">{admin && !!k.learners && <Button size="sm" onClick={() => passwords(k)}>Temporary passwords</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Dialog open={addClass} onClose={() => setAddClass(false)} title="Add class">
        <form onSubmit={newClass} className="flex flex-col gap-3">
          <Field id="course" label="Course"><select id="course" name="course" required className={inputCls}>
            {courses.data?.courses.map((c) => <option key={c.id} value={c.code}>{c.code} · {c.title}</option>)}</select></Field>
          <Field id="term" label="Term" hint="For example 2026-ODD"><input id="term" name="term" required className={inputCls} /></Field>
          <Field id="section" label="Section"><input id="section" name="section" className={inputCls} /></Field>
          <Field id="faculty" label="Faculty employee IDs" hint="Optional. Separate several with ;"><input id="faculty" name="faculty" className={inputCls} /></Field>
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setAddClass(false)}>Cancel</Button><Button variant="primary" type="submit">Preview</Button></div>
        </form>
      </Dialog>
      {open && <Roster k={open} canEdit={canEdit} onClose={() => { setOpen(undefined); classes.reload(); }}
        onEnrol={async (rolls) => { setOpen(undefined); reset(); setSheet(undefined); try { await preview({ enrolments: rolls.map((person) => ({ person, offering: open.external_id })) }); } catch (x) { setErr(x as ApiErr); } }} />}
      <TempPasswords temps={temps} onClose={() => setTemps(undefined)} />
    </AdminShell>
  );
}

function Roster({ k, canEdit, onClose, onEnrol }: { k: Klass; canEdit: boolean; onClose: () => void; onEnrol: (rolls: string[]) => void }) {
  const list = useQuery(`roster:${k.id}`, () => call<Member[]>("GET", `/api/v1/offerings/${k.id}/roster`));
  const [err, setErr] = useState<ApiErr>();
  async function withdraw(m: Member) {
    if (!window.confirm(`Withdraw ${m.display_name} from ${k.external_id}? Their work is kept; they lose access to this class.`)) return;
    try { await call("POST", "/api/v1/admin/enrollments/withdraw", { user_id: m.id, offering_id: k.id }); list.reload(); } catch (e) { setErr(e as ApiErr); }
  }
  return (
    <Dialog open onClose={onClose} title={`${k.external_id} · students`}>
      {canEdit && (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); const v = String(new FormData(e.currentTarget).get("rolls") ?? ""); const r = v.split(/[\s,;]+/).filter(Boolean); if (r.length) onEnrol(r); }}>
          <label htmlFor="rolls" className="sr-only">Roll numbers to enrol</label>
          <input id="rolls" name="rolls" placeholder="Roll numbers to enrol" className={inputCls} />
          <Button type="submit">Preview</Button>
        </form>
      )}
      {err && <ErrorState error={err} />}
      {list.loading && <Loading />}
      {list.data && !list.data.length && <p className="mt-3 text-sm text-muted">No students yet.</p>}
      {!!list.data?.length && (
        <div className="mt-3 max-h-96 overflow-auto">
          <table className="w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th>Roll no</th><th>Name</th><th>Sec</th><th>Status</th><th /></tr></thead>
            <tbody className="divide-y divide-line">{list.data.map((m) => (
              <tr key={m.id} className={m.status === "active" ? "" : "text-muted"}>
                <td className="py-1">{m.institution_id || "—"}</td><td>{m.display_name}<div className="text-xs text-muted">{m.email}</div></td><td>{m.section}</td>
                <td>{m.status}</td><td className="text-right">{canEdit && m.status === "active" && <button className="text-xs underline" onClick={() => withdraw(m)}>Withdraw</button>}</td>
              </tr>))}</tbody></table>
        </div>
      )}
    </Dialog>
  );
}

function TempPasswords({ temps, onClose }: { temps?: { title: string; people: Temp[] }; onClose: () => void }) {
  if (!temps) return null;
  const csv = () => {
    const q = (s: string) => `"${s.replace(/"/g, '""')}"`;
    const body = ["roll_no,name,email,temporary_password", ...temps.people.map((p) => [p.institution_id, p.name, p.email, p.password].map(q).join(","))].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], { type: "text/csv" }));
    a.download = "temporary-passwords.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <Dialog open onClose={onClose} title={`Temporary passwords · ${temps.title}`}>
      {!temps.people.length ? <p className="text-sm">Everyone in this class can already sign in. Nothing was changed.</p> : (
        <>
          <p className="text-sm"><b>Shown only now.</b> Download the list and share each password privately. Each student must choose a new password at first sign-in.</p>
          <Button className="mt-3" variant="primary" onClick={csv}>Download {temps.people.length} as CSV</Button>
          <ul className="mt-3 max-h-60 overflow-auto text-sm">{temps.people.map((p) => <li key={p.email} className="border-t border-line py-1">{p.institution_id || p.email} · {p.name}</li>)}</ul>
        </>
      )}
    </Dialog>
  );
}

function UnitsCard({ data, error, reload, admin, canEdit, onAdd }: { data?: { departments: Unit[]; programmes: Unit[] }; error?: ApiErr; reload: () => void;
  admin: boolean; canEdit: boolean; onAdd: (u: { kind: string; code: string; name: string; department: string }) => void }) {
  const [adding, setAdding] = useState<"department" | "programme">();
  const [err, setErr] = useState<ApiErr>();
  async function rename(u: Unit) {
    const name = window.prompt(`New name for ${u.code} (the code stays the same)`, u.name)?.trim();
    if (!name || name === u.name) return;
    try { await call("PUT", `/api/v1/admin/units/${u.id}`, { name }); reload(); } catch (e) { setErr(e as ApiErr); }
  }
  async function move(u: Unit, department_id: string) {
    try { await call("PUT", `/api/v1/admin/units/${u.id}`, { department_id }); reload(); } catch (e) { setErr(e as ApiErr); }
  }
  async function remove(u: Unit) {
    if (!window.confirm(`Remove ${u.code} · ${u.name} from the list? Only unused entries can be removed.`)) return;
    try { await call("DELETE", `/api/v1/admin/units/${u.id}`); reload(); } catch (e) { setErr(e as ApiErr); }
  }
  const depts = data?.departments ?? [];
  const actions = (u: Unit) => admin && (
    <span className="space-x-3 text-xs"><button className="underline" onClick={() => rename(u)}>Rename</button>
      {!u.people && !u.programmes && <button className="underline" onClick={() => remove(u)}>Remove</button>}</span>);
  return (
    <Card aria-label="Departments and programmes" className="mt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">Departments &amp; programmes</h2>
        {canEdit && <div className="flex gap-2"><Button size="sm" onClick={() => setAdding("department")}>Add department</Button>
          <Button size="sm" onClick={() => setAdding("programme")} disabled={!depts.length}>Add programme</Button></div>}
      </div>
      <p className="text-xs text-muted">People&apos;s programme and department must be on these lists, so reports group correctly. Codes never change; names can.</p>
      {error && <ErrorState error={error} onRetry={reload} />}
      {err && <ErrorState error={err} />}
      {data && !depts.length && <Empty title="No departments yet">Add one, or upload a departments sheet.</Empty>}
      <div className="mt-2 grid gap-3 md:grid-cols-2">
        {depts.map((d) => (
          <div key={d.id} className="rounded-xl border border-line p-3">
            <div className="flex items-start justify-between gap-2">
              <div><b>{d.code}</b> · {d.name}<div className="text-xs text-muted">{d.people} {d.people === 1 ? "person" : "people"}</div></div>{actions(d)}
            </div>
            <ul className="mt-2 text-sm">{data!.programmes.filter((p) => p.department === d.code).map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-1">
                <span><b>{p.code}</b> · {p.name} <span className="text-xs text-muted">({p.people})</span></span>
                <span className="flex items-center gap-3">{admin && depts.length > 1 && (
                  <select aria-label={`Move ${p.code} to department`} className="rounded border border-line bg-white px-1 text-xs" value={d.id} onChange={(e) => move(p, e.target.value)}>
                    {depts.map((x) => <option key={x.id} value={x.id}>{x.code}</option>)}</select>)}{actions(p)}</span>
              </li>))}</ul>
          </div>
        ))}
      </div>
      <Dialog open={!!adding} onClose={() => setAdding(undefined)} title={adding === "programme" ? "Add programme" : "Add department"}>
        <form className="flex flex-col gap-3" onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          onAdd({ kind: adding!, code: String(f.get("code")).trim(), name: String(f.get("uname")).trim(), department: String(f.get("dept") ?? "") });
          setAdding(undefined);
        }}>
          <Field id="ucode" label="Code" hint="Short, as used in sheets, e.g. MGMT or BBA"><input id="ucode" name="code" required maxLength={64} className={inputCls} /></Field>
          <Field id="uname" label="Name"><input id="uname" name="uname" required maxLength={200} className={inputCls} /></Field>
          {adding === "programme" && <Field id="udept" label="Department"><select id="udept" name="dept" required className={inputCls}>
            {depts.map((d) => <option key={d.id} value={d.code}>{d.code} · {d.name}</option>)}</select></Field>}
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setAdding(undefined)}>Cancel</Button><Button variant="primary" type="submit">Preview</Button></div>
        </form>
      </Dialog>
    </Card>
  );
}

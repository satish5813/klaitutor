"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Dialog, Empty, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { api, ApiErr, call, unwrap } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Person = { id: string; display_name: string; email: string; active: boolean; profile?: Record<string, string> };
const PROFILE = [["institution_id", "Roll no / employee ID"], ["programme", "Programme"], ["year", "Year"], ["section", "Section"], ["department", "Department"]] as const;
type Unit = { id: string; code: string; name: string; department: string | null };
const profileOf = (f: FormData) => Object.fromEntries(PROFILE.map(([k]) => [k, String(f.get(k) ?? "")])) as Record<(typeof PROFILE)[number][0], string>;

export default function People() {
  const { me } = useSession();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [edit, setEdit] = useState<Person>();
  const [programme, setProgramme] = useState("");
  const [department, setDepartment] = useState("");
  const units = useQuery("units", () => call<{ departments: Unit[]; programmes: Unit[] }>("GET", "/api/v1/admin/units"));
  const people = useQuery(`people:${q}:${programme}:${department}`, () => unwrap(api.GET("/api/v1/admin/people", { params: { query: { q, programme, department } } })));
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      await unwrap(api.POST("/api/v1/admin/people", { body: { email: String(f.get("email")), display_name: String(f.get("name")), password: String(f.get("password")), locale: "en", profile: profileOf(f) } }));
      setOpen(false);
      people.reload();
    } catch (x) { setErr(x as ApiErr); }
  }
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!edit) return;
    const f = new FormData(e.currentTarget);
    try {
      await call("PUT", `/api/v1/admin/people/${edit.id}`, { display_name: String(f.get("name")), active: f.get("active") === "on", profile: profileOf(f) });
      setEdit(undefined);
      people.reload();
    } catch (x) { setErr(x as ApiErr); }
  }
  const options = (k: string) => (k === "programme" ? units.data?.programmes : k === "department" ? units.data?.departments : undefined);
  const profileFields = (p?: Person) => PROFILE.map(([k, label]) => {
    const list = options(k);
    return (
      <Field key={k} id={`pf-${k}`} label={label} hint={k === "department" ? "Filled in from the programme when left empty." : undefined}>
        {list ? <select id={`pf-${k}`} name={k} defaultValue={p?.profile?.[k] ?? ""} className={inputCls}><option value="">—</option>
          {list.map((u) => <option key={u.id} value={u.code}>{u.code} · {u.name}</option>)}</select>
          : <input id={`pf-${k}`} name={k} defaultValue={p?.profile?.[k] ?? ""} className={inputCls} />}
      </Field>);
  });
  return (
    <AdminShell>
      <PageHeader eyebrow="Access" title="People">
        {hasRole(me, "admin") && <Button variant="primary" onClick={() => { setErr(undefined); setOpen(true); }}>Add person</Button>}
      </PageHeader>
      <Card>
        <label htmlFor="q" className="text-sm font-semibold">Search</label>
        <div className="mt-1 flex flex-wrap gap-2">
          <input id="q" className={`${inputCls} max-w-sm`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email or roll no" />
          <select aria-label="Department" className={`${inputCls} w-auto`} value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>{units.data?.departments.map((u) => <option key={u.id} value={u.code}>{u.code} · {u.name}</option>)}</select>
          <select aria-label="Programme" className={`${inputCls} w-auto`} value={programme} onChange={(e) => setProgramme(e.target.value)}>
            <option value="">All programmes</option>{units.data?.programmes.filter((u) => !department || u.department === department)
              .map((u) => <option key={u.id} value={u.code}>{u.code} · {u.name}</option>)}</select>
        </div>
        <div className="mt-4 overflow-x-auto">
          {people.loading && <Loading />}
          {people.error && <ErrorState error={people.error} onRetry={people.reload} />}
          {people.data && !people.data.length && <Empty title="No matches" />}
          {!!people.data?.length && (
            <table className="w-full text-left text-sm">
              <thead className="text-muted"><tr><th className="py-2">Name</th><th>ID</th><th>Email</th><th>Programme · section</th><th>Roles</th><th>Classes</th><th /></tr></thead>
              <tbody className="divide-y divide-line">
                {people.data.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2 font-semibold">{p.display_name} {p.is_demo && <Badge tone="demo">Demo</Badge>} {!p.active && <Badge tone="warn">Inactive</Badge>}</td>
                    <td>{p.profile?.institution_id ?? ""}</td>
                    <td>{p.email}</td>
                    <td>{[p.profile?.programme, p.profile?.year && `Y${p.profile.year}`, p.profile?.section].filter(Boolean).join(" · ") || p.profile?.department || ""}</td>
                    <td className="space-x-1">{p.roles.map((r, i) => <Badge key={i}>{String((r as { role: string }).role)}</Badge>)}</td>
                    <td>{p.enrollments.length}</td>
                    <td className="text-right">{hasRole(me, "admin") && <button className="text-xs underline" onClick={() => { setErr(undefined); setEdit(p); }}>Edit</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>
      <Dialog open={open} onClose={() => setOpen(false)} title="Add person">
        <form onSubmit={create} className="flex flex-col gap-3">
          <Field id="name" label="Display name"><input id="name" name="name" required className={inputCls} /></Field>
          <Field id="email" label="Email"><input id="email" name="email" type="email" required className={inputCls} /></Field>
          <Field id="password" label="Initial password" hint="At least 10 characters. Share it privately."><input id="password" name="password" type="password" minLength={10} required className={inputCls} /></Field>
          <details><summary className="cursor-pointer text-sm">Institution details</summary><div className="mt-2 flex flex-col gap-3">{profileFields()}</div></details>
          {err && <ErrorState error={err} />}
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" type="submit">Create</Button></div>
        </form>
      </Dialog>
      <Dialog open={!!edit} onClose={() => setEdit(undefined)} title={`Edit ${edit?.display_name ?? ""}`}>
        {edit && <form key={edit.id} onSubmit={save} className="flex flex-col gap-3">
          <Field id="ename" label="Display name"><input id="ename" name="name" defaultValue={edit.display_name} required className={inputCls} /></Field>
          {profileFields(edit)}
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="active" defaultChecked={edit.active} /> Can sign in (untick to deactivate; nothing is deleted)</label>
          {err && <ErrorState error={err} />}
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setEdit(undefined)}>Cancel</Button><Button variant="primary" type="submit">Save</Button></div>
        </form>}
      </Dialog>
    </AdminShell>
  );
}

"use client";
import { useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { MindMap } from "@/components/alternatives";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, inputCls } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";
import type { Course } from "@/lib/types";

type Entry = { code: string; detail: string; target_type: string; id: string; ref: string };
type Check = { ready: boolean; status: string; is_demo: boolean; blockers: Entry[]; warnings: Entry[] };
type Q = { target_type: string; id: string; ref: string; kind: string; node: string; language: string; status: string; origin: string; required: boolean; revision: number; checks_failed: number };
type Detail = { target_type: string; id: string; ref: string; status: string; revision: number; kind: string; origin: string; content: Record<string, unknown>; checks: { passed?: number; failed?: number; results?: { claim: string; ok: boolean }[] }; sources: { ref: unknown; text: string | null }[]; diff: string[]; comments: { decision: string; comment: string; revision: number; at: string }[] };
type Rel = { versions: { id: string; number: number; label: string; status: string; is_demo: boolean; published_at: string | null }[]; offerings: { id: string; title: string; current_version_id: string | null }[]; history: { action: string; version_id: string; detail: Record<string, unknown>; at: string }[] };

function DetailPanel({ id, type, frozen, onDecided }: { id: string; type: string; frozen: boolean; onDecided: () => void }) {
  const q = useQuery(`rv:${type}:${id}`, () => call<Detail>("GET", `/api/v1/review/${type}/${id}`));
  const [comment, setComment] = useState("");
  const [err, setErr] = useState<ApiErr>();
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  const decide = async (decision: string) => {
    setErr(undefined);
    try { await call("POST", `/api/v1/review/${type}/${id}`, { decision, comment, revision: d.revision }); setComment(""); q.reload(); onDecided(); } catch (x) { setErr(x as ApiErr); }
  };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2"><span className="break-all font-mono text-sm font-bold">{d.ref}</span><Badge tone={d.status === "approved" ? "teal" : d.status === "rejected" ? "warn" : "lavender"}>{d.status}</Badge><Badge>rev {d.revision}</Badge><Badge>{d.kind}</Badge><Badge>{d.origin}</Badge></div>
      <section><h3 className="text-xs font-bold uppercase text-teal">Source</h3>
        {d.sources.length ? <ul className="mt-1 space-y-1 text-sm">{d.sources.map((s, i) => <li key={i} className="rounded-lg bg-canvas p-2"><span className="text-xs text-muted">{typeof s.ref === "string" ? s.ref : JSON.stringify(s.ref)}</span>{s.text && <p className="mt-1 whitespace-pre-wrap">{s.text}</p>}</li>)}</ul> : <p className="text-sm text-st-developing">No cited source.</p>}</section>
      {d.checks?.results && <section><h3 className="text-xs font-bold uppercase text-teal">Automated checks ({d.checks.passed} passed, {d.checks.failed} failed)</h3>
        <ul className="mt-1 text-sm">{d.checks.results.map((r, i) => <li key={i} className={r.ok ? "" : "text-st-revision"}>{r.ok ? "✓" : "✗"} {r.claim}</li>)}</ul></section>}
      {d.diff.length > 0 && <section><h3 className="text-xs font-bold uppercase text-teal">Changes since previous revision</h3>
        <pre className="mt-1 max-h-60 overflow-auto rounded-lg bg-white p-2 text-xs">{d.diff.map((l, i) => <div key={i} className={l.startsWith("+") ? "bg-green-50 text-green-800" : l.startsWith("-") ? "bg-red-50 text-red-800" : "text-muted"}>{l}</div>)}</pre></section>}
      <section><h3 className="text-xs font-bold uppercase text-teal">Draft</h3>
        {d.kind === "lesson" ? <div className="mt-2 rounded-xl border border-line bg-white p-4"><LessonView lesson={d.content as Lesson} /></div>
          : d.kind === "mindmap" && Array.isArray(d.content.branches) ? <div className="mt-2"><MindMap content={{ center: String(d.content.central ?? ""), branches: (d.content.branches as { label: string; points: string[] }[]).map((b) => ({ label: b.label, children: b.points })), title: "" }} /></div>
          : <pre className="mt-1 max-h-72 overflow-auto rounded-lg bg-canvas p-2 text-xs">{JSON.stringify(d.content, null, 2)}</pre>}</section>
      <section><h3 className="text-xs font-bold uppercase text-teal">Reviewer comments</h3>
        {d.comments.length ? <ol className="mt-1 space-y-1 text-sm">{d.comments.map((c, i) => <li key={i}><b>{c.decision}</b> on rev {c.revision} · {ist(c.at)}{c.comment ? ` — ${c.comment}` : ""}</li>)}</ol> : <p className="text-sm text-muted">None yet.</p>}</section>
      {!frozen && <section>
        <label htmlFor="rc" className="text-sm font-semibold">Comment</label>
        <textarea id="rc" rows={3} className={inputCls} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Required when rejecting or requesting changes" />
        {err && <div className="mt-2"><ErrorState error={err} /></div>}
        <div className="mt-2 flex flex-wrap gap-2"><Button variant="primary" onClick={() => decide("accept")}>Accept</Button><Button onClick={() => decide("changes")}>Request changes</Button><Button variant="danger" onClick={() => decide("reject")}>Reject</Button><Button variant="ghost" onClick={() => decide("comment")}>Comment only</Button></div>
      </section>}
    </div>
  );
}

function Releases({ course, versionId, check, onChange }: { course: Course; versionId: string; check?: Check; onChange: () => void }) {
  const router = useRouter();
  const q = useQuery(`rel:${course.id}:${versionId}`, () => call<Rel>("GET", `/api/v1/courses/${course.id}/releases`));
  const [offs, setOffs] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [rb, setRb] = useState({ offering: "", to: "", reason: "", repin: false });
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  const run = async (fn: () => Promise<void>) => { setErr(undefined); setMsg(""); try { await fn(); q.reload(); onChange(); } catch (x) { setErr(x as ApiErr); } };
  const d = q.data;
  const current = d?.versions.find((v) => v.id === versionId);
  const name = (id: string | null) => { const v = d?.versions.find((x) => x.id === id); return v ? `v${v.number}` : "none"; };
  return (
    <Card>
      <h2 className="font-bold">Releases</h2>
      {d && <>
        <ul className="mt-2 space-y-1 text-sm">{d.versions.map((v) => <li key={v.id}>v{v.number} · {v.label} · <Badge tone={v.status === "published" ? "teal" : v.status === "draft" ? "lavender" : "neutral"}>{v.status}</Badge>{v.published_at ? ` · ${ist(v.published_at)}` : ""}</li>)}</ul>
        <p className="mt-2 text-sm">Offerings: {d.offerings.map((o) => `${o.title} → ${name(o.current_version_id)}`).join(" · ")}</p>
        {current?.status === "draft" ? (
          <div className="mt-3 rounded-xl bg-canvas p-3">
            <h3 className="font-semibold">Publish v{current.number}</h3>
            <p className="text-xs text-muted">Publishing freezes this version. Learners already enrolled stay on their pinned release; chosen offerings serve this one to new enrollments.</p>
            <input aria-label="Release label" className={`${inputCls} mt-2`} placeholder="Label (optional)" value={label} onChange={(e) => setLabel(e.target.value)} />
            <fieldset className="mt-2 text-sm"><legend className="font-semibold">Serve to</legend>{d.offerings.map((o) => <label key={o.id} className="mr-3 block"><input type="checkbox" checked={offs.includes(o.id)} onChange={(e) => setOffs(e.target.checked ? [...offs, o.id] : offs.filter((x) => x !== o.id))} /> {o.title}</label>)}</fieldset>
            <Button className="mt-2" variant="primary" disabled={!check?.ready} onClick={() => run(async () => { const r = await call<{ pinned: number }>("POST", `/api/v1/versions/${versionId}/publish`, { label, offering_ids: offs }); setMsg(`Published. ${r.pinned} enrollment(s) pinned.`); })}>{check?.ready ? "Publish release" : "Blocked — see checks"}</Button>
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => run(async () => { const nv = await call<{ id: string }>("POST", `/api/v1/courses/${course.id}/versions`); router.replace(`?version=${nv.id}`); })}>Start a new draft version</Button>
          </div>
        )}
        {current?.status === "published" && d.versions.some((v) => v.status === "published" && v.id !== versionId) && (
          <div className="mt-3 rounded-xl border border-line p-3 text-sm">
            <h3 className="font-semibold">Roll back v{current.number}</h3>
            <select aria-label="Offering" className={`${inputCls} mt-1`} value={rb.offering} onChange={(e) => setRb({ ...rb, offering: e.target.value })}><option value="">Offering…</option>{d.offerings.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}</select>
            <select aria-label="Roll back to" className={`${inputCls} mt-1`} value={rb.to} onChange={(e) => setRb({ ...rb, to: e.target.value })}><option value="">Back to…</option>{d.versions.filter((v) => v.status === "published" && v.id !== versionId).map((v) => <option key={v.id} value={v.id}>v{v.number} {v.label}</option>)}</select>
            <input aria-label="Reason" className={`${inputCls} mt-1`} placeholder="Reason (kept in the audit trail)" value={rb.reason} onChange={(e) => setRb({ ...rb, reason: e.target.value })} />
            <label className="mt-1 block"><input type="checkbox" checked={rb.repin} onChange={(e) => setRb({ ...rb, repin: e.target.checked })} /> Also move learners pinned to v{current.number}</label>
            <Button size="sm" variant="danger" className="mt-2" disabled={!rb.offering || !rb.to || rb.reason.length < 3} onClick={() => run(async () => { const r = await call<{ moved_enrollments: number }>("POST", `/api/v1/versions/${versionId}/rollback`, { to_version_id: rb.to, offering_ids: [rb.offering], repin: rb.repin, reason: rb.reason }); setMsg(`Rolled back. ${r.moved_enrollments} learner(s) moved.`); })}>Roll back</Button>
          </div>
        )}
        {msg && <p role="status" className="mt-2 text-sm text-teal">{msg}</p>}
        {err && <div className="mt-2"><ErrorState error={err} /></div>}
        <h3 className="mt-4 text-sm font-semibold">Audit trail</h3>
        <ol className="text-xs text-muted">{d.history.map((h, i) => <li key={i}>{ist(h.at)} · {h.action.replace("version.", "")} {name(h.version_id)}{h.detail.reason ? ` — ${String(h.detail.reason)}` : ""}</li>)}</ol>
      </>}
    </Card>
  );
}

function Review({ versionId, course }: { versionId: string; course: Course }) {
  const check = useQuery(`rc:${versionId}`, () => call<Check>("GET", `/api/v1/versions/${versionId}/release-check`));
  const queue = useQuery(`rq:${versionId}`, () => call<Q[]>("GET", `/api/v1/versions/${versionId}/review-queue`));
  const [sel, setSel] = useState<Q>();
  const [onlyReq, setOnlyReq] = useState(false);
  const reload = () => { check.reload(); queue.reload(); };
  const c = check.data;
  const rows = (queue.data ?? []).filter((x) => !onlyReq || x.required);
  const open = (queue.data ?? []).filter((x) => x.status !== "rejected");
  const cpMaterial = open.filter((x) => x.target_type === "asset" && x.origin === "course_page" && ["lesson", "mindmap", "slide", "slide_deck"].includes(x.kind));
  const cpQuestions = open.filter((x) => x.target_type === "item" && x.ref.startsWith("CP-"));
  const [bulk, setBulk] = useState<{ busy?: boolean; msg?: string; err?: ApiErr }>({});
  const acceptAll = async (what: "material" | "questions") => {
    setBulk({ busy: true });
    try {
      const r = await call<{ accepted: number; skipped: { ref: string; why: string }[] }>("POST", `/api/v1/versions/${versionId}/review/accept-course-page`, { what });
      setBulk({ msg: `Accepted ${r.accepted}.${r.skipped.length ? ` ${r.skipped.length} left in the queue: ${r.skipped.slice(0, 3).map((x) => `${x.ref} (${x.why})`).join("; ")}` : ""}` });
      reload();
    } catch (e) { setBulk({ err: e as ApiErr }); }
  };
  const count = (k: string) => cpMaterial.filter((x) => x.kind === k).length;
  return (
    <div className="space-y-4">
      {c?.status === "draft" && (cpMaterial.length > 0 || cpQuestions.length > 0) && (
        <Card aria-label="Course page drafts">
          <h2 className="font-bold">Drafts taken from the course page</h2>
          <p className="mt-1 max-w-3xl text-sm text-muted">These were copied from your course page by program, with no AI. After checking a few, you can accept them together; each acceptance is recorded under your name. AI drafts are not included and stay in the queue.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {cpMaterial.length > 0 && <Button variant="primary" disabled={bulk.busy} onClick={() => acceptAll("material")}>
              Accept all course-page material ({count("lesson")} lessons, {count("slide")} slides, {count("mindmap")} mind maps{count("slide_deck") ? `, ${count("slide_deck")} decks` : ""})</Button>}
            {cpQuestions.length > 0 && <Button disabled={bulk.busy} onClick={() => acceptAll("questions")}>Accept all {cpQuestions.length} course-page questions</Button>}
          </div>
          {bulk.msg && <p role="status" className="mt-2 text-sm text-teal-strong">{bulk.msg}</p>}
          {bulk.err && <div className="mt-2"><ErrorState error={bulk.err} /></div>}
        </Card>
      )}
      {check.loading ? <Loading /> : c && (
        <Card>
          <div className="flex flex-wrap items-center gap-3"><h2 className="font-bold">Release check</h2>{c.status !== "draft" ? <Badge tone="teal">Released ({c.status}) · frozen</Badge> : c.ready ? <Badge tone="teal">Ready to publish</Badge> : <Badge tone="warn">{c.blockers.length} blocker(s)</Badge>}<Badge>{c.warnings.length} warning(s)</Badge>{c.is_demo && <Badge tone="demo">Demo release</Badge>}</div>
          {c.blockers.length > 0 && <ul className="mt-2 space-y-1 text-sm text-st-support">{c.blockers.slice(0, 12).map((b, i) => <li key={i}>✗ <b>{b.code}</b> {b.ref} — {b.detail}</li>)}</ul>}
          {c.warnings.length > 0 && <details className="mt-2 text-sm"><summary className="cursor-pointer text-st-developing">Warnings</summary><ul className="mt-1 space-y-1">{c.warnings.map((w, i) => <li key={i}>! <b>{w.code}</b> {w.ref} — {w.detail}</li>)}</ul></details>}
        </Card>
      )}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,320px)_minmax(0,1fr)_minmax(0,320px)]">
        <Card aria-label="Review queue">
          <div className="flex items-center justify-between"><h2 className="font-bold">Queue ({rows.length})</h2><label className="text-xs"><input type="checkbox" checked={onlyReq} onChange={(e) => setOnlyReq(e.target.checked)} /> required only</label></div>
          {queue.loading && <Loading />}
          {queue.data && !rows.length && <Empty title="Nothing to review" />}
          <ul className="mt-2 max-h-[60vh] space-y-1 overflow-auto">{rows.map((x) => (
            <li key={x.id}><button onClick={() => setSel(x)} aria-current={sel?.id === x.id} className={`w-full rounded-lg px-2 py-1 text-left text-sm hover:bg-canvas ${sel?.id === x.id ? "bg-teal/10" : ""}`}>
              <span className="block truncate font-mono text-xs">{x.ref}</span>
              <span className="text-xs text-muted">{x.kind} · {x.language} · <span className={x.status === "rejected" ? "text-st-support" : "text-st-developing"}>{x.status}</span>{x.required ? " · required" : ""}{x.checks_failed ? ` · ${x.checks_failed} failing` : ""}</span></button></li>))}</ul>
        </Card>
        <Card>{sel ? <DetailPanel key={sel.id} id={sel.id} type={sel.target_type} frozen={c?.status !== "draft"} onDecided={reload} /> : <Empty title="Select something to review">Accept, reject or request changes. Decisions are recorded against the exact revision you saw.</Empty>}</Card>
        <Releases course={course} versionId={versionId} check={c} onChange={reload} />
      </div>
    </div>
  );
}

export default function ReviewPage() {
  return <AdminShell><PageHeader eyebrow="Release review" title="Review and release" /><Suspense><VersionPicker>{(v, c) => <Review key={v} versionId={v} course={c} />}</VersionPicker></Suspense></AdminShell>;
}

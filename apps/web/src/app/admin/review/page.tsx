"use client";
import { useRouter } from "next/navigation";
import { Suspense, useState, type ComponentType } from "react";
import { Check, ChevronDown, CircleHelp, Film, History, Image as ImageIcon, Layers, Network, NotebookText, Presentation, Rocket, ShieldAlert, ShieldCheck, Sparkles, TriangleAlert, Undo2, X } from "lucide-react";
import { MindMap } from "@/components/alternatives";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Collapse, Dialog, Empty, ErrorState, Loading, PageHeader, inputCls } from "@/components/ui";
import { type Board } from "@/components/topic-board";
import { ReviewTree, TopicReview } from "@/components/topic-review";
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
      <section><h3 className="text-sm font-semibold text-teal">Source</h3>
        {d.sources.length ? <ul className="mt-1 space-y-1 text-sm">{d.sources.map((s, i) => <li key={i} className="rounded-lg bg-canvas p-2"><span className="text-xs text-muted">{typeof s.ref === "string" ? s.ref : JSON.stringify(s.ref)}</span>{s.text && <p className="mt-1 whitespace-pre-wrap">{s.text}</p>}</li>)}</ul> : <p className="text-sm text-st-developing">No cited source.</p>}</section>
      {d.checks?.results && <section><h3 className="text-sm font-semibold text-teal">Automated checks ({d.checks.passed} passed, {d.checks.failed} failed)</h3>
        <ul className="mt-1 text-sm">{d.checks.results.map((r, i) => <li key={i} className={r.ok ? "" : "text-st-revision"}>{r.ok ? "✓" : "✗"} {r.claim}</li>)}</ul></section>}
      {d.diff.length > 0 && <section><h3 className="text-sm font-semibold text-teal">Changes since previous revision</h3>
        <pre className="mt-1 max-h-60 overflow-auto rounded-lg bg-white p-2 text-xs">{d.diff.map((l, i) => <div key={i} className={l.startsWith("+") ? "bg-green-50 text-green-800" : l.startsWith("-") ? "bg-red-50 text-red-800" : "text-muted"}>{l}</div>)}</pre></section>}
      <section><h3 className="text-sm font-semibold text-teal">Draft</h3>
        {d.kind === "lesson" ? <div className="mt-2 rounded-xl border border-line bg-white p-4"><LessonView lesson={d.content as Lesson} /></div>
          : d.kind === "mindmap" && Array.isArray(d.content.branches) ? <div className="mt-2"><MindMap content={{ center: String(d.content.central ?? ""), branches: (d.content.branches as { label: string; points: string[] }[]).map((b) => ({ label: b.label, children: b.points })), title: "" }} /></div>
          : <pre className="mt-1 max-h-72 overflow-auto rounded-lg bg-canvas p-2 text-xs">{JSON.stringify(d.content, null, 2)}</pre>}</section>
      <section><h3 className="text-sm font-semibold text-teal">Reviewer comments</h3>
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

type Ic = ComponentType<{ className?: string; "aria-hidden"?: boolean | "true"; strokeWidth?: number }>;
const KIND_ICON: Record<string, Ic> = { lesson: NotebookText, slide: Presentation, slide_deck: Presentation, mindmap: Network, image: ImageIcon, video: Film, question: CircleHelp };
/** What a release-check code means in plain words. Unknown codes are shown as they are. */
const CODE_WORDS: Record<string, string> = { item_invalid: "A question has a problem", optional_pending: "Drafts nobody has accepted yet (learners will not see them)",
  po_unconfirmed: "Programme outcomes are not confirmed" };

/** The release check, grouped: 78 identical lines become one row with a count and the list behind a click. */
function Group({ rows, bad }: { rows: Entry[]; bad: boolean }) {
  const [open, setOpen] = useState(false);
  const r0 = rows[0], title = CODE_WORDS[r0.code] ?? r0.code;
  return (
    <li className={`rounded-2xl ${bad ? "bg-red-50" : "bg-canvas"}`}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3 text-left">
        <span className={`grid h-8 min-w-8 place-items-center rounded-full px-2 text-sm font-bold tabular-nums text-white ${bad ? "bg-st-support" : "bg-st-developing"}`}>{rows.length}</span>
        <span className="min-w-0 flex-1"><b className="block">{title}</b>{rows.every((x) => x.detail === r0.detail) && <span className="block truncate text-sm text-muted">{r0.detail}</span>}</span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-muted transition-transform duration-300 ${open ? "" : "-rotate-90"}`} aria-hidden="true" />
      </button>
      <Collapse open={open}>
        <ul className="max-h-64 space-y-1 overflow-y-auto px-4 pb-3 text-sm">
          {rows.slice(0, 80).map((x, i) => <li key={i} className="flex gap-2"><span className="shrink-0 font-mono text-xs">{x.ref}</span><span className="min-w-0 truncate text-muted">{x.detail}</span></li>)}
          {rows.length > 80 && <li className="text-muted">and {rows.length - 80} more</li>}
        </ul>
      </Collapse>
    </li>
  );
}
const byCode = (xs: Entry[]) => Object.values(xs.reduce<Record<string, Entry[]>>((m, x) => { (m[`${x.code}|${x.detail.length > 40 ? "" : x.detail}`] ??= []).push(x); return m; }, {}));

function Verdict({ c }: { c: Check }) {
  const frozen = c.status !== "draft", good = frozen || c.ready;
  const I = good ? ShieldCheck : ShieldAlert;
  return (
    <Card aria-label="Release check" className="!p-0 overflow-hidden">
      <div className={`flex flex-wrap items-center gap-4 px-6 py-5 ${good ? "bg-teal-soft" : "bg-[#fdf0dc]"}`}>
        <span aria-hidden="true" className={`grid h-14 w-14 shrink-0 place-items-center rounded-2xl text-white shadow-md ${good ? "bg-teal" : "bg-st-developing"}`}><I className="h-7 w-7" /></span>
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-semibold tracking-tight">Release check · {frozen ? `Released (${c.status}), frozen` : c.ready ? "Ready to publish" : "Not ready to publish"}</h2>
          <p className="mt-0.5 text-sm text-muted">
            {frozen ? "This version is frozen. Start a new draft to change anything."
              : c.ready ? "Nothing blocks publishing. The optional items below only affect what learners see."
                : <><b className="text-ink">{c.blockers.length} problem{c.blockers.length === 1 ? "" : "s"}</b> must be fixed first.</>}
            {" "}{c.warnings.length} optional item{c.warnings.length === 1 ? "" : "s"}.</p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={good ? "teal" : "warn"}>{c.blockers.length} blocker(s)</Badge><Badge>{c.warnings.length} warning(s)</Badge>{c.is_demo && <Badge tone="demo">Demo release</Badge>}
        </div>
      </div>
      {(c.blockers.length > 0 || c.warnings.length > 0) && (
        <div className="grid gap-5 p-5 md:grid-cols-2">
          {c.blockers.length > 0 && <div><h3 className="mb-2 flex items-center gap-2 font-semibold text-st-support"><X className="h-4 w-4" strokeWidth={3} aria-hidden="true" />Must fix</h3><ul className="space-y-2">{byCode(c.blockers).map((g, i) => <Group key={i} rows={g} bad />)}</ul></div>}
          {c.warnings.length > 0 && <div><h3 className="mb-2 flex items-center gap-2 font-semibold text-st-developing"><TriangleAlert className="h-4 w-4" aria-hidden="true" />Good to know</h3><ul className="space-y-2">{byCode(c.warnings).map((g, i) => <Group key={i} rows={g} bad={false} />)}</ul></div>}
        </div>
      )}
    </Card>
  );
}

function Releases({ course, versionId, check, onChange }: { course: Course; versionId: string; check?: Check; onChange: () => void }) {
  const router = useRouter();
  const q = useQuery(`rel:${course.id}:${versionId}`, () => call<Rel>("GET", `/api/v1/courses/${course.id}/releases`));
  const [offs, setOffs] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [rb, setRb] = useState({ offering: "", to: "", reason: "", repin: false });
  const [more, setMore] = useState<"" | "back" | "audit">("");
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  const run = async (fn: () => Promise<void>) => { setErr(undefined); setMsg(""); try { await fn(); q.reload(); onChange(); } catch (x) { setErr(x as ApiErr); } };
  const d = q.data;
  const current = d?.versions.find((v) => v.id === versionId);
  const name = (id: string | null) => { const v = d?.versions.find((x) => x.id === id); return v ? `v${v.number}` : "none"; };
  const canBack = current?.status === "published" && d?.versions.some((v) => v.status === "published" && v.id !== versionId);
  return (
    <Card aria-label="Releases">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Rocket className="h-5 w-5 text-teal" aria-hidden="true" />Releases</h2>
      {d && <>
        <ol className="mt-3 max-h-56 space-y-1.5 overflow-y-auto pr-1 text-sm">{[...d.versions].reverse().map((v) => (
          <li key={v.id} className={`flex items-center gap-2 rounded-xl px-3 py-1.5 ${v.id === versionId ? "bg-brand-soft font-semibold" : ""}`}>
            <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-full ${v.status === "published" ? "bg-teal" : v.status === "draft" ? "bg-lavender-strong" : "bg-line"}`} />
            <span className="min-w-0 flex-1 truncate">v{v.number} · {v.label}</span>
            <Badge tone={v.status === "published" ? "teal" : v.status === "draft" ? "lavender" : "neutral"}>{v.status}</Badge></li>))}</ol>
        <p className="mt-3 rounded-xl bg-canvas px-3 py-2 text-sm"><b>Serving now:</b> {d.offerings.map((o) => `${o.title} → ${name(o.current_version_id)}`).join(" · ")}</p>
        {current?.status === "draft" ? (
          <div className="mt-4 rounded-2xl border border-line p-4">
            <h3 className="font-semibold">Publish v{current.number}</h3>
            <p className="mt-1 text-xs text-muted">Publishing freezes this version. Learners already enrolled stay on their pinned release; chosen offerings serve this one to new enrollments.</p>
            <input aria-label="Release label" className={`${inputCls} mt-3`} placeholder="Label (optional)" value={label} onChange={(e) => setLabel(e.target.value)} />
            <fieldset className="mt-3"><legend className="text-sm font-semibold">Serve to</legend>
              <div className="mt-1.5 space-y-1.5">{d.offerings.map((o) => (
                <label key={o.id} className="flex cursor-pointer items-center gap-2 rounded-xl border border-line px-3 py-2 text-sm transition-colors has-[:checked]:border-teal has-[:checked]:bg-teal-soft">
                  <input type="checkbox" className="accent-teal" checked={offs.includes(o.id)} onChange={(e) => setOffs(e.target.checked ? [...offs, o.id] : offs.filter((x) => x !== o.id))} />{o.title}</label>))}</div></fieldset>
            <Button className="mt-3 w-full" variant="primary" disabled={!check?.ready} onClick={() => run(async () => { const r = await call<{ pinned: number }>("POST", `/api/v1/versions/${versionId}/publish`, { label, offering_ids: offs }); setMsg(`Published. ${r.pinned} enrollment(s) pinned.`); })}>{check?.ready ? "Publish release" : "Blocked — see the check above"}</Button>
          </div>
        ) : (
          <Button size="sm" className="mt-4" onClick={() => run(async () => { const nv = await call<{ id: string }>("POST", `/api/v1/courses/${course.id}/versions`); router.replace(`?version=${nv.id}`); })}>Start a new draft version</Button>
        )}
        {msg && <p role="status" className="mt-3 text-sm font-semibold text-teal-strong">{msg}</p>}
        {err && <div className="mt-3"><ErrorState error={err} /></div>}

        <div className="mt-4 flex gap-2 border-t border-line pt-3 text-sm font-semibold">
          {canBack && <button type="button" aria-expanded={more === "back"} onClick={() => setMore(more === "back" ? "" : "back")} className="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-muted hover:bg-canvas hover:text-ink"><Undo2 className="h-4 w-4" aria-hidden="true" />Roll back</button>}
          <button type="button" aria-expanded={more === "audit"} onClick={() => setMore(more === "audit" ? "" : "audit")} className="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-muted hover:bg-canvas hover:text-ink"><History className="h-4 w-4" aria-hidden="true" />Audit trail ({d.history.length})</button>
        </div>
        <Collapse open={more === "back" && !!canBack}>
          {current && <div className="mt-3 space-y-1.5 rounded-2xl border border-line p-3 text-sm">
            <h3 className="font-semibold">Roll back v{current.number}</h3>
            <select aria-label="Offering" className={inputCls} value={rb.offering} onChange={(e) => setRb({ ...rb, offering: e.target.value })}><option value="">Offering…</option>{d.offerings.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}</select>
            <select aria-label="Roll back to" className={inputCls} value={rb.to} onChange={(e) => setRb({ ...rb, to: e.target.value })}><option value="">Back to…</option>{d.versions.filter((v) => v.status === "published" && v.id !== versionId).map((v) => <option key={v.id} value={v.id}>v{v.number} {v.label}</option>)}</select>
            <input aria-label="Reason" className={inputCls} placeholder="Reason (kept in the audit trail)" value={rb.reason} onChange={(e) => setRb({ ...rb, reason: e.target.value })} />
            <label className="block"><input type="checkbox" className="accent-teal" checked={rb.repin} onChange={(e) => setRb({ ...rb, repin: e.target.checked })} /> Also move learners pinned to v{current.number}</label>
            <Button size="sm" variant="danger" disabled={!rb.offering || !rb.to || rb.reason.length < 3} onClick={() => run(async () => { const r = await call<{ moved_enrollments: number }>("POST", `/api/v1/versions/${versionId}/rollback`, { to_version_id: rb.to, offering_ids: [rb.offering], repin: rb.repin, reason: rb.reason }); setMsg(`Rolled back. ${r.moved_enrollments} learner(s) moved.`); })}>Roll back</Button>
          </div>}
        </Collapse>
        <Collapse open={more === "audit"}>
          <ol className="mt-3 max-h-60 space-y-1 overflow-y-auto text-xs text-muted">{d.history.map((h, i) => <li key={i}>{ist(h.at)} · {h.action.replace("version.", "")} {name(h.version_id)}{h.detail.reason ? ` — ${String(h.detail.reason)}` : ""}</li>)}</ol>
        </Collapse>
      </>}
    </Card>
  );
}

function Review({ versionId, course }: { versionId: string; course: Course }) {
  const check = useQuery(`rc:${versionId}`, () => call<Check>("GET", `/api/v1/versions/${versionId}/release-check`));
  const queue = useQuery(`rq:${versionId}`, () => call<Q[]>("GET", `/api/v1/versions/${versionId}/review-queue`));
  const [sel, setSel] = useState<Q>();
  const [onlyReq, setOnlyReq] = useState(false);
  const [kind, setKind] = useState("all");
  const [mode, setMode] = useState<"topic" | "list">("topic");
  const [topic, setTopic] = useState<string>();
  const [bulkOpen, setBulkOpen] = useState(false);
  const board = useQuery(`rb:${versionId}`, () => call<Board>("GET", `/api/v1/versions/${versionId}/topic-board`));
  const reload = () => { check.reload(); queue.reload(); };
  const c = check.data;
  const all = queue.data ?? [];
  const kinds = [...new Set(all.map((x) => x.kind))].map((k) => [k, all.filter((x) => x.kind === k).length] as const).sort((a, b) => b[1] - a[1]);
  const rows = all.filter((x) => (!onlyReq || x.required) && (kind === "all" || x.kind === kind));
  const open = all.filter((x) => x.status !== "rejected");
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
    <div className="space-y-6">
      {check.loading ? <Loading /> : c && <Verdict c={c} />}
      {c?.status === "draft" && (cpMaterial.length > 0 || cpQuestions.length > 0) && (
        <Card aria-label="Course page drafts">
          <h2 className="flex items-center gap-2 text-lg font-semibold"><Sparkles className="h-5 w-5 text-lavender-strong" aria-hidden="true" />Drafts taken from the course page</h2>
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
      <div className={`grid gap-4 xl:items-start ${mode === "topic" ? "xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]" : "xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)_minmax(0,22rem)]"}`}>
        <Card aria-label="Review queue">
          <div className="mb-3 inline-flex gap-1 rounded-full bg-canvas p-1 text-sm" role="group" aria-label="View">
            {([["topic", "By topic"], ["list", "List"]] as const).map(([k, label]) => (
              <button key={k} type="button" aria-pressed={mode === k} onClick={() => setMode(k)} className={`rounded-full px-4 py-1.5 font-semibold transition-all ${mode === k ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink"}`}>{label}</button>))}
          </div>
          {mode === "topic" && (board.data
            ? <>
                <ReviewTree topics={board.data.topics} queue={all} picked={topic} onPick={setTopic} />
                {c?.status === "draft" && <Button size="sm" className="mt-3 w-full" onClick={() => setBulkOpen(true)}>Approve finished videos…</Button>}
              </> : <Loading />)}
          {mode === "list" && <>
          <div className="flex items-center justify-between gap-2"><h2 className="text-lg font-semibold">Queue ({rows.length})</h2>
            <label className="flex cursor-pointer items-center gap-1.5 text-xs"><input type="checkbox" className="accent-teal" checked={onlyReq} onChange={(e) => setOnlyReq(e.target.checked)} /> required only</label></div>
          {kinds.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-1.5" role="group" aria-label="Show">
              {[["all", all.length] as const, ...kinds].map(([k, n]) => (
                <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}
                  className={`rounded-full px-3 py-1 text-xs font-semibold transition-all ${kind === k ? "bg-brand-strong text-white shadow-sm" : "bg-canvas text-muted hover:text-ink"}`}>{k === "all" ? "All" : k} · {n}</button>))}
            </div>)}
          {queue.loading && <Loading />}
          {queue.data && !rows.length && <Empty title="Nothing to review" />}
          <ul className="mt-3 max-h-[60vh] space-y-1 overflow-auto">{rows.map((x) => {
            const I = KIND_ICON[x.kind] ?? Layers, on = sel?.id === x.id;
            return (
              <li key={x.id}><button onClick={() => setSel(x)} aria-current={on} className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm transition-all ${on ? "bg-teal-soft shadow-sm" : "hover:bg-canvas hover:pl-4"}`}>
                <span aria-hidden="true" className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${on ? "bg-teal text-white" : "bg-canvas text-muted group-hover:bg-white"}`}><I className="h-4 w-4" /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-mono text-xs">{x.ref}</span>
                  <span className="text-xs text-muted">{x.kind} · {x.language} · <span className={x.status === "rejected" ? "text-st-support" : "text-st-developing"}>{x.status}</span>{x.required ? " · required" : ""}{x.checks_failed ? ` · ${x.checks_failed} failing` : ""}</span></span>
              </button></li>);
          })}</ul></>}
        </Card>
        <Card>{mode === "topic"
          ? (topic ? <TopicReview key={topic} versionId={versionId} nodeId={topic} frozen={c?.status !== "draft"} queue={all} onDecided={reload} /> : <Empty title="Pick a topic">Open a module on the left, then a topic. Its notes, picture, diagram and video appear here, each with its own Accept.</Empty>)
          : sel ? <DetailPanel key={sel.id} id={sel.id} type={sel.target_type} frozen={c?.status !== "draft"} onDecided={reload} /> : <Empty title="Select something to review">Accept, reject or request changes. Decisions are recorded against the exact revision you saw.</Empty>}</Card>
        {mode === "list" && <Releases course={course} versionId={versionId} check={c} onChange={reload} />}
      </div>
      {mode === "topic" && <div className="max-w-xl"><Releases course={course} versionId={versionId} check={c} onChange={reload} /></div>}
      {bulkOpen && <BulkVideos wanted={(course.settings?.voice_pick as string) === "female" ? "female" : "course"} videos={all.filter((x) => x.kind === "video" && x.status === "draft")} onClose={() => { setBulkOpen(false); reload(); }} />}
    </div>
  );
}

/** Accept, in one go, the draft videos that are already in the course's chosen voice. The reviewer clicks; nothing is accepted without that. */
function BulkVideos({ wanted, videos, onClose }: { wanted: string; videos: Q[]; onClose: () => void }) {
  const [state, setState] = useState<{ phase: "ask" | "run" | "done"; n: number; of: number; skipped: number; failed: number }>({ phase: "ask", n: 0, of: videos.length, skipped: 0, failed: 0 });
  const [ok, setOk] = useState(false);
  const go = async () => {
    let n = 0, skipped = 0, failed = 0;
    setState({ phase: "run", n, of: videos.length, skipped, failed });
    for (const v of videos) {
      try {
        const d = await call<Detail>("GET", `/api/v1/review/asset/${v.id}`);
        if (d.content.voice !== wanted || d.status === "approved") skipped++;
        else { await call("POST", `/api/v1/review/asset/${v.id}`, { decision: "accept", comment: "Accepted with the batch of finished videos", revision: d.revision }); n++; }
      } catch { failed++; }
      setState({ phase: "run", n, of: videos.length, skipped, failed });
    }
    setState({ phase: "done", n, of: videos.length, skipped, failed });
  };
  const s = state;
  return (
    <Dialog open onClose={onClose} title="Approve finished videos" sub={<p className="text-sm text-muted">{videos.length} draft videos in the queue</p>}>
      {s.phase === "ask" && <>
        <p className="text-sm">Only videos already narrated in the {wanted === "female" ? "woman's" : "recorded course"} voice are accepted. Videos still waiting to be re-made are skipped, so run this again once the voice job has finished.</p>
        <p className="mt-2 text-sm text-muted">Each acceptance is recorded under your name. Accepted videos reach learners only when the version is published. Videos the voice job has not reached yet stay as drafts.</p>
        <label className="mt-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 accent-teal" checked={ok} onChange={(e) => setOk(e.target.checked)} />I have watched enough of them and accept them as the reviewer.</label>
        <div className="mt-4 flex gap-2"><Button variant="primary" disabled={!ok} onClick={go}>Accept finished videos</Button><Button variant="ghost" onClick={onClose}>Cancel</Button></div>
      </>}
      {s.phase !== "ask" && <div aria-live="polite">
        <div className="h-2 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-teal transition-all duration-300" style={{ width: `${(100 * (s.n + s.skipped + s.failed)) / Math.max(1, s.of)}%` }} /></div>
        <p className="mt-3 text-sm"><b>{s.n}</b> accepted · {s.skipped} skipped (not in this voice yet) · {s.failed} failed</p>
        {s.phase === "done" && <Button className="mt-3" variant="primary" onClick={onClose}>Done</Button>}
      </div>}
    </Dialog>
  );
}

export default function ReviewPage() {
  return <AdminShell><PageHeader eyebrow="Release review" title="Review and release" /><Suspense><VersionPicker>{(v, c) => <Review key={v} versionId={v} course={c} />}</VersionPicker></Suspense></AdminShell>;
}

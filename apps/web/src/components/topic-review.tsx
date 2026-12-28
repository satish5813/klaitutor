"use client";
import { useState, type ComponentType } from "react";
import { Check, ChevronDown, Film, Image as ImageIcon, Network, NotebookText, Presentation, CircleHelp, Waypoints } from "lucide-react";
import { MindMap } from "@/components/alternatives";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { Badge, Button, Collapse, ErrorState, Loading } from "@/components/ui";
import { type Video, VideoCard } from "@/components/videos";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { Topic } from "@/components/topic-board";

export type QItem = { target_type: string; id: string; ref: string; kind: string; node: string; status: string; revision: number };
type Pic = { id: string; status: string; state: string; url: string | null; idea: string; alt: string; role?: string; model?: string };
type Part = { id: string; status: string; origin: string; content: Record<string, unknown> } | null;
type TopicData = { id: string; name: string; btl: number | null; co: string | null; notes: Part; mindmap: Part; videos: Video[]; slides: unknown[]; quiz: unknown[]; version_status: string };
type Ic = ComponentType<{ className?: string; "aria-hidden"?: boolean | "true"; strokeWidth?: number }>;
const KINDS: [string, string, Ic][] = [["lesson", "Notes", NotebookText], ["image", "Picture", ImageIcon], ["diagram", "Diagram", Waypoints], ["video", "Video", Film], ["mindmap", "Mind map", Network]];

/** Accept, or send back with a reason. The decision is recorded against the exact revision shown. */
function Decide({ item, onDone }: { item?: QItem; onDone: () => void }) {
  const [no, setNo] = useState(false), [why, setWhy] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<ApiErr>();
  if (!item) return null;
  if (item.status === "approved") return <Badge tone="teal">Approved</Badge>;
  const go = async (decision: string) => {
    setBusy(true); setErr(undefined);
    try { await call("POST", `/api/v1/review/${item.target_type}/${item.id}`, { decision, comment: why, revision: item.revision }); onDone(); }
    catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  };
  return (
    <div className="mt-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={item.status === "rejected" ? "warn" : "lavender"}>{item.status === "rejected" ? "Rejected" : "Draft"}</Badge>
        <Button size="sm" variant="primary" disabled={busy} onClick={() => go("accept")}><Check className="mr-1 inline h-3.5 w-3.5" strokeWidth={3} aria-hidden />Accept</Button>
        <Button size="sm" disabled={busy} onClick={() => setNo(!no)}>Send back</Button>
      </div>
      <Collapse open={no}>
        <div className="mt-2 flex flex-wrap gap-2">
          <input aria-label="Reason" className="min-w-0 flex-1 rounded-xl border border-line bg-white px-3 py-1.5 text-sm" placeholder="What should change?" value={why} onChange={(e) => setWhy(e.target.value)} />
          <Button size="sm" variant="danger" disabled={busy || why.trim().length < 3} onClick={() => go("reject")}>Reject</Button>
        </div>
      </Collapse>
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
    </div>
  );
}

function Section({ title, icon: I, count, children, defaultOpen = true }: { title: string; icon: Ic; count?: string; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="rounded-2xl border border-line">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3 text-left">
        <span aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-xl bg-brand-soft text-brand"><I className="h-5 w-5" /></span>
        <span className="flex-1 font-semibold">{title}</span>
        {count && <span className="text-sm text-muted">{count}</span>}
        <ChevronDown className={`h-4 w-4 text-muted transition-transform duration-300 ${open ? "" : "-rotate-90"}`} aria-hidden="true" />
      </button>
      <Collapse open={open}><div className="border-t border-line p-4">{children}</div></Collapse>
    </section>
  );
}

function Pics({ list, nodeId, frozen, item, done }: { list: Pic[]; nodeId: string; frozen: boolean; item: (id?: string) => QItem | undefined; done: () => void }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2">{list.map((x) => (
      <li key={x.id} className="rounded-2xl border border-line p-3">
        {x.state === "ready" && x.url ? <img src={x.url} alt={x.alt} className={`w-full rounded-xl bg-canvas ${x.role === "concept_map" ? "max-h-80 object-contain" : "aspect-square object-cover"}`} />  // eslint-disable-line @next/next/no-img-element
          : <div className="grid aspect-square place-items-center rounded-xl bg-canvas text-sm text-muted">Not drawn yet</div>}
        <p className="mt-2 text-sm">{x.idea}</p>
        <p className="text-xs text-muted">{x.role === "concept_map" ? "Made by a program from the notes, no AI model" : `AI-made${x.model ? ` · ${x.model}` : ""}`}</p>
        {frozen ? <Badge tone="teal">{x.status}</Badge> : <Decide item={item(x.id) ?? (x.status === "approved" ? { target_type: "asset", id: x.id, ref: "", kind: "image", node: nodeId, status: "approved", revision: 0 } : undefined)} onDone={done} />}
      </li>))}</ul>
  );
}

/** One topic, everything made for it in one place: notes, picture, diagram, video, mind map, each with its own accept. */
export function TopicReview({ versionId, nodeId, frozen, queue, onDecided }: { versionId: string; nodeId: string; frozen: boolean; queue: QItem[]; onDecided: () => void }) {
  const d = useQuery(`tr:${versionId}:${nodeId}`, () => call<TopicData>("GET", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}`));
  const p = useQuery(`trp:${versionId}:${nodeId}`, () => call<{ items: Pic[] }>("GET", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}/illustrations`));
  const item = (id?: string) => queue.find((x) => x.id === id);
  const done = () => { d.reload(); p.reload(); onDecided(); };
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorState error={d.error} onRetry={d.reload} />;
  const t = d.data!, pics = (p.data?.items ?? []).filter((x) => x.role !== "concept_map"), maps = (p.data?.items ?? []).filter((x) => x.role === "concept_map");
  const mm = t.mindmap?.content, note = t.notes?.content && t.notes.origin !== "template" ? (t.notes.content as Lesson) : null;
  return (
    <div className="space-y-3">
      <div><h2 className="text-xl font-semibold tracking-tight">{t.name}</h2>
        <p className="text-sm text-muted">{t.id}{t.btl ? ` · Level ${t.btl}` : ""}{t.co ? ` · ${t.co}` : ""} · {t.slides.length} slides · {t.quiz.length} questions</p></div>
      <Section title="Notes" icon={NotebookText} count={t.notes?.status} defaultOpen={t.notes?.status !== "approved"}>
        {note ? <LessonView lesson={note} /> : <p className="text-sm text-muted">No notes yet.</p>}
        {t.notes && !frozen && <Decide item={item(t.notes.id)} onDone={done} />}
      </Section>
      <Section title="Picture" icon={ImageIcon} count={`${pics.length}`}>{pics.length ? <Pics list={pics} nodeId={nodeId} frozen={frozen} item={item} done={done} /> : <p className="text-sm text-muted">No picture yet.</p>}</Section>
      <Section title="Diagram" icon={Waypoints} count={`${maps.length}`}>{maps.length ? <Pics list={maps} nodeId={nodeId} frozen={frozen} item={item} done={done} /> : <p className="text-sm text-muted">No diagram yet.</p>}</Section>
      <Section title="Video" icon={Film} count={`${t.videos.length}`}>
        {t.videos.length ? <ul className="space-y-4">{t.videos.map((v) => (
          <li key={v.id}><VideoCard v={v} staff />{!frozen && <Decide item={item(v.id) ?? (v.status === "approved" ? { target_type: "asset", id: v.id, ref: "", kind: "video", node: nodeId, status: "approved", revision: 0 } : undefined)} onDone={done} />}</li>))}</ul>
          : <p className="text-sm text-muted">No video yet.</p>}
      </Section>
      <Section title="Mind map" icon={Network} defaultOpen={false} count={t.mindmap?.status}>
        {mm && Array.isArray(mm.branches) && mm.branches.length
          ? <MindMap content={{ center: String(mm.central ?? ""), branches: (mm.branches as { label: string; points: string[] }[]).map((b) => ({ label: b.label, children: b.points })), title: "" }} />
          : <p className="text-sm text-muted">No mind map yet.</p>}
        {t.mindmap && !frozen && <Decide item={item(t.mindmap.id)} onDone={done} />}
      </Section>
      <p className="flex items-center gap-2 text-xs text-muted"><Presentation className="h-3.5 w-3.5" aria-hidden="true" /><CircleHelp className="h-3.5 w-3.5" aria-hidden="true" />Slides and questions are reviewed from the list view.</p>
    </div>
  );
}

/** The left tree: modules, then topics, each with what is still waiting for a decision. */
export function ReviewTree({ topics, queue, picked, onPick }: { topics: Topic[]; queue: QItem[]; picked?: string; onPick: (id: string) => void }) {
  const groups = [...new Set(topics.map((t) => t.group))];
  const [opened, setOpened] = useState<Record<string, boolean>>({});
  const first = groups.find((g) => topics.some((t) => t.group === g && queue.some((x) => x.node === t.id && x.status !== "approved" && x.status !== "rejected"))) ?? groups[0];
  const pending = (id: string, kind: string) => queue.filter((x) => x.node === id && x.kind === kind && x.status !== "approved" && x.status !== "rejected").length;
  return (
    <ul className="max-h-[70vh] space-y-1 overflow-y-auto pr-1">
      {groups.map((g) => {
        const rows = topics.filter((t) => t.group === g), n = rows.reduce((a, t) => a + KINDS.filter(([k]) => k !== "diagram").reduce((b, [k]) => b + pending(t.id, k), 0), 0);
        const open = opened[g] ?? (g === first || rows.some((t) => t.id === picked));
        return (
          <li key={g}>
            <button type="button" aria-expanded={open} onClick={() => setOpened({ ...opened, [g]: !open })} className="flex w-full items-center gap-2 rounded-xl px-2 py-2 text-left text-sm font-semibold hover:bg-canvas">
              <ChevronDown className={`h-4 w-4 shrink-0 text-muted transition-transform duration-300 ${open ? "" : "-rotate-90"}`} aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate">{g}</span>
              {n > 0 ? <span className="rounded-full bg-st-developing/15 px-2 py-0.5 text-xs text-st-developing">{n} waiting</span> : <Check className="h-4 w-4 text-teal" strokeWidth={3} aria-label="all decided" />}
            </button>
            <Collapse open={open}>
              <ul className="ml-4 border-l border-line pl-2">
                {rows.map((t) => (
                  <li key={t.id}>
                    <button type="button" aria-current={picked === t.id} onClick={() => onPick(t.id)}
                      className={`block w-full rounded-xl px-3 py-2 text-left text-sm transition-all ${picked === t.id ? "bg-teal-soft font-semibold shadow-sm" : "hover:bg-canvas hover:pl-4"}`}>
                      <span className="block truncate">{t.name}</span>
                      <span className="mt-1 flex gap-2 text-xs text-muted">
                        {KINDS.filter(([k]) => k !== "diagram").map(([k, label, I]) => {
                          const all = queue.filter((x) => x.node === t.id && x.kind === k).length, w = pending(t.id, k);
                          if (!all) return null;
                          return <span key={k} title={`${label}: ${w} waiting`} className={`flex items-center gap-1 ${w ? "text-st-developing" : "text-teal-strong"}`}><I className="h-3 w-3" aria-hidden="true" />{w || <Check className="h-3 w-3" strokeWidth={3} />}</span>;
                        })}
                      </span>
                    </button>
                  </li>))}
              </ul>
            </Collapse>
          </li>);
      })}
    </ul>
  );
}

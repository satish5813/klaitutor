"use client";
import { useEffect, useMemo, useState } from "react";
import { MindMap } from "./alternatives";
import { type AutoRun } from "./course-steps";
import { GapReport, type GapReportT } from "./gap-report";
import { type Lesson, LessonView } from "./lesson-view";
import { SlideCanvas } from "./slide-canvas";
import { Badge, Button, Dialog, ErrorState, Loading } from "./ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { buildPptx, type Deck, type El } from "@/lib/slides";
import { M } from "@/components/math";
import { AddVideo, type Video, VideoList } from "./videos";

type PartKey = "notes" | "slides" | "mindmap" | "quiz";
type PartState = "ready" | "check" | "approved" | "outline" | "writing" | "missing";
export type Topic = { id: string; name: string; kind: string; group: string; btl: number | null; co: string | null; questions: number; parts: Record<PartKey, PartState>; done: number };
export type Board = { topics: Topic[]; total: number; done: number; percent: number; count: Record<PartKey, number>; writing: string[]; autopilot?: AutoRun | null };
type Part = { id: string; status: string; origin: string; content: Record<string, unknown> } | null;
type Detail = { id: string; name: string; btl: number | null; co: string | null; notes: Part; mindmap: Part; deck: Part; slide_id: string | null; version_status: string; videos: Video[];
  slides: { id: string; n: number; title: string; elements: El[]; notes: string; status: string }[];
  quiz: { id: string; type: string; stem: { text: string; options?: string[] }; key: unknown; solution?: string; status: string; difficulty: number;
    stage?: "easy" | "medium" | "hard"; btl?: number; why_wrong?: Record<string, string>; needs?: { node: string; name: string }[] }[] };

const PART_LABEL: Record<PartKey, string> = { notes: "Notes", slides: "Slides", mindmap: "Mind map", quiz: "Quiz" };
/** One colour per state, used for the card strip, the legend and the counters alike. */
const STATE: Record<PartState, { label: string; seg: string; text: string }> = {
  approved: { label: "approved", seg: "bg-teal", text: "text-teal-strong" },
  ready: { label: "ready", seg: "bg-teal", text: "text-teal-strong" },
  check: { label: "needs a check", seg: "bg-st-developing", text: "text-st-developing" },
  writing: { label: "being written", seg: "bg-lavender-strong animate-pulse", text: "text-lavender-strong" },
  outline: { label: "outline only", seg: "bg-[repeating-linear-gradient(135deg,var(--color-line)_0_4px,transparent_4px_8px)] ring-1 ring-inset ring-line", text: "text-muted" },
  missing: { label: "not yet", seg: "bg-line", text: "text-muted" },
};
export const isDone = (s: PartState) => s === "ready" || s === "check" || s === "approved";
const PARTS = Object.keys(PART_LABEL) as PartKey[];

function Bar({ value, live, className = "h-2" }: { value: number; live?: boolean; className?: string }) {
  return (
    <div className={`overflow-hidden rounded-full bg-line ${className}`} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value}>
      <div className={`h-full rounded-full bg-teal transition-all duration-700 ${live ? "animate-pulse" : ""}`} style={{ width: `${value}%` }} />
    </div>
  );
}

const FILTERS = [["all", "All"], ["progress", "In progress"], ["ready", "Ready"], ["todo", "Not ready"]] as const;

/** Every topic as a card: what is ready, what the AI is writing now, and one overall progress bar. Click a card to preview it. */
export function TopicBoard({ versionId, only, title = "Course material" }: { versionId: string; only?: string[]; title?: string }) {
  const q = useQuery(`board:${versionId}`, () => call<Board>("GET", `/api/v1/versions/${versionId}/topic-board`));
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("all");
  const [find, setFind] = useState("");
  const [open, setOpen] = useState<string>();
  const b = q.data;
  const live = !!b && (b.writing.length > 0 || b.autopilot?.state === "running");
  const { reload } = q;
  useEffect(() => {
    if (!live) return;
    const t = setInterval(reload, 4000);
    return () => clearInterval(t);
  }, [live, reload]);
  const topics = useMemo(() => (b?.topics ?? []).filter((t) => !only || only.includes(t.id)), [b, only]);
  if (q.loading && !b) return <Loading label="Loading topics" />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (!b || !topics.length) return null;
  const done = topics.reduce((n, t) => n + t.done, 0), total = topics.length * 4;
  const pct = total ? Math.round((100 * done) / total) : 0;
  const count = (k: PartKey) => topics.filter((t) => isDone(t.parts[k])).length;
  const writing = (t: Topic) => Object.values(t.parts).includes("writing");
  const needle = find.trim().toLowerCase();
  const shown = topics.filter((t) => (filter === "all" || (filter === "ready" ? t.done === 4 : filter === "progress" ? writing(t) : t.done < 4))
    && (!needle || [t.name, t.id, t.group].some((x) => x.toLowerCase().includes(needle))));
  const groups = [...new Set(shown.map((t) => t.group))];
  const writingNow = topics.filter(writing).map((t) => t.name);
  return (
    <section aria-label={title} className="space-y-5">
      <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-x-8 gap-y-4">
          <div className="min-w-[12rem] flex-1">
            <h2 className="text-lg font-semibold">{title}</h2>
            <p className="mt-0.5 text-sm text-muted">{done} of {total} pieces ready for {topics.length} topics</p>
            <Bar value={pct} live={live} className="mt-3 h-3" />
          </div>
          <p className="text-5xl font-semibold tabular-nums tracking-tight text-teal">{pct}<span className="text-2xl">%</span></p>
        </div>
        <dl className="mt-5 grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-6 gap-y-3 border-t border-line pt-4">
          {PARTS.map((k) => (
            <div key={k}>
              <dt className="text-sm text-muted">{k === "mindmap" ? "Mind maps" : PART_LABEL[k]}</dt>
              <dd className="text-xl font-semibold tabular-nums">{count(k)} <span className="text-sm font-normal text-muted">of {topics.length}</span></dd>
            </div>
          ))}
        </dl>
        {writingNow.length > 0 && (
          <p className="mt-4 flex gap-2 rounded-xl bg-lavender px-4 py-3 text-sm">
            <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 animate-ping rounded-full bg-lavender-strong" />
            <span><b>Being written now:</b> {writingNow.slice(0, 5).join(", ")}{writingNow.length > 5 && ` and ${writingNow.length - 5} more`}</span>
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <input type="search" aria-label="Find a topic" placeholder="Find a topic, e.g. hypothesis" value={find} onChange={(e) => setFind(e.target.value)}
          className="w-full rounded-full border border-line bg-surface px-4 py-1.5 text-sm sm:w-64" />
        <div className="flex flex-wrap gap-2" role="group" aria-label="Show topics">
          {FILTERS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
              className={`rounded-full px-4 py-1.5 text-sm font-semibold ${filter === k ? "bg-ink text-white" : "bg-surface text-ink ring-1 ring-line hover:ring-teal"}`}>{label}</button>
          ))}
        </div>
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Colour key">
          {(["ready", "writing", "check", "outline", "missing"] as PartState[]).map((k) => (
            <li key={k} className="flex items-center gap-1.5"><span aria-hidden="true" className={`h-2 w-5 rounded-full ${STATE[k].seg.replace("animate-pulse", "")}`} />{STATE[k].label}</li>
          ))}
        </ul>
      </div>

      {!shown.length && <p className="rounded-2xl border border-dashed border-line p-8 text-center text-muted">No topics here yet.</p>}
      {groups.map((g) => {
        const inG = shown.filter((t) => t.group === g), early = inG[0]?.kind === "foundation";
        const ready = inG.filter((t) => t.done === 4).length;
        return (
          <div key={g}>
            <div className="mb-3 mt-6 flex flex-wrap items-end justify-between gap-2 border-b border-line pb-2">
              <h3 className="text-base font-semibold">{early && <span className="font-normal text-muted">Earlier course: </span>}{g}</h3>
              <p className="text-sm text-muted">{ready} of {inG.length} topics complete</p>
            </div>
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(17rem,1fr))] gap-3">
              {inG.map((t) => (
                <li key={t.id}>
                  <button type="button" onClick={() => setOpen(t.id)}
                    aria-label={`${t.name}: ${PARTS.map((k) => `${PART_LABEL[k]} ${STATE[t.parts[k]].label}`).join(", ")}. Open preview`}
                    className="flex h-full w-full flex-col rounded-2xl border border-line bg-surface p-4 text-left transition-colors hover:border-teal">
                    <span className="flex items-start justify-between gap-3">
                      <span className="font-semibold leading-snug">{t.name}</span>
                      {t.done === 4 && <span aria-hidden="true" className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-teal text-xs text-white">✓</span>}
                    </span>
                    <span className="mt-2 flex flex-wrap gap-1.5 text-xs text-muted">
                      {t.btl && <span className="rounded-md bg-canvas px-2 py-0.5">Level {t.btl}</span>}
                      {t.co && <span className="rounded-md bg-canvas px-2 py-0.5">{t.co}</span>}
                    </span>
                    <span className="mt-auto grid grid-cols-4 gap-1.5 pt-4">
                      {PARTS.map((k) => (
                        <span key={k} className="min-w-0">
                          <span aria-hidden="true" className={`block h-1.5 rounded-full ${STATE[t.parts[k]].seg}`} />
                          <span className={`mt-1.5 block truncate text-xs font-medium ${STATE[t.parts[k]].text}`}>{k === "quiz" && t.questions ? `Quiz ${t.questions}` : PART_LABEL[k]}</span>
                        </span>
                      ))}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      {open && <TopicDialog versionId={versionId} nodeId={open} onClose={() => setOpen(undefined)} />}
    </section>
  );
}

const TABS = [["notes", "Notes"], ["slides", "Slides"], ["mindmap", "Mind map"], ["cards", "Flashcards"], ["quiz", "Quiz"], ["videos", "Videos"]] as const;

function Missing({ part }: { part: Part }) {
  return (
    <div className="rounded-xl border border-dashed border-line bg-canvas p-8 text-center text-muted">
      {part?.origin === "template" || (part?.content && Object.keys(part.content).every((k) => k === "issues")) ? "Not usable yet: the AI stopped or its answer was cut off. It is written again when the setup continues."
        : "Not written yet. It appears here as soon as the AI finishes it."}
    </div>
  );
}

/** One topic's material in a popup: notes, slides (with PPTX download), mind map, flashcards, quiz and faculty videos. */
function TopicDialog({ versionId, nodeId, onClose }: { versionId: string; nodeId: string; onClose: () => void }) {
  const q = useQuery(`topic:${versionId}:${nodeId}`, () => call<Detail>("GET", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}`));
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("notes");
  const d = q.data;
  return (
    <Dialog open onClose={onClose} wide title={d?.name ?? "Topic"}
      sub={d && <p className="text-sm text-muted">{d.id}{d.btl ? ` · Level L${d.btl}` : ""}{d.co ? ` · ${d.co}` : ""}</p>}>
      <div role="tablist" aria-label="Material" className="sticky top-0 z-10 -mx-1 mb-4 flex flex-wrap gap-1 border-b border-line bg-surface px-1 pb-2">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`rounded-full px-4 py-1.5 text-sm font-semibold ${tab === k ? "bg-ink text-white" : "text-muted hover:text-ink"}`}>{label}</button>
        ))}
      </div>
      {q.loading && <Loading />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {d && (
        <div role="tabpanel" className="min-h-[50vh]">
          {tab === "notes" && (d.notes?.content && d.notes.origin !== "template"
            ? <><Status part={d.notes} /><LessonView lesson={d.notes.content as Lesson} /></> : <Missing part={d.notes} />)}
          {tab === "slides" && (d.slides.length && d.deck?.origin !== "template" ? <Slides d={d} /> : <Missing part={d.deck} />)}
          {tab === "mindmap" && (d.mindmap?.content && Array.isArray(d.mindmap.content.branches) && d.mindmap.content.branches.length
            ? <><Status part={d.mindmap} /><MindMap content={toMind(d)} /></> : <Missing part={d.mindmap} />)}
          {tab === "cards" && (d.notes?.content && d.notes.origin !== "template" ? <Cards lesson={d.notes.content as Lesson} name={d.name} /> : <Missing part={d.notes} />)}
          {tab === "videos" && (
            <div className="space-y-4">
              {d.videos.length ? <VideoList videos={d.videos} staff /> : <p className="rounded-xl border border-dashed border-line bg-canvas p-6 text-center text-muted">No videos yet. Faculty attach the videos they recommend for this topic.</p>}
              {d.version_status === "draft" ? <AddVideo versionId={versionId} nodeId={nodeId} onAdded={q.reload} />
                : <p className="text-sm text-muted">This release is published and frozen. To attach videos, choose &quot;New draft version&quot; on the course page, then come back to this topic.</p>}
            </div>
          )}
          {tab === "quiz" && (d.quiz.length ? <Quiz items={d.quiz} versionId={versionId} nodeId={nodeId} /> : <div className="rounded-xl border border-dashed border-line bg-canvas p-8 text-center text-muted">No questions yet. They are drafted after the notes.</div>)}
        </div>
      )}
    </Dialog>
  );
}

const ORIGIN: Record<string, string> = { ai: "Written by AI from the course files", course_page: "Taken from the course page, no AI",
  authored: "Hand-written", template: "Outline only", fixture: "Sample text" };

function Status({ part }: { part: Part }) {
  if (!part) return null;
  return <p className="mb-3 flex flex-wrap gap-2 text-sm"><Badge tone={part.status === "approved" ? "teal" : part.status === "needs_review" ? "warn" : "lavender"}>
    {part.status === "approved" ? "Approved" : part.status === "needs_review" ? "Needs a check" : "Draft: review before students see it"}</Badge>
    <span className="text-muted">{ORIGIN[part.origin] ?? part.origin}</span></p>;
}

function toMind(d: Detail) {
  const c = d.mindmap!.content as { central?: string; center?: string; branches: { label: string; points?: string[]; children?: string[] }[] };
  return { title: d.name, center: String(c.central ?? c.center ?? d.name), branches: c.branches.slice(0, 8).map((b) => ({ label: b.label, children: b.points ?? b.children ?? [] })) };
}

function Slides({ d }: { d: Detail }) {
  const [i, setI] = useState(0);
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const s = d.slides[Math.min(i, d.slides.length - 1)];
  const download = async () => {
    setBusy(true); setErr(undefined);
    try {
      const deck = await call<Deck>("GET", `/api/v1/assets/${d.slide_id}/export`);
      await buildPptx(deck).writeFile({ fileName: `${deck.deck.replace(":", "-")}.pptx` });
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  };
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Status part={d.deck} />
        <Button size="sm" variant="primary" onClick={download} disabled={busy}>{busy ? "Preparing…" : "Download PPTX"}</Button>
      </div>
      <SlideCanvas elements={s.elements} lang="en" className="rounded-xl border border-line shadow-sm" />
      <div className="mt-3 flex items-center justify-between gap-2">
        <Button size="sm" onClick={() => setI(Math.max(0, i - 1))} disabled={i === 0}>Previous</Button>
        <span className="text-sm tabular-nums text-muted">Slide {i + 1} of {d.slides.length}</span>
        <Button size="sm" onClick={() => setI(Math.min(d.slides.length - 1, i + 1))} disabled={i >= d.slides.length - 1}>Next</Button>
      </div>
      {s.notes && <p className="mt-3 rounded-xl bg-canvas p-3 text-sm"><b>Speaker notes:</b> {s.notes}</p>}
      {err && <div className="mt-3"><ErrorState error={err} /></div>}
    </div>
  );
}

/** Flashcards made from the notes themselves (no extra AI cost). */
function Cards({ lesson: L, name }: { lesson: Lesson; name: string }) {
  const cards = [
    L.what && { front: `What is ${name}?`, back: L.what },
    L.why && { front: `Why does ${name} matter?`, back: L.why },
    L.target && { front: "What should you be able to do?", back: L.target },
    L.analogy && { front: "Explain it with an analogy", back: L.analogy },
    L.failure_mode && { front: "What is the common mistake?", back: L.failure_mode },
    !!L.where_used?.length && { front: "Where is it used?", back: L.where_used.join(" · ") },
    ...(L.recap ?? []).map((r, k) => ({ front: `Recap ${k + 1}: complete the idea`, back: r })),
  ].filter(Boolean) as { front: string; back: string }[];
  const [i, setI] = useState(0);
  const [flip, setFlip] = useState(false);
  if (!cards.length) return <p className="text-muted">These notes have nothing to turn into cards.</p>;
  const c = cards[i];
  const go = (n: number) => { setI(n); setFlip(false); };
  return (
    <div className="mx-auto max-w-2xl">
      <button type="button" onClick={() => setFlip(!flip)} aria-label={flip ? "Show the question" : "Show the answer"}
        className={`flex min-h-64 w-full items-center justify-center rounded-2xl border-2 p-8 text-center text-lg shadow-sm transition ${flip ? "border-teal bg-teal-soft" : "border-line bg-surface"}`}>
        <span><span className="mb-3 block text-xs font-bold uppercase tracking-wide text-muted">{flip ? "Answer" : "Question"} · tap to flip</span>{flip ? c.back : <b>{c.front}</b>}</span>
      </button>
      <div className="mt-3 flex items-center justify-between">
        <Button size="sm" onClick={() => go(Math.max(0, i - 1))} disabled={i === 0}>Previous</Button>
        <span className="text-sm tabular-nums text-muted">Card {i + 1} of {cards.length}</span>
        <Button size="sm" onClick={() => go(Math.min(cards.length - 1, i + 1))} disabled={i >= cards.length - 1}>Next</Button>
      </div>
    </div>
  );
}

const STAGES = [["easy", "Easy", "Recall and understand"], ["medium", "Medium", "Apply"], ["hard", "Hard", "Analyse and evaluate"]] as const;

/** Try the topic quiz as a learner would, easy to hard; the server scores it and gives the same gap report learners get. */
function Quiz({ items, versionId, nodeId }: { items: Detail["quiz"]; versionId: string; nodeId: string }) {
  const [picked, setPicked] = useState<Record<string, number>>({});
  const [res, setRes] = useState<{ correct: Record<string, boolean | null>; report: GapReportT }>();
  const [busy, setBusy] = useState(false);
  const stageOf = (it: Detail["quiz"][number]) => it.stage ?? (it.difficulty <= 2 ? "easy" : it.difficulty === 3 ? "medium" : "hard");
  const keyOf = (it: Detail["quiz"][number]) => (Array.isArray(it.key) ? it.key.map(Number) : [Number(it.key)]);
  const check = async () => {
    setBusy(true);
    try { setRes(await call("POST", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}/quiz-check`, { answers: picked })); } finally { setBusy(false); }
  };
  const order = STAGES.flatMap(([st]) => items.filter((it) => stageOf(it) === st).map((it) => it.id));
  return (
    <div className="space-y-6">
      <p className="text-sm text-muted">{items.length} questions, easy to hard. Answer them as a student would, then check: the result shows which earlier topics to revise when hard questions are missed.</p>
      {STAGES.map(([st, label, what]) => {
        const qs = items.filter((it) => stageOf(it) === st);
        if (!qs.length) return null;
        return (
          <section key={st} aria-label={`${label} questions`}>
            <h3 className="mb-2 flex items-baseline gap-2 border-b border-line pb-1.5"><span className="text-lg font-semibold">{label}</span><span className="text-sm text-muted">{what}, {qs.length} questions</span></h3>
            <ol className="space-y-3">
              {qs.map((it) => {
                const n = order.indexOf(it.id) + 1, key = keyOf(it), ok = res?.correct[it.id], mine = picked[it.id];
                return (
                  <li key={it.id} className={`rounded-2xl border bg-surface p-4 ${ok === true ? "border-teal" : ok === false ? "border-st-developing" : "border-line"}`}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="font-semibold">{n}. <M t={it.stem.text} /></p>
                      <span className="flex gap-1.5 text-xs">{it.btl && <span className="rounded-md bg-canvas px-2 py-0.5">Level {it.btl}</span>}
                        <Badge tone={it.status === "approved" ? "teal" : "lavender"}>{it.status === "approved" ? "Approved" : "Draft"}</Badge></span>
                    </div>
                    <fieldset className="mt-3 grid gap-2" disabled={!!res}>
                      <legend className="sr-only">Options</legend>
                      {(it.stem.options ?? []).map((o, j) => {
                        const isKey = res && key.includes(j), wrongPick = res && mine === j && !key.includes(j);
                        return (
                          <label key={j} className={`flex cursor-pointer items-start gap-2 rounded-xl border px-3 py-2 text-sm ${isKey ? "border-teal bg-teal-soft font-semibold" : wrongPick ? "border-st-developing bg-st-developing/10" : mine === j ? "border-ink" : "border-line hover:border-teal"}`}>
                            <input type="radio" name={it.id} className="mt-0.5" checked={mine === j} onChange={() => setPicked({ ...picked, [it.id]: j })} />
                            <span><b className="mr-1">{String.fromCharCode(65 + j)}.</b><M t={o} />
                              {wrongPick && it.why_wrong?.[String(j)] && <span className="mt-1 block font-normal text-st-developing">{it.why_wrong[String(j)]}</span>}</span>
                          </label>
                        );
                      })}
                    </fieldset>
                    {res && <p className="mt-3 rounded-xl bg-canvas p-3 text-sm"><b>{ok ? "Right." : ok === false ? "Not quite." : "Not answered."}</b> {it.solution}</p>}
                    {res && ok === false && !!it.needs?.length && <p className="mt-2 text-sm text-lavender-strong">Needs: {it.needs.map((x) => x.name).join(", ")}</p>}
                  </li>
                );
              })}
            </ol>
          </section>
        );
      })}
      {res ? <><GapReport r={res.report} /><Button onClick={() => { setRes(undefined); setPicked({}); }}>Try again</Button></>
        : <Button variant="primary" disabled={busy || !Object.keys(picked).length} onClick={check}>{busy ? "Checking…" : `Check my answers (${Object.keys(picked).length} of ${items.length})`}</Button>}
    </div>
  );
}

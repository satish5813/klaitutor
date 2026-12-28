"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ArrowLeft, Briefcase, ChevronDown, FileText, Footprints, GraduationCap, HelpCircle, Layers, LayoutGrid, type LucideIcon, PencilLine, PenTool,
  PlayCircle, Presentation, Printer, Rows3, Table, Terminal, Users, BookOpen } from "lucide-react";
import { AppSim, CountTable, Flashcards, MindMap, type Pos, Printable, RowMatch, type SlideItem, SlidesPlayer, Steps, TextActivity, Trace } from "@/components/alternatives";
import { HelpDialog, type Option, type Suggestion } from "@/components/help-dialog";
import { TopicMarks, useMarks } from "@/components/topic-marks";
import { NotesGlance } from "@/components/infographics";
import { NotesChat } from "@/components/notes-chat";
import { type Example, type Lesson, LessonView, type Marks } from "@/components/lesson-view";
import { PracticePanel } from "@/components/practice-panel";
import { StudentShell } from "@/components/shell";
import { Button, DemoLabel, ErrorState, Loading } from "@/components/ui";
import { type Video, VideoList } from "@/components/videos";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { LocaleCtx, useT } from "@/lib/i18n";

type Alt = { id: string; method: string; content: Record<string, unknown> & { title: string } };
type NodeAssets = { is_demo: boolean; chat?: boolean;
  node: { id: string; name: string; name_te: string | null }; offering: { id: string; title: string };
  lessons: { id: string; level: string; language: string; content: Lesson }[];
  slides: { language: string; fallback: boolean; items: SlideItem[] }; alternatives: Alt[]; pictures?: { id: string; url: string; alt: string; ai: boolean; diagram?: boolean }[]; mindmap?: { central?: string; center?: string; branches: { label: string; points?: string[]; children?: string[] }[] } | null; videos: Video[]; examples?: Example[];
};
const MAX_MARKS = 25; // a position row stays small (the API caps it at 4,000 characters)
const LABEL: Record<string, string> = {
  lesson: "Notes", slides: "Slides", row_simulation: "Match rows", count_table: "Denominators", flashcards: "Flashcards", trace: "Step trace",
  whiteboard: "Whiteboard", story: "Story", roleplay: "Role-play", case: "Case", application_sim: "Try it in SQL", printable: "Printable",
  videos: "Videos", check: "Practise",
};
const ICON: Record<string, LucideIcon> = {
  lesson: FileText, slides: Presentation, videos: PlayCircle, check: PencilLine, row_simulation: Rows3, count_table: Table, flashcards: Layers, trace: Footprints,
  whiteboard: PenTool, story: BookOpen, roleplay: Users, case: Briefcase, application_sim: Terminal, printable: Printer,
};
/** Always shown; every other way to learn sits under "More ways to learn". */
const MAIN = ["lesson", "slides", "videos", "check"];
const DEPTH: Record<string, string> = { foundation: "Simpler", standard: "Standard", advanced: "Deeper" };

function MoreWays({ formats, current, visited, onPick }: { formats: string[]; current: string; visited: (f: string) => boolean; onPick: (f: string) => void }) {
  const ref = useRef<HTMLDetailsElement>(null);
  if (!formats.length) return null;
  return (
    <details ref={ref} className="relative">
      <summary className="flex h-11 cursor-pointer list-none items-center gap-2 rounded-full border border-line bg-surface px-4 text-[15px] font-semibold hover:border-ink [&::-webkit-details-marker]:hidden">
        <LayoutGrid aria-hidden="true" size={17} />More ways to learn<ChevronDown aria-hidden="true" size={16} />
      </summary>
      <ul className="absolute right-0 z-40 mt-2 grid w-[min(92vw,360px)] grid-cols-2 gap-1 rounded-2xl border border-line bg-surface p-2 shadow-xl">
        {formats.map((f) => { const I = ICON[f] ?? LayoutGrid; return (
          <li key={f}>
            <button type="button" onClick={() => { ref.current?.removeAttribute("open"); onPick(f); }} aria-current={f === current ? "true" : undefined}
              className={`flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-left text-sm font-semibold ${f === current ? "bg-teal-soft text-teal-strong" : "hover:bg-canvas"}`}>
              <I aria-hidden="true" size={17} className="shrink-0 text-teal" />{LABEL[f] ?? f}{visited(f) && <span className="sr-only"> (opened before)</span>}
              {visited(f) && <span aria-hidden="true" className="ml-auto size-1.5 rounded-full bg-teal" />}
            </button>
          </li>); })}
      </ul>
    </details>
  );
}

function LessonPage() {
  const { offering, node } = useParams<{ offering: string; node: string }>();
  const { marks: myMarks, set: setMark } = useMarks(offering);
  const params = useSearchParams();
  const router = useRouter();
  const { locale, setLocale } = useContext(LocaleCtx);
  const t = useT();
  const [help, setHelp] = useState<Suggestion | null>(null);
  const [helpBusy, setHelpBusy] = useState(false);
  const helpBtn = useRef<HTMLButtonElement>(null);
  const [tried, setTried] = useState<{ method: string; decision: string | null }>();
  const [rateNote, setRateNote] = useState(false);
  const feedback = (method: string, outcome: string, decision_id?: string | null) =>
    call("POST", "/api/v1/me/method-feedback", { offering_id: offering, node_id: node, method, outcome, decision_id: decision_id ?? null }).catch(() => {});
  const q = useQuery(`na:${offering}:${node}:${locale}`, () => call<NodeAssets>("GET", `/api/v1/nodes/${node}/assets?offering_id=${offering}&language=${locale}`));
  const saved = useQuery(`pos:${offering}:${node}`, () => call<{ last_format: string | null; formats: Record<string, Pos> }>("GET", `/api/v1/position?offering_id=${offering}&node_id=${node}`));
  const [positions, setPositions] = useState<Record<string, Pos>>({});
  const [level, setLevel] = useState<string>();
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});
  const all = { ...saved.data?.formats, ...positions };
  const format = params.get("format") ?? saved.data?.last_format?.split(":")[0] ?? "lesson";
  const save = useCallback((fmt: string, p: Pos) => {
    setPositions((s) => ({ ...s, [fmt]: p }));
    clearTimeout(timers.current[fmt]);
    timers.current[fmt] = setTimeout(() => { call("PUT", "/api/v1/position", { offering_id: offering, node_id: node, format: fmt, position: p }).catch(() => {}); }, 400);
  }, [offering, node]);
  const choose = (fmt: string) => {
    router.replace(`?format=${fmt}`, { scroll: false });
    save(fmt, all[fmt] ?? {}); // records the format as most recent
  };
  useEffect(() => () => Object.values(timers.current).forEach(clearTimeout), []);
  if (q.loading || saved.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  const formats = ["lesson", ...(d.slides.items.length ? ["slides"] : []), ...d.alternatives.map((a) => a.method), ...(d.videos?.length ? ["videos"] : []), "check"];
  const main = MAIN.filter((f) => formats.includes(f));
  const more = formats.filter((f) => !MAIN.includes(f));
  const askHelp = async () => {
    if (helpBusy) return;
    setHelpBusy(true);
    try { setHelp(await call<Suggestion>("POST", "/api/v1/me/help", { offering_id: offering, node_id: node, format })); } finally { setHelpBusy(false); }
  };
  const closeHelp = (dismissed: boolean) => {
    if (dismissed && help?.primary) feedback(help.primary.method, "dismissed", help.decision_id);
    setHelp(null);
    helpBtn.current?.focus(); // back to where the learner was
  };
  const pickMethod = (o: Option) => { feedback(o.method, "opened", help?.decision_id); setTried({ method: o.method, decision: help?.decision_id ?? null }); setHelp(null); choose(o.method); };
  const quick = (k: string) => {
    const decision = help?.decision_id; setHelp(null); feedback(k, "opened", decision);
    if (k === "simpler") { setLevel("foundation"); choose("lesson"); }
    if (k === "example") { setLevel("standard"); choose("lesson"); setTimeout(() => document.getElementById("worked-example")?.scrollIntoView({ behavior: "smooth" }), 150); }
    if (k === "telugu") setLocale("te");
    if (k === "slower") { localStorage.setItem("speech-rate", "0.8"); setRateNote(true); if (d.slides.items.length) choose("slides"); }
    if (k === "doubt") router.push(`/ask?offering=${offering}&node=${node}`);
    if (k === "check") choose("check");
  };
  const alt = d.alternatives.find((a) => a.method === format);
  const lessons = d.lessons.filter((l) => l.language === (d.lessons.some((x) => x.language === locale) ? locale : "en"));
  const lesson = lessons.find((l) => l.level === level) ?? lessons.find((l) => l.level === "standard") ?? lessons[0];
  const pos = all[format] ?? {};
  const parts = (k: keyof Marks) => ((all[k] as { parts?: Record<string, string> } | undefined)?.parts ?? {});
  const marks: Marks = { pins: parts("pins"), unclear: parts("unclear") };
  const onMark = (k: keyof Marks, id: string, text: string | null) => {
    const next = { ...marks[k] };
    if (text === null) delete next[id]; else next[id] = text.slice(0, 110);
    save(k, { parts: Object.fromEntries(Object.entries(next).slice(-MAX_MARKS)) });
  };
  const onPos = (p: Pos) => save(format, p);
  return (
    <div>
      <Link href={`/learn?offering=${offering}`} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-ink"><ArrowLeft aria-hidden="true" size={16} />Home</Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight tracking-tight sm:text-[36px]" lang={locale}>{locale === "te" && d.node.name_te ? d.node.name_te : d.node.name}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted"><span>{d.offering.title}</span>{d.is_demo && <DemoLabel />}</p>
          <div className="mt-3"><TopicMarks offering={offering} node={node} name={d.node.name} marks={myMarks[node] ?? []} set={setMark} /></div>
        </div>
        <div className="no-print hidden items-center gap-2 md:flex">
          <Button ref={helpBtn} aria-busy={helpBusy} className="rounded-full" onClick={askHelp}><HelpCircle aria-hidden="true" size={17} />{helpBusy ? "Finding another way…" : t("I didn't understand")}</Button>
          <Link href={`/ladder?offering=${offering}&node=${encodeURIComponent(node)}`} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-ink px-5 font-semibold text-white hover:bg-ink/90">
            <GraduationCap aria-hidden="true" size={17} />{t("Take the topic exam")}</Link>
        </div>
      </div>
      <HelpDialog offering={offering} s={help && !help.hold ? help : null} onClose={closeHelp} onMethod={pickMethod} onQuick={quick} targetHref={(t) => `/study/${offering}/lesson/${t}`} />
      {help?.hold && <p role="status" className="mt-3 rounded-xl bg-surface p-3 text-sm">{help.reason}</p>}
      {rateNote && <p role="status" className="mt-2 text-sm text-muted">Speech will play slower (0.8×). Change it any time in the player.</p>}
      {tried && tried.method === format && (
        <div role="group" aria-label="Did this help?" className="no-print mt-3 flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface p-2 pl-4 text-sm">
          <span className="font-semibold">Did this help?</span>
          <Button size="sm" onClick={() => { feedback(tried.method, "helped", tried.decision); setTried(undefined); }}>Yes</Button>
          <Button size="sm" variant="ghost" onClick={() => { feedback(tried.method, "not_helped", tried.decision); setTried(undefined); void askHelp(); }}>Not really, show another way</Button>
        </div>
      )}
      <div className="no-print sticky top-14 z-20 -mx-4 mt-5 flex items-center gap-3 border-b border-line bg-canvas/95 px-4 backdrop-blur">
        <div role="tablist" aria-label="Ways to learn this" className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
          {[...main, ...(main.includes(format) ? [] : [format])].map((f) => { const I = ICON[f] ?? LayoutGrid; return (
            <button key={f} role="tab" aria-selected={f === format} onClick={() => choose(f)}
              className={`flex h-12 shrink-0 items-center gap-2 border-b-2 px-3 text-[15px] font-semibold ${f === format ? "border-teal text-ink" : "border-transparent text-muted hover:text-ink"}`}>
              <I aria-hidden="true" size={17} />{LABEL[f] ?? f}
            </button>); })}
        </div>
        <div className="hidden sm:block"><MoreWays formats={more} current={format} visited={(f) => !!all[f]} onPick={choose} /></div>
      </div>
      <div className="no-print mt-3 sm:hidden"><MoreWays formats={more} current={format} visited={(f) => !!all[f]} onPick={choose} /></div>
      <div className={format === "lesson" && d.chat ? "lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start lg:gap-6" : ""}>
      <div role="tabpanel" className={`mt-6 ${format === "lesson" ? "min-w-0" : "max-w-3xl"}`}>
        {format === "lesson" && (lesson ? <>
          {lessons.length > 1 && <div className="mb-5 inline-flex items-center gap-1 rounded-full border border-line bg-surface p-1 text-sm" role="group" aria-label="Depth">
            <span className="px-2 text-muted">Depth</span>
            {lessons.map((l) => <button key={l.id} aria-pressed={l.id === lesson.id} onClick={() => setLevel(l.level)}
              className={`rounded-full px-3 py-1.5 font-semibold ${l.id === lesson.id ? "bg-ink text-white" : "text-muted hover:text-ink"}`}>{DEPTH[l.level] ?? l.level}</button>)}</div>}
          <NotesGlance lesson={lesson.content as Lesson} />
          {d.pictures?.map((x) => x.diagram ? <figure key={x.id} className="mb-6 overflow-hidden rounded-[28px] border border-line bg-surface p-4 sm:p-6">
            {/* eslint-disable-next-line @next/next/no-img-element -- served by our own API with the session cookie */}
            <img src={x.url} alt={x.alt} className="mx-auto max-h-[36rem] w-full object-contain" />
            <figcaption className="mt-3 text-sm text-muted">{x.alt}: the idea in a few steps, drawn by a program from your notes{d.is_demo ? ". Demo: not individually checked by a teacher yet." : " and approved by your teacher."}</figcaption></figure>
            : <figure key={x.id} className="mb-6 overflow-hidden rounded-[28px] border border-line bg-surface sm:flex sm:items-center sm:gap-5 sm:p-4">
            {/* eslint-disable-next-line @next/next/no-img-element -- served by our own API with the session cookie */}
            <img src={x.url} alt={x.alt} className="aspect-square w-full bg-canvas object-cover sm:w-56 sm:rounded-2xl" />
            <figcaption className="p-4 text-sm text-muted sm:p-0">{x.alt.replace(/^Illustration: /, "")}<br />{x.ai ? (d.is_demo ? "Demo: AI-made illustration, not individually checked by a teacher yet. It can contain mistakes." : "AI-made illustration, checked and approved by your teacher.") : "Approved by your teacher."}</figcaption></figure>)}
          {d.mindmap && <details open className="mb-6 rounded-[28px] border border-line bg-surface p-5 sm:p-6"><summary className="cursor-pointer text-sm font-bold">Mind map of this topic</summary>
            <MindMap content={{ title: d.node.name, center: String(d.mindmap.central ?? d.mindmap.center ?? d.node.name),
              branches: d.mindmap.branches.slice(0, 8).map((b) => ({ label: b.label, children: b.points ?? b.children ?? [] })) }} /></details>}
          <LessonView key={lesson.id} lesson={lesson.content} lang={lesson.language} study={{
            topic: d.node.name, marks, onMark, onAnother: askHelp, examples: lesson.language === "en" ? d.examples ?? [] : [],
            askHref: (quote) => `/ask?offering=${offering}&node=${encodeURIComponent(node)}&quote=${encodeURIComponent(quote)}` }} /></> : <p className="text-muted">Notes for this concept are still being reviewed.</p>)}
        {format === "check" && <PracticePanel offering={offering} node={node} onSuggest={(x) => setHelp(x)} />}
        {format === "videos" && <><p className="mb-3 text-sm text-muted">Videos your teachers recommend for this topic.</p><VideoList videos={d.videos} demo={d.is_demo} /></>}
        {format === "slides" && <SlidesPlayer items={d.slides.items} lang={d.slides.language} fallback={d.slides.fallback} demo={d.is_demo} pos={pos} onPos={onPos} />}
        {alt && <h2 className="mb-3 text-lg font-bold">{alt.content.title}</h2>}
        {alt?.method === "row_simulation" && <RowMatch content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "count_table" && <CountTable content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "flashcards" && <Flashcards content={alt.content as never} assetId={alt.id} offeringId={offering} pos={pos} onPos={onPos} />}
        {alt?.method === "trace" && <Trace content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "whiteboard" && <Steps content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt && ["story", "roleplay", "case"].includes(alt.method) && <TextActivity content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "application_sim" && <AppSim content={alt.content as never} assetId={alt.id} offeringId={offering} pos={pos} onPos={onPos} />}
        {alt?.method === "printable" && lesson && <Printable title={lesson.content.title ?? ""} sections={[
          { heading: "What and why", body: <p>{lesson.content.what} {lesson.content.why}</p> },
          { heading: "Worked example", body: <ol className="list-decimal pl-5">{lesson.content.worked_example?.steps?.map((s) => <li key={s.say}>{s.say} {s.result && <b>→ {s.result}</b>}</li>)}</ol> },
          { heading: "Common mistake", body: <p>{lesson.content.failure_mode}</p> },
          { heading: "Recap", body: <ul className="list-disc pl-5">{lesson.content.recap?.map((r) => <li key={r}>{r}</li>)}</ul> }]} />}
      </div>
      {format === "lesson" && d.chat && lesson && <aside className="mt-6 lg:sticky lg:top-32"><NotesChat offering={offering} node={node} topic={d.node.name} lesson={lesson.content as Lesson} /></aside>}
      </div>
      <div className="h-20 md:hidden" aria-hidden="true" />
      <div className="no-print fixed inset-x-0 bottom-16 z-30 flex gap-2 border-t border-line bg-canvas/95 px-4 py-2 backdrop-blur md:hidden">
        <Button aria-busy={helpBusy} className="flex-1 rounded-full" onClick={askHelp}><HelpCircle aria-hidden="true" size={17} />{helpBusy ? "Finding…" : t("I didn't understand")}</Button>
        <Link href={`/ladder?offering=${offering}&node=${encodeURIComponent(node)}`} aria-label={t("Take the topic exam")}
          className="inline-flex min-h-11 items-center gap-2 rounded-full bg-ink px-4 font-semibold text-white"><GraduationCap aria-hidden="true" size={17} />Exam</Link>
      </div>
    </div>
  );
}

export default function Page() {
  return <StudentShell wide><Suspense fallback={<Loading />}><LessonPage /></Suspense></StudentShell>;
}

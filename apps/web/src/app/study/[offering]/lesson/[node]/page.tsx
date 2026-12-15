"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AppSim, CountTable, Flashcards, MindMap, type Pos, Printable, RowMatch, type SlideItem, SlidesPlayer, Steps, TextActivity, Trace } from "@/components/alternatives";
import { HelpDialog, type Option, type Suggestion } from "@/components/help-dialog";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { PracticePanel } from "@/components/practice-panel";
import { StudentShell } from "@/components/shell";
import { Button, DemoLabel, ErrorState, Loading } from "@/components/ui";
import { type Video, VideoList } from "@/components/videos";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { LocaleCtx } from "@/lib/i18n";

type Alt = { id: string; method: string; content: Record<string, unknown> & { title: string } };
type NodeAssets = { is_demo: boolean;
  node: { id: string; name: string; name_te: string | null }; offering: { id: string; title: string };
  lessons: { id: string; level: string; language: string; content: Lesson }[];
  slides: { language: string; fallback: boolean; items: SlideItem[] }; alternatives: Alt[]; videos: Video[];
};
const LABEL: Record<string, string> = {
  lesson: "Notes", slides: "Slides", row_simulation: "Match rows", count_table: "Denominators", flashcards: "Flashcards", trace: "Step trace",
  mindmap: "Mind map", whiteboard: "Whiteboard", story: "Story", roleplay: "Role-play", case: "Case", application_sim: "Try it in SQL", printable: "Printable",
  videos: "Videos", check: "Check myself",
};

function LessonPage() {
  const { offering, node } = useParams<{ offering: string; node: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const { locale, setLocale } = useContext(LocaleCtx);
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
  const onPos = (p: Pos) => save(format, p);
  return (
    <div>
      <nav aria-label="Breadcrumb" className="text-sm text-muted"><Link href={`/study/${offering}?node=${node}`} className="hover:text-teal">← {d.offering.title}</Link></nav>
      <h1 className="mt-2 text-2xl font-bold sm:text-3xl" lang={locale}>{locale === "te" && d.node.name_te ? d.node.name_te : d.node.name}</h1>
      {d.is_demo && <div className="mt-2"><DemoLabel /></div>}
      <div className="no-print fixed inset-x-4 bottom-20 z-30 md:static md:mt-3 md:inset-auto">
        <Button ref={helpBtn} variant="primary" aria-busy={helpBusy} className="w-full shadow-lg md:w-auto md:shadow-none" onClick={askHelp}>{helpBusy ? "Finding another way…" : "I didn't understand"}</Button>
        <Link href={`/ladder?offering=${offering}&node=${encodeURIComponent(node)}`} className="ml-2 hidden min-h-11 items-center rounded-xl border border-line bg-white px-4 font-semibold hover:border-teal md:inline-flex">Take the topic exam</Link>
      </div>
      <HelpDialog s={help && !help.hold ? help : null} onClose={closeHelp} onMethod={pickMethod} onQuick={quick} targetHref={(t) => `/study/${offering}/lesson/${t}`} />
      {help?.hold && <p role="status" className="mt-2 rounded-lg bg-canvas p-2 text-sm">{help.reason}</p>}
      {rateNote && <p role="status" className="mt-2 text-sm text-muted">Speech will play slower (0.8×). Change it any time in the player.</p>}
      {tried && tried.method === format && (
        <div role="group" aria-label="Did this help?" className="no-print mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-white p-2 text-sm">
          <span>Did this help?</span>
          <Button size="sm" onClick={() => { feedback(tried.method, "helped", tried.decision); setTried(undefined); }}>Yes</Button>
          <Button size="sm" variant="ghost" onClick={() => { feedback(tried.method, "not_helped", tried.decision); setTried(undefined); void askHelp(); }}>Not really — another way</Button>
        </div>
      )}
      <div role="tablist" aria-label="Ways to learn this" className="no-print mt-4 flex gap-2 overflow-x-auto pb-2">
        {formats.map((f) => (
          <button key={f} role="tab" aria-selected={f === format} onClick={() => choose(f)}
            className={`shrink-0 rounded-full border px-3 py-1.5 text-sm font-semibold ${f === format ? "border-teal bg-teal text-white" : "border-line bg-white hover:border-teal"}`}>
            {LABEL[f] ?? f}{all[f] && f !== format && f !== "lesson" ? " •" : ""}
          </button>))}
      </div>
      <div role="tabpanel" className="mt-4">
        {format === "lesson" && (lesson ? <>
          <div className="mb-4 flex gap-2 text-sm" role="group" aria-label="Depth">{lessons.map((l) => <button key={l.id} aria-pressed={l.id === lesson.id} onClick={() => setLevel(l.level)} className={`rounded-lg border px-2 py-1 ${l.id === lesson.id ? "border-teal bg-teal/10" : "border-line"}`}>{l.level}</button>)}</div>
          <LessonView lesson={lesson.content} lang={lesson.language} /></> : <p className="text-muted">Notes for this concept are still being reviewed.</p>)}
        {format === "check" && <PracticePanel offering={offering} node={node} onSuggest={(x) => setHelp(x)} />}
        {format === "videos" && <><p className="mb-3 text-sm text-muted">Videos your teachers recommend for this topic.</p><VideoList videos={d.videos} /></>}
        {format === "slides" && <SlidesPlayer items={d.slides.items} lang={d.slides.language} fallback={d.slides.fallback} demo={d.is_demo} pos={pos} onPos={onPos} />}
        {alt && <h2 className="mb-3 text-lg font-bold">{alt.content.title}</h2>}
        {alt?.method === "row_simulation" && <RowMatch content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "count_table" && <CountTable content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "flashcards" && <Flashcards content={alt.content as never} assetId={alt.id} offeringId={offering} pos={pos} onPos={onPos} />}
        {alt?.method === "trace" && <Trace content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "mindmap" && <MindMap content={alt.content as never} />}
        {alt?.method === "whiteboard" && <Steps content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt && ["story", "roleplay", "case"].includes(alt.method) && <TextActivity content={alt.content as never} pos={pos} onPos={onPos} />}
        {alt?.method === "application_sim" && <AppSim content={alt.content as never} assetId={alt.id} offeringId={offering} pos={pos} onPos={onPos} />}
        {alt?.method === "printable" && lesson && <Printable title={lesson.content.title ?? ""} sections={[
          { heading: "What and why", body: <p>{lesson.content.what} {lesson.content.why}</p> },
          { heading: "Worked example", body: <ol className="list-decimal pl-5">{lesson.content.worked_example?.steps?.map((s) => <li key={s.say}>{s.say} {s.result && <b>→ {s.result}</b>}</li>)}</ol> },
          { heading: "Common mistake", body: <p>{lesson.content.failure_mode}</p> },
          { heading: "Recap", body: <ul className="list-disc pl-5">{lesson.content.recap?.map((r) => <li key={r}>{r}</li>)}</ul> }]} />}
      </div>
    </div>
  );
}

export default function Page() {
  return <StudentShell wide><Suspense fallback={<Loading />}><LessonPage /></Suspense></StudentShell>;
}

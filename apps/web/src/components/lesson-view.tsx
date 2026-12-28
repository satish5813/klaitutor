"use client";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { BarChart3, BookOpen, Briefcase, ChevronLeft, ChevronRight, CircleHelp, Code2, Lightbulb, ListChecks, MessageCircleQuestion, Pin, Repeat, ScrollText, Target, TriangleAlert } from "lucide-react";
import { Badge } from "./ui";
import { M } from "@/components/math";
import { Ladder } from "@/components/ladder";

type Step = { say: string; sql?: string; calc?: string; result?: string };
export type Lesson = {
  title?: string; what?: string; why?: string; where_used?: string[]; target?: string; prerequisites?: string[]; analogy?: string;
  worked_example?: { steps?: Step[] }; failure_mode?: string; industry_task?: string; hints?: string[]; independent_application?: string;
  solution?: string; recap?: string[]; illustrative?: boolean; source_refs?: { source: string; page: number | null; note?: string }[];
  key_terms?: { term: string; meaning: string }[]; tables?: TableT[]; diagrams?: DiagramT[];
  explanations?: { lens: string; text: string }[]; mistakes?: { mistake: string; fix: string }[]; written_by?: string;
  outcomes?: { text: string; co: string; btl: number }[]; sections?: PageSection[];
  needed_for?: { week: string; topic: string; use: string }[]; refresher_of?: string;
};
type Block = { kind: "p" | "formula" | "worked"; text: string } | { kind: "list"; items: string[] } | ({ kind: "table" } & TableT)
  | { kind: "visual"; title: string; text: string } | { kind: "figure"; src: string; caption: string } | { kind: "code"; language: string; code: string; flow: string[]; output: string };
type PageSection = { ref: string; big_idea: string; analogy: string; ask: string[]; mistakes: string[]; blocks: Block[];
  case: { industry: string; who: string; illustrative: boolean; situation: string; helps: string; decision: string } | null };
const LEVEL = ["", "Remember", "Understand", "Apply", "Analyse", "Evaluate", "Create"];
type TableT = { title: string; columns: string[]; rows: string[][] };
export type DiagramT = { kind: "flow" | "cycle" | "tree"; title: string; nodes: { label: string; detail?: string; parent?: number }[] };

/** A solved question shown in the notes (one Easy, one Hard); the platform keeps it out of practice and tests. */
export type Example = { stage: "easy" | "hard"; question: string; options: string[]; key: number[]; solution: string; why_wrong: Record<string, string>; hint: string | null };
export type Marks = { pins: Record<string, string>; unclear: Record<string, string> };
/** What a learner can do with the notes: pin a part, mark a part unclear (teachers see counts per part, never names). */
export type Study = {
  topic: string; marks: Marks; onMark: (kind: keyof Marks, id: string, text: string | null) => void;
  askHref: (quote: string) => string; onAnother: () => void; examples: Example[];
};
type Ctx = Study & { shown: Record<string, boolean>; toggleShown: (id: string) => void; jump: (id: string) => void };
const StudyCtx = createContext<Ctx | null>(null);
/** True inside the hidden copy used to measure pages, so ids and focus stay unique to the visible page. */
const MeasureCtx = createContext(false);
const snippet = (t: string) => t.replace(/\\\(|\\\)|\s+/g, " ").trim().slice(0, 110);

/** Another explanation of a part, taken from approved material in the same section. */
type Alt = { title: string; icon: typeof Lightbulb; body: React.ReactNode };

function AnotherWay({ alts }: { alts: Alt[] }) {
  return (
    <div className="mt-3 rounded-2xl border border-teal/30 bg-teal-soft/50 px-5 py-4 text-left">
      <p className="flex items-center gap-2 font-sans font-bold text-teal-strong"><Repeat aria-hidden="true" size={17} />Another way to see it</p>
      {alts.map((a) => (
        <div key={a.title} className="mt-3">
          <p className="flex items-center gap-2 font-sans text-sm font-bold"><a.icon aria-hidden="true" size={16} className="text-teal" />{a.title}</p>
          <div className="mt-1">{a.body}</div>
        </div>
      ))}
    </div>
  );
}

/** One markable part of the notes. On wide screens the pin and "I don't get this" buttons sit in the page margin; on phones, tap the part. */
function Part({ id, text, alts = [], children }: { id: string; text: string; alts?: Alt[]; children: React.ReactNode }) {
  const s = useContext(StudyCtx);
  const measuring = useContext(MeasureCtx);
  const [open, setOpen] = useState(false);
  if (!s) return <>{children}</>;
  const pinned = id in s.marks.pins, unclear = id in s.marks.unclear, shown = unclear && !!s.shown[id];
  const btn = "grid size-8 place-items-center rounded-full border transition";
  return (
    <div id={measuring ? undefined : `p-${id}`} data-id={`p-${id}`} className="group relative scroll-mt-36">
      <div onClick={() => setOpen((o) => !o)} className={`rounded-md transition-colors ${pinned ? "bg-marker/40 [box-shadow:0_0_0_8px_rgb(255_224_138/0.4)]" : ""} ${unclear ? "border-l-[3px] border-marker-strong pl-3" : ""}`}>
        {children}
      </div>
      <div className={`flex justify-end gap-1.5 pt-1 font-sans sm:absolute sm:-left-12 sm:top-0 sm:flex-col sm:pt-0 ${pinned || unclear || open ? "" : "max-sm:hidden sm:opacity-0 sm:group-hover:opacity-100 sm:focus-within:opacity-100"}`}>
        <button type="button" aria-pressed={pinned} title={pinned ? "Unpin" : "Pin this part"} aria-label={pinned ? "Unpin this part" : "Pin this part"}
          onClick={() => s.onMark("pins", id, pinned ? null : text)} className={`${btn} ${pinned ? "border-marker-strong bg-marker text-ink" : "border-line bg-surface text-muted hover:text-ink"}`}>
          <Pin aria-hidden="true" size={15} /></button>
        <button type="button" aria-pressed={unclear} title={unclear ? "Remove the unclear mark" : "I don't get this part"} aria-label={unclear ? "Remove the unclear mark" : "I don't get this part"}
          onClick={() => s.onMark("unclear", id, unclear ? null : text)} className={`${btn} ${unclear ? "border-marker-strong bg-marker-strong text-ink" : "border-line bg-surface text-muted hover:text-ink"}`}>
          <CircleHelp aria-hidden="true" size={15} /></button>
      </div>
      {unclear && (
        <div role="status" className="mt-3 rounded-xl bg-canvas px-4 py-3 text-left font-sans text-sm">
          <p>Marked as unclear. Your teacher sees which parts students find hard.</p>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
            {alts.length > 0
              ? <button type="button" aria-expanded={shown} onClick={() => s.toggleShown(id)} className="rounded-full bg-ink px-3.5 py-1.5 font-semibold text-white">{shown ? "Hide the other explanation" : "Explain it another way"}</button>
              : <button type="button" onClick={s.onAnother} className="rounded-full bg-ink px-3.5 py-1.5 font-semibold text-white">Find another way to learn this</button>}
            <Link href={s.askHref(text)} className="font-semibold text-teal-strong underline-offset-2 hover:underline">Ask Teacher about this</Link>
          </div>
        </div>
      )}
      {shown && <AnotherWay alts={alts} />}
    </div>
  );
}

/** A heading the "On this page" list picks up. */
function H({ id, n, children }: { id: string; n?: string; children: React.ReactNode }) {
  const measuring = useContext(MeasureCtx);
  return (
    <h3 id={measuring ? undefined : id} data-id={id} data-toc="" className="mt-10 scroll-mt-36 text-left font-sans text-[22px] font-bold leading-tight text-ink">
      {n && <span className="text-teal">{n}{" "}</span>}{children}
    </h3>
  );
}

/** Older drafts split "1." from its step: join them and drop the typed numbers, the list numbers them. */
function cleanSteps(steps: Step[]) {
  const out: Step[] = [];
  let carry = "";
  for (const s of steps) {
    if (/^(step\s*)?\d+[.):]?$/i.test(s.say.trim()) && !s.sql && !s.calc) { carry = s.say; continue; }
    out.push({ ...s, say: `${carry} ${s.say}`.trim().replace(/^(step\s*)?\d+[.):]\s*/i, "") });
    carry = "";
  }
  return out;
}

function DataTable({ t }: { t: TableT }) {
  return (
    <figure className="my-6 font-sans">
      {t.title && <figcaption className="mb-2 text-sm font-semibold text-muted">Table · <span className="text-ink">{t.title}</span></figcaption>}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[15px]">
          <thead><tr className="border-y-2 border-ink">{t.columns.map((c) => <th key={c} scope="col" className="px-3 py-2 text-left font-semibold"><M t={c} /></th>)}</tr></thead>
          <tbody>{t.rows.map((r, i) => <tr key={i} className="border-b border-line last:border-ink">{r.map((c, j) => <td key={j} className={`px-3 py-2 align-top ${j === 0 ? "font-semibold" : ""}`}><M t={c} /></td>)}</tr>)}</tbody>
        </table>
      </div>
    </figure>
  );
}

function Box({ n, label, detail, strong, children }: { n?: number; label: string; detail?: string; strong?: boolean; children?: React.ReactNode }) {
  return (
    <div className={`h-full rounded-xl border px-3 py-2.5 ${strong ? "border-ink bg-ink text-white" : "border-line bg-surface"}`}>
      <p className="flex items-start gap-2 font-semibold leading-snug">
        {n !== undefined && <span aria-hidden="true" className="grid size-5 shrink-0 place-items-center rounded-full bg-teal text-[12px] text-white">{n}</span>}<M t={label} /></p>
      {detail && <p className={`mt-1 text-sm leading-snug ${strong ? "text-white/80" : "text-muted"}`}><M t={detail} /></p>}
      {children}
    </div>
  );
}

type Kid = readonly [DiagramT["nodes"][number], number];
function Kids({ of, kids, depth = 0 }: { of: number; kids: (p: number) => Kid[]; depth?: number }) {
  const list = depth < 4 ? kids(of) : [];
  if (!list.length) return null;
  return <ul className="mt-2 space-y-1.5 border-l-2 border-teal/30 pl-3 text-sm">{list.map(([c, j]) => (
    <li key={j}><b>{c.label}</b>{c.detail && <span className="text-muted">: {c.detail}</span>}<Kids of={j} kids={kids} depth={depth + 1} /></li>))}</ul>;
}

/** `narrow` stacks a flow top to bottom whatever the screen, for a small column such as the chat. */
export function Diagram({ d, narrow }: { d: DiagramT; narrow?: boolean }) {
  const desc = d.nodes.map((n, i) => `${i + 1}. ${n.label}${n.detail ? `: ${n.detail}` : ""}`).join("; ");
  const branches = d.nodes.some((n, i) => i > 0 && n.parent !== undefined && n.parent >= 0 && n.parent !== i - 1);
  if (d.kind === "tree" || branches) {
    const root = d.nodes.findIndex((n) => (n.parent ?? -1) < 0), kids = (p: number) => d.nodes.map((n, i) => [n, i] as const).filter(([n, i]) => n.parent === p && i !== p);
    const r = Math.max(root, 0), first = kids(r);
    const top = first.length === 1 && kids(first[0][1]).length > 1 ? kids(first[0][1]) : first;
    const lead = top === first ? null : first[0][0];
    return (
      <figure className="my-6 rounded-2xl bg-canvas p-4 font-sans" aria-label={`${d.title}: ${desc}`}>
        <figcaption className="mb-3 text-sm font-semibold text-muted">Diagram · <span className="text-ink">{d.title}</span></figcaption>
        <div className="mx-auto max-w-xs text-center"><Box label={d.nodes[r].label} detail={d.nodes[r].detail} strong /></div>
        <div aria-hidden="true" className="mx-auto h-4 w-0.5 bg-teal/50" />
        {lead && <><div className="mx-auto max-w-xs text-center"><Box label={lead.label} detail={lead.detail} /></div><div aria-hidden="true" className="mx-auto h-4 w-0.5 bg-teal/50" /></>}
        <div className="grid gap-3 border-t-2 border-teal/50 pt-4 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
          {top.map(([n, i]) => <Box key={i} label={n.label} detail={n.detail}><Kids of={i} kids={kids} /></Box>)}
        </div>
      </figure>
    );
  }
  return (
    <figure className="my-6 rounded-2xl bg-canvas p-4 font-sans" aria-label={`${d.title}: ${desc}`}>
      <figcaption className="mb-3 text-sm font-semibold text-muted">Diagram · <span className="text-ink">{d.title}</span>{d.kind === "cycle" && <span className="font-normal"> (repeats)</span>}</figcaption>
      <ol className={`flex flex-col items-stretch gap-1 ${narrow ? "" : "md:flex-row md:flex-wrap md:items-center"}`}>
        {d.nodes.map((n, i) => (
          <li key={i} className={`flex flex-col items-center gap-1 ${narrow ? "" : "md:flex-row md:items-stretch"}`}>
            <div className={`w-full ${narrow ? "" : "md:w-44"}`}><Box n={i + 1} label={n.label} detail={n.detail} /></div>
            {(i < d.nodes.length - 1 || d.kind === "cycle") && <span aria-hidden="true" className={`px-1 text-xl font-bold text-teal ${narrow ? "" : "md:self-center"}`}>{i < d.nodes.length - 1 ? (narrow ? "↓" : <><span className="md:hidden">↓</span><span className="hidden md:inline">→</span></>) : "↺ 1"}</span>}
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** A drawn diagram from the source, shown as an image so nothing in it runs. */
export function Figure({ src, caption }: { src: string; caption?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- embedded data: images from approved material; next/image does not apply
  return <figure className="my-6 rounded-xl border border-line bg-white p-3 font-sans"><img src={src} alt={caption || "Diagram"} className="mx-auto max-h-[28rem] w-auto max-w-full" />{caption && <figcaption className="mt-2 text-center text-sm text-muted">{caption}</figcaption>}</figure>;
}

function Callout({ icon: I, title, tone = "plain", children }: { icon: typeof Lightbulb; title: string; tone?: "plain" | "idea" | "warn"; children: React.ReactNode }) {
  const cls = tone === "idea" ? "bg-lavender/60" : tone === "warn" ? "bg-[#fff6dc]" : "bg-canvas";
  return (
    <aside className={`my-6 rounded-2xl ${cls} px-5 py-4`}>
      <p className="flex items-center gap-2 font-sans text-[15px] font-bold"><I aria-hidden="true" size={18} className={tone === "warn" ? "text-[#a15c07]" : "text-teal"} />{title}</p>
      <div className="mt-2">{children}</div>
    </aside>
  );
}

function BlockView({ b }: { b: Block }) {
  switch (b.kind) {
    case "formula": return <p className="my-5 overflow-x-auto rounded-xl bg-canvas px-4 py-4 text-center text-lg"><M t={b.text} /></p>;
    case "worked": return <Callout icon={ListChecks} title="Example"><p><M t={b.text} /></p></Callout>;
    case "figure": return <Figure src={b.src} caption={b.caption} />;
    case "list": return <ul className="my-3 list-disc space-y-1.5 pl-6 marker:text-teal">{b.items.map((x, i) => <li key={i}><M t={x} /></li>)}</ul>;
    case "table": return <DataTable t={b} />;
    case "visual": return (
      <figure className="my-6 rounded-2xl border border-line bg-surface p-4 font-sans">
        <figcaption className="flex items-center gap-2 font-semibold"><BarChart3 aria-hidden="true" size={18} className="text-teal" />{b.title || "Chart"}</figcaption>
        <p className="mt-2 text-[15px] leading-relaxed text-ink/85"><M t={b.text} /></p>
      </figure>);
    case "code": return (
      <figure className="my-6 font-sans">
        <figcaption className="mb-2 flex items-center gap-2 text-sm font-semibold text-muted"><Code2 aria-hidden="true" size={17} className="text-teal" />Listing{b.language ? ` · ${b.language.toUpperCase()}` : ""}</figcaption>
        {b.flow.length > 0 && (
          <ol className="mb-3 flex flex-wrap gap-x-1 gap-y-2 text-[13px]" aria-label="How the code runs">
            {b.flow.map((f, i) => <li key={i} className="flex items-center gap-1"><span className="rounded-full bg-teal-soft px-2.5 py-1 font-semibold text-teal-strong"><span className="mr-1 text-teal">{i + 1}</span>{f}</span>{i < b.flow.length - 1 && <span aria-hidden="true" className="text-muted">→</span>}</li>)}
          </ol>)}
        <pre className="max-h-[26rem] overflow-auto rounded-xl bg-ink p-4 text-[13px] leading-relaxed text-white"><code>{b.code}</code></pre>
        {b.output && <><p className="mt-3 text-sm font-semibold">Result</p><pre className="mt-1 overflow-x-auto rounded-xl border border-line bg-canvas p-3 text-[13px]"><code>{b.output}</code></pre></>}
      </figure>);
    default: {
      const lead = /^([A-Z][A-Za-z ]{2,32}?[.:])\s/.exec(b.text); // a run-in heading such as "Recap." or "Tool step:"
      return lead && lead[1].split(" ").length <= 4
        ? <p className="my-4"><b className="font-sans font-bold text-ink">{lead[1]}</b> <M t={b.text.slice(lead[0].length)} /></p>
        : <p className="my-4"><M t={b.text} /></p>;
    }
  }
}

const textOf = (b: Block) => "text" in b ? b.text : "title" in b && b.title ? b.title : b.kind === "list" ? b.items[0] : b.kind === "code" ? `Listing: ${b.flow[0] ?? b.language}` : b.kind === "figure" ? b.caption : "Part";

function ExampleCard({ e }: { e: Example }) {
  const hard = e.stage === "hard";
  const right = e.key[0];
  return (
    <div className="mt-5 rounded-2xl border border-line bg-surface p-5">
      <p className="flex items-center gap-2 font-sans text-sm font-bold"><Ladder passed={hard ? 3 : 1} />{hard ? "Harder example" : "Simple example"}</p>
      <p className="mt-3 text-[17px]"><M t={e.question} /></p>
      <ol className="mt-3 space-y-1.5 font-sans text-[15px]">
        {e.options.map((o, i) => <li key={i} className="flex gap-3 rounded-lg border border-line px-3 py-2"><span className="font-bold text-muted">{"ABCDEFGH"[i]}</span><M t={o} /></li>)}
      </ol>
      <details className="group mt-4">
        <summary className="inline-flex cursor-pointer list-none items-center gap-2 rounded-full bg-ink px-4 py-2 font-sans text-sm font-semibold text-white [&::-webkit-details-marker]:hidden">
          <span className="group-open:hidden">Try it first, then show the answer</span><span className="hidden group-open:inline">Hide the answer</span></summary>
        <div className="mt-4 border-l-[3px] border-teal pl-4">
          {right !== undefined && <p className="font-sans font-bold text-teal-strong">Answer: {"ABCDEFGH"[right]}. <M t={e.options[right] ?? ""} /></p>}
          {e.solution && <p className="mt-2"><M t={e.solution} /></p>}
          {Object.keys(e.why_wrong).length > 0 && (
            <ul className="mt-3 space-y-1 font-sans text-[15px]">{Object.entries(e.why_wrong).map(([k, v]) => (
              <li key={k}><b>Why not {"ABCDEFGH"[Number(k)]}:</b> <M t={v} /></li>))}</ul>)}
        </div>
      </details>
    </div>
  );
}

/** One unit of the notes: pages break only between items; a heading stays with what follows it. */
type Item = { key: string; node: React.ReactNode; keep?: boolean };

function exampleItems(list: Example[], id: string): Item[] {
  if (!list.length) return [];
  const sorted = [...list].sort((a, b) => (a.stage === b.stage ? 0 : a.stage === "easy" ? -1 : 1));
  return [
    { key: "ex-h", keep: true, node: <><H id={id}>Examples</H><p className="mt-1 text-left font-sans text-[15px] text-muted">{sorted.length > 1 ? "One simple and one harder question, solved." : "A solved question."} Try it before you open the answer.</p></> },
    ...sorted.map((e) => ({ key: `ex-${e.stage}`, node: <Part id={`ex-${e.stage}`} text={snippet(e.question)}><ExampleCard e={e} /></Part> })),
  ];
}

/** Other approved explanations in the same section, for a part a learner marks unclear (never the part itself). */
function solved(e: Example): Alt {
  const k = e.key[0];
  return { title: "A solved question from the course material", icon: ListChecks, body: <>
    <p><M t={e.question} /></p>
    {k !== undefined && <p className="mt-1 font-sans font-bold text-teal-strong">Answer: <M t={e.options[k] ?? ""} /></p>}
    {e.solution && <p className="mt-1"><M t={e.solution} /></p>}</> };
}

function secAlts(sec: PageSection, except: "lead" | "analogy" | "worked" | "case" | "", ex?: Example): Alt[] {
  const out: Alt[] = [];
  if (sec.analogy && except !== "analogy") out.push({ title: "Think of it like this", icon: Lightbulb, body: <p><M t={sec.analogy} /></p> });
  const w = sec.blocks.find((b) => b.kind === "worked") as { text: string } | undefined;
  if (w && except !== "worked") out.push({ title: "Worked through with numbers", icon: ListChecks, body: <p><M t={w.text} /></p> });
  if (ex && out.length < 2) out.push(solved(ex));
  if (sec.case && except !== "case" && out.length < 2) out.push({ title: `In practice · ${sec.case.industry}`, icon: Briefcase, body: <p><M t={`${sec.case.situation} ${sec.case.helps}`} /></p> });
  if (except !== "lead" && out.length < 2) out.push({ title: "In one line", icon: Target, body: <p><M t={sec.big_idea} /></p> });
  return out.slice(0, 2);
}

function pageItems(L: Lesson, examples: Example[]): Item[] {
  const items: Item[] = [];
  const ex = examples.find((e) => e.stage === "easy") ?? examples[0];
  if (L.outcomes?.length) items.push({ key: "outcomes", node: (
    <Callout icon={Target} title="By the end you can">
      <ul className="space-y-1.5">{L.outcomes.map((o) => <li key={o.text}><M t={o.text} /> <span className="font-sans text-sm text-muted">({o.co}, {LEVEL[o.btl]} level)</span></li>)}</ul>
    </Callout>) });
  L.sections!.forEach((sec, i) => {
    items.push({ key: `h${i}`, keep: true, node: <H id={`s-${i}`} n={sec.ref.split(" ")[0]}>{sec.ref.replace(/^\d+\.\d+\s*/, "")}</H> });
    items.push({ key: `${i}-lead`, node: <Part id={`${i}-lead`} text={snippet(sec.big_idea)} alts={secAlts(sec, "lead", ex)}><p className="mt-4 text-[1.14em] leading-relaxed text-ink"><M t={sec.big_idea} /></p></Part> });
    if (sec.analogy) items.push({ key: `${i}-an`, node: <Part id={`${i}-analogy`} text={snippet(sec.analogy)} alts={secAlts(sec, "analogy", ex)}><Callout icon={Lightbulb} title="Think of it like this" tone="idea"><p><M t={sec.analogy} /></p></Callout></Part> });
    sec.blocks.forEach((b, j) => items.push({ key: `${i}-b${j}`, node: <Part id={`${i}-b${j}`} text={snippet(textOf(b))} alts={secAlts(sec, b.kind === "worked" ? "worked" : "", ex)}><BlockView b={b} /></Part> }));
    if (sec.case) items.push({ key: `${i}-case`, node: (
      <Part id={`${i}-case`} text={snippet(sec.case.situation)} alts={secAlts(sec, "case", ex)}>
        <Callout icon={Briefcase} title={`In practice · ${sec.case.industry}${sec.case.illustrative ? " (illustrative)" : ""}`}>
          {sec.case.who && <p className="text-left font-sans text-sm text-muted">{sec.case.who}</p>}
          <ol className="mt-3 grid gap-2 text-left font-sans text-[15px] md:grid-cols-3">
            {([["The situation", sec.case.situation], ["How this helps", sec.case.helps], ["Decision", sec.case.decision]] as const).filter(([, v]) => v).map(([k, v], x) => (
              <li key={k} className="rounded-xl bg-surface p-3"><p className="font-bold text-teal-strong"><span className="mr-1.5 text-muted">{x + 1}</span>{k}</p><p className="mt-1 leading-snug"><M t={v} /></p></li>))}
          </ol>
        </Callout>
      </Part>) });
    if (sec.ask.length) items.push({ key: `${i}-ask`, node: (
      <Part id={`${i}-ask`} text={snippet(sec.ask[0])} alts={secAlts(sec, "", ex)}>
        <p className="mt-6 flex items-center gap-2 font-sans font-bold"><MessageCircleQuestion aria-hidden="true" size={18} className="text-teal" />Questions to ask</p>
        <ul className="mt-2 list-disc space-y-1 pl-6 marker:text-teal">{sec.ask.map((a) => <li key={a}><M t={a} /></li>)}</ul>
      </Part>) });
    if (sec.mistakes.length) items.push({ key: `${i}-mis`, node: (
      <Part id={`${i}-mistakes`} text={snippet(sec.mistakes[0])} alts={secAlts(sec, "", ex)}>
        <Callout icon={TriangleAlert} title="Watch out" tone="warn"><ul className="list-disc space-y-1.5 pl-5">{sec.mistakes.map((m) => <li key={m}><M t={m} /></li>)}</ul></Callout>
      </Part>) });
  });
  return [...items, ...exampleItems(examples, "worked-example")];
}

function flatItems(L: Lesson, examples: Example[]): Item[] {
  const steps = cleanSteps(L.worked_example?.steps ?? []);
  const pool: [string, Alt][] = [];
  if (L.analogy) pool.push(["analogy", { title: "Think of it like this", icon: Lightbulb, body: <p><M t={L.analogy} /></p> }]);
  if (L.explanations?.[0]) pool.push(["lens", { title: L.explanations[0].lens, icon: Repeat, body: <p><M t={L.explanations[0].text} /></p> }]);
  if (steps.length) pool.push(["worked", { title: "Worked through step by step", icon: ListChecks, body: <ol className="list-decimal space-y-1 pl-5">{steps.slice(0, 4).map((s, i) => <li key={i}><M t={s.say} />{s.result && <> → <b><M t={s.result} /></b></>}</li>)}</ol> }]);
  const ex = examples.find((e) => e.stage === "easy") ?? examples[0];
  if (ex) pool.push(["solved", solved(ex)]);
  if (L.what) pool.push(["what", { title: "In one line", icon: Target, body: <p><M t={L.what} /></p> }]);
  const alts = (src: string) => pool.filter(([k]) => k !== src).map(([, a]) => a).slice(0, 2);
  const items: Item[] = [];
  const sec = (title: string, body: React.ReactNode, src = "", id?: string) => {
    const key = id ?? title.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    items.push({ key: `h-${key}`, keep: true, node: <H id={key}>{title}</H> });
    items.push({ key, node: <div className="mt-3"><Part id={key} text={title} alts={alts(src)}>{body}</Part></div> });
  };
  if (L.target) items.push({ key: "target", node: <Callout icon={Target} title="By the end you can"><p><M t={L.target} /></p></Callout> });
  if (L.refresher_of || L.prerequisites?.length) items.push({ key: "refresh", node: <div className="text-left font-sans text-sm text-muted">
    {L.refresher_of && <p>A short refresher from the earlier course {L.refresher_of}</p>}{!!L.prerequisites?.length && <p className="mt-1">Builds on: {L.prerequisites.join("; ")}</p>}</div> });
  if (L.what) sec("What it is", <p className="text-[1.14em] leading-relaxed"><M t={L.what} /></p>, "what");
  if (L.needed_for?.length) sec("Why you need this in this course", <DataTable t={{ title: "", columns: ["Week", "Topic in this course", "What you will use it for"], rows: L.needed_for.map((n) => [n.week, n.topic, n.use]) }} />);
  if (L.explanations?.length) sec("The same idea, several ways", <dl className="space-y-4">{L.explanations.map((e) => <div key={e.lens}><dt className="text-left font-sans font-bold text-teal-strong">{e.lens}</dt><dd className="mt-1"><M t={e.text} /></dd></div>)}</dl>, "lens");
  if (L.key_terms?.length) sec("Key terms", <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">{L.key_terms.map((k) => <div key={k.term} className="border-t border-line pt-2 text-left"><dt className="font-sans font-bold">{k.term}</dt><dd className="mt-0.5 text-[0.94em]"><M t={k.meaning} /></dd></div>)}</dl>);
  if (L.diagrams?.length) sec("The idea in a picture", <>{L.diagrams.map((d) => <Diagram key={d.title} d={d} />)}</>);
  if (L.why) sec("Why it matters", <p><M t={L.why} /></p>);
  if (L.analogy) sec("Think of it like this", <Callout icon={Lightbulb} title="An everyday picture" tone="idea"><p><M t={L.analogy} /></p></Callout>, "analogy");
  if (L.tables?.length) sec("At a glance", <>{L.tables.map((t) => <DataTable key={t.title} t={t} />)}</>);
  if (L.where_used?.length) sec("Where it is used", <ul className="list-disc space-y-1.5 pl-6 marker:text-teal">{L.where_used.map((w) => <li key={w}><M t={w} /></li>)}</ul>);
  if (steps.length) sec("Worked example", (
    <ol className="relative space-y-4 border-l-2 border-teal/40 pl-7">
      {steps.map((st, i) => (
        <li key={i} className="relative">
          <span aria-hidden="true" className="absolute -left-[2.4rem] top-0.5 grid size-6 place-items-center rounded-full bg-teal font-sans text-xs font-bold text-white">{i + 1}</span>
          <p><M t={st.say} /></p>
          {(st.sql || st.calc) && <pre className="mt-2 overflow-x-auto rounded-xl bg-ink p-3 text-left text-[13px] text-white"><code>{st.sql || st.calc}</code></pre>}
          {st.result && <p className="mt-1 font-sans text-[15px]"><b>Result:</b> <M t={st.result} /></p>}
        </li>
      ))}
    </ol>), "worked", "worked-example");
  if (L.mistakes?.length) sec("Common mistakes and how to avoid them", <DataTable t={{ title: "", columns: ["Mistake", "Do this instead"], rows: L.mistakes.map((m) => [m.mistake, m.fix]) }} />);
  if (L.failure_mode && !L.mistakes?.length) sec("Common mistake", <Callout icon={TriangleAlert} title="Watch out" tone="warn"><p><M t={L.failure_mode} /></p></Callout>);
  if (L.industry_task) sec("Industry task", <p><M t={L.industry_task} /></p>);
  if (L.hints?.length) sec("Hints", <ol className="list-decimal space-y-1 pl-6">{L.hints.map((h) => <li key={h}><M t={h} /></li>)}</ol>);
  if (L.independent_application) sec("Try it yourself", <p className="rounded-2xl border-2 border-dashed border-teal/40 p-4"><M t={L.independent_application} /></p>);
  if (L.solution) items.push({ key: "solution", node: <details className="mt-4 rounded-xl border border-line p-3 text-left font-sans"><summary className="cursor-pointer font-semibold">Show solution</summary><p className="mt-2 whitespace-pre-wrap font-book leading-relaxed"><M t={L.solution} /></p></details> });
  items.push(...exampleItems(examples, steps.length ? "examples" : "worked-example"));
  if (L.recap?.length) sec("Remember", <ul className="space-y-2">{L.recap.map((r) => <li key={r} className="flex gap-3"><span aria-hidden="true" className="font-sans font-bold text-teal">✓</span><span><M t={r} /></span></li>)}</ul>);
  if (L.source_refs?.length) items.push({ key: "src", node: <p className="mt-10 border-t border-line pt-3 text-left font-sans text-xs text-muted">Sources: {L.source_refs.map((r) => `${r.source}${r.page ? ` p.${r.page}` : ""}`).join("; ")}</p> });
  return items;
}

/** "On this page" with the learner's pins, beside the notes on wide screens. */
function Contents({ root, marks, menu }: { root: React.RefObject<HTMLElement | null>; marks: Marks; menu?: boolean }) {
  const box = useRef<HTMLDetailsElement>(null);
  const s = useContext(StudyCtx);
  const [heads, setHeads] = useState<{ id: string; text: string }[]>([]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reads the rendered headings once; the parent remounts this per lesson and view
    setHeads([...(root.current?.querySelectorAll<HTMLElement>("[data-toc]") ?? [])].map((h) => ({ id: h.dataset.id ?? h.id, text: h.textContent ?? "" })));
  }, [root]);
  const pins = Object.entries(marks.pins);
  const go = (id: string) => (e: React.MouseEvent) => { e.preventDefault(); box.current?.removeAttribute("open"); s?.jump(id); };
  const list = <>
    <ol className="mt-2 space-y-1.5 border-l border-line">{heads.map((h) => <li key={h.id}><a href={`#${h.id}`} onClick={go(h.id)} className="-ml-px block border-l-2 border-transparent pl-3 leading-snug text-muted hover:border-teal hover:text-ink">{h.text}</a></li>)}</ol>
    {pins.length > 0 && <><p className="mt-5 flex items-center gap-1.5 font-bold"><Pin aria-hidden="true" size={14} />Your pins</p>
      <ul className="mt-2 space-y-1.5">{pins.map(([id, t]) => <li key={id}><a href={`#p-${id}`} onClick={go(`p-${id}`)} className="line-clamp-2 rounded-md bg-marker/40 px-2 py-1 leading-snug hover:bg-marker">{t}</a></li>)}</ul></>}
  </>;
  if (menu) return (
    <details ref={box} className="relative">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 font-semibold hover:border-ink [&::-webkit-details-marker]:hidden">
        <ListChecks aria-hidden="true" size={15} />Contents{pins.length > 0 && <span className="rounded-full bg-marker px-1.5 text-xs">{pins.length} pinned</span>}</summary>
      <nav aria-label="Contents" className="absolute left-0 z-40 mt-2 max-h-[60vh] w-80 overflow-y-auto rounded-2xl border border-line bg-surface p-4 text-sm shadow-xl">{list}</nav>
    </details>
  );
  return (
    <nav aria-label="On this page" className="sticky top-32 hidden max-h-[calc(100vh-9rem)] self-start overflow-y-auto text-sm xl:block">
      <p className="font-bold">On this page</p>{list}
    </nav>
  );
}

const PAD = "px-5 sm:pl-16 sm:pr-10";
const CHROME = 104; // running head, page number and padding inside a page

/** The notes as a book: pages are measured from the real content, two facing pages on wide screens, one on phones, turned like paper. */
/** Fill pages in order; a page breaks only between items, and a heading is carried over with what follows it. */
function layoutPages(kids: HTMLElement[], avail: number, items: Item[]) {
  const out: number[][] = [[]];
  let used = 0;
  for (let i = 0; i < kids.length; i++) {
    const page = out[out.length - 1];
    if (used + kids[i].offsetHeight > avail && page.length) {
      const carry = page.length > 1 && items[page[page.length - 1]]?.keep ? [page.pop()!] : [];
      out.push(carry);
      used = carry.reduce((n, j) => n + kids[j].offsetHeight, 0);
    }
    out[out.length - 1].push(i);
    used += kids[i].offsetHeight;
  }
  const map: Record<string, number> = {};
  out.forEach((pg, p) => pg.forEach((i) => kids[i].querySelectorAll<HTMLElement>("[data-id]").forEach((x) => { map[x.dataset.id!] = p; })));
  return { out, map };
}

function Book({ items, topic, root, goRef, takeFollow }: { items: Item[]; topic: string; root: React.RefObject<HTMLDivElement | null>;
  goRef: React.RefObject<((id: string) => void) | null>; takeFollow: () => string | null }) {
  const outer = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({ w: 0, h: 680 });
  const [pages, setPages] = useState<number[][]>([]);
  const [where, setWhere] = useState<Record<string, number>>({});
  const [at, setAt] = useState(0);
  const [turn, setTurn] = useState<0 | 1 | -1>(0);
  const touch = useRef<number | null>(null);
  const wide = box.w >= 880, per = wide ? 2 : 1;
  useEffect(() => {
    const ro = new ResizeObserver(() => setBox({ w: outer.current?.clientWidth ?? 0, h: Math.min(800, Math.max(440, window.innerHeight - (window.innerWidth >= 640 ? 160 : 250))) }));
    if (outer.current) ro.observe(outer.current);
    return () => ro.disconnect();
  }, []);
  const paginate = useCallback(() => {
    const kids = [...(root.current?.querySelectorAll<HTMLElement>("[data-i]") ?? [])];
    if (!kids.length) return;
    const { out, map } = layoutPages(kids, box.h - CHROME, items);
    setPages(out);
    setWhere(map);
    const f = takeFollow(); // keep a part the learner just marked in view, even when the mark moved it to another page
    if (f && map[f] !== undefined) setAt(map[f]);
  }, [root, box.h, items, takeFollow]);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const ro = new ResizeObserver(paginate); // runs once now, then whenever a mark or explanation changes the content's height
    ro.observe(el);
    void document.fonts?.ready.then(paginate);
    return () => ro.disconnect();
  }, [root, paginate]);
  const last = pages.length - 1;
  const cur = Math.max(0, Math.min(at, last));
  const start = wide ? cur - (cur % 2) : cur;
  const can = { next: start + per <= last, prev: start > 0 };
  const flip = (d: 1 | -1) => {
    if (turn || !(d > 0 ? can.next : can.prev)) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setAt(start + d * per); else setTurn(d);
  };
  const end = () => { setAt(start + turn * per); setTurn(0); };
  useEffect(() => { // bring the page top into view after a turn, below the sticky tabs
    const top = outer.current?.getBoundingClientRect().top ?? 0;
    if (top < 100) window.scrollTo({ top: window.scrollY + top - 120, behavior: "smooth" });
  }, [start]);
  useEffect(() => {
    goRef.current = (id) => { const p = where[id]; if (p !== undefined) { setTurn(0); setAt(p); } };
  }, [where, goRef]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input,textarea,select,[contenteditable]")) return;
      if (e.key === "ArrowRight") flip(1);
      if (e.key === "ArrowLeft") flip(-1);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });
  const sheet = (n: number, side: "l" | "r" | "one") => (
    <div className={`flex h-full flex-col bg-surface ${side === "l" ? "bg-[linear-gradient(to_left,rgb(19_33_60/0.07),transparent_5%)]" : side === "r" ? "bg-[linear-gradient(to_right,rgb(19_33_60/0.07),transparent_5%)]" : ""}`}>
      {n >= 0 && n <= last && <>
        <p className={`truncate pt-5 text-left font-sans text-xs text-muted ${PAD}`}>{topic}</p>
        <div className={`min-h-0 flex-1 overflow-y-auto pb-2 pt-4 ${PAD} [&>*:first-child>*:first-child]:!mt-0`}>{pages[n].map((i) => <div key={items[i].key} className="flow-root">{items[i].node}</div>)}</div>
        <p className="pb-4 text-center font-sans text-xs text-muted tabular">{n + 1}</p>
      </>}
    </div>
  );
  const leaf = (front: React.ReactNode, back: React.ReactNode, cls: string) => (
    <MeasureCtx.Provider value={true}>
      <div inert aria-hidden="true" onAnimationEnd={end} className={`leaf absolute inset-y-0 ${cls}`}>
        <div className="leaf-face">{front}</div><div className="leaf-face leaf-back">{back}</div>
      </div>
    </MeasureCtx.Provider>
  );
  const pageW = wide ? Math.floor(box.w / 2) : box.w;
  return (
    <div ref={outer} className="relative">
      <MeasureCtx.Provider value={true}>
        <div ref={root} inert aria-hidden="true" className="pointer-events-none invisible absolute left-0 top-0" style={{ width: pageW }}>
          <div className={PAD}>{items.map((it, i) => <div key={it.key} data-i={i} className="flow-root">{it.node}</div>)}</div>
        </div>
      </MeasureCtx.Provider>
      {box.w > 0 && pages.length > 0 && <>
        <div style={{ height: box.h }} className={`relative grid overflow-visible rounded-[14px] border border-line bg-surface shadow-[0_2px_4px_rgb(19_33_60/0.05),0_18px_40px_-18px_rgb(19_33_60/0.28)] [perspective:2600px] ${wide ? "grid-cols-2" : ""}`}
          onPointerDown={(e) => { if (e.pointerType !== "mouse") touch.current = e.clientX; }}
          onPointerUp={(e) => { if (touch.current === null) return; const dx = e.clientX - touch.current; touch.current = null; if (Math.abs(dx) > 50) flip(dx < 0 ? 1 : -1); }}>
          {wide ? <>
            <div className="overflow-hidden rounded-l-[14px] border-r border-line">{sheet(turn === -1 ? start - 2 : start, "l")}</div>
            <div className="overflow-hidden rounded-r-[14px]">{sheet(turn === 1 ? start + 3 : start + 1, "r")}</div>
            {turn === 1 && leaf(sheet(start + 1, "r"), sheet(start + 2, "l"), "right-0 w-1/2 origin-left [animation-name:turn-next]")}
            {turn === -1 && leaf(sheet(start, "l"), sheet(start - 1, "r"), "left-0 w-1/2 origin-right [animation-name:turn-prev]")}
          </> : <>
            <div className="overflow-hidden rounded-[14px]">{sheet(turn === 1 ? start + 1 : start, "one")}</div>
            {turn === 1 && leaf(sheet(start, "one"), sheet(-1, "one"), "inset-x-0 origin-left [animation-name:turn-next]")}
            {turn === -1 && leaf(sheet(start - 1, "one"), sheet(-1, "one"), "inset-x-0 origin-left [animation-name:turn-in]")}
          </>}
        </div>
        <div className="mt-4 flex items-center justify-between gap-3 font-sans">
          <button type="button" onClick={() => flip(-1)} disabled={!can.prev} className="inline-flex h-11 items-center gap-1 rounded-full border border-line bg-surface pl-3 pr-4 font-semibold hover:border-ink disabled:opacity-40"><ChevronLeft aria-hidden="true" size={18} />Previous</button>
          <p className="tabular text-sm text-muted" aria-live="polite">{wide && start + 1 <= last ? `Pages ${start + 1}–${start + 2}` : `Page ${start + 1}`} of {pages.length}</p>
          <button type="button" onClick={() => flip(1)} disabled={!can.next} className="inline-flex h-11 items-center gap-1 rounded-full bg-ink pl-4 pr-3 font-semibold text-white hover:bg-ink/90 disabled:opacity-40">Next<ChevronRight aria-hidden="true" size={18} /></button>
        </div>
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-line" aria-hidden="true"><div className="h-full rounded-full bg-teal transition-[width]" style={{ width: `${(Math.min(start + per, pages.length) / pages.length) * 100}%` }} /></div>
      </>}
    </div>
  );
}

const TEXT = "font-book text-[16.5px] leading-[1.72] text-ink/90 text-justify hyphens-auto sm:text-[17px]";

export function LessonView({ lesson, lang = "en", study }: { lesson: Lesson; lang?: string; study?: Study }) {
  const L = lesson;
  const ref = useRef<HTMLDivElement>(null);
  const goRef = useRef<((id: string) => void) | null>(null);
  const follow = useRef<string | null>(null);
  const takeFollow = useCallback(() => { const f = follow.current; follow.current = null; return f; }, []);
  const [shown, setShown] = useState<Record<string, boolean>>({});
  const [view, setView] = useState<"book" | "scroll">(() => (typeof window !== "undefined" && localStorage.getItem("notes-view") === "scroll" ? "scroll" : "book"));
  const examples = study?.examples;
  const items = useMemo(() => {
    const body = L.sections?.length ? pageItems(L, examples ?? []) : flatItems(L, examples ?? []);
    const head: Item[] = [];
    if (L.title && L.title !== study?.topic) head.push({ key: "title", node: <h2 className="text-left font-sans text-[28px] font-bold leading-tight text-ink">{L.title}</h2> });
    if (L.illustrative) head.push({ key: "illus", node: <p className="mt-2 font-sans"><Badge tone="demo">Illustrative numbers</Badge></p> });
    if (L.written_by) body.push({ key: "by", node: <p className="mt-10 text-left font-sans text-xs text-muted">{L.written_by}.</p> });
    return [...head, ...body];
  }, [L, examples, study?.topic]);
  if (!study) return <article lang={lang} className={`max-w-3xl ${TEXT}`}>{items.map((it) => <div key={it.key} className="flow-root">{it.node}</div>)}</article>;
  const ctx: Ctx = {
    ...study, shown,
    onMark: (k, id, t) => { follow.current = `p-${id}`; study.onMark(k, id, t); },
    toggleShown: (id) => { follow.current = `p-${id}`; setShown((s) => ({ ...s, [id]: !s[id] })); },
    jump: (id) => (view === "book" ? goRef.current?.(id) : document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" })),
  };
  const pick = (v: "book" | "scroll") => { setView(v); localStorage.setItem("notes-view", v); };
  return (
    <StudyCtx.Provider value={ctx}>
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 font-sans text-sm">
        <div role="group" aria-label="How to show the notes" className="inline-flex rounded-full border border-line bg-surface p-1">
          {([["book", BookOpen, "Book"], ["scroll", ScrollText, "Scroll"]] as const).map(([v, I, label]) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => pick(v)} className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 font-semibold ${view === v ? "bg-ink text-white" : "text-muted hover:text-ink"}`}><I aria-hidden="true" size={15} />{label}</button>))}
        </div>
        <p className="text-muted"><span className="hidden sm:inline">Point at a paragraph to pin it, or to mark a part you don&apos;t get.</span><span className="sm:hidden">Tap a paragraph to pin it or mark it unclear.</span></p>
        {view === "book" ? <Contents key="menu" root={ref} marks={study.marks} menu /> : <div className="xl:hidden"><Contents key="menu-s" root={ref} marks={study.marks} menu /></div>}
      </div>
      <div lang={lang} className={`${view === "scroll" ? "mx-auto max-w-5xl xl:grid xl:grid-cols-[minmax(0,1fr)_12rem] xl:gap-8" : ""} ${TEXT}`}>
        {view === "book"
          ? <Book items={items} topic={study.topic} root={ref} goRef={goRef} takeFollow={takeFollow} />
          : <article ref={ref} className={`min-w-0 sm:rounded-[20px] sm:border sm:border-line sm:bg-surface sm:py-12 sm:shadow-[0_1px_2px_rgb(19_33_60/0.05),0_12px_32px_-16px_rgb(19_33_60/0.18)] ${PAD}`}>
              {items.map((it) => <div key={it.key} className="flow-root">{it.node}</div>)}</article>}
        {view === "scroll" && <div className="text-left font-sans"><Contents key="rail" root={ref} marks={study.marks} /></div>}
      </div>
    </StudyCtx.Provider>
  );
}

"use client";
import { ArrowRight, Check, Layers, Lightbulb, ShieldAlert, Sparkles, Target } from "lucide-react";
import type { Lesson } from "@/components/lesson-view";

/** Infographics are drawn from material the teacher already approved. Nothing here is generated, so it costs nothing and cannot invent a fact. */
const short = (t: string, n = 80) => {
  const s = t.replace(/\\\(|\\\)|\s+/g, " ").trim();
  if (s.length <= n) return s;
  const cut = s.slice(0, n);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), 30))}…`;
};
const LEVEL = ["", "Remember", "Understand", "Apply", "Analyse", "Evaluate", "Create"];

/** The topic on one screen: the level you will reach, the idea, the path through it, the words, and the traps. */
export function NotesGlance({ lesson }: { lesson: Lesson }) {
  const btl = Math.max(0, ...(lesson.outcomes ?? []).map((o) => o.btl));
  const terms = (lesson.key_terms ?? []).slice(0, 6);
  const steps = (lesson.worked_example?.steps ?? []).slice(0, 5);
  const ideas = (lesson.sections ?? []).map((s) => s.big_idea).filter(Boolean).slice(0, 5);
  const path = steps.length >= 2 ? steps.map((s) => s.say) : ideas;
  const traps = (lesson.mistakes ?? []).slice(0, 3).map((m) => ({ bad: m.mistake, fix: m.fix }))
    .concat(!lesson.mistakes?.length ? (lesson.sections ?? []).flatMap((s) => s.mistakes ?? []).slice(0, 3).map((m) => ({ bad: m, fix: "" })) : []);
  const what = lesson.what ?? lesson.recap?.[0];
  if (!what && !path.length && !terms.length && !traps.length) return null;
  return (
    <section aria-label="This topic at a glance" className="mb-6 overflow-hidden rounded-[28px] border border-line bg-surface">
      <div className="grid gap-px bg-line sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="bg-ink p-5 text-white sm:p-6">
          <p className="flex items-center gap-2 text-sm font-semibold text-marker"><Sparkles aria-hidden="true" size={16} />At a glance</p>
          <p className="mt-2 max-w-2xl text-[18px] font-semibold leading-snug">{what ? short(what, 170) : "The main ideas, the words to know and the traps to avoid."}</p>
        </div>
        <ul className="grid grid-cols-3 gap-px bg-line text-center sm:w-72">
          {[[Target, btl ? LEVEL[btl] : "Learn", "you reach"], [Layers, String(terms.length || path.length || "-"), terms.length ? "key terms" : "steps"],
            [ShieldAlert, String(traps.length || "-"), "traps to avoid"]].map(([I, big, small]) => {
            const Icon = I as typeof Target;
            return (
              <li key={String(small)} className="grid place-items-center bg-surface px-2 py-3">
                <Icon aria-hidden="true" size={18} className="text-teal" />
                <b className="mt-1 text-lg font-bold leading-none">{String(big)}</b>
                <span className="mt-1 text-[11px] text-muted">{String(small)}</span>
              </li>);
          })}
        </ul>
      </div>
      <div className="space-y-5 p-5 sm:p-6">
        {path.length >= 2 && (
          <div>
            <h2 className="text-sm font-bold">{steps.length >= 2 ? "How it goes, step by step" : "The ideas, in order"}</h2>
            <ol className="mt-3 grid gap-3 sm:grid-flow-col sm:auto-cols-fr">
              {path.map((p, i) => (
                <li key={i} className="relative rounded-2xl border border-line bg-canvas p-3 text-sm">
                  <span className="mb-2 grid size-7 place-items-center rounded-full bg-teal text-[13px] font-bold text-white">{i + 1}</span>
                  {short(p, 90)}
                  {i < path.length - 1 && <ArrowRight aria-hidden="true" size={16} className="absolute -right-3.5 top-1/2 z-10 hidden -translate-y-1/2 rounded-full bg-surface text-teal sm:block" />}
                </li>))}
            </ol>
          </div>)}
        {terms.length > 0 && (
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-bold"><Lightbulb aria-hidden="true" size={15} className="text-teal" />Words to know</h2>
            <ul className="mt-2 flex flex-wrap gap-2">
              {terms.map((t) => (
                <li key={t.term}><details className="group rounded-2xl border border-line bg-canvas px-3 py-1.5 open:bg-teal-soft">
                  <summary className="cursor-pointer list-none text-sm font-semibold [&::-webkit-details-marker]:hidden">{t.term}</summary>
                  <p className="mt-1 max-w-xs text-sm text-muted">{short(t.meaning, 140)}</p></details></li>))}
            </ul>
          </div>)}
        {traps.length > 0 && (
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-bold"><ShieldAlert aria-hidden="true" size={15} className="text-amber-700" />Common traps</h2>
            <ul className="mt-2 grid gap-3 sm:grid-cols-3">
              {traps.map((t, i) => (
                <li key={i} className="rounded-2xl border border-line p-3 text-sm">
                  <p className="font-semibold text-amber-800">{short(t.bad, 90)}</p>
                  {t.fix && <p className="mt-1.5 flex gap-1.5 text-muted"><Check aria-hidden="true" size={15} className="mt-0.5 shrink-0 text-teal" />{short(t.fix, 110)}</p>}
                </li>))}
            </ul>
          </div>)}
      </div>
    </section>
  );
}

/** Slides as a journey: every slide a step you can jump to, the ones you have seen ticked. */
export function SlideJourney({ titles, at, seen, go }: { titles: string[]; at: number; seen: number; go: (n: number) => void }) {
  return (
    <nav aria-label="Slides in this topic" className="overflow-x-auto pb-1">
      <ol className="flex min-w-max items-start gap-0">
        {titles.map((t, k) => {
          const done = k < seen && k !== at;
          return (
            <li key={k} className="flex w-28 flex-col items-center text-center">
              <div className="flex w-full items-center">
                <span aria-hidden="true" className={`h-0.5 flex-1 ${k === 0 ? "bg-transparent" : k <= at || k < seen ? "bg-teal" : "bg-line"}`} />
                <button onClick={() => go(k + 1)} aria-current={k === at ? "step" : undefined} aria-label={`Slide ${k + 1}: ${t}`}
                  className={`grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold transition-transform active:scale-90 ${k === at ? "bg-marker text-ink ring-4 ring-marker/40" : done ? "bg-teal text-white" : "bg-line text-muted hover:bg-muted/30"}`}>
                  {done ? <Check aria-hidden="true" size={15} strokeWidth={3} /> : k + 1}</button>
                <span aria-hidden="true" className={`h-0.5 flex-1 ${k === titles.length - 1 ? "bg-transparent" : k < at || k < seen - 1 ? "bg-teal" : "bg-line"}`} />
              </div>
              <span className={`mt-1.5 line-clamp-2 px-1 text-[11px] leading-tight ${k === at ? "font-bold text-ink" : "text-muted"}`}>{t}</span>
            </li>);
        })}
      </ol>
    </nav>
  );
}

const BOX_NAME = ["New / due", "1 day", "3 days", "7 days", "14 days", "30 days"];

/** The deck at a glance: how many cards sit in each review box. Cards climb a box each time you get them. */
export function DeckGlance({ deck }: { deck: { cards: number; boxes: number[]; due: number; learned: number } }) {
  const max = Math.max(1, ...deck.boxes);
  return (
    <figure aria-label="Your deck" className="rounded-3xl border border-line bg-surface p-4">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-bold">Your deck</span>
        <span className="text-sm text-muted"><b className="text-ink tabular">{deck.learned}</b> of {deck.cards} learned · <b className="text-ink tabular">{deck.due}</b> to review now</span>
      </figcaption>
      <ul className="mt-3 flex h-16 items-end gap-2" role="img" aria-label={deck.boxes.map((n, i) => `${n} cards in ${BOX_NAME[i]}`).join(", ")}>
        {deck.boxes.map((n, i) => (
          <li key={i} className="flex h-full flex-1 flex-col items-center justify-end gap-1">
            <span className="text-xs font-bold tabular">{n}</span>
            <span className={`w-full rounded-t-lg transition-[height] duration-500 ${i === 0 ? "bg-marker-strong" : "bg-teal"}`} style={{ height: `${Math.max(n ? 8 : 2, (n / max) * 100)}%`, opacity: i === 0 ? 1 : 0.35 + i * 0.13 }} />
          </li>))}
      </ul>
      <ul aria-hidden="true" className="mt-1 flex gap-2">{BOX_NAME.map((b) => <li key={b} className="flex-1 text-center text-[10px] leading-tight text-muted">{b}</li>)}</ul>
    </figure>
  );
}

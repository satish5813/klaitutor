"use client";
import { useEffect, useMemo, useState } from "react";
import { Briefcase, CircleDot, Lightbulb, ListChecks, TriangleAlert, Workflow } from "lucide-react";
import { call } from "@/lib/api";
import type { El } from "@/lib/slides";
import { SlideCanvas } from "./slide-canvas";
import { Badge, Button, Card, inputCls } from "./ui";
import { DeckGlance, SlideJourney } from "@/components/infographics";
import { M, plain } from "@/components/math";

export type Pos = Record<string, unknown>;
type Props<C> = { content: C; pos: Pos; onPos: (p: Pos) => void };
const num = (v: unknown, d = 0) => (typeof v === "number" ? v : d);

/* ------------------------------------------------------------------ speech */
/** Browser speech synthesis. Never required: when no voice exists for the language, text and manual controls remain. */
export function useSpeech(lang: string) {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [state, setState] = useState<"idle" | "speaking" | "paused">("idle");
  const [rate, setRate] = useState(() => (typeof window === "undefined" ? 1 : Number(localStorage.getItem("speech-rate")) || 1));
  const supported = typeof window !== "undefined" && "speechSynthesis" in window;
  useEffect(() => {
    if (!supported) return;
    const load = () => setVoices(speechSynthesis.getVoices());
    load();
    speechSynthesis.addEventListener("voiceschanged", load);
    return () => { speechSynthesis.removeEventListener("voiceschanged", load); speechSynthesis.cancel(); };
  }, [supported]);
  const voice = voices.find((v) => v.lang.toLowerCase().startsWith(lang === "te" ? "te" : "en"));
  return {
    available: supported && !!voice, rate, setRate, state,
    speak(text: string) {
      if (!supported || !voice) return;
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(plain(text));
      u.voice = voice; u.lang = voice.lang; u.rate = rate;
      u.onend = () => setState("idle");
      speechSynthesis.speak(u); setState("speaking");
    },
    pause() { if (supported) { speechSynthesis.pause(); setState("paused"); } },
    resume() { if (supported) { speechSynthesis.resume(); setState("speaking"); } },
    stop() { if (supported) { speechSynthesis.cancel(); setState("idle"); } },
  };
}

export function SpeechBar({ text, lang }: { text: string; lang: string }) {
  const s = useSpeech(lang);
  if (!s.available) return <p className="text-sm text-muted" role="note">{lang === "te" ? "Telugu voice is not available on this device." : "Voice is not available on this device."} Read the notes below; all controls still work.</p>;
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Narration">
      {s.state === "idle" && <Button size="sm" onClick={() => s.speak(text)}>▶ Listen</Button>}
      {s.state === "speaking" && <Button size="sm" onClick={s.pause}>❚❚ Pause</Button>}
      {s.state === "paused" && <Button size="sm" onClick={s.resume}>▶ Resume</Button>}
      {s.state !== "idle" && <Button size="sm" variant="ghost" onClick={s.stop}>■ Stop</Button>}
      <label className="flex items-center gap-1 text-sm">Speed
        <select className="rounded-lg border border-line bg-white px-1 py-1" value={s.rate} onChange={(e) => s.setRate(Number(e.target.value))}>
          {[0.75, 0.9, 1, 1.25].map((r) => <option key={r} value={r}>{r}×</option>)}
        </select>
      </label>
    </div>
  );
}

/* ------------------------------------------------------------------ slides */
export type SlideItem = { id: string; n: number; title: string; family?: string; elements: El[]; notes: string; tts: string };
/** On a phone a 16:9 slide would shrink its text to 9px, so the same content is shown as a readable card. */
function SlideReading({ s, lang }: { s: SlideItem; lang: string }) {
  const title = s.elements.find((e) => e.role === "title");
  return (
    <div lang={lang} className="rounded-2xl border border-line bg-surface p-5 sm:hidden">
      <h3 className="text-xl font-bold leading-snug"><span className="bg-[linear-gradient(transparent_64%,var(--color-marker)_64%)] [box-decoration-break:clone]"><M t={title?.text ?? s.title} /></span></h3>
      <div className="mt-4 space-y-3 text-[16px] leading-relaxed">
        {s.elements.filter((e) => e !== title && e.role !== "sources").map((e) => {
          if (e.kind === "list") { const L = e.numbered ? "ol" : "ul"; return <L key={e.role} className={`${e.numbered ? "list-decimal" : "list-disc"} space-y-1.5 pl-5 marker:text-teal`}>{e.items?.map((t, k) => <li key={k}><M t={t} /></li>)}</L>; }
          if (e.kind === "table") return <div key={e.role} className="overflow-x-auto"><table className="w-full border-collapse text-sm"><tbody>{e.rows?.map((r, k) => <tr key={k} className={k === 0 ? "border-b-2 border-ink font-bold" : "border-b border-line"}>{r.map((c, j) => <td key={j} className="px-2 py-1.5"><M t={c} /></td>)}</tr>)}</tbody></table></div>;
          // eslint-disable-next-line @next/next/no-img-element -- approved slide media
          if (e.kind === "image") return e.src ? <img key={e.role} src={e.src} alt={e.alt ?? ""} className="mx-auto max-h-64" /> : null;
          return e.mono ? <pre key={e.role} className="overflow-x-auto rounded-xl bg-ink p-3 text-[13px] text-white">{e.text}</pre> : <p key={e.role} className={e.bold ? "font-bold" : ""}><M t={e.text ?? ""} /></p>;
        })}
      </div>
    </div>
  );
}

export function SlidesPlayer({ items, lang, fallback, demo, pos, onPos }: { items: SlideItem[]; lang: string; fallback: boolean; demo?: boolean } & Omit<Props<unknown>, "content">) {
  const i = Math.min(Math.max(num(pos.index, 1), 1), items.length) - 1;
  const s = items[i];
  const go = (n: number) => { const k = Math.min(Math.max(n, 1), items.length); onPos({ index: k, seen: Math.max(num(pos.seen), k) }); };
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.target as HTMLElement).closest("input,textarea,select")) return; if (e.key === "ArrowRight") go(i + 2); if (e.key === "ArrowLeft") go(i); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });
  if (!s) return <p className="text-muted">No approved slides for this concept yet.</p>;
  return (
    <div className="space-y-3">
      {fallback && <p className="text-sm text-muted">Slides are shown in English until the Telugu version is reviewed.</p>}
      <SlideReading s={s} lang={lang} />
      <SlideCanvas elements={s.elements} lang={lang} demo={demo} family={s.family} page={`${i + 1} / ${items.length}`} className="max-sm:hidden shadow-[0_1px_2px_rgb(19_33_60/0.05),0_12px_32px_-16px_rgb(19_33_60/0.18)]" />
      <SlideJourney titles={items.map((x) => x.title)} at={i} seen={Math.max(num(pos.seen), i + 1)} go={go} />
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => go(i)} disabled={i === 0} aria-label="Previous slide">←</Button>
        <span className="text-sm tabular-nums" aria-live="polite">Slide {i + 1} of {items.length}</span>
        <Button size="sm" onClick={() => go(i + 2)} disabled={i === items.length - 1} aria-label="Next slide">→</Button>
        <span className="mx-2 h-5 w-px bg-line" />
        <SpeechBar key={s.id} text={s.tts} lang={lang} />
      </div>
      <details className="rounded-2xl border border-line bg-surface px-5 py-4" open><summary className="cursor-pointer font-semibold">What the teacher would say</summary><p className="mt-2 font-book text-[16px] leading-relaxed">{s.notes}</p></details>
    </div>
  );
}

/* ------------------------------------------------------------------ flashcards */
type Cards = { title: string; cards: { front: string; back: string }[] };
type Deck = { cards: number; boxes: number[]; due: number; learned: number };
export function Flashcards({ content, assetId, offeringId, pos, onPos }: Props<Cards> & { assetId: string; offeringId: string }) {
  const i = num(pos.card) % content.cards.length;
  const [shown, setShown] = useState(false);
  const [msg, setMsg] = useState("");
  const [deck, setDeck] = useState<Deck>();
  const c = content.cards[i];
  useEffect(() => {
    let live = true;
    call<Deck>("GET", `/api/v1/flashcards/state?offering_id=${offeringId}&asset_id=${assetId}`).then((d) => live && setDeck(d), () => {});
    return () => { live = false; };
  }, [offeringId, assetId]);
  const grade = async (g: "again" | "good" | "easy") => {
    const r = await call<{ box: number; due: string; due_now: number[]; deck: Deck }>("POST", "/api/v1/flashcards/review", { offering_id: offeringId, asset_id: assetId, card: i, grade: g });
    setMsg(g === "again" ? "We'll show this one again soon." : `Nice. Next review in ${[0, 1, 3, 7, 14, 30][r.box]} day(s).`);
    setShown(false);
    setDeck(r.deck);
    const next = r.due_now.find((x) => x > i) ?? r.due_now[0] ?? (i + 1) % content.cards.length;
    onPos({ card: next });
  };
  return (
    <div className="max-w-xl space-y-4">
      {deck && <DeckGlance deck={deck} />}
      <div>
        <p className="text-sm text-muted">Card {i + 1} of {content.cards.length}</p>
        <button onClick={() => setShown(!shown)} aria-pressed={shown} className="mt-2 block h-56 w-full [perspective:1000px]">
          <span className="relative block size-full transition-transform duration-500 [transform-style:preserve-3d] motion-reduce:transition-none" style={{ transform: shown ? "rotateY(180deg)" : "none" }}>
            <span className="absolute inset-0 grid place-items-center rounded-3xl bg-ink p-6 text-center text-xl font-semibold text-white shadow-lg [backface-visibility:hidden]">
              <span>{c.front}<span className="mt-3 block text-xs font-normal text-white/60">Tap to flip</span></span></span>
            <span className="absolute inset-0 grid place-items-center rounded-3xl border-2 border-marker-strong bg-marker/30 p-6 text-center text-xl [backface-visibility:hidden] [transform:rotateY(180deg)]"><span>{c.back}</span></span>
          </span>
          <span className="sr-only">{shown ? `Answer: ${c.back}` : "Tap to reveal the answer"}</span>
        </button>
        <div className="mt-3 flex flex-wrap gap-2">
          {!shown ? <Button className="rounded-full" onClick={() => setShown(true)}>Reveal</Button> : <>
            <Button className="rounded-full" onClick={() => grade("again")}>Again</Button><Button className="rounded-full" variant="primary" onClick={() => grade("good")}>Got it</Button><Button className="rounded-full" onClick={() => grade("easy")}>Easy</Button></>}
        </div>
        {msg && <p role="status" className="mt-2 text-sm font-semibold text-teal">{msg}</p>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ SQL row matching */
type Tbl = { name: string; cols: string[]; rows: (string | number)[][] };
type RowSim = { title: string; steps: string[]; data: { left: Tbl; right: Tbl; key: [string, string]; join: "left" | "inner" } };
export function RowMatch({ content, pos, onPos }: Props<RowSim>) {
  const { left, right, key, join } = content.data;
  const lk = left.cols.indexOf(key[0]), rk = right.cols.indexOf(key[1]);
  const matched = (pos.matched as [number, number][]) ?? [];
  const nulls = (pos.nulls as number[]) ?? [];
  const [active, setActive] = useState<number | null>(null);
  const [answer, setAnswer] = useState({ rows: String(pos.rows ?? ""), real: String(pos.real ?? "") });
  const [checked, setChecked] = useState<string>();
  // correct result computed from the activity data itself
  const truth = useMemo(() => {
    const pairs = left.rows.flatMap((l) => right.rows.filter((r) => r[rk] === l[lk]).map((r) => `${l[0]}|${r[0]}`));
    const unmatched = join === "left" ? left.rows.filter((l) => !right.rows.some((r) => r[rk] === l[lk])).map((l) => String(l[0])) : [];
    return { pairs: new Set(pairs), unmatched: new Set(unmatched), rows: pairs.length + unmatched.length, real: pairs.length };
  }, [left, right, lk, rk, join]);
  const toggle = (l: number, r: number) => {
    const has = matched.some(([a, b]) => a === l && b === r);
    onPos({ ...pos, matched: has ? matched.filter(([a, b]) => !(a === l && b === r)) : [...matched, [l, r]] });
  };
  const check = () => {
    const mine = new Set(matched.map(([a, b]) => `${a}|${b}`));
    const okPairs = mine.size === truth.pairs.size && [...truth.pairs].every((p) => mine.has(p));
    const okNull = nulls.length === truth.unmatched.size && nulls.every((n) => truth.unmatched.has(String(n)));
    const okCount = Number(answer.rows) === truth.rows && Number(answer.real) === truth.real;
    onPos({ ...pos, rows: answer.rows, real: answer.real });
    setChecked(okPairs && okNull && okCount ? "ok" : !okPairs ? "Some matches are wrong or missing: compare each order's customer_id with the customer id."
      : !okNull ? (join === "left" ? "In a LEFT JOIN, a customer without orders still appears once with NULL order columns." : "INNER JOIN drops unmatched rows.")
      : "Recount: joined rows include the NULL row, real orders do not.");
  };
  const lid = (l: (string | number)[]) => Number(l[0]);
  return (
    <div className="space-y-4">
      <ol className="list-decimal pl-5 text-sm">{content.steps.map((s) => <li key={s}>{s}</li>)}</ol>
      <div className="grid gap-4 md:grid-cols-2">
        <Card aria-label={left.name}><h3 className="font-mono text-sm font-bold">{left.name}</h3>
          <table className="mt-2 w-full text-sm"><thead><tr>{left.cols.map((c) => <th key={c} className="text-left text-muted">{c}</th>)}<th /></tr></thead><tbody>
            {left.rows.map((l) => (
              <tr key={lid(l)} className={active === lid(l) ? "bg-teal/10" : ""}>
                {l.map((v, j) => <td key={j} className="py-1">{v}</td>)}
                <td className="flex gap-1 py-1"><Button size="sm" variant={active === lid(l) ? "primary" : "secondary"} onClick={() => setActive(active === lid(l) ? null : lid(l))} aria-pressed={active === lid(l)}>Match</Button>
                  <Button size="sm" variant="ghost" aria-pressed={nulls.includes(lid(l))} onClick={() => onPos({ ...pos, nulls: nulls.includes(lid(l)) ? nulls.filter((n) => n !== lid(l)) : [...nulls, lid(l)] })}>{nulls.includes(lid(l)) ? "✓ NULL row" : "No match"}</Button></td>
              </tr>))}
          </tbody></table></Card>
        <Card aria-label={right.name}><h3 className="font-mono text-sm font-bold">{right.name}</h3>
          <table className="mt-2 w-full text-sm"><thead><tr><th className="grid px-2 text-left font-semibold text-muted" style={{ gridTemplateColumns: `repeat(${right.cols.length}, 1fr)` }}>{right.cols.map((c) => <span key={c}>{c}</span>)}</th></tr></thead><tbody>
            {right.rows.map((r) => {
              const on = active !== null && matched.some(([a, b]) => a === active && b === r[0]);
              return <tr key={String(r[0])}><td colSpan={right.cols.length}><button disabled={active === null} onClick={() => active !== null && toggle(active, Number(r[0]))} aria-pressed={on}
                className={`grid w-full rounded-lg border px-2 py-1 text-left ${on ? "border-teal bg-teal/10" : "border-transparent hover:border-line"}`} style={{ gridTemplateColumns: `repeat(${right.cols.length}, 1fr)` }}>{r.map((v, j) => <span key={j}>{v}</span>)}</button></td></tr>;
            })}</tbody></table>
          {active === null && <p className="mt-2 text-xs text-muted">Choose “Match” on a {left.name} row, then tap its {right.name} rows.</p>}
        </Card>
      </div>
      <Card aria-label="Joined result">
        <h3 className="font-bold">Your joined rows</h3>
        <ul className="mt-1 font-mono text-sm">{left.rows.flatMap((l) => [
          ...matched.filter(([a]) => a === lid(l)).map(([a, b]) => <li key={`${a}-${b}`}>{l.join(", ")} | {right.rows.find((r) => r[0] === b)?.join(", ")}</li>),
          ...(nulls.includes(lid(l)) ? [<li key={`${lid(l)}-null`}>{l.join(", ")} | {right.cols.map(() => "NULL").join(", ")}</li>] : [])])}</ul>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-sm">Joined rows<input inputMode="numeric" className={`${inputCls} max-w-24`} value={answer.rows} onChange={(e) => setAnswer({ ...answer, rows: e.target.value })} /></label>
          <label className="text-sm">Real orders<input inputMode="numeric" className={`${inputCls} max-w-24`} value={answer.real} onChange={(e) => setAnswer({ ...answer, real: e.target.value })} /></label>
          <Button variant="primary" onClick={check}>Check</Button>
        </div>
        {checked && <p role="status" className={`mt-2 text-sm ${checked === "ok" ? "text-teal" : "text-st-developing"}`}>{checked === "ok" ? "✓ Correct — every match, the NULL row, and both counts." : checked}</p>}
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ KPI denominator */
type CountT = { title: string; steps?: string[]; rows: { stage: string; numerator: number; denominator: number }[] };
export function CountTable({ content, pos, onPos }: Props<CountT>) {
  const picks = (pos.picks as Record<string, string>) ?? {};
  const [checked, setChecked] = useState(false);
  const options = [...new Set(content.rows.flatMap((r) => [r.numerator, r.denominator]))].sort((a, b) => b - a);
  const rate = (r: CountT["rows"][0]) => (picks[r.stage] ? (r.numerator / Number(picks[r.stage])) * 100 : null);
  const correct = content.rows.every((r) => Number(picks[r.stage]) === r.denominator);
  const weakest = content.rows.reduce((m, r) => (r.numerator / r.denominator < m.numerator / m.denominator ? r : m));
  return (
    <div className="max-w-2xl space-y-3">
      {content.steps && <ol className="list-decimal pl-5 text-sm">{content.steps.map((s) => <li key={s}>{s}</li>)}</ol>}
      <table className="w-full text-sm"><thead className="text-left text-muted"><tr><th>Stage</th><th>People</th><th>Divide by</th><th>Rate</th></tr></thead><tbody>
        {content.rows.map((r) => {
          const ok = Number(picks[r.stage]) === r.denominator;
          return (
            <tr key={r.stage} className="border-t border-line">
              <td className="py-2">{r.stage}</td><td className="tabular-nums">{r.numerator}</td>
              <td><select aria-label={`Denominator for ${r.stage}`} className="rounded-lg border border-line bg-white px-2 py-1" value={picks[r.stage] ?? ""} onChange={(e) => { setChecked(false); onPos({ ...pos, picks: { ...picks, [r.stage]: e.target.value } }); }}>
                <option value="">choose…</option>{options.map((o) => <option key={o} value={o}>{o}</option>)}</select></td>
              <td className="tabular-nums">{rate(r) === null ? "—" : `${rate(r)!.toFixed(1)}%`} {checked && (ok ? <span className="text-teal">✓</span> : <span className="text-st-developing">✗</span>)}</td>
            </tr>);
        })}</tbody></table>
      <Button variant="primary" onClick={() => setChecked(true)}>Check denominators</Button>
      {checked && <p role="status" className={`text-sm ${correct ? "text-teal" : "text-st-developing"}`}>{correct ? `✓ Right denominators. The weakest stage is ${weakest.stage} (${((weakest.numerator / weakest.denominator) * 100).toFixed(1)}%).` : "A stage rate divides by the stage just before it — not the top of the funnel or a later stage."}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------ SVG trace */
type TraceT = { title: string; frames: { cursor: string; emit: string[] }[] };
export function Trace({ content, pos, onPos }: Props<TraceT>) {
  const i = Math.min(num(pos.frame), content.frames.length - 1);
  const rows = content.frames.filter((f) => f.cursor !== "end").map((f) => f.cursor);
  const emitted = content.frames.slice(0, i + 1).flatMap((f) => f.emit);
  const f = content.frames[i];
  return (
    <div className="space-y-3">
      <svg viewBox="0 0 640 220" role="img" aria-label={`Step ${i + 1}: cursor on ${f.cursor}; output so far ${emitted.join(", ") || "none"}`} className="w-full max-w-2xl rounded-xl border border-line bg-white">
        <text x="20" y="28" className="fill-current text-[14px] font-bold">customers (left)</text>
        {rows.map((r, k) => (
          <g key={r}><rect x="20" y={42 + k * 44} width="180" height="34" rx="8" className={r === f.cursor ? "fill-teal/20 stroke-teal" : "fill-white stroke-line"} strokeWidth="2" />
            <text x="34" y={64 + k * 44} className="fill-current text-[14px]">{r}</text></g>))}
        {f.cursor !== "end" && <path d={`M205 ${59 + rows.indexOf(f.cursor) * 44} H 380`} className="stroke-teal" strokeWidth="2" markerEnd="url(#arr)" />}
        <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" className="fill-teal" /></marker></defs>
        <text x="390" y="28" className="fill-current text-[14px] font-bold">result rows</text>
        {emitted.map((e, k) => <g key={e}><rect x="390" y={42 + k * 40} width="220" height="32" rx="8" className={e.includes("NULL") ? "fill-amber-50 stroke-amber-500" : "fill-teal/10 stroke-teal"} /><text x="404" y={63 + k * 40} className="fill-current font-mono text-[13px]">{e}</text></g>)}
      </svg>
      <div className="flex items-center gap-2">
        <Button size="sm" disabled={i === 0} onClick={() => onPos({ frame: i - 1 })}>← Back</Button>
        <span className="text-sm" aria-live="polite">Step {i + 1} of {content.frames.length}</span>
        <Button size="sm" disabled={i === content.frames.length - 1} onClick={() => onPos({ frame: i + 1 })}>Next →</Button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ mind map */
export type MindT = { title: string; center: string; branches: { label: string; children: string[] }[] };
const BRANCH: [RegExp, typeof Lightbulb, string][] = [
  [/what it is$|^idea|definition/i, Lightbulb, "bg-teal-soft text-teal-strong"], [/used for|why|value/i, Briefcase, "bg-lavender text-lavender-strong"],
  [/how/i, Workflow, "bg-[#e6eefc] text-[#1d4ed8]"], [/example/i, ListChecks, "bg-[#e7f5ea] text-[#15803d]"],
  [/avoid|mistake|watch/i, TriangleAlert, "bg-[#fff1cc] text-[#a15c07]"],
];
const branchLook = (label: string, k: number) => BRANCH.find(([r]) => r.test(label)) ?? [CircleDot, CircleDot, ["bg-teal-soft text-teal-strong", "bg-lavender text-lavender-strong", "bg-canvas text-ink"][k % 3]] as const;

function Branch({ b, k, side }: { b: MindT["branches"][number]; k: number; side: "left" | "right" | "stack" }) {
  const [, Icon, tone] = branchLook(b.label, k);
  const link = side === "left" ? "md:after:left-full" : side === "right" ? "md:after:right-full" : "";
  return (
    <li className={`relative rounded-2xl border border-line bg-surface p-4 shadow-[0_1px_2px_rgb(19_33_60/0.05)] ${side !== "stack" ? `md:after:absolute md:after:top-1/2 md:after:h-0.5 md:after:w-6 md:after:bg-teal/40 ${link}` : ""}`}>
      <p className="flex items-center gap-2.5 font-bold"><span className={`grid size-8 shrink-0 place-items-center rounded-full ${tone}`}><Icon aria-hidden="true" size={17} /></span><M t={b.label} /></p>
      {b.children.length > 0 && <ul className="mt-2.5 space-y-1.5 text-[15px] leading-snug">{b.children.map((c) => <li key={c} className="flex gap-2"><span aria-hidden="true" className="mt-[0.55em] size-1.5 shrink-0 rounded-full bg-teal/60" /><span><M t={c} /></span></li>)}</ul>}
    </li>
  );
}

/** The topic in the middle, its branches on both sides (stacked on phones). Each branch has an icon so it reads at a glance. */
export function MindMap({ content }: { content: MindT }) {
  const size = (b: MindT["branches"][number]) => b.label.length + 40 + b.children.join("").length; // ~ height of the card
  const left: MindT["branches"] = [], right: MindT["branches"] = [];
  for (const b of content.branches) (left.reduce((n, x) => n + size(x), 0) <= right.reduce((n, x) => n + size(x), 0) ? left : right).push(b);
  const idx = (b: MindT["branches"][number]) => content.branches.indexOf(b);
  return (
    <figure className="rounded-[20px] border border-line bg-canvas p-4 sm:p-6"
      aria-label={`Mind map of ${content.center}: ${content.branches.map((b) => `${b.label} (${b.children.join(", ")})`).join("; ")}`}>
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_11rem_minmax(0,1fr)] md:items-center md:gap-0">
        <div className="relative z-10 order-first md:order-none md:col-start-2 md:row-start-1 md:before:absolute md:before:right-full md:before:top-1/2 md:before:h-0.5 md:before:w-6 md:before:bg-teal/40 md:after:absolute md:after:left-full md:after:top-1/2 md:after:h-0.5 md:after:w-6 md:after:bg-teal/40">
          <p className="rounded-2xl bg-ink px-4 py-5 text-center text-[17px] font-bold leading-snug text-white shadow-lg"><M t={content.center} /></p>
        </div>
        <ul className="space-y-4 md:hidden">{content.branches.map((b, k) => <Branch key={b.label} b={b} k={k} side="stack" />)}</ul>
        <ul className="hidden space-y-4 md:block md:col-start-1 md:row-start-1 md:border-r-2 md:border-teal/40 md:py-2 md:pr-6 md:[margin-right:1.5rem]">{left.map((b) => <Branch key={b.label} b={b} k={idx(b)} side="left" />)}</ul>
        <ul className="hidden space-y-4 md:block md:col-start-3 md:row-start-1 md:border-l-2 md:border-teal/40 md:py-2 md:pl-6 md:[margin-left:1.5rem]">{right.map((b) => <Branch key={b.label} b={b} k={idx(b)} side="right" />)}</ul>
      </div>
    </figure>
  );
}

/* ------------------------------------------------------------------ stepwise / text formats */
export function Steps({ content, pos, onPos }: Props<{ title: string; steps: string[] }>) {
  const i = Math.min(num(pos.step), content.steps.length - 1);
  return (
    <div className="max-w-2xl">
      <ol className="space-y-2">{content.steps.slice(0, i + 1).map((s, k) => <li key={s} className={`rounded-xl border p-3 ${k === i ? "border-teal bg-teal/5" : "border-line bg-white text-muted"}`}><span className="mr-2 font-mono text-xs">{k + 1}</span>{s}</li>)}</ol>
      <div className="mt-3 flex gap-2"><Button size="sm" disabled={i === 0} onClick={() => onPos({ step: i - 1 })}>← Back</Button><Button size="sm" variant="primary" disabled={i === content.steps.length - 1} onClick={() => onPos({ step: i + 1 })}>Next step</Button></div>
    </div>
  );
}

export function TextActivity({ content, pos, onPos }: Props<{ title: string; text?: string; prompt?: string; questions?: string[] }>) {
  const [draft, setDraft] = useState(String(pos.response ?? ""));
  return (
    <div className="max-w-2xl space-y-3">
      {content.text && <p className="leading-relaxed">{content.text}</p>}
      {content.prompt && <p className="rounded-xl bg-lavender/30 p-3">{content.prompt}</p>}
      {content.questions && <ol className="list-decimal pl-5">{content.questions.map((q) => <li key={q}>{q}</li>)}</ol>}
      {(content.prompt || content.questions) && <>
        <label htmlFor="resp" className="block text-sm font-semibold">Your response (saved for you only; not graded)</label>
        <textarea id="resp" rows={5} className={inputCls} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={() => onPos({ response: draft.slice(0, 2000) })} />
      </>}
    </div>
  );
}

export function AppSim({ content, assetId, offeringId, pos, onPos }: Props<{ title: string; task: string }> & { assetId: string; offeringId: string }) {
  const [q, setQ] = useState(String(pos.query ?? "select c.name\nfrom customers c\n"));
  const [res, setRes] = useState<{ ok: boolean; rows: unknown[][]; matches: boolean | null; error?: string }>();
  const run = async () => { onPos({ query: q.slice(0, 2000) }); setRes(await call("POST", "/api/v1/activities/sql", { offering_id: offeringId, asset_id: assetId, query: q })); };
  return (
    <div className="max-w-2xl space-y-3">
      <p>{content.task}</p>
      <p className="text-sm text-muted">Tables: customers(id, name), orders(id, customer_id, amount). Runs on a throwaway copy; read-only.</p>
      <label htmlFor="sql" className="sr-only">SQL query</label>
      <textarea id="sql" rows={6} spellCheck={false} className={`${inputCls} font-mono text-sm`} value={q} onChange={(e) => setQ(e.target.value)} />
      <Button variant="primary" onClick={run}>Run query</Button>
      {res && (res.ok ? <div><table className="text-sm"><tbody>{res.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="border border-line px-2 font-mono">{String(c)}</td>)}</tr>)}</tbody></table>
        {res.matches !== null && <p role="status" className={`mt-2 text-sm ${res.matches ? "text-teal" : "text-st-developing"}`}>{res.matches ? "✓ That is the retention list." : "Not yet — which customers have no matching order?"}</p>}</div>
        : <p role="alert" className="text-sm text-st-revision">{res.error}</p>)}
    </div>
  );
}

export function Printable({ title, sections }: { title: string; sections: { heading: string; body: React.ReactNode }[] }) {
  return (
    <div className="max-w-3xl">
      <Button className="no-print" onClick={() => window.print()}>Print notes</Button>
      <article className="mt-4 rounded-xl border border-line bg-white p-6 print:border-0">
        <h2 className="text-xl font-bold">{title}</h2>
        {sections.map((s) => <section key={s.heading} className="mt-3"><h3 className="font-semibold">{s.heading}</h3><div className="text-sm">{s.body}</div></section>)}
        <p className="mt-4"><Badge tone="demo">Demo material</Badge></p>
      </article>
    </div>
  );
}

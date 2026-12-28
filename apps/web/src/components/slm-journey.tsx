"use client";
import { useEffect, useState } from "react";
import { BookCheck, Cloud, Cpu, MessagesSquare } from "lucide-react";

// The SLM story on one screen: paid cloud drafting -> teacher-approved material -> training on this Mac -> free local answers.
// Every number comes from the API; the only estimate (what answers would cost at the paid rate) is labelled as one.
export type JourneyData = {
  paid: { rupees?: number; calls: number; by_purpose: { purpose: string; calls: number; rupees?: number }[] };
  local: { calls: number; since?: string | null };
  saved: number;
  notes: number; topics: number; bank: Record<string, number>;
  rows: number; steps: number;
  result?: { run: string; answerable: number; base: number; tuned: number };
};

const GROUP: [RegExp, string][] = [[/^build:write/, "Notes"], [/^build:slides/, "Slides"], [/^bank:/, "Question bank"], [/^build:mindmap/, "Mind maps"], [/^intake:/, "Reading the syllabus"]];
const RS = (n: number, d = 0) => `₹${n.toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d })}`;

function useCount(to: number, ms = 1400, delay = 0) {
  const [v, setV] = useState(0);
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0; const t0 = still ? -Infinity : performance.now() + delay;
    const tick = (t: number) => { const p = Math.min(1, Math.max(0, (t - t0) / ms)); setV(to * (1 - (1 - p) ** 3)); if (p < 1) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to, ms, delay]);
  return v;
}

function N({ to, delay, fmt = (n) => Math.round(n).toLocaleString("en-IN") }: { to: number; delay: number; fmt?: (n: number) => string }) {
  return <span className="tabular">{fmt(useCount(to, 1400, delay))}</span>;
}

const STAGES = [
  { key: "cloud", icon: Cloud, color: "#6d5bd0", soft: "#ece8fd", title: "Cloud AI writes the first draft", tag: "Paid, once" },
  { key: "approve", icon: BookCheck, color: "#1e3a66", soft: "#e9eef7", title: "Teachers check and approve it", tag: "Human review" },
  { key: "train", icon: Cpu, color: "#a15c07", soft: "#fdf1dc", title: "The SLM learns it on this Mac", tag: "₹0" },
  { key: "answer", icon: MessagesSquare, color: "#0f766e", soft: "#e3f3ef", title: "Students ask, the SLM answers", tag: "₹0 per answer" },
] as const;

export function Journey({ d }: { d: JourneyData }) {
  const groups = GROUP.map(([re, name]) => ({ name, rupees: d.paid.by_purpose.filter((p) => re.test(p.purpose)).reduce((a, p) => a + (p.rupees ?? 0), 0) }))
    .filter((g) => g.rupees > 0);
  const paid = d.paid.rupees ?? 0;
  const bank = Object.values(d.bank).reduce((a, b) => a + b, 0);
  const perAnswer = d.local.calls ? d.saved / d.local.calls : 0;
  const [monthly, setMonthly] = useState(20000);
  const body: React.ReactNode[] = [
    <>
      <p className="text-3xl font-bold"><N to={paid} delay={300} fmt={(n) => RS(n)} /></p>
      <p className="text-sm text-muted">{d.paid.calls} calls to turn the syllabus into teaching material</p>
      <ul className="mt-3 space-y-1.5">{groups.map((g, i) => (
        <li key={g.name} className="text-xs">
          <span className="flex justify-between"><span>{g.name}</span><b className="tabular">{RS(g.rupees)}</b></span>
          <span className="mt-0.5 block h-1.5 overflow-hidden rounded-full bg-white"><span className="slmj-grow block h-full rounded-full" style={{ width: `${(100 * g.rupees) / paid}%`, background: "#6d5bd0", animationDelay: `${500 + i * 120}ms` }} /></span>
        </li>))}</ul>
    </>,
    <>
      <p className="text-3xl font-bold"><N to={d.notes} delay={900} /></p>
      <p className="text-sm text-muted">note passages across {d.topics} topics</p>
      <p className="mt-3 text-3xl font-bold"><N to={bank} delay={1100} /></p>
      <p className="text-sm text-muted">questions in the bank{bank ? `: ${Object.entries(d.bank).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${v} ${k === "mcq" ? "MCQ" : k}`).join(", ")}` : ""}</p>
      <p className="mt-3 text-xs text-muted">Nothing reaches a student before a teacher releases it.</p>
    </>,
    <>
      <p className="text-3xl font-bold"><N to={d.rows} delay={1500} /></p>
      <p className="text-sm text-muted">question-and-answer rows built from the approved notes, {d.steps} training steps</p>
      {d.result && <div className="mt-3 space-y-1.5 text-xs">
        <p>Answers backed by the notes, on topics it never trained on:</p>
        {([["Before training", d.result.base, "#94a3b8"], ["After training", d.result.tuned, "#a15c07"]] as const).map(([n, v, c], i) => (
          <span key={n} className="block">
            <span className="flex justify-between"><span>{n}</span><b className="tabular">{Math.round((100 * v) / d.result!.answerable)}%</b></span>
            <span className="mt-0.5 block h-1.5 overflow-hidden rounded-full bg-white"><span className="slmj-grow block h-full rounded-full" style={{ width: `${(100 * v) / d.result!.answerable}%`, background: c, animationDelay: `${1700 + i * 200}ms` }} /></span>
          </span>))}
      </div>}
    </>,
    <>
      <p className="text-3xl font-bold"><N to={d.local.calls} delay={2100} /></p>
      <p className="text-sm text-muted">answers written on this server{d.local.since ? ` since ${d.local.since}` : ""}, for ₹0</p>
      <p className="mt-3 text-3xl font-bold" style={{ color: "#0f766e" }}><N to={d.saved} delay={2300} fmt={(n) => RS(n)} /></p>
      <p className="text-sm text-muted">not spent: what the cloud AI would have charged for them (estimate)</p>
      <p className="mt-3 text-xs text-muted">Questions the notes do not answer go to a teacher. Approved answers join the next training round.</p>
    </>,
  ];

  return (
    <section aria-label="How the SLM saves cost" className="overflow-hidden rounded-3xl border border-line bg-white p-5 sm:p-6">
      <style>{CSS}</style>
      <h2 className="text-xl font-bold">From paid cloud AI to a free model on this server</h2>
      <p className="mt-1 max-w-3xl text-sm text-muted">The cloud AI is paid once to draft the course. Teachers approve it, the small model learns from it here, and then answers students at no cost however many ask.</p>

      <ol className="mt-5 grid gap-3 2xl:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr]">
        {STAGES.map((s, i) => (
          <li key={s.key} className="contents">
            {i > 0 && <span aria-hidden="true" className="slmj-link" style={{ "--a": STAGES[i - 1].color, "--b": s.color, animationDelay: `${i * 600}ms` } as React.CSSProperties}>
              <i style={{ animationDelay: `${i * 600}ms` }} /><i style={{ animationDelay: `${i * 600 + 700}ms` }} /></span>}
            <div className="slmj-card rounded-2xl border p-4 md:grid md:grid-cols-[15rem_minmax(0,1fr)] md:gap-6 2xl:block" style={{ background: s.soft, borderColor: `${s.color}33`, animationDelay: `${i * 600}ms` }}>
              <div><div className="flex items-center gap-2">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-white" style={{ background: s.color }}><s.icon aria-hidden="true" size={18} /></span>
                <span className="whitespace-nowrap rounded-full bg-white px-2 py-0.5 text-xs font-semibold" style={{ color: s.color }}>{s.tag}</span>
              </div>
              <h3 className="mt-3 text-lg font-bold">{s.title}</h3></div>
              <div className="mt-2 md:mt-0 2xl:mt-2">{body[i]}</div>
            </div>
          </li>))}
      </ol>

      <div className="slmj-card mt-5 rounded-2xl bg-canvas p-4" style={{ animationDelay: "2600ms" }}>
        <h3 className="font-bold">What answering costs as use grows</h3>
        <label className="mt-2 flex flex-wrap items-center gap-3 text-sm">
          <span>Student answers a month</span>
          <input type="range" min={1000} max={100000} step={1000} value={monthly} onChange={(e) => setMonthly(+e.target.value)} className="w-56 accent-teal" aria-valuetext={`${monthly.toLocaleString("en-IN")} answers`} />
          <b className="tabular">{monthly.toLocaleString("en-IN")}</b>
        </label>
        <div className="mt-3 space-y-2 text-sm">
          {([["Cloud AI", monthly * perAnswer, "#6d5bd0"], ["Local SLM", 0, "#0f766e"]] as const).map(([n, v, c]) => (
            <div key={n} className="grid grid-cols-[6rem_1fr_6rem] items-center gap-3">
              <span>{n}</span>
              <span className="h-4 overflow-hidden rounded-full bg-white"><span className="block h-full rounded-full transition-[width] duration-500" style={{ width: v ? `${Math.max(2, (100 * v) / (100000 * perAnswer))}%` : "4px", background: c }} /></span>
              <b className="text-right tabular">{RS(v)}</b>
            </div>))}
        </div>
        <p className="mt-2 text-xs text-muted">Estimate: about {RS(perAnswer, 2)} an answer, the average the cloud AI charged per token here, applied to the tokens the local SLM actually used. Local answers need only this server&apos;s electricity.</p>
      </div>
    </section>
  );
}

const CSS = `
.slmj-card { animation: slmj-in .6s cubic-bezier(.2,.7,.2,1) both; }
.slmj-grow { animation: slmj-grow 1s cubic-bezier(.2,.7,.2,1) both; transform-origin: left; }
.slmj-link { position: relative; align-self: center; justify-self: center; width: 4px; height: 28px; border-radius: 4px;
  background: linear-gradient(var(--a), var(--b)); animation: slmj-in .4s both; }
.slmj-link i { position: absolute; left: 50%; width: 10px; height: 10px; margin-left: -5px; border-radius: 50%; background: var(--b);
  box-shadow: 0 0 0 3px #fff; animation: slmj-flow-y 1.4s linear infinite both; }
@media (min-width: 1536px) {
  .slmj-link { width: 40px; height: 4px; background: linear-gradient(90deg, var(--a), var(--b)); }
  .slmj-link i { top: 50%; left: 0; margin: -5px 0 0 -5px; animation-name: slmj-flow-x; }
}
@keyframes slmj-in { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
@keyframes slmj-grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@keyframes slmj-flow-x { from { left: 0; opacity: 0; } 20% { opacity: 1; } 80% { opacity: 1; } to { left: 100%; opacity: 0; } }
@keyframes slmj-flow-y { from { top: 0; opacity: 0; } 20% { opacity: 1; } 80% { opacity: 1; } to { top: 100%; opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .slmj-card, .slmj-grow, .slmj-link, .slmj-link i { animation: none; } }
`;

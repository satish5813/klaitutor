"use client";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Cloud, Cpu, FileStack, MessagesSquare, UserCheck } from "lucide-react";

// The SLM story as one landscape diagram: paid cloud drafting -> notes and questions -> teacher approval -> training on this Mac -> free local answers,
// with a loop from students back to the teacher. Every number comes from the API; the only estimate (cost avoided) is labelled as one.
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
const INT = (n: number) => Math.round(n).toLocaleString("en-IN");

const motion = (cb: () => void) => { const m = window.matchMedia("(prefers-reduced-motion: reduce)"); m.addEventListener("change", cb); return () => m.removeEventListener("change", cb); };
const useStill = () => useSyncExternalStore(motion, () => window.matchMedia("(prefers-reduced-motion: reduce)").matches, () => false);

function useCount(to: number, delay: number) {
  const [v, setV] = useState(0);
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0; const t0 = still ? -Infinity : performance.now() + delay;
    const tick = (t: number) => { const p = Math.min(1, Math.max(0, (t - t0) / 1200)); setV(to * (1 - (1 - p) ** 3)); if (p < 1) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to, delay]);
  return v;
}
function Count({ to, delay, fmt = INT }: { to: number; delay: number; fmt?: (n: number) => string }) {
  return <tspan>{fmt(useCount(to, delay))}</tspan>;
}

const X = [100, 300, 500, 700, 900], Y = 150, R = 50, STEP = 0.55; // node centres, radius, seconds between nodes appearing

export function Journey({ d }: { d: JourneyData }) {
  const still = useStill();
  const paid = d.paid.rupees ?? 0;
  const bank = Object.values(d.bank).reduce((a, b) => a + b, 0);
  const perAnswer = d.local.calls ? d.saved / d.local.calls : 0;
  const [monthly, setMonthly] = useState(20000);
  const spend = GROUP.map(([re, name]) => `${name} ${RS(d.paid.by_purpose.filter((p) => re.test(p.purpose)).reduce((a, p) => a + (p.rupees ?? 0), 0))}`).join(", ");
  const pct = (v: number) => (d.result?.answerable ? `${Math.round((100 * v) / d.result.answerable)}%` : "-");

  const nodes = [
    { icon: Cloud, color: "#6d5bd0", soft: "#ece8fd", tag: "Paid once", title: "Cloud AI drafts", big: <Count to={paid} delay={300} fmt={(n) => RS(n)} />, sub: `${d.paid.calls} calls`, hover: `Paid cloud AI spend: ${spend}` },
    { icon: FileStack, color: "#1e3a66", soft: "#e9eef7", tag: "Course material", title: "Notes + questions", big: <><Count to={d.notes} delay={850} /> + <Count to={bank} delay={850} /></>, sub: "notes · bank questions", hover: `${d.notes} note passages across ${d.topics} topics; ${bank} questions in the bank` },
    { icon: UserCheck, color: "#15803d", soft: "#e4f4e8", tag: "Human check", title: "Teacher approves", big: <><Count to={d.topics} delay={1400} /> topics</>, sub: "nothing goes out unchecked", hover: "Only material a teacher has released reaches students or training" },
    { icon: Cpu, color: "#a15c07", soft: "#fdf1dc", tag: "₹0 · this Mac", title: "SLM learns", big: <tspan>{d.result ? `${pct(d.result.base)} → ${pct(d.result.tuned)}` : <Count to={d.rows} delay={1950} />}</tspan>, sub: `${INT(d.rows)} training rows`, hover: "Answers backed by the notes on topics it never trained on, before and after training" },
    { icon: MessagesSquare, color: "#0f766e", soft: "#e3f3ef", tag: "₹0 per answer", title: "Students ask", big: <Count to={d.local.calls} delay={2500} />, sub: "answers by the local SLM", hover: `Answers written on this server${d.local.since ? ` since ${d.local.since}` : ""}, for ₹0` },
  ];
  const last = nodes.length * STEP + 0.4;

  return (
    <section aria-label="How the SLM saves cost" className="rounded-3xl border border-line bg-white p-5 sm:p-6">
      <style>{CSS}</style>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">From paid cloud AI to a free model on this server</h2>
          <p className="mt-1 text-sm text-muted">Pay once to draft the course. After that, students get answers for ₹0.</p>
        </div>
        <p className="rounded-2xl bg-teal-soft px-4 py-2 text-right"><span className="block text-xs text-muted">Not spent so far (estimate)</span>
          <b className="text-2xl tabular text-teal">{RS(d.saved)}</b></p>
      </div>

      <div className="mt-4 overflow-x-auto">
        <svg viewBox="0 0 1000 430" className="block w-full min-w-[640px]" role="img"
          aria-label={`Cloud AI drafts the course for ${RS(paid)}; ${d.notes} notes and ${bank} questions; a teacher approves; the small model learns on this Mac; ${d.local.calls} student answers for ₹0. New questions go back to the teacher for the next training round.`}>
          <defs>
            {nodes.slice(1).map((n, i) => (
              <linearGradient key={i} id={`slmj-g${i}`} gradientUnits="userSpaceOnUse" x1={X[i] + R} x2={X[i + 1] - R} y1={Y} y2={Y}><stop offset="0" stopColor={nodes[i].color} /><stop offset="1" stopColor={n.color} /></linearGradient>))}
            {nodes.slice(1).map((n, i) => (
              <marker key={i} id={`slmj-h${i}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill={n.color} /></marker>))}
            <marker id="slmj-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#94a3b8" /></marker>
          </defs>

          {nodes.slice(1).map((n, i) => {
            const path = `M${X[i] + R + 8} ${Y}L${X[i + 1] - R - 10} ${Y}`, t0 = (i + 1) * STEP;
            return (
              <g key={`l${i}`}>
                <path id={`slmj-p${i}`} d={path} pathLength={1} className="slmj-draw" style={{ animationDelay: `${t0}s` }}
                  stroke={`url(#slmj-g${i})`} strokeWidth={5} strokeLinecap="round" fill="none" markerEnd={`url(#slmj-h${i})`} />
                {!still && [0, 1, 2].map((k) => (
                  <circle key={k} r={6} fill={nodes[i].color} stroke="#fff" strokeWidth={2} opacity={0}>
                    <animateMotion dur="1.8s" repeatCount="indefinite" begin={`${last + k * 0.6}s`}><mpath href={`#slmj-p${i}`} /></animateMotion>
                    <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.85;1" dur="1.8s" repeatCount="indefinite" begin={`${last + k * 0.6}s`} />
                  </circle>))}
              </g>);
          })}

          {/* loop: new student questions go back to the teacher, then into the next training round */}
          <path id="slmj-loop" d={`M${X[4]} ${Y + R + 100}C${X[4]} 385 ${X[2]} 385 ${X[2]} ${Y + R + 100}`} fill="none" stroke="#94a3b8" strokeWidth={3}
            strokeDasharray="8 8" markerEnd="url(#slmj-head)" className={still ? "" : "slmj-march"} style={{ animationDelay: `${last}s` }} />
          <text x={(X[2] + X[4]) / 2} y={418} textAnchor="middle" className="slmj-sub">Questions the notes don&apos;t cover → teacher → next training round</text>
          {!still && <circle r={5} fill="#0f766e" opacity={0}>
            <animateMotion dur="3s" repeatCount="indefinite" begin={`${last + 0.8}s`}><mpath href="#slmj-loop" /></animateMotion>
            <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.1;0.9;1" dur="3s" repeatCount="indefinite" begin={`${last + 0.8}s`} />
          </circle>}

          {nodes.map((n, i) => (
            <g key={i} className="slmj-pop" style={{ animationDelay: `${i * STEP}s`, transformOrigin: `${X[i]}px ${Y}px` }}>
              <title>{n.hover}</title>
              <rect x={X[i] - 62} y={Y - R - 46} width={124} height={26} rx={13} fill={n.soft} />
              <text x={X[i]} y={Y - R - 28} textAnchor="middle" className="slmj-tag" fill={n.color}>{n.tag}</text>
              <circle cx={X[i]} cy={Y} r={R + 8} fill={n.soft} className={still ? "" : "slmj-pulse"} style={{ animationDelay: `${last + i * 0.4}s`, transformOrigin: `${X[i]}px ${Y}px` }} />
              <circle cx={X[i]} cy={Y} r={R} fill={n.color} />
              <n.icon x={X[i] - 22} y={Y - 22} width={44} height={44} color="#fff" strokeWidth={1.75} aria-hidden="true" />
              <text x={X[i]} y={Y + R + 32} textAnchor="middle" className="slmj-title">{n.title}</text>
              <text x={X[i]} y={Y + R + 62} textAnchor="middle" className="slmj-big" fill={n.color}>{n.big}</text>
              <text x={X[i]} y={Y + R + 84} textAnchor="middle" className="slmj-sub">{n.sub}</text>
            </g>))}
        </svg>
      </div>

      <div className="mt-4 rounded-2xl bg-canvas p-4">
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
.slmj-title { font: 700 21px var(--font-sans, system-ui); fill: #13213c; }
.slmj-big { font: 800 27px var(--font-sans, system-ui); font-variant-numeric: tabular-nums; }
.slmj-sub { font: 400 15px var(--font-sans, system-ui); fill: #566173; }
.slmj-tag { font: 700 14px var(--font-sans, system-ui); }
.slmj-pop { animation: slmj-pop .6s cubic-bezier(.2,.8,.2,1.2) both; }
.slmj-draw { stroke-dasharray: 1; stroke-dashoffset: 1; animation: slmj-draw .6s ease-out forwards; }
.slmj-march { animation: slmj-march 1s linear infinite; }
.slmj-pulse { animation: slmj-pulse 2.4s ease-out infinite; }
@keyframes slmj-pop { from { opacity: 0; transform: scale(.6); } to { opacity: 1; transform: none; } }
@keyframes slmj-draw { to { stroke-dashoffset: 0; } }
@keyframes slmj-march { to { stroke-dashoffset: -16; } }
@keyframes slmj-pulse { 0% { transform: scale(1); opacity: 1; } 70% { transform: scale(1.18); opacity: 0; } 100% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .slmj-pop, .slmj-draw { animation: none; stroke-dashoffset: 0; } }
`;

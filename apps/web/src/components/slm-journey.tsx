"use client";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Cloud, Cpu, FileSearch, FileStack, MessagesSquare, ShieldCheck } from "lucide-react";

// The SLM story as one landscape diagram: paid cloud drafting -> notes and questions -> (next: SLM paper check) -> automatic checks + admin approval
// -> training on this Mac -> free local answers, with a loop from students back to the admin. Numbers come from the API; the 10-course line is
// labelled as an estimate, and the planned SLM paper check is drawn dashed and marked "Next".
export type JourneyData = {
  paper?: { questions: number; checked: number; flagged: number };
  paid: { rupees?: number; calls: number; courses?: number; by_purpose: { purpose: string; calls: number; rupees?: number }[] };
  local: { calls: number; since?: string | null };
  saved: number;
  notes: number; topics: number; bank: Record<string, number>;
  rows: number; steps: number;
  result?: { run: string; answerable: number; base: number; tuned: number };
};

const GROUP: [RegExp, string][] = [[/^build:write/, "Notes"], [/^build:slides/, "Slides"], [/^bank:/, "Question bank"], [/^build:mindmap/, "Mind maps"], [/^intake:/, "Reading the syllabus"]];
const RS = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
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

const X = [90, 262, 434, 606, 778, 950], Y = 140, R = 44, STEP = 0.45; // node centres, radius, seconds between nodes appearing

export function Journey({ d }: { d: JourneyData }) {
  const still = useStill();
  const paid = d.paid.rupees ?? 0, perCourse = paid / Math.max(1, d.paid.courses ?? 1);
  const bank = Object.values(d.bank).reduce((a, b) => a + b, 0);
  const spend = GROUP.map(([re, name]) => `${name} ${RS(d.paid.by_purpose.filter((p) => re.test(p.purpose)).reduce((a, p) => a + (p.rupees ?? 0), 0))}`).join(", ");
  const pct = (v: number) => (d.result?.answerable ? `${Math.round((100 * v) / d.result.answerable)}%` : "-");

  const nodes = [
    { icon: Cloud, color: "#6d5bd0", soft: "#ece8fd", tag: "Paid once", title: ["Cloud AI", "drafts"], big: <Count to={paid} delay={300} fmt={RS} />, sub: `${d.paid.calls} calls`, hover: `Paid cloud AI spend so far: ${spend}` },
    { icon: FileStack, color: "#1e3a66", soft: "#e9eef7", tag: "Course material", title: ["Notes +", "questions"], big: <><Count to={d.notes} delay={750} /> + <Count to={bank} delay={750} /></>, sub: "notes · questions", hover: `${d.notes} note passages across ${d.topics} topics; ${bank} questions in the bank` },
    d.paper?.checked
      ? { icon: FileSearch, color: "#0e7490", soft: "#e0f2f7", tag: "₹0 · no faculty", title: ["SLM checks", "papers"], big: <><Count to={d.paper.checked} delay={1200} /> MCQs</>,
          sub: `${INT(d.paper.flagged)} for admin to see`, next: false,
          hover: `Second opinion on ${INT(d.paper.checked)} of ${INT(d.paper.questions)} single-answer MCQs: the local SLM solves each one twice without the key, and code flags a question when it twice picks another option (${INT(d.paper.flagged)} so far). The admin decides; nothing is blocked or changed. Case and oral questions are not checked this way.` }
      : { icon: FileSearch, color: "#64748b", soft: "#eef1f5", tag: "Next", title: ["SLM checks", "papers"], big: <tspan>Not run</tspan>, sub: "quality, no faculty", next: true,
          hover: "The local SLM solves each MCQ twice without the key and flags disagreements for the admin. It has not been run on this course yet." },
    { icon: ShieldCheck, color: "#15803d", soft: "#e4f4e8", tag: "No faculty needed", title: ["Admin", "approves"], big: <><Count to={bank} delay={1650} /> checked</>, sub: "after auto checks", hover: "Code checks every question (duplicates, answer keys, test blueprints) and blocks release on a failure; an admin approves and publishes. Faculty are not involved." },
    { icon: Cpu, color: "#a15c07", soft: "#fdf1dc", tag: "₹0 · this Mac", title: ["SLM", "learns"], big: <tspan>{d.result ? `${pct(d.result.base)} → ${pct(d.result.tuned)}` : INT(d.rows)}</tspan>, sub: `${INT(d.rows)} rows`, hover: "Answers backed by the notes on topics it never trained on, before and after training" },
    { icon: MessagesSquare, color: "#0f766e", soft: "#e3f3ef", tag: "₹0 per answer", title: ["Students", "ask"], big: <Count to={d.local.calls} delay={2550} />, sub: "answers, ₹0", hover: `Answers written on this server${d.local.since ? ` since ${d.local.since}` : ""}, for ₹0` },
  ];
  const last = nodes.length * STEP + 0.4;
  const costs = [
    { label: "Spent so far: 1 course", value: perCourse, color: "#6d5bd0", note: "actual" },
    { label: "10 courses at the same cost", value: perCourse * 10, color: "#a78bfa", note: "estimate" },
    { label: "Student answers, local SLM", value: 0, color: "#0f766e", note: `${INT(d.local.calls)} so far` },
  ];

  return (
    <section aria-label="How the SLM saves cost" className="rounded-3xl border border-line bg-white p-5 sm:p-6">
      <style>{CSS}</style>
      <h2 className="text-xl font-bold">From paid cloud AI to a free model on this server</h2>
      <p className="mt-1 text-sm text-muted">Pay once to draft a course. Checks and an admin approve it, no faculty needed. After that, students get answers for ₹0.</p>

      <div className="mt-4 overflow-x-auto">
        <svg viewBox="0 0 1040 450" className="block w-full min-w-[560px]" role="img"
          aria-label={`Cloud AI drafts the course for ${RS(paid)}; ${d.notes} notes and ${bank} questions; next, the local SLM will check question papers; automatic checks and an admin approve, with no faculty; the small model learns on this Mac; ${d.local.calls} student answers for ₹0. New questions go to the admin for the next training round.`}>
          <defs>
            {nodes.slice(1).map((n, i) => (
              <linearGradient key={i} id={`slmj-g${i}`} gradientUnits="userSpaceOnUse" x1={X[i] + R} x2={X[i + 1] - R} y1={Y} y2={Y}>
                <stop offset="0" stopColor={nodes[i].color} /><stop offset="1" stopColor={n.color} /></linearGradient>))}
            {nodes.slice(1).map((n, i) => (
              <marker key={i} id={`slmj-h${i}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill={n.color} /></marker>))}
            <marker id="slmj-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#94a3b8" /></marker>
          </defs>

          {nodes.slice(1).map((_, i) => {
            const t0 = (i + 1) * STEP;
            return (
              <g key={`l${i}`}>
                <path id={`slmj-p${i}`} d={`M${X[i] + R + 8} ${Y}L${X[i + 1] - R - 10} ${Y}`} pathLength={1} className="slmj-draw" style={{ animationDelay: `${t0}s` }}
                  stroke={`url(#slmj-g${i})`} strokeWidth={5} strokeLinecap="round" fill="none" markerEnd={`url(#slmj-h${i})`} />
                {!still && [0, 1].map((k) => (
                  <circle key={k} r={5.5} fill={nodes[i].color} stroke="#fff" strokeWidth={2} opacity={0}>
                    <animateMotion dur="1.6s" repeatCount="indefinite" begin={`${last + k * 0.8}s`}><mpath href={`#slmj-p${i}`} /></animateMotion>
                    <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.85;1" dur="1.6s" repeatCount="indefinite" begin={`${last + k * 0.8}s`} />
                  </circle>))}
              </g>);
          })}

          {/* loop: questions the notes don't cover go to the admin, then into the next training round */}
          <path id="slmj-loop" d={`M${X[5]} ${Y + R + 132}C${X[5]} 400 ${X[3]} 400 ${X[3]} ${Y + R + 132}`} fill="none" stroke="#94a3b8" strokeWidth={3}
            strokeDasharray="8 8" markerEnd="url(#slmj-head)" className={still ? "" : "slmj-march"} />
          <text x={(X[3] + X[5]) / 2} y={440} textAnchor="middle" className="slmj-sub">New questions → admin approves → next training</text>
          {!still && <circle r={5} fill="#0f766e" opacity={0}>
            <animateMotion dur="3s" repeatCount="indefinite" begin={`${last + 0.8}s`}><mpath href="#slmj-loop" /></animateMotion>
            <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.1;0.9;1" dur="3s" repeatCount="indefinite" begin={`${last + 0.8}s`} />
          </circle>}

          {nodes.map((n, i) => (
            <g key={i} className="slmj-pop" style={{ animationDelay: `${i * STEP}s`, transformOrigin: `${X[i]}px ${Y}px` }}>
              <title>{n.hover}</title>
              <rect x={X[i] - 78} y={Y - R - 46} width={156} height={28} rx={14} fill={n.soft} />
              <text x={X[i]} y={Y - R - 27} textAnchor="middle" className="slmj-tag" fill={n.color}>{n.tag}</text>
              <circle cx={X[i]} cy={Y} r={R + 8} fill={n.soft} className={still || n.next ? "" : "slmj-pulse"} style={{ animationDelay: `${last + i * 0.4}s`, transformOrigin: `${X[i]}px ${Y}px` }} />
              {n.next
                ? <circle cx={X[i]} cy={Y} r={R} fill="#fff" stroke={n.color} strokeWidth={3} strokeDasharray="7 6" className={still ? "" : "slmj-spin"} style={{ transformOrigin: `${X[i]}px ${Y}px` }} />
                : <circle cx={X[i]} cy={Y} r={R} fill={n.color} />}
              <n.icon x={X[i] - 20} y={Y - 20} width={40} height={40} color={n.next ? n.color : "#fff"} strokeWidth={1.75} aria-hidden="true" />
              <text x={X[i]} y={Y + R + 32} textAnchor="middle" className="slmj-title">{n.title[0]}<tspan x={X[i]} dy={25}>{n.title[1]}</tspan></text>
              <text x={X[i]} y={Y + R + 92} textAnchor="middle" className="slmj-big" fill={n.color}>{n.big}</text>
              <text x={X[i]} y={Y + R + 117} textAnchor="middle" className="slmj-sub">{n.sub}</text>
            </g>))}
        </svg>
      </div>

      <div className="mt-4 rounded-2xl bg-canvas p-4">
        <h3 className="font-bold">Cloud AI cost</h3>
        <div className="mt-3 space-y-2 text-sm">
          {costs.map((c, i) => (
            <div key={c.label} className="grid grid-cols-[minmax(0,13rem)_1fr_7rem] items-center gap-3">
              <span>{c.label}</span>
              <span className="h-4 overflow-hidden rounded-full bg-white">
                <span className="slmj-grow block h-full rounded-full" style={{ width: c.value ? `${(100 * c.value) / (perCourse * 10 || 1)}%` : "4px", background: c.color, animationDelay: `${last + i * 0.25}s` }} /></span>
              <span className="text-right"><b className="tabular">{RS(c.value)}</b> <span className="text-xs text-muted">{c.note}</span></span>
            </div>))}
        </div>
        <p className="mt-2 text-xs text-muted">The cloud AI is paid only to draft a course. Every student answer after that comes from the local SLM on this server.</p>
      </div>
    </section>
  );
}

const CSS = `
.slmj-title { font: 700 22px var(--font-sans, system-ui); fill: #13213c; }
.slmj-big { font: 800 28px var(--font-sans, system-ui); font-variant-numeric: tabular-nums; }
.slmj-sub { font: 400 17px var(--font-sans, system-ui); fill: #566173; }
.slmj-tag { font: 700 15px var(--font-sans, system-ui); }
.slmj-pop { animation: slmj-pop .6s cubic-bezier(.2,.8,.2,1.2) both; }
.slmj-draw { stroke-dasharray: 1; stroke-dashoffset: 1; animation: slmj-draw .5s ease-out forwards; }
.slmj-grow { transform-origin: left; animation: slmj-grow .9s cubic-bezier(.2,.7,.2,1) both; }
.slmj-march { animation: slmj-march 1s linear infinite; }
.slmj-spin { animation: slmj-spin 12s linear infinite; }
.slmj-pulse { animation: slmj-pulse 2.4s ease-out infinite; }
@keyframes slmj-pop { from { opacity: 0; transform: scale(.6); } to { opacity: 1; transform: none; } }
@keyframes slmj-draw { to { stroke-dashoffset: 0; } }
@keyframes slmj-grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@keyframes slmj-march { to { stroke-dashoffset: -16; } }
@keyframes slmj-spin { to { transform: rotate(360deg); } }
@keyframes slmj-pulse { 0% { transform: scale(1); opacity: 1; } 70% { transform: scale(1.18); opacity: 0; } 100% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .slmj-pop, .slmj-draw, .slmj-grow { animation: none; stroke-dashoffset: 0; } }
`;

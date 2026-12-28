"use client";
import { useSyncExternalStore } from "react";
import { BookOpen, ClipboardCheck, Gauge, GitBranch, ListChecks, Lock, MessagesSquare, PenLine, TriangleAlert } from "lucide-react";

// How the SLM is trained, as one landscape diagram. Left: what goes in. Middle: the model's 36 layers, the top ones with small LoRA adapters
// (the only weights that change), the rest frozen. Three kinds of input, drawn three ways: trained into the adapters (solid amber), planned for
// the next run (dashed grey), or only read when answering as a private tutor note (dotted teal; never trained into the model).
export type TrainData = {
  rows: number; faq: number; slips: number; bank: number; learners: number;
  layers: number; rank: number | null; trainedM: number | null; totalM: number | null; pct: number | null;
  lossFrom: number | null; lossTo: number | null;
};

const motion = (cb: () => void) => { const m = window.matchMedia("(prefers-reduced-motion: reduce)"); m.addEventListener("change", cb); return () => m.removeEventListener("change", cb); };
const useStill = () => useSyncExternalStore(motion, () => window.matchMedia("(prefers-reduced-motion: reduce)").matches, () => false);
const INT = (n: number) => n.toLocaleString("en-IN");

const AMBER = "#a15c07", GREY = "#94a3b8", TEAL = "#0f766e";
const TOTAL_LAYERS = 36; // Qwen2.5-3B
const SX = 470, SW = 140, SY = 62, LH = 6, LS = 7.5; // layer stack position and spacing
const OUT = { x: 920, y: 200 }, NOTE = { x: SX, y: 380, w: SW, h: 44 };

export function HowItTrains({ d }: { d: TrainData }) {
  const still = useStill();
  const lit = Math.min(d.layers || 16, TOTAL_LAYERS), litBottom = SY + (lit - 1) * LS + LH;
  const rows = [
    { icon: BookOpen, color: "#1e3a66", title: "Course notes", sub: `${INT(d.rows)} Q&A rows · trained`, kind: "train", hover: "Questions and answers written from the approved notes, in English and Telugu-English, plus refusals when the notes do not cover it" },
    { icon: ClipboardCheck, color: "#15803d", title: "Approved doubt answers", sub: `${INT(d.faq)} so far · trained`, kind: "train", hover: "Answers to student doubts that were approved; never a student's own words" },
    { icon: PenLine, color: "#6d5bd0", title: "Student answers", sub: `slips 3+ made · ${INT(d.slips)} so far`, kind: "train", hover: "Only a mistake that 3 or more students made is used, as one example in the course's own words; no name, id or typed text" },
    { icon: ListChecks, color: "#64748b", title: "Question bank", sub: `${INT(d.bank)} · next run`, kind: "next", hover: "Planned for the next training run; not trained on yet" },
    { icon: Gauge, color: TEAL, title: "Tracking & level", sub: "low or high, per concept", kind: "read", hover: "Each student's level on each concept, worked out by the rule engine (code), never by the SLM" },
    { icon: TriangleAlert, color: TEAL, title: "Weak topics", sub: "where they struggle", kind: "read", hover: "Topics that have been hard for this student, and their recurring slips, worked out by code" },
    { icon: GitBranch, color: TEAL, title: "Prerequisite gaps", sub: "earlier topics to recall", kind: "read", hover: "An earlier topic this one builds on that looks weak, from the course map, worked out by code" },
  ].map((r, i) => ({ ...r, y: 62 + i * 58 }));
  const ends = [SY + 14, SY + 44, SY + 74, litBottom - 6]; // where trained and next-run lines enter the stack
  const path = (r: (typeof rows)[number], i: number) => r.kind === "read"
    ? `M300 ${r.y}C390 ${r.y} 390 ${NOTE.y + NOTE.h / 2} ${NOTE.x - 8} ${NOTE.y + NOTE.h / 2}`
    : `M300 ${r.y}C390 ${r.y} 390 ${ends[i]} ${SX - 8} ${ends[i]}`;

  return (
    <section aria-label="How the SLM is trained" className="rounded-3xl border border-line bg-white p-5 sm:p-6">
      <style>{CSS}</style>
      <h2 className="text-xl font-bold">How the SLM learns, and what it only reads</h2>
      <p className="mt-1 text-sm text-muted">Only small adapter weights on the top layers are trained. A student&apos;s progress and weak spots are never trained into the model: the SLM reads them when it answers, to explain at their level.</p>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted" aria-label="Legend">
        <li className="flex items-center gap-2"><svg width="28" height="6" aria-hidden="true"><line x1="0" y1="3" x2="28" y2="3" stroke={AMBER} strokeWidth="4" /></svg>Trained into the model</li>
        <li className="flex items-center gap-2"><svg width="28" height="6" aria-hidden="true"><line x1="0" y1="3" x2="28" y2="3" stroke={GREY} strokeWidth="3" strokeDasharray="5 4" /></svg>Next training run</li>
        <li className="flex items-center gap-2"><svg width="28" height="6" aria-hidden="true"><line x1="0" y1="3" x2="28" y2="3" stroke={TEAL} strokeWidth="3" strokeDasharray="1 5" strokeLinecap="round" /></svg>Read when answering, never trained</li>
      </ul>

      <div className="mt-3 overflow-x-auto">
        <svg viewBox="0 0 1040 470" className="block w-full min-w-[560px]" role="img"
          aria-label={`Course notes (${d.rows} rows), approved doubt answers and slips made by 3 or more students train small adapters on the top ${lit} of ${TOTAL_LAYERS} layers; ${d.trainedM ?? "a few"} million weights change and the rest stay frozen. The question bank is for the next run. Each student's level, weak topics and prerequisite gaps are worked out by code and only read when answering.`}>
          <defs>
            <marker id="slmt-a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill={AMBER} /></marker>
            <marker id="slmt-g" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill={GREY} /></marker>
            <marker id="slmt-t" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z" fill={TEAL} /></marker>
          </defs>

          {/* inputs */}
          {rows.map((r, i) => (
            <g key={r.title} className="slmt-in" style={{ animationDelay: `${i * 0.12}s` }}>
              <title>{r.hover}</title>
              <circle cx={34} cy={r.y} r={22} fill={r.color} opacity={r.kind === "next" ? 0.55 : 1} />
              <r.icon x={22} y={r.y - 12} width={24} height={24} color="#fff" strokeWidth={2} aria-hidden="true" />
              <text x={66} y={r.y - 3} className="slmt-title">{r.title}</text>
              <text x={66} y={r.y + 17} className="slmt-sub">{r.sub}</text>
            </g>))}

          {/* lines from inputs */}
          {rows.map((r, i) => {
            const c = r.kind === "train" ? AMBER : r.kind === "next" ? GREY : TEAL;
            return (
              <g key={`p${i}`}>
                <path id={`slmt-p${i}`} d={path(r, i)} fill="none" stroke={c} strokeWidth={r.kind === "train" ? 3.5 : 2.5} strokeLinecap="round"
                  strokeDasharray={r.kind === "next" ? "6 6" : r.kind === "read" ? "1 7" : undefined} markerEnd={`url(#slmt-${c === AMBER ? "a" : c === GREY ? "g" : "t"})`}
                  className="slmt-in" style={{ animationDelay: `${0.8 + i * 0.1}s` }} />
                {!still && r.kind !== "next" && (
                  <circle r={5} fill={c} stroke="#fff" strokeWidth={1.5} opacity={0}>
                    <animateMotion dur="2s" repeatCount="indefinite" begin={`${1.6 + i * 0.3}s`}><mpath href={`#slmt-p${i}`} /></animateMotion>
                    <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.85;1" dur="2s" repeatCount="indefinite" begin={`${1.6 + i * 0.3}s`} />
                  </circle>)}
              </g>);
          })}

          {/* the model: top layers with adapters, the rest frozen */}
          <text x={SX + SW / 2} y={SY - 16} textAnchor="middle" className="slmt-title">Qwen2.5 3B · {TOTAL_LAYERS} layers</text>
          {Array.from({ length: TOTAL_LAYERS }, (_, k) => {
            const on = k < lit, y = SY + k * LS;
            return (
              <g key={k}>
                <rect x={SX} y={y} width={SW} height={LH} rx={3} fill={on ? AMBER : "#cbd5e1"} className={on && !still ? "slmt-wave" : ""}
                  style={on ? { animationDelay: `${2 + (lit - k) * 0.08}s` } : undefined} />
                {on && <rect x={SX + SW + 4} y={y} width={16} height={LH} rx={3} fill="#f5c542" />}
              </g>);
          })}
          <g transform={`translate(${SX + SW / 2 - 12} ${litBottom + ((TOTAL_LAYERS - lit) * LS) / 2 - 8})`}><Lock width={24} height={24} color="#64748b" aria-hidden="true" /></g>
          <text x={SX + SW + 28} y={SY + 14} className="slmt-strong" fill={AMBER}>{lit} layers + LoRA adapters{d.rank ? ` (rank ${d.rank})` : ""}</text>
          <text x={SX + SW + 28} y={SY + 36} className="slmt-sub">{d.trainedM != null ? `${d.trainedM}M weights trained (${d.pct}%)` : "small adapters trained"}</text>
          {d.lossFrom != null && <text x={SX + SW + 28} y={SY + 56} className="slmt-sub">test loss {d.lossFrom} → {d.lossTo}</text>}
          <text x={SX + SW + 28} y={litBottom + 46} className="slmt-strong" fill="#475569">{TOTAL_LAYERS - lit} layers frozen</text>
          <text x={SX + SW + 28} y={litBottom + 68} className="slmt-sub">{d.totalM != null && d.trainedM != null ? `${INT(Math.round(d.totalM - d.trainedM))}M weights unchanged` : "base weights unchanged"}</text>

          {/* private tutor note: read when answering */}
          <rect x={NOTE.x} y={NOTE.y} width={NOTE.w} height={NOTE.h} rx={12} fill="#e3f3ef" stroke={TEAL} strokeWidth={1.5} strokeDasharray="1 4" strokeLinecap="round" />
          <text x={NOTE.x + NOTE.w / 2} y={NOTE.y + 19} textAnchor="middle" className="slmt-strong" fill={TEAL}>Private tutor note</text>
          <text x={NOTE.x + NOTE.w / 2} y={NOTE.y + 36} textAnchor="middle" className="slmt-xs">read, not trained</text>

          {/* answer */}
          <path id="slmt-o1" d={`M${SX + SW + 26} ${OUT.y - 10}L${OUT.x - 50} ${OUT.y - 10}`} fill="none" stroke={AMBER} strokeWidth={3.5} markerEnd="url(#slmt-a)" className="slmt-in" style={{ animationDelay: "1.4s" }} />
          <path id="slmt-o2" d={`M${NOTE.x + NOTE.w + 8} ${NOTE.y + NOTE.h / 2}C${OUT.x - 120} ${NOTE.y + NOTE.h / 2} ${OUT.x - 60} ${OUT.y + 60} ${OUT.x - 24} ${OUT.y + 40}`}
            fill="none" stroke={TEAL} strokeWidth={2.5} strokeDasharray="1 7" strokeLinecap="round" markerEnd="url(#slmt-t)" className="slmt-in" style={{ animationDelay: "1.5s" }} />
          {!still && ["slmt-o1", "slmt-o2"].map((id, k) => (
            <circle key={id} r={5} fill={k ? TEAL : AMBER} stroke="#fff" strokeWidth={1.5} opacity={0}>
              <animateMotion dur="1.8s" repeatCount="indefinite" begin={`${2.4 + k * 0.6}s`}><mpath href={`#${id}`} /></animateMotion>
              <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.85;1" dur="1.8s" repeatCount="indefinite" begin={`${2.4 + k * 0.6}s`} />
            </circle>))}
          <g className="slmt-in" style={{ animationDelay: "1.7s" }}>
            <circle cx={OUT.x} cy={OUT.y} r={50} fill="#e3f3ef" className={still ? "" : "slmt-pulse"} style={{ transformOrigin: `${OUT.x}px ${OUT.y}px` }} />
            <circle cx={OUT.x} cy={OUT.y} r={42} fill={TEAL} />
            <MessagesSquare x={OUT.x - 20} y={OUT.y - 20} width={40} height={40} color="#fff" strokeWidth={1.75} aria-hidden="true" />
            <text x={OUT.x} y={OUT.y + 76} textAnchor="middle" className="slmt-title">Answer for</text>
            <text x={OUT.x} y={OUT.y + 98} textAnchor="middle" className="slmt-title">this student</text>
            <text x={OUT.x} y={OUT.y + 120} textAnchor="middle" className="slmt-sub">from the notes,</text>
            <text x={OUT.x} y={OUT.y + 140} textAnchor="middle" className="slmt-sub">at their level</text>
          </g>
        </svg>
      </div>
      <p className="mt-2 text-xs text-muted">Levels, weak topics and prerequisite gaps are worked out by the rule engine, never by the SLM, and only that student&apos;s own tutor sees them. The SLM never marks, chooses the next activity or decides mastery.</p>
    </section>
  );
}

const CSS = `
.slmt-title { font: 700 18px var(--font-sans, system-ui); fill: #13213c; }
.slmt-strong { font: 700 16px var(--font-sans, system-ui); }
.slmt-sub { font: 400 15px var(--font-sans, system-ui); fill: #566173; }
.slmt-xs { font: 400 13px var(--font-sans, system-ui); fill: #566173; }
.slmt-in { animation: slmt-in .5s ease-out both; }
.slmt-wave { animation: slmt-wave 2.2s ease-in-out infinite; }
.slmt-pulse { animation: slmt-pulse 2.4s ease-out infinite; }
@keyframes slmt-in { from { opacity: 0; } to { opacity: 1; } }
@keyframes slmt-wave { 0%, 100% { opacity: 1; } 50% { opacity: .45; } }
@keyframes slmt-pulse { 0% { transform: scale(1); opacity: 1; } 70% { transform: scale(1.18); opacity: 0; } 100% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .slmt-in { animation: none; } }
`;

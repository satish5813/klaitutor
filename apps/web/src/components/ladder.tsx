/** Easy · Medium · Hard as three rungs: filled = passed, outlined amber = where the last practice stopped. */
const STAGES = ["easy", "medium", "hard"] as const;
const NAME = { easy: "Easy", medium: "Medium", hard: "Hard" };

export type TopicState = "not_started" | "opened" | "weak" | "developing" | "strong";

/** Words a learner sees: encouraging, never a verdict about them. */
export const STATE_LABEL: Record<TopicState, string> = {
  not_started: "Not started", opened: "Started", weak: "Practise again", developing: "Medium done", strong: "Hard done",
};

export function ladderText(passed: number, stopped: string | null) {
  if (!passed && !stopped) return "No practice yet";
  if (passed === 3) return "Passed Easy, Medium and Hard";
  return `Passed ${STAGES.slice(0, passed).map((s) => NAME[s]).join(" and ") || "no level yet"}${stopped ? `; stopped at ${NAME[stopped as keyof typeof NAME]}` : ""}`;
}

export function Ladder({ passed = 0, stopped = null, size = "sm", tone = "light" }: { passed?: number; stopped?: string | null; size?: "sm" | "lg"; tone?: "light" | "dark" }) {
  const h = size === "lg" ? [10, 16, 22] : [6, 9, 12];
  const w = size === "lg" ? 10 : 5;
  const off = tone === "dark" ? "bg-white/20" : "bg-line";
  const on = tone === "dark" ? "bg-marker" : "bg-teal";
  return (
    <span role="img" aria-label={ladderText(passed, stopped)} title={ladderText(passed, stopped)} className="inline-flex items-end gap-[3px]">
      {STAGES.map((s, i) => (
        <span key={s} style={{ height: h[i], width: w }}
          className={`rounded-[2px] ${i < passed ? on : stopped === s ? "bg-transparent ring-2 ring-inset ring-marker-strong" : off}`} />
      ))}
    </span>
  );
}

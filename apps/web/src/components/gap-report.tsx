import Link from "next/link";

export type GapReportT = {
  stages: { stage: "easy" | "medium" | "hard"; right: number; total: number }[];
  gaps: { node: string; name: string; missed: number }[];
  verdict: "not_started" | "ready" | "core" | "prerequisites" | "practice";
  message: string;
  stopped_at?: "easy" | "medium" | "hard" | null;
};
const STAGE_LABEL = { easy: "Easy", medium: "Medium", hard: "Hard" } as const;
const TONE: Record<GapReportT["verdict"], string> = {
  ready: "border-teal bg-teal-soft", core: "border-st-developing bg-st-developing/10", prerequisites: "border-lavender-strong bg-lavender",
  practice: "border-st-developing bg-st-developing/10", not_started: "border-line bg-canvas" };

/** The staged result of a topic quiz and the earlier topics to revise. Worked out by fixed rules on the server, never by AI. */
export function GapReport({ r, topicHref }: { r: GapReportT; topicHref?: (node: string) => string }) {
  return (
    <section aria-label="Your result" className={`rounded-2xl border-l-4 p-5 ${TONE[r.verdict]}`}>
      <h3 className="text-lg font-semibold">Your result</h3>
      <ol className="mt-3 grid gap-2 sm:grid-cols-3">
        {r.stages.filter((s) => s.total || r.stopped_at).map((s, i, all) => (
          <li key={s.stage} className={`rounded-xl bg-white p-3 ${r.stopped_at === s.stage ? "ring-2 ring-st-developing" : ""}`}>
            <p className="text-sm text-muted">{STAGE_LABEL[s.stage]}{r.stopped_at === s.stage ? " · stopped here" : ""}</p>
            {s.total ? <>
              <p className="text-xl font-semibold tabular-nums">{s.right} <span className="text-sm font-normal text-muted">of {s.total} right</span></p>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-teal" style={{ width: `${(100 * s.right) / s.total}%` }} /></div>
            </> : <p className="text-sm text-muted">{all.slice(i + 1).some((x) => x.total) ? "No questions at this level for this topic" : "Not reached"}</p>}
          </li>
        ))}
      </ol>
      <p className="mt-4 font-medium">{r.message}</p>
      {r.gaps.length > 0 && (
        <div className="mt-3">
          <p className="text-sm font-semibold">Revise these first</p>
          <ul className="mt-2 space-y-1.5">
            {r.gaps.map((g) => (
              <li key={g.node} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-white px-3 py-2">
                {topicHref ? <Link href={topicHref(g.node)} className="font-semibold text-teal hover:underline">{g.name}</Link> : <span className="font-semibold">{g.name}</span>}
                <span className="text-sm text-muted">Needed by {g.missed} missed harder {g.missed === 1 ? "question" : "questions"}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

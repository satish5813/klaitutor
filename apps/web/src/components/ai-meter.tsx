"use client";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

export type Est = { calls: number; tokens: { input: number; output: number }; ai_mode: string; cost_paise: string | null; note: string };

export const rupees = (paise: string | number | null | undefined) =>
  paise === null || paise === undefined ? "unknown" : `₹${(Number(paise) / 100).toLocaleString("en-IN", { maximumFractionDigits: Number(paise) < 100 ? 4 : 2 })}`;

/** One line shown beside an AI button: what it will cost before you press it. */
export function MeterLine({ est }: { est?: Est }) {
  if (!est) return null;
  return (
    <p className="text-xs text-muted" aria-live="polite">
      <b className="text-ink">Meter:</b> {est.cost_paise === null ? "₹ unknown" : `about ${rupees(est.cost_paise)}`} · {est.calls} call{est.calls === 1 ? "" : "s"} ·
      ~{(est.tokens.input + est.tokens.output).toLocaleString("en-IN")} tokens{est.note && <> · {est.note}</>}
    </p>
  );
}

export function AiMeter({ template, calls = 1 }: { template: string; calls?: number }) {
  const q = useQuery(`meter:${template}:${calls}`, () => call<Est>("POST", "/api/v1/admin/ai/estimate", { template, calls }));
  return <MeterLine est={q.data} />;
}

type Spend = { total_paise: string; calls: number; by: { template: string; calls: number; cost_paise: string; tokens: number }[] };
const ACTION: Record<string, string> = { intake: "Reading the handout", write: "Lessons", slides: "Slides", mindmap: "Mind maps", bank: "Questions",
  doubts: "Student doubts", feedback: "Feedback drafts", review: "Second review", alternatives: "Other explanations", transcribe: "Transcripts" };

/** What AI has cost this course so far, by action. */
export function SpendCard({ courseId }: { courseId: string }) {
  const q = useQuery(`spend:${courseId}`, () => call<Spend>("GET", `/api/v1/courses/${courseId}/ai-spend`));
  if (!q.data) return null;
  return (
    <section aria-label="AI meter" className="rounded-2xl border border-line bg-surface p-4">
      <h2 className="font-bold">AI meter for this course</h2>
      <p className="mt-1 text-2xl font-bold">{rupees(q.data.total_paise)} <span className="text-sm font-normal text-muted">· {q.data.calls} calls so far</span></p>
      {q.data.by.length ? (
        <table className="mt-2 w-full text-sm"><tbody>
          {q.data.by.map((b) => <tr key={b.template} className="border-t border-line"><td className="py-1">{ACTION[b.template] ?? b.template}</td>
            <td className="text-right text-muted">{b.calls} calls · {b.tokens.toLocaleString("en-IN")} tokens</td><td className="pl-3 text-right font-semibold">{rupees(b.cost_paise)}</td></tr>)}
        </tbody></table>
      ) : <p className="text-sm text-muted">No AI used yet.</p>}
    </section>
  );
}

"use client";
import { Badge } from "@/components/ui";
import { ist } from "@/lib/hooks";

export type Criterion = { id: string; text: string; max: number; dimension?: string; task?: string };
export type GradeData = { criteria: { id: string; score: number; max: number; comment: string }[]; annotations: { criterion: string | null; quote: string; comment: string }[];
  feedback: string; total: number; out_of: number; status: string; history: { total: number; previous: number; reason: string; at: string }[]; updated_at: string };
export type RunGroup = { id: string; label: string; visible: boolean; passed: boolean; rows?: unknown[][]; columns?: string[]; expected_rows?: number; got_rows?: number; error?: string; code?: string };
export type RunData = { id: string; task_id: string; status: string; groups: RunGroup[]; remediation: { node: string; id: string; text: string }[]; ms: number; final: boolean; query: string; at: string };
export type Sub = { id: string; revision: number; status: string; text: string; answers: Record<string, string>; files: { id: string; name: string; size: number }[];
  ai_feedback: { advisory: boolean; data: { criteria: { criterion?: string; evidence?: string }[]; missing_steps: string[]; coaching_question: string } | null } | null;
  submitted_at: string | null; updated_at: string; runs: RunData[]; grade: GradeData | null };

export const STATUS_TEXT: Record<string, string> = { not_started: "Not started", draft: "Draft", submitted: "With your teacher", returned: "Returned for revision", graded: "Graded" };

export function GradeView({ g, criteria }: { g: GradeData; criteria: Criterion[] }) {
  const text = (id: string | null) => criteria.find((c) => c.id === id)?.text ?? id;
  return (
    <div className="space-y-3">
      <p className="text-2xl font-bold">{g.total} <span className="text-base font-normal text-muted">/ {g.out_of}</span></p>
      <table className="w-full text-sm"><caption className="sr-only">Marks by criterion</caption>
        <thead><tr className="text-left text-xs text-muted"><th className="py-1">Criterion</th><th>Score</th><th>Comment</th></tr></thead>
        <tbody>{g.criteria.map((c) => <tr key={c.id} className="border-t border-line align-top"><td className="py-2 pr-2">{text(c.id)}</td><td className="whitespace-nowrap pr-2">{c.score} / {c.max}</td><td>{c.comment}</td></tr>)}</tbody>
      </table>
      {g.feedback && <p className="whitespace-pre-wrap rounded-lg bg-canvas p-3 text-sm">{g.feedback}</p>}
      {!!g.annotations.length && <div><p className="text-sm font-semibold">Notes on your work</p><ul className="mt-1 space-y-1 text-sm">{g.annotations.map((a, i) => (
        <li key={i} className="rounded-lg border border-line p-2">{a.quote && <q className="italic">{a.quote}</q>} {a.comment}{a.criterion && <span className="text-xs text-muted"> · {text(a.criterion)}</span>}</li>))}</ul></div>}
      {!!g.history.length && <div className="text-xs text-muted"><p className="font-semibold">Corrections</p>{g.history.map((h, i) => <p key={i}>{ist(h.at)}: {h.previous} → {h.total}. {h.reason}</p>)}</div>}
    </div>
  );
}

export function RunResult({ r, lessonHref }: { r: RunData; lessonHref?: (node: string, method: string) => string }) {
  return (
    <div className="space-y-2" aria-live="polite">
      <p className="text-sm"><Badge tone={r.status === "passed" ? "teal" : "warn"}>{r.status === "passed" ? "All checks passed" : r.status === "timeout" ? "Stopped: took too long" : r.status === "error" ? "Query error" : "Some checks failed"}</Badge>
        <span className="ml-2 text-xs text-muted">{r.ms} ms · {ist(r.at)}</span></p>
      <ul className="space-y-2">{r.groups.map((g) => (
        <li key={g.id} className="rounded-lg border border-line p-2 text-sm">
          <p><span aria-hidden>{g.passed ? "✓" : "✗"}</span> {g.visible ? g.label : `Hidden check: ${g.label}`} — <b>{g.passed ? "passed" : "not yet"}</b></p>
          {g.error && <p className="mt-1 font-mono text-xs text-red-700">{g.error}</p>}
          {g.rows && <div className="mt-1 overflow-x-auto"><table className="text-xs"><thead><tr>{g.columns?.map((c) => <th key={c} className="pr-3 text-left">{c}</th>)}</tr></thead>
            <tbody>{g.rows.map((row, i) => <tr key={i}>{row.map((c, j) => <td key={j} className="pr-3 font-mono">{String(c)}</td>)}</tr>)}</tbody></table>
            {g.expected_rows !== undefined && g.got_rows !== g.expected_rows && <p className="text-xs text-muted">{g.got_rows} row(s); the check expects {g.expected_rows}.</p>}</div>}
        </li>))}</ul>
      {!!r.remediation.length && <div className="rounded-lg bg-canvas p-2 text-sm"><p className="font-semibold">What might help</p>{r.remediation.map((m, i) => (
        <p key={i}>{m.text} {lessonHref && <a className="text-teal underline" href={lessonHref(m.node, m.id)}>Open the {m.id.replace("_", " ")}</a>}</p>))}</div>}
    </div>
  );
}

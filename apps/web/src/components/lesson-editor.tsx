"use client";
import { useState } from "react";
import { Button, Card, Field, inputCls } from "@/components/ui";

type Step = { say?: string; [k: string]: unknown };
type Excerpt = { id: string; source?: string; page?: number | null; text: string };
type Content = Record<string, unknown> & { worked_example?: { steps?: Step[] }; source_excerpts?: Excerpt[] };

const TEXT: [string, string, string?][] = [
  ["what", "What it is", "Required. One or two plain sentences."],
  ["why", "Why it matters"],
  ["target", "Learning target", "Required. What the learner will be able to do."],
  ["analogy", "Analogy"],
  ["failure_mode", "Common mistake"],
  ["industry_task", "Real task"],
  ["independent_application", "Try it yourself"],
  ["solution", "Solution (hidden from learners until they try)"],
];
const LISTS: [string, string][] = [["where_used", "Where it is used"], ["prerequisites", "Builds on"], ["hints", "Hints"], ["recap", "Recap"]];

const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** Section-by-section lesson editor for faculty. Source passages from the course material sit beside the form. */
export function LessonEditor({ content, onSave, onCancel, busy }: { content: Content; onSave: (c: Content) => void; onCancel: () => void; busy?: boolean }) {
  const steps = content.worked_example?.steps ?? [];
  const [f, setF] = useState<Record<string, string>>(() => ({
    title: String(content.title ?? ""),
    ...Object.fromEntries(TEXT.map(([k]) => [k, String(content[k] ?? "")])),
    ...Object.fromEntries(LISTS.map(([k]) => [k, ((content[k] as string[] | undefined) ?? []).join("\n")])),
    steps: steps.map((s) => s.say ?? "").join("\n"),
  }));
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF((p) => ({ ...p, [k]: e.target.value }));
  const richSteps = steps.some((s) => Object.keys(s).some((k) => k !== "say"));
  const save = () => {
    const out: Content = { ...content, title: f.title.trim() };
    for (const [k] of TEXT) out[k] = f[k].trim();
    for (const [k] of LISTS) out[k] = lines(f[k]);
    const bySay = new Map(steps.map((s) => [s.say ?? "", s]));
    out.worked_example = { ...(content.worked_example ?? {}), steps: lines(f.steps).map((say) => bySay.get(say) ?? { say }) };
    if (out.what && out.target) { delete out.skeleton; delete out.reason; }
    onSave(out);
  };
  const excerpts = content.source_excerpts ?? [];
  return (
    <div className="mt-4 flex flex-col gap-4">
      <form className="min-w-0 space-y-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field id="le-title" label="Title"><input id="le-title" className={inputCls} value={f.title} onChange={set("title")} /></Field>
        {TEXT.map(([k, label, hint]) => (
          <Field key={k} id={`le-${k}`} label={label} hint={hint}><textarea id={`le-${k}`} rows={k === "what" || k === "target" ? 3 : 2} className={inputCls} value={f[k]} onChange={set(k)} required={k === "what" || k === "target"} /></Field>
        ))}
        <Field id="le-steps" label="Worked example: one step per line" hint={richSteps ? "Steps that carry SQL or results keep them when their wording is unchanged." : undefined}>
          <textarea id="le-steps" rows={4} className={inputCls} value={f.steps} onChange={set("steps")} />
        </Field>
        {LISTS.map(([k, label]) => (
          <Field key={k} id={`le-${k}`} label={`${label}: one per line`}><textarea id={`le-${k}`} rows={3} className={inputCls} value={f[k]} onChange={set(k)} /></Field>
        ))}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" size="sm" disabled={busy}>Save new version</Button>
          <Button type="button" size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </form>
      <aside aria-label="Source passages" className="order-first min-w-0">
        <Card>
          <h3 className="font-bold">From your course material</h3>
          {excerpts.length ? (
            <ul className="mt-2 max-h-72 space-y-3 overflow-auto text-sm">{excerpts.map((x) => (
              <li key={x.id}><p className="text-xs font-semibold text-muted">{x.source ?? x.id}{x.page ? `, page ${x.page}` : ""}</p><p className="mt-1 whitespace-pre-line">{x.text}</p></li>
            ))}</ul>
          ) : <p className="mt-2 text-sm text-muted">No uploaded page mentions this topic. Upload notes or the SLM page for it, or write from your own material.</p>}
        </Card>
      </aside>
    </div>
  );
}

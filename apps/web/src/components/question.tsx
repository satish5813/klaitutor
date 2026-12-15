"use client";
import { useState } from "react";
import { Button, inputCls } from "@/components/ui";
import { Figure } from "@/components/lesson-view";
import { M } from "@/components/math";

export type QuestionView = { id: string; external_id: string; type: string; stem: { text: string; options?: string[]; schema?: string; language?: string; media?: { src: string; alt?: string }[] }; marks: number; duration_s: number; node?: string; purpose?: string; stage?: "easy" | "medium" | "hard" };
export type Answer = { value: unknown };

/** Renders one question and collects an answer. It never sees keys or solutions. */
export function Question({ q, onSubmit, busy, submitLabel = "Save answer" }: { q: QuestionView; onSubmit: (a: Answer) => void; busy?: boolean; submitLabel?: string }) {
  const [one, setOne] = useState<number>();
  const [many, setMany] = useState<number[]>([]);
  const [text, setText] = useState("");
  const value = q.type === "mcq" ? (one === undefined ? undefined : [one]) : q.type === "multi" ? many : text;
  const empty = value === undefined || (Array.isArray(value) && !value.length) || value === "";
  const id = `q-${q.id}`;
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (!empty) onSubmit({ value }); }} className="space-y-4" aria-labelledby={id}>
      <p id={id} className="whitespace-pre-wrap text-lg font-medium"><M t={q.stem.text} /></p>
      {q.stem.media?.map((m, i) => <Figure key={i} src={m.src} caption={m.alt} />)}
      {q.stem.schema && <p className="rounded-lg bg-canvas px-3 py-2 font-mono text-sm">Tables: {q.stem.schema}</p>}
      {q.stem.options && (
        <fieldset className="space-y-2"><legend className="sr-only">Options</legend>
          {q.stem.options.map((o, i) => (
            <label key={i} className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border-2 px-3 py-2 ${(q.type === "mcq" ? one === i : many.includes(i)) ? "border-teal bg-teal/5" : "border-line bg-white"}`}>
              <input type={q.type === "multi" ? "checkbox" : "radio"} name={id} checked={q.type === "mcq" ? one === i : many.includes(i)}
                onChange={(e) => q.type === "mcq" ? setOne(i) : setMany(e.target.checked ? [...many, i] : many.filter((x) => x !== i))} />
              <span><M t={o} /></span>
            </label>
          ))}
        </fieldset>
      )}
      {q.type === "numeric" && <input aria-label="Your answer" inputMode="decimal" className={`${inputCls} max-w-xs`} value={text} onChange={(e) => setText(e.target.value)} />}
      {(q.type === "coding" || q.type === "short" || q.type === "case") && (
        <textarea aria-label="Your answer" rows={q.type === "coding" ? 6 : 4} spellCheck={q.type !== "coding"} className={`${inputCls} ${q.type === "coding" ? "font-mono text-sm" : ""}`}
          placeholder={q.type === "coding" ? "select …" : ""} value={text} onChange={(e) => setText(e.target.value)} />
      )}
      <Button type="submit" variant="primary" disabled={empty || busy}>{busy ? "Saving…" : submitLabel}</Button>
    </form>
  );
}

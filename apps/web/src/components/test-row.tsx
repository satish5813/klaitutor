import Link from "next/link";
import { Badge, Button } from "@/components/ui";

export type Item = { id: string; ref?: string; title: string; kind: string; controlled: boolean; questions: number; nodes: string[]; duration_min: number | null; max_attempts: number | null;
  used: number; in_progress: string | null; last: number | null; last_id: string | null; awaiting_release: boolean; proctoring?: { mode: string } };

export const KIND: Record<string, string> = { micro: "Micro-check", topic: "Topic quiz", module: "Module quiz", major: "Major test", final: "Final exam" };

/** One test or quiz: what it covers, tries left, last result, and the one button that starts or continues it. */
export function TestRow({ it, name, onStart, busy }: { it: Item; name: (n: string) => string; onStart: (it: Item) => void; busy: boolean }) {
  const left = it.max_attempts === null ? null : it.max_attempts - it.used;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="font-semibold">{it.title} <Badge tone={it.controlled ? "lavender" : "teal"}>{KIND[it.kind] ?? it.kind}</Badge></p>
        <p className="text-xs text-muted">{it.nodes.length > 2 ? `${it.nodes.length} topics` : it.nodes.map(name).join(" · ")} · {it.questions} question{it.questions === 1 ? "" : "s"}
          {it.duration_min ? ` · ${it.duration_min} min` : " · untimed"}{left === null ? " · unlimited tries" : ` · ${left} of ${it.max_attempts} attempt(s) left`}</p>
        {it.last !== null && <p className="text-xs">Last result: <b>{it.last}%</b> {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>review</Link>}</p>}
        {it.awaiting_release && <p className="text-xs">Submitted · results after your teacher releases them {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>view</Link>}</p>}
      </div>
      {it.in_progress ? <Link href={`/exam/${it.in_progress}`} className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong">Continue</Link>
        : left === 0 ? <span className="text-sm text-muted">No attempts left</span>
        : <Button variant={it.controlled ? "secondary" : "primary"} disabled={busy} onClick={() => onStart(it)}>{it.used && !it.controlled ? "Try again" : "Start"}</Button>}
    </li>
  );
}

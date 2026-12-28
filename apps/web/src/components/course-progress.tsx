"use client";
import type { Game } from "@/components/game-ui";
import { STATE_LABEL, type TopicState } from "@/components/ladder";

export type Topic = { node: string; name: string; co: string | null; status: TopicState; passed: number; stopped_at: string | null;
  demo_media?: { videos?: number; pictures?: number } | null };
export type Home = {
  offering: { id: string; title: string }; course: { code: string; title: string }; is_demo: boolean;
  continue: { node: string; name: string; week: string; format: string; status: TopicState } | null;
  next: (Topic & { week: string }) | null;
  weeks: { id: string; name: string; module: string; topics: Topic[] }[];
  counts: Record<TopicState | "total", number>; due: number;
  activity?: { streak: number; week: { date: string; answers: number }[] };
  game?: Game;
};

/** Progress colours: one teal family for levels passed, the marker yellow for "practise again", neutral for not yet. */
export const SEG: { k: TopicState; color: string }[] = [
  { k: "strong", color: "#0f766e" }, { k: "developing", color: "#6fb8ab" }, { k: "weak", color: "#f5c542" },
  { k: "opened", color: "#c5d0cc" }, { k: "not_started", color: "#e7ecea" },
];

export function ProgressCard({ h }: { h: Home }) {
  const total = h.counts.total || 1;
  return (
    <section aria-labelledby="prog-title" className="rounded-3xl border border-line bg-surface p-5">
      <h2 id="prog-title" className="font-bold">Your progress</h2>
      <p className="mt-0.5 text-sm text-muted"><span className="tabular font-semibold text-ink">{h.counts.strong + h.counts.developing}</span> of {h.counts.total} topics past Medium</p>
      <div className="mt-4 flex h-3 gap-[2px] overflow-hidden rounded-full" role="img"
        aria-label={SEG.map((s) => `${h.counts[s.k]} ${STATE_LABEL[s.k].toLowerCase()}`).join(", ")}>
        {SEG.filter((s) => h.counts[s.k]).map((s) => <span key={s.k} title={`${STATE_LABEL[s.k]}: ${h.counts[s.k]}`} style={{ width: `${(h.counts[s.k] * 100) / total}%`, background: s.color }} />)}
      </div>
      <ul className="mt-4 space-y-2 text-sm">
        {SEG.map((s) => (
          <li key={s.k} className="flex items-center gap-2">
            <span aria-hidden="true" className="size-2.5 rounded-full" style={{ background: s.color }} />
            <span className="flex-1">{STATE_LABEL[s.k]}</span>
            <span className="tabular font-semibold">{h.counts[s.k]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}


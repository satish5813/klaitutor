"use client";
import { Award, Flame, Lock, Rocket, Target, Trophy, Zap } from "lucide-react";
import type { ComponentType } from "react";

export type Game = {
  level: number; name: string; xp: number; from: number; next_at: number | null; percent: number;
  quest: { goal: number; done: number; complete: boolean };
  badges: { key: string; name: string; how: string; earned: boolean; progress: number; need: number }[];
};

const ICON: Record<string, ComponentType<{ size?: number; "aria-hidden"?: boolean | "true" }>> = {
  first_answer: Zap, ten_right: Zap, fifty_right: Zap, first_step: Rocket, five_steps: Rocket, topic_hard: Trophy,
  week_done: Award, streak_3: Flame, streak_7: Flame, quiz_done: Target,
};

/** Level and XP on the navy hero: the number, the name, and how far to the next level. */
export function LevelBar({ g }: { g: Game }) {
  return (
    <div className="w-full max-w-xs">
      <p className="flex items-baseline justify-between gap-3 text-sm">
        <span className="font-bold"><span className="mr-1.5 rounded-md bg-marker px-1.5 py-0.5 text-xs font-bold text-ink">LVL {g.level}</span>{g.name}</span>
        <span className="tabular text-white/70">{g.xp} XP</span>
      </p>
      <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-white/15" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={g.percent}
        aria-label={g.next_at === null ? "Top level reached" : `${g.next_at - g.xp} XP to the next level`}>
        <span className="block h-full rounded-full bg-marker motion-safe:transition-[width] motion-safe:duration-700" style={{ width: `${g.percent}%` }} />
      </div>
      <p className="mt-1 text-xs text-white/60">{g.next_at === null ? "Top level. Keep the streak going." : `${g.next_at - g.xp} XP to level ${g.level + 1}`}</p>
    </div>
  );
}

/** Today's quest: a few answers, a bar, and a tick when it is done. */
export function DailyQuest({ g }: { g: Game }) {
  const q = g.quest;
  return (
    <section aria-label="Today's quest" className={`rounded-3xl border p-5 ${q.complete ? "border-teal/40 bg-teal-soft" : "border-line bg-surface"}`}>
      <p className="flex items-center gap-2 font-bold"><Target aria-hidden="true" size={18} className="text-teal" />Today&apos;s quest</p>
      <p className="mt-1 text-sm text-muted">{q.complete ? "Done for today. Anything more is a bonus." : `Answer ${q.goal} questions in practice or a quiz.`}</p>
      <div className="mt-3 flex gap-1.5" role="progressbar" aria-valuemin={0} aria-valuemax={q.goal} aria-valuenow={q.done} aria-label={`${q.done} of ${q.goal} answered today`}>
        {Array.from({ length: q.goal }, (_, i) => <span key={i} className={`h-2.5 flex-1 rounded-full ${i < q.done ? "bg-teal" : "bg-line"}`} />)}
      </div>
      <p className="mt-1.5 text-xs font-semibold tabular text-muted">{q.done}/{q.goal}</p>
    </section>
  );
}

/** Every badge, earned ones lit and the rest showing how far you are. Facts about what you did, nothing else. */
export function Badges({ g }: { g: Game }) {
  const got = g.badges.filter((b) => b.earned).length;
  return (
    <section aria-label="Badges" className="rounded-3xl border border-line bg-surface p-5">
      <h2 className="flex items-center justify-between gap-2 font-bold"><span className="flex items-center gap-2"><Award aria-hidden="true" size={18} className="text-teal" />Badges</span>
        <span className="text-sm font-normal text-muted tabular">{got} of {g.badges.length}</span></h2>
      <ul className="mt-3 grid grid-cols-5 gap-2 sm:grid-cols-5 lg:grid-cols-5">
        {g.badges.map((b) => {
          const I = ICON[b.key] ?? Award;
          return (
            <li key={b.key} className="group relative">
              <span tabIndex={0} aria-label={`${b.name}: ${b.earned ? "earned" : `${b.progress} of ${b.need}`}. ${b.how}`}
                className={`grid aspect-square place-items-center rounded-2xl ${b.earned ? "bg-ink text-marker shadow-sm" : "bg-canvas text-muted/60"}`}>
                {b.earned ? <I aria-hidden="true" size={22} /> : <Lock aria-hidden="true" size={16} />}
              </span>
              <span role="tooltip" className="pointer-events-none absolute -top-2 left-1/2 z-20 hidden w-40 -translate-x-1/2 -translate-y-full rounded-xl bg-ink p-2 text-center text-xs text-white shadow-lg group-focus-within:block group-hover:block">
                <b className="block">{b.name}</b>{b.how}{!b.earned && b.need > 1 && <span className="block text-marker tabular">{b.progress}/{b.need}</span>}</span>
            </li>);
        })}
      </ul>
    </section>
  );
}

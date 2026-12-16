import type { ReactNode } from "react";
import { Check, Flame } from "lucide-react";

/** The navy band that opens every student page: what this page is, one line on it, a figure on the right, controls below. */
export function StudentHero({ kicker, title, lead, aside, children }: { kicker?: string; title: string; lead?: ReactNode; aside?: ReactNode; children?: ReactNode }) {
  return (
    <header className="relative mb-6 overflow-hidden rounded-[28px] bg-ink text-white">
      <div aria-hidden="true" className="pointer-events-none absolute -right-16 -top-20 size-72 rounded-full bg-[radial-gradient(circle,rgb(255_224_138/.2),transparent_65%)]" />
      <div className="relative grid grid-cols-[minmax(0,1fr)] items-center gap-5 p-5 sm:p-8 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0">
          {kicker && <p className="text-sm font-semibold text-white/70">{kicker}</p>}
          <h1 className="mt-1 text-[28px] font-bold leading-tight tracking-tight sm:text-[34px]">{title}</h1>
          {lead && <p className="mt-2 max-w-2xl text-[15px] text-white/75">{lead}</p>}
        </div>
        {aside && <div className="flex min-w-0 flex-wrap items-center gap-x-6 gap-y-4">{aside}</div>}
      </div>
      {children && <div className="relative border-t border-white/10 px-5 py-3 sm:px-8">{children}</div>}
    </header>
  );
}

const DAY = ["S", "M", "T", "W", "T", "F", "S"];

/** Days in a row with practice, and this week's days. From real answers only. */
export function Streak({ streak, week }: { streak: number; week: { date: string; answers: number }[] }) {
  return (
    <div>
      <p className="flex items-center gap-1.5 font-bold"><Flame aria-hidden="true" size={18} className={streak ? "text-marker" : "text-white/40"} />
        {streak ? `${streak}-day streak` : "Start a streak today"}</p>
      <ol aria-label="Days you practised this week" className="mt-2 flex gap-1">
        {week.map((d, i) => (
          <li key={d.date} className="flex flex-col items-center gap-1 text-[11px] text-white/60">
            <span aria-label={`${d.date}: ${d.answers} answers`}
              className={`grid size-6 place-items-center rounded-full ${d.answers ? "bg-marker text-ink" : "bg-white/10"} ${i === week.length - 1 ? "ring-2 ring-white/50" : ""}`}>
              {d.answers ? <Check aria-hidden="true" size={13} strokeWidth={3} /> : null}</span>
            {DAY[new Date(`${d.date}T00:00:00`).getDay()]}
          </li>))}
      </ol>
    </div>
  );
}

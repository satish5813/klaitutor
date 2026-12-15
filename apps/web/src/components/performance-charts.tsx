"use client";
import { useState } from "react";
import { Badge } from "./ui";

export type TopicState = "weak" | "developing" | "strong";
export type CoTopic = { node: string; name: string; week: string | null; practised: number; not_practised: number; weak: number; developing: number; strong: number;
  understood_pct: number | null; verdict: "understood" | "attention" | "mixed" | "too_few"; signals: { help: number; doubts: number; not_helped: number; unclear?: number; unclear_parts?: { text: string; learners: number }[] } };
export type CoGroup = { co: string; topics: CoTopic[]; weak: number; developing: number; strong: number };

/** The learner's own progress colours, as an ordered scale (yellow → light teal → teal), so staff and students read one language.
 *  Every segment carries its count, the legend names each state and "Show as table" gives the numbers, so colour is never alone. */
export const STATE: Record<TopicState | "none", { label: string; fill: string; text: string }> = {
  weak: { label: "Weak (stopped at Easy or Medium)", fill: "#f5c542", text: "text-ink" },
  developing: { label: "Developing (past Medium, Hard not yet)", fill: "#6fb8ab", text: "text-ink" },
  strong: { label: "Strong (passed Hard)", fill: "#0f766e", text: "text-white" },
  none: { label: "Not practised yet", fill: "#e7ecea", text: "text-muted" },
};
const ORDER: (TopicState | "none")[] = ["weak", "developing", "strong", "none"];
const VERDICT: Record<CoTopic["verdict"], { label: string; tone: "teal" | "warn" | "neutral" | "lavender" }> = {
  understood: { label: "Understood well", tone: "teal" }, attention: { label: "Needs attention", tone: "warn" },
  mixed: { label: "Mixed", tone: "lavender" }, too_few: { label: "Too few to say", tone: "neutral" } };

export function Legend() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted" aria-label="Legend">
      {ORDER.map((k) => <li key={k} className="flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-sm" style={{ background: STATE[k].fill }} />{STATE[k].label}</li>)}
    </ul>
  );
}

function Signals({ s }: { s: CoTopic["signals"] }) {
  const parts = [[s.help, "pressed “I didn't understand”"], [s.doubts, "asked the teacher"], [s.not_helped, "said an explanation did not help"],
    [s.unclear ?? 0, "marked a part of the notes as unclear"]] as const;
  const shown = parts.filter(([n]) => n > 0);
  if (!shown.length) return null;
  return <span className="text-xs">{shown.map(([n, t]) => `${n} ${t}`).join(" · ")}
    {!!s.unclear_parts?.length && <span className="mt-1 block text-muted">Unclear in the notes: {s.unclear_parts.map((p) => `“${p.text}” (${p.learners})`).join("; ")}</span>}</span>;
}

/** One topic as a 100% bar over every enrolled student: weak, developing, strong, not practised. */
function TopicBar({ t }: { t: CoTopic }) {
  const total = t.weak + t.developing + t.strong + t.not_practised || 1;
  const segs = ORDER.map((k) => [k, k === "none" ? t.not_practised : t[k]] as const).filter(([, n]) => n > 0);
  return (
    <div className="flex h-6 w-full gap-[2px]" role="img" aria-label={`${t.name}: ${t.weak} weak, ${t.developing} developing, ${t.strong} strong, ${t.not_practised} not practised`}>
      {segs.map(([k, n], i) => (
        <div key={k} title={`${STATE[k].label}: ${n} student${n === 1 ? "" : "s"}`}
          className={`flex items-center justify-center text-[11px] font-semibold tabular-nums ${STATE[k].text} ${i === 0 ? "rounded-l" : ""} ${i === segs.length - 1 ? "rounded-r" : ""}`}
          style={{ width: `${(n * 100) / total}%`, background: STATE[k].fill }}>{(n * 100) / total >= 6 ? n : ""}</div>
      ))}
    </div>
  );
}

/** Topics in syllabus order, grouped by CO: how many students are weak, developing or strong in each. */
export function CoTopicChart({ groups }: { groups: CoGroup[] }) {
  const [table, setTable] = useState(false);
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><Legend />
        <button type="button" className="text-sm font-semibold text-teal-strong underline" onClick={() => setTable(!table)}>{table ? "Show as chart" : "Show as table"}</button></div>
      {groups.map((g) => !table && !g.topics.some((t) => t.practised) ? (
        <p key={g.co} className="mb-3 border-b border-line pb-2 text-sm"><b>{g.co}</b> <span className="text-muted">· {g.topics.length} topics · no student has practised these yet</span></p>
      ) : (
        <section key={g.co} className="mb-5" aria-label={g.co}>
          <h3 className="mb-1 flex flex-wrap items-baseline gap-x-3 border-b border-line pb-1 font-bold">{g.co}
            <span className="text-xs font-normal text-muted">{g.topics.length} topics · {g.weak} weak · {g.developing} developing · {g.strong} strong (student-topic pairs)</span></h3>
          {table ? (
            <table className="w-full text-left text-sm tabular-nums"><thead><tr className="text-xs text-muted"><th className="py-1">Topic</th><th>Weak</th><th>Developing</th><th>Strong</th><th>Not practised</th><th>Past Medium</th><th>Signals</th></tr></thead>
              <tbody>{g.topics.map((t) => <tr key={t.node} className="border-t border-line"><td className="py-1 pr-2 font-sans">{t.name}</td><td>{t.weak}</td><td>{t.developing}</td><td>{t.strong}</td><td>{t.not_practised}</td>
                <td>{t.understood_pct == null ? "-" : `${t.understood_pct}%`}</td><td className="font-sans"><Signals s={t.signals} /></td></tr>)}</tbody></table>
          ) : (
            <ul className="divide-y divide-line">{g.topics.map((t) => (
              <li key={t.node} className="grid items-center gap-x-4 gap-y-1 py-2 md:grid-cols-[minmax(12rem,20rem)_1fr_9rem]">
                <div className="text-sm"><span className="mr-1 text-xs text-muted">{t.node}</span>{t.name}</div>
                <div><TopicBar t={t} /><div className="mt-0.5"><Signals s={t.signals} /></div></div>
                <div><Badge tone={VERDICT[t.verdict].tone}>{VERDICT[t.verdict].label}</Badge></div>
              </li>))}</ul>
          )}
        </section>
      ))}
    </div>
  );
}

/** The two lists staff ask for first: topics the class understood, and topics that need attention (verdict rules in the API). */
export function TopicVerdicts({ groups }: { groups: CoGroup[] }) {
  const all = groups.flatMap((g) => g.topics.map((t) => ({ ...t, co: g.co })));
  const good = all.filter((t) => t.verdict === "understood").sort((a, b) => (b.understood_pct ?? 0) - (a.understood_pct ?? 0));
  const bad = all.filter((t) => t.verdict === "attention").sort((a, b) => b.weak / (b.practised || 1) - a.weak / (a.practised || 1));
  const list = (xs: typeof all, empty: string, show: (t: (typeof all)[0]) => string) => xs.length
    ? <ol className="mt-2 space-y-1 text-sm">{xs.slice(0, 8).map((t) => <li key={t.node} className="flex justify-between gap-3"><span><span className="mr-1 text-xs text-muted">{t.co}</span>{t.name}</span><span className="shrink-0 tabular-nums text-muted">{show(t)}</span></li>)}</ol>
    : <p className="mt-2 text-sm text-muted">{empty}</p>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="rounded-xl border border-line bg-surface p-4"><h3 className="font-bold">Understood well</h3>
        <p className="text-xs text-muted">At least two thirds of the students who practised got past Medium.</p>
        {list(good, "No topic yet with enough practice to say.", (t) => `${t.understood_pct}% past Medium`)}</div>
      <div className="rounded-xl border border-line bg-surface p-4"><h3 className="font-bold">Needs attention</h3>
        <p className="text-xs text-muted">A third or more of the students who practised stopped at Easy or Medium. Check the notes and questions first.</p>
        {list(bad, "No topic with that pattern.", (t) => `${t.weak} of ${t.practised} weak`)}</div>
    </div>
  );
}

/** Students × topics: each cell is the student's latest practice of that topic. */
export function StudentTopicGrid({ groups, learners }: { groups: CoGroup[]; learners: { id: string; name: string; topics: { node: string; name: string; status: TopicState }[] }[] }) {
  const cols = groups.flatMap((g) => g.topics.filter((t) => t.practised).map((t) => ({ ...t, co: g.co })));
  const rows = learners.filter((l) => l.topics.length);
  if (!cols.length || !rows.length) return <p className="text-sm text-muted">No practice yet.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-[2px] text-xs">
        <thead>
          <tr><th />{groups.map((g) => { const n = g.topics.filter((t) => t.practised).length; return n ? <th key={g.co} colSpan={n} className="border-b border-line px-1 pb-1 text-left font-bold">{g.co}</th> : null; })}</tr>
          <tr><th />{cols.map((c) => <th key={c.node} title={c.name} className="h-16 w-6 align-bottom font-normal text-muted"><span className="inline-block -rotate-60 whitespace-nowrap">{c.node}</span></th>)}</tr>
        </thead>
        <tbody>{rows.map((l) => {
          const st = Object.fromEntries(l.topics.map((t) => [t.node, t.status]));
          return (
            <tr key={l.id}><th className="whitespace-nowrap pr-2 text-left font-semibold">{l.name}</th>
              {cols.map((c) => { const s = (st[c.node] ?? "none") as TopicState | "none"; return (
                <td key={c.node} title={`${l.name} · ${c.name}: ${STATE[s].label}`} className="h-6 w-6 rounded-sm" style={{ background: STATE[s].fill }}>
                  <span className="sr-only">{STATE[s].label}</span></td>); })}
            </tr>);
        })}</tbody>
      </table>
    </div>
  );
}

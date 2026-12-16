"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { ClipboardList, FlaskConical, ListChecks, Mic } from "lucide-react";
import { Ring } from "@/components/ring";
import { StudentHero } from "@/components/student-hero";
import type { Item } from "@/components/test-row";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

const TABS = [
  { href: "/quizzes", label: "Tests & quizzes", short: "Quizzes", icon: ListChecks },
  { href: "/assignments", label: "Assignments", short: "Tasks", icon: ClipboardList },
  { href: "/labs", label: "Labs", short: "Labs", icon: FlaskConical },
  { href: "/viva", label: "Viva", short: "Viva", icon: Mic },
];

/** One strip for the kinds of coursework, so they read as one place. */
export function CourseworkTabs({ current, o }: { current: string; o?: string }) {
  return (
    <nav aria-label="Coursework" className="grid grid-cols-4 gap-1 rounded-3xl bg-white/10 p-1 sm:flex sm:w-fit sm:rounded-full">
      {TABS.map(({ href, label, short, icon: I }) => (
        <Link key={href} href={`${href}${o ? `?offering=${o}` : ""}`} aria-current={current === href ? "page" : undefined}
          className={`flex min-h-12 flex-col items-center justify-center gap-0.5 whitespace-nowrap rounded-2xl px-2 text-[12px] font-semibold sm:min-h-10 sm:flex-row sm:gap-2 sm:rounded-full sm:px-4 sm:text-sm ${current === href ? "bg-marker text-ink" : "text-white/75 hover:bg-white/10 hover:text-white"}`}>
          <I aria-hidden="true" size={16} /><span className="sm:hidden">{short}</span><span className="max-sm:hidden">{label}</span></Link>
      ))}
    </nav>
  );
}

/** The Coursework header on every tab: quizzes tried and module tests passed, from this learner's own attempts. */
export function CourseworkHero({ current, o, children }: { current: string; o?: string; children?: ReactNode }) {
  const q = useQuery(o ? `assess:${o}` : null, () => call<{ items: Item[] }>("GET", `/api/v1/offerings/${o}/assessments`));
  const items = q.data?.items ?? [];
  const quizzes = items.filter((i) => !i.controlled);
  const tried = quizzes.filter((i) => i.used > 0).length;
  const tests = items.filter((i) => i.controlled);
  const passed = tests.filter((i) => i.retake?.state === "passed").length;
  return (
    <StudentHero kicker="Coursework" title="Quizzes, tests and the work you hand in"
      lead="Practise with quizzes as often as you like, then take the module tests. Assignments, labs and short spoken vivas are here too."
      aside={q.data && <>
        <Ring value={quizzes.length ? tried / quizzes.length : 0} size={112} stroke={11} label={`${tried} of ${quizzes.length} quizzes tried`}>
          <span><b className="block text-[26px] font-bold leading-none tabular">{tried}</b><span className="text-xs text-white/70">of {quizzes.length} quizzes</span></span>
        </Ring>
        {!!tests.length && <p className="text-sm text-white/75"><b className="block text-[26px] font-bold leading-none text-white tabular">{passed}/{tests.length}</b>module tests passed</p>}
      </>}>
      <div className="flex flex-wrap items-center justify-between gap-3"><CourseworkTabs current={current} o={o} />{children}</div>
    </StudentHero>
  );
}

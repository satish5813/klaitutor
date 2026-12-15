import Link from "next/link";
import { ClipboardList, FlaskConical, ListChecks, Mic } from "lucide-react";

const TABS = [
  { href: "/quizzes", label: "Tests & quizzes", icon: ListChecks },
  { href: "/assignments", label: "Assignments", icon: ClipboardList },
  { href: "/labs", label: "Labs", icon: FlaskConical },
  { href: "/viva", label: "Viva", icon: Mic },
];

/** One strip for the kinds of coursework, so they read as one place. */
export function CourseworkTabs({ current, o }: { current: string; o?: string }) {
  return (
    <nav aria-label="Coursework" className="mb-6 flex gap-1 overflow-x-auto rounded-full border border-line bg-surface p-1 sm:w-fit">
      {TABS.map(({ href, label, icon: I }) => (
        <Link key={href} href={`${href}${o ? `?offering=${o}` : ""}`} aria-current={current === href ? "page" : undefined}
          className={`flex min-h-10 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full px-4 text-sm font-semibold sm:flex-none ${current === href ? "bg-ink text-white" : "text-muted hover:bg-canvas hover:text-ink"}`}>
          <I aria-hidden="true" size={16} />{label}</Link>
      ))}
    </nav>
  );
}

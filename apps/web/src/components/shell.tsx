"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useContext, useEffect, type ReactNode } from "react";
import { api } from "@/lib/api";
import { LocaleCtx, useT } from "@/lib/i18n";
import { hasRole, isStaff, useSession } from "@/lib/session";
import { Loading } from "./ui";

const STUDENT_NAV = [
  { href: "/learn", label: "Learn", icon: "◈" },
  { href: "/practice", label: "Practice", icon: "✎" },
  { href: "/assignments", label: "Coursework", icon: "▦" },
  { href: "/ask", label: "Ask Teacher", icon: "?" },
  { href: "/progress", label: "Progress", icon: "▤" },
  { href: "/revise", label: "Revise", icon: "↻" },
];

type NavLink = { href: string; label: string; roles: string[] };
type NavItem = NavLink & { match: RegExp; children?: NavLink[] };
const STAFF = ["admin", "coordinator", "faculty", "auditor"];
const OFFICE = ["admin", "coordinator", "auditor"];
/** Six places, in the order work happens. A section's own pages show under it while you are in it. */
const ADMIN_NAV: NavItem[] = [
  { href: "/admin", label: "Home", roles: STAFF, match: /^\/admin$/ },
  { href: "/admin/courses", label: "Courses", roles: STAFF, match: /^\/admin\/(courses|outcomes|graph|build|material|studio|bank|review|sources)/ },
  { href: "/admin/directory", label: "People & classes", roles: OFFICE, match: /^\/admin\/(directory|people)/, children: [
    { href: "/admin/directory", label: "Students & classes", roles: OFFICE },
    { href: "/admin/people", label: "People & roles", roles: OFFICE }] },
  { href: "/faculty", label: "Teaching", roles: STAFF, match: /^\/faculty/, children: [
    { href: "/faculty", label: "Faculty desk", roles: ["faculty", "coordinator", "admin"] },
    { href: "/faculty/students", label: "Student performance", roles: STAFF },
    { href: "/faculty/grading", label: "Grading", roles: STAFF },
    { href: "/faculty/written", label: "Written answers", roles: ["faculty", "coordinator", "admin"] },
    { href: "/faculty/incidents", label: "Session reviews", roles: STAFF }] },
  { href: "/reports/students", label: "Reports", roles: STAFF, match: /^\/(reports|management|admin\/costs)/, children: [
    { href: "/reports/students", label: "Student performance", roles: STAFF },
    { href: "/reports/attainment", label: "Attainment", roles: STAFF },
    { href: "/management", label: "Management", roles: OFFICE },
    { href: "/admin/costs", label: "Costs", roles: OFFICE }] },
  { href: "/admin/settings", label: "Settings", roles: OFFICE, match: /^\/(admin\/(settings|models|proctoring)|integrations)/, children: [
    { href: "/admin/settings", label: "AI setup", roles: OFFICE },
    { href: "/admin/models", label: "Models & usage", roles: ["admin"] },
    { href: "/admin/proctoring", label: "Proctoring", roles: ["admin"] },
    { href: "/integrations/erp/preview", label: "ERP sync", roles: OFFICE }] },
];

function LangSwitch() {
  const { locale, setLocale } = useContext(LocaleCtx);
  const t = useT();
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="sr-only">{t("Language")}</span>
      <select value={locale} onChange={(e) => setLocale(e.target.value as "en" | "te")}
        className="rounded-lg border border-line bg-white px-2 py-1.5 text-sm">
        <option value="en">English</option>
        <option value="te">తెలుగు</option>
      </select>
    </label>
  );
}

function SignOut() {
  const { refresh } = useSession();
  const router = useRouter();
  const t = useT();
  return (
    <button className="text-sm font-semibold text-muted hover:text-ink" onClick={async () => {
      await api.POST("/api/v1/auth/logout");
      await refresh();
      router.push("/login");
    }}>{t("Sign out")}</button>
  );
}

/** Requires a session; sends anonymous visitors to /login. */
export function RequireSession({ children, staff }: { children: ReactNode; staff?: boolean }) {
  const { me, loading } = useSession();
  const router = useRouter();
  const path = usePathname();
  useEffect(() => {
    if (!loading && !me) router.replace(`/login?next=${encodeURIComponent(path)}`);
  }, [loading, me, router, path]);
  if (loading || !me) return <Loading />;
  if (staff && !isStaff(me)) return <p className="p-8">This workspace is for staff accounts.</p>;
  return <>{children}</>;
}

export function StudentShell({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const path = usePathname();
  const t = useT();
  const { me } = useSession();
  return (
    <RequireSession>
      <a href="#main" className="skip-link">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur">
        <div className={`mx-auto flex items-center gap-4 px-4 py-3 ${wide ? "max-w-none" : "max-w-6xl"}`}>
          <Link href="/" className="font-bold tracking-tight">Study space</Link>
          <nav aria-label="Student" className="hidden flex-1 md:block">
            <ul className="flex gap-1">
              {STUDENT_NAV.map((n) => {
                const on = path.startsWith(n.href) || (n.href === "/learn" && path.startsWith("/study")) || (n.href === "/assignments" && /^\/(labs|viva)/.test(path))
                  || (n.href === "/practice" && path.startsWith("/exam"));
                return (
                  <li key={n.href}>
                    <Link href={n.href} aria-current={on ? "page" : undefined}
                      className={`rounded-lg px-3 py-2 text-sm font-semibold ${on ? "bg-teal-soft text-teal-strong" : "text-muted hover:text-ink"}`}>
                      {t(n.label)}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {isStaff(me) && <Link href={hasRole(me, "faculty") && !hasRole(me, "admin") ? "/faculty" : "/admin"} className="text-sm font-semibold text-teal">Staff workspace</Link>}
            <LangSwitch />
            <SignOut />
          </div>
        </div>
      </header>
      <main id="main" className={`mx-auto px-4 pb-28 pt-6 md:pb-10 ${wide ? "max-w-none" : "max-w-6xl"}`}>{children}</main>
      <nav aria-label="Student (mobile)" className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface md:hidden">
        <ul className="grid grid-cols-6">
          {STUDENT_NAV.map((n) => {
            const on = path.startsWith(n.href) || (n.href === "/assignments" && /^\/(labs|viva)/.test(path));
            return (
              <li key={n.href}>
                <Link href={n.href} aria-current={on ? "page" : undefined}
                  className={`flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px] font-semibold ${on ? "text-teal" : "text-muted"}`}>
                  <span aria-hidden="true" className="text-base">{n.icon}</span>
                  <span className="text-center leading-tight">{t(n.label)}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </RequireSession>
  );
}

export function AdminShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { me } = useSession();
  return (
    <RequireSession staff>
      <a href="#main" className="skip-link">Skip to content</a>
      <div className="flex min-h-screen flex-col md:flex-row">
        <aside className="border-b border-line bg-ink text-white md:w-60 md:border-b-0 md:border-r">
          <div className="flex items-center justify-between px-4 py-4">
            <Link href="/admin" className="font-bold">Staff workspace</Link>
            <Link href="/" className="text-xs text-white/70 hover:text-white">Student view</Link>
          </div>
          <nav aria-label="Staff">
            <ul className="flex gap-1 overflow-x-auto px-2 pb-3 md:flex-col md:overflow-visible">
              {ADMIN_NAV.filter((n) => hasRole(me, ...n.roles)).map((n) => {
                const on = n.match.test(path);
                const kids = on ? (n.children ?? []).filter((c) => hasRole(me, ...c.roles)) : [];
                return (
                  <li key={n.href} className="shrink-0">
                    <Link href={n.href} aria-current={on && !kids.length ? "page" : undefined}
                      className={`block rounded-lg px-3 py-2 text-sm ${on ? "bg-white/15 font-semibold" : "text-white/80 hover:bg-white/10"}`}>
                      {n.label}
                    </Link>
                    {kids.length > 1 && (
                      <ul className="flex gap-1 md:mt-1 md:flex-col md:pl-3">
                        {kids.map((c) => {
                          const here = c.href === "/faculty" ? path === c.href : path.startsWith(c.href);
                          return (
                            <li key={c.href} className="shrink-0">
                              <Link href={c.href} aria-current={here ? "page" : undefined}
                                className={`block rounded-lg px-3 py-1.5 text-sm ${here ? "text-white underline underline-offset-4" : "text-white/70 hover:text-white"}`}>{c.label}</Link>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className="hidden px-4 py-3 md:block"><SignOut /></div>
        </aside>
        <main id="main" className="min-w-0 flex-1 px-4 py-6 md:px-8">{children}</main>
      </div>
    </RequireSession>
  );
}

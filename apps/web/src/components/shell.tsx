"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useContext, useEffect, type ReactNode } from "react";
import { api } from "@/lib/api";
import { LocaleCtx, useT } from "@/lib/i18n";
import { SLM_DETAIL } from "@/lib/demo";
import { hasRole, homeFor, isStaff, useSession } from "@/lib/session";
import { BookOpen, Brain, ChartNoAxesColumn, ClipboardList, GraduationCap, House, LogOut, MessageCircleQuestion, PencilLine, Settings, Users, type LucideIcon } from "lucide-react";
import { BrandMark, FACETS, PRODUCT } from "./brand";
import { Loading } from "./ui";

/** Five places. Revision lives on Home and Progress (what is due), not as its own tab. */
const STUDENT_NAV: { href: string; label: string; icon: LucideIcon; match: RegExp }[] = [
  { href: "/learn", label: "Home", icon: House, match: /^\/(learn|study|revise)/ },
  { href: "/practice", label: "Practice", icon: PencilLine, match: /^\/(practice|exam|ladder)/ },
  { href: "/quizzes", label: "Coursework", icon: ClipboardList, match: /^\/(quizzes|assignments|labs|viva)/ },
  { href: "/ask", label: "Ask Teacher", icon: MessageCircleQuestion, match: /^\/ask/ },
  { href: "/progress", label: "Progress", icon: ChartNoAxesColumn, match: /^\/progress/ },
];

type NavLink = { href: string; label: string; roles: string[] };
type NavItem = NavLink & { match: RegExp; icon: LucideIcon; children?: NavLink[] };
const STAFF = ["admin", "coordinator", "faculty", "auditor"];
const OFFICE = ["admin", "coordinator", "auditor"];
/** Seven places, in the order work happens. A section's own pages show under it while you are in it. */
const ADMIN_NAV: NavItem[] = [
  { href: "/admin", label: "Home", roles: STAFF, icon: House, match: /^\/admin$/ },
  { href: "/admin/courses", label: "Courses", roles: STAFF, icon: BookOpen, match: /^\/admin\/(courses|outcomes|graph|build|material|studio|bank|review|sources)/ },
  { href: "/admin/directory", label: "People & classes", roles: OFFICE, icon: Users, match: /^\/admin\/(directory|people)/, children: [
    { href: "/admin/directory", label: "Students & classes", roles: OFFICE },
    { href: "/admin/people", label: "People & roles", roles: OFFICE }] },
  { href: "/faculty", label: "Teaching", roles: STAFF, icon: GraduationCap, match: /^\/faculty/, children: [
    { href: "/faculty", label: "Learner questions", roles: ["faculty", "coordinator", "admin"] },
    { href: "/faculty/students", label: "Student performance", roles: STAFF },
    { href: "/faculty/grading", label: "Grading", roles: STAFF },
    { href: "/faculty/tests", label: "Tests & results", roles: STAFF },
    { href: "/faculty/written", label: "Written answers", roles: ["faculty", "coordinator", "admin"] },
    { href: "/faculty/incidents", label: "Session reviews", roles: STAFF }] },
  { href: "/reports/students", label: "Reports", roles: STAFF, icon: ChartNoAxesColumn, match: /^\/(reports|management|admin\/costs)/, children: [
    { href: "/reports/students", label: "Student performance", roles: STAFF },
    { href: "/reports/attainment", label: "Attainment", roles: STAFF },
    { href: "/management", label: "Management", roles: OFFICE },
    { href: "/admin/costs", label: "Costs", roles: OFFICE }] },
  // hidden in demo mode; NEXT_PUBLIC_SLM_DETAIL=1 brings it back
  ...(SLM_DETAIL ? [{ href: "/admin/slm", label: "SLM", roles: ["admin", "coordinator"], icon: Brain, match: /^\/admin\/slm/ } as NavItem] : []),
  { href: "/admin/settings", label: "Settings", roles: OFFICE, icon: Settings, match: /^\/(admin\/(settings|models|proctoring)|integrations)/, children: [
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
        className="rounded-full border border-line bg-surface px-3 py-1.5 text-sm font-medium">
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
    <button className="inline-flex items-center gap-1.5 rounded-full px-2 py-1.5 text-sm font-semibold text-muted hover:bg-white hover:text-ink" onClick={async () => {
      await api.POST("/api/v1/auth/logout");
      await refresh();
      router.push("/login");
    }}><LogOut aria-hidden="true" size={16} /><span className="max-sm:sr-only">{t("Sign out")}</span></button>
  );
}

/** Requires a session; sends anonymous visitors to /login. */
export function RequireSession({ children, staff }: { children: ReactNode; staff?: boolean }) {
  const { me, loading } = useSession();
  const router = useRouter();
  const path = usePathname();
  // a learner on a staff page, or staff with no courses of their own on a student page, goes to where they belong
  const away = !me ? null : staff ? (isStaff(me) ? null : "/") : isStaff(me) && !hasRole(me, "learner") ? homeFor(me) : null;
  useEffect(() => {
    if (!loading && !me) router.replace(`/login?next=${encodeURIComponent(path)}`);
    else if (away) router.replace(away);
  }, [loading, me, router, path, away]);
  if (loading || !me || away) return <Loading />;
  return <>{children}</>;
}

export function StudentShell({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const path = usePathname();
  const t = useT();
  const { me } = useSession();
  const width = wide ? "max-w-7xl" : "max-w-5xl";
  return (
    <RequireSession>
      <a href="#main" className="skip-link">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-line bg-surface/90 backdrop-blur">
        <div aria-hidden="true" className="h-1" style={FACETS} />
        <div className={`mx-auto flex h-16 items-center gap-6 px-4 ${width}`}>
          <Link href="/learn" className="flex items-center gap-2.5 font-bold tracking-tight">
            <BrandMark product={PRODUCT} />
          </Link>
          <nav aria-label="Student" className="hidden h-full md:block">
            <ul className="flex h-full gap-1">
              {STUDENT_NAV.map((n) => {
                const on = n.match.test(path);
                return (
                  <li key={n.href} className="h-full">
                    <Link href={n.href} aria-current={on ? "page" : undefined}
                      className={`flex h-full items-center gap-2 border-b-2 px-3 text-[15px] font-semibold ${on ? "border-brand text-ink" : "border-transparent text-muted hover:border-line hover:text-ink"}`}>
                      <n.icon aria-hidden="true" size={17} strokeWidth={2} />{t(n.label)}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {isStaff(me) && <Link href={homeFor(me)} className="text-sm font-semibold text-teal">Staff workspace</Link>}
            <LangSwitch />
            <SignOut />
          </div>
        </div>
      </header>
      <main id="main" className={`mx-auto px-4 pb-32 pt-6 md:pb-12 md:pt-8 ${width}`}>{children}</main>
      <nav aria-label="Student (mobile)" className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
        <ul className="grid grid-cols-5">
          {STUDENT_NAV.map((n) => {
            const on = n.match.test(path);
            return (
              <li key={n.href}>
                <Link href={n.href} aria-current={on ? "page" : undefined}
                  className={`flex min-h-16 flex-col items-center justify-center gap-1 text-[12px] font-semibold ${on ? "text-teal" : "text-muted"}`}>
                  <span className={`grid h-7 w-12 place-items-center rounded-full ${on ? "bg-teal-soft" : ""}`}><n.icon aria-hidden="true" size={20} strokeWidth={on ? 2.4 : 2} /></span>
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

/** The staff workspace says whose it is: the highest role the signed-in person holds. */
const ROLE_TITLE: [string, string][] = [["admin", "Admin"], ["coordinator", "Coordinator"], ["faculty", "Faculty"], ["auditor", "Auditor"]];

export function AdminShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { me } = useSession();
  return (
    <RequireSession staff>
      <a href="#main" className="skip-link">Skip to content</a>
      <div className="flex min-h-screen flex-col md:flex-row">
        <aside className="relative border-b border-line bg-surface md:sticky md:top-0 md:flex md:h-screen md:w-64 md:shrink-0 md:flex-col md:border-b-0 md:border-r">
          <div aria-hidden="true" className="h-1" style={FACETS} />
          <div className="flex items-center justify-between gap-2 px-4 py-4">
            <Link href="/admin" className="flex items-center gap-2 whitespace-nowrap font-bold"><BrandMark product={ROLE_TITLE.find(([r]) => hasRole(me, r))?.[1] ?? "Staff"} size="sm" /></Link>
            {hasRole(me, "learner") && <Link href="/learn" className="rounded-full px-2 py-1 text-xs font-semibold text-muted hover:bg-canvas hover:text-ink md:hidden">Student view</Link>}
          </div>
          <nav aria-label="Staff" className="md:flex-1 md:overflow-y-auto">
            <ul className="flex gap-1 overflow-x-auto px-2 pb-3 md:flex-col md:overflow-visible">
              {ADMIN_NAV.filter((n) => hasRole(me, ...n.roles)).map((n) => {
                const on = n.match.test(path);
                const kids = on ? (n.children ?? []).filter((c) => hasRole(me, ...c.roles)) : [];
                const I = n.icon;
                return (
                  <li key={n.href} className="shrink-0">
                    <Link href={n.href} aria-current={on && !kids.length ? "page" : undefined}
                      className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-[15px] ${on ? "bg-brand-soft font-semibold text-brand-strong" : "text-ink/75 hover:bg-canvas hover:text-ink"}`}>
                      <I aria-hidden="true" size={18} />{n.label}
                    </Link>
                    {kids.length > 1 && (
                      <ul className="flex gap-1 md:my-1 md:ml-[1.35rem] md:flex-col md:border-l md:border-line md:pl-3">
                        {kids.map((c) => {
                          const here = c.href === "/faculty" ? path === c.href : path.startsWith(c.href);
                          return (
                            <li key={c.href} className="shrink-0">
                              <Link href={c.href} aria-current={here ? "page" : undefined}
                                className={`block rounded-lg px-3 py-1.5 text-sm ${here ? "bg-canvas font-semibold text-ink" : "text-muted hover:text-ink"}`}>{c.label}</Link>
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
          <div className="hidden items-center justify-between gap-2 border-t border-line px-4 py-3 md:flex">
            <span className="min-w-0"><span className="block truncate text-sm font-semibold">{me?.display_name}</span>
              {hasRole(me, "learner") && <Link href="/learn" className="text-xs font-semibold text-teal-strong hover:underline">Student view</Link>}</span><SignOut />
          </div>
        </aside>
        <main id="main" className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-8">{children}</main>
      </div>
    </RequireSession>
  );
}

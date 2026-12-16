"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, unwrap } from "./api";
import type { components } from "./api-types";
import { LocaleCtx, type Locale } from "./i18n";

export type Me = components["schemas"]["MeOut"];
type Ctx = { me: Me | null; loading: boolean; refresh: () => Promise<Me | null> };
const SessionCtx = createContext<Ctx>({ me: null, loading: true, refresh: async () => null });

export function Providers({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [locale, setLocaleState] = useState<Locale>("en");
  const refresh = useCallback(async () => {
    try {
      const m = await unwrap(api.GET("/api/v1/me"));
      setMe(m);
      setLocaleState((m.locale as Locale) ?? "en");
      return m;
    } catch {
      setMe(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);
  // refresh only sets state after the awaited request resolves
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  const setLocale = (l: Locale) => {
    setLocaleState(l);
    if (me) void api.PATCH("/api/v1/me/preferences", { body: { locale: l } });
  };
  return (
    <SessionCtx.Provider value={{ me, loading, refresh }}>
      <LocaleCtx.Provider value={{ locale, setLocale }}>{children}</LocaleCtx.Provider>
    </SessionCtx.Provider>
  );
}

export const useSession = () => useContext(SessionCtx);
export const isStaff = (me: Me | null) => !!me?.roles.some((r) => r.role !== "learner");
export const hasRole = (me: Me | null, ...roles: string[]) => !!me?.roles.some((r) => roles.includes(r.role));
/** Where someone belongs: teachers on their teaching desk, admins, coordinators and auditors on the staff home,
 *  everyone else on their courses. A staff role wins over a learner one; such people reach their courses through "Student view". */
export const homeFor = (me: Me | null) =>
  !isStaff(me) ? "/" : hasRole(me, "faculty") && !hasRole(me, "admin", "coordinator", "auditor") ? "/faculty" : "/admin";

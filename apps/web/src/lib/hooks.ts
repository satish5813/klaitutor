"use client";
import { useCallback, useEffect, useState } from "react";
import { ApiErr } from "./api";

export type Query<T> = { data?: T; error?: ApiErr; loading: boolean; reload: () => void };

/** Load data with loading / error / retry state. key=null skips. */
export function useQuery<T>(key: string | null, fn: () => Promise<T>): Query<T> {
  const [state, setState] = useState<{ data?: T; error?: ApiErr; loading: boolean; for?: string }>({ loading: !!key });
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!key) return;
    let live = true;
    fn().then(
      (data) => live && setState({ data, loading: false, for: key }),
      (error) => live && setState({ error: error instanceof ApiErr ? error : new ApiErr(0, "error", String(error)), loading: false, for: key }),
    );
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, n]);
  const reload = useCallback(() => setN((x) => x + 1), []);
  const loading = !!key && (state.for !== key || state.loading);
  return { data: state.for === key ? state.data : undefined, error: state.for === key ? state.error : undefined, loading, reload };
}

/** IST display for UTC timestamps. */
export function ist(ts?: string | null): string {
  if (!ts) return "—";
  return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }).format(new Date(ts));
}

export function rupees(paise: number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 }).format(paise / 100);
}

"use client";
import { SLM_DETAIL, TUTOR, TUTOR_LC } from "@/lib/demo";
import { useState } from "react";
import { SearchCheck } from "lucide-react";
import { Button } from "@/components/ui";
import { call } from "@/lib/api";

type R = {
  enough: boolean; wrong?: number; need?: number; rules?: { slip: string; count: number }[]; model?: string | null;
  slm?: { summary: string; patterns: { what: string; why: string; tip: string; answers: string[] }[] } | null;
};

/** "Why do I get these wrong?": the learner's own wrong answers, described in plain words. Private; never a mark. */
export function MistakesCard({ o }: { o: string }) {
  const [r, setR] = useState<R>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(false);
  const go = async () => {
    setBusy(true); setErr(false);
    try { setR(await call<R>("POST", "/api/v1/me/mistakes", { offering_id: o })); } catch { setErr(true); } finally { setBusy(false); }
  };
  return (
    <section aria-label="Your mistakes explained" className="rounded-3xl border border-line bg-surface p-5">
      <h2 className="flex items-center gap-2 font-bold"><SearchCheck aria-hidden="true" size={18} className="text-teal" />Why do I get these wrong?</h2>
      <p className="text-sm text-muted">{TUTOR} reads your recent wrong answers and describes the pattern. Only you see this; it never changes a mark.</p>
      <Button className="mt-3 rounded-full" aria-busy={busy} disabled={busy} onClick={go}>{busy ? "Reading your answers…" : r ? "Check again" : "Show my patterns"}</Button>
      {err && <p role="status" className="mt-3 text-sm text-muted">Could not check just now. Try again in a moment.</p>}
      {r && !r.enough && <p role="status" className="mt-3 text-sm text-muted">Get {Math.max(1, (r.need ?? 3) - (r.wrong ?? 0))} more answers wrong in practice or quizzes and a pattern can show up. (That is a good sign too.)</p>}
      {r?.enough && (
        <div role="status" className="mt-3 space-y-3 text-sm">
          {r.slm ? <>
            <p>{r.slm.summary}</p>
            <ul className="space-y-2">{r.slm.patterns.map((p, i) => (
              <li key={i} className="rounded-2xl border border-line bg-white p-3">
                <p className="font-semibold">{p.what}</p>
                {p.why && <p className="mt-1 text-muted">{p.why}</p>}
                <p className="mt-2 rounded-xl bg-teal-soft p-2"><b>Try:</b> {p.tip}</p>
                <p className="mt-1 text-xs text-muted">From your answers {p.answers.join(", ")}</p>
              </li>))}</ul>
            <p className="text-xs text-muted">Written by {TUTOR_LC}{SLM_DETAIL && r.model ? ` (${r.model})` : ""} from your last {r.wrong} wrong answers. Not checked by a teacher.</p></>
            : <p className="text-muted">{TUTOR} could not describe a clear pattern. Here are the slips counted from your answers:</p>}
          {r.rules && r.rules.length > 0 && <p><b>Slips counted:</b> {r.rules.map((x) => `${x.slip} (${x.count})`).join("; ")}</p>}
        </div>)}
    </section>
  );
}

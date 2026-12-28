"use client";
import { useState } from "react";
import { NotebookPen } from "lucide-react";
import { ErrorState, Loading } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Retake = { attempt_id: string; n: number; kind: string; at: string; reason: string; slips: string[] };
type Topic = { node: string; name: string; status: string; attempts: number; practice_rounds: number; retakes: Retake[]; flags: string[]; slips: string[] };
type Rec = {
  modules: { name: string; topics: Topic[]; verified: number; retakes: number }[]; reasons: Record<string, string>;
  totals: { topics: number; verified: number; retakes: number; practice_rounds: number };
};
const STATE: Record<string, string> = { unknown: "Not started", learning: "Learning", developing: "Getting there", support: "Needs support", verified: "Shown", revision: "Revise soon" };

function Row({ t, reasons, reload }: { t: Topic; reasons: Rec["reasons"]; reload: () => void }) {
  const set = async (id: string, reason: string) => { await call("PUT", `/api/v1/attempts/${id}/retake-reason`, { reason }); reload(); };
  return (
    <li className="py-2.5 text-sm">
      <p className="flex flex-wrap items-baseline justify-between gap-2"><span className="font-semibold">{t.name}</span><span className="text-muted">{STATE[t.status] ?? t.status}</span></p>
      <p className="text-xs text-muted">{t.attempts} topic exam{t.attempts === 1 ? "" : "s"} · {t.retakes.length} retake{t.retakes.length === 1 ? "" : "s"} · {t.practice_rounds} practice round{t.practice_rounds === 1 ? "" : "s"}
        {t.slips.length ? ` · slips: ${t.slips.join(", ")}` : ""}</p>
      {t.retakes.map((r) => (
        <label key={r.attempt_id} className="mt-1 flex flex-wrap items-center gap-2 text-xs">
          <span>Retake {r.n - 1}: why?</span>
          <select aria-label={`Why you retook ${t.name}`} className="rounded-md border border-line bg-surface px-2 py-1" value={r.reason} onChange={(e) => set(r.attempt_id, e.target.value)}>
            {Object.entries(reasons).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          {r.slips.length > 0 && <span className="text-muted">last time: {r.slips.join(", ")}</span>}
        </label>))}
    </li>
  );
}

type PM = { enabled: boolean; consent: boolean; status: string; examples: number };

/** Personal tutor model: offered only when the server has it switched on, and only with the learner's agreement. Withdrawing deletes what was kept. */
function PersonalModel() {
  const q = useQuery("personal-model", () => call<PM>("GET", "/api/v1/me/personal-model"));
  if (q.loading || q.error) return null;
  const s = q.data!;
  const set = async (consent: boolean) => { await call("PUT", "/api/v1/me/personal-model", { consent }); q.reload(); };
  if (!s.enabled) return <p className="mt-4 border-t border-line pt-3 text-xs text-muted">A personal tutor model for you is not switched on yet. It will be offered, with your agreement, when this runs on the institution&apos;s server.</p>;
  return (
    <div className="mt-4 border-t border-line pt-3 text-sm">
      <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={s.consent} onChange={(e) => set(e.target.checked)} />
        <span>Let my tutor learn from my questions and answers to build a model just for me. {s.consent ? `${s.examples} example${s.examples === 1 ? "" : "s"} kept so far.` : ""}</span></label>
      <p className="mt-1 text-xs text-muted">Only your tutor answers that rest on your course notes are kept. Untick this and everything kept is deleted.</p>
    </div>
  );
}

/** The learner's own record: topic by topic and module by module, every retake and why. Private; the tutor uses it to teach you, staff see class totals only. */
export function LearningRecord({ o }: { o: string }) {
  const q = useQuery(`record:${o}`, () => call<Rec>("GET", `/api/v1/me/learning-record?offering_id=${o}`));
  const [open, setOpen] = useState<string | null>(null);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const r = q.data!;
  return (
    <section aria-label="Your learning record" className="rounded-3xl border border-line bg-surface p-5">
      <h2 className="flex items-center gap-2 font-bold"><NotebookPen aria-hidden="true" size={18} className="text-teal" />My learning record</h2>
      <p className="text-sm text-muted">{r.totals.verified} of {r.totals.topics} topics shown · {r.totals.retakes} retake{r.totals.retakes === 1 ? "" : "s"} · {r.totals.practice_rounds} practice rounds.
        Only you see this. Your tutor uses it to explain things the way that suits you, now and in your next courses.</p>
      <div className="mt-3 divide-y divide-line">
        {r.modules.map((m) => (
          <div key={m.name}>
            <button type="button" aria-expanded={open === m.name} onClick={() => setOpen(open === m.name ? null : m.name)} className="flex w-full items-center justify-between py-2.5 text-left font-semibold">
              <span>{m.name}</span><span className="text-sm font-normal text-muted">{m.verified} of {m.topics.length} shown · {m.retakes} retake{m.retakes === 1 ? "" : "s"}</span>
            </button>
            {open === m.name && <ul className="divide-y divide-line border-t border-line">{m.topics.map((t) => <Row key={t.node} t={t} reasons={r.reasons} reload={q.reload} />)}</ul>}
          </div>))}
      </div>
      <PersonalModel />
    </section>
  );
}

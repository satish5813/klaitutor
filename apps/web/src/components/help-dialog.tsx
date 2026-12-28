"use client";
import { TUTOR } from "@/lib/demo";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui";
import { call } from "@/lib/api";

export type Option = { method: string; title: string; duration_min: number | null; asset_id: string };
export type Suggestion = {
  hold: boolean; reason: string; primary: Option | null; alternatives: Option[]; quick: { key: string; available: boolean; reason: string | null }[];
  decision_id: string | null; explain?: boolean; action?: string; target?: string; node?: string; target_name?: string | null;
};
const QUICK: Record<string, string> = { simpler: "Simpler explanation", example: "Show a worked example", telugu: "Read it in Telugu", slower: "Slower speech", doubt: "Ask a doubt", check: "Check myself" };

/** Native <dialog>: focus is trapped, Escape closes, and focus returns to the button that opened it. */
type Explained = { available?: boolean; ok?: boolean; answer?: string; worked_example?: string; check_question?: string; citations?: string[]; note?: string };

/** The small model on this server explains the topic again from the approved notes; never the paid model. */
function ExplainAgain({ offering, node }: { offering: string; node: string }) {
  const [r, setR] = useState<Explained>();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setR(undefined);
    try { setR(await call<Explained>("POST", "/api/v1/me/explain", { offering_id: offering, node_id: node })); }
    catch { setR({ ok: false }); } finally { setBusy(false); }
  };
  return (
    <div className="mt-4 rounded-xl border border-line p-3">
      <Button className="rounded-full" aria-busy={busy} disabled={busy} onClick={go}><Sparkles aria-hidden="true" size={16} />{busy ? "Writing a simpler version…" : "Explain it again, simply"}</Button>
      {r && !r.ok && <p role="status" className="mt-2 text-sm text-muted">{TUTOR} could not explain this well enough from your notes. Please use one of the options below.</p>}
      {r?.ok && (
        <div role="status" className="mt-3 space-y-2 text-sm">
          <p>{r.answer}</p>
          {r.worked_example && <p><b>For example:</b> {r.worked_example}</p>}
          {r.check_question && <p><b>Check yourself:</b> {r.check_question}</p>}
          <p className="text-xs text-muted">From: {r.citations?.join(", ")}. {r.note}</p>
        </div>)}
    </div>
  );
}

export function HelpDialog({ s, offering, onClose, onMethod, onQuick, targetHref }: {
  offering?: string; s: Suggestion | null; onClose: (dismissed: boolean) => void; onMethod: (o: Option) => void; onQuick: (k: string) => void; targetHref?: (node: string) => string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (s && !d.open) {
      d.showModal();
      d.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    }
    if (!s && d.open) d.close();
  }, [s]);
  return (
    <dialog ref={ref} aria-labelledby="help-title" onCancel={(e) => { e.preventDefault(); onClose(true); }}
      className="m-auto w-[min(36rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface p-0 text-ink shadow-2xl backdrop:bg-ink/40">
      {s && (
        <div className="max-h-[85dvh] overflow-auto p-5">
          <h2 id="help-title" className="text-lg font-bold">Another way in</h2>
          <p className="mt-1 text-sm">{s.reason}</p>
          {s.action && ["probe", "remediate"].includes(s.action) && s.target && s.target !== s.node && (
            <p className="mt-2 rounded-lg bg-canvas p-2 text-sm">Suggested next: a quick look at <b>{s.target_name ?? s.target}</b>.
              {targetHref && <> <Link className="font-semibold text-teal underline" href={targetHref(s.target)}>Open {s.target_name ?? s.target}</Link></>}</p>)}
          {s.explain && offering && s.node && <ExplainAgain key={s.node} offering={offering} node={s.node} />}
          {s.primary && (
            <div className="mt-4 rounded-xl border-2 border-teal bg-teal/5 p-3">
              <p className="text-xs font-bold uppercase text-teal">Suggested</p>
              <p className="font-semibold">{s.primary.title}</p>
              {s.primary.duration_min && <p className="text-sm text-muted">About {s.primary.duration_min} min</p>}
              <Button className="mt-2" variant="primary" data-autofocus onClick={() => onMethod(s.primary!)}>Try this</Button>
            </div>
          )}
          {s.alternatives.length > 0 && (
            <div className="mt-4"><p className="text-sm font-semibold">Or choose</p>
              <ul className="mt-1 grid gap-2 sm:grid-cols-2">{s.alternatives.map((o) => (
                <li key={o.method}><button onClick={() => onMethod(o)} className="flex min-h-11 w-full flex-col items-start rounded-xl border border-line bg-white px-3 py-2 text-left text-sm hover:border-teal">
                  <span className="font-semibold">{o.title}</span>{o.duration_min && <span className="text-xs text-muted">{o.duration_min} min</span>}</button></li>))}</ul>
            </div>
          )}
          <div className="mt-4"><p className="text-sm font-semibold">Quick options</p>
            <ul className="mt-1 flex flex-wrap gap-2">{s.quick.map((q) => (
              <li key={q.key}>{q.available
                ? <button onClick={() => onQuick(q.key)} className="min-h-11 rounded-full border border-line bg-white px-3 text-sm font-semibold hover:border-teal">{QUICK[q.key]}</button>
                : <span title={q.reason ?? ""} className="inline-flex min-h-11 items-center rounded-full border border-dashed border-line px-3 text-xs text-muted">{QUICK[q.key]} — {q.reason}</span>}</li>))}</ul>
          </div>
          <div className="mt-5 flex justify-end border-t border-line pt-3"><Button variant="ghost" data-autofocus={s.primary ? undefined : true} onClick={() => onClose(true)}>Stay here</Button></div>
        </div>
      )}
    </dialog>
  );
}

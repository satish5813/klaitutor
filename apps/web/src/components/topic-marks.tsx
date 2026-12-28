"use client";
import { SLM_DETAIL, TUTOR, TUTOR_LC } from "@/lib/demo";
import Link from "next/link";
import { useState } from "react";
import { Check, CircleHelp, Gauge, RefreshCw } from "lucide-react";
import { Badge, Button, Dialog, ErrorState, Loading } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Marks = Record<string, string[]>;
type View = { name: string; state: string; label: string; passed: number; right: number; wrong: number; marks: string[]; slm: string | null; model: string | null;
  prerequisites: { node: string; name: string; state: string }[]; look_first: { node: string; name: string; state: string }[] };

const FLAGS = [
  ["read", "I have read this", Check, "border-teal bg-teal text-white"],
  ["doubt", "I have a doubt", CircleHelp, "border-amber-500 bg-amber-100 text-amber-900"],
  ["example", "Show me another example", RefreshCw, "border-violet-500 bg-violet-100 text-violet-900"],
] as const;
const STATE_TONE: Record<string, "teal" | "warn" | "neutral" | "lavender"> = { strong: "teal", developing: "lavender", weak: "warn", opened: "neutral", not_started: "neutral" };
const LABEL: Record<string, string> = { strong: "Strong", developing: "Building", weak: "Needs work", opened: "Opened, not practised", not_started: "Not started" };

/** The learner's own flags on every topic, shared by all rows of a page. Private: only this learner can read them one by one. */
export function useMarks(o: string) {
  const q = useQuery(`topic-marks:${o}`, () => call<Marks>("GET", `/api/v1/me/topic-marks?offering_id=${o}`));
  const [mine, setMine] = useState<Marks>();
  const marks = mine ?? q.data ?? {};
  async function set(node: string, mark: string, on: boolean) {
    const had = marks[node] ?? [];
    setMine({ ...marks, [node]: on ? [...new Set([...had, mark])] : had.filter((m) => m !== mark) });
    try { await call("PUT", "/api/v1/me/topic-marks", { offering_id: o, node_id: node, mark, on }); } catch { setMine({ ...marks, [node]: had }); }
  }
  return { marks, set };
}

/** Three tick buttons (read, doubt, another example) and a "how am I doing here" button that opens the topic's strength and what to look at first. */
export function TopicMarks({ offering, node, name, marks, set }: { offering: string; node: string; name: string; marks: string[]; set: (node: string, mark: string, on: boolean) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="no-print flex flex-wrap items-center gap-1.5" role="group" aria-label={`Your marks for ${name}`}>
      {FLAGS.map(([k, label, Icon, on]) => { const active = marks.includes(k); return (
        <button key={k} type="button" aria-pressed={active} title={label} aria-label={label} onClick={() => set(node, k, !active)}
          className={`grid size-8 place-items-center rounded-full border ${active ? on : "border-line bg-white text-muted hover:border-ink hover:text-ink"}`}><Icon aria-hidden="true" size={15} /></button>); })}
      <button type="button" onClick={() => setOpen(true)} className="ml-1 inline-flex min-h-8 items-center gap-1.5 rounded-full border border-line bg-white px-3 text-xs font-semibold hover:border-teal hover:text-teal">
        <Gauge aria-hidden="true" size={14} />How am I doing here?</button>
      {open && <Strength offering={offering} node={node} onClose={() => setOpen(false)} />}
    </div>
  );
}

function Strength({ offering, node, onClose }: { offering: string; node: string; onClose: () => void }) {
  const q = useQuery(`topic-view:${offering}:${node}`, () => call<View>("POST", "/api/v1/me/topic-view", { offering_id: offering, node_id: node }));
  const [words, setWords] = useState<{ slm: string | null; model: string | null }>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const d = q.data;
  async function describe() {
    setBusy(true); setErr(undefined);
    try { const r = await call<View>("POST", "/api/v1/me/topic-view", { offering_id: offering, node_id: node, describe: true }); setWords({ slm: r.slm, model: r.model }); }
    catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }
  return (
    <Dialog open onClose={onClose} title={d ? d.name : "This topic"} sub="Counted from your own answers. Nobody else sees this.">
      {q.loading ? <Loading /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : d && <div className="space-y-4 text-sm">
        <p className="flex flex-wrap items-center gap-2"><Badge tone={STATE_TONE[d.state] ?? "neutral"}>{LABEL[d.state] ?? d.label}</Badge>
          <span>{d.right} right, {d.wrong} wrong · {d.passed} of 3 practice levels passed</span></p>
        {d.marks.length > 0 && <p className="text-muted">You marked it: {d.marks.map((m) => ({ read: "read", doubt: "doubt", example: "wants another example" })[m]).join(", ")}.</p>}
        <div>
          <h3 className="font-bold">What it builds on</h3>
          {d.prerequisites.length === 0 ? <p className="mt-1 text-muted">No earlier topics are required for this one.</p> :
            <ul className="mt-1 space-y-1">{d.prerequisites.map((p) => <li key={p.node} className="flex flex-wrap items-center gap-2">
              <Link className="font-semibold text-teal underline" href={`/study/${offering}/lesson/${encodeURIComponent(p.node)}`}>{p.name}</Link><Badge tone={STATE_TONE[p.state] ?? "neutral"}>{LABEL[p.state] ?? p.state}</Badge></li>)}</ul>}
          {d.look_first.length > 0 && <p className="mt-2 rounded-xl bg-canvas p-3"><b>Look at these first:</b> {d.look_first.map((p) => p.name).join(", ")}. They are the earlier topics that are not strong yet.</p>}
        </div>
        <div>
          {words ? (words.slm ? <><p className="rounded-xl bg-canvas p-3">{words.slm}</p><p className="mt-1 text-xs text-muted">Written by {TUTOR_LC}{SLM_DETAIL ? ` (${words.model})` : ""} from the facts above. It describes; it does not mark you or decide what you do next.</p></>
            : <p className="text-muted">{TUTOR} could not describe this safely. The numbers above are exact.</p>)
            : <Button size="sm" disabled={busy} onClick={() => void describe()}>{busy ? "Putting it in words…" : "Put it in words"}</Button>}
          {err && <ErrorState error={err} />}
        </div>
      </div>}
    </Dialog>
  );
}

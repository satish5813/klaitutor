"use client";
import { useState } from "react";
import { Brain, CheckCircle2, CircleAlert, Download } from "lucide-react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type Slm = {
  local: { model: string | null; url: string; reachable: boolean; installed: string[] }; ai_mode: string;
  parameters: { name: string; value: string; meaning: string }[];
  training?: { faq_pairs: number; notes_pairs: number; pairs: number; wanted: number; ready: boolean }; steps?: number; command?: string;
};
const MODE: Record<string, string> = { off: "Off", fixture: "Sample drafts", live: "On" };

function Body({ o }: { o?: string }) {
  const q = useQuery(`slm:${o ?? ""}`, () => call<Slm>("GET", `/api/v1/admin/slm${o ? `?offering_id=${o}` : ""}`));
  const [copied, setCopied] = useState(false);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!, t = d.training, l = d.local;
  const on = !!l.model && l.reachable && d.ai_mode === "live";
  const href = (s: string) => `/api/v1/faculty/offerings/${o}/assistant/training-set${s}`;
  return (
    <div className="space-y-6">
      <Card aria-label="Local model">
        <h2 className="flex items-center gap-2 font-bold"><Brain aria-hidden="true" size={18} className="text-teal" />Local model on this server</h2>
        <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          {on ? <CheckCircle2 aria-hidden="true" size={18} className="text-teal" /> : <CircleAlert aria-hidden="true" size={18} className="text-amber-700" />}
          {l.model ? <><b>{l.model}</b> · {l.reachable ? "running" : "not reachable"}</> : "Not switched on"} · Paid AI mode: <Badge tone={d.ai_mode === "live" ? "teal" : "neutral"}>{MODE[d.ai_mode] ?? d.ai_mode}</Badge></p>
        {l.reachable && <p className="mt-1 text-sm text-muted">Installed: {l.installed.join(", ") || "none yet"}</p>}
        {!l.model && <p className="mt-2 rounded-xl bg-canvas p-3 text-sm">To switch it on, set <code>LOCAL_LLM_MODEL=qwen2.5:3b</code> in the API settings file and restart the API. With AI mode On, doubts and
          “Explain it again” then use this model: free, private, and never the paid one.</p>}
        <h3 className="mt-4 text-sm font-bold">Where it is used</h3>
        <ul className="mt-1 list-disc pl-5 text-sm text-muted">
          <li>Ask Teacher: drafts an answer from the approved notes when no approved answer fits. Kept private until a teacher approves it.</li>
          <li>“I didn&apos;t understand”: explains the topic again in simpler words from the approved notes.</li>
          <li>Never: choosing what a learner does next, marking, deciding mastery, or judging misconduct. Answers the notes do not back go to a teacher.</li>
        </ul>
      </Card>
      {t && <Card aria-label="Training data">
        <h2 className="font-bold">Training data for this class</h2>
        <ul className="mt-3 grid grid-cols-3 gap-3 text-sm">
          <li className="rounded-2xl bg-canvas p-3"><b className="block text-2xl tabular">{t.faq_pairs}</b>approved answers</li>
          <li className="rounded-2xl bg-canvas p-3"><b className="block text-2xl tabular">{t.notes_pairs}</b>from approved notes</li>
          <li className="rounded-2xl bg-canvas p-3"><b className="block text-2xl tabular">{t.pairs}</b>of {t.wanted} wanted{t.ready ? ", enough to try" : ""}</li>
        </ul>
        <p className="mt-3 text-sm text-muted">Notes become question and answer pairs by fixed templates (“What is …?”, “Why does … matter?”, common mistakes, key terms), so the answer is always the
          lesson&apos;s own text. Learners&apos; own questions are never used, only answers a teacher approved.</p>
        <p className="mt-3 flex flex-wrap gap-3 text-sm font-semibold">
          {[["", "Everything"], ["?split=train", "train.jsonl"], ["?split=valid", "valid.jsonl (held out)"]].map(([s, n]) => (
            <a key={n} className="inline-flex items-center gap-1 text-teal underline" href={href(s)}><Download aria-hidden="true" size={14} />{n}</a>))}</p>
      </Card>}
      <Card aria-label="Training parameters">
        <h2 className="font-bold">Training parameters</h2>
        <p className="text-sm text-muted">Starting values for a 3B model on this Mac (estimates, tuned on the first run). Nothing trains by itself: a person runs it, and the tuned model is used only if it beats the current one on the held-out pairs.</p>
        <dl className="mt-3 divide-y divide-line text-sm">{d.parameters.map((p) => (
          <div key={p.name} className="grid gap-1 py-2 sm:grid-cols-[10rem_14rem_minmax(0,1fr)]"><dt className="font-mono text-xs text-muted">{p.name}</dt><dd className="font-semibold">{p.value}</dd><dd className="text-muted">{p.meaning}</dd></div>))}</dl>
        {d.command && <div className="mt-4"><p className="text-sm font-bold">Command to run ({d.steps} steps)</p>
          <pre className="mt-1 overflow-x-auto rounded-xl bg-ink p-3 text-xs text-white">{d.command}</pre>
          <Button size="sm" className="mt-2" onClick={() => { void navigator.clipboard.writeText(d.command!); setCopied(true); }}>{copied ? "Copied" : "Copy"}</Button>
          <p className="mt-2 text-xs text-muted">Put train.jsonl and valid.jsonl in a folder called training-data first. Needs <code>pip install mlx-lm</code>.</p></div>}
      </Card>
    </div>
  );
}

export default function Page() {
  const offs = useQuery("slm-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? offs.data?.[0]?.id;
  return (
    <AdminShell>
      <PageHeader eyebrow="Settings" title="SLM" lead="The model that runs on this server, what it is used for, and what it would learn from.">
        {(offs.data?.length ?? 0) > 1 && <select aria-label="Class" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>
          {offs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
      </PageHeader>
      {offs.loading ? <Loading /> : offs.error ? <ErrorState error={offs.error} /> : !o ? <Empty title="No classes">Add a class to see its training data.</Empty> : <Body key={o} o={o} />}
    </AdminShell>
  );
}

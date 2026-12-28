"use client";
import { useState } from "react";
import { Brain, CheckCircle2, CircleAlert, Download } from "lucide-react";
import { AdminShell } from "@/components/shell";
import { Journey } from "@/components/slm-journey";
import { HowItTrains } from "@/components/slm-training";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type Slm = {
  local: { model: string | null; url: string; reachable: boolean; installed: string[] }; ai_mode: string;
  parameters: { name: string; value: string; meaning: string }[];
  training?: { faq_pairs: number; notes_pairs: number; pairs: number; wanted: number; ready: boolean }; steps?: number; command?: string;
  stats?: Stats;
};
type Side = { calls: number; tokens: number; avg_seconds: number | null; since?: string | null; rupees?: number;
  by_purpose: { purpose: string; calls: number; seconds: number; in_tokens: number; out_tokens: number; rupees?: number }[] };
type Cmp = { json: number; right_call: number; refusals: number; cites_right: number; backed: number };
type Stats = {
  usage: { local: Side; paid: Side; saved_rupees_estimate: number };
  material: { topics: number; bank: Record<string, number>; topics_with_notes: number; note_passages: number; by_kind: Record<string, number>; source_pages: number };
  behaviour: { shown: boolean; note?: string; learners?: number; answers?: number; right_percent?: number; hint_percent?: number;
    weakest_topics?: { topic: string; answers: number; learners: number; wrong_percent: number }[]; by_hour?: number[];
    flagged_topics?: { topic: string; doubt: number; example: number; read: number }[] };
  teaching: { methods: { method: string; opened: number; helped: number; not_helped: number; dismissed: number; learners: number; helped_percent: number | null }[];
    faq: { helpful: number; not_helpful: number };
    model: { purpose: string; calls: number; declined: number; rated: number; avg_confidence: number | null; high: number; medium: number; low: number; p50_seconds: number; p90_seconds: number }[] };
  areas: { key: string; label: string; train: number; valid: number; topics: number; of_topics: number; trained_percent: number }[];
  run: { runs: { name: string; step: number; of: number | null; percent: number | null; train_loss: number | null; first_val_loss: number | null; last_val_loss: number | null; running: boolean;
    trainable?: { percent: number; millions: number; of_millions: number } | null }[];
    lora?: { layers?: number; rank?: number };
    results: { run: string; held_out: { examples: number; answerable: number; must_refuse: number }; base: Cmp; tuned: Cmp }[]; examples: { train?: number; valid?: number } };
  learners: { learners: number; shown: boolean; note?: string; answers?: number; accuracy?: number | null; hint_rate?: number | null; errors?: { pattern: string; count: number }[] };
  slips: { slip: string; answers: number; learners: number }[];
  paper?: { questions: number; checked: number; flagged: number };
};
const KIND: Record<string, string> = { what: "what it is", why: "why it matters", analogy: "analogies", mistake: "common mistakes", term: "key terms", recap: "recap lines", example: "worked-example steps" };
const PCT = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : "-");

function Stat({ big, label, sub }: { big: string; label: string; sub?: string }) {
  return <li className="rounded-2xl bg-canvas p-3"><b className="block text-2xl tabular">{big}</b>{label}{sub && <span className="block text-xs text-muted">{sub}</span>}</li>;
}

type Part = "speed" | "material" | "training" | "learners";
function Numbers({ s, show }: { s: Stats; show: Part[] }) {
  const u = s.usage, m = s.material, run = s.run, last = run.results.at(-1);
  const rows: [string, keyof Cmp, number][] = last ? [["Answer backed by the cited note", "backed", last.held_out.answerable], ["Cites the right note", "cites_right", last.held_out.answerable],
    ["Refuses what the notes do not cover", "refusals", last.held_out.must_refuse], ["Valid JSON", "json", last.held_out.examples]] : [];
  return (
    <>
      {show.includes("speed") && <Card aria-label="Speed and cost">
        <h2 className="font-bold">Is it as fast as the paid model, and what does it cost?</h2>
        <ul className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <Stat big={u.local.avg_seconds ? `${u.local.avg_seconds}s` : "-"} label="average answer, this server" sub={`${u.local.calls} calls${u.local.since ? ` since ${u.local.since}` : ""}`} />
          <Stat big={u.paid.avg_seconds ? `${u.paid.avg_seconds}s` : "-"} label="average answer, paid model" sub={`${u.paid.calls} calls (mostly long drafts)`} />
          <Stat big="₹0" label="spent on this server's model" sub={`${(u.local.tokens / 1000).toFixed(1)}k tokens`} />
          <Stat big={`₹${u.saved_rupees_estimate}`} label="saved so far (estimate)" sub="local tokens at the paid average rate" />
        </ul>
        <p className="mt-3 text-sm text-muted">Paid so far: ₹{u.paid.rupees}. A paid doubt answer took about 6 seconds; a short answer on this server takes 5 to 9 seconds when the machine is not also training.</p>
        {u.local.by_purpose.length > 0 && <table className="mt-3 w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th className="py-1">Used for</th><th>Calls</th><th>Seconds</th><th>Tokens in/out</th></tr></thead>
          <tbody>{u.local.by_purpose.map((x) => <tr key={x.purpose} className="border-t border-line"><td className="py-1">{x.purpose}</td><td>{x.calls}</td><td>{x.seconds}</td><td>{x.in_tokens} / {x.out_tokens}</td></tr>)}</tbody></table>}
      </Card>}
      {show.includes("material") && <Card aria-label="Material">
        <h2 className="font-bold">How much of the material it knows</h2>
        <ul className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <Stat big={PCT(m.topics_with_notes, m.topics)} label="of topics have approved notes" sub={`${m.topics_with_notes} of ${m.topics}`} />
          <Stat big={String(m.note_passages)} label="note passages it can read" />
          <Stat big={String(run.examples.train ?? "-")} label="training examples built" sub={run.examples.valid ? `+ ${run.examples.valid} held out to test` : undefined} />
          <Stat big={String(m.source_pages)} label="raw source pages (read only if no note fits)" />
        </ul>
        <p className="mt-3 text-sm text-muted">Passages by kind: {Object.entries(m.by_kind).map(([k, n]) => `${n} ${KIND[k] ?? k}`).join(", ")}.</p>
      </Card>}
      {show.includes("training") && <Card aria-label="Training results">
        <h2 className="font-bold">Training</h2>
        {run.runs.length === 0 ? <p className="mt-2 text-sm text-muted">No training run found on this server yet.</p> : <ul className="mt-2 space-y-1 text-sm">{run.runs.map((r) => (
          <li key={r.name}><b>{r.name}</b>: step {r.step}{r.of ? ` of ${r.of}` : ""}{r.running ? <> · <Badge tone="teal">running</Badge></> : ""}
            {r.first_val_loss !== null && <> · test loss {r.first_val_loss} → {r.last_val_loss}</>}</li>))}</ul>}
        {last ? <>
          <h3 className="mt-4 text-sm font-bold">{last.run}: tested on topics it never trained on ({last.held_out.examples} questions)</h3>
          <table className="mt-2 w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th className="py-1">What we check</th><th>Before training</th><th>After training</th></tr></thead>
            <tbody>{rows.map(([n, k, of]) => <tr key={k} className="border-t border-line"><td className="py-1">{n}</td><td>{last.base[k]} of {of} ({PCT(last.base[k], of)})</td>
              <td className="font-semibold">{last.tuned[k]} of {of} ({PCT(last.tuned[k], of)})</td></tr>)}</tbody></table></>
          : <p className="mt-2 text-sm text-muted">No before and after comparison yet.</p>}
      </Card>}
      {show.includes("learners") && <Card aria-label="Learners">
        <h2 className="font-bold">What it sees in learners (class level only)</h2>
        {s.learners.shown ? <p className="mt-2 text-sm">{s.learners.learners} learners, {s.learners.answers} scored answers: {s.learners.accuracy}% right, hints opened on {s.learners.hint_rate}%.</p>
          : <p className="mt-2 text-sm text-muted">{s.learners.note}</p>}
        {s.slips.length > 0 ? <><p className="mt-3 text-sm font-semibold">Most common slips (shown only when 3 or more learners made them)</p>
          <ul className="mt-1 space-y-1 text-sm">{s.slips.map((x) => <li key={x.slip}>{x.slip}: {x.answers} answers, {x.learners} learners</li>)}</ul></>
          : <p className="mt-3 text-sm text-muted">No slip has been made by 3 or more learners yet.</p>}
      </Card>}
    </>
  );
}

function Bar({ pct, label }: { pct: number; label: string }) {
  return <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="h-2.5 w-full overflow-hidden rounded-full bg-line">
    <div className="h-full rounded-full bg-teal" style={{ width: `${pct}%` }} /></div>;
}

function TrainingStatus({ s, served }: { s: Stats; served: string | null }) {
  const run = s.run.runs.at(-1), last = s.run.results.at(-1);
  const better = last && last.tuned.backed > last.base.backed;
  return (
    <Card aria-label="Training status">
      <h2 className="font-bold">Training so far</h2>
      {run ? <>
        <p className="mt-2 flex items-end gap-3"><b className="text-4xl tabular">{run.percent ?? 0}%</b>
          <span className="pb-1 text-sm text-muted">{run.name}: step {run.step}{run.of ? ` of ${run.of}` : ""} · {run.running ? "running now" : run.percent === 100 ? "finished" : "stopped"}</span></p>
        <div className="mt-2"><Bar pct={run.percent ?? 0} label="Training progress" /></div>
        {run.first_val_loss !== null && <p className="mt-2 text-sm text-muted">Test loss (lower is better): {run.first_val_loss} → {run.last_val_loss}</p>}
      </> : <p className="mt-2 text-sm text-muted">No training run found on this server yet.</p>}
      <p className="mt-3 text-sm">In use for learners now: <b>{served ?? "nothing"}</b> (the base model). {last
        ? <>The tuned model {better ? "scored better" : "has not beaten the base model"} on topics it never trained on ({PCT(last.tuned.backed, last.held_out.answerable)} against {PCT(last.base.backed, last.held_out.answerable)} of answers backed by the notes), but it is not switched on in the app yet.</>
        : "A tuned model is used only after it beats the base model on held-out topics."}</p>
    </Card>
  );
}

function Areas({ a }: { a: Stats["areas"] }) {
  return (
    <Card aria-label="Training by area">
      <h2 className="font-bold">Training by skill</h2>
      <p className="mt-1 text-sm text-muted">Every skill is trained together in one run, so each moves with the run. “Topics covered” says how much of the course the examples reach.</p>
      <table className="mt-3 w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th className="py-1">Skill</th><th>Examples</th><th>Held out</th><th>Topics covered</th><th className="w-40">Trained</th></tr></thead>
        <tbody>{a.map((x) => <tr key={x.key} className="border-t border-line align-middle"><td className="py-2 pr-2">{x.label}</td><td>{x.train}</td><td>{x.valid}</td>
          <td>{x.key === "refusals" || x.key === "slips" ? "-" : `${x.topics} of ${x.of_topics} (${PCT(x.topics, x.of_topics)})`}</td>
          <td><div className="flex items-center gap-2"><Bar pct={x.trained_percent} label={`${x.label} trained`} /><span className="tabular text-xs">{x.trained_percent}%</span></div></td></tr>)}</tbody></table>
      <p className="mt-3 text-sm text-muted">Learner slips: examples are built only from slips that 3 or more different learners made, with no names, ids or learner text, and are added to the next run by hand.
        {a.at(-1)!.train === 0 && " None qualify yet."}</p>
    </Card>
  );
}

function Learners({ b }: { b: Stats["behaviour"] }) {
  if (!b.shown) return <Card aria-label="Answer patterns"><h2 className="font-bold">How the class answers</h2><p className="mt-2 text-sm text-muted">{b.note}</p></Card>;
  const peak = Math.max(1, ...(b.by_hour ?? []));
  return (
    <Card aria-label="Answer patterns">
      <h2 className="font-bold">How the class answers (totals only, no names)</h2>
      <ul className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Stat big={String(b.learners)} label="learners answering" /><Stat big={String(b.answers)} label="scored answers" />
        <Stat big={`${b.right_percent}%`} label="right" /><Stat big={`${b.hint_percent}%`} label="used a hint" />
      </ul>
      {(b.weakest_topics?.length ?? 0) > 0 && <><h3 className="mt-4 text-sm font-bold">Topics with the most wrong answers</h3>
        <ul className="mt-1 space-y-1 text-sm">{b.weakest_topics!.map((t) => <li key={t.topic}>{t.topic}: {t.wrong_percent}% wrong ({t.answers} answers, {t.learners} learners)</li>)}</ul></>}
      {(b.flagged_topics?.length ?? 0) > 0 && <><h3 className="mt-4 text-sm font-bold">Topics learners flagged themselves (3 or more learners)</h3>
        <ul className="mt-1 space-y-1 text-sm">{b.flagged_topics!.map((t) => <li key={t.topic}>{t.topic}: {t.doubt} with a doubt, {t.example} wanting another example, {t.read} marked read</li>)}</ul></>}
      <h3 className="mt-4 text-sm font-bold">When answers are given (India time)</h3>
      <div className="mt-2 flex h-20 items-end gap-0.5" role="img" aria-label="Answers by hour of day">{(b.by_hour ?? []).map((n, h) => (
        <div key={h} title={`${h}:00 · ${n} answers`} className="flex-1 rounded-t bg-teal/70" style={{ height: `${Math.max(3, (100 * n) / peak)}%` }} />))}</div>
      <p className="mt-1 flex justify-between text-xs text-muted"><span>0h</span><span>6h</span><span>12h</span><span>18h</span><span>23h</span></p>
    </Card>
  );
}

function Teaching({ t }: { t: Stats["teaching"] }) {
  const votes = t.faq.helpful + t.faq.not_helpful;
  return (
    <>
      <Card aria-label="Did it help">
        <h2 className="font-bold">Did the teaching help?</h2>
        <p className="mt-1 text-sm text-muted">Learners mark a suggested way of learning (flashcards, case, notes…) as helped or not. Shown once 3 or more learners have used it.</p>
        {t.methods.length === 0 ? <p className="mt-3 text-sm text-muted">Not enough learners have rated a method yet.</p> :
          <table className="mt-3 w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th className="py-1">Method</th><th>Opened</th><th>Helped</th><th>Not helped</th><th>Helped share</th></tr></thead>
            <tbody>{t.methods.map((m) => <tr key={m.method} className="border-t border-line"><td className="py-1">{m.method}</td><td>{m.opened}</td><td>{m.helped}</td><td>{m.not_helped}</td>
              <td className="font-semibold">{m.helped_percent === null ? "-" : `${m.helped_percent}%`}</td></tr>)}</tbody></table>}
        <p className="mt-3 text-sm">Approved teacher answers: {votes ? `${PCT(t.faq.helpful, votes)} marked helpful (${votes} votes)` : "no votes yet"}.</p>
      </Card>
      <Card aria-label="Confidence and time">
        <h2 className="font-bold">How sure it is, and how long it takes</h2>
        <p className="mt-1 text-sm text-muted">Confidence is the share of an answer&apos;s words that come from the notes it cites. High is 60% or more, medium 30 to 59%, low under 30%. Answers that are not backed are dropped, not shown.</p>
        {t.model.length === 0 ? <p className="mt-3 text-sm text-muted">No answers from this server&apos;s model yet.</p> :
          <table className="mt-3 w-full text-left text-sm"><thead className="text-xs text-muted"><tr><th className="py-1">Used for</th><th>Calls</th><th>Dropped</th><th>Average confidence</th><th>High / medium / low</th><th>Time (typical / slowest tenth)</th></tr></thead>
            <tbody>{t.model.map((m) => <tr key={m.purpose} className="border-t border-line"><td className="py-1">{m.purpose}</td><td>{m.calls}</td><td>{m.declined}</td>
              <td className="font-semibold">{m.avg_confidence === null ? "not rated yet" : `${m.avg_confidence}%`}</td><td>{m.rated ? `${m.high} / ${m.medium} / ${m.low}` : "-"}</td><td>{m.p50_seconds}s / {m.p90_seconds}s</td></tr>)}</tbody></table>}
      </Card>
    </>
  );
}

function How() {
  const steps: [string, string][] = [
    ["How it learns the subject", "Every approved lesson part becomes question and answer pairs by fixed templates (what it is, why it matters, analogy, common mistake, key term, recap, example). Each pair is written in the exact prompt the app sends, with the right note and some unrelated notes beside it, so the model practises finding the right passage and citing it. Some pairs have no matching note and must be refused. About 1 topic in 6 is held back and used only to test."],
    ["How a learner's question is answered", "The question is matched to the topic's approved notes. The small model writes a short answer from those passages only. We then check the answer is made of the cited passages' words; if not, it is dropped and the learner is sent to a teacher. Nothing is saved or marked."],
    ["How it reads learner behaviour", "Fixed rules count right and wrong answers, hints, repeats and practice days (no model). A learner can press 'Why do I get these wrong?': the model reads that learner's own last wrong answers and describes the pattern in plain words, citing the answers. It describes answers, not the person, and only that learner sees it. Teachers and you see class totals only, and only for 3 or more learners."],
    ["What it never does", "Choose what a learner does next, give or change a mark, decide mastery, judge misconduct, read feelings, or use a paid model."],
  ];
  return <Card aria-label="How it works"><h2 className="font-bold">How it works</h2>
    <dl className="mt-3 space-y-3 text-sm">{steps.map(([t, b]) => <div key={t}><dt className="font-semibold">{t}</dt><dd className="text-muted">{b}</dd></div>)}</dl></Card>;
}
const TABS = [["overview", "Overview"], ["training", "Training"], ["learners", "Learner answers"], ["teaching", "Teaching and confidence"], ["how", "How it works"]] as const;
const MODE: Record<string, string> = { off: "Off", fixture: "Sample drafts", live: "On" };

function journey(s: Stats) {
  const r = s.run.results.at(-1);
  const local = { ...s.usage.local, calls: s.usage.local.calls - (s.usage.local.by_purpose.find((x) => x.purpose === "paper_check")?.calls ?? 0) };
  return { paper: s.paper, paid: s.usage.paid, local, saved: s.usage.saved_rupees_estimate, notes: s.material.note_passages, topics: s.material.topics_with_notes,
    bank: s.material.bank ?? {}, rows: s.run.examples.train ?? 0, steps: s.run.runs.reduce((a, x) => a + x.step, 0),
    result: r && { run: r.run, answerable: r.held_out.answerable, base: r.base.backed, tuned: r.tuned.backed } };
}

function training(s: Stats, faq: number) {
  const runs = s.run.runs, t = runs.findLast((r) => r.trainable)?.trainable;
  return { rows: s.run.examples.train ?? 0, faq, slips: s.slips.length, bank: Object.values(s.material.bank ?? {}).reduce((a, b) => a + b, 0),
    learners: s.learners.learners, layers: s.run.lora?.layers ?? 16, rank: s.run.lora?.rank ?? null, trainedM: t?.millions ?? null, totalM: t?.of_millions ?? null,
    pct: t?.percent ?? null, lossFrom: runs[0]?.first_val_loss ?? null, lossTo: runs.at(-1)?.last_val_loss ?? null };
}

function Body({ o }: { o?: string }) {
  const q = useQuery(`slm:${o ?? ""}`, () => call<Slm>("GET", `/api/v1/admin/slm${o ? `?offering_id=${o}` : ""}`));
  const [copied, setCopied] = useState(false);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("overview");
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!, t = d.training, l = d.local;
  const on = !!l.model && l.reachable && d.ai_mode === "live";
  const href = (s: string) => `/api/v1/faculty/offerings/${o}/assistant/training-set${s}`;
  return (
    <div className="space-y-6">
      {d.stats && tab === "overview" && <Journey d={journey(d.stats)} />}
      {d.stats && tab === "overview" && <HowItTrains d={training(d.stats, d.training?.faq_pairs ?? 0)} />}
      {d.stats && <TrainingStatus s={d.stats} served={l.model} />}
      <div role="tablist" aria-label="SLM sections" className="flex flex-wrap gap-2">{TABS.map(([k, n]) => (
        <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
          className={`rounded-full border px-4 py-2 text-sm font-semibold ${tab === k ? "border-teal bg-teal/10 text-ink" : "border-line bg-white text-muted hover:border-teal"}`}>{n}</button>))}</div>
      {tab === "overview" && <Card aria-label="Local model">
        <h2 className="flex items-center gap-2 font-bold"><Brain aria-hidden="true" size={18} className="text-teal" />Local model on this server</h2>
        <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          {on ? <CheckCircle2 aria-hidden="true" size={18} className="text-teal" /> : <CircleAlert aria-hidden="true" size={18} className="text-amber-700" />}
          {l.model ? <><b>{l.model}</b> · {l.reachable ? "running" : "not reachable"}</> : "Not switched on"} · Paid AI mode: <Badge tone={d.ai_mode === "live" ? "teal" : "neutral"}>{MODE[d.ai_mode] ?? d.ai_mode}</Badge></p>
        {l.reachable && <p className="mt-1 text-sm text-muted">Installed: {l.installed.join(", ") || "none yet"}</p>}
        {!l.model && <p className="mt-2 rounded-xl bg-canvas p-3 text-sm">To switch it on, set <code>LOCAL_LLM_MODEL=qwen2.5:3b</code> in the API settings file and restart the API. With AI mode On, doubts and
          “Explain it again” then use this model: free, private, and never the paid one.</p>}
        <h3 className="mt-4 text-sm font-bold">Where it is used</h3>
        <ul className="mt-1 list-disc pl-5 text-sm text-muted">
          <li>Chat beside the notes: answers a learner&apos;s question from that topic&apos;s approved notes. Nothing is saved.</li>
          <li>Ask Teacher: drafts an answer from the approved notes when no approved answer fits. Kept private until a teacher approves it.</li>
          <li>“I didn&apos;t understand”: explains the topic again in simpler words from the approved notes.</li>
          <li>“Why do I get these wrong?”: describes the patterns in a learner&apos;s own wrong answers. Only that learner sees it.</li>
          <li>Never: choosing what a learner does next, marking, deciding mastery, or judging misconduct. Answers the notes do not back go to a teacher.</li>
        </ul>
      </Card>}
      {d.stats && tab === "overview" && <Numbers s={d.stats} show={["speed", "material"]} />}
      {d.stats && tab === "training" && <><Areas a={d.stats.areas} /><Numbers s={d.stats} show={["training"]} /></>}
      {d.stats && tab === "learners" && <><Learners b={d.stats.behaviour} /><Numbers s={d.stats} show={["learners"]} />
        <Card aria-label="Learner training"><h2 className="font-bold">How learner answers train the model</h2>
          <p className="mt-2 text-sm text-muted">Answers are never fed in one by one. Only a slip that 3 or more different learners made is used, as one example: the answers described in the course&apos;s
            own words (the known slip and the question&apos;s own explanation). No name, id or typed text of any learner is in it. The model then learns to describe patterns of this kind;
            each learner still sees only their own analysis, and a teacher sees only these class totals.</p></Card></>}
      {d.stats && tab === "teaching" && <Teaching t={d.stats.teaching} />}
      {t && tab === "training" && <Card aria-label="Training data">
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
      {tab === "training" && <Card aria-label="Training parameters">
        <h2 className="font-bold">Training parameters</h2>
        <p className="text-sm text-muted">Starting values for a 3B model on this Mac (estimates, tuned on the first run). Nothing trains by itself: a person runs it, and the tuned model is used only if it beats the current one on the held-out pairs.</p>
        <dl className="mt-3 divide-y divide-line text-sm">{d.parameters.map((p) => (
          <div key={p.name} className="grid gap-1 py-2 sm:grid-cols-[10rem_14rem_minmax(0,1fr)]"><dt className="font-mono text-xs text-muted">{p.name}</dt><dd className="font-semibold">{p.value}</dd><dd className="text-muted">{p.meaning}</dd></div>))}</dl>
        {d.command && <div className="mt-4"><p className="text-sm font-bold">Command to run ({d.steps} steps)</p>
          <pre className="mt-1 overflow-x-auto rounded-xl bg-ink p-3 text-xs text-white">{d.command}</pre>
          <Button size="sm" className="mt-2" onClick={() => { void navigator.clipboard.writeText(d.command!); setCopied(true); }}>{copied ? "Copied" : "Copy"}</Button>
          <p className="mt-2 text-xs text-muted">Put train.jsonl and valid.jsonl in a folder called training-data first. Needs <code>pip install mlx-lm</code>.</p></div>}
      </Card>}
      {tab === "how" && <How />}
    </div>
  );
}

export default function Page() {
  return <Full />;
}

function Full() {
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

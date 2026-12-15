"use client";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Co = { co: string; text: string; official: boolean; status: string; enrolled: number; assessed: number; insufficient: number; no_evidence: number; coverage_pct: number | null;
  achieved: number | null; attainment_pct: number | null; target_pct: number; gap: number | null; level: number | null; reason: string | null;
  learners?: { learner: string; evidence: number; earned: number; possible: number; percent: number | null; result: string }[] };
type Rep = { formula: string; provisional: boolean; enrolled: number; evidence_rows: number; cos: Co[]; pos: { po: string; value: number | null; from: { co: string; strength: number; level: number }[]; excluded: { co: string; reason: string }[] }[];
  config: { min_cohort: number } };
const STATUS: Record<string, string> = { meets_target: "Meets target", below_target: "Below target", suppressed: "Suppressed", insufficient_evidence: "Insufficient evidence" };
const RESULT: Record<string, string> = { achieved: "Achieved", not_achieved: "Not yet", insufficient_evidence: "Insufficient evidence", no_evidence: "No evidence" };

const TONE: Record<string, string> = { meets_target: "bg-teal-soft text-teal-strong", below_target: "bg-marker/40 text-ink", suppressed: "bg-canvas text-muted", insufficient_evidence: "bg-canvas text-muted" };

/** One course outcome: attainment against the target line, or how far evidence has got when it cannot be reported yet. */
function CoCard({ c }: { c: Co }) {
  const v = c.attainment_pct;
  return (
    <li className="flex flex-col rounded-3xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-lg font-bold">{c.co}{!c.official && <span className="ml-2 text-xs font-medium text-muted">not yet official</span>}</p>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[c.status] ?? "bg-canvas"}`}>{STATUS[c.status]}</span>
      </div>
      <p className="mt-1 line-clamp-2 text-sm text-muted" title={c.text}>{c.text}</p>
      <div className="mt-auto pt-4">
        {v !== null ? <>
          <p className="flex items-baseline justify-between text-sm"><span><b className="tabular text-xl">{v}%</b> attained</span><span className="text-muted">target {c.target_pct}%{c.level !== null ? ` · level ${c.level}` : ""}</span></p>
          <div className="relative mt-2 h-2.5 rounded-full bg-canvas" role="img" aria-label={`${v}% attained, target ${c.target_pct}%`}>
            <span className={`absolute inset-y-0 left-0 rounded-full ${v >= c.target_pct ? "bg-teal" : "bg-marker-strong"}`} style={{ width: `${Math.min(v, 100)}%` }} />
            <span aria-hidden="true" className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: `${c.target_pct}%` }} />
          </div>
          <p className="mt-1.5 text-xs text-muted">{c.achieved} of {c.assessed} assessed learners achieved it</p>
        </> : <>
          <p className="flex items-baseline justify-between text-sm"><span>Evidence from <b className="tabular">{c.assessed}</b> of {c.enrolled} learners</span><span className="text-muted">target {c.target_pct}%</span></p>
          <div className="mt-2 h-2.5 rounded-full bg-canvas" role="img" aria-label={`${c.coverage_pct ?? 0}% of learners have enough evidence`}>
            <span className="block h-full rounded-full bg-ink/25" style={{ width: `${c.coverage_pct ?? 0}%` }} /></div>
          <p className="mt-1.5 text-xs text-muted">{c.reason ?? "Not enough marked evidence yet."}</p>
        </>}
      </div>
    </li>
  );
}

function Report({ o }: { o: string }) {
  const [drill, setDrill] = useState(false);
  const [open, setOpen] = useState<string>();
  const q = useQuery(`attain:${o}:${drill}`, () => call<Rep>("GET", `/api/v1/reports/attainment?offering_id=${o}&drill=${drill}`));
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const r = q.data!;
  const href = (fmt: string) => `/api/v1/reports/attainment?offering_id=${o}&format=${fmt}&drill=${drill}`;
  return (
    <div className="space-y-6">
      <Card aria-label="Method" className="rounded-3xl">
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-bold">How this is calculated</h2>{r.provisional && <Badge tone="warn">Provisional formula</Badge>}</div>
        <p className="mt-1 text-sm">{r.formula}</p>
        <p className="mt-1 text-xs text-muted">{r.enrolled} enrolled · {r.evidence_rows} distinct pieces of evidence · groups under {r.config.min_cohort} assessed learners are suppressed.</p>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-1"><input type="checkbox" checked={drill} onChange={(e) => setDrill(e.target.checked)} /> Show per-learner calculation</label>
          <a className="text-teal underline" href={href("csv")}>Download CSV</a><a className="text-teal underline" href={href("pdf")}>Download PDF</a>
          <span className="text-xs text-muted">Downloads are recorded in the audit log.</span>
        </div>
      </Card>
      <section aria-labelledby="cos">
        <h2 id="cos" className="mb-3 text-lg font-bold">Course outcomes</h2>
        <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{r.cos.map((c) => <CoCard key={c.co} c={c} />)}</ul>
      </section>
      <details className="rounded-3xl border border-line bg-surface p-5">
        <summary className="cursor-pointer font-semibold">Table view and per-learner working</summary>
      <div aria-label="Course outcomes table">
        <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th className="py-1">CO</th><th>Achieved / assessed</th><th>Attainment</th><th>Target</th><th>Level</th><th>Coverage</th><th>Not counted</th><th>Status</th></tr></thead>
          <tbody>{r.cos.map((c) => (<Fragment key={c.co}>
            <tr className="border-t border-line align-top"><td className="py-1.5 pr-2"><button className="font-medium text-teal underline" aria-expanded={open === c.co} onClick={() => setOpen(open === c.co ? undefined : c.co)}>{c.co}</button>
              {!c.official && <span className="block text-xs text-muted">not yet official</span>}</td>
              <td>{c.achieved === null ? "—" : `${c.achieved} / ${c.assessed}`}</td><td>{c.attainment_pct === null ? "—" : `${c.attainment_pct}%`}</td><td>{c.target_pct}%</td><td>{c.level ?? "—"}</td>
              <td>{c.coverage_pct ?? 0}% of {c.enrolled}</td><td className="text-xs">{c.insufficient} insufficient · {c.no_evidence} none</td>
              <td className="text-xs">{STATUS[c.status]}{c.reason ? `: ${c.reason}` : ""}</td></tr>
            {open === c.co && <tr><td colSpan={8} className="bg-canvas p-2 text-xs">{c.text}
              {c.learners ? <table className="mt-1 w-full"><tbody>{c.learners.map((l, k) => <tr key={k}><td className="pr-2">{l.learner}</td><td>{l.earned} / {l.possible} over {l.evidence}</td><td>{l.percent ?? "—"}{l.percent !== null ? "%" : ""}</td><td>{RESULT[l.result]}</td></tr>)}</tbody></table>
                : <p className="mt-1">{c.status === "suppressed" ? "Per-learner detail is hidden for small groups." : "Tick “Show per-learner calculation” to see the working."}</p>}</td></tr>}
          </Fragment>))}</tbody></table></div>
      </div>
      </details>
      <Card aria-label="Programme outcomes" className="rounded-3xl"><h2 className="text-lg font-bold">Programme outcomes</h2><p className="text-sm text-muted">Only approved CO–PO links are used.</p>
        {r.pos.some((p) => p.value !== null) && <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">{r.pos.filter((p) => p.value !== null).map((p) => (
          <li key={p.po} className="rounded-2xl border border-line p-3"><p className="text-sm font-semibold text-muted">{p.po}</p><p className="tabular text-2xl font-bold">{p.value}</p>
            <p className="text-xs text-muted">from {p.from.map((x) => `${x.co} (level ${x.level} × ${x.strength})`).join(", ")}</p></li>))}</ul>}
        {r.pos.some((p) => p.value === null) && <details className="mt-3 text-sm">
          <summary className="cursor-pointer"><b>Not reportable yet:</b> {r.pos.filter((p) => p.value === null).map((p) => p.po).join(", ")}<span className="text-muted"> (no linked CO has a reportable level)</span></summary>
          <ul className="mt-2 space-y-1 text-xs text-muted">{r.pos.filter((p) => p.value === null).map((p) => <li key={p.po}><b className="text-ink">{p.po}</b>: {p.excluded.map((x) => `${x.co} — ${x.reason}`).join("; ") || "no approved CO link"}</li>)}</ul>
        </details>}
      </Card>
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const cs = useQuery("faculty-cohorts", () => call<{ id: string; title: string }[]>("GET", "/api/v1/faculty/cohorts"));
  const [pick, setPick] = useState<string>();
  const o = pick ?? sp.get("offering") ?? cs.data?.[0]?.id;
  return (
    <AdminShell>
      <PageHeader eyebrow="Reports" title="Outcome attainment">
        {(cs.data?.length ?? 0) > 1 && <select aria-label="Offering" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>{cs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
      </PageHeader>
      {cs.loading ? <Loading /> : cs.error ? <ErrorState error={cs.error} /> : !o ? <Empty title="No classes">You are not assigned to any offering.</Empty> : <Report key={o} o={o} />}
    </AdminShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

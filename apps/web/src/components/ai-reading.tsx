"use client";
import { useState } from "react";
import { type Est, MeterLine, rupees } from "@/components/ai-meter";
import { Badge, Button, ErrorState } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Cite = { citations: string[] };
type Proposal = {
  outcomes: ({ code: string; text: string; btl: number | null } & Cite)[];
  programme_outcomes: ({ kind: string; code: string; text: string } & Cite)[];
  co_po: ({ co: string; po: string; strength: number } & Cite)[];
  topics: ({ id: string | null; name: string; co: string | null; btl: number | null } & Cite)[];
  prerequisites: ({ before: string; after: string; reason: string } & Cite)[];
  prerequisite_courses: ({ name: string; code: string | null; concepts: string[]; needed_by: string[]; reason: string } & Cite)[];
  gaps: string[]; issues: string[]; provider: string; model: string; pages: number; cost_paise: string; at: string; applied: string[];
};
const PARTS: [string, string][] = [["outcomes", "Course outcomes, POs and CO–PO links"], ["topics", "Topic CO and knowledge level"],
  ["prerequisites", "Prerequisite links between topics"], ["prerequisite_courses", "Earlier courses and their topics"]];
const LEVEL = ["", "L1 Remember", "L2 Understand", "L3 Apply", "L4 Analyse", "L5 Evaluate", "L6 Create"];

/** Step 1 helper: AI reads the whole handout and proposes the mapping; the admin applies the parts they accept. */
export function AiReading({ versionId, canWrite, onApplied }: { versionId: string; canWrite: boolean; onApplied: () => void }) {
  const q = useQuery(`airead:${versionId}`, () => call<{ estimate: Est & { pages: number }; proposal: Proposal | null }>("GET", `/api/v1/versions/${versionId}/ai-read`));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  const [parts, setParts] = useState(PARTS.map(([k]) => k));
  const p = q.data?.proposal;
  async function run(fn: () => Promise<unknown>) {
    setBusy(true); setErr(undefined); setMsg("");
    try { await fn(); q.reload(); } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }
  return (
    <section aria-label="Read the handout with AI" className="mb-4 rounded-2xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-bold">Read the handout with AI</h2>
          <p className="text-sm text-muted">The AI reads every page ({q.data?.estimate.pages ?? 0}) and proposes outcomes and levels, CO–PO links, topic levels, prerequisites and earlier courses. Nothing changes until you apply it.</p>
          <MeterLine est={q.data?.estimate} />
        </div>
        {canWrite && <Button variant={p ? "ghost" : "primary"} disabled={busy || !q.data?.estimate.pages} onClick={() => run(() => call("POST", `/api/v1/versions/${versionId}/ai-read`))}>
          {busy ? "Reading…" : p ? "Read again" : "Read with AI"}</Button>}
      </div>
      {err && <div className="mt-3"><ErrorState error={err} /></div>}
      {msg && <p role="status" className="mt-2 text-sm font-semibold text-teal">{msg}</p>}
      {p && (
        <div className="mt-4 space-y-4 text-sm">
          <p className="flex flex-wrap items-center gap-2">
            <Badge tone={p.provider === "fixture" ? "warn" : "teal"}>{p.provider === "fixture" ? "Sample — not read by AI" : `Read by ${p.model}`}</Badge>
            <span>{p.pages} pages · cost {rupees(p.cost_paise)} · {new Date(p.at).toLocaleString("en-IN")}</span>
            {p.applied.length > 0 && <Badge>applied: {p.applied.join(", ")}</Badge>}
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <h3 className="font-semibold">Course outcomes</h3>
              <ul className="mt-1 space-y-1">{p.outcomes.map((o) => <li key={o.code}><b>{o.code}</b> {o.text} {o.btl && <Badge>{LEVEL[o.btl]}</Badge>}</li>)}</ul>
              <h3 className="mt-3 font-semibold">Programme outcomes and CO–PO links</h3>
              {p.programme_outcomes.length ? <ul className="mt-1">{p.programme_outcomes.map((o) => <li key={o.code}><b>{o.code}</b> {o.text}</li>)}</ul>
                : <p className="text-muted">None printed in the document; enter official POs on the Outcomes step.</p>}
              {p.co_po.length > 0 && <p className="mt-1">{p.co_po.map((l) => `${l.co}→${l.po} (${l.strength})`).join(" · ")}</p>}
              <p className="text-xs text-muted">POs stay unofficial and links unapproved until you confirm them on the Outcomes step.</p>
            </div>
            <div>
              <h3 className="font-semibold">Topics: CO and knowledge level ({p.topics.length})</h3>
              <div className="mt-1 max-h-56 overflow-auto">
                <table className="w-full"><thead className="text-left text-xs text-muted"><tr><th>Topic</th><th>CO</th><th>Level</th></tr></thead>
                  <tbody>{p.topics.map((t, i) => <tr key={i} className="border-t border-line"><td className="py-0.5 pr-2">{t.id ? <span className="font-mono text-xs text-muted">{t.id} </span> : <Badge tone="lavender">new</Badge>} {t.name}</td><td>{t.co}</td><td>{t.btl ? LEVEL[t.btl] : ""}</td></tr>)}</tbody></table>
              </div>
            </div>
            <div>
              <h3 className="font-semibold">Prerequisite links ({p.prerequisites.length})</h3>
              <ul className="mt-1 max-h-40 overflow-auto">{p.prerequisites.map((x, i) => <li key={i}><b>{x.before}</b> before <b>{x.after}</b> <span className="text-muted">— {x.reason}</span></li>)}</ul>
            </div>
            <div>
              <h3 className="font-semibold">Earlier courses ({p.prerequisite_courses.length})</h3>
              <ul className="mt-1 space-y-1">{p.prerequisite_courses.map((c) => <li key={c.name}><b>{c.code ? `${c.code} · ` : ""}{c.name}</b>: {c.concepts.join(", ")}
                <span className="block text-xs text-muted">needed by {c.needed_by.join(", ") || "—"} · {c.reason}</span></li>)}</ul>
            </div>
          </div>
          {[...p.gaps, ...p.issues].length > 0 && <div><h3 className="font-semibold">Unclear or missing</h3><ul className="list-disc pl-5 text-st-developing">{[...p.gaps, ...p.issues].map((g) => <li key={g}>{g}</li>)}</ul></div>}
          {canWrite && (
            <fieldset className="rounded-xl bg-canvas p-3">
              <legend className="sr-only">Parts to apply</legend>
              <p className="font-semibold">Apply what you accept</p>
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">{PARTS.map(([k, label]) => <label key={k} className="flex items-center gap-1.5">
                <input type="checkbox" checked={parts.includes(k)} onChange={(e) => setParts(e.target.checked ? [...parts, k] : parts.filter((x) => x !== k))} />{label}</label>)}</div>
              <p className="mt-1 text-xs text-muted">Only fills gaps: statements you already have are kept. Links arrive as proposals to approve on the Prerequisites step; earlier courses appear as foundation topics with their own material.</p>
              <Button className="mt-2" variant="primary" disabled={busy || !parts.length} onClick={() => run(async () => {
                const r = await call<Record<string, number>>("POST", `/api/v1/versions/${versionId}/ai-read/apply`, { parts });
                setMsg(`Applied: ${Object.entries(r).map(([k, n]) => `${n} ${k.replace("_", " ")}`).join(", ")}.`); onApplied();
              })}>Apply selected</Button>
            </fieldset>
          )}
        </div>
      )}
    </section>
  );
}

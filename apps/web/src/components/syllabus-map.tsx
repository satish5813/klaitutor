"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { type Lesson, LessonView } from "@/components/lesson-view";
import { useQuery } from "@/lib/hooks";

export type MapTopic = { id: string; name: string; kind: string; co?: string | null; btl?: number | null; sections: string[];
  covers: { name: string; why: string }[]; direct: { id: string; why: string }[]; all: string[]; used_by: string[] };
export type SyllabusMapT = {
  cos: { code: string; text: string; btl?: number | null }[];
  modules: { id: string; name: string; cos: string[]; weeks: { id: string; name: string; syllabus?: string | null; practical?: string | null;
    milestone?: string | null; topics: MapTopic[] }[] }[];
  earlier: { id: string; name: string; topics: MapTopic[] }[];
  names: Record<string, string>; links: number; evidence_missing: number;
};

const LEVEL = ["", "Remember", "Understand", "Apply", "Analyse", "Evaluate", "Create"];
const weekNo = (id: string) => id.replace(/^WK/, "");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** The course on one page: one column per CO, its weeks and syllabus topics as the course page states them, and the earlier-course
 * topics it builds on. Choosing a topic marks what it needs first and what it leads on to; nothing else is drawn. Prints on A3. */
export function SyllabusMap({ data, topicHref, examHref, notesFor }: { data: SyllabusMapT; topicHref?: (id: string) => string; examHref?: (id: string) => string;
  notesFor?: (id: string) => Promise<Lesson | null> }) {
  const [sel, setSel] = useState<string | null>(null);
  const topics = useMemo(() => {
    const m = new Map<string, MapTopic & { where: string }>();
    for (const mod of data.modules) for (const w of mod.weeks) for (const t of w.topics) m.set(t.id, { ...t, where: `Week ${weekNo(w.id)}` });
    for (const c of data.earlier) for (const t of c.topics) m.set(t.id, { ...t, where: c.name });
    return m;
  }, [data]);
  const cur = sel ? topics.get(sel) : undefined;
  const direct = new Set(cur?.direct.map((d) => d.id));
  const all = new Set(cur?.all);
  const next = new Set(cur?.used_by);
  const role = (id: string) => !cur ? "plain" : id === sel ? "selected" : direct.has(id) ? "direct" : all.has(id) ? "indirect" : next.has(id) ? "next" : "dim";
  const cls: Record<string, string> = {
    plain: "border-line bg-white hover:border-teal",
    selected: "border-ink bg-ink text-white",
    direct: "border-teal bg-teal-soft ring-2 ring-teal",
    indirect: "border-dashed border-teal bg-white",
    next: "border-lavender-strong bg-lavender",
    dim: "border-line bg-white opacity-40",
  };
  const chip = (t: MapTopic) => (
    <li key={t.id}>
      <button type="button" aria-pressed={t.id === sel} onClick={() => setSel(t.id === sel ? null : t.id)}
        className={`w-full rounded-lg border text-left leading-snug transition-colors focus-visible:outline-2 focus-visible:outline-teal px-2.5 py-1.5 text-sm ${cls[role(t.id)]}`}>
        {cap(t.name)}
      </button>
    </li>
  );
  const coOf = (code: string) => data.modules.filter((m) => m.cos.includes(code));
  const subjectOf = useMemo(() => new Map(data.earlier.flatMap((c) => c.topics.map((t) => [t.id, c.name] as const))), [data]);
  /** Earlier-course subjects a CO's topics build on, with the parts used. */
  const before = (code: string) => {
    const g = new Map<string, Set<string>>();
    for (const mod of coOf(code)) for (const w of mod.weeks) for (const t of w.topics) for (const d of t.direct) {
      const s = subjectOf.get(d.id);
      if (s) g.set(s, (g.get(s) ?? new Set()).add(d.id));
    }
    return [...g];
  };
  const uses = (t: MapTopic) => t.used_by.length;

  return (
    <div className="syllabus-map">
      <style>{"@media print { @page { size: A3 landscape; margin: 10mm } header.sticky, nav, aside, .no-print { display: none !important } main header { display: flex !important } .syllabus-map { font-size: 9pt } }"}</style>

      <section aria-labelledby="earlier-h" className="mb-5 rounded-2xl border border-line bg-white p-4">
        <h2 id="earlier-h" className="font-bold">What students bring from earlier courses</h2>
        <p className="mb-3 text-sm text-muted">Only the parts this course uses. The number shows how many topics here build on it.</p>
        <div className="grid gap-3 md:grid-cols-3">
          {data.earlier.map((c) => (
            <div key={c.id}>
              <h3 className="mb-1.5 text-sm font-semibold">{c.name}</h3>
              <ul className="flex flex-wrap gap-1.5">
                {c.topics.filter((t) => uses(t) > 0).map((t) => (
                  <li key={t.id}>
                    <button type="button" aria-pressed={t.id === sel} onClick={() => setSel(t.id === sel ? null : t.id)}
                      className={`rounded-full border px-2.5 py-1 text-xs focus-visible:outline-2 focus-visible:outline-teal ${cls[role(t.id)]}`}>
                      {t.name} <span className="font-semibold">{uses(t)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      <div className="no-print mb-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted" aria-label="Key">
        <span className="font-semibold text-ink">{cur ? `Showing: ${cap(cur.name)}` : "Choose any topic to see what it needs first"}</span>
        <span className="flex items-center gap-1.5"><i className="h-3 w-5 rounded border border-teal bg-teal-soft ring-2 ring-teal" />required first</span>
        <span className="flex items-center gap-1.5"><i className="h-3 w-5 rounded border border-dashed border-teal bg-white" />required earlier (through another topic)</span>
        <span className="flex items-center gap-1.5"><i className="h-3 w-5 rounded border border-lavender-strong bg-lavender" />leads on to</span>
        <button type="button" onClick={() => window.print()} className="ml-auto rounded-lg border border-line bg-white px-3 py-1.5 font-semibold text-ink hover:border-teal">Print on A3</button>
      </div>

      <div className="overflow-x-auto pb-2">
        <div className="grid min-w-[62rem] grid-cols-6 gap-2">
          {data.cos.map((co) => (
            <section key={co.code} aria-label={co.code} className="flex flex-col rounded-2xl border border-line bg-white">
              <div className="rounded-t-2xl border-b border-line bg-canvas p-3">
                <p className="flex items-baseline justify-between"><span className="text-lg font-extrabold text-ink">{co.code}</span>
                  {co.btl ? <span className="text-xs text-muted">{LEVEL[co.btl]} level (L{co.btl})</span> : null}</p>
                <p className="mt-1 text-xs leading-snug text-ink">{co.text}</p>
              </div>
              <div className="border-b border-line px-3 py-2 text-xs">
                <p className="font-semibold text-ink">Know first from earlier courses</p>
                {before(co.code).length ? before(co.code).map(([s, ids]) => (
                  <p key={s} className="mt-1 leading-snug"><span className="font-semibold text-teal-strong">{s.replace(/^[A-Z]\d+\s+/, "")}:</span>{" "}
                    {[...ids].map((id, i) => <span key={id}>{i > 0 && ", "}<button type="button" onClick={() => setSel(id)} className="underline decoration-teal/40 underline-offset-2 hover:text-teal">{data.names[id] ?? id}</button></span>)}</p>
                )) : <p className="mt-1 text-muted">Nothing; this CO starts here.</p>}
              </div>
              {coOf(co.code).map((mod) => (
                <div key={mod.id} className="p-2.5 pt-2">
                  <p className="mb-2 text-xs font-semibold text-teal-strong">{mod.name}</p>
                  {mod.weeks.map((w) => (
                    <div key={w.id} className="mb-3">
                      <h3 className="mb-1 text-sm font-bold">Week {weekNo(w.id)}</h3>
                      <ul className="space-y-1">{w.topics.map((t) => chip(t))}</ul>
                      {w.practical && <p className="mt-1.5 text-xs text-muted"><span className="font-semibold">Lab:</span> {w.practical}</p>}
                      {w.milestone && <p className="text-xs text-muted"><span className="font-semibold">Hand in:</span> {w.milestone}</p>}
                    </div>
                  ))}
                </div>
              ))}
            </section>
          ))}
        </div>
      </div>

      {cur && (
        <aside aria-label={`About ${cur.name}`} className="no-print fixed inset-y-0 right-0 z-30 w-full max-w-3xl overflow-y-auto border-l border-line bg-white p-5 shadow-xl">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs text-muted">{cur.co ? `${cur.co}, ` : ""}{cur.where}</p>
              <h2 className="text-lg font-bold leading-snug">{cap(cur.name)}</h2>
            </div>
            <button type="button" onClick={() => setSel(null)} className="rounded-lg border border-line px-2.5 py-1 text-sm hover:border-teal">Close</button>
          </div>
          {cur.sections.length > 0 && (
            <div className="mt-4"><h3 className="text-sm font-semibold">Where it is taught on the course page</h3>
              <ul className="mt-1 list-disc pl-5 text-sm">{cur.sections.map((s) => <li key={s}>{s}</li>)}</ul></div>
          )}
          <PrereqTable cur={cur} names={data.names} topics={topics} onPick={setSel} notesFor={notesFor} />
          {cur.used_by.length > 0 && (
            <div className="mt-4"><h3 className="text-sm font-semibold">Leads on to</h3>
              <ul className="mt-1 space-y-1">{cur.used_by.map((id) => (
                <li key={id}><button type="button" onClick={() => setSel(id)} className="text-left text-sm text-teal hover:underline">{cap(data.names[id] ?? id)}</button></li>))}</ul></div>
          )}
          {cur.covers.length > 0 && (
            <div className="mt-4"><h3 className="text-sm font-semibold">Also covered here</h3>
              <ul className="mt-1 list-disc pl-5 text-sm">{cur.covers.map((c) => <li key={c.name}>{c.name}</li>)}</ul></div>
          )}
          {topicHref && cur.kind === "concept" && (
            <div className="mt-5 flex flex-wrap gap-2">
              <Link href={topicHref(cur.id)} className="inline-block rounded-lg bg-teal px-4 py-2 text-sm font-semibold text-white hover:bg-teal-strong">Open the notes</Link>
              {examHref && <Link href={examHref(cur.id)} className="inline-block rounded-lg border border-line bg-white px-4 py-2 text-sm font-semibold hover:border-teal">Take the topic exam</Link>}
            </div>
          )}
        </aside>
      )}
    </div>
  );
}

/** What a topic needs, as one table: each prerequisite, where it comes from, whether it is required directly or through another topic, why,
 * and its notes in place. */
function PrereqTable({ cur, names, topics, onPick, notesFor }: { cur: MapTopic; names: Record<string, string>;
  topics: Map<string, MapTopic & { where: string }>; onPick: (id: string) => void; notesFor?: (id: string) => Promise<Lesson | null> }) {
  const [open, setOpen] = useState<string | null>(null);
  const direct = new Set(cur.direct.map((d) => d.id));
  const name = (id: string) => cap(names[id] ?? id);
  const rows = [
    ...cur.direct.map((d) => { const [why, evidence] = d.why.split(" | "); return { id: d.id, direct: true, why, evidence }; }),
    ...cur.all.filter((id) => !direct.has(id)).map((id) => {
      const via = cur.direct.find((d) => topics.get(d.id)?.all.includes(id))?.id;
      return { id, direct: false, why: via ? `Needed for ${name(via)}` : "Needed by an earlier topic", evidence: "" };
    }),
  ];
  return (
    <div className="mt-5">
      <h3 className="text-sm font-semibold">Prerequisites for this topic</h3>
      {!rows.length ? <p className="mt-1 rounded-lg bg-canvas p-3 text-sm">None required. This topic is a starting point: you can begin here.</p> : (
        <div className="mt-2 overflow-x-auto rounded-xl border border-line">
          <table className="w-full border-collapse text-sm">
            <thead className="bg-ink text-left text-white">
              <tr>{["#", "Topic to know first", "Comes from", "Required?", "Why it is needed", "Notes"].map((h) => <th key={h} scope="col" className="px-2.5 py-2 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {rows.flatMap((r, i) => {
                const t = topics.get(r.id);
                const row = (
                  <tr key={r.id} className={`border-t border-line align-top ${r.direct ? "bg-teal-soft/60" : "bg-white"}`}>
                    <td className="px-2.5 py-2 text-muted">{i + 1}</td>
                    <td className="px-2.5 py-2"><button type="button" onClick={() => onPick(r.id)} className="text-left font-semibold text-ink hover:underline">{name(r.id)}</button></td>
                    <td className="px-2.5 py-2">{t?.kind === "foundation" ? "Earlier course" : "This course"}<span className="block text-xs text-muted">{t?.where.replace(/^[A-Z]\d+\s+/, "")}</span></td>
                    <td className="px-2.5 py-2">{r.direct
                      ? <span className="whitespace-nowrap rounded-full bg-teal px-2 py-0.5 text-xs font-semibold text-white">Yes, directly</span>
                      : <span className="whitespace-nowrap rounded-full border border-dashed border-teal px-2 py-0.5 text-xs font-semibold text-teal-strong">Yes, through another topic</span>}</td>
                    <td className="px-2.5 py-2">{r.why}{r.evidence && <span className="mt-0.5 block text-xs text-muted">Course page: {r.evidence}</span>}</td>
                    <td className="px-2.5 py-2">{notesFor && <button type="button" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}
                      className="whitespace-nowrap rounded-lg border border-line bg-white px-2 py-1 text-xs font-semibold text-teal-strong hover:border-teal">{open === r.id ? "Hide" : "Read"}</button>}</td>
                  </tr>
                );
                return open === r.id && notesFor
                  ? [row, <tr key={`${r.id}-notes`} className="border-t border-line"><td colSpan={6} className="bg-canvas p-3"><NotesBody id={r.id} load={notesFor} /></td></tr>]
                  : [row];
              })}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 0 && <p className="mt-2 text-xs text-muted">&ldquo;Yes, directly&rdquo;: this topic uses it. &ldquo;Yes, through another topic&rdquo;: one of those needs it. Press Read to open its notes here.</p>}
    </div>
  );
}

function NotesBody({ id, load }: { id: string; load: (id: string) => Promise<Lesson | null> }) {
  const q = useQuery(`prereq-notes:${id}`, () => load(id));
  return q.loading ? <p className="text-sm text-muted">Loading the notes…</p> : q.error ? <p className="text-sm text-st-support">Could not load the notes.</p>
    : q.data ? <div className="rounded-lg bg-white p-3"><LessonView lesson={q.data} /></div> : <p className="text-sm text-muted">Notes for this topic are not published yet.</p>;
}

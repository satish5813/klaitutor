"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useContext, useMemo, useRef, useState } from "react";
import { StudentShell } from "@/components/shell";
import { Button, DemoLabel, ErrorState, Loading, StatusLegend, StatusPill, type Status, inputCls } from "@/components/ui";
import { call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { LocaleCtx } from "@/lib/i18n";
import { type MapData, type MapNode, LEARNABLE, index } from "@/lib/map";

type Ctx = MapNode & {
  what: string | null; why: string | null; where_used: string[]; expected_output: string | null; group: string | null;
  prerequisites: { id: string; name: string; status: Status }[]; dependents: { id: string; name: string; status: Status }[];
  outcomes: { co: string | null; po_status: string; po: { po: string; approved: boolean }[] }; estimated_minutes: number | null; missing: string[];
  actions: { kind: string; available: boolean; reason: string | null; format?: string | null; methods?: string[] }[]; access: { note: string };
};
const ACTION_LABEL: Record<string, string> = { learn: "Learn", resume: "Resume", assess: "Check what I know", alternative: "Try another way", practice: "Practise", review: "Review", next: "Go to what this unlocks", none: "Not ready yet" };
const GAP = new Set(["support", "developing"]);

function href(o: string, kind: string, node: string, extra?: { format?: string | null; method?: string; unmet?: string[] }) {
  switch (kind) {
    case "learn": return `/study/${o}/lesson/${node}`;
    case "resume": return `/study/${o}/lesson/${node}${extra?.format ? `?format=${extra.format}` : ""}`;
    case "alternative": return `/study/${o}/lesson/${node}?format=${extra?.method ?? "lesson"}`;
    case "assess": return `/diagnostic?offering=${o}&node=${node}`;
    case "practice": return `/practice?offering=${o}&node=${node}`;
    case "review": return `/study/${o}/lesson/${extra?.unmet?.[0] ?? node}`;
    default: return null;
  }
}

function Inspector({ o, id, data, onSelect, onClose }: { o: string; id: string; data: MapData; onSelect: (id: string) => void; onClose?: () => void }) {
  const n = data.nodes.find((x) => x.id === id);
  const learnable = !!n && LEARNABLE.has(n.kind);
  const q = useQuery(learnable ? `ctx:${o}:${id}` : null, () => call<Ctx>("GET", `/api/v1/nodes/${id}/context?offering_id=${o}`));
  const { locale } = useContext(LocaleCtx);
  if (!n) return null;
  const title = locale === "te" && n.name_te ? n.name_te : n.name;
  if (!learnable) {
    const kids = data.nodes.filter((x) => LEARNABLE.has(x.kind) && index(data).branch(x.id) === n.id);
    return (
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">{n.kind === "course" ? "Course" : n.kind === "cluster" ? "Foundation skills" : `Module ${n.id.slice(1)}`}</p>
        <h2 className="mt-1 text-xl font-bold">{title}</h2>
        {kids.length > 0 && <ul className="mt-3 space-y-1">{kids.map((k) => <li key={k.id}><button className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1 text-left text-sm hover:bg-canvas" onClick={() => onSelect(k.id)}><span>{k.name}{k.week ? <span className="text-xs text-muted"> · Week {k.week}</span> : null}</span>{k.status && <StatusPill status={k.status} compact />}</button></li>)}</ul>}
        {n.kind === "course" && <p className="mt-2 text-sm text-muted">Choose a module or a foundation cluster to open it.</p>}
      </div>
    );
  }
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const c = q.data!;
  const act = c.action!;
  const primary = act.kind === "next" ? null : href(o, act.kind, act.node, { method: act.method, unmet: [act.node] });
  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-2">
        <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">{c.id} · {c.co ? `${c.co} · target level ${c.target_btl}` : c.group}</p><h2 className="mt-1 text-xl font-bold" lang={locale}>{title}</h2></div>
        {onClose && <button onClick={onClose} aria-label="Close details" className="rounded-lg p-2 text-muted hover:bg-canvas">✕</button>}
      </div>
      <div className="flex flex-wrap items-center gap-2"><StatusPill status={c.status ?? "unknown"} /><span className="text-xs text-muted">{c.evidence ? `${c.evidence} piece(s) of evidence${c.level ? ` · shown at level ${c.level}` : ""}` : "No evidence yet"}</span></div>
      <section className="rounded-xl border border-teal/30 bg-teal/5 p-3">
        <p className="text-xs font-bold uppercase text-teal">Next step</p>
        <p className="mt-1 text-sm">{act.reason}</p>
        {primary ? <Link href={primary} className="mt-2 inline-flex min-h-11 items-center rounded-xl bg-teal px-4 py-2 font-semibold text-white hover:bg-teal-strong">{ACTION_LABEL[act.kind]}{act.kind === "review" && act.node !== c.id ? `: ${data.nodes.find((x) => x.id === act.node)?.name}` : ""} →</Link>
          : act.kind === "next" && c.dependents[0] ? <Button className="mt-2" variant="primary" onClick={() => onSelect(c.dependents[0].id)}>{ACTION_LABEL.next}: {c.dependents[0].name}</Button> : null}
      </section>
      {c.what && <section><h3 className="text-xs font-bold uppercase text-muted">What</h3><p className="text-sm">{c.what}</p></section>}
      {c.why && <section><h3 className="text-xs font-bold uppercase text-muted">Why it matters</h3><p className="text-sm">{c.why}</p></section>}
      {c.where_used.length > 0 && <section><h3 className="text-xs font-bold uppercase text-muted">Where it is used</h3><ul className="list-disc pl-5 text-sm">{c.where_used.map((w) => <li key={w}>{w}</li>)}</ul></section>}
      {c.expected_output && <section><h3 className="text-xs font-bold uppercase text-muted">You will be able to</h3><p className="text-sm">{c.expected_output}</p></section>}
      <section><h3 className="text-xs font-bold uppercase text-muted">Builds on</h3>
        {c.prerequisites.length ? <ul className="mt-1 space-y-1">{c.prerequisites.map((p) => (
          <li key={p.id} className="flex items-center justify-between gap-2 text-sm"><button className="text-left underline-offset-2 hover:underline" onClick={() => onSelect(p.id)}>{p.name}</button>
            <span className="flex items-center gap-1"><StatusPill status={p.status} compact /><Link className="text-xs font-semibold text-teal" href={`/study/${o}/lesson/${p.id}`}>Review</Link></span></li>))}</ul> : <p className="text-sm text-muted">Entry skill — nothing required first.</p>}
      </section>
      <section><h3 className="text-xs font-bold uppercase text-muted">Ways in</h3>
        <ul className="mt-1 grid grid-cols-2 gap-2">{c.actions.map((a) => {
          const h = href(o, a.kind, c.id, { format: a.format, method: a.methods?.[0], unmet: c.unmet });
          return <li key={a.kind}>{a.available && h ? <Link href={h} className="flex min-h-11 items-center justify-center rounded-xl border border-line bg-white px-2 text-center text-sm font-semibold hover:border-teal hover:text-teal">{ACTION_LABEL[a.kind]}</Link>
            : <span title={a.reason ?? ""} className="flex min-h-11 flex-col items-center justify-center rounded-xl border border-dashed border-line px-2 text-center text-xs text-muted">{ACTION_LABEL[a.kind]}<span className="text-[10px]">{a.reason}</span></span>}</li>;
        })}</ul>
      </section>
      <section className="text-sm"><h3 className="text-xs font-bold uppercase text-muted">Materials</h3>
        {c.material && c.material !== "ready" && <p className="font-semibold text-st-developing">{MATERIAL[c.material]}</p>}
        <p>{[["lessons", "notes"], ["slides", "slides"], ["alternatives", "activities"], ["practice_items", "practice questions"]].map(([k, l]) => `${c.assets?.[k as keyof NonNullable<MapNode["assets"]>] ?? 0} ${l}`).join(" · ")}</p>
        {c.missing.length > 0 && <p className="text-xs text-muted">Not available yet: {c.missing.join(", ")}.</p>}
        {c.estimated_minutes && <p className="text-xs text-muted">About {c.estimated_minutes} min of activities.</p>}
      </section>
      <section className="text-xs text-muted"><p>{c.outcomes.co ? `Course outcome ${c.outcomes.co}. ` : ""}Programme outcome mapping: {c.outcomes.po_status}.</p><p className="mt-1">{c.access.note}</p></section>
    </div>
  );
}

function Tree({ data, sel, onSelect, gapsOnly }: { data: MapData; sel: string; onSelect: (id: string) => void; gapsOnly?: boolean }) {
  const idx = useMemo(() => index(data), [data]);
  const isGap = (n: MapNode) => (n.status && GAP.has(n.status)) || (n.unmet?.length ?? 0) > 0;
  // "gaps only" keeps the topics that need work and the modules that hold them, all opened
  const keep = (n: MapNode): boolean => !gapsOnly || (LEARNABLE.has(n.kind) ? isGap(n) : data.nodes.some((k) => k.parent === n.id && keep(k)));
  const [open, setOpen] = useState<Set<string>>(() => gapsOnly ? new Set(data.nodes.map((n) => n.id)) : new Set([data.root, idx.branch(sel) ?? ""]));
  const children = (id: string) => data.nodes.filter((n) => n.parent === id && keep(n));
  const demoTopics = (id: string): number => (idx.byId.get(id)?.demo_media ? 1 : 0) + data.nodes.filter((k) => k.parent === id).reduce((t, k) => t + demoTopics(k.id), 0);
  const ref = useRef<HTMLUListElement>(null);
  const toggle = (id: string, v?: boolean) => setOpen((s) => { const n = new Set(s); if (v ?? !n.has(id)) n.add(id); else n.delete(id); return n; });
  const onKey = (e: React.KeyboardEvent, id: string, hasKids: boolean) => {
    const items = [...(ref.current?.querySelectorAll<HTMLElement>("[role=treeitem] > button") ?? [])];
    const i = items.indexOf(e.target as HTMLElement);
    if (e.key === "ArrowDown") { items[i + 1]?.focus(); e.preventDefault(); }
    if (e.key === "ArrowUp") { items[i - 1]?.focus(); e.preventDefault(); }
    if (e.key === "ArrowRight" && hasKids) toggle(id, true);
    if (e.key === "ArrowLeft" && hasKids) toggle(id, false);
  };
  const render = (id: string, depth: number): React.ReactNode => {
    const n = idx.byId.get(id)!;
    const kids = children(id);
    const expanded = open.has(id);
    return (
      <li key={id} role="treeitem" aria-expanded={kids.length ? expanded : undefined} aria-selected={id === sel} aria-level={depth}>
        <button onKeyDown={(e) => onKey(e, id, kids.length > 0)} onClick={() => { onSelect(id); if (kids.length) toggle(id); }}
          className={`flex min-h-11 w-full items-center justify-between gap-2 rounded-lg px-2 text-left text-sm hover:bg-canvas ${id === sel ? "bg-teal/10 font-semibold" : ""}`} style={{ paddingLeft: depth * 14 }}>
          <span>{kids.length ? <span aria-hidden="true" className="mr-1 inline-block w-3">{expanded ? "▾" : "▸"}</span> : <span className="mr-1 inline-block w-3" />}{n.name}{n.kind === "concept" || n.kind === "foundation" ? <span className="ml-1 font-mono text-[11px] text-muted">{n.id}</span> : null}</span>
          <span className="flex shrink-0 items-center gap-1">{demoTopics(id) > 0 && <span className="rounded-full bg-violet-700 px-2 py-0.5 text-[11px] font-bold text-white">{n.demo_media ? `Demo${n.demo_media.videos ? ` ▶${n.demo_media.videos}` : ""}${n.demo_media.pictures ? ` 🖼${n.demo_media.pictures}` : ""}` : `Demo ×${demoTopics(id)}`}</span>}{n.material && n.material !== "ready" && <span className="rounded border border-dashed border-line px-1 text-[11px] text-muted">{MATERIAL[n.material]}</span>}
            {n.status && <StatusPill status={n.status} compact />}</span>
        </button>
        {kids.length > 0 && expanded && <ul role="group">{kids.map((k) => render(k.id, depth + 1))}</ul>}
      </li>
    );
  };
  return <ul ref={ref} role="tree" aria-label="All topics" className="text-ink">{render(data.root, 1)}</ul>;
}

function StudyMap() {
  const { offering } = useParams<{ offering: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const q = useQuery(`map:${offering}`, () => call<MapData>("GET", `/api/v1/offerings/${offering}/my-map`));
  const enr = useQuery("enrollments", () => call<{ offering_id: string; course_code: string; course_title: string }[]>("GET", "/api/v1/me/enrollments"));
  const [gaps, setGaps] = useState(false);
  const [sheet, setSheet] = useState(() => params.has("node"));
  const [search, setSearch] = useState("");
  const data = q.data;
  const idx = useMemo(() => (data ? index(data) : null), [data]);
  const sel = params.get("node") ?? data?.current_node ?? data?.root ?? "";
  const go = useCallback((node: string) => { setSheet(true); router.push(`?node=${encodeURIComponent(node)}`, { scroll: false }); }, [router]);
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = data!;
  const selNode = idx!.byId.get(sel);
  const jump = (text: string) => { const t = text.toLowerCase(); const n = d.nodes.find((x) => x.id.toLowerCase() === t.split(" ")[0] || x.name.toLowerCase() === t) ?? d.nodes.find((x) => x.name.toLowerCase().includes(t)); if (n) { go(n.id); setSearch(""); } };
  return (
    <div className="flex h-[calc(100dvh-9rem)] min-h-[520px] flex-col gap-3 md:h-[calc(100dvh-6.5rem)]">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="sr-only">{d.course.title}: all topics</h1>
        <nav aria-label="Breadcrumb" className="min-w-0 text-sm text-muted"><ol className="flex flex-wrap items-center gap-1">{d.programme.map((x) => <li key={x.kind}>{x.name} ›</li>)}<li className="font-semibold text-ink">{d.course.code} · {d.course.title}</li></ol></nav>
        {d.version.is_demo && <DemoLabel />}
        <Link href={`/study/${offering}/syllabus`} className="rounded-lg border border-teal bg-teal-soft px-3 py-1 text-sm font-semibold text-teal-strong hover:bg-teal hover:text-white">Syllabus by CO</Link>
        {(enr.data?.length ?? 0) > 1 && <select aria-label="Switch course" className="rounded-lg border border-line bg-white px-2 py-1 text-sm" value={offering} onChange={(e) => router.push(`/study/${e.target.value}`)}>{enr.data!.map((x) => <option key={x.offering_id} value={x.offering_id}>{x.course_code} · {x.course_title}</option>)}</select>}
        <form role="search" className="ml-auto flex gap-1" onSubmit={(e) => { e.preventDefault(); jump(search); }}>
          <input aria-label="Find a topic" list="map-nodes" placeholder="Find a topic…" className={`${inputCls} max-w-56 py-1.5`} value={search} onChange={(e) => setSearch(e.target.value)} />
          <datalist id="map-nodes">{d.nodes.filter((n) => LEARNABLE.has(n.kind)).map((n) => <option key={n.id} value={`${n.id} · ${n.name}`} />)}</datalist>
          <Button size="sm" type="submit">Go</Button>
        </form>
      </header>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label className="flex items-center gap-1"><input type="checkbox" checked={gaps} onChange={(e) => setGaps(e.target.checked)} /> Show gaps only</label>
        <span className="ml-auto text-xs text-muted">{d.summary.verified} verified · {d.summary.developing + d.summary.learning} in progress · {d.summary.support} need support · {d.summary.unknown} not yet checked</span>
      </div>
      <div className="flex min-h-0 flex-1 gap-3">
        <div className="min-w-0 flex-1 overflow-auto rounded-2xl border border-line bg-white p-2"><Tree key={String(gaps)} data={d} sel={sel} gapsOnly={gaps} onSelect={(id) => go(id)} /></div>
        <aside aria-label="Details" className="hidden w-[340px] shrink-0 overflow-auto rounded-2xl border border-line bg-surface p-4 md:block"><Inspector o={offering} id={sel} data={d} onSelect={(id) => go(id)} /></aside>
      </div>
      <details className="text-xs"><summary className="cursor-pointer font-semibold">What the colours mean</summary><div className="mt-2 space-y-2"><StatusLegend /><p className="text-muted">Status shows what your evidence says, not what you are allowed to open. All notes stay readable.</p></div></details>
      {sheet && selNode && (
        <div role="dialog" aria-label="Topic details" className="fixed inset-x-0 bottom-0 z-40 max-h-[70dvh] overflow-auto rounded-t-2xl border-t border-line bg-surface p-4 pb-24 shadow-2xl md:hidden">
          <div aria-hidden="true" className="mx-auto mb-2 h-1.5 w-10 rounded-full bg-line" />
          <Inspector o={offering} id={sel} data={d} onSelect={(id) => go(id)} onClose={() => setSheet(false)} />
        </div>
      )}
      {!sheet && selNode && <Button className="fixed bottom-20 right-4 z-40 md:hidden" variant="primary" onClick={() => setSheet(true)}>Details: {selNode.name}</Button>}
      <p className="sr-only" aria-live="polite">{selNode ? `Selected ${selNode.name}` : ""}</p>
    </div>
  );
}

const MATERIAL = { ready: "Ready", partial: "Partly ready", in_preparation: "Material in preparation" } as const;

export default function Page() {
  return <StudentShell wide><Suspense fallback={<Loading />}><StudyMap /></Suspense></StudentShell>;
}

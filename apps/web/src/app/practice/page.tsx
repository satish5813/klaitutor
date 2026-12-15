"use client";
import Link from "next/link";
import { ChevronDown, FileText, GraduationCap, PencilLine } from "lucide-react";
import { Ladder, STATE_LABEL, type TopicState } from "@/components/ladder";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import type { Suggestion } from "@/components/help-dialog";
import { PracticePanel } from "@/components/practice-panel";
import { StudentShell } from "@/components/shell";
import type { SyllabusMapT } from "@/components/syllabus-map";
import { Badge, Button, Card, Dialog, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { useT } from "@/lib/i18n";
import type { MapData } from "@/lib/map";

type Item = { id: string; title: string; kind: string; controlled: boolean; questions: number; nodes: string[]; duration_min: number | null; max_attempts: number | null;
  used: number; in_progress: string | null; last: number | null; last_id: string | null; awaiting_release: boolean; proctoring?: { mode: string } };
type List = { accommodations: { extra_time_pct?: number }; items: Item[] };
type Enr = { offering_id: string; course_code: string; course_title: string };

type Review = { id: string; test: string; status: string; summary: string; decision_note: string | null; appeal: { text: string; decision?: string; note?: string } | null };

function MyReviews() {
  const q = useQuery("me-incidents", () => call<Review[]>("GET", "/api/v1/me/incidents"));
  const [text, setText] = useState<Record<string, string>>({});
  const [err, setErr] = useState<ApiErr>();
  if (!q.data?.length) return null;
  const STATUS: Record<string, string> = { open: "Being reviewed", no_issue: "No issue found", follow_up: "Your teacher wants to follow up", appealed: "Appeal sent", closed: "Closed" };
  return (
    <Card aria-label="Test session reviews" className="mt-4"><h2 className="font-bold">Test session reviews</h2>
      <p className="text-xs text-muted">Reviews are decided by people and never change your marks automatically.</p>
      <ul className="mt-2 space-y-2">{q.data.map((r) => (
        <li key={r.id} className="rounded-lg border border-line p-2 text-sm"><p className="font-medium">{r.test} · {STATUS[r.status]}</p><p>{r.summary}</p>
          {r.decision_note && <p>Decision: {r.decision_note}</p>}
          {r.appeal?.decision && <p>Appeal {r.appeal.decision === "upheld" ? "upheld" : "not upheld"}: {r.appeal.note}</p>}
          {r.status === "follow_up" && <form className="mt-1 space-y-1" onSubmit={async (e) => { e.preventDefault(); setErr(undefined);
            try { await call("POST", `/api/v1/incidents/${r.id}/appeal`, { text: text[r.id] ?? "" }); q.reload(); } catch (x) { setErr(x as ApiErr); } }}>
            <label className="block">Appeal, in your own words<textarea rows={2} className={inputCls} value={text[r.id] ?? ""} onChange={(e) => setText({ ...text, [r.id]: e.target.value })} /></label>
            <Button size="sm">Send appeal</Button></form>}</li>))}</ul>
      {err && <ErrorState error={err} />}
    </Card>
  );
}

const KIND: Record<string, string> = { micro: "Micro-check", topic: "Topic test", module: "Module test", major: "Major test", final: "Final exam" };

function Row({ it, name, onStart, busy }: { it: Item; name: (n: string) => string; onStart: (it: Item) => void; busy: boolean }) {
  const left = it.max_attempts === null ? null : it.max_attempts - it.used;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="font-semibold">{it.title} <Badge tone={it.controlled ? "lavender" : "teal"}>{KIND[it.kind] ?? it.kind}</Badge></p>
        <p className="text-xs text-muted">{it.nodes.map(name).join(" · ")} · {it.questions} question{it.questions === 1 ? "" : "s"}
          {it.duration_min ? ` · ${it.duration_min} min` : " · untimed"}{left === null ? " · unlimited tries" : ` · ${left} of ${it.max_attempts} attempt(s) left`}</p>
        {it.last !== null && <p className="text-xs">Last result: <b>{it.last}%</b> {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>review</Link>}</p>}
        {it.awaiting_release && <p className="text-xs">Submitted · results after your teacher releases them {it.last_id && <Link className="text-teal underline" href={`/exam/${it.last_id}`}>view</Link>}</p>}
      </div>
      {it.in_progress ? <Link href={`/exam/${it.in_progress}`} className="inline-flex min-h-11 items-center rounded-xl bg-teal px-4 font-semibold text-white hover:bg-teal-strong">Continue</Link>
        : left === 0 ? <span className="text-sm text-muted">No attempts left</span>
        : <Button variant={it.controlled ? "secondary" : "primary"} disabled={busy} onClick={() => onStart(it)}>{it.used && !it.controlled ? "Try again" : "Start"}</Button>}
    </li>
  );
}

type HomeT = { weeks: { name: string; topics: { node: string; status: TopicState; passed: number; stopped_at: string | null }[] }[] };

/** Every syllabus topic by CO: where you are on its Easy · Medium · Hard ladder, what to read first, and the three things to do. */
function Topics({ o }: { o: string }) {
  const q = useQuery(`syllabus-map:${o}`, () => call<SyllabusMapT>("GET", `/api/v1/offerings/${o}/syllabus-map`));
  const home = useQuery(`home:${o}`, () => call<HomeT>("GET", `/api/v1/me/home?offering_id=${o}`));
  if (!q.data?.cos.length) return null;
  const d = q.data;
  const mine = Object.fromEntries((home.data?.weeks ?? []).flatMap((w) => w.topics.map((t) => [t.node, t])));
  const btn = "inline-flex min-h-10 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-sm font-semibold";
  return (
    <section aria-labelledby="tbt" className="space-y-3">
      <div>
        <h2 id="tbt" className="text-xl font-bold">Topic by topic</h2>
        <p className="mt-1 text-muted">Read the notes, practise Easy → Medium → Hard, then take the topic exam.</p>
      </div>
      {d.cos.map((co, k) => {
        const weeks = d.modules.filter((m) => m.cos.includes(co.code)).flatMap((m) => m.weeks).filter((w) => w.topics.some((t) => t.kind === "concept"));
        if (!weeks.length) return null;
        const topics = weeks.flatMap((w) => w.topics.filter((t) => t.kind === "concept").map((t) => ({ t, w })));
        const done = topics.filter(({ t }) => ["strong", "developing"].includes(mine[t.id]?.status)).length;
        return (
          <details key={co.code} open={k === 0} className="group rounded-2xl border border-line bg-surface">
            <summary className="flex cursor-pointer list-none items-start gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
              <span className="mt-0.5 rounded-md bg-ink px-2 py-0.5 text-sm font-bold text-white">{co.code}</span>
              <span className="min-w-0 flex-1"><span className="block font-semibold leading-snug">{co.text}</span>
                <span className="tabular block text-sm text-muted">{done} of {topics.length} topics past Medium</span></span>
              <ChevronDown aria-hidden="true" size={18} className="mt-1 shrink-0 text-muted transition-transform group-open:rotate-180" />
            </summary>
            <ul className="divide-y divide-line border-t border-line">
              {topics.map(({ t, w }) => { const m = mine[t.id]; return (
                <li key={t.id} className="grid gap-3 px-4 py-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 text-sm text-muted"><Ladder passed={m?.passed} stopped={m?.stopped_at} />
                      <span>{w.name}</span><span aria-hidden="true">·</span><span className={m?.status === "weak" ? "font-semibold text-amber-800" : ""}>{STATE_LABEL[m?.status ?? "not_started"]}</span></p>
                    <p className="mt-1 text-[17px] font-semibold leading-snug">{t.name}</p>
                    {!!t.direct.length && <p className="mt-2 flex flex-wrap items-center gap-1.5 text-sm"><span className="text-muted">Read first:</span>
                      {t.direct.map((p) => <Link key={p.id} href={`/study/${o}/lesson/${encodeURIComponent(p.id)}`} className="rounded-full border border-line bg-canvas px-2.5 py-0.5 hover:border-teal hover:text-teal">{d.names[p.id] ?? p.id}</Link>)}</p>}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Link href={`/study/${o}/lesson/${encodeURIComponent(t.id)}`} className={`${btn} border border-line hover:border-ink`}><FileText aria-hidden="true" size={16} />Notes</Link>
                    <Link href={`/practice?offering=${o}&node=${encodeURIComponent(t.id)}`} className={`${btn} bg-teal text-white hover:bg-teal-strong`}><PencilLine aria-hidden="true" size={16} />Practise</Link>
                    <Link href={`/ladder?offering=${o}&node=${encodeURIComponent(t.id)}`} className={`${btn} border border-line hover:border-ink`}><GraduationCap aria-hidden="true" size={16} />Exam</Link>
                  </div>
                </li>); })}
            </ul>
          </details>
        );
      })}
    </section>
  );
}

function Course({ o, node }: { o: string; node: string | null }) {
  const router = useRouter();
  const list = useQuery(`assess:${o}`, () => call<List>("GET", `/api/v1/offerings/${o}/assessments`));
  const map = useQuery(`map:${o}`, () => call<MapData>("GET", `/api/v1/offerings/${o}/my-map`));
  const [confirm, setConfirm] = useState<Item>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [suggest, setSuggest] = useState<Suggestion>();
  const name = (n: string) => map.data?.nodes.find((x) => x.id === n)?.name ?? n;

  const go = async (it: Item) => {
    setBusy(true); setErr(undefined);
    try { const s = await call<{ id: string }>("POST", "/api/v1/sessions", { offering_id: o, blueprint_id: it.id }); router.push(`/exam/${s.id}`); }
    catch (e) { setErr(e as ApiErr); setBusy(false); }
  };
  const start = (it: Item) => (it.proctoring && it.proctoring.mode !== "off" && !it.in_progress ? router.push(`/exam/device-check?offering=${o}&test=${it.id}`)
    : it.controlled ? setConfirm(it) : go(it));

  if (list.loading) return <Loading />;
  if (list.error) return <ErrorState error={list.error} onRetry={list.reload} />;
  const sets = list.data!.items.filter((i) => !i.controlled), tests = list.data!.items.filter((i) => i.controlled);
  const extra = list.data!.accommodations.extra_time_pct ?? 0;
  return (
    <div className="space-y-4">
      {node && (
        <Card aria-label={`Practise ${name(node)}`}>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2"><h2 className="font-bold">Practise: {name(node)}</h2>
            <Link className="text-sm text-teal underline" href={`/practice?offering=${o}`}>All topics</Link></div>
          <PracticePanel offering={o} node={node} onSuggest={setSuggest} />
          {suggest && <p className="mt-3 rounded-lg bg-canvas p-3 text-sm">{suggest.reason} <Link className="font-semibold text-teal underline" href={`/study/${o}/lesson/${node}?format=lesson`}>
            {suggest.primary ? `Try: ${suggest.primary.title}` : "Open the lesson"}</Link></p>}
        </Card>
      )}
      {err && <ErrorState error={err} />}
      {!node && <Topics o={o} />}
      <Card aria-label="Practice sets">
        <h2 className="font-bold">Practice sets and micro-checks</h2>
        <p className="text-xs text-muted">Unlimited tries. A wrong answer is a chance to learn: you see worked solutions after each set. Nothing here counts towards marks.</p>
        {sets.length ? <ul className="divide-y divide-line">{sets.map((it) => <Row key={it.id} it={it} name={name} onStart={start} busy={busy} />)}</ul>
          : <Empty title="No practice sets yet" />}
      </Card>
      <Card aria-label="Tests">
        <h2 className="font-bold">Tests</h2>
        <p className="text-xs text-muted">Timed by the server, with limited attempts. Hints and Ask Teacher pause during a test. Results appear when your teacher releases them.
          {extra > 0 && <> <b>You have {extra}% extra time.</b></>}</p>
        {tests.length ? <ul className="divide-y divide-line">{tests.map((it) => <Row key={it.id} it={it} name={name} onStart={start} busy={busy} />)}</ul>
          : <Empty title="No tests scheduled" />}
      </Card>
      <MyReviews />
      <Dialog open={!!confirm} onClose={() => setConfirm(undefined)} title={confirm ? `Start ${confirm.title}?` : ""}>
        {confirm && <div className="space-y-3 text-sm">
          <p>The timer starts now and keeps running on the server if you close the page. Your answers save as you go.</p>
          <p>{confirm.duration_min} minutes{extra ? ` + ${extra}% extra time` : ""} · {confirm.max_attempts === null ? "unlimited attempts" : `${confirm.max_attempts - confirm.used} attempt(s) left`}.</p>
          <div className="flex justify-end gap-2"><Button onClick={() => setConfirm(undefined)}>Not now</Button><Button variant="primary" disabled={busy} onClick={() => go(confirm)}>Start the test</Button></div>
        </div>}
      </Dialog>
    </div>
  );
}

function Inner() {
  const t = useT();
  const sp = useSearchParams();
  const router = useRouter();
  const enr = useQuery("enrollments", () => call<Enr[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  return (
    <StudentShell>
      <PageHeader eyebrow={t("Practice")} title={t("Practice")}>
        {(enr.data?.length ?? 0) > 1 && <select aria-label="Course" className="rounded-lg border border-line bg-white px-2 py-1" value={o}
          onChange={(e) => router.replace(`/practice?offering=${e.target.value}`)}>{enr.data!.map((x) => <option key={x.offering_id} value={x.offering_id}>{x.course_code} · {x.course_title}</option>)}</select>}
      </PageHeader>
      {enr.loading ? <Loading /> : enr.error ? <ErrorState error={enr.error} onRetry={enr.reload} /> : !o ? <Empty title="No courses yet">Practice appears once you are enrolled.</Empty>
        : <Course key={`${o}:${sp.get("node")}`} o={o} node={sp.get("node")} />}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

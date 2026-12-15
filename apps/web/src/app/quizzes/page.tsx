"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ListChecks } from "lucide-react";
import { CourseworkTabs } from "@/components/coursework-tabs";
import { StudentShell } from "@/components/shell";
import { type Item, TestRow } from "@/components/test-row";
import { Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import type { MapData } from "@/lib/map";

type List = { items: Item[] };
type Enr = { offering_id: string };

/** Practice quizzes by module: the module quiz first, then one quiz per topic in it. Untimed, unlimited, never counted. */
function Quizzes({ o }: { o: string }) {
  const router = useRouter();
  const list = useQuery(`assess:${o}`, () => call<List>("GET", `/api/v1/offerings/${o}/assessments`));
  const map = useQuery(`map:${o}`, () => call<MapData>("GET", `/api/v1/offerings/${o}/my-map`));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const name = (n: string) => map.data?.nodes.find((x) => x.id === n)?.name ?? n;
  const go = async (it: Item) => {
    setBusy(true); setErr(undefined);
    try { const s = await call<{ id: string }>("POST", "/api/v1/sessions", { offering_id: o, blueprint_id: it.id }); router.push(`/exam/${s.id}`); }
    catch (e) { setErr(e as ApiErr); setBusy(false); }
  };
  if (list.loading) return <Loading />;
  if (list.error) return <ErrorState error={list.error} onRetry={list.reload} />;
  const items = list.data!.items.filter((i) => !i.controlled);
  const modules = items.filter((i) => i.kind === "module").sort((a, b) => (a.ref ?? a.title).localeCompare(b.ref ?? b.title, undefined, { numeric: true }));
  const topics = items.filter((i) => i.kind === "topic");
  const inModule = (m: Item) => topics.filter((t) => m.nodes.includes(t.nodes[0])).sort((a, b) => m.nodes.indexOf(a.nodes[0]) - m.nodes.indexOf(b.nodes[0]));
  const loose = topics.filter((t) => !modules.some((m) => m.nodes.includes(t.nodes[0])));
  if (!modules.length && !topics.length) return <Empty icon={ListChecks} title="No quizzes yet">Your teacher has not added quizzes to this course yet.</Empty>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">Practice quizzes: untimed, as many tries as you like, and nothing here counts towards marks. After each quiz you see the worked solution for every question.</p>
      {err && <ErrorState error={err} />}
      {modules.map((m) => {
        const ts = inModule(m);
        return (
          <Card key={m.id} aria-label={m.title}>
            <ul className="-my-3"><TestRow it={m} name={name} onStart={go} busy={busy} /></ul>
            {!!ts.length && <details className="mt-3 border-t border-line pt-3">
              <summary className="cursor-pointer text-sm font-semibold text-teal">{ts.length} topic quizzes in this module</summary>
              <ul className="divide-y divide-line">{ts.map((t) => <TestRow key={t.id} it={t} name={name} onStart={go} busy={busy} />)}</ul>
            </details>}
          </Card>
        );
      })}
      {!!loose.length && <Card aria-label="Topic quizzes"><h2 className="font-bold">Topic quizzes</h2>
        <ul className="divide-y divide-line">{loose.map((t) => <TestRow key={t.id} it={t} name={name} onStart={go} busy={busy} />)}</ul></Card>}
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const enr = useQuery("enrollments", () => call<Enr[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  return (
    <StudentShell>
      <PageHeader title="Coursework" lead="Quizzes to practise with, and the work your teacher sets and marks: assignments, labs and short spoken vivas." />
      <CourseworkTabs current="/quizzes" o={o} />
      {enr.loading ? <Loading /> : enr.error ? <ErrorState error={enr.error} onRetry={enr.reload} /> : !o ? <Empty title="No courses yet" /> : <Quizzes o={o} />}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

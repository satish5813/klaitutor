"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useContext, useState } from "react";
import { CourseworkTabs } from "@/components/coursework-tabs";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";
import { LocaleCtx } from "@/lib/i18n";

type List = { practice: { node: string; name: string }[]; modules: { node: string; name: string; topics: number }[]; assessed: { assignment_id: string; title: string; ready: boolean; session: string | null; status: string | null }[];
  sessions: { id: string; kind: string; status: string; nodes: string[]; title: string | null; created_at: string }[]; transcription: { available: boolean; reason: string } };
type Enr = { offering_id: string };
const STATUS: Record<string, string> = { in_progress: "In progress", completed: "With your teacher", approved: "Reviewed" };

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const { locale } = useContext(LocaleCtx);
  const enr = useQuery("enrollments", () => call<Enr[]>("GET", "/api/v1/me/enrollments"));
  const o = sp.get("offering") ?? enr.data?.[0]?.offering_id;
  const q = useQuery(o ? `viva:list:${o}` : null, () => call<List>("GET", `/api/v1/offerings/${o}/viva`));
  const [lang, setLang] = useState<string>(locale);
  const [err, setErr] = useState<ApiErr>();
  const go = async (body: Record<string, unknown>) => {
    setErr(undefined);
    try { const s = await call<{ id: string }>("POST", "/api/v1/viva/sessions", { offering_id: o, language: lang, ...body }); router.push(`/viva/${s.id}`); }
    catch (e) { setErr(e as ApiErr); }
  };
  const name = (n: string) => q.data?.practice.find((x) => x.node === n)?.name ?? n;
  return (
    <StudentShell>
      <PageHeader title="Coursework" lead="Work your teacher sets and marks: assignments, labs and short spoken vivas.">
        <label className="text-sm">Questions in <select className="rounded-lg border border-line bg-white px-2 py-1" value={lang} onChange={(e) => setLang(e.target.value)}>
          <option value="en">English</option><option value="te">తెలుగు (where available)</option></select></label>
      </PageHeader>
      <CourseworkTabs current="/viva" o={o} />
      {enr.loading || q.loading ? <Loading /> : !o ? <Empty title="No courses yet" /> : q.error ? <ErrorState error={q.error} /> : (
        <div className="space-y-4">
          <Card><p className="text-sm">A viva is a short spoken conversation about a concept. You press record when you are ready, check the transcript, and can type instead at any time.
            Only the ideas in your answer count — not your accent, speed or pauses.</p>
            <p className="mt-1 text-xs text-muted">{q.data!.transcription.available ? "Server transcription is on." : "Server transcription is off; your browser's speech recognition (if you allow it) or typing is used."}</p></Card>
          {err && <ErrorState error={err} />}
          {!!q.data!.assessed.length && <Card aria-label="Assessed vivas"><h2 className="font-bold">Vivas on your work</h2><ul className="mt-2 divide-y divide-line">{q.data!.assessed.map((a) => (
            <li key={a.assignment_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><span>{a.title}{a.status && <> · <Badge>{STATUS[a.status]}</Badge></>}</span>
              {a.session ? <Link className="text-teal underline" href={`/viva/${a.session}`}>{a.status === "in_progress" ? "Continue" : "View"}</Link>
                : a.ready ? <Button size="sm" variant="primary" onClick={() => go({ assignment_id: a.assignment_id })}>Start viva</Button> : <span className="text-muted">Submit the work first</span>}</li>))}</ul></Card>}
          {!!q.data!.modules.length && <Card aria-label="Module vivas"><h2 className="font-bold">Module viva</h2>
            <p className="text-xs text-muted">An interview across a whole module: a question on each topic in turn, then a harder one when you get it right. About 10 to 15 minutes. Practice only, nothing is marked.</p>
            <ul className="mt-2 divide-y divide-line">{q.data!.modules.map((m) => (
              <li key={m.node} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><span><b>{m.name}</b> <span className="text-muted">· {m.topics} topics</span></span>
                <Button size="sm" variant="primary" onClick={() => go({ node_id: m.node })}>Start module viva</Button></li>))}</ul></Card>}
          <Card aria-label="Practice vivas"><h2 className="font-bold">Practise speaking about one topic</h2><p className="text-xs text-muted">Unlimited, private to you, nothing is marked.</p>
            {q.data!.practice.length ? <ul className="mt-2 max-h-80 divide-y divide-line overflow-y-auto">{q.data!.practice.map((p) => (
              <li key={p.node} className="flex items-center justify-between py-2 text-sm"><span>{p.name}</span><Button size="sm" onClick={() => go({ node_id: p.node })}>Practise</Button></li>))}</ul>
              : <p className="mt-1 text-sm text-muted">No viva questions yet.</p>}</Card>
          {!!q.data!.sessions.length && <Card aria-label="Recent"><h2 className="font-bold">Recent</h2><ul className="mt-2 text-sm">{q.data!.sessions.map((s) => (
            <li key={s.id}><Link className="text-teal underline" href={`/viva/${s.id}`}>{s.title ?? s.nodes.map(name).join(" · ")}</Link> · {s.kind === "assessed" ? "assessed" : "practice"} · {STATUS[s.status]} · {ist(s.created_at)}</li>))}</ul></Card>}
        </div>
      )}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

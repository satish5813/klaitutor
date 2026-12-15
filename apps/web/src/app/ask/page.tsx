"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useContext, useEffect, useState } from "react";
import { MessagesSquare, Send } from "lucide-react";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";
import { LocaleCtx, useT } from "@/lib/i18n";
import type { MapData } from "@/lib/map";

type Cite = { id: string; label?: string };
type Msg = { role: "learner" | "tutor" | "faculty"; text: string; source?: string; citations?: Cite[]; note?: string | null; at: string };
type Doubt = { id: string; node_id: string | null; language: string; status: string; messages: Msg[]; helpful: boolean | null; created_at: string; can_escalate?: boolean };
type Faq = { id: string; question: string; answer: string; citations: Cite[]; node_id: string | null };
type Enr = { offering_id: string; course_code: string; course_title: string };

const SOURCE: Record<string, [string, "teal" | "lavender" | "warn" | "neutral"]> = {
  faq: ["Checked answer", "teal"],
  notes: ["From your course notes", "teal"],
  ai_draft: ["Draft · not yet checked by your teacher", "warn"],
  none: ["Sent to your teacher", "lavender"],
  faculty: ["Your teacher", "lavender"],
};

function citeHref(o: string, c: Cite) {
  const m = /^lesson:([^:]+):/.exec(c.id);
  return m ? `/study/${o}/lesson/${m[1]}?format=lesson` : null;
}

function Citations({ o, list }: { o: string; list?: Cite[] }) {
  if (!list?.length) return null;
  return (
    <p className="mt-2 text-xs text-muted">Sources: {list.map((c, i) => {
      const h = citeHref(o, c);
      return <span key={c.id}>{i > 0 && " · "}{h ? <Link className="text-teal underline" href={h}>{c.label ?? c.id}</Link> : c.label ?? c.id}</span>;
    })}</p>
  );
}

function Thread({ o, d, onChange, paused }: { o: string; d: Doubt; onChange: (d: Doubt) => void; paused: boolean }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const act = async (fn: () => Promise<Doubt>) => {
    setBusy(true); setErr(undefined);
    try { onChange(await fn()); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };
  const last = [...d.messages].reverse().find((m) => m.role !== "learner");
  return (
    <Card aria-label="Conversation">
      <ol className="space-y-3">
        {d.messages.map((m, i) => (
          <li key={i} className={m.role === "learner" ? "ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-ink p-3 text-white [&_p]:text-white/90" : "max-w-[95%] rounded-2xl rounded-bl-md border border-line bg-white p-3"}>
            {m.role !== "learner" && m.source && <Badge tone={SOURCE[m.source]?.[1] ?? "neutral"}>{SOURCE[m.source]?.[0] ?? m.source}</Badge>}
            <p className="mt-1 whitespace-pre-line text-sm">{m.text}</p>
            {m.note && <p className="mt-1 text-xs text-muted">{m.note}</p>}
            <Citations o={o} list={m.citations} />
            <p className="mt-1 text-[11px] text-muted">{ist(m.at)}</p>
          </li>
        ))}
      </ol>
      {d.status === "awaiting_faculty" && <p className="mt-3 rounded-lg bg-canvas p-2 text-sm">Your teacher has this question and will reply here.</p>}
      {last && last.source !== "none" && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span>Did this answer help?</span>
          <Button size="sm" aria-pressed={d.helpful === true} disabled={busy} onClick={() => act(() => call("POST", `/api/v1/doubts/${d.id}/feedback`, { helpful: true }))}>Yes</Button>
          <Button size="sm" aria-pressed={d.helpful === false} disabled={busy} onClick={() => act(() => call("POST", `/api/v1/doubts/${d.id}/feedback`, { helpful: false }))}>No</Button>
          {d.can_escalate && <Button size="sm" variant="primary" disabled={busy} onClick={() => act(() => call("POST", `/api/v1/doubts/${d.id}/escalate`))}>Ask my teacher instead</Button>}
        </div>
      )}
      {!paused && (
        <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length > 1) act(() => call<Doubt>("POST", `/api/v1/doubts/${d.id}/messages`, { text })).then(() => setText("")); }}>
          <label className="sr-only" htmlFor="follow">Follow-up question</label>
          <input id="follow" className={inputCls} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder="Ask a follow-up…" />
          <Button variant="primary" disabled={busy || text.trim().length < 2}>Send</Button>
        </form>
      )}
      {err && <ErrorState error={err} />}
    </Card>
  );
}

function Ask({ o, node, quote }: { o: string; node: string | null; quote?: string | null }) {
  const t = useT();
  const { locale } = useContext(LocaleCtx);
  const map = useQuery(`map:${o}`, () => call<MapData>("GET", `/api/v1/offerings/${o}/my-map`));
  const mine = useQuery(`doubts:${o}`, () => call<Doubt[]>("GET", `/api/v1/doubts?offering_id=${o}`));
  const [q, setQ] = useState(quote ? `About this part of the notes: “${quote.slice(0, 160)}”\n\n` : "");
  const [lang, setLang] = useState<string>(locale);
  const [debounced, setDebounced] = useState("");
  const [cur, setCur] = useState<Doubt>();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [openFaq, setOpenFaq] = useState<string>();
  useEffect(() => { const h = setTimeout(() => setDebounced(q), 300); return () => clearTimeout(h); }, [q]);
  const faqs = useQuery(`faqs:${o}:${node}:${lang}:${debounced}`, () =>
    call<{ paused: boolean; items: Faq[] }>("GET", `/api/v1/faqs?offering_id=${o}${node ? `&node_id=${node}` : ""}&language=${lang}&q=${encodeURIComponent(debounced)}`));
  const name = (id: string | null) => (id ? map.data?.nodes.find((n) => n.id === id)?.name ?? id : "Whole course");
  const paused = faqs.data?.paused ?? false;

  const submit = async () => {
    setBusy(true); setErr(undefined);
    try {
      const d = await call<Doubt>("POST", "/api/v1/doubts", { offering_id: o, node_id: node, question: q.trim(), language: lang });
      setCur(d); setQ(""); mine.reload();
    } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };

  if (paused) return <Card><p className="font-semibold">Ask Teacher is paused while a controlled test is open.</p><p className="text-sm text-muted">It comes back when you submit the test.</p></Card>;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-4">
        <Card>
          <form onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 3) submit(); }}>
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted">About <span className="rounded-full bg-teal-soft px-3 py-1 font-semibold text-teal-strong">{name(node)}</span>{node && <Link className="font-semibold text-teal-strong hover:underline" href={`/study/${o}/lesson/${node}?format=lesson`}>Back to the notes</Link>}</p>
            <label htmlFor="q" className="mt-4 block text-lg font-bold">{t("Your question")}</label>
            <textarea id="q" className={`${inputCls} mt-2 min-h-32 text-[16px]`} maxLength={1000} value={q} onChange={(e) => setQ(e.target.value)}
              placeholder="For example: why does COUNT(*) give 1 for a customer with no orders?" />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <label className="text-sm">Answer in{" "}
                <select className="rounded-lg border border-line bg-white px-2 py-1" value={lang} onChange={(e) => setLang(e.target.value)}>
                  <option value="en">English</option><option value="te">తెలుగు (Telugu)</option>
                </select>
              </label>
              <Button variant="primary" className="rounded-full px-6" disabled={busy || q.trim().length < 3} aria-busy={busy}><Send aria-hidden="true" size={16} />{busy ? "Looking…" : "Ask"}</Button>
            </div>
          </form>
          {err && <ErrorState error={err} />}
        </Card>
        {cur && <Thread o={o} d={cur} onChange={(d) => { setCur(d); mine.reload(); }} paused={paused} />}
        {!!faqs.data?.items.length && (
          <Card aria-label="Suggested questions">
            <h2 className="font-bold">{debounced ? "Similar questions" : "Common questions here"}</h2>
            <ul className="mt-2 divide-y divide-line">{faqs.data.items.map((f) => (
              <li key={f.id} className="py-2">
                <button className="w-full text-left text-sm font-semibold hover:underline" aria-expanded={openFaq === f.id} onClick={() => setOpenFaq(openFaq === f.id ? undefined : f.id)}>{f.question}</button>
                {openFaq === f.id && <div className="mt-1 text-sm"><p>{f.answer}</p><Citations o={o} list={f.citations} /></div>}
              </li>))}</ul>
          </Card>
        )}
      </div>
      <Card aria-label="My questions">
        <h2 className="flex items-center gap-2 font-bold"><MessagesSquare aria-hidden="true" size={18} className="text-teal" />My questions</h2>
        {mine.loading ? <Loading /> : !mine.data?.length ? <p className="mt-1 text-sm text-muted">Questions you ask appear here with their answers.</p> : (
          <ul className="mt-2 space-y-1">{mine.data.map((d) => (
            <li key={d.id}><button className="w-full rounded-lg p-2 text-left text-sm hover:bg-canvas" aria-current={cur?.id === d.id} onClick={() => setCur(d)}>
              <span className="line-clamp-2">{d.messages[0]?.text}</span>
              <span className="mt-0.5 flex items-center gap-1.5 text-xs text-muted"><span aria-hidden="true" className={`size-2 rounded-full ${d.status === "awaiting_faculty" ? "bg-marker-strong" : "bg-teal"}`} />{name(d.node_id)} · {d.status === "awaiting_faculty" ? "with your teacher" : "answered"}</span>
            </button></li>))}</ul>
        )}
      </Card>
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
      <PageHeader title={t("Ask Teacher")} lead="Answers come first from checked answers and your course notes. If they don't cover it, your teacher gets the question.">
        {(enr.data?.length ?? 0) > 1 && <select aria-label="Course" className="rounded-lg border border-line bg-white px-2 py-1" value={o}
          onChange={(e) => router.replace(`/ask?offering=${e.target.value}`)}>{enr.data!.map((x) => <option key={x.offering_id} value={x.offering_id}>{x.course_code} · {x.course_title}</option>)}</select>}
      </PageHeader>
      {enr.loading ? <Loading /> : enr.error ? <ErrorState error={enr.error} onRetry={enr.reload} /> : !o ? <Empty title="No courses yet">You can ask questions once you are enrolled.</Empty>
        : <Ask key={`${o}:${sp.get("node")}`} o={o} node={sp.get("node")} quote={sp.get("quote")} />}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

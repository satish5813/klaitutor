"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorState, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Off = { id: string; title: string };
type Att = { attempt_id: string; learner: string; test: string; status: string; mode: string; protected: boolean; proctor_status: string; events: Record<string, number>; started_at: string };
type Inc = { id: string; attempt_id: string; status: string; summary: string; decision_note: string | null; appeal: { text: string; decision?: string; note?: string } | null; created_at: string };
type Queue = { attempts: Att[]; access_requests: { learner: string; test: string; at: string; devices: string }[]; incidents: Inc[]; note: string };
const LABEL: Record<string, string> = { tab_hidden: "tab hidden", tab_visible: "tab shown", camera_started: "camera on", camera_stopped: "camera off", track_ended: "device stopped",
  fullscreen_exit: "left full screen", fullscreen_entered: "full screen on", screen_started: "entire screen shared", screen_stopped: "screen sharing stopped",
  screen_not_entire: "shared a window or tab, not the entire screen", disconnect: "reconnected", provider_unavailable: "service unavailable", alternative_used: "took alternative" };
const STATUS: Record<string, string> = { open: "Open", no_issue: "No issue", follow_up: "Needs follow-up", appealed: "Appealed", closed: "Closed" };

function Act({ label, onSubmit, children }: { label: string; onSubmit: (note: string) => Promise<unknown>; children?: React.ReactNode }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<ApiErr>();
  return (
    <form className="mt-2 space-y-1" onSubmit={async (e) => { e.preventDefault(); setErr(undefined); try { await onSubmit(note); setNote(""); } catch (x) { setErr(x as ApiErr); } }}>
      <textarea aria-label={label} rows={2} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} placeholder={label} />
      <div className="flex flex-wrap gap-2">{children}</div>
      {err && <ErrorState error={err} />}
    </form>
  );
}

function Events({ id, onOpened }: { id: string; onOpened: () => void }) {
  const q = useQuery(`pev:${id}`, () => call<{ learner: string; events: { kind: string; at: string }[] }>("GET", `/api/v1/faculty/incidents/attempts/${id}`));
  const [why, setWhy] = useState<"open">();
  if (q.loading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <div>
      <ol className="mt-1 max-h-56 overflow-y-auto text-sm">{q.data!.events.map((e, n) => <li key={n} className="flex gap-3"><span className="w-40 text-muted">{ist(e.at)}</span>{LABEL[e.kind] ?? e.kind.replaceAll("_", " ")}</li>)}</ol>
      {why ? <Act label="What should be checked, in neutral words" onSubmit={async (summary) => { await call("POST", "/api/v1/faculty/incidents", { attempt_id: id, summary }); setWhy(undefined); onOpened(); }}>
        <Button size="sm" variant="primary">Open a review</Button><Button size="sm" type="button" onClick={() => setWhy(undefined)}>Cancel</Button></Act>
        : <Button size="sm" className="mt-2" onClick={() => setWhy("open")}>Open a review…</Button>}
    </div>
  );
}

export default function Page() {
  const offs = useQuery("faculty-offerings", () => call<Off[]>("GET", "/api/v1/faculty/offerings"));
  const [pick, setPick] = useState<string>();
  const [sel, setSel] = useState<string>();
  const o = pick ?? offs.data?.[0]?.id;
  const q = useQuery(o ? `incidents:${o}` : null, () => call<Queue>("GET", `/api/v1/faculty/incidents?offering_id=${o}`));
  return (
    <AdminShell>
      <PageHeader eyebrow="Teaching" title="Test session reviews">
        {(offs.data?.length ?? 0) > 1 && <select aria-label="Offering" className="rounded-lg border border-line bg-white px-2 py-1" value={o} onChange={(e) => setPick(e.target.value)}>{offs.data!.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>}
      </PageHeader>
      {offs.loading || q.loading ? <Loading /> : !o ? <Empty title="No offerings" /> : q.error ? <ErrorState error={q.error} /> : (
        <div className="space-y-4">
          <p className="rounded-xl bg-canvas p-3 text-sm">{q.data!.note} Decisions here never change marks.</p>
          {!!q.data!.access_requests.length && <Card aria-label="Requests"><h2 className="font-bold">Learners who need another arrangement</h2><ul className="mt-1 text-sm">{q.data!.access_requests.map((r, n) => (
            <li key={n}>{r.learner} · {r.test} · {ist(r.at)}</li>))}</ul></Card>}
          <Card aria-label="Sessions"><h2 className="font-bold">Proctored sessions</h2>
            {!q.data!.attempts.length ? <p className="mt-1 text-sm text-muted">Controlled tests taken with camera or screen sharing appear here.</p> : <ul className="mt-2 divide-y divide-line">{q.data!.attempts.map((a) => (
              <li key={a.attempt_id} className="py-2"><button className="w-full text-left text-sm" aria-expanded={sel === a.attempt_id} onClick={() => setSel(sel === a.attempt_id ? undefined : a.attempt_id)}>
                <span className="font-medium">{a.learner}</span> · {a.test} · {ist(a.started_at)} <Badge>{a.protected ? "camera service on" : a.proctor_status === "unavailable" ? "service unavailable" : a.proctor_status ?? a.mode}</Badge>
                <span className="block text-xs text-muted">{Object.entries(a.events).filter(([k]) => LABEL[k]).map(([k, v]) => `${LABEL[k]} ×${v}`).join(" · ") || "no events"}</span></button>
                {sel === a.attempt_id && <Events id={a.attempt_id} onOpened={q.reload} />}</li>))}</ul>}
          </Card>
          <Card aria-label="Reviews"><h2 className="font-bold">Reviews</h2>
            {!q.data!.incidents.length ? <p className="mt-1 text-sm text-muted">Nothing to review. Session events you look into are listed here with your decision.</p> : <ul className="mt-2 space-y-3">{q.data!.incidents.map((i) => (
              <li key={i.id} className="rounded-lg border border-line p-3 text-sm">
                <p><Badge tone={i.status === "follow_up" || i.status === "appealed" ? "warn" : "neutral"}>{STATUS[i.status]}</Badge> {i.summary}</p>
                {i.decision_note && <p className="mt-1">Decision: {i.decision_note}</p>}
                {i.appeal && <p className="mt-1">Appeal: “{i.appeal.text}”{i.appeal.decision && ` — ${i.appeal.decision === "upheld" ? "appeal upheld" : "appeal not upheld"}: ${i.appeal.note}`}</p>}
                {i.status === "open" && <Decide id={i.id} onDone={q.reload} />}
                {i.status === "appealed" && <AppealDecision id={i.id} onDone={q.reload} />}
              </li>))}</ul>}
          </Card>
        </div>
      )}
    </AdminShell>
  );
}

function Decide({ id, onDone }: { id: string; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const send = async (status: string) => {
    setErr(undefined);
    try { await call("PUT", `/api/v1/faculty/incidents/${id}`, { status, note }); onDone(); } catch (x) { setErr(x as ApiErr); }
  };
  return (
    <div className="mt-2 space-y-1">
      <textarea aria-label="Decision note" rows={2} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Decision note" />
      <div className="flex gap-2"><Button size="sm" onClick={() => send("no_issue")}>No issue</Button><Button size="sm" variant="primary" onClick={() => send("follow_up")}>Needs follow-up</Button></div>
      {err && <ErrorState error={err} />}
    </div>
  );
}

function AppealDecision({ id, onDone }: { id: string; onDone: () => void }) {
  const [decision, setDecision] = useState("upheld");
  return (
    <Act label="Appeal decision note (coordinator or admin, not the first reviewer)" onSubmit={async (note) => { await call("PUT", `/api/v1/faculty/incidents/${id}/appeal`, { decision, note }); onDone(); }}>
      <select aria-label="Appeal decision" className="rounded-lg border border-line bg-white px-2 py-1 text-sm" value={decision} onChange={(e) => setDecision(e.target.value)}>
        <option value="upheld">Uphold the appeal</option><option value="overturned">Do not uphold</option></select>
      <Button size="sm" variant="primary">Decide appeal</Button>
    </Act>
  );
}

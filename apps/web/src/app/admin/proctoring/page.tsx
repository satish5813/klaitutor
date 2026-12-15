"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Cfg = { mode: "off" | "events" | "av"; camera: boolean; microphone: boolean; alternative: "events" | "contact" };
type Test = { id: string; title: string; kind: string; version: string; version_status: string; proctoring: Cfg };
type TopicCfg = Cfg & { screen: boolean; fullscreen: boolean };
type TopicCourse = { id: string; code: string; title: string; proctoring: TopicCfg };
type Overview = { provider: { available: boolean; provider: string | null; reason: string | null }; tests: Test[]; topic_exams: TopicCourse[]; retention: { event_days: number; incident_days: number }; practice: string };
const sel = "rounded-lg border border-line bg-white px-2 py-1 text-sm";

function Row({ t }: { t: Test }) {
  const [c, setC] = useState<Cfg>(t.proctoring);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [err, setErr] = useState<ApiErr>();
  const save = async () => {
    setState("saving"); setErr(undefined);
    try { const r = await call<{ proctoring: Cfg }>("PUT", `/api/v1/admin/proctoring/tests/${t.id}`, c); setC(r.proctoring); setState("saved"); } catch (e) { setErr(e as ApiErr); setState("idle"); }
  };
  return (
    <tr className="border-t border-line align-top">
      <td className="py-2 pr-3"><p className="font-medium">{t.title}</p><p className="text-xs text-muted">{t.kind} · version {t.version} ({t.version_status})</p></td>
      <td className="py-2 pr-3"><select aria-label={`Mode for ${t.title}`} className={sel} value={c.mode} onChange={(e) => setC({ ...c, mode: e.target.value as Cfg["mode"] })}>
        <option value="off">Off</option><option value="events">Session events only</option><option value="av">Camera / microphone + events</option></select></td>
      <td className="py-2 pr-3 text-sm">{c.mode === "av" ? <div className="space-y-1">
        <label className="flex items-center gap-1"><input type="checkbox" checked={c.camera} onChange={(e) => setC({ ...c, camera: e.target.checked })} /> Camera</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={c.microphone} onChange={(e) => setC({ ...c, microphone: e.target.checked })} /> Microphone</label></div> : <span className="text-muted">—</span>}</td>
      <td className="py-2 pr-3">{c.mode === "av" ? <select aria-label={`Alternative for ${t.title}`} className={sel} value={c.alternative} onChange={(e) => setC({ ...c, alternative: e.target.value as Cfg["alternative"] })}>
        <option value="events">Take it with events only</option><option value="contact">Teacher arranges another sitting</option></select> : <span className="text-muted">—</span>}</td>
      <td className="py-2"><Button size="sm" onClick={save} disabled={state === "saving"}>{state === "saved" ? "Saved" : "Save"}</Button>{err && <ErrorState error={err} />}</td>
    </tr>
  );
}

function TopicRow({ t }: { t: TopicCourse }) {
  const [c, setC] = useState<TopicCfg>(t.proctoring);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [err, setErr] = useState<ApiErr>();
  const set = (x: Partial<TopicCfg>) => { setC({ ...c, ...x }); setState("idle"); };
  const save = async () => {
    setState("saving"); setErr(undefined);
    try { const r = await call<{ proctoring: TopicCfg }>("PUT", `/api/v1/admin/proctoring/courses/${t.id}`, c); setC(r.proctoring); setState("saved"); } catch (e) { setErr(e as ApiErr); setState("idle"); }
  };
  return (
    <tr className="border-t border-line align-top">
      <td className="py-2 pr-3"><p className="font-medium">{t.title}</p><p className="text-xs text-muted">{t.code}</p></td>
      <td className="py-2 pr-3"><select aria-label={`Mode for ${t.code} topic exams`} className={sel} value={c.mode} onChange={(e) => set({ mode: e.target.value as Cfg["mode"] })}>
        <option value="off">Off</option><option value="events">Session events only</option><option value="av">Camera / screen + events</option></select></td>
      <td className="py-2 pr-3 text-sm">{c.mode === "av" ? <div className="space-y-1">
        <label className="flex items-center gap-1"><input type="checkbox" checked={c.camera} onChange={(e) => set({ camera: e.target.checked })} /> Camera</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={c.microphone} onChange={(e) => set({ microphone: e.target.checked })} /> Microphone</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={c.screen} onChange={(e) => set({ screen: e.target.checked })} /> Entire screen share</label></div> : <span className="text-muted">—</span>}</td>
      <td className="py-2 pr-3 text-sm">{c.mode !== "off" ? <label className="flex items-center gap-1"><input type="checkbox" checked={c.fullscreen} onChange={(e) => set({ fullscreen: e.target.checked })} /> Full screen</label> : <span className="text-muted">—</span>}</td>
      <td className="py-2 pr-3">{c.mode === "av" ? <select aria-label={`Alternative for ${t.code} topic exams`} className={sel} value={c.alternative} onChange={(e) => set({ alternative: e.target.value as Cfg["alternative"] })}>
        <option value="events">Take it with events only</option><option value="contact">Teacher arranges another sitting</option></select> : <span className="text-muted">—</span>}</td>
      <td className="py-2"><Button size="sm" onClick={save} disabled={state === "saving"}>{state === "saved" ? "Saved" : "Save"}</Button>{err && <ErrorState error={err} />}</td>
    </tr>
  );
}

export default function Page() {
  const q = useQuery("admin-proctoring", () => call<Overview>("GET", "/api/v1/admin/proctoring"));
  return (
    <AdminShell>
      <PageHeader eyebrow="Assessment" title="Proctoring" />
      {q.loading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : (
        <div className="space-y-4">
          <Card aria-label="Service">
            <div className="flex items-center gap-2"><h2 className="font-bold">Proctoring service</h2>
              <Badge tone={q.data!.provider.available ? "teal" : "warn"}>{q.data!.provider.available ? `Available (${q.data!.provider.provider})` : "Unavailable"}</Badge></div>
            <p className="mt-1 text-sm">{q.data!.provider.reason ?? "Connected and answering health checks."}</p>
            <p className="mt-1 text-sm text-muted">While the service is unavailable, camera/microphone tests run without it and are never shown as protected. {q.data!.practice}</p>
            <p className="mt-1 text-sm text-muted">Events are kept {q.data!.retention.event_days} days unless an open review holds them; closed reviews are kept {q.data!.retention.incident_days} days.</p>
          </Card>
          <Card aria-label="Topic exams">
            <h2 className="font-bold">Topic exams</h2>
            <p className="mt-1 text-sm text-muted">The level-by-level exam on each topic. The prerequisite check is never proctored. Full screen hides the questions until the learner returns; leaving it is recorded, never penalised.</p>
            <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th className="py-1">Course</th><th>Mode</th><th>Devices</th><th>Screen</th><th>If a learner cannot use them</th><th /></tr></thead>
              <tbody>{q.data!.topic_exams.map((t) => <TopicRow key={t.id} t={t} />)}</tbody></table></div>
          </Card>
          <Card aria-label="Controlled tests">
            <h2 className="font-bold">Controlled tests</h2>
            {q.data!.tests.length ? <div className="overflow-x-auto"><table className="mt-2 w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th className="py-1">Test</th><th>Mode</th><th>Devices</th><th>If a learner cannot use them</th><th /></tr></thead>
              <tbody>{q.data!.tests.map((t) => <Row key={t.id} t={t} />)}</tbody></table></div> : <p className="mt-1 text-sm text-muted">No controlled tests yet.</p>}
          </Card>
        </div>
      )}
    </AdminShell>
  );
}

"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { type Proctoring, useDeviceCheck } from "@/components/proctor";
import { StudentShell } from "@/components/shell";
import { Button, Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Item = { id: string; title: string; duration_min: number | null; max_attempts: number | null; used: number; proctoring: Proctoring };
type List = { items: Item[]; proctor_service: { available: boolean; reason: string } };

function Check({ o, it, service }: { o: string; it: Item; service: List["proctor_service"] }) {
  const router = useRouter();
  const p = it.proctoring;
  const { state: devState, video, ask, release } = useDeviceCheck(p);
  const [read, setRead] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const [arranged, setArranged] = useState<string>();
  const av = p.mode === "av";
  const go = async (devices: "granted" | "denied" | "none") => {
    setErr(undefined);
    release();  // the exam page asks again; nothing runs between pages
    try { const s = await call<{ id: string }>("POST", "/api/v1/sessions", { offering_id: o, blueprint_id: it.id, notice_accepted: true, devices }); router.push(`/exam/${s.id}`); }
    catch (e) { const x = e as ApiErr; if (x.code === "alternative_arranged") setArranged(x.message); else setErr(x); }
  };
  const devices = [p.camera && "camera", p.microphone && "microphone"].filter(Boolean).join(" and ");
  if (arranged) return <Card><h2 className="font-bold">Your teacher has been told</h2><p className="mt-1">{arranged}</p><Link className="mt-2 inline-block text-teal underline" href="/practice">Back to tests</Link></Card>;
  return (
    <div className="space-y-4">
      <Card aria-label="Notice">
        <h2 className="font-bold">Before you start</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
          {av ? <li>This test uses your {devices}. It starts when the test starts and stops when you submit, leave the page or time runs out. The preview stays on your device.</li>
            : <li>No camera or microphone is used.</li>}
          <li>We record a few named events during the test only, for example when this tab is hidden or shown. Lessons and practice are never monitored.</li>
          <li>Your teacher reviews these events. They never change your marks automatically and are not proof of anything on their own. You can see any review and appeal it.</li>
          <li>Events are deleted after a set period unless a review is still open.</li>
        </ul>
        {av && !service.available && <p className="mt-2 rounded-lg bg-canvas p-2 text-sm">Camera proctoring is not available right now ({service.reason}). This test will not be camera-monitored.</p>}
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> I have read this notice</label>
      </Card>
      {av && service.available ? (
        <Card aria-label="Device check">
          <h2 className="font-bold">Check your {devices}</h2>
          {p.camera && <video ref={video} autoPlay muted playsInline className="mt-2 aspect-video w-full max-w-sm rounded-lg bg-ink object-cover" />}
          {devState === "denied" ? (
            <div className="mt-2 space-y-2 text-sm" role="status">
              <p>We could not use your {devices}. That is fine.</p>
              {p.alternative === "contact"
                ? <Button variant="primary" disabled={!read} onClick={() => go("denied")}>Ask my teacher for another arrangement</Button>
                : <Button variant="primary" disabled={!read} onClick={() => go("denied")}>Take the test without the {devices}</Button>}
            </div>
          ) : (
            <div className="mt-2 flex flex-wrap gap-2">
              {devState !== "granted" && <Button onClick={ask} disabled={devState === "asking"}>{devState === "asking" ? "Waiting for permission…" : `Allow ${devices}`}</Button>}
              <Button variant="primary" disabled={!read || devState !== "granted"} onClick={() => go("granted")}>Start the test</Button>
              <button className="text-sm text-muted underline" onClick={() => go("none")} disabled={!read}>I can&apos;t use a {devices}</button>
            </div>
          )}
        </Card>
      ) : <Button variant="primary" disabled={!read} onClick={() => go("none")}>Start the test</Button>}
      {err && <ErrorState error={err} />}
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const o = sp.get("offering"), t = sp.get("test");
  const q = useQuery(o ? `assess:${o}` : null, () => call<List>("GET", `/api/v1/offerings/${o}/assessments`));
  const it = q.data?.items.find((x) => x.id === t);
  return (
    <StudentShell>
      <PageHeader eyebrow="Test" title={it ? it.title : "Device check"} />
      {q.loading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : !it || !o ? <p>That test was not found. <Link className="text-teal underline" href="/practice">Back to tests</Link></p>
        : <Check o={o} it={it} service={q.data!.proctor_service} />}
    </StudentShell>
  );
}

export default function Page() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

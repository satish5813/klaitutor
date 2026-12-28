"use client";
import { useEffect, useRef, useState } from "react";
import { Mic, Square, Check, X, RefreshCw } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { call, upload } from "@/lib/api";

type Check = { key: string; ok: boolean; text: string };
type Result = { saved: boolean; seconds: number; checks: Check[] };
const MIN = 20, MAX = 60;  // seconds, the same limits the server checks

const SCRIPT = "Welcome to this lesson. Today we will take one idea from your notes and look at it slowly, step by step. First we see what it means in plain words. "
  + "Then we look at a small example, and we see where learners often slip. Take your time. If something feels unclear, read it again, and try it yourself before you move on. "
  + "Small steps, repeated often, are how every skill is built.";

/** First step of Course settings: record the narration voice. It is saved only when every quality check passes. */
export function VoiceCard({ courseId, saved: initial, pick = "mine", onSaved }: { courseId: string; saved?: { seconds: number; saved_at: string }; pick?: string; onSaved: () => void }) {
  const [phase, setPhase] = useState<"idle" | "recording" | "checking">("idle");
  const [secs, setSecs] = useState(0);
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stamp, setStamp] = useState(0);
  const [show, setShow] = useState(false);
  const rec = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval>>(undefined);

  async function start() {
    setErr(null); setRes(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      const parts: Blob[] = [];
      const r = new MediaRecorder(stream);
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        clearInterval(timer.current);
        setPhase("checking");
        const f = new FormData();
        f.append("file", new Blob(parts, { type: r.mimeType }), "voice");
        try {
          const out = await upload<Result>(`/api/v1/courses/${courseId}/voice`, f);
          setRes(out);
          setStamp(Date.now());
          if (out.saved) onSaved();
        } catch (e) { setErr(e instanceof Error ? e.message : "Could not check the recording."); }
        setPhase("idle");
      };
      rec.current = r; r.start(); setSecs(0); setPhase("recording");
      timer.current = setInterval(() => setSecs((s) => { if (s + 1 >= MAX) r.stop(); return s + 1; }), 1000);
    } catch { setErr("The microphone is not available. Allow microphone access in the browser and try again."); }
  }

  const [job, setJob] = useState<{ running: boolean; done: number; of: number; failed: number }>();
  useEffect(() => {
    let live = true;
    const load = () => call<NonNullable<typeof job>>("GET", `/api/v1/courses/${courseId}/voice/apply`).then((j) => live && setJob(j), () => undefined);
    void load();
    const t = setInterval(() => void load(), job?.running ? 8000 : 60000);
    return () => { live = false; clearInterval(t); };
  }, [courseId, job?.running]);
  const apply = async (path: string) => {
    setErr(null);
    try { setJob(await call("POST", `/api/v1/courses/${courseId}/voice/${path}`)); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not start."); }
  };
  const choose = async (p: "mine" | "female") => {
    setErr(null);
    try { await call("PUT", `/api/v1/courses/${courseId}/voice/pick`, { pick: p }); onSaved(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not change the voice."); }
  };
  const stop = () => rec.current?.stop();
  const has = res?.saved || !!initial;
  return (
    <Card aria-label="Narration voice">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span aria-hidden="true" className={`grid h-11 w-11 shrink-0 place-items-center rounded-2xl ${has ? "bg-teal-soft text-teal" : "bg-lavender text-lavender-strong"}`}><Mic className="h-5 w-5" /></span>
          <div className="min-w-0">
            <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">Narration voice <Badge tone={has ? "teal" : "warn"}>{has ? "Saved" : "Not recorded yet"}</Badge></h2>
            <p className="mt-0.5 text-sm text-muted">{has ? "Every new video of this course is narrated in this voice." : "Record it once, in a quiet room. Until then videos use the standard computer voice."}</p>
          </div>
        </div>
        {!show && <Button variant={has ? "secondary" : "primary"} onClick={() => setShow(true)}><Mic className="mr-1.5 inline h-4 w-4" aria-hidden />{has ? "Record again" : "Record voice"}</Button>}
      </div>
      <fieldset className="mt-4">
        <legend className="text-sm font-semibold">Who narrates new videos</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {([["mine", "My recording", has ? "The voice saved above" : "Record it first"], ["female", "Woman, Indian English", "A computer-made voice, no recording needed"]] as const).map(([k, name, sub]) => (
            <label key={k} className={`flex cursor-pointer items-start gap-2 rounded-xl border p-3 text-sm transition ${pick === k ? "border-teal bg-teal-soft" : "border-line hover:border-teal"}`}>
              <input type="radio" name={`voice-${courseId}`} className="mt-1 accent-[#0f766e]" checked={pick === k} onChange={() => void choose(k)} />
              <span><b className="block">{name}</b><span className="text-muted">{sub}</span></span>
            </label>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl bg-canvas p-3 text-sm">
          {job?.running
            ? <>
                <span aria-hidden="true" className="h-2 w-2 animate-ping rounded-full bg-lavender-strong" />
                <span aria-live="polite"><b>Re-making videos:</b> {job.done} of {job.of || "…"} done{job.failed ? `, ${job.failed} failed` : ""}</span>
                <Button size="sm" onClick={() => void apply("apply/stop")}>Stop after this video</Button>
              </>
            : <>
                <Button size="sm" variant="primary" onClick={() => void apply("apply")}><RefreshCw className="mr-1.5 inline h-3.5 w-3.5" aria-hidden />Apply to all videos</Button>
                <span className="text-muted">Re-makes every draft video in the voice chosen above. About 9 minutes each, free, nothing is published.</span>
              </>}
        </div>
        {pick === "female" && <audio className="mt-3 w-full" controls src="/api/v1/voice/preset/female" aria-label="Sample of the woman's voice" />}
      </fieldset>
      {show && (
        <>
          <p className="mt-4 text-sm font-semibold">Read this aloud at your natural pace (about 25 seconds)</p>
          <blockquote className="mt-2 rounded-xl border border-line bg-canvas p-4 text-sm leading-relaxed">{SCRIPT}</blockquote>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            {phase !== "recording"
              ? <Button variant="primary" onClick={start} disabled={phase === "checking"}><Mic className="mr-1.5 inline h-4 w-4" aria-hidden />{phase === "checking" ? "Checking…" : "Start recording"}</Button>
              : <Button variant="primary" onClick={stop} disabled={secs < MIN}><Square className="mr-1.5 inline h-4 w-4" aria-hidden />Stop ({secs}s)</Button>}
            {phase === "recording" && <span className="text-sm text-muted" aria-live="polite">{secs < MIN ? `Keep reading. You can stop after ${MIN} seconds (${MIN - secs} to go).` : "You can stop when you finish the text."}</span>}
            <span className="text-xs text-muted">It is saved only when every check below passes.</span>
          </div>
        </>
      )}
      {err && <p role="alert" className="mt-3 text-sm text-red-700">{err}</p>}
      {res && (
        <div className="mt-3" aria-live="polite">
          <ul className="space-y-1 text-sm">
            {res.checks.map((c) => <li key={c.key} className="flex items-start gap-2">{c.ok ? <Check className="mt-0.5 h-4 w-4 text-teal" aria-label="passed" /> : <X className="mt-0.5 h-4 w-4 text-red-700" aria-label="failed" />}<span>{c.text}</span></li>)}
          </ul>
          <p className="mt-2 text-sm font-semibold">{res.saved ? "All checks passed. This is now the course's voice." : "Not saved. Fix what is marked, then record again."}</p>
          {!res.saved && <audio className="mt-2 w-full" controls src={`/api/v1/courses/${courseId}/voice/audio?attempt=true&v=${stamp}`} aria-label="What was recorded" />}
        </div>
      )}
      {has && <audio className="mt-3 w-full" controls src={`/api/v1/courses/${courseId}/voice/audio?v=${stamp || initial?.saved_at}`} />}
    </Card>
  );
}

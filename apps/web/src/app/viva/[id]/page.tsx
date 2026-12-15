"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState } from "react";
import { useSpeech } from "@/components/alternatives";
import { StudentShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, inputCls, Loading } from "@/components/ui";
import { ApiErr, call, upload } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Turn = { id: string; n: number; node: string; level: string; prompt_kind: string; prompt: string; answer: string | null; correct?: boolean | null; key_ideas?: string; corrected: boolean };
type Viva = { id: string; kind: "practice" | "assessed"; status: string; language: string; mode: string; offering_id: string; nodes: { id: string; name: string }[]; title?: string | null;
  current: { turn_id: string; n: number; prompt: string; prompt_kind: string; level: string; node: string; node_name: string; repeats: number; needs_confirmation: boolean; transcript: string | null; confidence: number | null } | null;
  turns: Turn[]; transcription: { server: { available: boolean; reason: string } }; result: { summary?: Record<string, { highest: string | null }>; marks?: number; total?: number; message?: string; note?: string } | null };

type Rec = { start: () => void; stop: () => void; onresult: ((e: { results: { 0: { transcript: string; confidence: number } }[] }) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null; lang: string; interimResults: boolean; continuous: boolean };
const LEVEL: Record<string, string> = { definition: "Explain the idea", application: "Use it", transfer: "New situation" };

function recogniser(): (new () => Rec) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function Answer({ v, onDone }: { v: Viva; onDone: (v: Viva) => void }) {
  const cur = v.current!;
  const [text, setText] = useState("");
  const [heard, setHeard] = useState<{ text: string; confidence: number; seconds: number; source: "browser" | "server" } | null>(null);
  const [typed, setTyped] = useState(v.mode === "typed");
  const [rec, setRec] = useState<"idle" | "recording" | "working">("idle");
  const [optIn, setOptIn] = useState(false);
  const [note, setNote] = useState<string>();
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const stopRef = useRef<() => void>(() => {});
  const Recogniser = recogniser();
  const server = v.transcription.server.available;
  const voiceOk = server || (!!Recogniser && optIn);

  const post = async (body: Record<string, unknown>) => {
    setBusy(true); setErr(undefined);
    try { onDone(await call<Viva>("POST", `/api/v1/viva/${v.id}/turns`, body)); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  };

  const record = async () => {  // the microphone starts only when the learner presses this
    setNote(undefined); setHeard(null);
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { setTyped(true); setNote("The microphone is not available, so you can type your answer instead. This does not affect your marks."); return; }
    const began = Date.now();
    setRec("recording");
    if (server) {
      const mr = new MediaRecorder(stream); const chunks: Blob[] = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop()); setRec("working");
        const fd = new FormData(); fd.append("file", new Blob(chunks, { type: mr.mimeType }), "answer.webm"); fd.append("seconds", String(Math.round((Date.now() - began) / 1000)));
        try { const r = await upload<{ text: string; confidence: number; seconds: number }>(`/api/v1/viva/${v.id}/audio`, fd); setHeard({ ...r, source: "server" }); setText(r.text); }
        catch (e) { setErr(e as ApiErr); setTyped(true); } finally { setRec("idle"); }
      };
      mr.start(); stopRef.current = () => mr.stop();
      return;
    }
    stream.getTracks().forEach((t) => t.stop());  // the browser's recogniser opens its own stream
    const r = new Recogniser!();
    r.lang = v.language === "te" ? "te-IN" : "en-IN"; r.interimResults = false; r.continuous = true;
    const parts: { text: string; confidence: number }[] = [];
    r.onresult = (e) => { parts.splice(0, parts.length, ...Array.from(e.results).map((x) => ({ text: x[0].transcript, confidence: x[0].confidence }))); };
    r.onerror = (e) => { if (e.error === "not-allowed" || e.error === "service-not-allowed") { setTyped(true); setNote("Speech recognition is blocked, so please type your answer."); } };
    r.onend = () => {
      setRec("idle");
      if (!parts.length) { setNote("We did not catch anything. Try again, or type your answer."); return; }
      const t = parts.map((p) => p.text).join(" ").trim();
      setHeard({ text: t, confidence: Math.min(...parts.map((p) => p.confidence || 0)), seconds: Math.round((Date.now() - began) / 1000), source: "browser" }); setText(t);
    };
    r.start(); stopRef.current = () => r.stop();
  };

  if (cur.needs_confirmation) {
    return (
      <div className="space-y-2">
        <p className="rounded-lg bg-canvas p-2 text-sm">We were not sure we heard every word. Please check and correct the transcript. This does not affect your marks.</p>
        <ConfirmBox v={v} initial={cur.transcript ?? ""} onDone={onDone} />
      </div>
    );
  }
  return (
    <div className="space-y-3">
      {!typed && (
        <div className="space-y-2">
          {!server && Recogniser && <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={optIn} onChange={(e) => setOptIn(e.target.checked)} />
            <span>Use my browser&apos;s speech recognition. Your browser may send the audio to its own speech service.</span></label>}
          {!server && !Recogniser && <p className="text-sm text-muted">Speech recognition is not available here. Type your answer below.</p>}
          {rec === "recording" ? <Button variant="danger" onClick={() => stopRef.current()}>■ Stop recording</Button>
            : <Button variant="primary" disabled={!voiceOk || rec === "working" || busy} onClick={record}>{rec === "working" ? "Transcribing…" : "● Start recording"}</Button>}
          {rec === "recording" && <p role="status" className="text-sm">Recording… speak at your own pace. Press stop when you finish.</p>}
        </div>
      )}
      {note && <p role="status" className="rounded-lg bg-canvas p-2 text-sm">{note}</p>}
      {(typed || heard) && (
        <form onSubmit={(e) => { e.preventDefault(); if (!text.trim()) return;
          const edited = heard && text.trim() !== heard.text.trim();
          post(heard && !edited ? { text, source: heard.source, confidence: heard.confidence, audio_seconds: heard.seconds } : { text, source: "typed" }); }}>
          <label htmlFor="ans" className="text-sm font-semibold">{heard ? "Check what we heard, then send" : "Your answer"}</label>
          <textarea id="ans" rows={4} className={`${inputCls} mt-1`} value={text} maxLength={3000} onChange={(e) => setText(e.target.value)} />
          <div className="mt-2 flex flex-wrap gap-2"><Button variant="primary" disabled={busy || !text.trim()}>Send answer</Button>
            {heard && <Button type="button" onClick={() => { setHeard(null); setText(""); }}>Record again</Button>}</div>
        </form>
      )}
      <div className="flex flex-wrap gap-3 text-sm">
        {!typed && <button className="text-teal underline" onClick={() => setTyped(true)}>Type instead</button>}
        <button className="text-muted underline" disabled={busy} onClick={() => post({ action: "skip" })}>I don&apos;t know this one</button>
      </div>
      {err && <ErrorState error={err} />}
    </div>
  );
}

function ConfirmBox({ v, initial, onDone }: { v: Viva; initial: string; onDone: (v: Viva) => void }) {
  const [text, setText] = useState(initial);
  const [err, setErr] = useState<ApiErr>();
  return (
    <form onSubmit={async (e) => { e.preventDefault(); try { onDone(await call<Viva>("POST", `/api/v1/viva/${v.id}/turns/${v.current!.turn_id}/confirm`, { text })); } catch (x) { setErr(x as ApiErr); } }}>
      <label htmlFor="confirm" className="text-sm font-semibold">Transcript</label>
      <textarea id="confirm" rows={4} className={`${inputCls} mt-1`} value={text} onChange={(e) => setText(e.target.value)} />
      <Button className="mt-2" variant="primary" disabled={!text.trim()}>This is what I said</Button>
      {err && <ErrorState error={err} />}
    </form>
  );
}

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery(`viva:${id}`, () => call<Viva>("GET", `/api/v1/viva/${id}`));
  const [live, setLive] = useState<Viva>();
  const v = live ?? q.data;
  const tts = useSpeech(v?.language ?? "en");
  const repeat = async () => {
    if (!v?.current) return;
    tts.speak(v.current.prompt);
    setLive(await call<Viva>("POST", `/api/v1/viva/${v.id}/turns`, { action: "repeat" }));
  };
  if (q.loading && !v) return <StudentShell><Loading /></StudentShell>;
  if (q.error) return <StudentShell><ErrorState error={q.error} onRetry={q.reload} /></StudentShell>;
  const cur = v!.current;
  return (
    <StudentShell>
      <div className="mx-auto max-w-2xl space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div><p className="text-xs font-bold uppercase text-teal">{v!.kind === "assessed" ? "Viva" : "Practice viva"}</p>
            <h1 className="text-xl font-bold">{v!.title ?? v!.nodes.map((n) => n.name).join(" · ")}</h1></div>
          {v!.status === "in_progress" && <Button size="sm" variant="ghost" onClick={async () => setLive(await call<Viva>("POST", `/api/v1/viva/${v!.id}/finish`))}>Finish now</Button>}
        </div>
        {cur ? (
          <Card aria-label={`Question ${cur.n}`}>
            <div className="flex flex-wrap items-center gap-2 text-xs"><Badge tone="lavender">{LEVEL[cur.level] ?? cur.level}</Badge>{cur.prompt_kind === "follow_up" && <Badge>Follow-up</Badge>}<span className="text-muted">{cur.node_name}</span></div>
            <p className="mt-2 text-lg font-medium" aria-live="polite">{cur.prompt}</p>
            <div className="mt-2 flex gap-2">
              {tts.available && <Button size="sm" onClick={() => tts.speak(cur.prompt)}>▶ Listen</Button>}
              <Button size="sm" variant="ghost" onClick={repeat}>Repeat the question</Button>
            </div>
            <p className="mt-1 text-xs text-muted">Take your time. Only the ideas in your answer count — not your accent, speed or pauses.</p>
            <div className="mt-4"><Answer key={cur.turn_id + String(cur.needs_confirmation)} v={v!} onDone={setLive} /></div>
          </Card>
        ) : (
          <Card>
            <h2 className="text-lg font-bold">Viva finished</h2>
            {v!.result?.message && <p className="mt-1">{v!.result.message}</p>}
            {v!.result?.marks !== undefined && <p className="mt-1 text-2xl font-bold">{v!.result.marks} / {v!.result.total}</p>}
            {v!.result?.note && <p className="mt-1 text-sm">{v!.result.note}</p>}
            {v!.result?.summary && <ul className="mt-2 text-sm">{Object.entries(v!.result.summary).map(([n, s]) => (
              <li key={n}>{v!.nodes.find((x) => x.id === n)?.name ?? n}: {s.highest ? `shown up to “${LEVEL[s.highest]}”` : "not shown yet"}</li>))}</ul>}
            <Link className="mt-3 inline-block text-teal underline" href={`/viva?offering=${v!.offering_id}`}>Back to vivas</Link>
          </Card>
        )}
        {!!v!.turns.length && (
          <Card aria-label="Your answers"><h2 className="font-bold">Your answers</h2><ol className="mt-2 space-y-2">{v!.turns.map((t) => (
            <li key={t.id} className="text-sm"><p className="text-muted">{t.prompt}</p><p>{t.answer || <i>Skipped</i>}{t.corrected && <span className="text-xs text-muted"> (you corrected the transcript)</span>}</p>
              {t.correct !== undefined && t.correct !== null && <p className="text-xs">{t.correct ? "✓ Covers the key ideas" : `✗ Not yet${t.key_ideas ? ` — key ideas: ${t.key_ideas}` : ""}`}</p>}</li>))}</ol></Card>
        )}
      </div>
    </StudentShell>
  );
}

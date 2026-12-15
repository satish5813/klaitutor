"use client";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { stopAll } from "@/components/proctor";
import { Button, Card } from "@/components/ui";
import { call } from "@/lib/api";

/** Proctoring for a topic exam. Everything stays on this device unless the institution's service is connected (status "active").
 *  Events are facts for a teacher to review; nothing here marks, scores or penalises. */
export type ExamProctoring = { mode: "off" | "events" | "av"; camera: boolean; microphone: boolean; screen: boolean; fullscreen: boolean; alternative: "events" | "contact";
  status?: string | null; protected?: boolean; reason?: string | null };
type Media = { cam: MediaStream | null; screen: MediaStream | null };
// ponytail: one exam per tab, so the granted streams live here between the check and the exam; per-exam state if tabs ever run two
let held: Media = { cam: null, screen: null };
const release = () => { stopAll(held.cam); stopAll(held.screen); held = { cam: null, screen: null }; };
let mounted = 0, announced = "";  // a remount (React's development double run) must not stop the exam's streams or repeat its events

const canShare = () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getDisplayMedia;
const canFull = () => typeof document !== "undefined" && document.fullscreenEnabled;

/** Ask for the entire screen. Returns null (and stops the stream) when a window or tab was chosen instead. */
export async function shareScreen(): Promise<MediaStream | null> {
  const s = await navigator.mediaDevices.getDisplayMedia({ video: { displaySurface: "monitor" }, audio: false, monitorTypeSurfaces: "include", selfBrowserSurface: "exclude" } as DisplayMediaStreamOptions);
  if (s.getVideoTracks()[0]?.getSettings().displaySurface !== "monitor") { stopAll(s); return null; }
  return s;
}

function uses(p: ExamProctoring) {
  return [p.camera && "your camera", p.microphone && "your microphone", p.screen && "a share of your entire screen", p.fullscreen && "full screen"].filter(Boolean).join(", ");
}

/** Notice and device check before the exam starts (and before resuming one). */
export function ExamCheck({ p, service, busy, onStart, onCancel }: { p: ExamProctoring; service: { available: boolean; reason: string | null };
  busy: boolean; onStart: (devices: "granted" | "denied") => void; onCancel: () => void }) {
  const av = p.mode === "av";
  const [read, setRead] = useState(false);
  const [cam, setCam] = useState<"idle" | "asking" | "on" | "denied">(held.cam ? "on" : "idle");
  const [scr, setScr] = useState<"idle" | "asking" | "on" | "wrong" | "denied" | "unsupported">(held.screen ? "on" : canShare() ? "idle" : "unsupported");
  const video = useRef<HTMLVideoElement>(null);
  const needCam = av && (p.camera || p.microphone);
  const needScr = av && p.screen;
  useEffect(() => { if (video.current && held.cam) video.current.srcObject = held.cam; }, [cam]);
  const askCam = async () => {
    setCam("asking");
    try { held.cam = await navigator.mediaDevices.getUserMedia({ video: p.camera, audio: p.microphone }); setCam("on"); } catch { setCam("denied"); }
  };
  const askScreen = async () => {
    setScr("asking");
    try { const s = await shareScreen(); held.screen = s; setScr(s ? "on" : "wrong"); } catch { setScr("denied"); }
  };
  const ready = read && (!needCam || cam === "on") && (!needScr || scr === "on");
  const blocked = (needCam && cam === "denied") || (needScr && (scr === "denied" || scr === "unsupported"));
  const start = (devices: "granted" | "denied") => {
    if (p.fullscreen && canFull() && !document.fullscreenElement) document.documentElement.requestFullscreen().catch(() => {});  // needs this click
    if (devices === "denied") release();
    onStart(devices);
  };
  return (
    <div className="space-y-4">
      <Card aria-label="Exam notice">
        <h2 className="font-bold">This topic exam is proctored</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
          <li>It uses {uses(p) || "session events only"}. Everything starts when the exam starts and stops when it ends or you leave the page.</li>
          {p.fullscreen && <li>Questions are hidden while the exam is not full screen. Press the button to return; leaving full screen is recorded.</li>}
          {p.screen && <li>Share your <b>entire screen</b>, not a window or a tab. If sharing stops, questions are hidden until you share again.</li>}
          <li>{service.available ? "The camera and screen go to your institution's proctoring service for this exam only."
            : "The camera and screen stay on this device: no proctoring service is connected, so no one watches them and nothing is stored."}</li>
          <li>A few named events are recorded (for example full screen left, screen sharing stopped, tab hidden). Your teacher reviews them. They never change your levels on their own, and you can see and appeal any review.</li>
          <li>The prerequisite check, lessons and practice are never proctored.</li>
        </ul>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> I have read this notice</label>
      </Card>
      {(needCam || needScr) && (
        <Card aria-label="Device check">
          <h2 className="font-bold">Check your devices</h2>
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            {needCam && <div>
              <p className="text-sm font-semibold">{[p.camera && "Camera", p.microphone && "Microphone"].filter(Boolean).join(" and ")}</p>
              {p.camera && <video ref={video} autoPlay muted playsInline className="mt-2 aspect-video w-full max-w-xs rounded-lg bg-ink object-cover" />}
              {cam === "on" ? <p className="mt-2 text-sm font-semibold text-teal-strong">Ready</p> : cam === "denied" ? <p className="mt-2 text-sm">Not allowed. You can still take the exam another way below.</p>
                : <Button className="mt-2" onClick={askCam} disabled={cam === "asking"}>{cam === "asking" ? "Waiting for permission…" : "Allow"}</Button>}
            </div>}
            {needScr && <div>
              <p className="text-sm font-semibold">Entire screen</p>
              <p className="mt-1 text-sm text-muted">In the browser&apos;s window, choose &quot;Entire screen&quot;.</p>
              {scr === "on" ? <p className="mt-2 text-sm font-semibold text-teal-strong">Sharing your entire screen</p>
                : scr === "unsupported" ? <p className="mt-2 text-sm">This device cannot share its screen (most phones and tablets cannot). You can take the exam another way below.</p>
                  : <>{scr === "wrong" && <p role="alert" className="mt-2 text-sm text-st-support">That was a window or a tab. Choose &quot;Entire screen&quot;.</p>}
                    {scr === "denied" && <p className="mt-2 text-sm">Sharing was cancelled.</p>}
                    <Button className="mt-2" onClick={askScreen} disabled={scr === "asking"}>{scr === "asking" ? "Waiting for your choice…" : "Share my entire screen"}</Button></>}
            </div>}
          </div>
        </Card>
      )}
      {!av && p.fullscreen && !canFull() && <p className="text-sm text-muted">This browser cannot go full screen; the exam runs in the page.</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" disabled={!ready || busy} onClick={() => start("granted")}>Start the exam{p.fullscreen ? " in full screen" : ""}</Button>
        {av && (blocked || needCam || needScr) && <button type="button" className="text-sm text-muted underline disabled:opacity-50" disabled={!read || busy} onClick={() => start("denied")}>
          {p.alternative === "contact" ? "I can't use these: ask my teacher for another arrangement" : "I can't use these: take it without them"}</button>}
        <Button variant="ghost" onClick={onCancel}>Not now</Button>
      </div>
    </div>
  );
}

/** During the exam: records full-screen, screen-share, camera and tab events, and hides the questions while full screen or the
 *  screen share is missing. Stops every track and leaves full screen when the exam ends. */
export function ExamGuard({ attemptId, p, children }: { attemptId: string; p: ExamProctoring; children: ReactNode }) {
  const capturing = p.mode === "av" && p.status !== "alternative";
  const needScreen = capturing && p.screen;
  const needFull = p.fullscreen && canFull();
  const [full, setFull] = useState(() => !needFull || !!document.fullscreenElement);
  const [screen, setScreen] = useState(() => !needScreen || !!held.screen?.getVideoTracks()[0]?.enabled);
  const [scrMsg, setScrMsg] = useState<string>();
  const video = useRef<HTMLVideoElement>(null);
  const post = useRef((kind: string) => { call("POST", `/api/v1/attempts/${attemptId}/proctor/events`, { kind }).catch(() => {}); });
  const watchScreen = useRef((s: MediaStream) => {
    s.getVideoTracks()[0]?.addEventListener("ended", () => { post.current("screen_stopped"); held.screen = null; setScreen(false); });
  });

  useEffect(() => {
    const m = held, ev = post.current, first = announced !== attemptId;
    mounted += 1;
    announced = attemptId;
    if (first && needFull && document.fullscreenElement) ev("fullscreen_entered");
    if (needScreen && m.screen) { if (first) ev("screen_started"); watchScreen.current(m.screen); }
    if (capturing && m.cam) {
      if (video.current) video.current.srcObject = m.cam;
      if (first) {
        ev("camera_started");
        m.cam.getTracks().forEach((t) => t.addEventListener("ended", () => ev("track_ended")));
      }
    }
    const onFull = () => { const on = !!document.fullscreenElement; ev(on ? "fullscreen_entered" : "fullscreen_exit"); if (needFull) setFull(on); };
    const onVis = () => ev(document.hidden ? "tab_hidden" : "tab_visible");
    document.addEventListener("fullscreenchange", onFull);
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("pagehide", release);
    return () => {
      document.removeEventListener("fullscreenchange", onFull); document.removeEventListener("visibilitychange", onVis); window.removeEventListener("pagehide", release);
      mounted -= 1;
      setTimeout(() => {  // the exam really ended: stop every track and leave full screen
        if (mounted) return;
        if (capturing && held.cam) ev("camera_stopped");
        release();
        announced = "";
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      }, 0);
    };
  }, [attemptId, capturing, needFull, needScreen]);

  const reshare = async () => {
    setScrMsg(undefined);
    try {
      const s = await shareScreen();
      if (!s) { post.current("screen_not_entire"); setScrMsg("That was a window or a tab. Choose \"Entire screen\"."); return; }
      held.screen = s; watchScreen.current(s); post.current("screen_started"); setScreen(true);
    } catch { setScrMsg("Sharing was cancelled."); }
  };
  const paused = !full || !screen;
  return (
    <div>
      <p role="note" className="mb-3 rounded-xl border border-line bg-canvas px-3 py-2 text-sm">
        {p.status === "active" ? `Proctored: ${uses(p)}. Your institution's service receives the camera and screen for this exam only.`
          : p.status === "alternative" ? "You are taking this exam without the camera and screen share. Only session events are recorded; this is not counted against you."
            : p.mode === "av" ? `Proctored: ${uses(p)}. No proctoring service is connected, so the camera and screen stay on this device and no one watches them. Session events are recorded.`
              : `Session events are recorded for your teacher${p.fullscreen ? ", and the exam runs in full screen" : ""}. No camera, microphone or screen share is used.`}
      </p>
      {paused ? (
        <Card aria-label="Exam paused">
          <h2 className="font-bold">The exam is paused</h2>
          <p className="mt-1 text-sm">Questions are hidden until {!full && !screen ? "full screen and your screen share are back" : !full ? "you return to full screen" : "you share your entire screen again"}. Your answers so far are saved. This was recorded for your teacher to see; it does not change your levels.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {!full && <Button variant="primary" onClick={() => document.documentElement.requestFullscreen().catch(() => {})}>Return to full screen</Button>}
            {!screen && <Button variant={full ? "primary" : "secondary"} onClick={reshare}>Share my entire screen again</Button>}
          </div>
          {scrMsg && <p role="alert" className="mt-2 text-sm text-st-support">{scrMsg}</p>}
        </Card>
      ) : children}
      {capturing && (p.camera || p.screen) && (
        <div className="fixed bottom-3 right-3 z-30 w-40 overflow-hidden rounded-xl border border-line bg-white text-xs shadow" aria-label="Proctoring status">
          {p.camera && <video ref={video} autoPlay muted playsInline className="aspect-video w-full bg-ink object-cover" />}
          <p className="px-2 pt-1">{p.camera ? "● Camera on" : p.microphone ? "● Microphone on" : ""}</p>
          {p.screen && <p className="px-2">{screen ? "● Entire screen shared" : "○ Screen not shared"}</p>}
          {p.fullscreen && <p className="px-2 pb-1">{full ? "● Full screen" : "○ Not full screen"}</p>}
        </div>
      )}
    </div>
  );
}

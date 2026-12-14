"use client";
import { useEffect, useRef, useState } from "react";
import { call } from "@/lib/api";

export type Proctoring = { mode: "off" | "events" | "av"; camera: boolean; microphone: boolean; alternative: string; protected?: boolean; status?: string | null;
  reason?: string | null; client?: Record<string, unknown> };

export function stopAll(stream: MediaStream | null) {
  stream?.getTracks().forEach((t) => t.stop());
}

/** Explicit device check: asks for the camera/microphone only when the learner presses the button. */
export function useDeviceCheck(c: { camera: boolean; microphone: boolean }) {
  const [state, setState] = useState<"idle" | "asking" | "granted" | "denied">("idle");
  const stream = useRef<MediaStream | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => () => stopAll(stream.current), []);  // leaving the page stops every track
  return {
    state, video,
    async ask() {
      setState("asking");
      try {
        stream.current = await navigator.mediaDevices.getUserMedia({ video: c.camera, audio: c.microphone });
        if (video.current) video.current.srcObject = stream.current;
        setState("granted");
      } catch { setState("denied"); }
    },
    release() { stopAll(stream.current); stream.current = null; },
  };
}

/** Capture inside an open exam only. The preview stays on this device; tracks stop on submit, exit or failure. */
export function Capture({ sessionId, p }: { sessionId: string; p: Proctoring }) {
  const video = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<"starting" | "on" | "stopped">("starting");
  useEffect(() => {
    let stream: MediaStream | null = null, live = true;
    const post = (kind: string) => call("POST", `/api/v1/sessions/${sessionId}/proctor/events`, { kind }).catch(() => {});
    const stop = () => { stopAll(stream); stream = null; };
    navigator.mediaDevices.getUserMedia({ video: p.camera, audio: p.microphone }).then((s) => {
      if (!live) { stopAll(s); return; }
      stream = s;
      if (video.current) video.current.srcObject = s;
      s.getTracks().forEach((t) => t.addEventListener("ended", () => { post("track_ended"); setState("stopped"); }));
      setState("on"); post("camera_started");
    }).catch(() => { setState("stopped"); post("track_ended"); });
    const off = () => { if (!document.fullscreenElement && document.fullscreenEnabled) post("fullscreen_exit"); };
    const net = () => post("disconnect");
    window.addEventListener("pagehide", stop);
    window.addEventListener("online", net);
    document.addEventListener("fullscreenchange", off);
    return () => {
      live = false; stop(); post("camera_stopped");
      window.removeEventListener("pagehide", stop); window.removeEventListener("online", net); document.removeEventListener("fullscreenchange", off);
    };
  }, [sessionId, p.camera, p.microphone]);
  return (
    <div className="fixed bottom-3 right-3 z-30 w-36 overflow-hidden rounded-xl border border-line bg-white text-xs shadow" aria-label="Camera preview">
      {p.camera && <video ref={video} autoPlay muted playsInline className="aspect-video w-full bg-ink object-cover" />}
      <p className="px-2 py-1">{state === "on" ? "● Camera on (this test only)" : state === "starting" ? "Starting camera…" : "Camera stopped"}</p>
    </div>
  );
}

export function ProctorBanner({ p }: { p: Proctoring }) {
  const text = p.status === "active" ? `This test uses ${[p.camera && "your camera", p.microphone && "your microphone"].filter(Boolean).join(" and ")}. It stops when you submit.`
    : p.status === "unavailable" ? "Camera proctoring is not available right now, so this test is not camera-monitored. Only session events are recorded."
      : p.status === "alternative" ? "You are taking this test without a camera. Only session events are recorded; this is not counted against you."
        : "Session events (for example when this tab is hidden) are recorded for your teacher. No camera or microphone is used.";
  return <p role="note" className="rounded-xl border border-line bg-canvas px-3 py-2 text-sm">{text}</p>;
}

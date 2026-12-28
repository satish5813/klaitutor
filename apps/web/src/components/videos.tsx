"use client";
import { useState } from "react";
import { Badge, Button, ErrorState, Field, inputCls } from "./ui";
import { ApiErr, call } from "@/lib/api";

export type Video = { id: string; title: string; url: string; start: number | null; end: number | null; note: string;
  provider: "youtube" | "drive" | "link" | "local"; embed: string | null; status?: string; ai?: boolean; seconds?: number };

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
/** "2:05", "125" or "" → seconds; NaN when unreadable. */
const secs = (x: string) => !x.trim() ? null : /^\d+$/.test(x.trim()) ? Number(x) : /^\d+:\d{1,2}$/.test(x.trim())
  ? Number(x.split(":")[0]) * 60 + Number(x.split(":")[1]) : NaN;

function part(v: Video) {
  if (v.start && v.end) return `Watch ${clock(v.start)} to ${clock(v.end)}`;
  if (v.start) return `Start at ${clock(v.start)}`;
  if (v.end) return `Watch up to ${clock(v.end)}`;
  return null;
}

/** One faculty-recommended video: played in the page for YouTube and Drive, otherwise opened in a new tab. */
export function VideoCard({ v, staff, demo }: { v: Video; staff?: boolean; demo?: boolean }) {
  const p = part(v);
  return (
    <article className="overflow-hidden rounded-xl border border-line bg-surface">
      {v.provider === "local" && (
        <div className="aspect-video bg-ink"><video src={v.url} controls preload="metadata" className="h-full w-full" aria-label={v.title} /></div>
      )}
      {v.embed && (
        <div className="aspect-video bg-ink">
          <iframe src={v.embed} title={v.title} className="h-full w-full" loading="lazy" allowFullScreen
            allow="encrypted-media; picture-in-picture; fullscreen" referrerPolicy="strict-origin-when-cross-origin"
            sandbox="allow-scripts allow-same-origin allow-presentation allow-popups" />
        </div>
      )}
      <div className="p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h3 className="font-bold">{v.title}</h3>
          {staff && v.status && <Badge tone={v.status === "approved" ? "teal" : "lavender"}>{v.status === "approved" ? "Approved" : "Draft: accept it in Review & release"}</Badge>}
        </div>
        {p && <p className="mt-1 text-sm font-semibold text-teal-strong">{p}{v.provider === "drive" && v.start ? " (move the player to this time)" : ""}</p>}
        {v.note && <p className="mt-1 text-sm">{v.note}</p>}
        {v.provider === "local" ? <p className="mt-2 text-sm text-muted">{v.ai ? (demo ? "Demo: computer-made whiteboard explainer, your notes in a synthetic voice. Not individually checked by a teacher yet." : "Computer-made whiteboard explainer: your notes in a synthetic voice, checked and approved by your teacher.") : "Approved by your teacher."}{v.seconds ? ` ${clock(Math.round(v.seconds))} long.` : ""}</p>
          : <a href={v.url} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block text-sm font-semibold text-teal-strong underline">
            {v.embed ? "Open in a new tab" : "Open the video"}</a>}
      </div>
    </article>
  );
}

export function VideoList({ videos, staff, demo }: { videos: Video[]; staff?: boolean; demo?: boolean }) {
  return <div className="grid gap-4 lg:grid-cols-2">{videos.map((v) => <VideoCard key={v.id} v={v} staff={staff} demo={demo} />)}</div>;
}

/** Faculty paste a link and, if only part of it matters, the start and end time. */
export function AddVideo({ versionId, nodeId, onAdded }: { versionId: string; nodeId: string; onAdded: () => void }) {
  const [f, setF] = useState({ title: "", url: "", start: "", end: "", note: "" });
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const start = secs(f.start), end = secs(f.end);
  const bad = Number.isNaN(start) || Number.isNaN(end);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(undefined);
    try {
      await call("POST", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}/videos`, { ...f, start, end });
      setF({ title: "", url: "", start: "", end: "", note: "" });
      onAdded();
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="rounded-xl border border-line bg-canvas p-4">
      <h3 className="font-bold">Attach a video</h3>
      <p className="mb-3 text-sm text-muted">YouTube and Google Drive links play inside the topic; other links open in a new tab. Nothing is downloaded.</p>
      <div className="grid gap-3 md:grid-cols-2">
        <Field id="v-title" label="Title"><input id="v-title" className={inputCls} required minLength={3} value={f.title} onChange={set("title")} placeholder="e.g. Inner and left joins explained" /></Field>
        <Field id="v-url" label="Link"><input id="v-url" className={inputCls} required type="url" value={f.url} onChange={set("url")} placeholder="https://www.youtube.com/watch?v=…" /></Field>
        <Field id="v-start" label="Start (optional)" hint="minutes:seconds, e.g. 2:05"><input id="v-start" className={inputCls} value={f.start} onChange={set("start")} placeholder="0:00" /></Field>
        <Field id="v-end" label="End (optional)"><input id="v-end" className={inputCls} value={f.end} onChange={set("end")} placeholder="end of video" /></Field>
      </div>
      <div className="mt-3"><Field id="v-note" label="Note for students (optional)"><input id="v-note" className={inputCls} maxLength={500} value={f.note} onChange={set("note")} placeholder="What to look for while watching" /></Field></div>
      {bad && <p className="mt-2 text-sm text-st-support">Write times as minutes:seconds, e.g. 2:05.</p>}
      {err && <div className="mt-3"><ErrorState error={err} /></div>}
      <Button className="mt-3" variant="primary" type="submit" disabled={busy || bad}>{busy ? "Attaching…" : "Attach video"}</Button>
    </form>
  );
}

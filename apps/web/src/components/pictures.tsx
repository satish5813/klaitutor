"use client";
import { useEffect, useState } from "react";
import { ImageIcon } from "lucide-react";
import { Badge, Button, ErrorState, Loading } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

type Pic = { id: string; status: string; state: string; url: string | null; idea: string; alt: string; error?: string; model?: string; role?: string };

/** Staff: draw a picture of the topic's analogy with the local image model (free, about 40 seconds). It is a draft until accepted in Review & release. */
export function Pictures({ versionId, nodeId, draft }: { versionId: string; nodeId: string; draft: boolean }) {
  const q = useQuery(`pictures:${versionId}:${nodeId}`, () => call<{ available: boolean; items: Pic[] }>("GET", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}/illustrations`));
  const [idea, setIdea] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiErr>();
  const drawing = q.data?.items.some((p) => p.state === "generating");
  useEffect(() => {
    if (!drawing) return;
    const t = setInterval(q.reload, 5000);
    return () => clearInterval(t);
  }, [drawing, q.reload]);
  async function draw() {
    setBusy(true); setErr(undefined);
    try { await call("POST", `/api/v1/versions/${versionId}/topics/${encodeURIComponent(nodeId)}/illustration`, { idea }); setIdea(""); q.reload(); }
    catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }
  if (q.loading && !q.data) return <Loading />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">A friendly picture of the topic&apos;s analogy, drawn on this server by a free image model. It never contains text, so it is for mood and
        analogy only; diagrams are drawn from the notes. Learners see it only after you accept it in Review &amp; release, labelled as AI-made.</p>
      {d.items.length === 0 && <p className="rounded-xl border border-dashed border-line bg-canvas p-6 text-center text-muted">No pictures yet.</p>}
      <ul className="grid gap-4 sm:grid-cols-2">
        {d.items.map((p) => (
          <li key={p.id} className="rounded-2xl border border-line p-3">
            {p.state === "ready" && p.url ? <img src={p.url} alt={p.alt} className={`w-full rounded-xl bg-canvas ${p.role === "concept_map" ? "max-h-96 object-contain" : "aspect-square object-cover"}`} />  // eslint-disable-line @next/next/no-img-element -- served by our own API with the session cookie
              : <div className="grid aspect-square place-items-center rounded-xl bg-canvas text-sm text-muted">{p.state === "failed" ? `Failed: ${p.error ?? "unknown"}` : "Drawing… about 40 seconds"}</div>}
            <p className="mt-2 text-sm">{p.idea}</p>
            <p className="mt-1 flex flex-wrap gap-2 text-xs"><Badge tone={p.status === "approved" ? "teal" : "warn"}>{p.status === "approved" ? "Approved" : "Draft: review before learners see it"}</Badge>
              <span className="text-muted">{p.role === "concept_map" ? "Concept map made from the notes, no AI model" : `AI-made${p.model ? ` · ${p.model}` : ""}`}</span></p>
          </li>))}
      </ul>
      {draft ? (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void draw(); }}>
          <label className="min-w-0 flex-1 text-sm font-semibold">What should it show? <span className="font-normal text-muted">(blank: from the notes&apos; analogy)</span>
            <input value={idea} onChange={(e) => setIdea(e.target.value)} maxLength={300} className="mt-1 min-h-11 w-full rounded-xl border border-line bg-white px-3 font-normal" /></label>
          <Button type="submit" disabled={busy || !d.available || drawing}><ImageIcon aria-hidden="true" size={16} />{busy ? "Starting…" : "Draw a picture"}</Button>
        </form>
      ) : <p className="text-sm text-muted">This release is published and frozen. Choose &quot;New draft version&quot; on the course page to add pictures.</p>}
      {!d.available && <p className="text-sm text-amber-800">The image model is not installed on this server.</p>}
      {err && <ErrorState error={err} />}
    </div>
  );
}

"use client";
import { Suspense, useCallback, useState } from "react";
import { createPortal } from "react-dom";
import { AdminShell } from "@/components/shell";
import { SlideCanvas } from "@/components/slide-canvas";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, inputCls } from "@/components/ui";
import { VersionPicker } from "@/components/version-picker";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { buildPptx, type Deck, type El } from "@/lib/slides";

type Issue = { code: string; severity: string; role: string; message: string };
type DeckRow = { deck: string; node: string; language: string; slides: number; errors: number; statuses: Record<string, number>; first_id: string };
type Preview = { asset: { id: string; key: string; status: string; version: number; language: string; is_demo: boolean; content: Record<string, unknown> }; layout: { elements: El[]; issues: Issue[] }; notes: string; tts: { script: string; status: string } | null; deck: { id: string; n: number; title: string; status: string; errors: number }[] };

function Editor({ p, onSaved }: { p: Preview; onSaved: () => void }) {
  const c = p.asset.content as { title?: string; blocks?: string[]; steps?: string[]; speakerNotes?: string };
  const listKey = c.steps ? "steps" : "blocks";
  const [title, setTitle] = useState(c.title ?? "");
  const [lines, setLines] = useState(((c.steps ?? c.blocks) ?? []).join("\n"));
  const [notes, setNotes] = useState(c.speakerNotes ?? "");
  const [err, setErr] = useState<ApiErr>();
  const save = async () => {
    setErr(undefined);
    try {
      await call("PUT", `/api/v1/assets/${p.asset.id}`, { content: { ...c, title, [listKey]: lines.split("\n").map((l) => l.trim()).filter(Boolean), speakerNotes: notes }, note: "edited in slide studio" });
      onSaved();
    } catch (x) { setErr(x as ApiErr); }
  };
  return (
    <div className="space-y-2">
      <label className="block text-sm font-semibold" htmlFor="st">Title</label><input id="st" className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} />
      <label className="block text-sm font-semibold" htmlFor="sl">{listKey === "steps" ? "Steps" : "Points"} (one per line)</label><textarea id="sl" rows={5} className={inputCls} value={lines} onChange={(e) => setLines(e.target.value)} />
      <label className="block text-sm font-semibold" htmlFor="sn">Speaker notes</label><textarea id="sn" rows={3} className={inputCls} value={notes} onChange={(e) => setNotes(e.target.value)} />
      {err && <ErrorState error={err} />}
      <Button size="sm" variant="primary" onClick={save}>Save as new version</Button>
    </div>
  );
}

function Studio({ versionId }: { versionId: string }) {
  const decks = useQuery(`decks:${versionId}`, () => call<DeckRow[]>("GET", `/api/v1/versions/${versionId}/decks`));
  const [sel, setSel] = useState<string>();
  const current = sel ?? decks.data?.[0]?.first_id;
  const pv = useQuery(`pv:${current}`, () => (current ? call<Preview>("GET", `/api/v1/assets/${current}/preview`) : Promise.resolve(undefined)));
  const [overflow, setOverflow] = useState<string[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiErr>();
  const [printDeck, setPrintDeck] = useState<Deck>();
  const onOverflow = useCallback((r: string[]) => setOverflow(r), []);
  if (decks.loading) return <Loading />;
  if (decks.error) return <ErrorState error={decks.error} onRetry={decks.reload} />;
  if (!decks.data?.length) return <Empty title="No slides yet">Run a build with the slides format, or seed curated material.</Empty>;
  const p = pv.data;
  const act = async (fn: () => Promise<void>) => { setErr(undefined); setMsg(""); try { await fn(); } catch (x) { setErr(x as ApiErr); } };
  const exportDeck = () => act(async () => {
    const d = await call<Deck>("GET", `/api/v1/assets/${current}/export`);
    await buildPptx(d).writeFile({ fileName: `${d.deck.replace(":", "-")}.pptx` });
    setMsg(`Exported ${d.slides.length} editable slides.`);
  });
  const printPdf = () => act(async () => {
    const d = await call<Deck>("GET", `/api/v1/assets/${current}/export`);
    setPrintDeck(d);
    document.body.classList.add("printing-deck");
    setTimeout(() => { window.print(); document.body.classList.remove("printing-deck"); }, 300);
  });
  const regenerate = () => act(async () => {
    const r = await call<{ invalidated: string[] }>("POST", `/api/v1/assets/${current}/regenerate`);
    setMsg(`Slide redrafted as a draft for review. Marked stale: ${r.invalidated.join(", ") || "nothing"}.`);
    pv.reload(); decks.reload();
  });
  const issues = [...(p?.layout.issues ?? []), ...overflow.map((role) => ({ code: "browser_overflow", severity: "error", role, message: `${role} overflows in the browser render` }))];
  return (
    <div className="grid gap-4 xl:grid-cols-[220px_minmax(0,1fr)_340px]">
      <Card aria-label="Decks">
        <h2 className="font-bold">Decks</h2>
        <ul className="mt-2 space-y-1 text-sm">{decks.data.map((d) => (
          <li key={d.deck}><button onClick={() => setSel(d.first_id)} className={`w-full rounded-lg px-2 py-1 text-left hover:bg-canvas ${p?.deck.some((s) => s.id === d.first_id) ? "bg-teal/10" : ""}`}>
            <span className="font-mono text-xs">{d.deck}</span><br /><span className="text-xs text-muted">{d.slides} slides · {d.language === "te" ? "Telugu" : "English"}{d.errors ? ` · ${d.errors} errors` : ""}</span></button></li>))}</ul>
      </Card>
      <div className="min-w-0 space-y-3">
        {pv.loading && <Loading />}
        {pv.error && <ErrorState error={pv.error} onRetry={pv.reload} />}
        {p && <>
          <SlideCanvas elements={p.layout.elements} lang={p.asset.language} demo={p.asset.is_demo} onOverflow={onOverflow} />
          <ol aria-label="Slides in this deck" className="flex gap-2 overflow-x-auto pb-1">{p.deck.map((s) => (
            <li key={s.id}><button onClick={() => setSel(s.id)} aria-current={s.id === current} className={`w-28 rounded-lg border p-1 text-left text-xs ${s.id === current ? "border-teal bg-teal/10" : "border-line bg-white"}`}>
              <span className="font-mono">{s.n}</span> {s.title.slice(0, 28)}{s.errors > 0 && <span className="text-st-revision"> ⚠</span>}</button></li>))}</ol>
          <div className="flex flex-wrap gap-2">
            <Button onClick={exportDeck} variant="primary">Export PPTX</Button>
            <Button onClick={printPdf}>Print / PDF</Button>
            <Button onClick={regenerate} variant="ghost">Regenerate this slide</Button>
          </div>
          {msg && <p role="status" className="text-sm text-teal">{msg}</p>}
          {err && <ErrorState error={err} />}
        </>}
      </div>
      {p && (
        <div className="space-y-3">
          <Card>
            <div className="flex flex-wrap gap-2"><Badge tone={p.asset.status === "approved" ? "teal" : "lavender"}>{p.asset.status}</Badge><Badge>v{p.asset.version}</Badge>{p.asset.language === "te" && <Badge tone="warn">Telugu draft</Badge>}</div>
            <h2 className="mt-3 font-bold">Layout check</h2>
            {issues.length ? <ul className="mt-1 space-y-1 text-sm">{issues.map((i, k) => <li key={k} className={i.severity === "error" ? "text-st-revision" : "text-st-developing"}>{i.severity === "error" ? "✗" : "!"} {i.message}</li>)}</ul> : <p className="mt-1 text-sm text-teal">✓ No clipping, collisions, broken media or small text</p>}
          </Card>
          <Card><h2 className="font-bold">Edit slide</h2><div className="mt-2"><Editor key={`${p.asset.id}:${p.asset.version}`} p={p} onSaved={() => { pv.reload(); decks.reload(); setMsg("Saved. The narration script for this slide is now marked stale."); }} /></div></Card>
          <Card><h2 className="font-bold">Narration script</h2>{p.tts ? <><p className="mt-1 text-sm">{p.tts.script}</p><p className="mt-1 text-xs text-muted">Status: {p.tts.status} · read aloud by the learner&apos;s browser voice; no video is generated.</p></> : <p className="text-sm text-muted">None</p>}</Card>
        </div>
      )}
      {printDeck && typeof document !== "undefined" && createPortal(
        <div className="print-deck">{printDeck.slides.map((s) => <SlideCanvas key={s.n} elements={s.elements} lang={printDeck.language} demo={printDeck.is_demo} />)}</div>, document.body)}
    </div>
  );
}

export default function StudioPage() {
  return <AdminShell><PageHeader eyebrow="Slide and graphic studio" title="Slide studio" /><Suspense><VersionPicker>{(v) => <Studio key={v} versionId={v} />}</VersionPicker></Suspense></AdminShell>;
}

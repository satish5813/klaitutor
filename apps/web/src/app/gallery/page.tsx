"use client";
import { useState } from "react";
import { Badge, Button, Card, DemoLabel, Dialog, Empty, ErrorState, Field, inputCls, Loading, PageHeader, StatusLegend, StatusPill } from "@/components/ui";
import { ApiErr } from "@/lib/api";

/** Component gallery: every shared component in each state. */
export default function Gallery() {
  const [open, setOpen] = useState(false);
  return (
    <main id="main" className="mx-auto max-w-5xl px-4 py-8">
      <PageHeader eyebrow="Design system" title="Component gallery" />
      <div className="grid gap-4 md:grid-cols-2">
        <Card><h2 className="mb-3 font-bold">Buttons</h2><div className="flex flex-wrap gap-2"><Button variant="primary">Primary</Button><Button>Secondary</Button><Button variant="ghost">Ghost</Button><Button variant="danger">Remove</Button><Button disabled>Disabled</Button></div></Card>
        <Card><h2 className="mb-3 font-bold">Badges</h2><div className="flex flex-wrap gap-2"><Badge>Neutral</Badge><Badge tone="teal">Teal</Badge><Badge tone="lavender">Highlight</Badge><Badge tone="warn">Pending</Badge><DemoLabel /></div></Card>
        <Card><h2 className="mb-3 font-bold">Knowledge status (icon + text + colour)</h2><StatusLegend /><p className="mt-3 text-sm text-muted">Compact: <StatusPill status="verified" compact /> <StatusPill status="support" compact /></p></Card>
        <Card><h2 className="mb-3 font-bold">Form</h2><Field id="g1" label="Course code" hint="Example: 26BB1314E"><input id="g1" className={inputCls} aria-describedby="g1-hint" /></Field></Card>
        <Card><h2 className="mb-3 font-bold">States</h2><Loading /><Empty title="Nothing yet">Empty state copy.</Empty><div className="mt-3"><ErrorState error={new ApiErr(500, "x", "Could not load the map", "req-123")} onRetry={() => {}} /></div></Card>
        <Card><h2 className="mb-3 font-bold">Dialog</h2><Button onClick={() => setOpen(true)}>Open dialog</Button><Dialog open={open} onClose={() => setOpen(false)} title="Try a different way?"><p className="text-sm">Escape closes and focus returns to the button.</p><div className="mt-4 flex justify-end"><Button variant="primary" onClick={() => setOpen(false)}>Stay here</Button></div></Dialog></Card>
        <Card><h2 className="mb-3 font-bold" lang="te">తెలుగు వచనం</h2><p lang="te">ఈ పాఠం జాయిన్లను వివరిస్తుంది. పట్టికలను ఎలా కలపాలో నేర్చుకోండి.</p></Card>
      </div>
    </main>
  );
}

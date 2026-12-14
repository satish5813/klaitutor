"use client";
import { useState } from "react";
import { Badge, Button, Card } from "@/components/ui";

export type Preview = { source: string; feed_hash: string; counts: Record<string, number>; changes: { kind: string; ref: string; action: string; detail: string }[];
  conflicts: { kind: string; ref: string; reason: string }[]; not_in_feed: { offering: string; learner: string; erp_id: string | null }[] };
const ACTION: Record<string, string> = { create: "Create", link: "Link existing", update: "Update", unchanged: "No change" };

/** What a feed (ERP export or staff spreadsheet) would change, with conflicts; admins apply. */
export function FeedPreview({ pv, canApply, onApply, idLabel = "Record" }: { pv: Preview; canApply: boolean; onApply: () => void; idLabel?: string }) {
  const [show, setShow] = useState(["create", "update", "link", "unchanged"].find((k) => pv.counts[k]) ?? "create");
  const rows = pv.changes.filter((c) => c.action === show);
  const n = pv.counts.create + pv.counts.link + pv.counts.update;
  return (
    <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <Card aria-label="Changes">
        <div className="flex flex-wrap gap-2" role="tablist">{["create", "link", "update", "unchanged"].map((k) => (
          <button key={k} role="tab" aria-selected={show === k} className={`rounded-lg border px-2 py-1 text-sm ${show === k ? "border-teal bg-teal/10" : "border-line"}`} onClick={() => setShow(k)}>{ACTION[k]} · {pv.counts[k]}</button>))}</div>
        <div className="mt-2 max-h-[28rem] overflow-auto">
          <table className="w-full text-left text-sm"><thead><tr className="text-xs text-muted"><th>Type</th><th>{idLabel}</th><th>Detail</th></tr></thead>
            <tbody>{rows.map((c, i) => <tr key={i} className="border-t border-line"><td className="py-1"><Badge>{c.kind}</Badge></td><td>{c.ref}</td><td>{c.detail}</td></tr>)}</tbody></table>
        </div>
        {!rows.length && <p className="mt-2 text-sm text-muted">Nothing in this group.</p>}
        {canApply ? <Button className="mt-3" variant="primary" onClick={onApply} disabled={!n}>Apply {n} change{n === 1 ? "" : "s"}</Button>
          : <p className="mt-3 text-sm text-muted">An admin applies these changes.</p>}
      </Card>
      <div className="space-y-4">
        <Card aria-label="Conflicts"><h2 className="font-bold">Conflicts · {pv.conflicts.length}</h2><p className="text-xs text-muted">Skipped until fixed. Correct the sheet and upload it again.</p>
          <ul className="mt-2 max-h-72 overflow-auto text-sm">{pv.conflicts.map((c, i) => <li key={i} className="border-t border-line py-1"><b>{c.ref}</b> ({c.kind}): {c.reason}</li>)}</ul></Card>
        {!!pv.not_in_feed.length && <Card aria-label="Not in feed"><h2 className="font-bold">Enrolled here, not in this list · {pv.not_in_feed.length}</h2>
          <p className="text-xs text-muted">Nothing is removed automatically. Withdraw them from the class if they left.</p>
          <ul className="mt-2 max-h-72 overflow-auto text-sm">{pv.not_in_feed.map((x, i) => <li key={i} className="border-t border-line py-1">{x.learner} · {x.offering}{x.erp_id ? ` (${x.erp_id})` : " (not linked)"}</li>)}</ul></Card>}
      </div>
    </div>
  );
}

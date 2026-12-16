"use client";
import Link from "next/link";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { hasRole, useSession } from "@/lib/session";

type Prov = { model: string | null; key_set: boolean; key_hint: string | null; key_from: string | null };
type Ai = { mode: string; gemini: Prov; openai: Prov; last_test: { ok?: boolean; message?: string; at?: string };
  checks: { key: string; label: string; ok: boolean }[]; live_ready: boolean; price?: { input_token?: string; output_token?: string } };
const MODES = [
  ["off", "Off", "No AI. Build gives blank lessons with your PDF passages beside them; your team writes everything."],
  ["fixture", "Sample drafts (practice)", "Placeholder drafts marked as samples, so you can practise the whole flow. No AI, no cost."],
  ["live", "On", "Real drafts from your provider. Every draft still needs a teacher's review before students see it."],
];
const FIX: Record<string, string> = { budget: "/admin/costs" };
const fmt = (x?: string) => (x ? Number(x).toLocaleString("en-IN", { maximumFractionDigits: 2 }) : "");

export default function Settings() {
  const { me } = useSession();
  const admin = hasRole(me, "admin");
  const q = useQuery("ai", () => call<Ai>("GET", "/api/v1/admin/ai"));
  const [err, setErr] = useState<ApiErr>();
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true); setErr(undefined); setMsg("");
    try { await fn(); setMsg(ok); q.reload(); } catch (e) { setErr(e as ApiErr); } finally { setBusy(false); }
  }
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: Record<string, string> = { gemini_model: String(f.get("gemini_model") ?? "") };
    if (f.get("gemini_key")) body.gemini_key = String(f.get("gemini_key"));
    if (f.get("openai_model") !== null) body.openai_model = String(f.get("openai_model"));
    if (f.get("openai_key")) body.openai_key = String(f.get("openai_key"));
    const form = e.currentTarget;
    await act(() => call("PUT", "/api/v1/admin/ai", body), "Saved. Keys are stored encrypted and are never shown again.");
    form.reset();
  }
  if (q.loading) return <AdminShell><Loading /></AdminShell>;
  if (q.error) return <AdminShell><ErrorState error={q.error} onRetry={q.reload} /></AdminShell>;
  const ai = q.data!;
  return (
    <AdminShell>
      <PageHeader eyebrow="Settings" title="AI setup" />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-4">
          <Card aria-label="AI mode">
            <h2 className="font-bold">How material is drafted</h2>
            <div className="mt-3 grid gap-2" role="radiogroup" aria-label="AI mode">
              {MODES.map(([k, label, note]) => {
                const blocked = k === "live" && !ai.live_ready && ai.mode !== "live";
                return (
                  <button key={k} role="radio" aria-checked={ai.mode === k} disabled={!admin || busy || blocked}
                    onClick={() => act(() => call("PUT", "/api/v1/admin/ai", { mode: k }), `Mode set to ${label}.`)}
                    className={`rounded-xl border p-3 text-left disabled:cursor-not-allowed disabled:opacity-60 ${ai.mode === k ? "border-teal bg-teal-soft" : "border-line bg-surface hover:border-teal"}`}>
                    <span className="flex items-center gap-2 font-semibold">{label}{ai.mode === k && <Badge tone="teal">current</Badge>}{blocked && <Badge>finish the checklist</Badge>}</span>
                    <span className="mt-0.5 block text-sm text-muted">{note}</span>
                  </button>
                );
              })}
            </div>
          </Card>
          <Card aria-label="Provider">
            <h2 className="font-bold">Provider key</h2>
            <p className="text-sm text-muted">Main drafting model. The key is stored encrypted on the server and never shown again; leave the field empty to keep the saved key.</p>
            <form onSubmit={save} className="mt-3 flex flex-col gap-3">
              <Field id="gemini_key" label="Gemini API key" hint={ai.gemini.key_set ? `Saved${ai.gemini.key_hint ? ` (ends …${ai.gemini.key_hint})` : ""}${ai.gemini.key_from === "server file" ? " in the server file" : ""}. Enter a new one to replace it.` : "Not set."}>
                <input id="gemini_key" name="gemini_key" type="password" autoComplete="off" className={inputCls} disabled={!admin} /></Field>
              <Field id="gemini_model" label="Model id" hint="As your provider names it, e.g. gemini-2.5-flash"><input id="gemini_model" name="gemini_model" defaultValue={ai.gemini.model ?? ""} className={inputCls} disabled={!admin} /></Field>
              <details>
                <summary className="cursor-pointer text-sm font-semibold">Optional second reviewer (OpenAI)</summary>
                <div className="mt-2 flex flex-col gap-3">
                  <Field id="openai_key" label="OpenAI API key" hint={ai.openai.key_set ? `Saved${ai.openai.key_hint ? ` (ends …${ai.openai.key_hint})` : ""}.` : "Not set."}>
                    <input id="openai_key" name="openai_key" type="password" autoComplete="off" className={inputCls} disabled={!admin} /></Field>
                  <Field id="openai_model" label="Reviewer model id"><input id="openai_model" name="openai_model" defaultValue={ai.openai.model ?? ""} className={inputCls} disabled={!admin} /></Field>
                </div>
              </details>
              {admin ? (
                <div className="flex flex-wrap gap-2">
                  <Button variant="primary" type="submit" disabled={busy}>Save</Button>
                  <Button type="button" disabled={busy || !ai.gemini.key_set || !ai.gemini.model}
                    onClick={() => act(async () => { const r = await call<{ ok: boolean; message: string }>("POST", "/api/v1/admin/ai/test", { provider: "gemini" }); if (!r.ok) throw new ApiErr(422, "test_failed", r.message); }, "Connection works.")}>
                    Test connection</Button>
                </div>
              ) : <p className="text-sm text-muted">Only an admin can change these settings.</p>}
            </form>
          </Card>
          <Card aria-label="Price">
            <h2 className="font-bold">Price, for the meter</h2>
            <p className="text-sm text-muted">Enter the provider&apos;s price for {ai.gemini.model || "the model above"} in rupees per million tokens, from its pricing page. Every AI button shows its cost from this; AI cannot be switched on without it.</p>
            {ai.price?.input_token && <p className="mt-1 text-sm">Current: input ₹{fmt(ai.price.input_token)} · output ₹{fmt(ai.price.output_token)} per million tokens</p>}
            {admin && (
              <form className="mt-3 grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                const form = e.currentTarget;
                await act(() => call("POST", "/api/v1/admin/ai/price", { input_rupees_per_million: f.get("pin"), output_rupees_per_million: f.get("pout"), source: f.get("psrc") }), "Price saved.");
                form.reset();
              }}>
                <Field id="pin" label="Input ₹ per 1M tokens"><input id="pin" name="pin" type="number" step="any" min="0" required className={inputCls} /></Field>
                <Field id="pout" label="Output ₹ per 1M tokens"><input id="pout" name="pout" type="number" step="any" min="0" required className={inputCls} /></Field>
                <div className="sm:col-span-2"><Field id="psrc" label="Where the price is from" hint="e.g. provider pricing page, date, exchange rate used"><input id="psrc" name="psrc" required minLength={3} className={inputCls} /></Field></div>
                <div><Button type="submit" disabled={busy || !ai.gemini.model}>Save price</Button></div>
              </form>
            )}
          </Card>
          {err && <ErrorState error={err} />}
          {msg && <p role="status" className="text-sm font-semibold text-teal">{msg}</p>}
        </div>
        <Card aria-label="Checklist for AI on">
          <h2 className="font-bold">Before AI can be switched on</h2>
          <ul className="mt-2 space-y-2 text-sm">
            {ai.checks.map((c) => (
              <li key={c.key} className="flex items-start gap-2">
                <span aria-hidden="true" className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-bold ${c.ok ? "bg-teal text-white" : "border border-line text-muted"}`}>{c.ok ? "✓" : ""}</span>
                <span>{c.label}<span className="sr-only">{c.ok ? " (done)" : " (to do)"}</span>{!c.ok && FIX[c.key] && <> · <Link className="text-teal underline" href={FIX[c.key]}>set it</Link></>}</span>
              </li>
            ))}
          </ul>
          {ai.last_test.message && <p className={`mt-3 text-sm ${ai.last_test.ok ? "text-teal" : "text-st-developing"}`}>Last test{ai.last_test.at ? ` (${ai.last_test.at})` : ""}: {ai.last_test.message}</p>}
          <p className="mt-3 text-xs text-muted">The test reads the model&apos;s description only; it does not generate text and is not billed.</p>
        </Card>
      </div>
    </AdminShell>
  );
}

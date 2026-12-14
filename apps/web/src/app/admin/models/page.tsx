"use client";
import { useState } from "react";
import { AdminShell } from "@/components/shell";
import { Badge, Button, Card, ErrorState, Field, inputCls, Loading, PageHeader } from "@/components/ui";
import { ApiErr, call } from "@/lib/api";
import { ist, useQuery } from "@/lib/hooks";

type Models = { status: { mode: string; gemini: string; openai_reviewer: string }; rules_version: string; templates: { name: string; version: string; task: string }[]; prices: { id: string; provider: string; model: string; unit: string; paise_per_unit: string; effective_from: string; source: string; fx_basis: string }[] };
type Usage = { totals: { provider: string; calls: number; cost_paise: string }[]; rows: { id: string; provider: string; model: string; template: string; purpose: string; input_tokens: number; output_tokens: number; cost_paise: string; outcome: string; created_at: string }[] };

export default function ModelsPage() {
  const m = useQuery("models", () => call<Models>("GET", "/api/v1/admin/models"));
  const u = useQuery("usage", () => call<Usage>("GET", "/api/v1/usage"));
  const [err, setErr] = useState<ApiErr>();
  async function addPrice(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget));
    try { await call("POST", "/api/v1/admin/prices", f); m.reload(); } catch (x) { setErr(x as ApiErr); }
  }
  return (
    <AdminShell>
      <PageHeader eyebrow="Model gateway" title="Models and usage" />
      {m.loading && <Loading />}
      {m.error && <ErrorState error={m.error} onRetry={m.reload} />}
      {m.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="font-bold">Status</h2>
            <dl className="mt-2 grid grid-cols-2 gap-2 text-sm">
              <dt>AI mode</dt><dd><Badge tone={m.data.status.mode === "live" ? "warn" : "neutral"}>{m.data.status.mode}</Badge></dd>
              <dt>Gemini (primary)</dt><dd>{m.data.status.gemini}</dd>
              <dt>OpenAI (reviewer)</dt><dd>{m.data.status.openai_reviewer}</dd>
              <dt>System rules</dt><dd>{m.data.rules_version}</dd>
            </dl>
            <p className="mt-3 text-xs text-muted">Providers are configured only through server environment variables. “Configured” means keys are present, not that a live call has been verified. Learner tutoring never requires a model.</p>
          </Card>
          <Card>
            <h2 className="font-bold">Templates</h2>
            <ul className="mt-2 space-y-1 text-sm">{m.data.templates.map((t) => <li key={t.name}><b>{t.name}</b> <Badge>{t.version}</Badge> <span className="text-muted">{t.task.slice(0, 90)}…</span></li>)}</ul>
          </Card>
          <Card className="lg:col-span-2">
            <h2 className="font-bold">Dated price table (paise per unit)</h2>
            {!m.data.prices.length && <p className="mt-2 text-sm text-st-developing">No prices configured — live calls are refused until a dated rate exists.</p>}
            <table className="mt-2 w-full text-sm"><tbody>{m.data.prices.map((p) => <tr key={p.id} className="border-t border-line"><td className="py-1">{p.provider}</td><td>{p.model}</td><td>{p.unit}</td><td>{p.paise_per_unit}</td><td>{p.effective_from}</td><td className="text-muted">{p.source} · {p.fx_basis}</td></tr>)}</tbody></table>
            <form onSubmit={addPrice} className="mt-3 grid gap-2 md:grid-cols-4">
              <Field id="provider" label="Provider"><select id="provider" name="provider" className={inputCls}><option>gemini</option><option>openai</option><option>speech</option><option>storage</option><option>compute</option></select></Field>
              <Field id="model" label="Model id"><input id="model" name="model" required className={inputCls} /></Field>
              <Field id="unit" label="Unit"><select id="unit" name="unit" className={inputCls}>{["input_token", "cached_input_token", "output_token", "image", "speech_minute", "storage_gb_month", "compute_hour"].map((x) => <option key={x}>{x}</option>)}</select></Field>
              <Field id="ppu" label="Paise per unit"><input id="ppu" name="paise_per_unit" required inputMode="decimal" className={inputCls} /></Field>
              <Field id="eff" label="Effective from"><input id="eff" name="effective_from" type="date" required className={inputCls} /></Field>
              <Field id="fx" label="FX basis"><input id="fx" name="fx_basis" required className={inputCls} placeholder="e.g. USD/INR 84.2 on date" /></Field>
              <Field id="tax" label="Tax basis"><input id="tax" name="tax_basis" className={inputCls} /></Field>
              <Field id="src" label="Source"><input id="src" name="source" required className={inputCls} placeholder="Provider price page, date" /></Field>
              {err && <div className="md:col-span-4"><ErrorState error={err} /></div>}
              <div><Button type="submit">Add rate</Button></div>
            </form>
          </Card>
        </div>
      )}
      <Card className="mt-4">
        <h2 className="font-bold">Usage ledger</h2>
        {u.data && !u.data.rows.length && <p className="mt-2 text-sm text-muted">No model calls recorded.</p>}
        <ul className="mt-2 flex gap-2">{u.data?.totals.map((t) => <li key={t.provider}><Badge>{t.provider}: {t.calls} calls · ₹{(Number(t.cost_paise) / 100).toFixed(4)}</Badge></li>)}</ul>
        <table className="mt-2 w-full text-sm"><tbody>{u.data?.rows.map((r) => <tr key={r.id} className="border-t border-line"><td className="py-1">{ist(r.created_at)}</td><td>{r.provider}/{r.model}</td><td>{r.template}</td><td>{r.input_tokens}/{r.output_tokens}</td><td>₹{(Number(r.cost_paise) / 100).toFixed(4)}</td><td>{r.outcome}</td></tr>)}</tbody></table>
      </Card>
    </AdminShell>
  );
}

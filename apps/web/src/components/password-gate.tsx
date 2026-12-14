"use client";
import { useState, type ReactNode } from "react";
import { ApiErr, call } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button, Card, ErrorState, Field, inputCls } from "@/components/ui";

/** People given a temporary password must choose their own before anything else (the server enforces this too). */
export function PasswordGate({ children }: { children: ReactNode }) {
  const { me, refresh } = useSession();
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  if (!me?.must_change_password) return <>{children}</>;
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("new") !== f.get("again")) return setErr(new ApiErr(422, "mismatch", "The two new passwords do not match."));
    setBusy(true); setErr(undefined);
    try {
      await call("POST", "/api/v1/me/password", { current_password: String(f.get("current")), new_password: String(f.get("new")) });
      await refresh();
    } catch (x) { setErr(x as ApiErr); } finally { setBusy(false); }
  }
  return (
    <main id="main" className="grid min-h-screen place-items-center px-4">
      <Card className="w-full max-w-sm p-7">
        <h1 className="text-2xl font-bold tracking-tight">Choose your password</h1>
        <p className="mt-1 text-sm text-muted">You signed in with a temporary password. Choose your own to continue.</p>
        <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
          <Field label="Temporary password" id="current"><input id="current" name="current" type="password" autoComplete="current-password" required className={inputCls} /></Field>
          <Field label="New password" id="new" hint="At least 10 characters."><input id="new" name="new" type="password" autoComplete="new-password" minLength={10} required className={inputCls} /></Field>
          <Field label="New password again" id="again"><input id="again" name="again" type="password" autoComplete="new-password" minLength={10} required className={inputCls} /></Field>
          {err && <ErrorState error={err} />}
          <Button variant="primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save and continue"}</Button>
        </form>
      </Card>
    </main>
  );
}

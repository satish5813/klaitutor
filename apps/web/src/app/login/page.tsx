"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, ApiErr, unwrap } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { Button, Card, ErrorState, Field, inputCls } from "@/components/ui";

function LoginForm() {
  const t = useT();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const { refresh } = useSession();
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setErr(undefined);
    try {
      await unwrap(api.POST("/api/v1/auth/login", { body: { email: String(f.get("email")), password: String(f.get("password")) } }));
      await refresh();
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (x) {
      setErr(x as ApiErr);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main id="main" className="grid min-h-screen place-items-center px-4">
      <Card className="w-full max-w-sm p-7">
        <h1 className="text-2xl font-bold tracking-tight">{t("Sign in")}</h1>
        <p className="mt-1 text-sm text-muted">Use the account your institution gave you.</p>
        <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
          <Field label="Email" id="email"><input id="email" name="email" type="email" autoComplete="username" required className={inputCls} /></Field>
          <Field label="Password" id="password"><input id="password" name="password" type="password" autoComplete="current-password" required className={inputCls} /></Field>
          {err && <ErrorState error={err} />}
          <Button variant="primary" type="submit" disabled={busy}>{busy ? "Signing in…" : t("Sign in")}</Button>
        </form>
        <p className="mt-4 text-xs text-muted">Institution single sign-on is not configured in this installation.</p>
      </Card>
    </main>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}

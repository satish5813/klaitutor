"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, ApiErr, call, unwrap } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { homeFor, useSession } from "@/lib/session";
import Image from "next/image";
import { BookOpen, GraduationCap, MessageCircleQuestion, PencilLine, ShieldCheck, Sparkles, Users } from "lucide-react";
import { BRAND, BrandMark, FACETS, PRODUCT } from "@/components/brand";
import { ErrorState, Field, inputCls } from "@/components/ui";

function LoginForm() {
  const t = useT();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const { me, loading, refresh } = useSession();
  const going = useRef(false);
  useEffect(() => {  // already signed in: straight to where this person belongs
    if (!loading && me && !going.current) router.replace(homeFor(me));
  }, [loading, me, router]);
  const [err, setErr] = useState<ApiErr>();
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<{ key: string; label: string }[]>([]);
  useEffect(() => {  // demo buttons exist only while the server has DEMO_QUICK_LOGIN on; otherwise nothing is shown
    call<{ accounts: { key: string; label: string }[] }>("GET", "/api/v1/auth/demo").then((d) => setDemo(d.accounts)).catch(() => setDemo([]));
  }, []);
  async function demoLogin(role: string) {
    setBusy(true);
    setErr(undefined);
    try {
      await call("POST", "/api/v1/auth/demo-login", { role });
      going.current = true;
      const who = await refresh();
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : homeFor(who));
    } catch (x) {
      setErr(x as ApiErr);
    } finally {
      setBusy(false);
    }
  }
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setErr(undefined);
    try {
      await unwrap(api.POST("/api/v1/auth/login", { body: { email: String(f.get("email")), password: String(f.get("password")) } }));
      going.current = true;
      const who = await refresh();
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : homeFor(who));
    } catch (x) {
      setErr(x as ApiErr);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main id="main" className="grid min-h-dvh place-items-center bg-canvas px-4 py-8 [background-image:radial-gradient(#13213c14_1px,transparent_1px)] [background-size:22px_22px]">
      <div className="grid w-full max-w-[920px] overflow-hidden rounded-[28px] border border-line bg-surface shadow-[0_30px_80px_-30px_rgb(19_33_60/.35)] md:grid-cols-[minmax(0,0.95fr)_minmax(0,1fr)]">
        <section className="relative hidden flex-col justify-between gap-10 p-9 text-white md:flex" style={FACETS}>
          {BRAND ? <span className="grid size-20 place-items-center rounded-full bg-white shadow-lg"><Image src="/brand/seal.png" alt="" width={68} height={68} priority /></span>
            : <span aria-hidden="true" className="grid size-14 place-items-center rounded-2xl bg-white/10 text-2xl font-bold text-marker">S</span>}
          <div>
            <p className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-sm font-semibold"><Sparkles aria-hidden="true" size={15} className="text-marker" />{PRODUCT}</p>
            <p className="mt-4 text-[2rem] font-bold leading-tight tracking-tight">Your course,<br />one topic at a time.</p>
            <ul className="mt-6 space-y-3 text-[15px] text-white/85">
              {([[BookOpen, "Notes you read like a book"], [PencilLine, "Practice from Easy to Hard"], [MessageCircleQuestion, "Your teacher, when the notes don't cover it"]] as const).map(([I, text]) => (
                <li key={text} className="flex items-center gap-3"><span className="grid size-8 shrink-0 place-items-center rounded-lg bg-white/10"><I aria-hidden="true" size={16} /></span>{text}</li>))}
            </ul>
          </div>
          <p className="text-sm text-white/60">{BRAND ? `${BRAND} · ${PRODUCT}` : PRODUCT}</p>
        </section>
        <div className="flex flex-col justify-center px-6 py-9 sm:px-10">
          {BRAND ? <Image src="/brand/logo.png" alt={BRAND} width={300} height={122} priority className="h-auto w-48" />
            : <p className="flex items-center gap-2 text-lg font-bold"><BrandMark product={PRODUCT} /></p>}
          <h1 className="mt-7 text-3xl font-bold tracking-tight">{PRODUCT}</h1>
          <p className="mt-1 text-muted">Artificial intelligence tutoring for your courses</p>
          <form onSubmit={submit} className="mt-7 flex flex-col gap-4">
            <Field label="Email" id="email"><input id="email" name="email" type="email" autoComplete="username" required className={inputCls} /></Field>
            <Field label="Password" id="password"><input id="password" name="password" type="password" autoComplete="current-password" required className={inputCls} /></Field>
            {err && <ErrorState error={err} />}
            <button type="submit" disabled={busy} className="mt-1 min-h-12 rounded-full bg-ink px-6 text-base font-semibold text-white shadow-[0_10px_24px_-8px_rgb(19_33_60/.5)] hover:bg-brand disabled:opacity-60">{busy ? "Signing in…" : t("Sign in")}</button>
          </form>
          {demo.length > 0 && (
            <div className="mt-5 rounded-2xl border border-dashed border-line p-3">
              <p className="text-sm font-semibold">Demo: sign in with one click</p>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {demo.map((d) => { const I = d.key === "admin" ? ShieldCheck : d.key === "coordinator" ? Users : GraduationCap; return (
                  <button key={d.key} type="button" disabled={busy} onClick={() => void demoLogin(d.key)}
                    className="flex min-h-16 flex-col items-center justify-center gap-1 rounded-xl border border-line bg-white px-2 text-center text-sm font-semibold hover:border-teal disabled:opacity-60">
                    <I aria-hidden="true" size={18} className="text-teal" />{d.label}</button>); })}
              </div>
            </div>)}
          <p className="mt-5 text-sm text-muted">Use the account your institution gave you. Single sign-on is not set up in this installation.</p>
        </div>
      </div>
    </main>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}

"use client";
import Link from "next/link";
import { forwardRef, useEffect, useRef, type ButtonHTMLAttributes, type ReactNode, type ComponentType } from "react";
import type { ApiErr } from "@/lib/api";
import { useT } from "@/lib/i18n";

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" };
const variants = {
  primary: "bg-teal text-white hover:bg-teal-strong border-transparent",
  secondary: "bg-surface text-ink border-line hover:border-teal hover:text-teal",
  ghost: "bg-transparent text-teal border-transparent hover:bg-teal-soft",
  danger: "bg-surface text-st-support border-st-support/40 hover:bg-red-50",
};

export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button({ variant = "secondary", size = "md", className = "", ...p }, ref) {
  return (
    <button
      ref={ref}
      {...p}
      className={`inline-flex items-center justify-center gap-2 rounded-xl border font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed min-h-11 ${size === "sm" ? "px-3 py-1.5 text-sm min-h-9" : "px-4 py-2.5"} ${variants[variant]} ${className}`}
    />
  );
});

export function Card({ children, className = "", as: As = "section", ...rest }: { children: ReactNode; className?: string; as?: "section" | "article" | "div"; "aria-label"?: string }) {
  return <As {...rest} className={`rounded-[var(--radius-card)] border border-line bg-surface p-5 ${className}`}>{children}</As>;
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="text-sm font-semibold text-teal">{children}</p>;
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "teal" | "lavender" | "warn" | "demo" }) {
  const t = {
    neutral: "bg-canvas text-muted border-line",
    teal: "bg-teal-soft text-teal-strong border-teal/20",
    lavender: "bg-lavender text-lavender-strong border-lavender-strong/20",
    warn: "bg-amber-50 text-st-developing border-amber-200",
    demo: "bg-amber-50 text-amber-900 border-amber-300",
  }[tone];
  return <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${t}`}>{children}</span>;
}

export function DemoLabel() {
  return <Badge tone="demo">Demo data · not an approved syllabus</Badge>;
}

export const STATUS = {
  unknown: { label: "Not yet checked", icon: "?", cls: "text-st-unknown bg-gray-100 border-gray-300" },
  learning: { label: "Learning", icon: "◔", cls: "text-st-learning bg-blue-50 border-blue-200" },
  developing: { label: "Developing", icon: "◑", cls: "text-st-developing bg-amber-50 border-amber-200" },
  support: { label: "Needs support", icon: "!", cls: "text-st-support bg-red-50 border-red-200" },
  verified: { label: "Verified", icon: "✓", cls: "text-st-verified bg-green-50 border-green-200" },
  revision: { label: "Revision due", icon: "↻", cls: "text-st-revision bg-purple-50 border-purple-200" },
} as const;
export type Status = keyof typeof STATUS;

export function StatusPill({ status, compact }: { status: Status; compact?: boolean }) {
  const s = STATUS[status] ?? STATUS.unknown;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold ${s.cls}`}>
      <span aria-hidden="true">{s.icon}</span>
      <span className={compact ? "sr-only" : ""}>{s.label}</span>
    </span>
  );
}

export function StatusLegend() {
  return (
    <ul aria-label="Status legend" className="flex flex-wrap gap-2">
      {(Object.keys(STATUS) as Status[]).map((k) => <li key={k}><StatusPill status={k} /></li>)}
    </ul>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  const t = useT();
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 p-6 text-muted">
      <span className="size-4 animate-spin rounded-full border-2 border-teal border-t-transparent" aria-hidden="true" />
      {t(label)}…
    </div>
  );
}

/** Plain words for the errors people actually meet; the server's own message stays available under "Details". */
function friendly(e?: ApiErr): { title: string; body: string; home?: boolean } {
  if (!e) return { title: "Something went wrong", body: "Please try again." };
  if (e.code === "network") return { title: "No connection", body: "We cannot reach the server. Check your internet and try again." };
  if (e.status === 401) return { title: "Please sign in again", body: "Your session has ended." };
  if (e.status === 403) return { title: "Not available to you", body: "Your account does not have access to this page.", home: true };
  if (e.status === 404) {
    const what = e.message.replace(/ not found$/, "");
    const thing = { offering: "course", concept: "topic", resource: "page" }[what] ?? what;
    return { title: `This ${thing} isn't in your list`, body: `It may belong to another class, or the link is old. Go back to Home to see your courses.`, home: true };
  }
  if (e.code === "no_release") return { title: "Not published yet", body: "Your teachers have not published this course yet. It will appear when they do.", home: true };
  if (e.status >= 500) return { title: "Something went wrong on our side", body: "Please try again in a moment." };
  return { title: e.message, body: "" };
}

export function ErrorState({ error, onRetry }: { error?: ApiErr; onRetry?: () => void }) {
  const t = useT();
  const f = friendly(error);
  return (
    <div role="alert" className="rounded-2xl border border-line bg-surface p-5">
      <p className="font-bold text-ink">{f.title}</p>
      {f.body && <p className="mt-1 text-muted">{f.body}</p>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {f.home && <Link href="/" className="inline-flex min-h-10 items-center rounded-full bg-ink px-4 text-sm font-semibold text-white">Go to Home</Link>}
        {onRetry && error?.status !== 404 && error?.status !== 403 && <Button size="sm" className="rounded-full" onClick={onRetry}>{t("Try again")}</Button>}
      </div>
      {error?.requestId && (
        <details className="mt-3 text-xs text-muted"><summary className="cursor-pointer">Details</summary>
          <p className="mt-1">{error.message} · Reference {error.requestId}</p></details>)}
    </div>
  );
}

export function Empty({ title, children, icon: I }: { title: string; children?: ReactNode; icon?: ComponentType<{ size?: number; "aria-hidden"?: boolean | "true" }> }) {
  return (
    <div className="rounded-3xl border border-dashed border-line bg-surface/60 p-8 text-center text-muted">
      {I && <span className="mx-auto mb-3 grid size-12 place-items-center rounded-full bg-teal-soft text-teal"><I aria-hidden="true" size={22} /></span>}
      <p className="font-semibold text-ink">{title}</p>
      {children && <div className="mt-1 text-sm">{children}</div>}
    </div>
  );
}

export function Field({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id: string }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-semibold">{label}</label>
      {children}
      {hint && <p id={`${id}-hint`} className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

/** inputCls without its full width, for inline controls that set their own (w-full would win over a later w-auto). */
export const inlineInputCls = "rounded-xl border border-line bg-white px-3 py-2.5 text-ink placeholder:text-muted/70 focus:border-teal";
export const inputCls = "w-full rounded-xl border border-line bg-white px-3 py-2.5 text-ink placeholder:text-muted/70 focus:border-teal";

/** Native dialog: Escape closes, focus returns to the opener. */
/** Content that slides open and shut. Closed content is inert (not focusable, not read out). */
export function Collapse({ open, children }: { open: boolean; children: ReactNode }) {
  return (
    <div className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}>
      <div className="min-h-0 overflow-hidden" inert={!open}>{children}</div>
    </div>
  );
}

export function Dialog({ open, onClose, title, children, wide, side, sub }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean;
  side?: boolean; sub?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      opener.current = document.activeElement;
      d.showModal();
    } else if (!open && d.open) {
      d.close();
    }
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-labelledby="dlg-title"
      onClose={() => { onClose(); (opener.current as HTMLElement | null)?.focus?.(); }}
      className={`${side ? "drawer m-0 ml-auto h-dvh max-h-none w-[min(760px,100vw)] overflow-y-auto rounded-l-3xl border-l" : "m-auto rounded-2xl border"} border-line bg-surface p-6 text-ink shadow-xl backdrop:bg-ink/40 ${side ? "" : wide ? "max-h-[92vh] w-[min(1100px,96vw)] overflow-y-auto" : "w-[min(520px,94vw)]"}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div><h2 id="dlg-title" className="text-lg font-bold">{title}</h2>{sub}</div>
        {(wide || side) && <button type="button" onClick={() => ref.current?.close()} aria-label="Close" className="rounded-full px-3 py-1 text-xl leading-none text-muted hover:bg-canvas">×</button>}
      </div>
      <div className="mt-3">{children}</div>
    </dialog>
  );
}

export function PageHeader({ eyebrow, title, lead, children }: { eyebrow?: string; title: string; lead?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && eyebrow !== title && <Eyebrow>{eyebrow}</Eyebrow>}
        <h1 className="mt-1 text-2xl font-bold tracking-tight md:text-3xl">{title}</h1>
        {lead && <p className="mt-1.5 max-w-2xl text-muted">{lead}</p>}
      </div>
      {children}
    </header>
  );
}

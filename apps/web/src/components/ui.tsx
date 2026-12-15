"use client";
import { forwardRef, useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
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
  return <p className="text-xs font-semibold uppercase tracking-[0.12em] text-teal">{children}</p>;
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

export function ErrorState({ error, onRetry }: { error?: ApiErr; onRetry?: () => void }) {
  const t = useT();
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-st-support">
      <p className="font-semibold">{error?.message ?? "Something went wrong"}</p>
      {error?.requestId && <p className="mt-1 text-xs opacity-80">Reference: {error.requestId}</p>}
      {onRetry && <Button size="sm" className="mt-3" onClick={onRetry}>{t("Try again")}</Button>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-line p-6 text-center text-muted">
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

export const inputCls = "w-full rounded-xl border border-line bg-white px-3 py-2.5 text-ink placeholder:text-muted/70 focus:border-teal";

/** Native dialog: Escape closes, focus returns to the opener. */
export function Dialog({ open, onClose, title, children, wide, sub }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean;
  sub?: ReactNode }) {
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
      className={`m-auto rounded-2xl border border-line bg-surface p-6 text-ink shadow-xl backdrop:bg-ink/40 ${wide ? "max-h-[92vh] w-[min(1100px,96vw)] overflow-y-auto" : "w-[min(520px,94vw)]"}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div><h2 id="dlg-title" className="text-lg font-bold">{title}</h2>{sub}</div>
        {wide && <button type="button" onClick={() => ref.current?.close()} aria-label="Close" className="rounded-full px-3 py-1 text-xl leading-none text-muted hover:bg-canvas">×</button>}
      </div>
      <div className="mt-3">{children}</div>
    </dialog>
  );
}

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
        <h1 className="mt-1 text-2xl font-bold tracking-tight md:text-3xl">{title}</h1>
      </div>
      {children}
    </header>
  );
}

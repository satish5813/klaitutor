/** A progress ring. The arc grows in once on load (not when the reader prefers reduced motion). */
export function Ring({ value, size = 120, stroke = 12, track = "rgb(255 255 255 / .14)", color = "var(--color-marker)", label, children }: {
  value: number; size?: number; stroke?: number; track?: string; color?: string; label: string; children?: React.ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, value));
  return (
    <span role="img" aria-label={label} className="relative inline-grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track} strokeWidth={stroke} />
        {v > 0 && <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={`${c * v} ${c}`} className="motion-safe:animate-[ring-in_900ms_cubic-bezier(.2,.8,.2,1)_both]"
          style={{ ["--ring-c" as string]: `${c}` }} />}
      </svg>
      <span className="absolute inset-0 grid place-items-center text-center">{children}</span>
    </span>
  );
}

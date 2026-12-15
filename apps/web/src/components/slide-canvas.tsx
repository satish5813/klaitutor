"use client";
import { useEffect, useRef } from "react";
import { type El, PAGE, fontFor } from "@/lib/slides";
import { M } from "@/components/math";

const pct = (v: number, of: number) => `${(v / of) * 100}%`;
const size = (pt?: number) => `${((pt ?? 20) / 72 / PAGE.w) * 100}cqw`;

/** Renders placed slide JSON. Reports elements whose live text overflows its box (measured by the browser). */
export function SlideCanvas({ elements, lang, demo, onOverflow, className = "" }: { elements: El[]; lang: string; demo?: boolean; onOverflow?: (roles: string[]) => void; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!onOverflow || !ref.current) return;
    const check = () => onOverflow([...ref.current!.querySelectorAll<HTMLElement>("[data-role]")].filter((n) => n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1).map((n) => n.dataset.role!));
    const fonts = document.fonts?.ready ?? Promise.resolve();
    fonts.then(check);
  }, [elements, onOverflow]);
  return (
    <div ref={ref} lang={lang} className={`slide-canvas relative aspect-[16/9] w-full overflow-hidden rounded-xl border border-line bg-[#fbf8f1] text-ink ${className}`}>
      {elements.map((el) => {
        const style = { left: pct(el.x, PAGE.w), top: pct(el.y, PAGE.h), width: pct(el.w, PAGE.w), height: pct(el.h, PAGE.h), fontSize: size(el.font), fontFamily: el.mono ? "ui-monospace, Consolas, monospace" : fontFor(el, lang) === "Noto Sans Telugu" ? "'Noto Sans Telugu', 'Nirmala UI', sans-serif" : undefined };
        const common = { "data-role": el.role, style, className: `absolute overflow-hidden leading-[1.25] ${el.bold ? "font-bold" : ""} ${el.cls === "meta" ? "text-muted" : ""}` };
        // eslint-disable-next-line @next/next/no-img-element -- slide media is pre-approved and placed in absolute inches; next/image sizing does not apply
        if (el.kind === "image") return el.src ? <img key={el.role} {...common} src={el.src} alt={el.alt ?? ""} /> : <div key={el.role} {...common} className={`${common.className} grid place-items-center border-2 border-dashed border-st-revision text-st-revision`}>missing image</div>;
        if (el.kind === "list") {
          const L = el.numbered ? "ol" : "ul";
          return <L key={el.role} {...common} className={`${common.className} ${el.numbered ? "list-decimal" : "list-disc"} space-y-[0.35em] pl-[1.1em]`}>{el.items?.map((t, i) => <li key={i}><M t={t} /></li>)}</L>;
        }
        if (el.kind === "table") return (
          <div key={el.role} {...common}><table className="w-full border-collapse"><tbody>{el.rows?.map((r, i) => <tr key={i} className={i === 0 ? "bg-teal/10 font-bold" : ""}>{r.map((c, j) => <td key={j} className="border border-line px-[0.3em] py-[0.1em]"><M t={c} /></td>)}</tr>)}</tbody></table></div>
        );
        return <div key={el.role} {...common}>{el.mono ? <pre className="h-full whitespace-pre-wrap rounded-[0.4em] bg-ink p-[0.4em] text-white">{el.text}</pre> : <M t={el.text} />}</div>;
      })}
      {demo && <span className="absolute right-[1%] top-[1%] rounded bg-amber-100 px-1 text-[1.1cqw] font-bold text-amber-800">DEMO</span>}
    </div>
  );
}

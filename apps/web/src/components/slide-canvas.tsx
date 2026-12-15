"use client";
import { useEffect, useRef } from "react";
import { type El, PAGE, fontFor } from "@/lib/slides";
import { BookOpen, Calculator, Code2, Columns2, ListChecks, PencilLine, Table2, Target } from "lucide-react";
import { M } from "@/components/math";

/** What kind of slide this is, shown as a small icon label in the footer. */
const FAMILY: Record<string, [typeof Target, string]> = {
  objectives: [Target, "Key points"], comparison: [Columns2, "Compare"], worked_calculation: [Calculator, "Worked example"], annotated_code: [Code2, "Code"],
  table: [Table2, "Table"], practice: [PencilLine, "Quick check"], recap: [ListChecks, "Recap"], references: [BookOpen, "Sources"],
};

const pct = (v: number, of: number) => `${(v / of) * 100}%`;
const size = (pt?: number) => `${((pt ?? 20) / 72 / PAGE.w) * 100}cqw`;

/** Renders placed slide JSON. Reports elements whose live text overflows its box (measured by the browser). */
export function SlideCanvas({ elements, lang, demo, onOverflow, className = "", family, page }: { elements: El[]; lang: string; demo?: boolean; onOverflow?: (roles: string[]) => void; className?: string; family?: string; page?: string }) {
  const fam = family ? FAMILY[family] : undefined;
  const FamIcon = fam?.[0];
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!onOverflow || !ref.current) return;
    const check = () => onOverflow([...ref.current!.querySelectorAll<HTMLElement>("[data-role]")].filter((n) => n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1).map((n) => n.dataset.role!));
    const fonts = document.fonts?.ready ?? Promise.resolve();
    fonts.then(check);
  }, [elements, onOverflow]);
  return (
    <div ref={ref} lang={lang} className={`slide-canvas relative aspect-[16/9] w-full overflow-hidden rounded-xl border border-line bg-white text-ink ${className}`}>
      {FamIcon && <FamIcon aria-hidden="true" strokeWidth={1.25} className="pointer-events-none absolute bottom-[9%] right-[4%] size-[17cqw] text-teal-soft" />}
      {elements.map((el) => {
        const style = { left: pct(el.x, PAGE.w), top: pct(el.y, PAGE.h), width: pct(el.w, PAGE.w), height: pct(el.h, PAGE.h), fontSize: size(el.font), fontFamily: el.mono ? "ui-monospace, Consolas, monospace" : fontFor(el, lang) === "Noto Sans Telugu" ? "'Noto Sans Telugu', 'Nirmala UI', sans-serif" : undefined };
        const common = { "data-role": el.role, style, className: `absolute overflow-hidden leading-[1.25] ${el.bold ? "font-bold" : ""} ${el.cls === "meta" ? "text-muted" : ""}` };
        // eslint-disable-next-line @next/next/no-img-element -- slide media is pre-approved and placed in absolute inches; next/image sizing does not apply
        if (el.kind === "image") return el.src ? <img key={el.role} {...common} src={el.src} alt={el.alt ?? ""} /> : <div key={el.role} {...common} className={`${common.className} grid place-items-center border-2 border-dashed border-st-revision text-st-revision`}>missing image</div>;
        if (el.kind === "list") {
          const L = el.numbered ? "ol" : "ul";
          return <L key={el.role} {...common} className={`${common.className} ${el.numbered ? "list-decimal" : "list-disc"} space-y-[0.4em] pl-[1.1em] marker:text-teal`}>{el.items?.map((t, i) => <li key={i}><M t={t} /></li>)}</L>;
        }
        if (el.kind === "table") return (
          <div key={el.role} {...common}><table className="w-full border-collapse"><tbody>{el.rows?.map((r, i) => <tr key={i} className={i === 0 ? "bg-teal/10 font-bold" : ""}>{r.map((c, j) => <td key={j} className="border border-line px-[0.3em] py-[0.1em]"><M t={c} /></td>)}</tr>)}</tbody></table></div>
        );
        if (el.role === "title") return <div key={el.role} {...common}><span className="bg-[linear-gradient(transparent_64%,var(--color-marker)_64%)] [box-decoration-break:clone]"><M t={el.text ?? ""} /></span></div>;
        return <div key={el.role} {...common}>{el.mono ? <pre className="h-full whitespace-pre-wrap rounded-[0.4em] bg-ink p-[0.4em] text-white">{el.text}</pre> : <M t={el.text} />}</div>;
      })}
      {demo && <span className="absolute right-[1%] top-[1%] rounded bg-amber-100 px-1 text-[1.1cqw] font-bold text-amber-800">DEMO</span>}
      {(fam || page) && (
        <span className="absolute bottom-[2.2%] right-[4.5%] flex items-center gap-[0.6cqw] font-sans text-[1.15cqw] font-semibold text-muted">
          {fam && FamIcon && <><span className="grid size-[2.2cqw] place-items-center rounded-full bg-teal-soft text-teal"><FamIcon aria-hidden="true" className="size-[1.3cqw]" /></span>{fam[1]}</>}
          {fam && page && <span aria-hidden="true">·</span>}{page && <span className="tabular">{page}</span>}
        </span>
      )}
    </div>
  );
}

import Image from "next/image";

/** The institution's name when its logo files are installed in public/brand (kept out of git), else nothing. */
export const BRAND = process.env.NEXT_PUBLIC_BRAND || null;
/** The product's own name for this installation (NEXT_PUBLIC_PRODUCT), plain "Study space" when not set. */
export const PRODUCT = process.env.NEXT_PUBLIC_PRODUCT || "Study space";

/** Header mark: the institution's seal and letters beside the product's own name, or a plain mark when no brand is installed. */
export function BrandMark({ product, size = "md" }: { product: string; size?: "md" | "sm" }) {
  const h = size === "md" ? 36 : 30;
  if (!BRAND) return <><span aria-hidden="true" className="grid size-7 place-items-center rounded-lg bg-ink text-[13px] font-bold text-marker">S</span>{product}</>;
  return (
    <>
      <Image src="/brand/seal.png" alt="" width={h} height={h} priority className="shrink-0" />
      <Image src="/brand/kl.png" alt={BRAND} width={Math.round(h * 1.15)} height={Math.round(h * 0.6)} priority className="shrink-0" />
      <span aria-hidden="true" className="h-6 w-px bg-line" />
      <span className="whitespace-nowrap">{product}</span>
    </>
  );
}

/** Deep navy with soft light, the theme behind brand panels and the thin band on top of each page. Red stays in the logo only. */
export const FACETS = {
  backgroundColor: "#13213c",
  backgroundImage: "radial-gradient(120% 80% at 0% 0%, #2a4a7f 0%, transparent 55%), radial-gradient(90% 70% at 100% 100%, #0f766e55 0%, transparent 60%)",
} as const;

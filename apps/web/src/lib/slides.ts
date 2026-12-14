import PptxGenJS from "pptxgenjs";

/** Placed slide element, produced by the API layout engine (inches on a 13.333 x 7.5 page, points for fonts). */
export type El = {
  role: string; kind: "text" | "list" | "table" | "image"; x: number; y: number; w: number; h: number; font?: number;
  bold?: boolean; mono?: boolean; numbered?: boolean; text?: string; items?: string[]; rows?: string[][]; src?: string; alt?: string; cls?: string;
};
export type DeckSlide = { n: number; title: string; elements: El[]; notes: string; alt: string; status: string };
export type Deck = { deck: string; course: string; language: string; is_demo: boolean; page: { w: number; h: number }; slides: DeckSlide[] };

export const PAGE = { w: 13.333, h: 7.5 };
const TELUGU = /[ఀ-౿]/;
export const fontFor = (el: El, lang: string) =>
  el.mono ? "Consolas" : lang === "te" || TELUGU.test(el.text ?? el.items?.join(" ") ?? "") ? "Noto Sans Telugu" : "Calibri";

/** Build an editable PPTX from the same placed JSON the web preview uses. Every text stays a real text box. */
export function buildPptx(deck: Deck): PptxGenJS {
  const pptx = new PptxGenJS();
  pptx.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
  pptx.title = deck.deck;
  for (const s of deck.slides) {
    const slide = pptx.addSlide();
    slide.background = { color: "FBF8F1" };
    for (const el of s.elements) {
      const base = { x: el.x, y: el.y, w: el.w, h: el.h, fontSize: el.font, fontFace: fontFor(el, deck.language), color: el.cls === "meta" ? "5B6475" : "14213D", valign: "top" as const, margin: 4 };
      if (el.kind === "text") slide.addText(el.text ?? "", { ...base, bold: el.bold });
      else if (el.kind === "list") slide.addText((el.items ?? []).map((t) => ({ text: t, options: { bullet: el.numbered ? { type: "number" as const } : true, breakLine: true, paraSpaceAfter: 6 } })), base);
      else if (el.kind === "table") slide.addTable((el.rows ?? []).map((r, i) => r.map((c) => ({ text: String(c), options: { bold: i === 0, fill: { color: i === 0 ? "E6F2F1" : "FFFFFF" } } }))), { x: el.x, y: el.y, w: el.w, fontSize: el.font, fontFace: base.fontFace, border: { type: "solid", color: "D8D2C4", pt: 1 } });
      else if (el.kind === "image" && el.src) slide.addImage({ path: el.src, x: el.x, y: el.y, w: el.w, h: el.h, altText: el.alt });
    }
    if (deck.is_demo) slide.addText("DEMO", { x: 11.9, y: 0.1, w: 1.2, h: 0.3, fontSize: 10, color: "8A5A00", bold: true, align: "right" });
    slide.addNotes(s.notes);
  }
  return pptx;
}

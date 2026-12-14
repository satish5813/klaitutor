import JSZip from "jszip";
import { describe, expect, it } from "vitest";
import { buildPptx, type Deck } from "./slides";

const deck: Deck = {
  deck: "W3.1:te", course: "DEMO", language: "te", is_demo: true, page: { w: 13.333, h: 7.5 },
  slides: [
    { n: 1, title: "INNER మరియు LEFT తేడా", alt: "", status: "approved", notes: "LEFT JOIN keeps B.", elements: [
      { role: "title", kind: "text", x: 0.6, y: 0.35, w: 12.1, h: 1, font: 32, bold: true, text: "INNER మరియు LEFT తేడా" },
      { role: "left", kind: "list", x: 0.6, y: 2.35, w: 5.9, h: 4.4, font: 22, items: ["సరిపోలిన వరుసలు మాత్రమే", "B కనిపించదు"] },
      { role: "table1", kind: "table", x: 6.85, y: 2.35, w: 5.9, h: 2, font: 20, rows: [["id", "name"], ["1", "A"]] },
    ] },
  ],
};

describe("buildPptx", () => {
  it("writes editable text boxes, a real table, notes and Telugu font", async () => {
    const buf = (await buildPptx(deck).write({ outputType: "nodebuffer" })) as Buffer;
    const zip = await JSZip.loadAsync(buf);
    const xml = await zip.file("ppt/slides/slide1.xml")!.async("string");
    expect(xml).toContain("<a:t>INNER మరియు LEFT తేడా</a:t>"); // live text, not an image
    expect(xml).toContain("<a:t>సరిపోలిన వరుసలు మాత్రమే</a:t>");
    expect(xml).toContain("<a:tbl>");
    expect(xml).toContain('typeface="Noto Sans Telugu"');
    expect(xml).not.toContain("<p:pic>");
    const notes = Object.keys(zip.files).find((f) => f.startsWith("ppt/notesSlides/notesSlide1"));
    expect(await zip.file(notes!)!.async("string")).toContain("LEFT JOIN keeps B.");
    expect(Object.keys(zip.files).some((f) => /\.(mp4|mov|webm)$/.test(f))).toBe(false);
  });
});

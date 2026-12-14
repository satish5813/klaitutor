import ELK from "elkjs/lib/elk.bundled.js";

const elk = new ELK();
let ctx: CanvasRenderingContext2D | null = null;

/** Measure a label so nodes are sized to their text instead of truncating it. */
export function measure(text: string, font = "600 14px system-ui"): number {
  if (typeof document === "undefined") return text.length * 8;
  ctx ??= document.createElement("canvas").getContext("2d");
  if (!ctx) return text.length * 8;
  ctx.font = font;
  return Math.ceil(ctx.measureText(text).width);
}

export type Box = { id: string; width: number; height: number; layer?: number };
export type Link = { id: string; source: string; target: string };

/** ELK layered layout with orthogonal routing. Returns top-left positions keyed by id. */
export async function layered(boxes: Box[], links: Link[], direction: "RIGHT" | "DOWN" = "RIGHT") {
  const ids = new Set(boxes.map((b) => b.id));
  const g = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": direction,
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.spacing.nodeNode": "28",
      "elk.layered.spacing.nodeNodeBetweenLayers": "72",
      "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
      "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
    },
    children: boxes.map((b) => ({ id: b.id, width: b.width, height: b.height,
      ...(b.layer !== undefined ? { layoutOptions: { "elk.layered.layering.layerChoiceConstraint": String(b.layer) } } : {}) })),
    edges: links.filter((l) => ids.has(l.source) && ids.has(l.target)).map((l) => ({ id: l.id, sources: [l.source], targets: [l.target] })),
  });
  const pos: Record<string, { x: number; y: number }> = {};
  for (const c of g.children ?? []) pos[c.id] = { x: c.x ?? 0, y: c.y ?? 0 };
  return pos;
}

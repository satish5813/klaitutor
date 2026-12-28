import type { Status } from "@/components/ui";

export type Action = { kind: string; node: string; reason: string; method?: string };
export type MapNode = {
  id: string; kind: string; name: string; name_te: string | null; parent: string | null; week?: number; module?: number; co?: string; target_btl?: number;
  status?: Status; level?: number | null; evidence?: number; unmet?: string[]; unassessed?: string[];
  assets?: { lessons: number; slides: number; alternatives: number; practice_items: number; diagnostic_items: number; telugu: number }; demo_media?: { videos?: number; pictures?: number }; material?: "ready" | "partial" | "in_preparation"; action?: Action;
};
export type MapEdge = { source_id: string; target_id: string; type: string };
export type MapData = {
  offering: { id: string; title: string }; course: { id: string; code: string; title: string }; programme: { kind: string; name: string }[];
  version: { id: string; number: number; label: string; is_demo: boolean }; root: string; nodes: MapNode[]; edges: MapEdge[];
  current_node: string | null; viewport: { x: number; y: number; zoom: number } | null; summary: Record<Status, number>;
};

export const LEARNABLE = new Set(["concept", "foundation"]);

/** Graph helpers over the batched map payload. */
export function index(d: MapData) {
  const byId = new Map(d.nodes.map((n) => [n.id, n]));
  const req = d.edges.filter((e) => e.type === "requires");
  const pre = (id: string) => req.filter((e) => e.target_id === id).map((e) => e.source_id);
  const dep = (id: string) => req.filter((e) => e.source_id === id).map((e) => e.target_id);
  const walk = (id: string, next: (x: string) => string[], depth = 99) => {
    const out: string[] = [];
    let frontier = [id];
    const seen = new Set([id]);
    for (let k = 0; k < depth && frontier.length; k++) {
      frontier = frontier.flatMap(next).filter((x) => !seen.has(x) && (seen.add(x), true));
      out.push(...frontier);
    }
    return out;
  };
  /** cluster for foundations, module for concepts (skipping the week level) */
  const branch = (id: string): string | null => {
    let n = byId.get(id);
    while (n && n.parent) {
      const p = byId.get(n.parent);
      if (!p) return null;
      if (p.kind === "cluster" || p.kind === "module") return p.id;
      n = p;
    }
    return n && (n.kind === "cluster" || n.kind === "module") ? n.id : null;
  };
  return { byId, pre, dep, ancestors: (id: string) => walk(id, pre), descendants: (id: string, depth = 2) => walk(id, dep, depth), branch };
}

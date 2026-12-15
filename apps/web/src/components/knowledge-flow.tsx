"use client";
import "@xyflow/react/dist/style.css";
import {
  Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow, ReactFlowProvider, useReactFlow,
  type Connection, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import { layered, measure } from "@/lib/layout";
import { STATUS, type Status } from "./ui";

export type FlowNode = { id: string; label: string; kind: string; status?: Status; dim?: boolean; highlight?: boolean; sub?: string; badge?: string; layer?: number };
export type FlowEdge = { source: string; target: string; type: string; dim?: boolean; highlight?: boolean };

const EDGE_STYLE: Record<string, { stroke: string; dash?: string; width: number; arrow: boolean; label: string }> = {
  requires: { stroke: "#14213d", width: 2, arrow: true, label: "Hard prerequisite" },
  recommended: { stroke: "#0f766e", dash: "8 5", width: 1.8, arrow: true, label: "Recommended first" },
  related: { stroke: "#6d5bd0", dash: "2 4", width: 1.6, arrow: false, label: "Related" },
  applies: { stroke: "#a15c07", dash: "10 4 2 4", width: 1.6, arrow: true, label: "Applied in" },
  assesses: { stroke: "#b91c1c", dash: "4 3", width: 1.4, arrow: true, label: "Assesses" },
  contains: { stroke: "#b8b2a3", width: 1.2, arrow: false, label: "Part of" },
};

const KIND_STYLE: Record<string, string> = {
  course: "bg-ink text-white border-ink",
  cluster: "bg-lavender border-lavender-strong/40",
  module: "bg-teal-soft border-teal/40",
  week: "bg-canvas border-line",
  foundation: "bg-white border-lavender-strong/50",
  concept: "bg-white border-line",
  competency: "bg-white border-line",
};

function KNodeView({ data, selected }: NodeProps<Node<FlowNode & Record<string, unknown>>>) {
  const s = data.status ? STATUS[data.status] : null;
  return (
    <div className={`rounded-xl border-2 px-3 py-2 shadow-sm transition-opacity ${KIND_STYLE[data.kind] ?? "bg-white border-line"} ${data.dim ? "opacity-30" : ""} ${data.highlight ? "ring-4 ring-lavender-strong/50" : ""} ${selected ? "outline outline-3 outline-teal" : ""}`}>
      <Handle type="target" position={Position.Left} className="!size-2 !border-0 !bg-transparent" />
      <div className="flex items-center gap-2">
        {s && <span aria-hidden="true" className={`grid size-5 place-items-center rounded-full border text-[11px] font-bold ${s.cls}`}>{s.icon}</span>}
        <span className="whitespace-nowrap text-sm font-semibold">{data.label}</span>
      </div>
      {(data.sub || s) && <div className={`mt-0.5 whitespace-nowrap text-[11px] ${data.kind === "course" ? "text-white/75" : "text-muted"}`}>{data.sub}{s ? `${data.sub ? " · " : ""}${s.label}` : ""}{data.badge ? ` · ${data.badge}` : ""}</div>}
      <Handle type="source" position={Position.Right} className="!size-2 !border-0 !bg-transparent" />
    </div>
  );
}
const nodeTypes = { k: KNodeView };

export function EdgeLegend({ types }: { types?: string[] }) {
  const list = (types ?? Object.keys(EDGE_STYLE)).filter((t) => EDGE_STYLE[t]);
  return (
    <ul aria-label="Link legend" className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
      {list.map((t) => (
        <li key={t} className="flex items-center gap-1.5">
          <svg width="34" height="10" aria-hidden="true"><line x1="1" y1="5" x2="27" y2="5" stroke={EDGE_STYLE[t].stroke} strokeWidth={EDGE_STYLE[t].width} strokeDasharray={EDGE_STYLE[t].dash} />{EDGE_STYLE[t].arrow && <path d="M27 1 L33 5 L27 9 z" fill={EDGE_STYLE[t].stroke} />}</svg>
          {EDGE_STYLE[t].label}
        </li>
      ))}
    </ul>
  );
}

type Props = {
  nodes: FlowNode[];
  edges: FlowEdge[];
  selected?: string;
  onSelect?: (id: string) => void;
  onConnect?: (c: { source: string; target: string }) => void;
  direction?: "RIGHT" | "DOWN";
  fitKey?: string;
  ariaLabel: string;
  minimap?: boolean;
  onViewport?: (v: { x: number; y: number; zoom: number }) => void;
  initialViewport?: { x: number; y: number; zoom: number } | null;
};

function Inner({ nodes, edges, selected, onSelect, onConnect, direction = "RIGHT", fitKey, ariaLabel, minimap = true, onViewport, initialViewport }: Props) {
  const [pos, setPos] = useState<Record<string, { x: number; y: number }>>({});
  const sizes = useMemo(() => nodes.map((n) => ({ id: n.id, layer: n.layer, width: Math.max(measure(n.label), measure(`${n.sub ?? ""} · ${n.status ? STATUS[n.status].label : ""}${n.badge ? ` · ${n.badge}` : ""}`, "400 11px system-ui")) + (n.status ? 52 : 30), height: 54 })), [nodes]);
  const layoutKey = sizes.map((s) => `${s.id}:${s.width}:${s.layer ?? ""}`).join("|") + edges.map((e) => `${e.source}>${e.target}`).join("|") + direction;
  useEffect(() => {
    let live = true;
    layered(sizes, edges.filter((e) => e.type !== "related").map((e, i) => ({ id: `e${i}`, source: e.source, target: e.target })), direction)
      .then((p) => { if (live) setPos(p); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layoutKey]);
  const ready = nodes.every((n) => pos[n.id]);
  const restore = !!initialViewport && !fitKey?.startsWith("focus");
  const rfNodes: Node[] = nodes.map((n) => ({
    id: n.id, type: "k", position: pos[n.id] ?? { x: 0, y: 0 }, data: n as unknown as Record<string, unknown>,
    selected: n.id === selected, ariaLabel: `${n.label}${n.status ? `, ${STATUS[n.status].label}` : ""}`,
    sourcePosition: direction === "RIGHT" ? Position.Right : Position.Bottom, targetPosition: direction === "RIGHT" ? Position.Left : Position.Top,
  }));
  const rfEdges: Edge[] = edges.map((e, i) => {
    const st = EDGE_STYLE[e.type] ?? EDGE_STYLE.related;
    return {
      id: `${e.source}-${e.target}-${e.type}-${i}`, source: e.source, target: e.target, type: "smoothstep", focusable: false,
      style: { stroke: st.stroke, strokeWidth: e.highlight ? st.width + 1.5 : st.width, strokeDasharray: st.dash, opacity: e.dim ? 0.15 : 1 },
      markerEnd: st.arrow ? { type: MarkerType.ArrowClosed, color: st.stroke, width: 16, height: 16 } : undefined,
    };
  });
  return (
    <div className="h-full w-full" aria-label={ariaLabel} role="group">
      {ready && <ReactFlow
        key={`${fitKey}|${layoutKey}`} fitView={!restore} fitViewOptions={{ padding: 0.15, maxZoom: selected ? 0.85 : 1.1, minZoom: 0.6, nodes: selected ? [{ id: selected }] : undefined }} defaultViewport={restore ? initialViewport! : undefined}
        nodes={rfNodes} edges={rfEdges} nodeTypes={nodeTypes} nodesDraggable={false} nodesConnectable={!!onConnect}
        onNodeClick={(_, n) => onSelect?.(n.id)} onConnect={onConnect ? (c: Connection) => c.source && c.target && onConnect({ source: c.source, target: c.target }) : undefined}
        onMoveEnd={(_, v) => onViewport?.(v)} minZoom={0.2} maxZoom={2} proOptions={{ hideAttribution: true }} nodesFocusable
        onNodesChange={() => {}}
      >
        <Background gap={24} color="#e7e1d3" />
        <Controls showInteractive={false} position="bottom-left" />
        {minimap && <MiniMap pannable zoomable position="bottom-right" nodeColor={(n) => ((n.data as FlowNode).dim ? "#eee" : (n.data as FlowNode).kind === "course" ? "#14213d" : "#0f766e")} className="!hidden md:!block" />}
      </ReactFlow>}
    </div>
  );
}

export function KnowledgeFlow(p: Props) {
  return <ReactFlowProvider><Inner {...p} /></ReactFlowProvider>;
}

export { useReactFlow };

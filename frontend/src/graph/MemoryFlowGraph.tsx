import { useMemo } from "react";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { GraphEdgeOut, GraphNodeOut } from "../types/memory";
import { useTheme } from "../context/ThemeContext";

interface MemoryFlowGraphProps {
  nodesData: GraphNodeOut[];
  edgesData: GraphEdgeOut[];
  focusedNodeId: string | null;
  onSelectNode: (node: GraphNodeOut) => void;
}

const DARK_EDGE_COLORS: Record<string, string> = {
  SUPERSEDES: "#818cf8",
  COEXISTS_WITH: "#2dd4bf",
  CONFLICTS_WITH: "#fb7185",
  SUPPORTS: "#38bdf8",
  DEPENDS_ON: "#fbbf24",
  HAS_FACT: "#64748b",
};

const LIGHT_EDGE_COLORS: Record<string, string> = {
  SUPERSEDES: "#4f46e5",
  COEXISTS_WITH: "#0d9488",
  CONFLICTS_WITH: "#e11d48",
  SUPPORTS: "#0284c7",
  DEPENDS_ON: "#d97706",
  HAS_FACT: "#94a3b8",
};

function getNodeColors(
  node: GraphNodeOut,
  isSelected: boolean,
  isDark: boolean
): { bg: string; border: string; text: string } {
  if (!isDark) {
    if (node.node_type === "entity") {
      return {
        bg: "#eef2ff",
        border: isSelected ? "#4338ca" : "#6366f1",
        text: "#1e1b4b",
      };
    }
    if (node.node_type === "source") {
      return {
        bg: "#f0f9ff",
        border: isSelected ? "#0369a1" : "#0ea5e9",
        text: "#0c4a6e",
      };
    }
    switch (node.status) {
      case "CURRENT":
        return { bg: "#ecfdf5", border: isSelected ? "#047857" : "#10b981", text: "#064e3b" };
      case "HISTORICAL":
        return { bg: "#f8fafc", border: isSelected ? "#475569" : "#94a3b8", text: "#334155" };
      case "PENDING_REVIEW":
      case "NEEDS_REVIEW":
      case "DISPUTED":
        return { bg: "#fffbeb", border: isSelected ? "#b45309" : "#f59e0b", text: "#78350f" };
      case "REJECTED":
        return { bg: "#fef2f2", border: isSelected ? "#be123c" : "#e11d48", text: "#881337" };
      default:
        return { bg: "#ffffff", border: isSelected ? "#4f46e5" : "#cbd5e1", text: "#0f172a" };
    }
  }

  if (node.node_type === "entity") {
    return {
      bg: "#1e1b4b",
      border: isSelected ? "#a5b4fc" : "#6366f1",
      text: "#e0e7ff",
    };
  }
  if (node.node_type === "source") {
    return {
      bg: "#082f49",
      border: isSelected ? "#7dd3fc" : "#0284c7",
      text: "#e0f2fe",
    };
  }
  switch (node.status) {
    case "CURRENT":
      return { bg: "#052e16", border: isSelected ? "#6ee7b7" : "#10b981", text: "#ecfdf5" };
    case "HISTORICAL":
      return { bg: "#18181b", border: isSelected ? "#a1a1aa" : "#71717a", text: "#e4e4e7" };
    case "PENDING_REVIEW":
    case "NEEDS_REVIEW":
    case "DISPUTED":
      return { bg: "#451a03", border: isSelected ? "#fcd34d" : "#f59e0b", text: "#fef3c7" };
    case "REJECTED":
      return { bg: "#450a0a", border: isSelected ? "#fda4af" : "#e11d48", text: "#ffe4e6" };
    default:
      return { bg: "#18181b", border: isSelected ? "#818cf8" : "#52525b", text: "#f4f4f5" };
  }
}

export function MemoryFlowGraph({
  nodesData,
  edgesData,
  focusedNodeId,
  onSelectNode,
}: MemoryFlowGraphProps) {
  const { isDark } = useTheme();
  const edgeColors = isDark ? DARK_EDGE_COLORS : LIGHT_EDGE_COLORS;

  const { flowNodes, flowEdges } = useMemo(() => {
    const entityNodes = nodesData.filter((n) => n.node_type === "entity");
    const memoryNodes = nodesData.filter((n) => n.node_type === "memory");
    const sourceNodes = nodesData.filter((n) => n.node_type === "source");

    const neighborIds = new Set<string>();
    if (focusedNodeId) {
      neighborIds.add(focusedNodeId);
      edgesData.forEach((e) => {
        if (e.source === focusedNodeId) neighborIds.add(e.target);
        if (e.target === focusedNodeId) neighborIds.add(e.source);
      });
    }

    // Separate memories into clear left-to-right layers so temporal chains, dependencies, and conflicts stay readable
    const upstreamOrHistorical: GraphNodeOut[] = [];
    const activeDefaultOrDb: GraphNodeOut[] = [];
    const downstreamOrConflict: GraphNodeOut[] = [];

    memoryNodes.forEach((n) => {
      if (n.status === "HISTORICAL") {
        upstreamOrHistorical.push(n);
      } else if (
        n.status === "NEEDS_REVIEW" ||
        n.status === "PENDING_REVIEW" ||
        n.status === "DISPUTED" ||
        (n.subtitle && n.subtitle !== "scope:default")
      ) {
        downstreamOrConflict.push(n);
      } else {
        activeDefaultOrDb.push(n);
      }
    });

    const positioned: Node[] = [];

    const maxRows = Math.max(
      1,
      upstreamOrHistorical.length,
      activeDefaultOrDb.length,
      downstreamOrConflict.length,
      sourceNodes.length
    );
    const canvasHeight = Math.max(420, maxRows * 130);

    entityNodes.forEach((n, i) => {
      const style = getNodeColors(n, n.id === focusedNodeId, isDark);
      positioned.push({
        id: n.id,
        position: { x: 40, y: Math.max(80, canvasHeight / 2 - 60) + i * 160 },
        data: {
          label: (
            <div className="text-left space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider opacity-80">Entity</div>
              <div className="font-semibold text-sm">{n.label}</div>
              {n.subtitle && <div className="text-[11px] opacity-80">{n.subtitle}</div>}
            </div>
          ),
        },
        style: {
          background: style.bg,
          color: style.text,
          border: `2px solid ${style.border}`,
          borderRadius: "12px",
          padding: "12px 14px",
          width: 195,
          opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.25 : 1,
        },
      });
    });

    const renderMemoryLayer = (list: GraphNodeOut[], xPos: number, gapY: number) => {
      const startY = list.length <= 2 ? Math.max(60, (canvasHeight - list.length * gapY) / 2) : 40;
      list.forEach((n, i) => {
        const style = getNodeColors(n, n.id === focusedNodeId, isDark);
        positioned.push({
          id: n.id,
          position: { x: xPos, y: startY + i * gapY },
          data: {
            label: (
              <div className="text-left space-y-1">
                <div className="flex items-center justify-between gap-2 text-[10px] font-semibold opacity-90">
                  <span>{n.status || "MEMORY"}</span>
                  {n.confidence !== null && n.confidence !== undefined && (
                    <span className="font-mono">{Math.round(n.confidence * 100)}%</span>
                  )}
                </div>
                <div className="font-semibold text-xs leading-snug">{n.label}</div>
                {n.subtitle && <div className="font-mono text-[11px] opacity-80">{n.subtitle}</div>}
              </div>
            ),
          },
          style: {
            background: style.bg,
            color: style.text,
            border: `2px solid ${style.border}`,
            borderRadius: "12px",
            padding: "10px 14px",
            width: 260,
            opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.25 : 1,
          },
        });
      });
    };

    const hasThreeMemCols =
      upstreamOrHistorical.length > 0 && activeDefaultOrDb.length > 0 && downstreamOrConflict.length > 0;
    if (hasThreeMemCols) {
      renderMemoryLayer(upstreamOrHistorical, 290, 138);
      renderMemoryLayer(activeDefaultOrDb, 610, 145);
      renderMemoryLayer(downstreamOrConflict, 930, 138);
    } else {
      const col1 = upstreamOrHistorical.length > 0 ? upstreamOrHistorical : activeDefaultOrDb;
      const col2 =
        upstreamOrHistorical.length > 0 ? [...activeDefaultOrDb, ...downstreamOrConflict] : downstreamOrConflict;
      renderMemoryLayer(col1, 300, 140);
      if (col2.length > 0) renderMemoryLayer(col2, 640, 140);
    }

    const sourceX = hasThreeMemCols ? 1260 : 980;
    sourceNodes.forEach((n, i) => {
      const style = getNodeColors(n, n.id === focusedNodeId, isDark);
      positioned.push({
        id: n.id,
        position: { x: sourceX, y: 40 + i * 112 },
        data: {
          label: (
            <div className="text-left space-y-0.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider opacity-80">Source</div>
              <div className="font-semibold text-xs truncate">{n.label}</div>
              {n.subtitle && <div className="text-[11px] opacity-80">{n.subtitle}</div>}
            </div>
          ),
        },
        style: {
          background: style.bg,
          color: style.text,
          border: `1.75px solid ${style.border}`,
          borderRadius: "10px",
          padding: "9px 12px",
          width: 210,
          opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.25 : 1,
        },
      });
    });

    const mappedEdges: Edge[] = edgesData.map((e) => {
      const color = edgeColors[e.relation_type] || "#71717a";
      const highlighted =
        !focusedNodeId || e.source === focusedNodeId || e.target === focusedNodeId;
      const showLabel =
        Boolean(focusedNodeId && highlighted) || e.relation_type !== "HAS_FACT";
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        type: "smoothstep",
        label: showLabel ? e.relation_type : undefined,
        animated: e.relation_type === "CONFLICTS_WITH",
        style: {
          stroke: color,
          strokeWidth: highlighted ? 2 : 1,
          opacity: highlighted ? 0.92 : 0.16,
        },
        labelStyle: {
          fill: isDark ? "#e4e4e7" : "#1e293b",
          fontSize: 10,
          fontWeight: 600,
          fontFamily: "JetBrains Mono, monospace",
        },
        labelBgPadding: [4, 2],
        labelBgBorderRadius: 4,
        labelBgStyle: {
          fill: isDark ? "#09090b" : "#ffffff",
          fillOpacity: 0.92,
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color,
        },
      };
    });

    return { flowNodes: positioned, flowEdges: mappedEdges };
  }, [nodesData, edgesData, focusedNodeId, isDark, edgeColors]);

  const nodeLookup = useMemo(
    () => new Map(nodesData.map((n) => [n.id, n])),
    [nodesData]
  );

  return (
    <div
      className={`h-[600px] w-full rounded-xl overflow-hidden border ${
        isDark ? "border-zinc-800 bg-zinc-950" : "border-slate-200 bg-slate-50"
      }`}
    >
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        fitView
        fitViewOptions={{ padding: 0.18 }}
        minZoom={0.35}
        maxZoom={1.6}
        onNodeClick={(_event, node) => {
          const found = nodeLookup.get(node.id);
          if (found) onSelectNode(found);
        }}
      >
        <Background color={isDark ? "#27272a" : "#cbd5e1"} gap={20} />
        <Controls position="top-left" />
        <MiniMap
          position="bottom-left"
          pannable
          zoomable
          nodeColor={(n) => {
            const raw = nodeLookup.get(n.id);
            if (!raw) return isDark ? "#52525b" : "#94a3b8";
            return getNodeColors(raw, false, isDark).border;
          }}
          maskColor={isDark ? "rgba(9, 9, 11, 0.72)" : "rgba(241, 245, 249, 0.75)"}
          style={{
            width: 140,
            height: 92,
            backgroundColor: isDark ? "#18181b" : "#ffffff",
            border: isDark ? "1px solid #3f3f46" : "1px solid #cbd5e1",
          }}
        />
      </ReactFlow>
    </div>
  );
}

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
  HAS_FACT: "#52525b",
};

const LIGHT_EDGE_COLORS: Record<string, string> = {
  SUPERSEDES: "#4f46e5",
  COEXISTS_WITH: "#0d9488",
  CONFLICTS_WITH: "#e11d48",
  SUPPORTS: "#0284c7",
  DEPENDS_ON: "#d97706",
  HAS_FACT: "#64748b",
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
  // Memory status styling
  switch (node.status) {
    case "CURRENT":
      return { bg: "#052e16", border: isSelected ? "#6ee7b7" : "#10b981", text: "#ecfdf5" };
    case "HISTORICAL":
      return { bg: "#18181b", border: isSelected ? "#a1a1aa" : "#52525b", text: "#d4d4d8" };
    case "PENDING_REVIEW":
    case "NEEDS_REVIEW":
    case "DISPUTED":
      return { bg: "#451a03", border: isSelected ? "#fcd34d" : "#f59e0b", text: "#fef3c7" };
    case "REJECTED":
      return { bg: "#450a0a", border: isSelected ? "#fda4af" : "#e11d48", text: "#ffe4e6" };
    default:
      return { bg: "#18181b", border: isSelected ? "#818cf8" : "#3f3f46", text: "#f4f4f5" };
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

    const positioned: Node[] = [];

    entityNodes.forEach((n, i) => {
      const style = getNodeColors(n, n.id === focusedNodeId, isDark);
      positioned.push({
        id: n.id,
        position: { x: 40, y: 180 + i * 160 },
        data: {
          label: (
            <div className="text-left space-y-0.5">
              <div className="text-[10px] uppercase tracking-wider opacity-75">Entity</div>
              <div className="font-semibold text-xs">{n.label}</div>
              {n.subtitle && <div className="text-[10px] opacity-75">{n.subtitle}</div>}
            </div>
          ),
        },
        style: {
          background: style.bg,
          color: style.text,
          border: `1.5px solid ${style.border}`,
          borderRadius: "10px",
          padding: "10px 14px",
          width: 180,
          opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.35 : 1,
        },
      });
    });

    memoryNodes.forEach((n, i) => {
      const col = i % 2;
      const row = Math.floor(i / 2);
      const style = getNodeColors(n, n.id === focusedNodeId, isDark);
      positioned.push({
        id: n.id,
        position: { x: 310 + col * 270, y: 40 + row * 125 },
        data: {
          label: (
            <div className="text-left space-y-0.5">
              <div className="flex items-center justify-between gap-2 text-[10px] opacity-80">
                <span>{n.status || "MEMORY"}</span>
                {n.confidence !== null && n.confidence !== undefined && (
                  <span className="font-mono">{Math.round(n.confidence * 100)}%</span>
                )}
              </div>
              <div className="font-semibold text-xs leading-snug">{n.label}</div>
              {n.subtitle && <div className="font-mono text-[10px] opacity-75">{n.subtitle}</div>}
            </div>
          ),
        },
        style: {
          background: style.bg,
          color: style.text,
          border: `1.5px solid ${style.border}`,
          borderRadius: "10px",
          padding: "9px 12px",
          width: 235,
          opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.35 : 1,
        },
      });
    });

    sourceNodes.forEach((n, i) => {
      const style = getNodeColors(n, n.id === focusedNodeId, isDark);
      positioned.push({
        id: n.id,
        position: { x: 890, y: 50 + i * 110 },
        data: {
          label: (
            <div className="text-left space-y-0.5">
              <div className="text-[10px] uppercase tracking-wider opacity-75">Source</div>
              <div className="font-semibold text-xs truncate">{n.label}</div>
              {n.subtitle && <div className="text-[10px] opacity-75">{n.subtitle}</div>}
            </div>
          ),
        },
        style: {
          background: style.bg,
          color: style.text,
          border: `1.5px solid ${style.border}`,
          borderRadius: "10px",
          padding: "8px 12px",
          width: 190,
          opacity: focusedNodeId && !neighborIds.has(n.id) ? 0.35 : 1,
        },
      });
    });

    const mappedEdges: Edge[] = edgesData.map((e) => {
      const color = edgeColors[e.relation_type] || "#71717a";
      const highlighted =
        !focusedNodeId || e.source === focusedNodeId || e.target === focusedNodeId;
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.relation_type,
        animated: e.relation_type === "CONFLICTS_WITH",
        style: {
          stroke: color,
          strokeWidth: highlighted ? 1.75 : 1,
          opacity: highlighted ? 0.95 : 0.2,
        },
        labelStyle: {
          fill: isDark ? "#d4d4d8" : "#334155",
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        labelBgStyle: {
          fill: isDark ? "#09090b" : "#ffffff",
          fillOpacity: 0.9,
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
      className={`h-[540px] w-full rounded-xl overflow-hidden border ${
        isDark ? "border-zinc-800 bg-zinc-950" : "border-slate-200 bg-slate-50"
      }`}
    >
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        fitView
        onNodeClick={(_event, node) => {
          const found = nodeLookup.get(node.id);
          if (found) onSelectNode(found);
        }}
      >
        <Background color={isDark ? "#27272a" : "#cbd5e1"} gap={18} />
        <Controls />
        <MiniMap
          nodeColor={(n) => {
            const raw = nodeLookup.get(n.id);
            if (!raw) return isDark ? "#52525b" : "#94a3b8";
            return getNodeColors(raw, false, isDark).border;
          }}
          maskColor={isDark ? "rgba(9, 9, 11, 0.75)" : "rgba(241, 245, 249, 0.78)"}
          style={{
            backgroundColor: isDark ? "#18181b" : "#ffffff",
            border: isDark ? "1px solid #27272a" : "1px solid #cbd5e1",
          }}
        />
      </ReactFlow>
    </div>
  );
}


import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Eye, EyeOff, RefreshCw, X } from "lucide-react";
import { memoryApi } from "../services/api";
import type { GraphNodeOut } from "../types/memory";
import { MemoryFlowGraph } from "../graph/MemoryFlowGraph";

interface MemoryGraphPageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function MemoryGraphPage({ onSelectMemory }: MemoryGraphPageProps) {
  const [entity, setEntity] = useState("");
  const [relationType, setRelationType] = useState("");
  const [includeSources, setIncludeSources] = useState(true);
  const [selectedNode, setSelectedNode] = useState<GraphNodeOut | null>(null);

  const graphQuery = useQuery({
    queryKey: ["graph", { entity, relationType, includeSources }],
    queryFn: () =>
      memoryApi.getGraph({
        entity: entity || undefined,
        relation_type: relationType || undefined,
        include_sources: includeSources,
      }),
  });

  const graph = graphQuery.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Memory &amp; Provenance Graph</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Inspect entities, memories, sources, and typed relationships (SUPERSEDES, COEXISTS_WITH, CONFLICTS_WITH, DEPENDS_ON, SUPPORTS). Click any node to focus connections.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={entity || graph?.selected_entity || ""}
            onChange={(e) => {
              setEntity(e.target.value);
              setSelectedNode(null);
            }}
            className="px-2.5 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
            aria-label="Select entity for graph"
          >
            {(graph?.entities ?? []).map((ent) => (
              <option key={ent.canonical_name} value={ent.canonical_name}>
                {ent.display_name}
              </option>
            ))}
          </select>

          <select
            value={relationType}
            onChange={(e) => setRelationType(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
            aria-label="Filter relationship type"
          >
            <option value="">All Relationships</option>
            <option value="SUPERSEDES">SUPERSEDES</option>
            <option value="COEXISTS_WITH">COEXISTS_WITH</option>
            <option value="CONFLICTS_WITH">CONFLICTS_WITH</option>
            <option value="SUPPORTS">SUPPORTS</option>
            <option value="DEPENDS_ON">DEPENDS_ON</option>
          </select>

          <button
            type="button"
            onClick={() => setIncludeSources((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300"
          >
            {includeSources ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
            Sources
          </button>

          <button
            type="button"
            onClick={() => graphQuery.refetch()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${graphQuery.isFetching ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {graphQuery.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Failed to load graph:{" "}
          {graphQuery.error instanceof Error ? graphQuery.error.message : "Unknown error"}
        </div>
      )}

      {graphQuery.isLoading ? (
        <div className="h-[540px] rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
      ) : !graph || graph.nodes.length === 0 ? (
        <div className="p-10 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center text-sm text-zinc-400">
          No graph nodes available yet. Load the Project Atlas demo or ingest facts first.
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-9">
            <MemoryFlowGraph
              nodesData={graph.nodes}
              edgesData={graph.edges}
              focusedNodeId={selectedNode?.id ?? null}
              onSelectNode={(n) => setSelectedNode((prev) => (prev?.id === n.id ? null : n))}
            />
          </div>

          {/* Selected Node Inspector & Legend */}
          <div className="xl:col-span-3 space-y-4">
            <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-zinc-200">Node Inspector</h2>
                {selectedNode && (
                  <button
                    onClick={() => setSelectedNode(null)}
                    className="text-zinc-500 hover:text-zinc-200"
                    title="Clear node selection"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              {selectedNode ? (
                <div className="space-y-2">
                  <div className="uppercase tracking-wider text-[10px] text-indigo-300 font-semibold">
                    {selectedNode.node_type}
                  </div>
                  <div className="text-sm font-semibold text-zinc-100">{selectedNode.label}</div>
                  {selectedNode.subtitle && (
                    <div className="font-mono text-zinc-400">{selectedNode.subtitle}</div>
                  )}
                  {selectedNode.status && (
                    <div className="text-zinc-300">Status: {selectedNode.status}</div>
                  )}
                  {selectedNode.confidence !== null && selectedNode.confidence !== undefined && (
                    <div className="text-zinc-300 font-mono">
                      Confidence: {Math.round(selectedNode.confidence * 100)}%
                    </div>
                  )}
                  {typeof selectedNode.metadata.evidence_text === "string" && (
                    <p className="italic text-zinc-400">
                      &ldquo;{selectedNode.metadata.evidence_text}&rdquo;
                    </p>
                  )}
                  {selectedNode.node_type === "memory" &&
                    typeof selectedNode.metadata.memory_id === "string" && (
                      <button
                        onClick={() => onSelectMemory(String(selectedNode.metadata.memory_id))}
                        className="w-full py-1.5 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium mt-2"
                      >
                        Open Full Memory Detail
                      </button>
                    )}
                </div>
              ) : (
                <p className="text-zinc-500">
                  Click any Entity, Memory, or Source node in the graph to highlight connected relationships and inspect details.
                </p>
              )}
            </div>

            <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-2 text-xs">
              <div className="font-semibold text-zinc-200">Legend</div>
              <div className="space-y-1.5 text-zinc-400">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> Current Memory
                </div>
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-sm bg-zinc-500" /> Historical Memory
                </div>
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-sm bg-amber-500" /> Pending Review / Disputed
                </div>
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-sm bg-sky-500" /> Immutable Source
                </div>
                <div className="border-t border-zinc-800 pt-2 mt-2 space-y-1 font-mono text-[11px]">
                  <div className="text-indigo-400">─ SUPERSEDES</div>
                  <div className="text-teal-400">─ COEXISTS_WITH</div>
                  <div className="text-rose-400">─ CONFLICTS_WITH</div>
                  <div className="text-amber-400">─ DEPENDS_ON</div>
                  <div className="text-sky-400">─ SUPPORTS</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


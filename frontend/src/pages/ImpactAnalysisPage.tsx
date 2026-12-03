import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Eye,
  FileText,
  Network,
  ShieldAlert,
} from "lucide-react";
import { memoryApi } from "../services/api";
import type { ImpactAnalysisOut } from "../types/memory";
import { MemoryFlowGraph } from "../graph/MemoryFlowGraph";
import { MemoryStatusBadge, VerificationBadge } from "../components/StatusBadges";

interface ImpactAnalysisPageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function ImpactAnalysisPage({ onSelectMemory }: ImpactAnalysisPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialId = searchParams.get("memoryId") || "";
  const [selectedMemoryId, setSelectedMemoryId] = useState(initialId);
  const [maxHops, setMaxHops] = useState(4);
  const [proposedValue, setProposedValue] = useState("");
  const [previewResult, setPreviewResult] = useState<ImpactAnalysisOut | null>(null);
  const [focusedGraphNodeId, setFocusedGraphNodeId] = useState<string | null>(null);

  const memoriesQuery = useQuery({
    queryKey: ["memories", "impact-picker"],
    queryFn: () => memoryApi.listMemories({ sort: "newest" }),
  });

  const memories = memoriesQuery.data ?? [];

  useEffect(() => {
    if (memories.length === 0) return;
    if (!selectedMemoryId || !memories.some((m) => m.id === selectedMemoryId)) {
      const preferred =
        memories.find((m) => m.status === "CURRENT" && m.attribute === "backend_framework" && m.context_key === "scope:default") ||
        memories.find((m) => m.status === "CURRENT" && m.attribute === "backend_framework") ||
        memories.find((m) => m.status === "HISTORICAL") ||
        memories[0];
      setSelectedMemoryId(preferred.id);
    }
  }, [memories, selectedMemoryId]);

  const impactQuery = useQuery({
    queryKey: ["impact-analysis", selectedMemoryId, maxHops],
    queryFn: () => memoryApi.getImpactAnalysis(selectedMemoryId, maxHops),
    enabled: Boolean(selectedMemoryId),
  });

  const previewMutation = useMutation({
    mutationFn: () =>
      memoryApi.previewImpact({
        target_memory_id: selectedMemoryId,
        proposed_value: proposedValue.trim(),
        max_hops: maxHops,
      }),
    onSuccess: (data) => setPreviewResult(data),
  });

  const activeData = previewResult ?? impactQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-medium text-amber-300">
            <Network className="w-3.5 h-3.5" />
            <span>Bounded Dependency Traversal</span>
          </div>
          <h1 className="text-xl font-semibold text-zinc-100 mt-0.5">Memory Impact Analysis</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Inspect direct and indirect downstream memories affected when a foundational memory changes, or preview impact without mutating state.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={selectedMemoryId}
            onChange={(e) => {
              const nextId = e.target.value;
              setSelectedMemoryId(nextId);
              setPreviewResult(null);
              setSearchParams(nextId ? { memoryId: nextId } : {});
            }}
            className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200 max-w-xs"
            aria-label="Select memory for impact analysis"
          >
            {memories.map((m) => (
              <option key={m.id} value={m.id}>
                {m.entity_display_name} · {m.attribute}={m.value} ({m.status})
              </option>
            ))}
          </select>

          <select
            value={maxHops}
            onChange={(e) => {
              setMaxHops(Number(e.target.value));
              setPreviewResult(null);
            }}
            className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
            aria-label="Max traversal hops"
          >
            <option value={1}>Max 1 hop (Direct)</option>
            <option value={2}>Max 2 hops</option>
            <option value={4}>Max 4 hops</option>
            <option value={6}>Max 6 hops</option>
          </select>
        </div>
      </div>

      {/* Non-Mutating Change Preview Bar */}
      {selectedMemoryId && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!proposedValue.trim()) return;
            previewMutation.mutate();
          }}
          className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 text-xs"
        >
          <span className="font-medium text-zinc-300 shrink-0">Non-Mutating Impact Preview:</span>
          <input
            type="text"
            value={proposedValue}
            onChange={(e) => setProposedValue(e.target.value)}
            placeholder="Propose new value (e.g., Litestar) to preview downstream impact..."
            className="flex-1 px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-100"
          />
          <button
            type="submit"
            disabled={previewMutation.isPending || !proposedValue.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg font-medium bg-amber-600 hover:bg-amber-500 disabled:opacity-60 text-white"
          >
            <Eye className="w-3.5 h-3.5" />
            {previewMutation.isPending ? "Simulating..." : "Preview Change"}
          </button>
          {previewResult && (
            <button
              type="button"
              onClick={() => {
                setPreviewResult(null);
                setProposedValue("");
              }}
              className="px-3 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200"
            >
              Exit Preview
            </button>
          )}
        </form>
      )}

      {impactQuery.isLoading ? (
        <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
      ) : !activeData ? (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center text-sm text-zinc-400">
          No memories available. Load the Project Atlas demo or ingest facts first.
        </div>
      ) : (
        <div className="space-y-5">
          {/* Changed Memory Summary */}
          <div className="p-4 rounded-xl bg-zinc-900/70 border border-zinc-800 grid grid-cols-1 md:grid-cols-4 gap-4 text-xs">
            <div className="md:col-span-2 space-y-1">
              <div className="text-[11px] uppercase tracking-wider text-zinc-400">
                {previewResult ? "Previewed Change (Non-Mutating)" : "Selected / Changed Memory"}
              </div>
              <div className="text-sm font-semibold text-zinc-100 flex flex-wrap items-center gap-2">
                <span>
                  {activeData.changed_memory.entity_display_name} ·{" "}
                  <span className="font-mono text-indigo-300">{activeData.changed_memory.attribute}</span>
                </span>
                {activeData.previous_value && activeData.new_value ? (
                  <span className="inline-flex items-center gap-1.5">
                    <span className="text-zinc-400">{activeData.previous_value}</span>
                    <ArrowRight className="w-3.5 h-3.5 text-zinc-500" />
                    <span className="text-emerald-300">{activeData.new_value}</span>
                  </span>
                ) : (
                  <span>{activeData.changed_memory.value}</span>
                )}
              </div>
              <p className="italic text-zinc-400">&ldquo;{activeData.changed_memory.evidence_text}&rdquo;</p>
            </div>

            <div className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800">
              <div className="text-zinc-400">Direct Dependencies (1-hop)</div>
              <div className="text-2xl font-mono font-semibold text-amber-300 mt-1">
                {activeData.direct_count}
              </div>
            </div>

            <div className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800">
              <div className="text-zinc-400">Indirect Dependencies (2..{activeData.max_hops} hops)</div>
              <div className="text-2xl font-mono font-semibold text-orange-300 mt-1">
                {activeData.indirect_count}
              </div>
            </div>
          </div>

          {activeData.notes.length > 0 && (
            <div className="p-3.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 space-y-1">
              {activeData.notes.map((n, i) => (
                <div key={i}>• {n}</div>
              ))}
            </div>
          )}

          {/* Graph + Affected Memories List */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <div className="xl:col-span-7">
              <MemoryFlowGraph
                nodesData={activeData.graph.nodes}
                edgesData={activeData.graph.edges}
                focusedNodeId={focusedGraphNodeId}
                onSelectNode={(n) => {
                  setFocusedGraphNodeId((prev) => (prev === n.id ? null : n.id));
                  if (n.node_type === "memory" && typeof n.metadata.memory_id === "string") {
                    onSelectMemory(n.metadata.memory_id);
                  }
                }}
              />
            </div>

            <div className="xl:col-span-5 space-y-3">
              <h2 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-400" />
                Affected Downstream Memories ({activeData.affected_memories.length})
              </h2>

              {activeData.affected_memories.length === 0 ? (
                <div className="p-6 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-xs text-zinc-400">
                  No downstream DEPENDS_ON memories point to this memory within {activeData.max_hops} hop(s).
                </div>
              ) : (
                <div className="space-y-2.5 max-h-[500px] overflow-y-auto pr-1">
                  {activeData.affected_memories.map((item) => (
                    <div
                      key={item.memory.id}
                      className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-2 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => onSelectMemory(item.memory.id)}
                          className="font-semibold text-zinc-100 hover:text-indigo-300 text-left"
                        >
                          {item.memory.attribute} = {item.memory.value}
                        </button>
                        <div className="flex items-center gap-1.5">
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 font-mono text-[10px]">
                            {item.impact_type} (hop {item.hop_distance})
                          </span>
                          <MemoryStatusBadge status={item.memory.status} />
                          <VerificationBadge status={item.memory.verification_status} />
                        </div>
                      </div>

                      {item.dependency_certainty === "UNVERIFIED" && (
                        <div className="inline-flex items-center gap-1 text-[11px] text-amber-300">
                          <ShieldAlert className="w-3.5 h-3.5" />
                          Uncertain/unverified dependency — not treated as verified
                        </div>
                      )}

                      <div className="font-mono text-[11px] text-zinc-400">
                        Path: {item.dependency_path.join(" -> ")}
                      </div>

                      <p className="text-zinc-300 leading-relaxed">{item.reason_for_review}</p>

                      <div className="flex items-center justify-between text-[11px] text-zinc-500 pt-1 border-t border-zinc-800/80">
                        <span className="inline-flex items-center gap-1">
                          <FileText className="w-3 h-3" />
                          {item.memory.provenances.map((p) => p.source_name).join(", ") || "provenance recorded"}
                        </span>
                        <button
                          type="button"
                          onClick={() => onSelectMemory(item.memory.id)}
                          className="text-indigo-400 hover:underline"
                        >
                          Inspect Provenance &rarr;
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

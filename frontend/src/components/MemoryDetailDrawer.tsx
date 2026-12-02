import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  FileText,
  GitBranch,
  Layers,
  Network,
  ShieldCheck,
  X,
} from "lucide-react";
import { memoryApi } from "../services/api";
import type { DecisionExplanationOut } from "../types/memory";
import {
  ConfidenceMeter,
  MemoryStatusBadge,
  ResolutionBadge,
  ResolutionStateBadge,
  VerificationBadge,
  formatDateTime,
  formatValidityWindow,
} from "./StatusBadges";

interface MemoryDetailDrawerProps {
  memoryId: string | null;
  onClose: () => void;
  onSelectMemory: (memoryId: string) => void;
}

export function MemoryDetailDrawer({
  memoryId,
  onClose,
  onSelectMemory,
}: MemoryDetailDrawerProps) {
  const navigate = useNavigate();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["memory-detail", memoryId],
    queryFn: () => memoryApi.getMemoryDetail(memoryId!),
    enabled: Boolean(memoryId),
  });

  if (!memoryId) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
      <div
        className="w-full max-w-2xl h-full bg-zinc-950 border-l border-zinc-800 flex flex-col shadow-2xl"
        role="dialog"
        aria-label="Memory details"
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-zinc-800">
          <div>
            <p className="text-xs uppercase tracking-wider text-zinc-400">Memory Record</p>
            <p className="font-mono text-xs text-zinc-300 mt-0.5">{memoryId}</p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors"
            aria-label="Close detail panel"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {isLoading && (
            <div className="space-y-3 animate-pulse">
              <div className="h-20 bg-zinc-900 rounded-lg border border-zinc-800" />
              <div className="h-32 bg-zinc-900 rounded-lg border border-zinc-800" />
              <div className="h-32 bg-zinc-900 rounded-lg border border-zinc-800" />
            </div>
          )}

          {isError && (
            <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-sm">
              Failed to load memory details: {error instanceof Error ? error.message : "Unknown error"}
            </div>
          )}

          {data && (
            <>
              {/* Summary Header */}
              <div className="p-4 rounded-lg bg-zinc-900/70 border border-zinc-800 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-xs text-zinc-400">{data.memory.entity_display_name}</span>
                    <span className="mx-1.5 text-zinc-600">/</span>
                    <span className="font-mono text-xs text-indigo-300">{data.memory.attribute}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <MemoryStatusBadge status={data.memory.status} />
                    <VerificationBadge status={data.memory.verification_status} />
                  </div>
                </div>

                <div className="text-xl font-semibold text-zinc-100">{data.memory.value}</div>

                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      navigate(`/impact?memoryId=${data.memory.id}`);
                    }}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300"
                  >
                    <Network className="w-3.5 h-3.5" />
                    Analyze Downstream Impact
                  </button>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-zinc-800/80 text-xs">
                  <div>
                    <p className="text-zinc-500">Confidence</p>
                    <div className="mt-1">
                      <ConfidenceMeter value={data.memory.confidence} />
                    </div>
                  </div>
                  <div>
                    <p className="text-zinc-500">Context</p>
                    <p className="font-mono text-zinc-200 mt-1">{data.memory.context_key}</p>
                  </div>
                  <div>
                    <p className="text-zinc-500">Certainty</p>
                    <p className="text-zinc-200 mt-1">{data.memory.certainty_level}</p>
                  </div>
                  <div>
                    <p className="text-zinc-500">Precision</p>
                    <p className="text-zinc-200 mt-1">{data.memory.temporal_precision}</p>
                  </div>
                </div>
              </div>

              {/* Original Claim & Normalized Representation */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5" /> Original Claim & Normalized Representation
                </h3>
                <div className="p-3.5 rounded-lg bg-zinc-900/50 border border-zinc-800 space-y-2 text-sm">
                  <div>
                    <span className="text-xs text-zinc-500 block">Original Evidence Text</span>
                    <p className="text-zinc-200 mt-0.5 italic">"{data.memory.evidence_text}"</p>
                  </div>
                  <div className="grid grid-cols-2 gap-3 pt-2 border-t border-zinc-800/70 text-xs">
                    <div>
                      <span className="text-zinc-500">Canonical Entity:</span>{" "}
                      <span className="font-mono text-zinc-200">{data.memory.entity}</span>
                    </div>
                    <div>
                      <span className="text-zinc-500">Normalized Value:</span>{" "}
                      <span className="font-mono text-zinc-200">{data.memory.normalized_value}</span>
                    </div>
                    <div className="col-span-2">
                      <span className="text-zinc-500">Summary:</span>{" "}
                      <span className="text-zinc-300">{data.memory.summary_text}</span>
                    </div>
                  </div>
                </div>
              </section>

              {/* Temporal Validity */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5" /> Temporal Validity
                </h3>
                <div className="p-3.5 rounded-lg bg-zinc-900/50 border border-zinc-800 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                  <div>
                    <span className="text-zinc-500 block">Validity Window</span>
                    <span className="text-zinc-100 font-medium mt-0.5 block">
                      {formatValidityWindow(
                        data.memory.valid_from,
                        data.memory.valid_to,
                        data.memory.temporal_precision
                      )}
                    </span>
                  </div>
                  <div>
                    <span className="text-zinc-500 block">Valid From / To</span>
                    <span className="font-mono text-zinc-300 mt-0.5 block">
                      {data.memory.valid_from ? formatDateTime(data.memory.valid_from) : "Unknown"}
                    </span>
                    <span className="font-mono text-zinc-400 block">
                      → {data.memory.valid_to ? formatDateTime(data.memory.valid_to) : "Open"}
                    </span>
                  </div>
                  <div>
                    <span className="text-zinc-500 block">Recorded At</span>
                    <span className="font-mono text-zinc-300 mt-0.5 block">
                      {formatDateTime(data.memory.recorded_at)}
                    </span>
                  </div>
                </div>
              </section>

              {/* Provenance */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5" /> Source Provenance ({data.memory.provenances.length})
                </h3>
                <div className="space-y-2">
                  {data.memory.provenances.map((prov) => (
                    <div
                      key={prov.id}
                      className="p-3 rounded-lg bg-zinc-900/50 border border-zinc-800 text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-zinc-100">
                          {prov.source_name}{" "}
                          <span className="text-zinc-500 font-normal">({prov.source_type})</span>
                        </span>
                        <span className="font-mono text-sky-300">
                          Reliability: {Math.round(prov.reliability_score * 100)}%
                        </span>
                      </div>
                      <p className="text-zinc-300 italic">"{prov.evidence_text}"</p>
                      <div className="flex flex-wrap gap-4 text-zinc-500">
                        <span>Method: {prov.extraction_method}</span>
                        <span>Reported: {formatDateTime(prov.reported_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Relationships */}
              {data.relationships.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                    <GitBranch className="w-3.5 h-3.5" /> Relationships ({data.relationships.length})
                  </h3>
                  <div className="space-y-2">
                    {data.relationships.map((rel) => {
                      const isOutgoing = rel.source_memory_id === data.memory.id;
                      const otherId = isOutgoing ? rel.target_memory_id : rel.source_memory_id;
                      const otherMem = data.related_memories[otherId];
                      return (
                        <div
                          key={rel.id}
                          className="p-3 rounded-lg bg-zinc-900/50 border border-zinc-800 flex items-center justify-between gap-3 text-xs"
                        >
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-mono">
                              {isOutgoing ? rel.relation_type : `← ${rel.relation_type}`}
                            </span>
                            <ArrowRight className="w-3.5 h-3.5 text-zinc-600" />
                            {otherMem ? (
                              <button
                                onClick={() => onSelectMemory(otherMem.id)}
                                className="text-left text-zinc-200 hover:text-indigo-300 underline-offset-2 hover:underline"
                              >
                                {otherMem.value}{" "}
                                <span className="text-zinc-500">
                                  ({otherMem.context_key}, {otherMem.status})
                                </span>
                              </button>
                            ) : (
                              <span className="font-mono text-zinc-400">{otherId}</span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              {/* Associated Conflicts */}
              {data.conflicts.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" /> Associated Conflicts & Decisions ({data.conflicts.length})
                  </h3>
                  <div className="space-y-2">
                    {data.conflicts.map((c) => {
                      const exp = (c.incoming_claim_json as { _decision_explanation?: DecisionExplanationOut })
                        ?._decision_explanation;
                      return (
                        <div
                          key={c.id}
                          className="p-3 rounded-lg bg-zinc-900/50 border border-zinc-800 space-y-2 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <ResolutionBadge resolution={c.resolution} />
                              <ResolutionStateBadge state={c.resolution_state} />
                            </div>
                            <span className="text-zinc-500">{formatDateTime(c.created_at)}</span>
                          </div>
                          <p className="text-zinc-300">{c.reasoning_summary}</p>
                          {exp && (
                            <div className="p-2.5 rounded bg-zinc-950/70 border border-zinc-800/80 space-y-1 text-[11px] text-zinc-300">
                              <div className="font-mono">
                                context={exp.context_comparison} · overlap=
                                {exp.temporal_overlap === null || exp.temporal_overlap === undefined
                                  ? "N/A"
                                  : String(exp.temporal_overlap)}{" "}
                                · {exp.state_transition}
                              </div>
                              <div className="font-mono text-zinc-400">
                                heuristic confidence: ext={exp.confidence_components.extraction_confidence.toFixed(2)} × rel=
                                {exp.confidence_components.source_reliability.toFixed(2)} × cert=
                                {exp.confidence_components.certainty_multiplier.toFixed(2)} ={" "}
                                {exp.confidence_components.effective_confidence.toFixed(2)} (uncalibrated)
                              </div>
                            </div>
                          )}
                          {c.rule_trace.length > 0 && (
                            <div className="flex flex-wrap gap-1.5">
                              {c.rule_trace.map((rule) => (
                                <span
                                  key={rule}
                                  className="px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 font-mono text-[10px]"
                                >
                                  {rule}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              {/* Memory History Chain */}
              {data.history_chain.length > 1 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5" /> Version History ({data.history_chain.length})
                  </h3>
                  <div className="space-y-1.5">
                    {data.history_chain.map((ver) => (
                      <button
                        key={ver.id}
                        onClick={() => onSelectMemory(ver.id)}
                        className={`w-full text-left p-2.5 rounded-lg border text-xs flex items-center justify-between transition-colors ${
                          ver.id === data.memory.id
                            ? "bg-indigo-500/10 border-indigo-500/40 text-zinc-100"
                            : "bg-zinc-900/40 border-zinc-800 text-zinc-300 hover:border-zinc-700"
                        }`}
                      >
                        <div>
                          <span className="font-medium">{ver.value}</span>
                          <span className="ml-2 text-zinc-500">
                            {formatValidityWindow(ver.valid_from, ver.valid_to, ver.temporal_precision)}
                          </span>
                        </div>
                        <MemoryStatusBadge status={ver.status} />
                      </button>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}


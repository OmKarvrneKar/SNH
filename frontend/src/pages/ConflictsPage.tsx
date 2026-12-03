import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, GitCompare, ShieldAlert } from "lucide-react";
import { memoryApi } from "../services/api";
import type { ManualResolutionAction, ResolutionState } from "../types/memory";
import {
  ConfidenceMeter,
  MemoryStatusBadge,
  ResolutionBadge,
  ResolutionStateBadge,
  VerificationBadge,
  formatDateTime,
  formatValidityWindow,
} from "../components/StatusBadges";

interface ConflictsPageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function ConflictsPage({ onSelectMemory }: ConflictsPageProps) {
  const queryClient = useQueryClient();
  const [stateFilter, setStateFilter] = useState<ResolutionState | "">("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [action, setAction] = useState<ManualResolutionAction>("REJECT_INCOMING");
  const [explanation, setExplanation] = useState("");
  const [resolvedBy, setResolvedBy] = useState("engineering_lead");
  const [supportingEvidence, setSupportingEvidence] = useState("");
  const [coexistKey, setCoexistKey] = useState("service");
  const [coexistVal, setCoexistVal] = useState("prototype_service");

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => memoryApi.getHealth(),
  });
  const canMutate = healthQuery.data?.mutations_enabled !== false;

  const conflictsQuery = useQuery({
    queryKey: ["conflicts", stateFilter],
    queryFn: () =>
      memoryApi.listConflicts({
        resolution_state: stateFilter || undefined,
      }),
  });

  const conflicts = conflictsQuery.data ?? [];

  useEffect(() => {
    if (conflicts.length === 0) {
      setSelectedId(null);
      return;
    }
    if (!selectedId || !conflicts.some((c) => c.id === selectedId)) {
      const firstOpen = conflicts.find((c) => c.resolution_state === "OPEN");
      setSelectedId((firstOpen || conflicts[0]).id);
    }
  }, [conflicts, selectedId]);

  const detailQuery = useQuery({
    queryKey: ["conflict-detail", selectedId],
    queryFn: () => memoryApi.getConflictDetail(selectedId!),
    enabled: Boolean(selectedId),
  });

  const resolveMutation = useMutation({
    mutationFn: () => {
      if (!selectedId) throw new Error("No conflict selected");
      return memoryApi.resolveConflict(selectedId, {
        action,
        explanation,
        resolved_by: resolvedBy.trim() || "human_reviewer",
        supporting_evidence: supportingEvidence.trim() || null,
        coexist_context:
          action === "MARK_COEXIST" && coexistKey && coexistVal.trim()
            ? { [coexistKey]: coexistVal.trim() }
            : null,
      });
    },
    onSuccess: () => {
      setExplanation("");
      setSupportingEvidence("");
      queryClient.invalidateQueries({ queryKey: ["conflicts"] });
      queryClient.invalidateQueries({ queryKey: ["conflict-detail", selectedId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["memories"] });
      queryClient.invalidateQueries({ queryKey: ["graph"] });
      queryClient.invalidateQueries({ queryKey: ["timeline"] });
    },
  });

  const detail = detailQuery.data;
  const isUpstreamAlert =
    detail?.conflict.detected_relationship === "UPSTREAM_DEPENDENCY_CHANGED";
  const hasIncomingMemory = Boolean(detail?.incoming_memory);

  useEffect(() => {
    if (detail && !detail.incoming_memory) {
      setAction("REJECT_INCOMING");
    }
  }, [detail]);

  const handleResolveSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!explanation.trim()) return;
    resolveMutation.mutate();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Conflict Resolution Center</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Inspect detected conflicts, review competing evidence, and resolve open items with an immutable audit trail.
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(["", "OPEN", "HUMAN_APPROVED", "HUMAN_REJECTED", "AUTO_RESOLVED"] as const).map(
            (st) => (
              <button
                key={st || "ALL"}
                onClick={() => setStateFilter(st)}
                className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                  stateFilter === st
                    ? "bg-indigo-600 text-white border-indigo-500"
                    : "bg-zinc-900 text-zinc-400 border-zinc-800 hover:text-zinc-200"
                }`}
              >
                {st || "ALL"}
              </button>
            )
          )}
        </div>
      </div>

      {conflictsQuery.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Failed to load conflicts:{" "}
          {conflictsQuery.error instanceof Error ? conflictsQuery.error.message : "Unknown error"}
        </div>
      )}

      {conflictsQuery.isLoading ? (
        <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
      ) : conflicts.length === 0 ? (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center text-sm text-zinc-400">
          No conflict records match the selected filter.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Conflict Queue List */}
          <div className="lg:col-span-5 space-y-2 max-h-[760px] overflow-y-auto pr-1">
            {conflicts.map((c) => {
              const claim = c.incoming_claim_json as {
                display_entity?: string;
                canonical_attribute?: string;
                raw_value?: string;
              };
              const isSelected = c.id === selectedId;
              return (
                <button
                  key={c.id}
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full text-left p-3.5 rounded-xl border transition-colors space-y-2 ${
                    isSelected
                      ? "bg-zinc-900 border-indigo-500/60"
                      : "bg-zinc-900/50 border-zinc-800 hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <ResolutionBadge resolution={c.resolution} />
                      <ResolutionStateBadge state={c.resolution_state} />
                    </div>
                    <span className="font-mono text-[11px] text-zinc-500">
                      {formatDateTime(c.created_at).slice(0, 10)}
                    </span>
                  </div>
                  <div className="text-xs font-medium text-zinc-100">
                    {claim.display_entity || "Entity"} ·{" "}
                    <span className="font-mono text-indigo-300">
                      {claim.canonical_attribute || "fact"}
                    </span>{" "}
                    &rarr; {claim.raw_value || "claim"}
                  </div>
                  <p className="text-xs text-zinc-400 line-clamp-2">{c.reasoning_summary}</p>
                </button>
              );
            })}
          </div>

          {/* Detail & Resolution Workspace */}
          <div className="lg:col-span-7">
            {detailQuery.isLoading ? (
              <div className="h-80 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
            ) : detail ? (
              <div className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-zinc-800">
                  <div className="flex items-center gap-2">
                    <GitCompare className="w-4 h-4 text-indigo-400" />
                    <ResolutionBadge resolution={detail.conflict.resolution} />
                    <ResolutionStateBadge state={detail.conflict.resolution_state} />
                  </div>
                  <span className="font-mono text-[11px] text-zinc-500">
                    {detail.conflict.detected_relationship}
                  </span>
                </div>

                {/* Explanation & Rule Trace */}
                <div className="space-y-2">
                  <p className="text-xs text-zinc-200 leading-relaxed">
                    {detail.conflict.reasoning_summary}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {detail.conflict.rule_trace.map((r) => (
                      <span
                        key={r}
                        className="px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 font-mono text-[10px]"
                      >
                        {r}
                      </span>
                    ))}
                  </div>
                </div>

                {/* Side-by-Side Comparison */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {/* Existing Memory */}
                  <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="uppercase tracking-wider text-[10px] font-semibold text-zinc-400">
                        Existing Memory
                      </span>
                      {detail.existing_memory && (
                        <MemoryStatusBadge status={detail.existing_memory.status} />
                      )}
                    </div>
                    {detail.existing_memory ? (
                      <>
                        <div className="text-sm font-semibold text-zinc-100">
                          {detail.existing_memory.value}
                        </div>
                        <div className="flex items-center gap-2">
                          <VerificationBadge status={detail.existing_memory.verification_status} />
                          <ConfidenceMeter value={detail.existing_memory.confidence} />
                        </div>
                        <div className="text-zinc-400 space-y-1">
                          <div className="font-mono">
                            context: {detail.existing_memory.context_key}
                          </div>
                          <div>
                            validity:{" "}
                            {formatValidityWindow(
                              detail.existing_memory.valid_from,
                              detail.existing_memory.valid_to,
                              detail.existing_memory.temporal_precision
                            )}
                          </div>
                          <p className="italic text-zinc-300">
                            &ldquo;{detail.existing_memory.evidence_text}&rdquo;
                          </p>
                        </div>
                        <button
                          onClick={() => onSelectMemory(detail.existing_memory!.id)}
                          className="text-indigo-400 hover:underline text-[11px]"
                        >
                          Inspect provenance &rarr;
                        </button>
                      </>
                    ) : (
                      <p className="text-zinc-500">None (novel claim)</p>
                    )}
                  </div>

                  {/* Incoming Claim / Memory */}
                  <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="uppercase tracking-wider text-[10px] font-semibold text-zinc-400">
                        Incoming Claim
                      </span>
                      {detail.incoming_memory ? (
                        <MemoryStatusBadge status={detail.incoming_memory.status} />
                      ) : isUpstreamAlert ? (
                        <span className="text-[11px] text-amber-300">Upstream Change Alert</span>
                      ) : (
                        <span className="text-[11px] text-rose-300">Not Stored (Rejected)</span>
                      )}
                    </div>
                    <div className="text-sm font-semibold text-zinc-100">
                      {detail.incoming_memory?.value ||
                        String(detail.conflict.incoming_claim_json.raw_value || "")}
                    </div>
                    <div className="flex items-center gap-2">
                      {detail.incoming_memory && (
                        <VerificationBadge status={detail.incoming_memory.verification_status} />
                      )}
                      <ConfidenceMeter value={detail.conflict.confidence} />
                    </div>
                    <div className="text-zinc-400 space-y-1">
                      <div className="font-mono">
                        context:{" "}
                        {detail.incoming_memory?.context_key ||
                          String(detail.conflict.incoming_claim_json.context_key || "scope:default")}
                      </div>
                      {detail.incoming_source && (
                        <div>
                          source: {detail.incoming_source.source_name} (reliability:{" "}
                          {Math.round(detail.incoming_source.reliability_score * 100)}%)
                        </div>
                      )}
                      <p className="italic text-zinc-300">
                        &ldquo;
                        {detail.incoming_memory?.evidence_text ||
                          String(detail.conflict.incoming_claim_json.evidence_text || "")}
                        &rdquo;
                      </p>
                    </div>
                    {detail.incoming_memory && (
                      <button
                        onClick={() => onSelectMemory(detail.incoming_memory!.id)}
                        className="text-indigo-400 hover:underline text-[11px]"
                      >
                        Inspect provenance &rarr;
                      </button>
                    )}
                  </div>
                </div>

                {/* Manual Resolution Form (Only when OPEN) */}
                {detail.conflict.resolution_state === "OPEN" ? (
                  <form
                    onSubmit={handleResolveSubmit}
                    className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/25 space-y-3"
                  >
                    <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
                      <ShieldAlert className="w-4 h-4" />
                      Manual Conflict Resolution Required
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      {(
                        [
                          {
                            id: "REJECT_INCOMING",
                            label: isUpstreamAlert ? "Confirm Current Valid" : "Reject Incoming",
                            disabled: false,
                          },
                          {
                            id: "ACCEPT_INCOMING",
                            label: "Accept Incoming",
                            disabled: !hasIncomingMemory,
                          },
                          {
                            id: "MARK_COEXIST",
                            label: "Mark Coexistence",
                            disabled: !hasIncomingMemory,
                          },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          disabled={opt.disabled}
                          onClick={() => setAction(opt.id)}
                          title={
                            opt.disabled
                              ? "Not available when no incoming memory was persisted"
                              : undefined
                          }
                          className={`py-2 px-3 rounded-lg text-xs font-medium border transition-colors ${
                            opt.disabled
                              ? "bg-zinc-950 text-zinc-600 border-zinc-800 opacity-50 cursor-not-allowed"
                              : action === opt.id
                              ? "bg-indigo-600 text-white border-indigo-500"
                              : "bg-zinc-950 text-zinc-300 border-zinc-800 hover:border-zinc-700"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>

                    {action === "MARK_COEXIST" && (
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        <div>
                          <label className="block text-zinc-400 mb-1">Distinct Context Dimension</label>
                          <select
                            value={coexistKey}
                            onChange={(e) => setCoexistKey(e.target.value)}
                            className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                          >
                            <option value="service">service</option>
                            <option value="environment">environment</option>
                            <option value="application">application</option>
                            <option value="location">location</option>
                          </select>
                        </div>
                        <div>
                          <label className="block text-zinc-400 mb-1">Distinct Context Value</label>
                          <input
                            type="text"
                            value={coexistVal}
                            onChange={(e) => setCoexistVal(e.target.value)}
                            required
                            className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                          />
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                      <div>
                        <label className="block text-zinc-400 mb-1">Explanation (required)</label>
                        <input
                          type="text"
                          value={explanation}
                          onChange={(e) => setExplanation(e.target.value)}
                          placeholder="Why was this decision made?"
                          required
                          minLength={3}
                          className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-100"
                        />
                      </div>
                      <div>
                        <label className="block text-zinc-400 mb-1">Resolved By</label>
                        <input
                          type="text"
                          value={resolvedBy}
                          onChange={(e) => setResolvedBy(e.target.value)}
                          className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-100"
                        />
                      </div>
                    </div>

                    <div className="text-xs">
                      <label className="block text-zinc-400 mb-1">Supporting Evidence (optional)</label>
                      <input
                        type="text"
                        value={supportingEvidence}
                        onChange={(e) => setSupportingEvidence(e.target.value)}
                        placeholder="e.g., Architecture review confirmed FastAPI remains active"
                        className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-100"
                      />
                    </div>

                    {resolveMutation.isError && (
                      <div className="p-2.5 rounded bg-rose-500/10 border border-rose-500/30 text-rose-200 text-xs">
                        Resolution error:{" "}
                        {resolveMutation.error instanceof Error
                          ? resolveMutation.error.message
                          : "Failed"}
                      </div>
                    )}

                    {!canMutate && (
                      <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-xs">
                        Public read-only protection active: shared conflict resolution mutations require admin authorization.
                      </div>
                    )}

                    <div className="flex justify-end">
                      <button
                        type="submit"
                        disabled={!canMutate || resolveMutation.isPending}
                        className="px-4 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white"
                      >
                        {resolveMutation.isPending ? "Applying Resolution..." : "Apply Manual Resolution"}
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 flex items-start gap-2.5 text-xs">
                    {detail.conflict.resolution_state === "AUTO_RESOLVED" ? (
                      <CheckCircle2 className="w-4 h-4 text-zinc-400 shrink-0 mt-0.5" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                    )}
                    <div className="space-y-1">
                      <div className="font-medium text-zinc-200">
                        {detail.conflict.resolution_state === "AUTO_RESOLVED"
                          ? "Automatically resolved by deterministic conflict engine"
                          : `Manually resolved (${detail.conflict.resolution_state}) by ${
                              detail.conflict.resolved_by || "reviewer"
                            }`}
                      </div>
                      {detail.conflict.resolved_at && (
                        <div className="text-zinc-500 font-mono">
                          Resolved at: {formatDateTime(detail.conflict.resolved_at)}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}


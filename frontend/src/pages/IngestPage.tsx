import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Info, Send, ShieldCheck, Sparkles } from "lucide-react";
import { memoryApi } from "../services/api";
import type { IngestResponse, SourceType } from "../types/memory";
import {
  ConfidenceMeter,
  ResolutionBadge,
  ResolutionStateBadge,
  formatValidityWindow,
} from "../components/StatusBadges";

interface IngestPageProps {
  onSelectMemory: (memoryId: string) => void;
}

const EXAMPLE_INPUTS: Array<{
  label: string;
  text: string;
  sourceType: SourceType;
  sourceName: string;
}> = [
  {
    label: "Initial Stack (INSERT)",
    text: "Project Atlas uses Flask with PostgreSQL. It is deployed on Render.",
    sourceType: "architecture_decision",
    sourceName: "adr_001",
  },
  {
    label: "Migration (SUPERSEDE)",
    text: "We migrated Project Atlas from Flask to FastAPI on November 28, 2026.",
    sourceType: "commit",
    sourceName: "commit_20261128",
  },
  {
    label: "Admin Service (COEXIST)",
    text: "The Atlas admin service uses Django.",
    sourceType: "user_statement",
    sourceName: "eng_standup",
  },
  {
    label: "Hedged Rumor (REVIEW)",
    text: "I think Project Atlas now uses Node.js, but I'm not sure.",
    sourceType: "chat",
    sourceName: "slack_random",
  },
  {
    label: "Unreliable Noise (REJECT)",
    text: "Project Atlas uses COBOL.",
    sourceType: "unverified_rumor",
    sourceName: "anon_rumor",
  },
];

export function IngestPage({ onSelectMemory }: IngestPageProps) {
  const queryClient = useQueryClient();
  const [text, setText] = useState(
    "We migrated Project Atlas from Flask to FastAPI on November 28, 2026."
  );
  const [sourceType, setSourceType] = useState<SourceType>("commit");
  const [sourceName, setSourceName] = useState("manual_console");
  const [contextKey, setContextKey] = useState("");
  const [contextValue, setContextValue] = useState("");
  const [referenceDate, setReferenceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [result, setResult] = useState<IngestResponse | null>(null);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => memoryApi.getHealth(),
  });
  const canMutate = healthQuery.data?.mutations_enabled !== false;
  const sourceTrustCapped = healthQuery.data?.unauthenticated_source_trust_capped === true;

  const ingestMutation = useMutation({
    mutationFn: () => {
      const contextHint =
        contextKey.trim() && contextValue.trim()
          ? { [contextKey.trim()]: contextValue.trim() }
          : null;
      const refIso = referenceDate ? `${referenceDate}T12:00:00Z` : null;

      return memoryApi.ingestMemory({
        text,
        source_type: sourceType,
        source_name: sourceName.trim() || "api_input",
        context_hint: contextHint,
        reference_date: refIso,
        reported_at: refIso,
      });
    },
    onSuccess: (data) => {
      setResult(data);
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["memories"] });
      queryClient.invalidateQueries({ queryKey: ["conflicts"] });
      queryClient.invalidateQueries({ queryKey: ["graph"] });
      queryClient.invalidateQueries({ queryKey: ["timeline"] });
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    ingestMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Ingest Information</h1>
        <p className="text-xs text-zinc-400 mt-0.5">
          Extract atomic claims, normalize context &amp; dates, evaluate conflicts against existing memory, and persist decisions atomically.
        </p>
      </div>

      {/* Public Demo / Source-Trust Safety Notices */}
      {!canMutate && (
        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2.5">
          <ShieldCheck className="w-4 h-4 shrink-0" />
          <span>
            Public demonstration mode is active: shared-workspace ingestion is locked so visitors cannot corrupt shared demo data. Use{" "}
            <a href="/arena" className="underline font-semibold">Memory Arena</a> for isolated live statement experiments.
          </span>
        </div>
      )}
      {canMutate && sourceTrustCapped && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-center gap-2">
          <Info className="w-4 h-4 shrink-0" />
          <span>
            Server-side source verification active: unauthenticated submissions claiming trusted labels (official_doc, architecture_decision, commit) are capped to user-level reliability (0.65).
          </span>
        </div>
      )}

      {/* Starter Presets */}
      <div className="flex flex-wrap gap-2">
        {EXAMPLE_INPUTS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            onClick={() => {
              setText(preset.text);
              setSourceType(preset.sourceType);
              setSourceName(preset.sourceName);
            }}
            className="px-2.5 py-1.5 rounded-lg text-xs bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300 transition-colors inline-flex items-center gap-1.5"
          >
            <Sparkles className="w-3 h-3 text-indigo-400" />
            {preset.label}
          </button>
        ))}
      </div>

      {/* Ingestion Form */}
      <form
        onSubmit={handleSubmit}
        className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-4"
      >
        <div>
          <label className="block text-xs font-medium text-zinc-300 mb-1.5">
            Statement / Event Text
          </label>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={3}
            placeholder="e.g., We migrated Project Atlas from Flask to FastAPI on November 28, 2026."
            className="w-full px-3 py-2.5 rounded-lg bg-zinc-950 border border-zinc-800 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-indigo-500"
            required
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-zinc-400 mb-1">Source Type</label>
            <select
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as SourceType)}
              className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            >
              <option value="architecture_decision">architecture_decision (0.95)</option>
              <option value="official_doc">official_doc (0.95)</option>
              <option value="commit">commit (0.90)</option>
              <option value="manual">manual (0.90)</option>
              <option value="ticket">ticket (0.85)</option>
              <option value="user_statement">user_statement (0.85)</option>
              <option value="chat">chat (0.75)</option>
              <option value="unverified_rumor">unverified_rumor (0.40)</option>
            </select>
          </div>

          <div>
            <label className="block text-zinc-400 mb-1">Source Name (optional)</label>
            <input
              type="text"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              placeholder="e.g., adr_002, slack_eng"
              className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            />
          </div>

          <div>
            <label className="block text-zinc-400 mb-1">Optional Context Scope</label>
            <div className="flex gap-1.5">
              <select
                value={contextKey}
                onChange={(e) => setContextKey(e.target.value)}
                className="w-28 px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                aria-label="Context dimension"
              >
                <option value="">None</option>
                <option value="service">service</option>
                <option value="environment">environment</option>
                <option value="application">application</option>
                <option value="project">project</option>
              </select>
              <input
                type="text"
                value={contextValue}
                onChange={(e) => setContextValue(e.target.value)}
                placeholder="e.g. admin_service"
                disabled={!contextKey}
                className="flex-1 min-w-0 px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 disabled:opacity-50"
              />
            </div>
          </div>

          <div>
            <label className="block text-zinc-400 mb-1">Reference / Reported Date</label>
            <input
              type="date"
              value={referenceDate}
              onChange={(e) => setReferenceDate(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 pt-1">
          <span className="text-[11px] text-zinc-500 flex items-center gap-1.5">
            <Info className="w-3.5 h-3.5" />
            Statements without dates keep temporal bounds as Unknown rather than inventing dates.
          </span>
          <button
            type="submit"
            disabled={!canMutate || ingestMutation.isPending}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white transition-colors"
          >
            <Send className="w-3.5 h-3.5" />
            {ingestMutation.isPending ? "Analyzing & Ingesting..." : "Ingest & Resolve"}
          </button>
        </div>
      </form>

      {ingestMutation.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Ingestion error:{" "}
          {ingestMutation.error instanceof Error ? ingestMutation.error.message : "Unknown error"}
        </div>
      )}

      {/* Real API Result Breakdown */}
      {result && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 p-3.5 rounded-xl bg-zinc-900/70 border border-zinc-800 text-xs">
            <div className="flex items-center gap-2 text-emerald-300">
              <CheckCircle2 className="w-4 h-4" />
              <span className="font-medium">
                Processed {result.decisions.length} extracted claim(s)
              </span>
              {result.idempotent_replay && (
                <span className="px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30">
                  Idempotent Replay
                </span>
              )}
            </div>
            <span className="font-mono text-zinc-500">source_id: {result.source_id}</span>
          </div>

          {result.notes.length > 0 && (
            <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-800 text-xs text-zinc-300 space-y-1">
              {result.notes.map((n, i) => (
                <div key={i}>• {n}</div>
              ))}
            </div>
          )}

          {result.decisions.length === 0 ? (
            <div className="p-6 rounded-xl bg-zinc-900/40 border border-zinc-800 text-sm text-zinc-400">
              No concrete factual claims were extracted from this input (marked ambiguous).
            </div>
          ) : (
            <div className="space-y-3">
              {result.decisions.map((dec, idx) => (
                <div
                  key={`${dec.conflict_record_id || idx}`}
                  className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <ResolutionBadge resolution={dec.resolution} />
                      <ResolutionStateBadge state={dec.resolution_state} />
                      <span className="font-mono text-xs text-zinc-400">
                        {dec.detected_relationship}
                      </span>
                    </div>
                    <ConfidenceMeter value={dec.effective_confidence} />
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs bg-zinc-950/60 p-3 rounded-lg border border-zinc-800/80">
                    <div>
                      <span className="text-zinc-500 block">Entity &amp; Attribute</span>
                      <span className="text-zinc-100 font-medium">
                        {dec.claim.display_entity} /{" "}
                        <span className="font-mono text-indigo-300">
                          {dec.claim.canonical_attribute}
                        </span>
                      </span>
                    </div>
                    <div>
                      <span className="text-zinc-500 block">Value (Normalized)</span>
                      <span className="text-zinc-100 font-semibold">{dec.claim.raw_value}</span>
                      <span className="ml-1.5 font-mono text-zinc-500">
                        ({dec.claim.canonical_value})
                      </span>
                    </div>
                    <div>
                      <span className="text-zinc-500 block">Context &amp; Temporal</span>
                      <span className="font-mono text-zinc-300">{dec.claim.context_key}</span>
                      <span className="block text-zinc-400 mt-0.5">
                        {formatValidityWindow(
                          dec.claim.valid_from,
                          dec.claim.valid_to,
                          dec.claim.temporal_precision
                        )}{" "}
                        ({dec.claim.temporal_precision})
                      </span>
                    </div>
                  </div>

                  <p className="text-xs text-zinc-300 leading-relaxed">{dec.reasoning_summary}</p>

                  {dec.explanation && (
                    <div className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800/80 space-y-2.5 text-xs">
                      <div className="text-[11px] uppercase tracking-wider text-indigo-300 font-semibold">
                        Explainable Decision Trace
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                        <div>
                          <span className="text-zinc-500 block">Context &amp; Temporal Check</span>
                          <span className="font-mono text-zinc-200">
                            {dec.explanation.context_comparison}
                          </span>
                          <span className="block text-zinc-400">
                            overlap:{" "}
                            {dec.explanation.temporal_overlap === null ||
                            dec.explanation.temporal_overlap === undefined
                              ? "N/A"
                              : dec.explanation.temporal_overlap
                              ? "Yes"
                              : "No"}
                          </span>
                        </div>
                        <div>
                          <span className="text-zinc-500 block">State Transition</span>
                          <span className="text-zinc-200">{dec.explanation.state_transition}</span>
                          {dec.explanation.created_relationships.length > 0 && (
                            <span className="block font-mono text-[11px] text-indigo-300 mt-0.5">
                              {dec.explanation.created_relationships.join(", ")}
                            </span>
                          )}
                        </div>
                        <div>
                          <span className="text-zinc-500 block">
                            Heuristic Confidence Components
                          </span>
                          <span className="font-mono text-zinc-200">
                            ext={dec.explanation.confidence_components.extraction_confidence.toFixed(2)} × rel=
                            {dec.explanation.confidence_components.source_reliability.toFixed(2)} × cert=
                            {dec.explanation.confidence_components.certainty_multiplier.toFixed(2)} ={" "}
                            {dec.explanation.confidence_components.effective_confidence.toFixed(2)}
                          </span>
                          <span className="block text-[10px] text-zinc-500 mt-0.5">
                            {dec.explanation.confidence_components.calibration_note}
                          </span>
                        </div>
                      </div>

                      {dec.explanation.matched_memories.length > 0 && (
                        <div className="pt-2 border-t border-zinc-800/70">
                          <span className="text-zinc-500 block mb-1">
                            Matched Existing Candidates ({dec.explanation.matched_memories.length})
                          </span>
                          <div className="flex flex-wrap gap-1.5">
                            {dec.explanation.matched_memories.map((m) => (
                              <button
                                key={m.memory_id}
                                type="button"
                                onClick={() => onSelectMemory(m.memory_id)}
                                className="px-2 py-0.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-[11px] font-mono text-zinc-300"
                              >
                                {m.value} ({m.context_key}, {m.status}, sim={m.semantic_similarity.toFixed(2)})
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <div className="flex flex-wrap gap-1.5">
                      {dec.rule_trace.map((rule) => (
                        <span
                          key={rule}
                          className="px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 font-mono text-[10px]"
                        >
                          {rule}
                        </span>
                      ))}
                    </div>

                    <div className="flex items-center gap-3 text-xs">
                      {dec.existing_memory_id && (
                        <button
                          type="button"
                          onClick={() => onSelectMemory(dec.existing_memory_id!)}
                          className="text-zinc-400 hover:text-indigo-300 underline-offset-2 hover:underline"
                        >
                          Existing Memory
                        </button>
                      )}
                      {dec.existing_memory_id && dec.resulting_memory_id && (
                        <ArrowRight className="w-3 h-3 text-zinc-600" />
                      )}
                      {dec.resulting_memory_id && (
                        <button
                          type="button"
                          onClick={() => onSelectMemory(dec.resulting_memory_id!)}
                          className="text-indigo-400 hover:text-indigo-300 font-medium underline-offset-2 hover:underline"
                        >
                          Resulting Memory
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}


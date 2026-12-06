import { Fragment, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Brain,
  Calendar,
  FileCheck2,
  HelpCircle,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { memoryApi } from "../services/api";
import { KnowledgeReplayPanel } from "../components/KnowledgeReplayPanel";
import type { QueryResponse } from "../types/memory";
import {
  AnswerStatusBadge,
  ConfidenceMeter,
  MemoryStatusBadge,
  ResolutionBadge,
  ResolutionStateBadge,
  VerificationBadge,
  formatShortDate,
  formatValidityWindow,
} from "../components/StatusBadges";

interface AskMemoryMeshPageProps {
  onSelectMemory: (memoryId: string) => void;
}

const STARTER_PROMPTS = [
  "What framework does Project Atlas currently use?",
  "What framework did Atlas use before November 28, 2026?",
  "Does the Atlas billing service use Tornado?",
  "What framework does the Atlas admin service use?",
  "Does Atlas use Node.js?",
  "Why did Atlas change frameworks?",
  "What evidence supports the current Atlas framework?",
  "What Kubernetes version does Project Atlas use?",
];

function renderAnswerWithMemoryLinks(
  answer: string,
  evidenceMap: Map<string, { value: string; contextKey: string }>,
  onSelectMemory: (id: string) => void
) {
  const parts = answer.split(/(\[[0-9a-f-]{36}\])/gi);
  return parts.map((part, idx) => {
    const match = part.match(/^\[([0-9a-f-]{36})\]$/i);
    if (match) {
      const canonical = [...evidenceMap.keys()].find(
        (k) => k.toLowerCase() === match[1].toLowerCase()
      );
      if (canonical) {
        const meta = evidenceMap.get(canonical);
        return (
          <button
            key={`${canonical}-${idx}`}
            type="button"
            onClick={() => onSelectMemory(canonical)}
            className="mx-0.5 px-1.5 py-0.5 rounded bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/40 font-mono text-[11px] text-indigo-200 transition-colors inline-flex items-center gap-1 align-baseline"
            title={`Inspect memory provenance (${meta?.value ?? canonical})`}
          >
            <span>{meta?.value ? `${meta.value} · ` : ""}{canonical.slice(0, 8)}</span>
          </button>
        );
      }
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

export function AskMemoryMeshPage({ onSelectMemory }: AskMemoryMeshPageProps) {
  const [searchParams] = useSearchParams();
  const [question, setQuestion] = useState(searchParams.get("question") || STARTER_PROMPTS[0]);
  const [asOfDate, setAsOfDate] = useState("");
  const [contextService, setContextService] = useState("");
  const [history, setHistory] = useState<Array<{ question: string; response: QueryResponse }>>([]);

  const queryMutation = useMutation({
    mutationFn: (qText: string) =>
      memoryApi.queryMemories({
        question: qText,
        as_of: asOfDate ? `${asOfDate}T23:59:59Z` : null,
        context: contextService.trim() ? { service: contextService.trim() } : null,
        reference_date: new Date().toISOString(),
      }),
    onSuccess: (resp, qText) => {
      setHistory((prev) => [{ question: qText, response: resp }, ...prev]);
    },
  });

  const submitQuestion = (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed) return;
    setQuestion(trimmed);
    queryMutation.mutate(trimmed);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Ask MemoryMesh</h1>
        <p className="text-xs text-zinc-400 mt-0.5">
          Query current truth, historical timelines, service contexts, and unresolved conflicts with traceable evidence citations.
        </p>
      </div>

      <KnowledgeReplayPanel openByDefault={searchParams.get("replay") === "atlas"} />

      {/* Starter Prompt Chips */}
      <div className="space-y-2">
        <div className="text-[11px] uppercase tracking-wider text-zinc-500 font-medium">
          Project Atlas Evaluation Prompts
        </div>
        <div className="flex flex-wrap gap-2">
          {STARTER_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => submitQuestion(prompt)}
              disabled={queryMutation.isPending}
              className="px-3 py-1.5 rounded-lg text-xs bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 hover:border-zinc-700 text-zinc-200 transition-colors inline-flex items-center gap-1.5 text-left"
            >
              <Sparkles className="w-3 h-3 text-indigo-400 shrink-0" />
              {prompt}
            </button>
          ))}
        </div>
      </div>

      {/* Query Form */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitQuestion(question);
        }}
        className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3"
      >
        <div className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about current state, historical periods, contexts, or conflicts..."
            className="flex-1 px-3.5 py-2.5 rounded-lg bg-zinc-950 border border-zinc-800 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={queryMutation.isPending}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white shrink-0"
          >
            <Send className="w-3.5 h-3.5" />
            {queryMutation.isPending ? "Retrieving..." : "Ask MemoryMesh"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-400">
          <div className="flex items-center gap-1.5">
            <Calendar className="w-3.5 h-3.5 text-zinc-500" />
            <span>Optional as-of date:</span>
            <input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-zinc-200"
            />
          </div>
          <div className="flex items-center gap-1.5">
            <span>Optional service context:</span>
            <input
              type="text"
              value={contextService}
              onChange={(e) => setContextService(e.target.value)}
              placeholder="e.g. admin_service"
              className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-zinc-200 w-36"
            />
          </div>
        </div>
      </form>

      {queryMutation.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Query failed:{" "}
          {queryMutation.error instanceof Error ? queryMutation.error.message : "Unknown error"}
        </div>
      )}

      {/* Structured Answer Cards */}
      {history.length === 0 ? (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center space-y-2">
          <HelpCircle className="w-6 h-6 text-zinc-500 mx-auto" />
          <p className="text-sm text-zinc-300">Ask a question or click a starter prompt above</p>
          <p className="text-xs text-zinc-500">
            Every answer cites stored memory IDs, distinguishes observed evidence from explanation, and discloses uncertainty.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {history.map((entry, idx) => {
            const resp = entry.response;
            const evidenceMap = new Map(
              resp.evidence.map((e) => [
                e.memory_id,
                { value: e.value, contextKey: e.context_key },
              ])
            );

            const statusBanner =
              resp.status === "NOT_FOUND"
                ? "Unsupported / Missing Evidence — Refused to Hallucinate"
                : resp.status === "CONFLICTING"
                ? "Unresolved Conflict Disclosed — Competing Claims Preserved"
                : resp.status === "UNCERTAIN"
                ? "Uncertain Claim / Incomplete Historical Coverage"
                : resp.intent === "HISTORICAL_STATE"
                ? "Bi-Temporal Historical Lookup"
                : "Verified Current / Context-Scoped Truth";

            return (
              <article
                key={`${entry.question}-${idx}`}
                className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-4"
              >
                {/* Header: Question & Status */}
                <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-zinc-800">
                  <div>
                    <div className="text-[11px] text-indigo-300 uppercase tracking-wider font-medium">
                      {statusBanner}
                    </div>
                    <h2 className="text-base font-semibold text-zinc-100 mt-0.5">{entry.question}</h2>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <AnswerStatusBadge status={resp.status} />
                      <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200 font-mono text-[11px]">
                        {resp.intent}
                      </span>
                      <ConfidenceMeter value={resp.confidence} />
                    </div>
                    <span className="text-[10px] text-zinc-400">
                      Heuristic confidence score (uncalibrated)
                    </span>
                  </div>
                </div>

                {/* Grounded Answer */}
                <div className="p-4 rounded-lg bg-zinc-950/75 border border-zinc-800/90 space-y-1.5">
                  <div className="text-[11px] uppercase tracking-wider text-indigo-300 font-semibold">
                    Grounded Answer (Click citations to inspect provenance)
                  </div>
                  <p className="text-base text-zinc-100 leading-relaxed">
                    {renderAnswerWithMemoryLinks(resp.answer, evidenceMap, onSelectMemory)}
                  </p>
                </div>

                {/* Limitations / Uncertainty Warnings */}
                {resp.limitations.length > 0 && (
                  <div className="p-3.5 rounded-lg bg-amber-500/10 border border-amber-500/30 space-y-1 text-xs text-amber-200">
                    <div className="font-semibold flex items-center gap-1.5">
                      <ShieldAlert className="w-4 h-4" />
                      Limitations &amp; Uncertainty Disclosures
                    </div>
                    {resp.limitations.map((lim, i) => (
                      <div key={i}>• {lim}</div>
                    ))}
                  </div>
                )}

                {/* Observed Evidence vs Generated Explanation */}
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                  {/* Observed Evidence */}
                  <div className="lg:col-span-7 space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                      <FileCheck2 className="w-3.5 h-3.5" /> Observed Evidence ({resp.evidence.length})
                    </h3>
                    {resp.evidence.length === 0 ? (
                      <p className="text-xs text-zinc-500 p-3 rounded-lg bg-zinc-950/50 border border-zinc-800">
                        No retrieved memory records matched.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {resp.evidence.map((ev) => (
                          <button
                            key={ev.memory_id}
                            type="button"
                            onClick={() => onSelectMemory(ev.memory_id)}
                            className="w-full text-left p-3 rounded-lg bg-zinc-950/70 hover:bg-zinc-950 border border-zinc-800 hover:border-indigo-500/40 transition-colors space-y-1.5 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-semibold text-zinc-100">
                                {ev.entity_display_name} · {ev.attribute} = {ev.value}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <MemoryStatusBadge status={ev.status} />
                                <VerificationBadge status={ev.verification_status} />
                              </div>
                            </div>
                            <p className="italic text-zinc-300">&ldquo;{ev.evidence_text}&rdquo;</p>
                            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
                              <span className="font-mono">
                                {ev.context_key} ·{" "}
                                {formatValidityWindow(ev.valid_from, ev.valid_to, ev.temporal_precision)}
                              </span>
                              <span className="font-mono text-indigo-300">
                                rank: {ev.retrieval_score.toFixed(2)}
                              </span>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Reasoning Summary, Conflicts & Sources */}
                  <div className="lg:col-span-5 space-y-3">
                    <div className="p-3 rounded-lg bg-zinc-950/50 border border-zinc-800 space-y-1 text-xs">
                      <div className="font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5 text-[11px]">
                        <Brain className="w-3.5 h-3.5" /> Reasoning Summary (Generated)
                      </div>
                      <p className="text-zinc-300 leading-relaxed">{resp.reasoning_summary}</p>
                    </div>

                    {resp.conflicts.length > 0 && (
                      <div className="p-3 rounded-lg bg-zinc-950/50 border border-zinc-800 space-y-2 text-xs">
                        <div className="font-semibold uppercase tracking-wider text-amber-300 flex items-center gap-1.5 text-[11px]">
                          <AlertTriangle className="w-3.5 h-3.5" /> Conflict Signals ({resp.conflicts.length})
                        </div>
                        {resp.conflicts.map((c) => (
                          <div key={c.conflict_id} className="space-y-1 border-t border-zinc-800/80 pt-2 first:border-0 first:pt-0">
                            <div className="flex items-center gap-1.5">
                              <ResolutionBadge resolution={c.resolution} />
                              <ResolutionStateBadge state={c.resolution_state} />
                            </div>
                            <p className="text-zinc-400">{c.reasoning_summary}</p>
                          </div>
                        ))}
                      </div>
                    )}

                    {resp.sources.length > 0 && (
                      <div className="p-3 rounded-lg bg-zinc-950/50 border border-zinc-800 space-y-1.5 text-xs">
                        <div className="font-semibold uppercase tracking-wider text-zinc-400 text-[11px]">
                          Sources ({resp.sources.length})
                        </div>
                        {resp.sources.map((src) => (
                          <div
                            key={src.source_id}
                            className="flex items-center justify-between text-zinc-300"
                          >
                            <span>
                              {src.source_name}{" "}
                              <span className="text-zinc-500">({src.source_type})</span>
                            </span>
                            <span className="font-mono text-[11px] text-sky-300">
                              {Math.round(src.reliability_score * 100)}% · {formatShortDate(src.reported_at)}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}


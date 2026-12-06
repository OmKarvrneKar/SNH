import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  GitCompare,
  Layers,
  Play,
  Plus,
  RefreshCw,
  Scale,
  Trash2,
  XCircle,
} from "lucide-react";
import { memoryApi } from "../services/api";
import type {
  ArenaCompareResponse,
  ArenaGroundTruth,
  ArenaPresetScenario,
  ArenaStatementInput,
  CorrectnessResult,
  SourceType,
} from "../types/memory";
import {
  AnswerStatusBadge,
  MemoryStatusBadge,
  ResolutionBadge,
  ResolutionStateBadge,
} from "../components/StatusBadges";

function CorrectnessBadge({ result }: { result: CorrectnessResult }) {
  if (!result.evaluated) {
    return (
      <span className="px-2 py-0.5 rounded text-[11px] font-medium border bg-zinc-800 text-zinc-400 border-zinc-700">
        No Ground Truth
      </span>
    );
  }
  if (result.passed) {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold border bg-emerald-500/15 text-emerald-300 border-emerald-500/30">
        <CheckCircle2 className="w-3 h-3" />
        PASS
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold border bg-rose-500/15 text-rose-300 border-rose-500/30">
      <XCircle className="w-3 h-3" />
      FAIL
    </span>
  );
}

export function MemoryArenaPage() {
  const healthQuery = useQuery({ queryKey: ["health"], queryFn: memoryApi.getHealth });
  const presetsQuery = useQuery({
    queryKey: ["arena-presets"],
    queryFn: () => memoryApi.listArenaPresets(),
  });

  const [selectedPresetId, setSelectedPresetId] = useState<string>("");
  const [statements, setStatements] = useState<ArenaStatementInput[]>([
    {
      text: "Project Atlas uses Flask with PostgreSQL.",
      source_type: "architecture_decision",
      source_name: "adr_001",
    },
    {
      text: "On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
      source_type: "commit",
      source_name: "commit_20261128",
    },
    {
      text: "I think Project Atlas now uses Node.js, but I'm not sure.",
      source_type: "chat",
      source_name: "slack_random",
    },
  ]);
  const [question, setQuestion] = useState("Does Project Atlas currently use Node.js?");
  const [referenceDate, setReferenceDate] = useState("2026-12-01T12:00:00Z");
  const [groundTruth, setGroundTruth] = useState<ArenaGroundTruth | null>(null);
  const [embeddingOverride, setEmbeddingOverride] = useState<"sentence_transformers" | "hash">();
  const embeddingBackend = embeddingOverride ?? (healthQuery.data?.embedding_backend === "hash" ? "hash" : "sentence_transformers");
  const [result, setResult] = useState<ArenaCompareResponse | null>(null);
  const [statementsExpanded, setStatementsExpanded] = useState(true);
  const resultsRef = useRef<HTMLDivElement>(null);

  const presets = presetsQuery.data ?? [];
  const selectedPreset = presets.find((preset) => preset.id === selectedPresetId);

  const applyPreset = (preset: ArenaPresetScenario) => {
    setSelectedPresetId(preset.id);
    setStatements(preset.statements);
    setQuestion(preset.question);
    setReferenceDate(preset.reference_date);
    setGroundTruth(preset.ground_truth);
    setStatementsExpanded(true);
  };

  useEffect(() => {
    if (presets.length > 0 && !selectedPresetId) {
      applyPreset(presets[0]);
    }
  }, [presets, selectedPresetId]);

  const compareMutation = useMutation({
    mutationFn: () =>
      memoryApi.compareArena({
        statements,
        question,
        as_of: selectedPreset?.as_of,
        context: selectedPreset?.context,
        reference_date: referenceDate || new Date().toISOString(),
        top_k: 4,
        embedding_backend: embeddingBackend,
        ground_truth: groundTruth,
      }),
    onSuccess: (data) => {
      setResult(data);
      setStatementsExpanded(false);
      setTimeout(() => {
        resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 60);
    },
  });

  const updateStatement = (idx: number, patch: Partial<ArenaStatementInput>) => {
    setSelectedPresetId("custom");
    setGroundTruth(null);
    setStatements((prev) => prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)));
  };

  const addStatement = () => {
    setSelectedPresetId("custom");
    setGroundTruth(null);
    setStatements((prev) => [
      ...prev,
      { text: "", source_type: "user_statement", source_name: `note_${prev.length + 1}` },
    ]);
  };

  const removeStatement = (idx: number) => {
    if (statements.length <= 1) return;
    setSelectedPresetId("custom");
    setGroundTruth(null);
    setStatements((prev) => prev.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-medium text-indigo-300">
            <Scale className="w-3.5 h-3.5" />
            <span>Fair Architecture Comparison</span>
          </div>
          <h1 className="text-xl font-semibold text-zinc-100 mt-0.5">
            Memory Arena: Vector RAG vs MemoryMesh
          </h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Identical input ordering, shared embeddings, equal top-k budget, and unedited outputs from both pipelines in an isolated sandbox.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={embeddingBackend}
            onChange={(e) =>
              setEmbeddingOverride(e.target.value as "sentence_transformers" | "hash")
            }
            className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
            aria-label="Embedding backend"
          >
            <option value="sentence_transformers">all-MiniLM-L6-v2</option>
            <option value="hash">Hash Embedder (Fast)</option>
          </select>

          <button
            type="button"
            onClick={() => compareMutation.mutate()}
            disabled={compareMutation.isPending || statements.some((s) => !s.text.trim()) || !question.trim()}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white"
          >
            {compareMutation.isPending ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Play className="w-3.5 h-3.5" />
            )}
            {compareMutation.isPending ? "Running Arena..." : "Run Side-by-Side Comparison"}
          </button>
        </div>
      </div>

      {/* Preset Scenarios */}
      {presets.length > 0 && (
        <div className="space-y-2">
          <div className="text-[11px] uppercase tracking-wider text-zinc-500 font-medium">
            Benchmark Comparison Scenarios
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-2.5">
            {presets.map((p) => {
              const active = selectedPresetId === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => applyPreset(p)}
                  className={`text-left p-3 rounded-xl border transition-colors space-y-1 ${
                    active
                      ? "bg-indigo-500/10 border-indigo-500/50 text-zinc-100"
                      : "bg-zinc-900/60 border-zinc-800 hover:border-zinc-700 text-zinc-300"
                  }`}
                >
                  <div className="text-[10px] font-mono uppercase text-indigo-300">
                    {p.category.replace(/_/g, " ")}
                  </div>
                  <div className="text-xs font-semibold leading-snug">{p.title}</div>
                  <p className="text-[11px] text-zinc-400 line-clamp-2">{p.description}</p>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Scenario Inputs (Collapsible after run so results remain primary focus) */}
      <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="space-y-0.5">
            <h2 className="text-sm font-semibold text-zinc-100">
              Scenario Setup · {statements.length} Identical Statements
            </h2>
            {!statementsExpanded && (
              <p className="text-xs text-zinc-300 truncate max-w-2xl">
                Question: <span className="font-medium text-indigo-200">{question}</span>
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {statementsExpanded && (
              <button
                type="button"
                onClick={addStatement}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Statement
              </button>
            )}
            <button
              type="button"
              onClick={() => setStatementsExpanded((v) => !v)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700"
            >
              {statementsExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              {statementsExpanded ? "Collapse Inputs" : `Edit Statements (${statements.length})`}
            </button>
          </div>
        </div>

        {statementsExpanded && (
          <>
            <div className="space-y-2">
              {statements.map((stmt, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-1 lg:grid-cols-12 gap-2 items-center p-2.5 rounded-lg bg-zinc-950/70 border border-zinc-800 text-xs"
                >
                  <span className="lg:col-span-1 font-mono text-zinc-400 text-center">#{idx + 1}</span>
                  <input
                    type="text"
                    value={stmt.text}
                    onChange={(e) => updateStatement(idx, { text: e.target.value })}
                    placeholder="Enter factual or conflicting statement..."
                    className="lg:col-span-6 px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-100"
                  />
                  <select
                    value={stmt.source_type}
                    onChange={(e) => updateStatement(idx, { source_type: e.target.value as SourceType })}
                    className="lg:col-span-3 px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-200"
                  >
                    <option value="official_doc">official_doc</option>
                    <option value="architecture_decision">architecture_decision</option>
                    <option value="commit">commit</option>
                    <option value="ticket">ticket</option>
                    <option value="user_statement">user_statement</option>
                    <option value="chat">chat</option>
                    <option value="manual">manual</option>
                    <option value="unverified_rumor">unverified_rumor</option>
                  </select>
                  <div className="lg:col-span-2 flex items-center gap-1.5">
                    <input
                      type="text"
                      value={stmt.source_name}
                      onChange={(e) => updateStatement(idx, { source_name: e.target.value })}
                      className="w-full px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-300 font-mono"
                      placeholder="source_name"
                    />
                    <button
                      type="button"
                      onClick={() => removeStatement(idx)}
                      disabled={statements.length <= 1}
                      className="p-1.5 text-zinc-400 hover:text-rose-400 disabled:opacity-30"
                      title="Remove statement"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 text-xs pt-1">
              <div className="lg:col-span-9">
                <label className="block text-zinc-300 mb-1">User Question</label>
                <input
                  type="text"
                  value={question}
                  onChange={(e) => {
                    setQuestion(e.target.value);
                    setSelectedPresetId("custom");
                    setGroundTruth(null);
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm text-zinc-100"
                />
              </div>
              <div className="lg:col-span-3">
                <label className="block text-zinc-300 mb-1">Reference Timestamp (UTC)</label>
                <input
                  type="text"
                  value={referenceDate}
                  onChange={(e) => {
                    setReferenceDate(e.target.value);
                    setSelectedPresetId("custom");
                    setGroundTruth(null);
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 font-mono text-zinc-200"
                />
              </div>
            </div>
          </>
        )}
      </div>

      {compareMutation.isPending && (
        <div className="p-4 rounded-xl border border-indigo-500/40 bg-indigo-500/10 flex items-center gap-3 text-xs text-indigo-200">
          <RefreshCw className="w-4 h-4 animate-spin shrink-0" />
          <span>
            Running identical chronological ingestion and retrieval across Conventional Vector RAG and MemoryMesh
            (isolated ephemeral DB, <span className="font-mono">{embeddingBackend}</span>)...
          </span>
        </div>
      )}

      {compareMutation.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Arena error:{" "}
          {compareMutation.error instanceof Error ? compareMutation.error.message : "Request failed"}
        </div>
      )}

      {/* Results Side-by-Side */}
      {result && (
        <div ref={resultsRef} className="space-y-5 scroll-mt-4">
          {/* Fairness & Ground-Truth Reference Bar */}
          <div className="p-4 rounded-xl bg-zinc-900/70 border border-zinc-800 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 font-semibold text-zinc-100">
                <GitCompare className="w-4 h-4 text-indigo-400" />
                Observed Comparison Outcomes ({result.statements_count} statements · top-{result.top_k} · {result.embedding_model})
              </div>
              <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-zinc-200">
                <span className="inline-flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5 text-zinc-400" />
                  Vector RAG Total: {result.baseline_rag.total_latency_ms} ms
                </span>
                <span className="inline-flex items-center gap-1 text-indigo-300">
                  <Clock className="w-3.5 h-3.5" />
                  MemoryMesh Total: {result.memory_mesh.total_latency_ms} ms
                </span>
              </div>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-zinc-300">
              {result.fairness_notes.map((n, i) => (
                <span key={i}>• {n}</span>
              ))}
            </div>
            {groundTruth?.notes && (
              <div className="pt-2 border-t border-zinc-800/80 text-xs text-sky-200">
                <span className="font-semibold text-sky-300">Expected Ground Truth Reference: </span>
                {groundTruth.notes}
              </div>
            )}
          </div>

          {/* Side-by-Side System Columns */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            {/* Column 1: Conventional Vector RAG */}
            <section className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-zinc-800">
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-zinc-400 font-semibold">
                    Baseline Architecture
                  </div>
                  <h2 className="text-base font-semibold text-zinc-100">
                    Conventional Vector RAG (Append-Only)
                  </h2>
                </div>
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200 font-mono text-[11px]">
                    {result.baseline_rag.generation_mode}
                  </span>
                  <CorrectnessBadge result={result.baseline_rag.correctness} />
                </div>
              </div>

              <div className="p-4 rounded-lg bg-zinc-950/75 border border-zinc-800 space-y-1.5">
                <div className="text-[11px] uppercase tracking-wider text-zinc-400 font-semibold">
                  Observed System Answer
                </div>
                <p className="text-base text-zinc-100 leading-relaxed">{result.baseline_rag.answer}</p>
              </div>

              {result.baseline_rag.correctness.evaluated && (
                <div className="p-3 rounded-lg bg-zinc-950/50 border border-zinc-800 text-xs font-mono space-y-1 text-zinc-300">
                  <div>
                    Criteria check · matched: [{result.baseline_rag.correctness.contains_matched.join(", ")}] · missing: [
                    {result.baseline_rag.correctness.contains_missing.join(", ")}]
                  </div>
                  {result.baseline_rag.correctness.forbidden_found.length > 0 && (
                    <div className="text-rose-300">
                      stale/forbidden terms leaked: [
                      {result.baseline_rag.correctness.forbidden_found.join(", ")}]
                    </div>
                  )}
                </div>
              )}

              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                  Top-{result.baseline_rag.retrieved_chunks.length} Retrieved Chunks (Cosine Only)
                </h3>
                <div className="space-y-2">
                  {result.baseline_rag.retrieved_chunks.map((ch) => (
                    <div
                      key={ch.chunk_index}
                      className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                        <span className="text-zinc-200">
                          Chunk #{ch.chunk_index} · {ch.source_name} ({ch.source_type})
                        </span>
                        <span className="text-sky-300">sim={ch.similarity_score.toFixed(3)}</span>
                      </div>
                      <p className="text-zinc-200 italic">&ldquo;{ch.text}&rdquo;</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 pt-1 text-center font-mono text-xs">
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">Ingest</div>
                  <div className="text-zinc-200">{result.baseline_rag.ingest_latency_ms} ms</div>
                </div>
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">Retrieval + QA</div>
                  <div className="text-zinc-200">{result.baseline_rag.query_latency_ms} ms</div>
                </div>
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">End-to-End Total</div>
                  <div className="text-zinc-100 font-semibold">{result.baseline_rag.total_latency_ms} ms</div>
                </div>
              </div>
            </section>

            {/* Column 2: MemoryMesh */}
            <section className="p-5 rounded-xl bg-zinc-900/60 border border-indigo-500/30 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-zinc-800">
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-indigo-300 font-semibold">
                    Conflict-Aware Architecture
                  </div>
                  <h2 className="text-base font-semibold text-zinc-100">MemoryMesh</h2>
                </div>
                <div className="flex items-center gap-2">
                  <AnswerStatusBadge status={result.memory_mesh.qa_response.status} />
                  <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200 font-mono text-[11px]">
                    {result.memory_mesh.llm_provider_used}
                  </span>
                  <CorrectnessBadge result={result.memory_mesh.correctness} />
                </div>
              </div>

              <div className="p-4 rounded-lg bg-zinc-950/75 border border-zinc-800 space-y-1.5">
                <div className="text-[11px] uppercase tracking-wider text-indigo-300 font-semibold">
                  Observed Grounded Answer
                </div>
                <p className="text-base text-zinc-100 leading-relaxed">
                  {result.memory_mesh.qa_response.answer}
                </p>
              </div>

              {result.memory_mesh.correctness.evaluated && (
                <div className="p-3 rounded-lg bg-zinc-950/50 border border-zinc-800 text-xs font-mono space-y-1 text-zinc-300">
                  <div>
                    Criteria check · matched: [{result.memory_mesh.correctness.contains_matched.join(", ")}] · missing: [
                    {result.memory_mesh.correctness.contains_missing.join(", ")}]
                  </div>
                  {result.memory_mesh.correctness.forbidden_found.length > 0 && (
                    <div className="text-rose-300">
                      stale/forbidden terms leaked: [
                      {result.memory_mesh.correctness.forbidden_found.join(", ")}]
                    </div>
                  )}
                </div>
              )}

              {result.memory_mesh.qa_response.limitations.length > 0 && (
                <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 space-y-1">
                  {result.memory_mesh.qa_response.limitations.map((lim, i) => (
                    <div key={i}>• {lim}</div>
                  ))}
                </div>
              )}

              {/* Retrieved Evidence */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300 flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5" /> Retrieved Evidence (
                  {result.memory_mesh.qa_response.evidence.length})
                </h3>
                <div className="space-y-2">
                  {result.memory_mesh.qa_response.evidence.map((ev) => (
                    <div
                      key={ev.memory_id}
                      className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-zinc-100">
                          {ev.entity_display_name} · {ev.attribute} = {ev.value}
                        </span>
                        <MemoryStatusBadge status={ev.status} />
                      </div>
                      <div className="flex items-center justify-between text-[11px] font-mono text-zinc-300">
                        <span>{ev.context_key}</span>
                        <span>score={ev.retrieval_score.toFixed(3)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Conflict & Ingestion Decisions */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400" /> Conflict &amp; Ingestion Decision Trace
                </h3>
                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {result.memory_mesh.ingest_results.flatMap((ing) =>
                    ing.decisions.map((dec, idx) => (
                      <div
                        key={`${ing.source_id}-${idx}`}
                        className="p-2.5 rounded-lg bg-zinc-950/60 border border-zinc-800 text-xs space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5">
                            <ResolutionBadge resolution={dec.resolution} />
                            <ResolutionStateBadge state={dec.resolution_state} />
                          </div>
                          <span className="font-mono text-[11px] text-zinc-300">
                            {dec.claim.canonical_attribute}={dec.claim.raw_value}
                          </span>
                        </div>
                        <p className="text-zinc-300 text-xs">{dec.reasoning_summary}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 pt-1 text-center font-mono text-xs">
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">Ingest + Conflict</div>
                  <div className="text-zinc-200">{result.memory_mesh.ingest_latency_ms} ms</div>
                </div>
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">Retrieval + QA</div>
                  <div className="text-zinc-200">{result.memory_mesh.query_latency_ms} ms</div>
                </div>
                <div className="p-2 rounded bg-zinc-950/70 border border-zinc-800">
                  <div className="text-[10px] text-zinc-400">End-to-End Total</div>
                  <div className="text-indigo-200 font-semibold">{result.memory_mesh.total_latency_ms} ms</div>
                </div>
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}


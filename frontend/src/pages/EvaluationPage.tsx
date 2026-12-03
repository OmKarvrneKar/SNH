import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CheckCircle2, Info, Play, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { memoryApi } from "../services/api";
import { useTheme } from "../context/ThemeContext";
import { formatDateTime } from "../components/StatusBadges";
import type { FreshEvaluationReport } from "../types/memory";

function pct(val: number): string {
  return `${Math.round(val * 1000) / 10}%`;
}

type EvalTab = "fresh_fallback" | "fresh_gemini" | "advanced" | "dev";

export function EvaluationPage() {
  const { isDark } = useTheme();
  const queryClient = useQueryClient();
  const [activeSuite, setActiveSuite] = useState<EvalTab>("fresh_fallback");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "PASS" | "FAIL">("ALL");
  const [backendMode, setBackendMode] = useState<"sentence_transformers" | "hash">(
    "sentence_transformers"
  );
  const [llmMode, setLlmMode] = useState<"fallback" | "gemini">("fallback");

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => memoryApi.getHealth(),
  });
  const canRunSuites = healthQuery.data?.destructive_routes_enabled !== false;

  const freshFallbackQuery = useQuery({
    queryKey: ["evaluation-fresh-latest"],
    queryFn: () => memoryApi.getOriginalFreshEvaluation(),
    retry: 1,
  });

  const freshGeminiQuery = useQuery({
    queryKey: ["evaluation-fresh-gemini-latest"],
    queryFn: () => memoryApi.getOriginalFreshGeminiEvaluation(),
    retry: 1,
  });

  const advQuery = useQuery({
    queryKey: ["evaluation-advanced-latest"],
    queryFn: () => memoryApi.getLatestAdvancedEvaluation(),
    retry: 1,
  });

  const devQuery = useQuery({
    queryKey: ["evaluation-latest"],
    queryFn: () => memoryApi.getLatestEvaluation(),
    retry: 1,
  });

  const runAdvMutation = useMutation({
    mutationFn: () => memoryApi.runAdvancedEvaluation(backendMode, llmMode),
    onSuccess: (report) => {
      if (report.status !== "skipped_no_credentials") {
        queryClient.setQueryData(["evaluation-advanced-latest"], report);
      }
    },
  });

  const runDevMutation = useMutation({
    mutationFn: () => memoryApi.runEvaluation(backendMode),
    onSuccess: (report) => {
      queryClient.setQueryData(["evaluation-latest"], report);
    },
  });

  const advReport = advQuery.data;
  const devReport = devQuery.data;
  const freshReport: FreshEvaluationReport | undefined =
    activeSuite === "fresh_fallback" ? freshFallbackQuery.data : freshGeminiQuery.data;

  const freshChartData = freshReport
    ? [
        {
          name: "Answer Correctness",
          MemoryMesh: Math.round(freshReport.memory_mesh.answer_correctness * 100),
          VectorRAG: Math.round(freshReport.baseline_vector_rag.answer_correctness * 100),
        },
        {
          name: "Historical (Cat.)",
          MemoryMesh: Math.round(freshReport.memory_mesh.historical_accuracy * 100),
          VectorRAG: Math.round(freshReport.baseline_vector_rag.historical_accuracy * 100),
        },
        {
          name: "Conflict Disclosure",
          MemoryMesh: Math.round(freshReport.memory_mesh.conflict_disclosure * 100),
          VectorRAG: Math.round(freshReport.baseline_vector_rag.conflict_disclosure * 100),
        },
        {
          name: "Unsupported Reject",
          MemoryMesh: Math.round(freshReport.memory_mesh.unsupported_rejection * 100),
          VectorRAG: Math.round(freshReport.baseline_vector_rag.unsupported_rejection * 100),
        },
      ]
    : [];

  const advChartData = advReport
    ? [
        {
          name: "Overall",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.overall_pass_rate * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.overall_pass_rate * 100),
        },
        {
          name: "Current",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.current_state_accuracy * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.current_state_accuracy * 100),
        },
        {
          name: "Historical",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.historical_state_accuracy * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.historical_state_accuracy * 100),
        },
        {
          name: "Conflicts",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.conflict_handling_accuracy * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.conflict_handling_accuracy * 100),
        },
        {
          name: "Context",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.context_separation_accuracy * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.context_separation_accuracy * 100),
        },
        {
          name: "Unsupported",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.unsupported_answer_rate * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.unsupported_answer_rate * 100),
        },
        {
          name: "LongMemEval*",
          MemoryMesh: Math.round(advReport.memory_mesh.metrics.longmemeval_subset_accuracy * 100),
          VectorRAG: Math.round(advReport.baseline_vector_rag.metrics.longmemeval_subset_accuracy * 100),
        },
      ]
    : [];

  const devChartData = devReport
    ? [
        { name: "Pass Rate", value: Math.round(devReport.metrics.overall_pass_rate * 100) },
        { name: "Precision", value: Math.round(devReport.metrics.retrieval_precision * 100) },
        { name: "Recall", value: Math.round(devReport.metrics.retrieval_recall * 100) },
        { name: "Current", value: Math.round(devReport.metrics.current_state_accuracy * 100) },
        { name: "Historical", value: Math.round(devReport.metrics.historical_accuracy * 100) },
        { name: "Context", value: Math.round(devReport.metrics.context_separation_accuracy * 100) },
        { name: "Conflict", value: Math.round(devReport.metrics.conflict_disclosure_accuracy * 100) },
        { name: "Provenance", value: Math.round(devReport.metrics.provenance_accuracy * 100) },
        { name: "Rejection", value: Math.round(devReport.metrics.unsupported_rejection_rate * 100) },
      ]
    : [];

  const tooltipStyle = isDark
    ? {
        backgroundColor: "#18181b",
        borderColor: "#3f3f46",
        borderRadius: "8px",
        color: "#f4f4f5",
        fontSize: "12px",
      }
    : {
        backgroundColor: "#ffffff",
        borderColor: "#cbd5e1",
        borderRadius: "8px",
        color: "#0f172a",
        fontSize: "12px",
        boxShadow: "0 4px 12px rgba(15, 23, 42, 0.08)",
      };

  const filteredFreshCases = (freshReport?.results ?? []).filter((c) => {
    if (categoryFilter && c.category !== categoryFilter) return false;
    if (statusFilter === "PASS" && !c.mm_answer_correct) return false;
    if (statusFilter === "FAIL" && c.mm_answer_correct) return false;
    return true;
  });

  const filteredAdvCases = (advReport?.results ?? []).filter((c) => {
    if (categoryFilter && c.category !== categoryFilter) return false;
    if (statusFilter === "PASS" && !c.passed) return false;
    if (statusFilter === "FAIL" && c.passed) return false;
    return true;
  });

  const filteredDevCases = (devReport?.results ?? []).filter((c) => {
    if (categoryFilter && c.category !== categoryFilter) return false;
    if (statusFilter === "PASS" && !c.passed) return false;
    if (statusFilter === "FAIL" && c.passed) return false;
    return true;
  });

  const isRunning = activeSuite === "advanced" ? runAdvMutation.isPending : runDevMutation.isPending;

  return (
    <div className="space-y-6">
      <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Evaluation Lab</h1>
          <p className="text-xs text-zinc-300 mt-0.5">
            Preserved original untouched results, live Gemini comparisons, regression suite, and dev suite—explicitly separated and never fabricated.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="inline-flex flex-wrap rounded-lg border border-zinc-800 bg-zinc-900 p-0.5 gap-0.5">
            {(
              [
                { id: "fresh_fallback", label: "Untouched Fresh (28)" },
                { id: "fresh_gemini", label: "Untouched Gemini (9)" },
                { id: "advanced", label: "Regression Lab (72)" },
                { id: "dev", label: "Dev Suite (22)" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setActiveSuite(tab.id);
                  setCategoryFilter("");
                  setStatusFilter("ALL");
                }}
                className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                  activeSuite === tab.id ? "bg-indigo-600 text-white" : "text-zinc-300 hover:text-zinc-100"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {(activeSuite === "advanced" || activeSuite === "dev") && canRunSuites && (
            <>
              <select
                value={backendMode}
                onChange={(e) => setBackendMode(e.target.value as "sentence_transformers" | "hash")}
                className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
                aria-label="Embedding backend for evaluation run"
              >
                <option value="sentence_transformers">all-MiniLM-L6-v2</option>
                <option value="hash">Hash Embedder (Fast)</option>
              </select>

              {activeSuite === "advanced" && (
                <select
                  value={llmMode}
                  onChange={(e) => setLlmMode(e.target.value as "fallback" | "gemini")}
                  className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
                  aria-label="LLM mode for advanced evaluation"
                >
                  <option value="fallback">Deterministic (Fallback)</option>
                  <option value="gemini">Live Gemini</option>
                </select>
              )}

              <button
                onClick={() =>
                  activeSuite === "advanced" ? runAdvMutation.mutate() : runDevMutation.mutate()
                }
                disabled={isRunning}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white"
              >
                {isRunning ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                {isRunning ? "Running Benchmark..." : "Run Suite"}
              </button>
            </>
          )}
        </div>
      </div>

      {/* Latency Methodology Note */}
      <div className="p-3 rounded-lg bg-zinc-900/50 border border-zinc-800 text-[11px] text-zinc-300 flex flex-wrap items-center justify-between gap-2">
        <span>
          <strong>Latency Note:</strong> Suite tables below measure <em>per-query retrieval &amp; synthesis latency</em> (excluding initial ingestion), whereas <strong>Memory Arena</strong> reports both <em>Ingest</em> and <em>Query</em> latencies separately.
        </span>
        {!canRunSuites && (
          <span className="inline-flex items-center gap-1 text-emerald-300 font-medium">
            <ShieldCheck className="w-3.5 h-3.5" /> Read-Only Saved Reports (Public Safety Mode)
          </span>
        )}
      </div>

      {runAdvMutation.data?.status === "skipped_no_credentials" && (
        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
          {runAdvMutation.data.reason}
        </div>
      )}

      {/* FRESH UNTOUCHED (28-CASE FALLBACK OR 9-CASE LIVE GEMINI) */}
      {(activeSuite === "fresh_fallback" || activeSuite === "fresh_gemini") && (
        <>
          {(activeSuite === "fresh_fallback" ? freshFallbackQuery.isLoading : freshGeminiQuery.isLoading) && (
            <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
          )}

          {freshReport && (
            <>
              <div className="p-4 rounded-xl bg-zinc-900/70 border border-emerald-500/30 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-2 text-xs">
                <div className="flex items-start gap-2.5 text-zinc-200">
                  <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <div className="space-y-0.5">
                    <div>
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200 font-semibold mr-2">
                        ORIGINAL UNTOUCHED
                      </span>
                      <span className="font-mono text-zinc-100">{freshReport.dataset_version}</span> ·{" "}
                      <strong>{freshReport.dataset_size} cases</strong> ·{" "}
                      <span className="font-mono text-indigo-300">
                        {freshReport.gemini_model || freshReport.llm_mode} / {freshReport.embedding_model}
                      </span>
                    </div>
                    {freshReport.created_at && (
                      <div className="text-[11px] text-zinc-400">
                        Recorded: {formatDateTime(freshReport.created_at)} · Evaluated once with zero pre-tuning.
                      </div>
                    )}
                  </div>
                </div>
                <span className="font-mono text-zinc-200 shrink-0">
                  MemoryMesh: <strong className="text-emerald-300">{freshReport.memory_mesh.answer_correct_count}/{freshReport.dataset_size}</strong> · Vector RAG:{" "}
                  <strong className="text-amber-300">{freshReport.baseline_vector_rag.answer_correct_count}/{freshReport.dataset_size}</strong>
                </span>
              </div>

              {/* Separate Post-Fix Regression Callout (Clearly Labeled NOT Untouched) */}
              {freshReport.post_fix_regression && (
                <div className="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-xs text-indigo-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                  <div>
                    <strong className="text-indigo-300">Separate Post-Fix Regression Run (NOT Untouched):</strong>{" "}
                    After attribute gating and before-date fixes on the same frozen queries:{" "}
                    <span className="font-mono font-semibold">
                      {freshReport.post_fix_regression.memory_mesh.answer_correct_count}/
                      {freshReport.post_fix_regression.dataset_size} (
                      {pct(freshReport.post_fix_regression.memory_mesh.answer_correctness)})
                    </span>{" "}
                    factual pass · Lifecycle Status:{" "}
                    <span className="font-mono font-semibold">
                      {freshReport.post_fix_regression.memory_mesh.lifecycle_status_accuracy !== undefined
                        ? pct(freshReport.post_fix_regression.memory_mesh.lifecycle_status_accuracy)
                        : "N/A"}
                    </span>
                    {freshReport.post_fix_regression.memory_mesh.stale_answer_error_rate_applicable !== undefined && (
                      <>
                        {" "}· Stale Error (applicable):{" "}
                        <span className="font-mono">
                          {pct(freshReport.post_fix_regression.memory_mesh.stale_answer_error_rate_applicable)}
                        </span>
                      </>
                    )}
                  </div>
                  <span className="text-[11px] font-mono text-indigo-300 shrink-0">
                    {freshReport.post_fix_regression.created_at
                      ? formatDateTime(freshReport.post_fix_regression.created_at)
                      : "Post-fix"}
                  </span>
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                {[
                  { label: "MM Factual Pass", val: `${freshReport.memory_mesh.answer_correct_count}/${freshReport.dataset_size} (${pct(freshReport.memory_mesh.answer_correctness)})`, tone: "text-emerald-300" },
                  { label: "RAG Factual Pass", val: `${freshReport.baseline_vector_rag.answer_correct_count}/${freshReport.dataset_size} (${pct(freshReport.baseline_vector_rag.answer_correctness)})`, tone: "text-amber-300" },
                  { label: "MM Stale Error", val: pct(freshReport.memory_mesh.stale_answer_error_rate), tone: "text-emerald-300" },
                  { label: "RAG Stale Error", val: pct(freshReport.baseline_vector_rag.stale_answer_error_rate), tone: "text-rose-300" },
                  { label: "MM Lifecycle Match", val: freshReport.memory_mesh.lifecycle_status_accuracy !== undefined ? pct(freshReport.memory_mesh.lifecycle_status_accuracy) : "N/A", tone: "text-indigo-300" },
                  { label: "Evidence Accuracy", val: freshReport.memory_mesh.evidence_accuracy !== undefined ? pct(freshReport.memory_mesh.evidence_accuracy) : "N/A", tone: "text-sky-300" },
                  { label: "Historical (Cat.)", val: pct(freshReport.memory_mesh.historical_accuracy), tone: "text-zinc-100" },
                  { label: "Unsupported Reject", val: pct(freshReport.memory_mesh.unsupported_rejection), tone: "text-zinc-100" },
                  { label: "MM Query Avg / P95", val: `${freshReport.memory_mesh.avg_latency_ms} / ${freshReport.memory_mesh.p95_latency_ms} ms`, tone: "text-zinc-200" },
                  { label: "RAG Query Avg / P95", val: `${freshReport.baseline_vector_rag.avg_latency_ms} / ${freshReport.baseline_vector_rag.p95_latency_ms} ms`, tone: "text-zinc-300" },
                ].map((item) => (
                  <div key={item.label} className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-1">
                    <div className="text-[11px] text-zinc-400">{item.label}</div>
                    <div className={`text-sm sm:text-base font-semibold font-mono ${item.tone}`}>{item.val}</div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                <div className="xl:col-span-8 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
                  <h2 className="text-sm font-semibold text-zinc-100">
                    Original Untouched Comparison (%)
                  </h2>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={freshChartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#27272a" : "#e2e8f0"} />
                        <XAxis dataKey="name" tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <YAxis domain={[0, 100]} tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Legend wrapperStyle={{ fontSize: "12px" }} />
                        <Bar dataKey="MemoryMesh" fill={isDark ? "#6366f1" : "#4f46e5"} radius={[4, 4, 0, 0]} />
                        <Bar dataKey="VectorRAG" fill={isDark ? "#f59e0b" : "#d97706"} radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="xl:col-span-4 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3 text-xs">
                  <h2 className="text-sm font-semibold text-zinc-100">Category Breakdown &amp; Caveats</h2>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                    {Object.entries(freshReport.category_breakdown || {}).map(([cat, stat]) => (
                      <div key={cat} className="flex items-center justify-between font-mono text-[11px]">
                        <span className="text-zinc-300 truncate pr-2">{cat}</span>
                        <span>
                          <span className="text-emerald-300">
                            {stat.mm_answer_ok}/{stat.total}
                          </span>
                          <span className="text-zinc-500 mx-1">vs</span>
                          <span className="text-amber-300">
                            {stat.rag_answer_ok}/{stat.total}
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                  <div className="pt-2 border-t border-zinc-800 space-y-1 text-[11px] text-zinc-300">
                    <p>• Category-scoped Historical Accuracy above excludes out-of-order case f_ooo_2 (which originally failed before fixes).</p>
                    {(freshReport.limitations ?? []).map((lim, i) => (
                      <p key={i}>• {lim}</p>
                    ))}
                  </div>
                </div>
              </div>

              <div className="rounded-xl bg-zinc-900/60 border border-zinc-800 overflow-hidden">
                <div className="px-4 py-3 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-zinc-100">
                    Original Untouched Cases ({filteredFreshCases.length})
                  </h2>
                  <div className="flex items-center gap-2 text-xs">
                    <select
                      value={categoryFilter}
                      onChange={(e) => setCategoryFilter(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                    >
                      <option value="">All Categories</option>
                      {Object.keys(freshReport.category_breakdown || {}).map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <select
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value as "ALL" | "PASS" | "FAIL")}
                      className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                    >
                      <option value="ALL">All Results</option>
                      <option value="PASS">MM Passed</option>
                      <option value="FAIL">MM Failed</option>
                    </select>
                  </div>
                </div>
                <div className="divide-y divide-zinc-800/80 max-h-[600px] overflow-y-auto">
                  {filteredFreshCases.map((tc) => (
                    <div key={tc.id} className="p-4 space-y-2 text-xs hover:bg-zinc-900/80">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          {tc.mm_answer_correct ? (
                            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                          ) : (
                            <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
                          )}
                          <span className="font-semibold text-zinc-100">{tc.question}</span>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px]">
                          <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200">{tc.category}</span>
                          <span className={tc.rag_answer_correct ? "text-emerald-300" : "text-amber-300"}>
                            RAG: {tc.rag_answer_correct ? "PASS" : "FAIL"}
                          </span>
                          <span className="text-zinc-300">{tc.mm_latency_ms} ms</span>
                        </div>
                      </div>
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
                        <div className="p-2.5 rounded bg-zinc-950/60 border border-zinc-800">
                          <div className="text-[10px] uppercase text-indigo-300 font-semibold mb-0.5">
                            MemoryMesh ({tc.actual_status})
                          </div>
                          <p className="text-zinc-200">{tc.mm_answer}</p>
                        </div>
                        <div className="p-2.5 rounded bg-zinc-950/60 border border-zinc-800">
                          <div className="text-[10px] uppercase text-amber-300 font-semibold mb-0.5">
                            Vector RAG ({tc.rag_mode} · {tc.rag_latency_ms} ms)
                          </div>
                          <p className="text-zinc-300">{tc.rag_answer}</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </>
      )}

      {/* 72-CASE REGRESSION BENCHMARK VIEW */}
      {activeSuite === "advanced" && (
        <>
          {advQuery.isLoading && (
            <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
          )}

          {advQuery.isError && !advReport && (
            <div className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 text-xs text-zinc-300 flex items-center justify-between gap-3">
              <span>No advanced regression report found yet.</span>
              {canRunSuites && (
                <button
                  onClick={() => runAdvMutation.mutate()}
                  className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-medium shrink-0"
                >
                  Run Now
                </button>
              )}
            </div>
          )}

          {advReport && (
            <>
              <div className="p-3.5 rounded-xl bg-zinc-900/70 border border-zinc-800 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-zinc-200">
                  <Info className="w-4 h-4 text-sky-400 shrink-0" />
                  <span>
                    Advanced Regression Benchmark · <span className="font-mono text-zinc-100">{advReport.dataset_version}</span> ·{" "}
                    <strong className="text-zinc-100">{advReport.dataset_size} cases</strong> ·{" "}
                    <span className="font-mono text-indigo-300">
                      {advReport.embedding_backend} / {advReport.llm_mode}
                    </span>
                    {advReport.created_at && (
                      <span className="text-zinc-400 ml-2">· {formatDateTime(advReport.created_at)}</span>
                    )}
                  </span>
                </div>
                <span className="font-mono text-zinc-200">
                  MemoryMesh: <strong className="text-emerald-300">{advReport.memory_mesh.passed_count}/{advReport.dataset_size}</strong> · Vector RAG:{" "}
                  <strong className="text-amber-300">{advReport.baseline_vector_rag.passed_count}/{advReport.dataset_size}</strong>
                </span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {[
                  { label: "MemoryMesh Pass", val: pct(advReport.memory_mesh.metrics.overall_pass_rate), tone: "text-emerald-300" },
                  { label: "Vector RAG Pass", val: pct(advReport.baseline_vector_rag.metrics.overall_pass_rate), tone: "text-amber-300" },
                  { label: "MM Stale Error", val: pct(advReport.memory_mesh.metrics.stale_answer_error_rate), tone: "text-emerald-300" },
                  { label: "RAG Stale Error", val: pct(advReport.baseline_vector_rag.metrics.stale_answer_error_rate), tone: "text-rose-300" },
                  { label: "Evidence Accuracy", val: pct(advReport.memory_mesh.metrics.evidence_accuracy), tone: "text-indigo-300" },
                  { label: "Retrieval P / R", val: `${pct(advReport.memory_mesh.metrics.retrieval_precision)} / ${pct(advReport.memory_mesh.metrics.retrieval_recall)}`, tone: "text-sky-300" },
                  { label: "Current State", val: pct(advReport.memory_mesh.metrics.current_state_accuracy), tone: "text-zinc-100" },
                  { label: "Historical State", val: pct(advReport.memory_mesh.metrics.historical_state_accuracy), tone: "text-zinc-100" },
                  { label: "Conflict Handling", val: pct(advReport.memory_mesh.metrics.conflict_handling_accuracy), tone: "text-zinc-100" },
                  { label: "LongMemEval* Sub.", val: pct(advReport.memory_mesh.metrics.longmemeval_subset_accuracy), tone: "text-teal-300" },
                  { label: "MM Query Avg / P95", val: `${advReport.memory_mesh.metrics.avg_latency_ms} / ${advReport.memory_mesh.metrics.p95_latency_ms} ms`, tone: "text-zinc-200" },
                  { label: "RAG Query Avg / P95", val: `${advReport.baseline_vector_rag.metrics.avg_latency_ms} / ${advReport.baseline_vector_rag.metrics.p95_latency_ms} ms`, tone: "text-zinc-300" },
                ].map((item) => (
                  <div key={item.label} className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-1">
                    <div className="text-[11px] text-zinc-400">{item.label}</div>
                    <div className={`text-base font-semibold font-mono ${item.tone}`}>{item.val}</div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                <div className="xl:col-span-8 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
                  <h2 className="text-sm font-semibold text-zinc-100">
                    MemoryMesh vs Conventional Vector RAG Accuracy (%)
                  </h2>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={advChartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#27272a" : "#e2e8f0"} />
                        <XAxis dataKey="name" tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <YAxis domain={[0, 100]} tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Legend wrapperStyle={{ fontSize: "12px" }} />
                        <Bar dataKey="MemoryMesh" fill={isDark ? "#6366f1" : "#4f46e5"} radius={[4, 4, 0, 0]} />
                        <Bar dataKey="VectorRAG" fill={isDark ? "#f59e0b" : "#d97706"} radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="xl:col-span-4 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3 text-xs">
                  <h2 className="text-sm font-semibold text-zinc-100">Category Breakdown (MM vs RAG)</h2>
                  <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
                    {Object.entries(advReport.category_breakdown || {}).map(([cat, stat]) => (
                      <div key={cat} className="flex items-center justify-between font-mono text-[11px]">
                        <span className="text-zinc-300 truncate pr-2">{cat}</span>
                        <span>
                          <span className="text-emerald-300">
                            {stat.memory_mesh_passed}/{stat.total}
                          </span>
                          <span className="text-zinc-500 mx-1">vs</span>
                          <span className="text-amber-300">
                            {stat.baseline_rag_passed}/{stat.total}
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                  <div className="pt-2 border-t border-zinc-800 space-y-1 text-[11px] text-zinc-300">
                    {(advReport.limitations ?? []).map((lim, i) => (
                      <p key={i}>• {lim}</p>
                    ))}
                  </div>
                </div>
              </div>

              <div className="rounded-xl bg-zinc-900/60 border border-zinc-800 overflow-hidden">
                <div className="px-4 py-3 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-zinc-100">
                    Individual Regression Cases ({filteredAdvCases.length})
                  </h2>
                  <div className="flex items-center gap-2 text-xs">
                    <select
                      value={categoryFilter}
                      onChange={(e) => setCategoryFilter(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                    >
                      <option value="">All Categories</option>
                      {Object.keys(advReport.category_breakdown || {}).map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <select
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value as "ALL" | "PASS" | "FAIL")}
                      className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                    >
                      <option value="ALL">All Results</option>
                      <option value="PASS">MM Passed</option>
                      <option value="FAIL">MM Failed</option>
                    </select>
                  </div>
                </div>

                <div className="divide-y divide-zinc-800/80 max-h-[600px] overflow-y-auto">
                  {filteredAdvCases.map((tc) => (
                    <div key={tc.id} className="p-4 space-y-2 text-xs hover:bg-zinc-900/80">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          {tc.passed ? (
                            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                          ) : (
                            <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
                          )}
                          <span className="font-semibold text-zinc-100">{tc.question}</span>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px]">
                          <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200">{tc.category}</span>
                          <span className={tc.rag_passed ? "text-emerald-300" : "text-amber-300"}>
                            RAG: {tc.rag_passed ? "PASS" : "FAIL"}
                          </span>
                          <span className="text-zinc-300">{tc.latency_ms} ms</span>
                        </div>
                      </div>
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
                        <div className="p-2.5 rounded bg-zinc-950/60 border border-zinc-800">
                          <div className="text-[10px] uppercase text-indigo-300 font-semibold mb-0.5">
                            MemoryMesh ({tc.actual_status})
                          </div>
                          <p className="text-zinc-200">{tc.actual_answer}</p>
                        </div>
                        <div className="p-2.5 rounded bg-zinc-950/60 border border-zinc-800">
                          <div className="text-[10px] uppercase text-amber-300 font-semibold mb-0.5">
                            Vector RAG ({tc.rag_latency_ms} ms)
                          </div>
                          <p className="text-zinc-300">{tc.rag_answer}</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </>
      )}

      {/* CONTROLLED 22-CASE DEV SUITE VIEW */}
      {activeSuite === "dev" && (
        <>
          {devQuery.isError && !devReport && (
            <div className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 text-xs text-zinc-300 flex items-center justify-between gap-3">
              <span>No saved evaluation report found yet.</span>
              {canRunSuites && (
                <button
                  onClick={() => runDevMutation.mutate()}
                  className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-medium shrink-0"
                >
                  Run Now
                </button>
              )}
            </div>
          )}

          {devQuery.isLoading && (
            <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
          )}

          {devReport && (
            <>
              <div className="p-3.5 rounded-xl bg-zinc-900/70 border border-zinc-800 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-zinc-200">
                  <Info className="w-4 h-4 text-sky-400 shrink-0" />
                  <span>
                    Controlled Dev Benchmark · Dataset{" "}
                    <span className="font-mono text-zinc-100">{devReport.dataset_version}</span> ·{" "}
                    <strong className="text-zinc-100">{devReport.dataset_size} test cases</strong> · Embedder:{" "}
                    <span className="font-mono text-indigo-300">
                      {devReport.embedding_backend || devReport.provider_name || "sentence_transformers"}
                    </span>
                    {devReport.created_at && (
                      <span className="text-zinc-400 ml-2">· {formatDateTime(devReport.created_at)}</span>
                    )}
                  </span>
                </div>
                <span className="font-mono text-zinc-200">
                  {devReport.passed_count}/{devReport.dataset_size} passed · avg {devReport.metrics.avg_latency_ms} ms
                </span>
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                <div className="xl:col-span-8 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
                  <h2 className="text-sm font-semibold text-zinc-100">Accuracy &amp; Retrieval Metrics (%)</h2>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={devChartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#27272a" : "#e2e8f0"} />
                        <XAxis dataKey="name" tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <YAxis domain={[0, 100]} tick={{ fill: isDark ? "#d4d4d8" : "#475569", fontSize: 11 }} />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="value" fill={isDark ? "#6366f1" : "#4f46e5"} radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="xl:col-span-4 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3 text-xs">
                  <h2 className="text-sm font-semibold text-zinc-100">Benchmark Scope &amp; Limitations</h2>
                  <div className="space-y-1.5 text-zinc-300">
                    {(devReport.limitations ?? []).map((lim, i) => (
                      <p key={i}>• {lim}</p>
                    ))}
                  </div>
                </div>
              </div>

              <div className="rounded-xl bg-zinc-900/60 border border-zinc-800 overflow-hidden">
                <div className="px-4 py-3 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-zinc-100">
                    Individual Test Cases ({filteredDevCases.length})
                  </h2>
                </div>
                <div className="divide-y divide-zinc-800/80">
                  {filteredDevCases.map((tc) => (
                    <div key={tc.id} className="p-4 space-y-2 text-xs hover:bg-zinc-900/80">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          {tc.passed ? (
                            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                          ) : (
                            <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
                          )}
                          <span className="font-semibold text-zinc-100">{tc.question}</span>
                        </div>
                        <span className="font-mono text-[11px] text-zinc-300">{tc.latency_ms} ms</span>
                      </div>
                      <p className="text-zinc-200 leading-relaxed">{tc.actual_answer}</p>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CheckCircle2, Info, Play, RefreshCw, XCircle } from "lucide-react";
import { memoryApi } from "../services/api";
import { useTheme } from "../context/ThemeContext";

function pct(val: number): string {
  return `${Math.round(val * 1000) / 10}%`;
}

export function EvaluationPage() {
  const { isDark } = useTheme();
  const queryClient = useQueryClient();
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "PASS" | "FAIL">("ALL");
  const [backendMode, setBackendMode] = useState<"sentence_transformers" | "hash">(
    "sentence_transformers"
  );

  const evalQuery = useQuery({
    queryKey: ["evaluation-latest"],
    queryFn: () => memoryApi.getLatestEvaluation(),
    retry: 1,
  });

  const runMutation = useMutation({
    mutationFn: () => memoryApi.runEvaluation(backendMode),
    onSuccess: (report) => {
      queryClient.setQueryData(["evaluation-latest"], report);
    },
  });

  const report = evalQuery.data;

  const accuracyChartData = report
    ? [
        { name: "Pass Rate", value: Math.round(report.metrics.overall_pass_rate * 100) },
        { name: "Precision", value: Math.round(report.metrics.retrieval_precision * 100) },
        { name: "Recall", value: Math.round(report.metrics.retrieval_recall * 100) },
        { name: "Current", value: Math.round(report.metrics.current_state_accuracy * 100) },
        { name: "Historical", value: Math.round(report.metrics.historical_accuracy * 100) },
        { name: "Context", value: Math.round(report.metrics.context_separation_accuracy * 100) },
        { name: "Conflict", value: Math.round(report.metrics.conflict_disclosure_accuracy * 100) },
        { name: "Provenance", value: Math.round(report.metrics.provenance_accuracy * 100) },
        { name: "Rejection", value: Math.round(report.metrics.unsupported_rejection_rate * 100) },
      ]
    : [];

  const filteredCases = (report?.results ?? []).filter((c) => {
    if (categoryFilter && c.category !== categoryFilter) return false;
    if (statusFilter === "PASS" && !c.passed) return false;
    if (statusFilter === "FAIL" && c.passed) return false;
    return true;
  });

  const categories = report ? Object.keys(report.category_breakdown || {}) : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Evaluation Dashboard</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Measured retrieval &amp; grounded-QA metrics from a controlled benchmark dataset—never fabricated.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={backendMode}
            onChange={(e) =>
              setBackendMode(e.target.value as "sentence_transformers" | "hash")
            }
            className="px-2.5 py-2 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-200"
            aria-label="Embedding backend for evaluation run"
          >
            <option value="sentence_transformers">all-MiniLM-L6-v2</option>
            <option value="hash">Hash Embedder (Fast)</option>
          </select>

          <button
            onClick={() => runMutation.mutate()}
            disabled={runMutation.isPending}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white"
          >
            {runMutation.isPending ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Play className="w-3.5 h-3.5" />
            )}
            {runMutation.isPending ? "Running Benchmark..." : "Run Evaluation Suite"}
          </button>
        </div>
      </div>

      {evalQuery.isError && !report && (
        <div className="p-5 rounded-xl bg-zinc-900/60 border border-zinc-800 text-xs text-zinc-300 flex items-center justify-between gap-3">
          <span>No saved evaluation report found yet. Click &ldquo;Run Evaluation Suite&rdquo; to execute the benchmark.</span>
          <button
            onClick={() => runMutation.mutate()}
            className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-medium shrink-0"
          >
            Run Now
          </button>
        </div>
      )}

      {evalQuery.isLoading && (
        <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
      )}

      {report && (
        <>
          {/* Controlled Benchmark Notice */}
          <div className="p-3.5 rounded-xl bg-zinc-900/70 border border-zinc-800 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 text-zinc-300">
              <Info className="w-4 h-4 text-sky-400 shrink-0" />
              <span>
                Controlled Benchmark · Dataset <span className="font-mono text-zinc-100">{report.dataset_version}</span> ·{" "}
                <strong className="text-zinc-100">{report.dataset_size} test cases</strong> · Embedder:{" "}
                <span className="font-mono text-indigo-300">
                  {report.embedding_backend || report.provider_name || "sentence_transformers"}
                </span>
              </span>
            </div>
            <span className="font-mono text-zinc-400">
              {report.passed_count}/{report.dataset_size} passed
            </span>
          </div>

          {/* Metrics Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            {[
              { label: "Pass Rate", val: pct(report.metrics.overall_pass_rate), tone: "text-emerald-300" },
              { label: "Retrieval Precision", val: pct(report.metrics.retrieval_precision), tone: "text-sky-300" },
              { label: "Retrieval Recall", val: pct(report.metrics.retrieval_recall), tone: "text-sky-300" },
              { label: "Current State", val: pct(report.metrics.current_state_accuracy), tone: "text-zinc-100" },
              { label: "Historical", val: pct(report.metrics.historical_accuracy), tone: "text-zinc-100" },
              { label: "Context Separation", val: pct(report.metrics.context_separation_accuracy), tone: "text-teal-300" },
              { label: "Conflict Disclosure", val: pct(report.metrics.conflict_disclosure_accuracy), tone: "text-amber-300" },
              { label: "Provenance", val: pct(report.metrics.provenance_accuracy), tone: "text-indigo-300" },
              { label: "Unsupported Rej.", val: pct(report.metrics.unsupported_rejection_rate), tone: "text-zinc-100" },
              { label: "Avg Latency", val: `${report.metrics.avg_latency_ms} ms`, tone: "text-zinc-200" },
              { label: "p95 Latency", val: `${report.metrics.p95_latency_ms} ms`, tone: "text-zinc-200" },
              { label: "Test Cases", val: String(report.dataset_size), tone: "text-zinc-100" },
            ].map((item) => (
              <div
                key={item.label}
                className="p-3.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-1"
              >
                <div className="text-[11px] text-zinc-400">{item.label}</div>
                <div className={`text-lg font-semibold font-mono ${item.tone}`}>{item.val}</div>
              </div>
            ))}
          </div>

          {/* Chart & Limitations */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <div className="xl:col-span-8 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
              <h2 className="text-sm font-semibold text-zinc-100">Accuracy &amp; Retrieval Metrics (%)</h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={accuracyChartData} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#27272a" : "#e2e8f0"} />
                    <XAxis dataKey="name" tick={{ fill: isDark ? "#a1a1aa" : "#475569", fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fill: isDark ? "#a1a1aa" : "#475569", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={
                        isDark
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
                            }
                      }
                    />
                    <Bar dataKey="value" fill={isDark ? "#6366f1" : "#4f46e5"} radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="xl:col-span-4 p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3 text-xs">
              <h2 className="text-sm font-semibold text-zinc-100">Benchmark Scope &amp; Limitations</h2>
              <div className="space-y-1.5 text-zinc-400">
                {(report.limitations ?? []).map((lim, i) => (
                  <p key={i}>• {lim}</p>
                ))}
              </div>
              <div className="pt-2 border-t border-zinc-800 space-y-1.5">
                <div className="font-medium text-zinc-300">Category Breakdown</div>
                {Object.entries(report.category_breakdown || {}).map(([cat, stat]) => (
                  <div key={cat} className="flex items-center justify-between font-mono text-[11px]">
                    <span className="text-zinc-400">{cat}</span>
                    <span className="text-emerald-300">
                      {stat.passed}/{stat.total}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Individual Cases Table */}
          <div className="rounded-xl bg-zinc-900/60 border border-zinc-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-zinc-100">
                Individual Test Cases ({filteredCases.length})
              </h2>
              <div className="flex items-center gap-2 text-xs">
                <select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200"
                >
                  <option value="">All Categories</option>
                  {categories.map((cat) => (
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
                  <option value="PASS">Passed Only</option>
                  <option value="FAIL">Failed Only</option>
                </select>
              </div>
            </div>

            <div className="divide-y divide-zinc-800/80">
              {filteredCases.map((tc) => (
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
                      <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-300">
                        {tc.category}
                      </span>
                      <span className="text-zinc-400">{tc.latency_ms} ms</span>
                    </div>
                  </div>

                  <p className="text-zinc-300 leading-relaxed">{tc.actual_answer}</p>

                  <div className="flex flex-wrap gap-4 text-[11px] text-zinc-500 font-mono">
                    <span>
                      status: expected={tc.expected_status} / actual={tc.actual_status}
                    </span>
                    <span>
                      evidence: expected=[{tc.expected_evidence.join(", ")}] / retrieved=[
                      {tc.retrieved_evidence.join(", ")}]
                    </span>
                    <span>
                      P={pct(tc.precision)} R={pct(tc.recall)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}


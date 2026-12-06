import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Database,
  GitBranch,
  History,
  Layers,
  MessageSquareText,
  Network,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { memoryApi } from "../services/api";
import {
  ConfidenceMeter,
  MemoryStatusBadge,
  ResolutionBadge,
  ResolutionStateBadge,
  formatDateTime,
  formatValidityWindow,
} from "../components/StatusBadges";

interface DashboardPageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function DashboardPage({ onSelectMemory }: DashboardPageProps) {
  const queryClient = useQueryClient();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => memoryApi.getHealth(),
  });

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => memoryApi.getDashboardSummary(),
  });

  const memoriesQuery = useQuery({
    queryKey: ["memories", "dashboard-preview"],
    queryFn: () => memoryApi.listMemories({ sort: "newest" }),
  });

  const freshEvalQuery = useQuery({
    queryKey: ["evaluation-fresh-latest"],
    queryFn: () => memoryApi.getOriginalFreshEvaluation(),
    retry: false,
  });

  const freshGeminiQuery = useQuery({
    queryKey: ["evaluation-fresh-gemini-latest"],
    queryFn: () => memoryApi.getOriginalFreshGeminiEvaluation(),
    retry: false,
  });

  const advEvalQuery = useQuery({
    queryKey: ["evaluation-advanced-latest"],
    queryFn: () => memoryApi.getLatestAdvancedEvaluation(),
    retry: false,
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    queryClient.invalidateQueries({ queryKey: ["memories"] });
    queryClient.invalidateQueries({ queryKey: ["conflicts"] });
    queryClient.invalidateQueries({ queryKey: ["graph"] });
    queryClient.invalidateQueries({ queryKey: ["timeline"] });
  };

  const resetDemoMutation = useMutation({
    mutationFn: () => memoryApi.resetDemoDataset(),
    onSuccess: invalidateAll,
  });

  const summary = summaryQuery.data;
  const memories = memoriesQuery.data ?? [];
  const health = healthQuery.data;

  const canResetDb = health?.destructive_routes_enabled === true;
  const canIngest = health?.mutations_enabled === true;
  const judgeDemo = health?.environment === "judge-demo";

  const freshFallback = freshEvalQuery.data;
  const freshGemini = freshGeminiQuery.data;
  const advReg = advEvalQuery.data;

  const kpis = [
    { label: "Total Memories", value: summary?.total_memories ?? 0, icon: Database, tone: "text-zinc-100" },
    { label: "Active Memories", value: summary?.active_memories ?? 0, icon: Layers, tone: "text-emerald-300" },
    { label: "Historical", value: summary?.historical_memories ?? 0, icon: History, tone: "text-zinc-300" },
    { label: "Open Conflicts", value: summary?.open_conflicts ?? 0, icon: AlertTriangle, tone: "text-amber-300" },
    { label: "Disputed Claims", value: summary?.disputed_memories ?? 0, icon: ShieldAlert, tone: "text-rose-300" },
    { label: "Sources", value: summary?.sources_count ?? 0, icon: Sparkles, tone: "text-sky-300" },
  ];

  const timelineStrip = [...memories]
    .sort((a, b) => {
      const da = a.valid_from || a.valid_to || a.recorded_at;
      const db = b.valid_from || b.valid_to || b.recorded_at;
      return da.localeCompare(db);
    })
    .slice(0, 6);

  return (
    <div className="space-y-6">
      {/* Hero / Value Proposition Header */}
      <div className="p-5 rounded-xl bg-zinc-900/70 border border-zinc-800 flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4">
        <div className="space-y-2 max-w-3xl">
          <div className="inline-flex flex-wrap items-center gap-2 text-xs font-medium text-indigo-300">
            <span>MemoryMesh Intelligence Console</span>
            <span className="text-zinc-500">·</span>
            <span className="text-zinc-300">SNH-AI-03</span>
            {judgeDemo && (
              <span className="px-2 py-0.5 rounded bg-zinc-800 border border-zinc-700 text-[11px] text-zinc-300">
                Isolated Project Atlas demo
              </span>
            )}
          </div>
          <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-zinc-100">
            Conflict-aware memory for AI agents
          </h1>
          <p className="text-sm text-zinc-300 leading-relaxed">
            See what changed, when it was valid, which sources support it, and what needs review.
          </p>
          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Link
              to="/arena"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition-colors"
            >
              <Scale className="w-3.5 h-3.5" />
              Open Memory Arena
            </Link>
            <Link
              to="/impact"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 border border-amber-500/30 transition-colors"
            >
              <Network className="w-3.5 h-3.5" />
              Open Impact Analysis
            </Link>
            <Link
              to="/ask"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium bg-zinc-800 hover:bg-zinc-700 text-zinc-100 border border-zinc-700 transition-colors"
            >
              <MessageSquareText className="w-3.5 h-3.5" />
              Ask MemoryMesh
            </Link>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {canResetDb && (
            <button
              onClick={() => {
                if (
                  (summary?.total_memories ?? 0) === 0 ||
                  window.confirm("Clear all existing memories, sources, and conflicts in the database?")
                ) {
                  resetDemoMutation.mutate();
                }
              }}
              disabled={resetDemoMutation.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-zinc-200 border border-zinc-700 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Reset DB
            </button>
          )}
          {health?.public_demo_mode && (
            <div className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs bg-emerald-500/10 border border-emerald-500/30 text-emerald-200">
              <ShieldCheck className="w-3.5 h-3.5" />
              Public Read-Only Protection Active
            </div>
          )}
        </div>
      </div>

      {judgeDemo && (
        <section aria-labelledby="judge-walkthrough" className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-4 space-y-3">
          <h2 id="judge-walkthrough" className="text-sm font-semibold text-zinc-100">Project Atlas walkthrough</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { label: "Current framework", path: `/ask?${new URLSearchParams({ question: "What framework does Project Atlas currently use?" })}`, detail: "Find FastAPI and open its source citation." },
              { label: "Historical answer", path: `/ask?${new URLSearchParams({ question: "What framework did Atlas use before November 28, 2026?" })}`, detail: "Find Flask before the migration." },
              { label: "Billing conflict", path: "/conflicts", detail: "Compare the evidence for Sanic and Tornado." },
              { label: "Dependency impact", path: "/impact", detail: "See why the Render deployment needs review." },
              { label: "Knowledge Replay", path: "/ask?replay=atlas", detail: "Compare what Atlas knew before and after a late migration update." },
            ].map(({ label, path, detail }) => (
              <Link key={label} to={path} className="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 hover:border-indigo-400 focus-visible:outline focus-visible:outline-indigo-400">
                <span className="flex items-center justify-between gap-2 text-xs font-semibold text-indigo-200">
                  {label}<ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                </span>
                <span className="mt-1 block text-xs text-zinc-300">{detail}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {summaryQuery.isError && (
        <div className="p-3.5 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Backend error:{" "}
          {summaryQuery.error instanceof Error
            ? summaryQuery.error.message
            : "Unable to communicate with API"}
        </div>
      )}

      {/* Measured Benchmark Highlights (Directly Loaded from Saved Reports) */}
      {(freshFallback || freshGemini || advReg) && (
        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
              <BarChart3 className="w-4 h-4 text-indigo-400" />
              Validated Benchmark Highlights (Measured vs Fair Vector RAG)
            </div>
            <Link to="/evaluation" className="text-xs text-indigo-300 hover:underline inline-flex items-center gap-1">
              Inspect All 4 Evaluation Suites <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {freshFallback && (
              <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-1">
                <div className="text-[11px] text-zinc-400">
                  Original Untouched · {freshFallback.dataset_size} cases · {freshFallback.llm_mode} / {freshFallback.embedding_model}
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-lg font-bold font-mono text-emerald-300">
                    {Math.round(freshFallback.memory_mesh.answer_correctness * 1000) / 10}%
                  </span>
                  <span className="text-zinc-400">
                    vs <span className="font-mono text-amber-300">{Math.round(freshFallback.baseline_vector_rag.answer_correctness * 1000) / 10}%</span> Vector RAG
                  </span>
                </div>
                <div className="text-[11px] text-zinc-400">
                  Stale error: <span className="text-emerald-300 font-mono">{Math.round(freshFallback.memory_mesh.stale_answer_error_rate * 1000) / 10}%</span> vs{" "}
                  <span className="text-rose-300 font-mono">{Math.round(freshFallback.baseline_vector_rag.stale_answer_error_rate * 1000) / 10}%</span>
                </div>
              </div>
            )}

            {freshGemini && (
              <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-1">
                <div className="text-[11px] text-zinc-400">
                  Original Untouched · {freshGemini.dataset_size} cases · {freshGemini.gemini_model || freshGemini.llm_mode} / {freshGemini.embedding_model}
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-lg font-bold font-mono text-emerald-300">
                    {Math.round(freshGemini.memory_mesh.answer_correctness * 1000) / 10}%
                  </span>
                  <span className="text-zinc-400">
                    vs <span className="font-mono text-amber-300">{Math.round(freshGemini.baseline_vector_rag.answer_correctness * 1000) / 10}%</span> Gemini RAG
                  </span>
                </div>
                <div className="text-[11px] text-zinc-400">
                  Stale error: <span className="text-emerald-300 font-mono">{Math.round(freshGemini.memory_mesh.stale_answer_error_rate * 1000) / 10}%</span> vs{" "}
                  <span className="text-rose-300 font-mono">{Math.round(freshGemini.baseline_vector_rag.stale_answer_error_rate * 1000) / 10}%</span>
                </div>
              </div>
            )}

            {advReg && (
              <div className="p-3.5 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-1">
                <div className="text-[11px] text-zinc-400">
                  Regression Lab ({advReg.dataset_version}) · {advReg.dataset_size} cases · {advReg.llm_mode}
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-lg font-bold font-mono text-emerald-300">
                    {advReg.memory_mesh.passed_count}/{advReg.dataset_size}
                  </span>
                  <span className="text-zinc-400">
                    vs <span className="font-mono text-amber-300">{advReg.baseline_vector_rag.passed_count}/{advReg.dataset_size}</span> Vector RAG
                  </span>
                </div>
                <div className="text-[11px] text-zinc-400">
                  Retrieval P/R:{" "}
                  <span className="text-sky-300 font-mono">
                    {Math.round(advReg.memory_mesh.metrics.retrieval_precision * 1000) / 10}% /{" "}
                    {Math.round(advReg.memory_mesh.metrics.retrieval_recall * 1000) / 10}%
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between text-xs text-zinc-300">
                <span>{kpi.label}</span>
                <Icon className="w-4 h-4 text-zinc-400" />
              </div>
              <div className={`text-2xl font-semibold font-mono mt-2 ${kpi.tone}`}>
                {summaryQuery.isLoading ? "—" : kpi.value}
              </div>
            </div>
          );
        })}
      </div>

      {/* Compact Knowledge Evolution Visualization */}
      {timelineStrip.length > 0 && (
        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
              <GitBranch className="w-4 h-4 text-emerald-400" />
              Live Knowledge Evolution &amp; Conflict State
            </div>
            <Link to="/timeline" className="text-xs text-indigo-300 hover:underline inline-flex items-center gap-1">
              Full Bi-Temporal Timeline <ArrowRight className="w-3 h-3" />
            </Link>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-2.5">
            {timelineStrip.map((mem) => (
              <button
                key={mem.id}
                type="button"
                onClick={() => onSelectMemory(mem.id)}
                className="text-left p-3 rounded-lg bg-zinc-950/70 hover:bg-zinc-950 border border-zinc-800 hover:border-indigo-500/40 transition-colors space-y-1.5"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <MemoryStatusBadge status={mem.status} />
                  <span className="font-mono text-[11px] text-zinc-400">
                    {Math.round(mem.confidence * 100)}%
                  </span>
                </div>
                <div className="text-sm font-semibold text-zinc-100 truncate">{mem.value}</div>
                <div className="text-[11px] text-zinc-400 truncate">
                  {mem.attribute} · <span className="font-mono">{mem.context_key}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Empty State Prompt when DB has no memories */}
      {!summaryQuery.isLoading && (summary?.total_memories ?? 0) === 0 && (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center space-y-3">
          <h2 className="text-base font-medium text-zinc-200">No memories stored yet</h2>
          <p className="text-xs text-zinc-300 max-w-md mx-auto">
            {canIngest ? "Ingest a source to start building memory." : "Explore an isolated comparison in Memory Arena."}
          </p>
          <div className="flex justify-center gap-3 pt-1">
            {canIngest && <Link
              to="/ingest"
              className="px-3.5 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white"
            >
              Ingest Knowledge
            </Link>}
            <Link
              to="/arena"
              className={`px-3.5 py-2 rounded-lg text-xs font-medium ${canIngest ? "bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700" : "bg-indigo-600 hover:bg-indigo-500 text-white"}`}
            >
              Open Memory Arena
            </Link>
          </div>
        </div>
      )}

      {/* Main Split: Recent Activity Feed & Current Memory Snapshot */}
      {(summary?.total_memories ?? 0) > 0 && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Recent Activity Feed */}
          <section className="xl:col-span-7 rounded-xl bg-zinc-900/60 border border-zinc-800 flex flex-col">
            <div className="px-4 py-3 border-b border-zinc-800 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-zinc-100">Recent Memory Decisions</h2>
              <Link
                to="/conflicts"
                className="text-xs text-indigo-300 hover:text-indigo-200 inline-flex items-center gap-1"
              >
                Conflict Center <ArrowRight className="w-3 h-3" />
              </Link>
            </div>
            <div className="divide-y divide-zinc-800/80">
              {summary?.recent_activity.map((act) => (
                <div key={act.conflict_id} className="p-4 space-y-2 hover:bg-zinc-900/80 transition-colors">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <ResolutionBadge resolution={act.resolution} />
                      <ResolutionStateBadge state={act.resolution_state} />
                      <span className="text-xs font-medium text-zinc-200">
                        {act.entity || "Entity"} ·{" "}
                        <span className="font-mono text-zinc-300">{act.attribute || "fact"}</span>
                      </span>
                    </div>
                    <span className="text-[11px] text-zinc-400 font-mono">
                      {formatDateTime(act.created_at)}
                    </span>
                  </div>

                  <div className="text-xs text-zinc-200">
                    {act.existing_value && act.incoming_value ? (
                      <span>
                        <span className="text-zinc-300">{act.existing_value}</span>
                        <span className="mx-1.5 text-zinc-500">&rarr;</span>
                        <span className="text-zinc-100 font-medium">{act.incoming_value}</span>
                      </span>
                    ) : (
                      <span className="text-zinc-100 font-medium">{act.incoming_value}</span>
                    )}
                  </div>

                  <p className="text-xs text-zinc-300 leading-relaxed">{act.reasoning_summary}</p>
                </div>
              ))}
            </div>
          </section>

          {/* Stored Memories Snapshot + Quick Demo Flow */}
          <section className="xl:col-span-5 space-y-4">
            <div className="rounded-xl bg-zinc-900/60 border border-zinc-800">
              <div className="px-4 py-3 border-b border-zinc-800 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-zinc-100">Stored Knowledge Snapshot</h2>
                <Link
                  to="/memories"
                  className="text-xs text-indigo-300 hover:text-indigo-200 inline-flex items-center gap-1"
                >
                  Explore All <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
              <div className="divide-y divide-zinc-800/80 max-h-[420px] overflow-y-auto">
                {memories.slice(0, 10).map((mem) => (
                  <button
                    key={mem.id}
                    onClick={() => onSelectMemory(mem.id)}
                    className="w-full text-left p-3.5 hover:bg-zinc-900 transition-colors space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-zinc-100">
                        {mem.entity_display_name}{" "}
                        <span className="text-zinc-400 font-normal">/ {mem.attribute}</span>
                      </span>
                      <MemoryStatusBadge status={mem.status} />
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-indigo-200">{mem.value}</span>
                      <ConfidenceMeter value={mem.confidence} />
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-zinc-400">
                      <span className="font-mono">{mem.context_key}</span>
                      <span>{formatValidityWindow(mem.valid_from, mem.valid_to, mem.temporal_precision)}</span>
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Judge Guided Flow Card */}
            <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800 space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Judge Walkthrough Flow
              </h3>
              <ol className="text-xs text-zinc-200 space-y-1.5 list-decimal list-inside">
                <li>
                  <Link to="/arena" className="text-indigo-300 hover:underline">
                    Memory Arena
                  </Link>{" "}
                  — Fair side-by-side RAG vs MemoryMesh
                </li>
                <li>
                  <Link to="/ask" className="text-indigo-300 hover:underline">
                    Ask MemoryMesh
                  </Link>{" "}
                  — Current, historical, billing contradiction &amp; unsupported refusal
                </li>
                <li>
                  <Link to="/conflicts" className="text-indigo-300 hover:underline">
                    Conflict Center
                  </Link>{" "}
                  — Resolve Sanic vs Tornado &amp; hedged Node.js claims
                </li>
                <li>
                  <Link to="/impact" className="text-indigo-300 hover:underline">
                    Impact Analysis
                  </Link>{" "}
                  &amp;{" "}
                  <Link to="/graph" className="text-indigo-300 hover:underline">
                    Memory Graph
                  </Link>{" "}
                  — Non-mutating Litestar preview &amp; layered provenance
                </li>
                <li>
                  <Link to="/evaluation" className="text-indigo-300 hover:underline">
                    Evaluation Lab
                  </Link>{" "}
                  — Untouched 28-case, Live Gemini, 72-case &amp; 22-case benchmarks
                </li>
              </ol>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

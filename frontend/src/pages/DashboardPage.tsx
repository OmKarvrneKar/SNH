import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Database,
  History,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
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

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => memoryApi.getDashboardSummary(),
  });

  const memoriesQuery = useQuery({
    queryKey: ["memories", "dashboard-preview"],
    queryFn: () => memoryApi.listMemories({ sort: "newest" }),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    queryClient.invalidateQueries({ queryKey: ["memories"] });
    queryClient.invalidateQueries({ queryKey: ["conflicts"] });
    queryClient.invalidateQueries({ queryKey: ["graph"] });
    queryClient.invalidateQueries({ queryKey: ["timeline"] });
  };

  const loadDemoMutation = useMutation({
    mutationFn: (preserveExisting: boolean) => memoryApi.loadDemoDataset(preserveExisting),
    onSuccess: invalidateAll,
  });

  const resetDemoMutation = useMutation({
    mutationFn: () => memoryApi.resetDemoDataset(),
    onSuccess: invalidateAll,
  });

  const summary = summaryQuery.data;
  const memories = memoriesQuery.data ?? [];

  const kpis = [
    { label: "Total Memories", value: summary?.total_memories ?? 0, icon: Database, tone: "text-zinc-100" },
    { label: "Active Memories", value: summary?.active_memories ?? 0, icon: Layers, tone: "text-emerald-300" },
    { label: "Historical", value: summary?.historical_memories ?? 0, icon: History, tone: "text-zinc-300" },
    { label: "Open Conflicts", value: summary?.open_conflicts ?? 0, icon: AlertTriangle, tone: "text-amber-300" },
    { label: "Pending Review", value: summary?.pending_review ?? 0, icon: ShieldAlert, tone: "text-amber-300" },
    { label: "Sources", value: summary?.sources_count ?? 0, icon: Sparkles, tone: "text-sky-300" },
  ];

  return (
    <div className="space-y-6">
      {/* Hero / Value Proposition Header */}
      <div className="p-5 rounded-xl bg-zinc-900/70 border border-zinc-800 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div className="space-y-1.5 max-w-3xl">
          <div className="inline-flex items-center gap-2 text-xs font-medium text-indigo-300">
            <span>MemoryMesh Intelligence Console</span>
            <span className="text-zinc-600">·</span>
            <span className="text-zinc-400">SNH-AI-03</span>
          </div>
          <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-zinc-100">
            Conflict-Aware Long-Term AI Memory
          </h1>
          <p className="text-sm text-zinc-400">
            MemoryMesh doesn&apos;t simply remember what you said. It tracks what changed, what conflicts,
            when information was valid, and why it believes something.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={() => loadDemoMutation.mutate((summary?.total_memories ?? 0) > 0)}
            disabled={loadDemoMutation.isPending}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white transition-colors"
          >
            {loadDemoMutation.isPending ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Play className="w-3.5 h-3.5" />
            )}
            {(summary?.total_memories ?? 0) > 0
              ? "Seed Demo (Preserve Existing)"
              : "Load Project Atlas Demo"}
          </button>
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
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-zinc-800 hover:bg-zinc-700 disabled:opacity-60 text-zinc-200 border border-zinc-700 transition-colors"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Reset DB
          </button>
        </div>
      </div>

      {(loadDemoMutation.isError || summaryQuery.isError) && (
        <div className="p-3.5 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Backend error:{" "}
          {(loadDemoMutation.error || summaryQuery.error) instanceof Error
            ? (loadDemoMutation.error || summaryQuery.error)!.message
            : "Unable to communicate with API"}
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
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>{kpi.label}</span>
                <Icon className="w-4 h-4 text-zinc-500" />
              </div>
              <div className={`text-2xl font-semibold font-mono mt-2 ${kpi.tone}`}>
                {summaryQuery.isLoading ? "—" : kpi.value}
              </div>
            </div>
          );
        })}
      </div>

      {/* Empty State Prompt when DB has no memories */}
      {!summaryQuery.isLoading && (summary?.total_memories ?? 0) === 0 && (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center space-y-3">
          <h2 className="text-base font-medium text-zinc-200">No memories stored yet</h2>
          <p className="text-xs text-zinc-400 max-w-md mx-auto">
            Load the Project Atlas demo dataset (Flask &rarr; FastAPI migration, Django admin context,
            and hedged Node.js review claim) or ingest a new natural-language statement.
          </p>
          <div className="flex justify-center gap-3 pt-1">
            <button
              onClick={() => loadDemoMutation.mutate(false)}
              className="px-3.5 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white"
            >
              Load Project Atlas Demo
            </button>
            <Link
              to="/ingest"
              className="px-3.5 py-2 rounded-lg text-xs font-medium bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700"
            >
              Ingest Custom Fact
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
                className="text-xs text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1"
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
                        <span className="font-mono text-zinc-400">{act.attribute || "fact"}</span>
                      </span>
                    </div>
                    <span className="text-[11px] text-zinc-500 font-mono">
                      {formatDateTime(act.created_at)}
                    </span>
                  </div>

                  <div className="text-xs text-zinc-300">
                    {act.existing_value && act.incoming_value ? (
                      <span>
                        <span className="text-zinc-400">{act.existing_value}</span>
                        <span className="mx-1.5 text-zinc-600">&rarr;</span>
                        <span className="text-zinc-100 font-medium">{act.incoming_value}</span>
                      </span>
                    ) : (
                      <span className="text-zinc-100 font-medium">{act.incoming_value}</span>
                    )}
                  </div>

                  <p className="text-xs text-zinc-400 leading-relaxed">{act.reasoning_summary}</p>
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
                  className="text-xs text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1"
                >
                  Explore All <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
              <div className="divide-y divide-zinc-800/80 max-h-[420px] overflow-y-auto">
                {memories.slice(0, 8).map((mem) => (
                  <button
                    key={mem.id}
                    onClick={() => onSelectMemory(mem.id)}
                    className="w-full text-left p-3.5 hover:bg-zinc-900 transition-colors space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-zinc-100">
                        {mem.entity_display_name}{" "}
                        <span className="text-zinc-500 font-normal">/ {mem.attribute}</span>
                      </span>
                      <MemoryStatusBadge status={mem.status} />
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-indigo-200">{mem.value}</span>
                      <ConfidenceMeter value={mem.confidence} />
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-zinc-500">
                      <span className="font-mono">{mem.context_key}</span>
                      <span>{formatValidityWindow(mem.valid_from, mem.valid_to, mem.temporal_precision)}</span>
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Judge Guided Flow Card */}
            <div className="p-4 rounded-xl bg-zinc-900/50 border border-zinc-800 space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                2-Minute Walkthrough Flow
              </h3>
              <ol className="text-xs text-zinc-300 space-y-1.5 list-decimal list-inside">
                <li>
                  <Link to="/memories" className="text-indigo-300 hover:underline">
                    Inspect current &amp; historical facts
                  </Link>{" "}
                  (Flask historical, FastAPI current, Django admin context)
                </li>
                <li>
                  <Link to="/ingest" className="text-indigo-300 hover:underline">
                    Ingest a new or conflicting claim
                  </Link>{" "}
                  and view the 7-way decision breakdown
                </li>
                <li>
                  <Link to="/ask" className="text-indigo-300 hover:underline">
                    Ask MemoryMesh
                  </Link>{" "}
                  current, before-Nov-28, admin-context, and Node.js questions
                </li>
                <li>
                  <Link to="/timeline" className="text-indigo-300 hover:underline">
                    Explore Timeline
                  </Link>{" "}
                  &amp;{" "}
                  <Link to="/graph" className="text-indigo-300 hover:underline">
                    Memory Graph
                  </Link>
                </li>
                <li>
                  <Link to="/conflicts" className="text-indigo-300 hover:underline">
                    Resolve conflicts
                  </Link>{" "}
                  and inspect{" "}
                  <Link to="/impact" className="text-indigo-300 hover:underline">
                    Impact Analysis
                  </Link>
                </li>
                <li>
                  <Link to="/arena" className="text-indigo-300 hover:underline">
                    Compare Vector RAG vs MemoryMesh
                  </Link>{" "}
                  in Memory Arena
                </li>
              </ol>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}


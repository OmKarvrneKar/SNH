import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Calendar, FileText, Filter, RefreshCw, Search } from "lucide-react";
import { memoryApi } from "../services/api";
import type { MemoryStatus, VerificationStatus } from "../types/memory";
import {
  ConfidenceMeter,
  MemoryStatusBadge,
  VerificationBadge,
  formatValidityWindow,
} from "../components/StatusBadges";

interface MemoryExplorerPageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function MemoryExplorerPage({ onSelectMemory }: MemoryExplorerPageProps) {
  const [search, setSearch] = useState("");
  const [entity, setEntity] = useState("");
  const [status, setStatus] = useState<MemoryStatus | "">("");
  const [verification, setVerification] = useState<VerificationStatus | "">("");
  const [contextKey, setContextKey] = useState("");
  const [asOfDate, setAsOfDate] = useState("");
  const [sort, setSort] = useState("newest");

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => memoryApi.getDashboardSummary(),
  });

  const memoriesQuery = useQuery({
    queryKey: ["memories", { search, entity, status, verification, contextKey, asOfDate, sort }],
    queryFn: () =>
      memoryApi.listMemories({
        q: search || undefined,
        entity: entity || undefined,
        status: status || undefined,
        verification_status: verification || undefined,
        context_key: contextKey || undefined,
        as_of: asOfDate ? `${asOfDate}T23:59:59Z` : undefined,
        sort,
      }),
  });

  const entities = summaryQuery.data?.entities ?? [];
  const contexts = summaryQuery.data?.contexts ?? [];
  const memories = memoriesQuery.data ?? [];

  const clearFilters = () => {
    setSearch("");
    setEntity("");
    setStatus("");
    setVerification("");
    setContextKey("");
    setAsOfDate("");
    setSort("newest");
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Memory Explorer</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Search structured facts, inspect temporal windows, and click any memory to trace full provenance.
          </p>
        </div>
        <button
          onClick={() => memoriesQuery.refetch()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300 self-start"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${memoriesQuery.isFetching ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Filter Toolbar */}
      <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-3">
        <div className="flex flex-col md:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-zinc-500 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search values, attributes, evidence text, or entities..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-indigo-500"
            />
          </div>
          <button
            onClick={clearFilters}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs bg-zinc-800 hover:bg-zinc-700 text-zinc-300 border border-zinc-700"
          >
            <Filter className="w-3.5 h-3.5" />
            Clear Filters
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 text-xs">
          <select
            value={entity}
            onChange={(e) => setEntity(e.target.value)}
            className="px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            aria-label="Filter by entity"
          >
            <option value="">All Entities</option>
            {entities.map((ent) => (
              <option key={ent.canonical_name} value={ent.canonical_name}>
                {ent.display_name}
              </option>
            ))}
          </select>

          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as MemoryStatus | "")}
            className="px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            aria-label="Filter by status"
          >
            <option value="">All Statuses</option>
            <option value="CURRENT">CURRENT</option>
            <option value="HISTORICAL">HISTORICAL</option>
            <option value="PENDING_REVIEW">PENDING_REVIEW</option>
            <option value="DISPUTED">DISPUTED</option>
            <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
            <option value="REJECTED">REJECTED</option>
          </select>

          <select
            value={verification}
            onChange={(e) => setVerification(e.target.value as VerificationStatus | "")}
            className="px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            aria-label="Filter by verification"
          >
            <option value="">All Verification</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="PROVISIONAL">PROVISIONAL</option>
            <option value="UNVERIFIED">UNVERIFIED</option>
            <option value="REFUTED">REFUTED</option>
          </select>

          <select
            value={contextKey}
            onChange={(e) => setContextKey(e.target.value)}
            className="px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            aria-label="Filter by context"
          >
            <option value="">All Contexts</option>
            {contexts.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <div className="relative">
            <Calendar className="w-3.5 h-3.5 text-zinc-500 absolute left-2.5 top-2.5 pointer-events-none" />
            <input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              title="Filter memories valid on date (as_of)"
              aria-label="Filter by valid date"
              className="w-full pl-8 pr-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            />
          </div>

          <select
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            className="px-2.5 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-200 focus:outline-none focus:border-indigo-500"
            aria-label="Sort memories"
          >
            <option value="newest">Sort: Newest</option>
            <option value="oldest">Sort: Oldest</option>
            <option value="confidence">Sort: Highest Confidence</option>
            <option value="relevance">Sort: Relevance</option>
          </select>
        </div>
      </div>

      {/* Results List */}
      {memoriesQuery.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Failed to load memories:{" "}
          {memoriesQuery.error instanceof Error ? memoriesQuery.error.message : "Unknown error"}
        </div>
      )}

      {memoriesQuery.isLoading ? (
        <div className="space-y-2.5 animate-pulse">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-24 rounded-xl bg-zinc-900/60 border border-zinc-800" />
          ))}
        </div>
      ) : memories.length === 0 ? (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center text-sm text-zinc-400">
          No memories match the selected filters.
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="text-xs text-zinc-500">{memories.length} memory record(s)</div>
          {memories.map((mem) => (
            <button
              key={mem.id}
              onClick={() => onSelectMemory(mem.id)}
              className="w-full text-left p-4 rounded-xl bg-zinc-900/60 hover:bg-zinc-900 border border-zinc-800 hover:border-zinc-700 transition-colors space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-zinc-300">{mem.entity_display_name}</span>
                  <span className="text-zinc-600">/</span>
                  <span className="font-mono text-xs text-indigo-300">{mem.attribute}</span>
                  <span className="text-zinc-600">&rarr;</span>
                  <span className="text-sm font-semibold text-zinc-100">{mem.value}</span>
                </div>
                <div className="flex items-center gap-2">
                  <MemoryStatusBadge status={mem.status} />
                  <VerificationBadge status={mem.verification_status} />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
                <div className="flex flex-wrap items-center gap-4">
                  <span className="font-mono text-zinc-400">context: {mem.context_key}</span>
                  <span>
                    validity: {formatValidityWindow(mem.valid_from, mem.valid_to, mem.temporal_precision)}
                  </span>
                  <span className="inline-flex items-center gap-1 text-zinc-400">
                    <FileText className="w-3.5 h-3.5" />
                    {mem.provenances.length} source(s)
                  </span>
                </div>
                <ConfidenceMeter value={mem.confidence} />
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}


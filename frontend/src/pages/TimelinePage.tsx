import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { memoryApi } from "../services/api";
import { TimelineView } from "../timeline/TimelineView";

interface TimelinePageProps {
  onSelectMemory: (memoryId: string) => void;
}

export function TimelinePage({ onSelectMemory }: TimelinePageProps) {
  const [entity, setEntity] = useState("");

  const timelineQuery = useQuery({
    queryKey: ["timeline", entity],
    queryFn: () => memoryApi.getTimeline(entity || undefined),
  });

  const entities = timelineQuery.data?.entities ?? [];
  const entries = timelineQuery.data?.entries ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Memory Timeline</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Track how knowledge evolves over time—historical periods, supersession migrations, coexisting contexts, and unverified claims.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            value={entity}
            onChange={(e) => setEntity(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-xs text-zinc-200"
            aria-label="Filter timeline by entity"
          >
            <option value="">All Entities</option>
            {entities.map((ent) => (
              <option key={ent.canonical_name} value={ent.canonical_name}>
                {ent.display_name}
              </option>
            ))}
          </select>

          <button
            onClick={() => timelineQuery.refetch()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${timelineQuery.isFetching ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {timelineQuery.isError && (
        <div className="p-4 rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-200 text-xs">
          Failed to load timeline:{" "}
          {timelineQuery.error instanceof Error ? timelineQuery.error.message : "Unknown error"}
        </div>
      )}

      {timelineQuery.isLoading ? (
        <div className="h-64 rounded-xl bg-zinc-900/50 border border-zinc-800 animate-pulse" />
      ) : entries.length === 0 ? (
        <div className="p-8 rounded-xl bg-zinc-900/40 border border-dashed border-zinc-800 text-center text-sm text-zinc-400">
          No timeline entries found. Load the Project Atlas demo or ingest facts first.
        </div>
      ) : (
        <TimelineView entries={entries} onSelectMemory={onSelectMemory} />
      )}
    </div>
  );
}


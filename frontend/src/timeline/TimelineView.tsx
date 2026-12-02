import { AlertTriangle, ArrowRight, Clock, FileText, GitCommitHorizontal } from "lucide-react";
import type { TimelineEntryOut } from "../types/memory";
import {
  ConfidenceMeter,
  MemoryStatusBadge,
  VerificationBadge,
  formatShortDate,
  formatValidityWindow,
} from "../components/StatusBadges";

interface TimelineViewProps {
  entries: TimelineEntryOut[];
  onSelectMemory: (memoryId: string) => void;
}

export function TimelineView({ entries, onSelectMemory }: TimelineViewProps) {
  const byId = new Map(entries.map((e) => [e.memory_id, e]));

  return (
    <div className="relative pl-6 sm:pl-8 space-y-4">
      <div className="absolute left-2.5 sm:left-3.5 top-2 bottom-2 w-px bg-zinc-800" />

      {entries.map((entry) => {
        const supersedes = entry.supersedes_memory_id
          ? byId.get(entry.supersedes_memory_id)
          : undefined;
        const supersededBy = entry.superseded_by_memory_id
          ? byId.get(entry.superseded_by_memory_id)
          : undefined;

        const dotColor =
          entry.status === "CURRENT"
            ? "bg-emerald-400 ring-emerald-500/30"
            : entry.status === "HISTORICAL"
            ? "bg-zinc-400 ring-zinc-600/30"
            : entry.status === "NEEDS_REVIEW"
            ? "bg-orange-400 ring-orange-500/30"
            : entry.status === "PENDING_REVIEW" || entry.status === "DISPUTED"
            ? "bg-amber-400 ring-amber-500/30"
            : "bg-rose-400 ring-rose-500/30";

        const dateLabel = entry.valid_from
          ? formatShortDate(entry.valid_from)
          : entry.valid_to
          ? `Ended ${formatShortDate(entry.valid_to)}`
          : "Date Unknown";

        return (
          <div key={entry.memory_id} className="relative">
            <span
              className={`absolute -left-[22px] sm:-left-[24px] top-4 w-3 h-3 rounded-full ring-4 ${dotColor}`}
            />

            <button
              type="button"
              onClick={() => onSelectMemory(entry.memory_id)}
              className="w-full text-left p-4 rounded-xl bg-zinc-900/60 hover:bg-zinc-900 border border-zinc-800 hover:border-zinc-700 transition-colors space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-zinc-950 border border-zinc-800 font-mono text-xs text-indigo-300">
                    <Clock className="w-3 h-3" />
                    {dateLabel}
                  </span>
                  <span className="text-xs text-zinc-400">{entry.entity_display_name}</span>
                  <span className="text-zinc-600">/</span>
                  <span className="font-mono text-xs text-zinc-300">{entry.attribute}</span>
                </div>

                <div className="flex items-center gap-2">
                  <MemoryStatusBadge status={entry.status} />
                  <VerificationBadge status={entry.verification_status} />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  {supersedes && (
                    <span className="inline-flex items-center gap-1 text-xs text-zinc-400">
                      <GitCommitHorizontal className="w-3.5 h-3.5 text-indigo-400" />
                      <span>{supersedes.value}</span>
                      <ArrowRight className="w-3 h-3 text-zinc-600" />
                    </span>
                  )}
                  <span className="text-base font-semibold text-zinc-100">{entry.value}</span>
                  {supersededBy && (
                    <span className="text-xs text-zinc-500">
                      (replaced by {supersededBy.value})
                    </span>
                  )}
                </div>
                <ConfidenceMeter value={entry.confidence} />
              </div>

              <p className="text-xs text-zinc-300 italic">&ldquo;{entry.evidence_text}&rdquo;</p>

              <div className="flex flex-wrap items-center justify-between gap-3 text-[11px] text-zinc-500 pt-1">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-mono">context: {entry.context_key}</span>
                  <span>
                    interval: {formatValidityWindow(entry.valid_from, entry.valid_to, entry.temporal_precision)}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  {entry.conflict_ids.length > 0 && (
                    <span className="inline-flex items-center gap-1 text-amber-300">
                      <AlertTriangle className="w-3 h-3" />
                      {entry.conflict_ids.length} conflict log(s)
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1">
                    <FileText className="w-3 h-3" />
                    {entry.sources_count} source(s)
                  </span>
                </div>
              </div>
            </button>
          </div>
        );
      })}
    </div>
  );
}


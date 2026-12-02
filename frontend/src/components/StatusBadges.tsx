import type {
  AnswerStatus,
  MemoryStatus,
  ResolutionCategory,
  ResolutionState,
  TemporalPrecision,
  VerificationStatus,
} from "../types/memory";

const MEMORY_STATUS_STYLES: Record<MemoryStatus, string> = {
  CURRENT:
    "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30",
  HISTORICAL:
    "bg-slate-100 text-slate-700 border-slate-300 dark:bg-zinc-700/40 dark:text-zinc-300 dark:border-zinc-600/40",
  PENDING_REVIEW:
    "bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  DISPUTED:
    "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
  NEEDS_REVIEW:
    "bg-orange-50 text-orange-800 border-orange-300 dark:bg-orange-500/15 dark:text-orange-300 dark:border-orange-500/30",
  REJECTED:
    "bg-red-50 text-red-700 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-700/40",
};

const VERIFICATION_STYLES: Record<VerificationStatus, string> = {
  CONFIRMED:
    "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-500/30",
  PROVISIONAL:
    "bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30",
  UNVERIFIED:
    "bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  REFUTED:
    "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
};

const RESOLUTION_STYLES: Record<ResolutionCategory, string> = {
  INSERT:
    "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30",
  DUPLICATE_MERGE:
    "bg-cyan-50 text-cyan-800 border-cyan-200 dark:bg-cyan-500/15 dark:text-cyan-300 dark:border-cyan-500/30",
  SUPERSEDE:
    "bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30",
  COEXIST:
    "bg-teal-50 text-teal-800 border-teal-200 dark:bg-teal-500/15 dark:text-teal-300 dark:border-teal-500/30",
  CONTRADICT:
    "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
  REJECT:
    "bg-red-50 text-red-700 border-red-200 dark:bg-red-500/15 dark:text-red-300 dark:border-red-500/30",
  REVIEW:
    "bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
};

const RESOLUTION_STATE_STYLES: Record<ResolutionState, string> = {
  AUTO_RESOLVED:
    "bg-slate-100 text-slate-700 border-slate-300 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700",
  OPEN:
    "bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  HUMAN_APPROVED:
    "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30",
  HUMAN_REJECTED:
    "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
};

const ANSWER_STATUS_STYLES: Record<AnswerStatus, string> = {
  SUPPORTED:
    "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30",
  UNCERTAIN:
    "bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  CONFLICTING:
    "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
  AMBIGUOUS_CONTEXT:
    "bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30",
  NOT_FOUND:
    "bg-slate-100 text-slate-700 border-slate-300 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700",
};

export function MemoryStatusBadge({ status }: { status: MemoryStatus }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${
        MEMORY_STATUS_STYLES[status] || "bg-zinc-800 text-zinc-300 border-zinc-700"
      }`}
    >
      {status}
    </span>
  );
}

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${
        VERIFICATION_STYLES[status] || "bg-zinc-800 text-zinc-300 border-zinc-700"
      }`}
    >
      {status}
    </span>
  );
}

export function ResolutionBadge({ resolution }: { resolution: ResolutionCategory }) {
  const label = resolution === "DUPLICATE_MERGE" ? "MERGE" : resolution;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold tracking-wide border ${
        RESOLUTION_STYLES[resolution] || "bg-zinc-800 text-zinc-300 border-zinc-700"
      }`}
    >
      {label}
    </span>
  );
}

export function ResolutionStateBadge({ state }: { state: ResolutionState }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${
        RESOLUTION_STATE_STYLES[state] || "bg-zinc-800 text-zinc-300 border-zinc-700"
      }`}
    >
      {state}
    </span>
  );
}

export function AnswerStatusBadge({ status }: { status: AnswerStatus }) {
  const label =
    status === "NOT_FOUND"
      ? "UNSUPPORTED"
      : status === "AMBIGUOUS_CONTEXT"
      ? "AMBIGUOUS"
      : status === "CONFLICTING"
      ? "CONFLICTED"
      : status;
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded text-xs font-semibold tracking-wide border ${
        ANSWER_STATUS_STYLES[status] || "bg-zinc-800 text-zinc-300 border-zinc-700"
      }`}
    >
      {label}
    </span>
  );
}

export function ConfidenceMeter({ value }: { value: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  const barColor =
    pct >= 75
      ? "bg-emerald-500 dark:bg-emerald-400"
      : pct >= 50
      ? "bg-amber-500 dark:bg-amber-400"
      : "bg-rose-500 dark:bg-rose-400";
  return (
    <div className="inline-flex items-center gap-2">
      <div className="w-16 h-1.5 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden">
        <div className={`h-full ${barColor}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-mono text-xs text-slate-700 dark:text-zinc-300">{pct}%</span>
    </div>
  );
}

function parseUtcDate(iso?: string | null): Date | null {
  if (!iso) return null;
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`;
  const d = new Date(normalized);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatShortDate(iso?: string | null): string {
  if (!iso) return "Unknown";
  const d = parseUtcDate(iso);
  if (!d) return iso;
  return d.toISOString().slice(0, 10);
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return "Unknown";
  const d = parseUtcDate(iso);
  if (!d) return iso;
  return d.toISOString().replace("T", " ").slice(0, 16) + " UTC";
}

export function formatValidityWindow(
  validFrom?: string | null,
  validTo?: string | null,
  precision?: TemporalPrecision
): string {
  const fromStr = validFrom ? formatShortDate(validFrom) : "Unknown start";
  const toStr = validTo ? formatShortDate(validTo) : "Present";
  if (!validFrom && !validTo) {
    return precision === "UNKNOWN" ? "Unknown dates (ongoing)" : "Ongoing";
  }
  return `${fromStr} → ${toStr}`;
}


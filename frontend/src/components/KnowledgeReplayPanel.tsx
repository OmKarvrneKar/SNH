import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { memoryApi } from "../services/api";
import type { KnowledgeReplayRequest, KnowledgeReplayResponse } from "../types/memory";
import { AnswerStatusBadge, MemoryStatusBadge, formatDateTime } from "./StatusBadges";

const atlasScope = { entity: "project_atlas", attribute: "backend_framework", context_key: "scope:default" };
const fieldStyle = "w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-1.5 text-zinc-100";

export function KnowledgeReplayPanel({ openByDefault }: { openByDefault: boolean }) {
  const [open, setOpen] = useState(openByDefault);
  const [input, setInput] = useState<KnowledgeReplayRequest>(() => {
    const now = new Date().toISOString().slice(0, -1);
    return { ...atlasScope, entity: "", valid_at: now, known_at: now };
  });
  const [results, setResults] = useState<KnowledgeReplayResponse[]>([]);
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: memoryApi.getHealth, enabled: open });
  const { data: summary } = useQuery({ queryKey: ["dashboard-summary"], queryFn: memoryApi.getDashboardSummary, enabled: open });
  const replay = useMutation({
    mutationFn: memoryApi.replayKnowledge,
    onSuccess: (result) => setResults((previous) => [...previous.slice(-1), result]),
  });

  function update(name: keyof KnowledgeReplayRequest, value: string) {
    setInput((previous) => ({ ...previous, [name]: value }));
  }

  function run(fields: KnowledgeReplayRequest) {
    replay.mutate({ ...fields, valid_at: `${fields.valid_at}Z`, known_at: `${fields.known_at}Z` });
  }

  function runAtlas(knownAt: string) {
    const fields = { ...atlasScope, valid_at: "2026-11-29T12:00", known_at: knownAt };
    setInput(fields);
    run(fields);
  }

  return (
    <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)} className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
      <summary className="cursor-pointer text-sm font-semibold text-zinc-100">Knowledge Replay</summary>
      {open && <div className="mt-3 space-y-3">
        <p className="text-xs text-zinc-300">Keep the fact date fixed and change the knowledge cutoff to see how a late update changed the answer.</p>
        {health?.environment === "judge-demo" && (
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={replay.isPending} onClick={() => runAtlas("2026-11-29T15:00")} className="rounded-lg border border-indigo-500/50 px-3 py-2 text-xs text-indigo-200 disabled:opacity-60">
              Atlas before late update
            </button>
            <button type="button" disabled={replay.isPending} onClick={() => runAtlas("2026-11-30T02:30")} className="rounded-lg border border-indigo-500/50 px-3 py-2 text-xs text-indigo-200 disabled:opacity-60">
              Atlas after late update
            </button>
          </div>
        )}
        <form onSubmit={(event) => { event.preventDefault(); run(input); }} className="grid gap-3 text-xs text-zinc-300 sm:grid-cols-2 lg:grid-cols-3">
          <label className="space-y-1">
            <span>Canonical entity</span>
            <input required list="replay-entities" className={fieldStyle} value={input.entity} onChange={(event) => update("entity", event.target.value)} placeholder="project_atlas" />
            <datalist id="replay-entities">
              {summary?.entities.map((entity) => <option key={entity.canonical_name} value={entity.canonical_name}>{entity.display_name}</option>)}
            </datalist>
          </label>
          <label className="space-y-1">
            <span>Attribute</span>
            <input required className={fieldStyle} value={input.attribute} onChange={(event) => update("attribute", event.target.value)} />
          </label>
          <label className="space-y-1">
            <span>Context key</span>
            <input required list="replay-contexts" className={fieldStyle} value={input.context_key} onChange={(event) => update("context_key", event.target.value)} />
            <datalist id="replay-contexts">
              {summary?.contexts.map((context) => <option key={context} value={context} />)}
            </datalist>
          </label>
          <label className="space-y-1">
            <span>Fact valid at (UTC)</span>
            <input required type="datetime-local" step="0.001" className={fieldStyle} value={input.valid_at} onChange={(event) => update("valid_at", event.target.value)} />
          </label>
          <label className="space-y-1">
            <span>Knowledge available at (UTC)</span>
            <input required type="datetime-local" step="0.001" className={fieldStyle} value={input.known_at} onChange={(event) => update("known_at", event.target.value)} />
          </label>
          <button type="submit" disabled={replay.isPending} className="self-end rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-60">
            {replay.isPending ? "Loading snapshot…" : "Replay knowledge"}
          </button>
        </form>
        {replay.isError && <p role="alert" className="text-xs text-rose-300">{replay.error.message}</p>}
        <div aria-live="polite" className="grid gap-3 md:grid-cols-2">
          {results.map((result, index) => (
            <article key={index} className="min-w-0 space-y-2 rounded-lg border border-zinc-700 bg-zinc-950 p-3 text-xs text-zinc-300">
              <div className="flex flex-wrap items-center gap-2">
                {result.status === "HISTORY_UNAVAILABLE" ? <span className="font-semibold text-amber-300">History unavailable</span> : <AnswerStatusBadge status={result.status} />}
                <span>{result.scope.entity} · {result.scope.attribute} · {result.scope.context_key}</span>
              </div>
              <p>Fact date {formatDateTime(result.scope.valid_at)} · Knowledge cutoff {formatDateTime(result.scope.known_at)}</p>
              {result.snapshot_at && <p>Snapshot captured {formatDateTime(result.snapshot_at)}</p>}
              {result.status === "HISTORY_UNAVAILABLE" && (
                <p>{result.coverage_started_at ? `Recorded history starts ${formatDateTime(result.coverage_started_at)}.` : "This database has no recorded replay coverage."}</p>
              )}
              {result.status === "NOT_FOUND" && <p>No claim matched this scope and date in the recorded state.</p>}
              {result.claims.map((claim) => (
                <div key={claim.memory_id} className="space-y-1 border-t border-zinc-800 pt-2">
                  <div className="flex items-center gap-2"><strong className="text-zinc-100">{claim.value}</strong><MemoryStatusBadge status={claim.status} /></div>
                  <p>{claim.source_name} · {claim.source_type}</p>
                  <p className="break-words">{claim.evidence_text}</p>
                  <p>Valid from {claim.valid_from ? formatDateTime(claim.valid_from) : "an unknown date"} · Valid until {claim.valid_to ? formatDateTime(claim.valid_to) : "open"}</p>
                </div>
              ))}
            </article>
          ))}
        </div>
      </div>}
    </details>
  );
}

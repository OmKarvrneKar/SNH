import type {
  AdvancedEvaluationReport,
  ArenaCompareRequest,
  ArenaCompareResponse,
  ArenaPresetScenario,
  ConflictDetailOut,
  ConflictRecordOut,
  ConflictResolveRequest,
  ConflictResolveResponse,
  DashboardSummaryOut,
  EvaluationReport,
  FreshEvaluationReport,
  GraphResponseOut,
  HealthResponse,
  ImpactAnalysisOut,
  ImpactPreviewRequest,
  IngestRequest,
  IngestResponse,
  KnowledgeReplayRequest,
  KnowledgeReplayResponse,
  MemoryDetailOut,
  MemoryOut,
  MemoryStatus,
  QueryRequest,
  QueryResponse,
  ResolutionCategory,
  ResolutionState,
  TimelineResponseOut,
  VerificationStatus,
} from "../types/memory";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function request<T>(path: string, init?: RequestInit, retries = 1): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  const maxAttempts = method === "GET" ? retries + 1 : 1;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      const response = await fetch(`${API_BASE_URL}${path}`, {
        headers: {
          "Content-Type": "application/json",
          ...(init?.headers || {}),
        },
        ...init,
      });

      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errJson = await response.json();
          if (typeof errJson?.detail === "string") {
            detail = errJson.detail;
          } else if (Array.isArray(errJson?.detail)) {
            detail = errJson.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join("; ");
          }
        } catch {
          // ignore non-JSON errors
        }
        if (response.status >= 500 && attempt < maxAttempts) {
          await sleep(250 * attempt);
          continue;
        }
        throw new ApiError(response.status, detail);
      }

      return (await response.json()) as T;
    } catch (err) {
      if (err instanceof ApiError) {
        throw err;
      }
      if (attempt < maxAttempts) {
        await sleep(250 * attempt);
        continue;
      }
      throw new ApiError(0, err instanceof Error ? err.message : "Network error communicating with backend");
    }
  }

  throw new ApiError(0, "Request failed");
}

function buildQuery(params: Record<string, string | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      search.set(key, String(val));
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const memoryApi = {
  getHealth: () => request<HealthResponse>("/health"),

  getDashboardSummary: () => request<DashboardSummaryOut>("/dashboard/summary"),

  replayKnowledge: (input: KnowledgeReplayRequest) =>
    request<KnowledgeReplayResponse>("/knowledge/replay", {
      method: "POST",
      body: JSON.stringify(input),
    }),

  resetDemoDataset: () =>
    request<DashboardSummaryOut>("/demo/reset", {
      method: "POST",
    }),

  listMemories: (filters?: {
    q?: string;
    entity?: string;
    attribute?: string;
    context_key?: string;
    status?: MemoryStatus | "";
    verification_status?: VerificationStatus | "";
    as_of?: string;
    sort?: string;
  }) => {
    const qs = buildQuery({
      q: filters?.q,
      entity: filters?.entity,
      attribute: filters?.attribute,
      context_key: filters?.context_key,
      status: filters?.status,
      verification_status: filters?.verification_status,
      as_of: filters?.as_of,
      sort: filters?.sort,
    });
    return request<MemoryOut[]>(`/memories${qs}`);
  },

  getMemoryDetail: (memoryId: string) => request<MemoryDetailOut>(`/memories/${memoryId}/detail`),

  ingestMemory: (payload: IngestRequest) =>
    request<IngestResponse>("/memories/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listConflicts: (filters?: {
    resolution?: ResolutionCategory | "";
    resolution_state?: ResolutionState | "";
  }) => {
    const qs = buildQuery({
      resolution: filters?.resolution,
      resolution_state: filters?.resolution_state,
    });
    return request<ConflictRecordOut[]>(`/conflicts${qs}`);
  },

  getConflictDetail: (conflictId: string) =>
    request<ConflictDetailOut>(`/conflicts/${conflictId}`),

  resolveConflict: (conflictId: string, payload: ConflictResolveRequest) =>
    request<ConflictResolveResponse>(`/conflicts/${conflictId}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  queryMemories: (payload: QueryRequest) =>
    request<QueryResponse>("/query", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getGraph: (params?: { entity?: string; relation_type?: string; include_sources?: boolean }) => {
    const qs = buildQuery({
      entity: params?.entity,
      relation_type: params?.relation_type,
      include_sources: params?.include_sources,
    });
    return request<GraphResponseOut>(`/graph${qs}`);
  },

  getTimeline: (entity?: string) => {
    const qs = buildQuery({ entity });
    return request<TimelineResponseOut>(`/timeline${qs}`);
  },

  getLatestEvaluation: () => request<EvaluationReport>("/evaluations/latest"),

  runEvaluation: (embeddingBackend: "sentence_transformers" | "hash" = "sentence_transformers") =>
    request<EvaluationReport>(`/evaluations/run?embedding_backend=${embeddingBackend}`, {
      method: "POST",
    }),

  getLatestAdvancedEvaluation: () =>
    request<AdvancedEvaluationReport>("/evaluations/advanced/latest"),

  getOriginalFreshEvaluation: () =>
    request<FreshEvaluationReport>("/evaluations/fresh/latest"),

  getOriginalFreshGeminiEvaluation: () =>
    request<FreshEvaluationReport>("/evaluations/fresh-gemini/latest"),

  runAdvancedEvaluation: (
    embeddingBackend: "sentence_transformers" | "hash" = "sentence_transformers",
    llmMode: "fallback" | "gemini" = "fallback"
  ) =>
    request<AdvancedEvaluationReport>(
      `/evaluations/advanced/run?embedding_backend=${embeddingBackend}&llm_mode=${llmMode}`,
      {
        method: "POST",
      }
    ),

  listArenaPresets: () => request<ArenaPresetScenario[]>("/arena/presets"),

  compareArena: (payload: ArenaCompareRequest) =>
    request<ArenaCompareResponse>("/arena/compare", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getImpactAnalysis: (memoryId: string, maxHops = 4) =>
    request<ImpactAnalysisOut>(`/impact/${memoryId}?max_hops=${maxHops}`),

  previewImpact: (payload: ImpactPreviewRequest) =>
    request<ImpactAnalysisOut>("/impact/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};


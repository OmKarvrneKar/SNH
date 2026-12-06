export type MemoryStatus =
  | "CURRENT"
  | "HISTORICAL"
  | "PENDING_REVIEW"
  | "DISPUTED"
  | "NEEDS_REVIEW"
  | "REJECTED";

export type VerificationStatus = "CONFIRMED" | "PROVISIONAL" | "UNVERIFIED" | "REFUTED";

export type CertaintyLevel = "DEFINITE" | "PROBABLE" | "UNCERTAIN";

export type TemporalPrecision = "EXACT_DATE" | "APPROXIMATE" | "FUTURE" | "UNKNOWN";

export type ResolutionCategory =
  | "INSERT"
  | "DUPLICATE_MERGE"
  | "SUPERSEDE"
  | "COEXIST"
  | "CONTRADICT"
  | "REJECT"
  | "REVIEW";

export type ResolutionState = "AUTO_RESOLVED" | "OPEN" | "HUMAN_APPROVED" | "HUMAN_REJECTED";

export type SourceType =
  | "official_doc"
  | "architecture_decision"
  | "commit"
  | "ticket"
  | "user_statement"
  | "chat"
  | "manual"
  | "unverified_rumor";

export type AnswerStatus =
  | "SUPPORTED"
  | "UNCERTAIN"
  | "CONFLICTING"
  | "AMBIGUOUS_CONTEXT"
  | "NOT_FOUND";

export type ManualResolutionAction = "ACCEPT_INCOMING" | "REJECT_INCOMING" | "MARK_COEXIST";

export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  database: string;
  llm_provider: string;
  embedding_backend?: string;
  embedding_model: string;
  tables: string[];
  public_demo_mode?: boolean;
  destructive_routes_enabled?: boolean;
  mutations_enabled?: boolean;
  unauthenticated_source_trust_capped?: boolean;
}

export interface ProvenanceOut {
  id: string;
  source_id: string;
  source_type: SourceType;
  source_name: string;
  source_reference?: string | null;
  reliability_score: number;
  evidence_text: string;
  extraction_method: string;
  extraction_confidence: number;
  reported_at: string;
  recorded_at: string;
}

export interface MemoryOut {
  id: string;
  entity: string;
  entity_display_name: string;
  attribute: string;
  value: string;
  normalized_value: string;
  summary_text: string;
  context_key: string;
  context_json: Record<string, string>;
  valid_from?: string | null;
  valid_to?: string | null;
  temporal_precision: TemporalPrecision;
  recorded_at: string;
  status: MemoryStatus;
  verification_status: VerificationStatus;
  confidence: number;
  certainty_level: CertaintyLevel;
  evidence_text: string;
  extraction_method: string;
  provenances: ProvenanceOut[];
}

export interface RelationshipOut {
  id: string;
  source_memory_id: string;
  target_memory_id: string;
  relation_type: "SUPERSEDES" | "COEXISTS_WITH" | "CONFLICTS_WITH" | "SUPPORTS" | "DEPENDS_ON";
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface ConflictRecordOut {
  id: string;
  incoming_source_id: string;
  incoming_claim_json: Record<string, unknown>;
  existing_memory_id?: string | null;
  incoming_memory_id?: string | null;
  detected_relationship: string;
  resolution: ResolutionCategory;
  resolution_state: ResolutionState;
  reasoning_summary: string;
  rule_trace: string[];
  confidence: number;
  created_at: string;
  resolved_at?: string | null;
  resolved_by?: string | null;
}

export interface MemoryDetailOut {
  memory: MemoryOut;
  relationships: RelationshipOut[];
  related_memories: Record<string, MemoryOut>;
  conflicts: ConflictRecordOut[];
  history_chain: MemoryOut[];
}

export interface NormalizedClaim {
  raw_subject: string;
  raw_attribute: string;
  raw_value: string;
  raw_previous_value?: string | null;
  canonical_entity: string;
  display_entity: string;
  entity_type: string;
  canonical_attribute: string;
  canonical_value: string;
  previous_canonical_value?: string | null;
  context_key: string;
  context_json: Record<string, string>;
  valid_from_raw?: string | null;
  valid_to_raw?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
  temporal_precision: TemporalPrecision;
  is_transition: boolean;
  certainty_level: CertaintyLevel;
  hedging_phrases: string[];
  evidence_text: string;
  extraction_confidence: number;
  extraction_method: string;
  summary_text: string;
}

export interface MatchedMemoryRefOut {
  memory_id: string;
  value: string;
  context_key: string;
  status: MemoryStatus;
  semantic_similarity: number;
  valid_from?: string | null;
  valid_to?: string | null;
}

export interface ConfidenceBreakdownOut {
  extraction_confidence: number;
  source_type: SourceType;
  source_reliability: number;
  certainty_level: CertaintyLevel;
  certainty_multiplier: number;
  effective_confidence: number;
  is_calibrated: boolean;
  calibration_note: string;
}

export interface DecisionExplanationOut {
  matched_memories: MatchedMemoryRefOut[];
  incoming_context_key: string;
  target_context_key?: string | null;
  context_comparison: string;
  temporal_overlap?: boolean | null;
  incoming_interval: string;
  target_interval?: string | null;
  confidence_components: ConfidenceBreakdownOut;
  conflict_classification: ResolutionCategory;
  rule_identifiers: string[];
  state_transition: string;
  created_relationships: string[];
  evidence_reference: string;
  source_name: string;
  source_id: string;
}

export interface IngestDecisionOut {
  claim: NormalizedClaim;
  resolution: ResolutionCategory;
  resolution_state: ResolutionState;
  detected_relationship: string;
  existing_memory_id?: string | null;
  resulting_memory_id?: string | null;
  conflict_record_id?: string | null;
  effective_confidence: number;
  reasoning_summary: string;
  rule_trace: string[];
  explanation?: DecisionExplanationOut | null;
}

export interface IngestRequest {
  text: string;
  source_type?: SourceType;
  source_name?: string;
  source_reference?: string | null;
  source_reliability?: number | null;
  reported_at?: string | null;
  reference_date?: string | null;
  context_hint?: Record<string, string> | null;
  idempotency_key?: string | null;
}

export interface IngestResponse {
  source_id: string;
  idempotent_replay: boolean;
  decisions: IngestDecisionOut[];
  ambiguous: boolean;
  notes: string[];
}

export interface SourceRefOut {
  source_id: string;
  source_type: SourceType;
  source_name: string;
  source_reference?: string | null;
  reliability_score: number;
  reported_at: string;
}

export interface ConflictDetailOut {
  conflict: ConflictRecordOut;
  incoming_source?: SourceRefOut | null;
  existing_memory?: MemoryOut | null;
  incoming_memory?: MemoryOut | null;
  relationships: RelationshipOut[];
  history: ConflictRecordOut[];
}

export interface ConflictResolveRequest {
  action: ManualResolutionAction;
  explanation: string;
  resolved_by?: string;
  supporting_evidence?: string | null;
  coexist_context?: Record<string, string> | null;
}

export interface ConflictResolveResponse {
  conflict: ConflictRecordOut;
  existing_memory?: MemoryOut | null;
  incoming_memory?: MemoryOut | null;
  relationships_created: RelationshipOut[];
}

export interface ScoreBreakdownOut {
  semantic_relevance: number;
  entity_match: number;
  attribute_match: number;
  context_match: number;
  temporal_validity: number;
  confidence: number;
  verification_status: number;
  source_reliability: number;
  corroboration: number;
  total_score: number;
}

export interface EvidenceItemOut {
  memory_id: string;
  entity: string;
  entity_display_name: string;
  attribute: string;
  value: string;
  context_key: string;
  context_json: Record<string, string>;
  status: MemoryStatus;
  verification_status: VerificationStatus;
  valid_from?: string | null;
  valid_to?: string | null;
  temporal_precision: TemporalPrecision;
  confidence: number;
  evidence_text: string;
  retrieval_score: number;
  score_breakdown: ScoreBreakdownOut;
  sources: SourceRefOut[];
}

export interface ConflictSummaryOut {
  conflict_id: string;
  resolution: ResolutionCategory;
  resolution_state: ResolutionState;
  detected_relationship: string;
  existing_memory_id?: string | null;
  existing_value?: string | null;
  incoming_memory_id?: string | null;
  incoming_value?: string | null;
  reasoning_summary: string;
}

export interface QueryInterpretation {
  raw_question: string;
  entity?: string | null;
  raw_entity?: string | null;
  attribute?: string | null;
  target_value?: string | null;
  context_key?: string | null;
  context_json: Record<string, string>;
  intent: string;
  temporal_mode: string;
  as_of?: string | null;
  temporal_phrase?: string | null;
  asks_for_evidence: boolean;
  asks_for_explanation: boolean;
  asks_about_uncertainty: boolean;
  is_ambiguous: boolean;
}

export interface QueryRequest {
  question: string;
  context?: Record<string, string> | string | null;
  as_of?: string | null;
  reference_date?: string | null;
}

export interface QueryResponse {
  answer: string;
  status: AnswerStatus;
  intent: string;
  confidence: number;
  as_of?: string | null;
  evidence: EvidenceItemOut[];
  conflicts: ConflictSummaryOut[];
  sources: SourceRefOut[];
  reasoning_summary: string;
  limitations: string[];
  interpretation: QueryInterpretation;
}

export interface EntityOptionOut {
  canonical_name: string;
  display_name: string;
}

export interface KnowledgeReplayRequest {
  entity: string;
  attribute: string;
  context_key: string;
  valid_at: string;
  known_at: string;
}

export interface KnowledgeReplayResponse {
  status: "SUPPORTED" | "CONFLICTING" | "UNCERTAIN" | "NOT_FOUND" | "HISTORY_UNAVAILABLE";
  scope: KnowledgeReplayRequest;
  coverage_started_at: string | null;
  snapshot_at: string | null;
  claims: {
    memory_id: string;
    value: string;
    status: MemoryStatus;
    verification_status: VerificationStatus;
    valid_from: string | null;
    valid_to: string | null;
    source_name: string;
    source_type: string;
    evidence_text: string;
  }[];
}

export interface RecentActivityOut {
  conflict_id: string;
  entity?: string | null;
  attribute?: string | null;
  existing_value?: string | null;
  incoming_value?: string | null;
  resolution: ResolutionCategory;
  resolution_state: ResolutionState;
  reasoning_summary: string;
  confidence: number;
  created_at: string;
}

export interface DashboardSummaryOut {
  total_memories: number;
  active_memories: number;
  historical_memories: number;
  open_conflicts: number;
  pending_review: number;
  disputed_memories: number;
  rejected_memories: number;
  sources_count: number;
  entities_count: number;
  entities: EntityOptionOut[];
  contexts: string[];
  recent_activity: RecentActivityOut[];
}

export interface GraphNodeOut {
  id: string;
  node_type: "entity" | "memory" | "source";
  label: string;
  subtitle?: string | null;
  status?: string | null;
  verification_status?: string | null;
  context_key?: string | null;
  confidence?: number | null;
  metadata: Record<string, unknown>;
}

export interface GraphEdgeOut {
  id: string;
  source: string;
  target: string;
  relation_type: string;
  metadata: Record<string, unknown>;
}

export interface GraphResponseOut {
  entities: EntityOptionOut[];
  selected_entity?: string | null;
  nodes: GraphNodeOut[];
  edges: GraphEdgeOut[];
}

export interface TimelineEntryOut {
  memory_id: string;
  entity: string;
  entity_display_name: string;
  attribute: string;
  value: string;
  context_key: string;
  status: MemoryStatus;
  verification_status: VerificationStatus;
  confidence: number;
  valid_from?: string | null;
  valid_to?: string | null;
  temporal_precision: TemporalPrecision;
  recorded_at: string;
  sort_timestamp: string;
  is_date_known: boolean;
  evidence_text: string;
  sources_count: number;
  supersedes_memory_id?: string | null;
  superseded_by_memory_id?: string | null;
  conflict_ids: string[];
}

export interface TimelineResponseOut {
  entities: EntityOptionOut[];
  entries: TimelineEntryOut[];
}

export interface DemoLoadResponse {
  status: string;
  events_ingested: number;
  summary: DashboardSummaryOut;
  ingest_results: IngestResponse[];
}

export interface EvaluationCaseResult {
  id: string;
  category: string;
  question: string;
  passed: boolean;
  expected_status: string;
  actual_status: string;
  expected_evidence: string[];
  retrieved_evidence: string[];
  precision: number;
  recall: number;
  provenance_ok: boolean;
  latency_ms: number;
  actual_answer: string;
}

export interface EvaluationReport {
  id?: string;
  created_at?: string;
  dataset_version: string;
  embedding_backend?: string;
  provider_name?: string;
  dataset_size: number;
  passed_count: number;
  failed_count: number;
  metrics: {
    overall_pass_rate: number;
    retrieval_precision: number;
    retrieval_recall: number;
    current_state_accuracy: number;
    historical_accuracy: number;
    context_separation_accuracy: number;
    conflict_disclosure_accuracy: number;
    provenance_accuracy: number;
    unsupported_rejection_rate: number;
    avg_latency_ms: number;
    p95_latency_ms: number;
  };
  category_breakdown: Record<string, { passed: number; total: number }>;
  failures: EvaluationCaseResult[];
  results: EvaluationCaseResult[];
  limitations: string[];
}

export interface ArenaStatementInput {
  text: string;
  source_type: SourceType;
  source_name: string;
  reported_at?: string | null;
  context_hint?: Record<string, string> | null;
}

export interface ArenaGroundTruth {
  expected_answer_contains: string[];
  expected_answer_excludes: string[];
  expected_status?: AnswerStatus | null;
  notes?: string | null;
}

export interface ArenaPresetScenario {
  id: string;
  title: string;
  category: string;
  description: string;
  reference_date: string;
  statements: ArenaStatementInput[];
  question: string;
  as_of?: string | null;
  context?: Record<string, string> | null;
  ground_truth: ArenaGroundTruth;
}

export interface ArenaCompareRequest {
  statements: ArenaStatementInput[];
  question: string;
  as_of?: string | null;
  context?: Record<string, string> | string | null;
  reference_date?: string | null;
  top_k?: number;
  embedding_backend?: "sentence_transformers" | "hash";
  ground_truth?: ArenaGroundTruth | null;
}

export interface BaselineRetrievedChunk {
  chunk_index: number;
  text: string;
  source_type: SourceType;
  source_name: string;
  reported_at?: string | null;
  similarity_score: number;
}

export interface CorrectnessResult {
  evaluated: boolean;
  passed?: boolean | null;
  contains_matched: string[];
  contains_missing: string[];
  forbidden_found: string[];
  status_matched?: boolean | null;
}

export interface ArenaCompareResponse {
  question: string;
  embedding_model: string;
  embedding_backend: string;
  top_k: number;
  statements_count: number;
  baseline_rag: {
    answer: string;
    generation_mode: string;
    retrieved_chunks: BaselineRetrievedChunk[];
    ingest_latency_ms: number;
    query_latency_ms: number;
    total_latency_ms: number;
    correctness: CorrectnessResult;
  };
  memory_mesh: {
    qa_response: QueryResponse;
    ingest_results: IngestResponse[];
    llm_provider_used: string;
    ingest_latency_ms: number;
    query_latency_ms: number;
    total_latency_ms: number;
    correctness: CorrectnessResult;
  };
  fairness_notes: string[];
}

export interface ImpactAffectedMemoryOut {
  memory: MemoryOut;
  hop_distance: number;
  impact_type: "DIRECT" | "INDIRECT" | string;
  dependency_path: string[];
  dependency_certainty: "VERIFIED" | "UNVERIFIED" | string;
  reason_for_review: string;
  open_conflict_id?: string | null;
}

export interface ImpactAnalysisOut {
  changed_memory: MemoryOut;
  previous_value?: string | null;
  previous_memory_id?: string | null;
  new_value?: string | null;
  new_memory_id?: string | null;
  max_hops: number;
  direct_count: number;
  indirect_count: number;
  affected_memories: ImpactAffectedMemoryOut[];
  graph: GraphResponseOut;
  notes: string[];
}

export interface ImpactPreviewRequest {
  target_memory_id: string;
  proposed_value: string;
  max_hops?: number;
}

export interface AdvancedEvalCaseResult {
  id: string;
  scenario_id: string;
  category: string;
  question: string;
  passed: boolean;
  rag_passed: boolean;
  expected_status: string;
  actual_status: string;
  expected_evidence: string[];
  retrieved_evidence: string[];
  precision: number;
  recall: number;
  provenance_ok: boolean;
  stale_terms_leaked: string[];
  rag_stale_terms_leaked: string[];
  latency_ms: number;
  rag_latency_ms: number;
  actual_answer: string;
  rag_answer: string;
}

export interface AdvancedEvaluationReport {
  id?: string;
  created_at?: string;
  dataset_version: string;
  embedding_backend: string;
  llm_mode: string;
  dataset_size: number;
  status?: string;
  reason?: string;
  memory_mesh: {
    passed_count: number;
    failed_count: number;
    metrics: {
      overall_pass_rate: number;
      current_state_accuracy: number;
      historical_state_accuracy: number;
      conflict_handling_accuracy: number;
      context_separation_accuracy: number;
      unsupported_answer_rate: number;
      longmemeval_subset_accuracy: number;
      stale_answer_error_rate: number;
      evidence_accuracy: number;
      retrieval_precision: number;
      retrieval_recall: number;
      avg_latency_ms: number;
      p95_latency_ms: number;
    };
  };
  baseline_vector_rag: {
    passed_count: number;
    failed_count: number;
    metrics: {
      overall_pass_rate: number;
      current_state_accuracy: number;
      historical_state_accuracy: number;
      conflict_handling_accuracy: number;
      context_separation_accuracy: number;
      unsupported_answer_rate: number;
      longmemeval_subset_accuracy: number;
      stale_answer_error_rate: number;
      avg_latency_ms: number;
      p95_latency_ms: number;
    };
  };
  category_breakdown: Record<
    string,
    { total: number; memory_mesh_passed: number; baseline_rag_passed: number }
  >;
  failures: AdvancedEvalCaseResult[];
  results: AdvancedEvalCaseResult[];
  limitations: string[];
}

export interface FreshEvalCaseResult {
  id: string;
  category: string;
  question: string;
  mm_answer_correct: boolean;
  rag_answer_correct: boolean;
  mm_status_matched: boolean;
  expected_status: string;
  actual_status: string;
  provenance_ok: boolean;
  mm_stale_leaked: string[];
  rag_stale_leaked: string[];
  mm_missing: string[];
  rag_missing: string[];
  mm_latency_ms: number;
  rag_latency_ms: number;
  rag_mode: string;
  mm_answer: string;
  rag_answer: string;
}

export interface FreshEvaluationMetrics {
  answer_correct_count: number;
  answer_correctness: number;
  lifecycle_status_accuracy?: number;
  stale_answer_error_rate: number;
  stale_answer_error_rate_applicable?: number;
  all_temporal_history_accuracy?: number;
  historical_accuracy: number;
  conflict_disclosure: number;
  evidence_accuracy?: number;
  unsupported_rejection: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
}

export interface FreshEvaluationReport {
  evaluation_kind?: string;
  run_label?: string;
  created_at?: string;
  dataset_version: string;
  embedding_backend: string;
  embedding_model: string;
  llm_mode: string;
  gemini_model: string | null;
  gemini_subset_only: boolean;
  dataset_size: number;
  denominators?: Record<string, number>;
  memory_mesh: FreshEvaluationMetrics;
  baseline_vector_rag: FreshEvaluationMetrics;
  category_breakdown: Record<
    string,
    { total: number; mm_answer_ok: number; rag_answer_ok: number; mm_lifecycle_ok: number }
  >;
  mm_failures: FreshEvalCaseResult[];
  results: FreshEvalCaseResult[];
  limitations: string[];
  post_fix_regression?: FreshEvaluationReport;
}


"""Pydantic schemas for Memory Arena fair comparison (Conventional Vector RAG vs MemoryMesh)."""

from datetime import datetime
from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field

from app.core.enums import AnswerStatus, SourceType
from app.schemas.memory import IngestResponse
from app.schemas.query import QueryResponse


class ArenaStatementInput(BaseModel):
    """Single incoming event/statement fed identically to both systems."""

    text: str = Field(min_length=1)
    source_type: SourceType = SourceType.USER_STATEMENT
    source_name: str = Field(default="arena_input", min_length=1, max_length=200)
    reported_at: Optional[datetime] = None
    context_hint: Optional[Dict[str, str]] = None


class ArenaGroundTruth(BaseModel):
    """Optional ground-truth criteria used to evaluate both systems fairly."""

    expected_answer_contains: List[str] = Field(default_factory=list)
    expected_answer_excludes: List[str] = Field(default_factory=list)
    expected_status: Optional[AnswerStatus] = None
    notes: Optional[str] = None


class ArenaCompareRequest(BaseModel):
    """Payload for POST /api/v1/arena/compare."""

    statements: List[ArenaStatementInput] = Field(min_length=1)
    question: str = Field(min_length=1)
    as_of: Optional[datetime] = None
    context: Optional[Union[Dict[str, str], str]] = None
    reference_date: Optional[datetime] = None
    top_k: int = Field(default=4, ge=1, le=10)
    embedding_backend: str = Field(default="sentence_transformers")
    ground_truth: Optional[ArenaGroundTruth] = None


class BaselineRetrievedChunk(BaseModel):
    """Single retrieved chunk from append-only vector RAG."""

    chunk_index: int
    text: str
    source_type: SourceType
    source_name: str
    reported_at: Optional[datetime] = None
    similarity_score: float


class CorrectnessResult(BaseModel):
    """Objective ground-truth check for a single system answer."""

    evaluated: bool = False
    passed: Optional[bool] = None
    contains_matched: List[str] = Field(default_factory=list)
    contains_missing: List[str] = Field(default_factory=list)
    forbidden_found: List[str] = Field(default_factory=list)
    status_matched: Optional[bool] = None


class BaselineRagResult(BaseModel):
    """Output from conventional append-only vector RAG baseline."""

    answer: str
    generation_mode: str  # "gemini" | "extractive"
    retrieved_chunks: List[BaselineRetrievedChunk] = Field(default_factory=list)
    ingest_latency_ms: float
    query_latency_ms: float
    total_latency_ms: float
    correctness: CorrectnessResult


class MemoryMeshArenaResult(BaseModel):
    """Output from MemoryMesh conflict-aware pipeline on identical inputs."""

    qa_response: QueryResponse
    ingest_results: List[IngestResponse] = Field(default_factory=list)
    llm_provider_used: str
    ingest_latency_ms: float
    query_latency_ms: float
    total_latency_ms: float
    correctness: CorrectnessResult


class ArenaCompareResponse(BaseModel):
    """Side-by-side fair comparison returned by POST /api/v1/arena/compare."""

    question: str
    embedding_model: str
    embedding_backend: str
    top_k: int
    statements_count: int
    baseline_rag: BaselineRagResult
    memory_mesh: MemoryMeshArenaResult
    fairness_notes: List[str] = Field(default_factory=list)


class ArenaPresetScenario(BaseModel):
    """Prebuilt conflict, temporal, context, or poisoning scenario for Memory Arena."""

    id: str
    title: str
    category: str
    description: str
    reference_date: datetime
    statements: List[ArenaStatementInput]
    question: str
    as_of: Optional[datetime] = None
    context: Optional[Dict[str, str]] = None
    ground_truth: ArenaGroundTruth

"""Hybrid memory retriever combining deterministic filtering, temporal logic, context isolation, and semantic ranking."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.enums import MemoryStatus, QueryIntent, ResolutionState, VerificationStatus
from app.models.memory import ConflictRecord, Entity, Memory, MemoryProvenance, MemoryRelationship
from app.schemas.query import (
    ConflictSummaryOut,
    EvidenceItemOut,
    QueryInterpretation,
    QueryRequest,
    ScoreBreakdownOut,
    SourceRefOut,
)
from app.services.conflict_engine.matcher import find_entity_by_name_or_alias
from app.services.retrieval.embedder import Embedder, cosine_similarity
from app.services.temporal.validity import ensure_utc, is_valid_at


VERIFICATION_SCORES: Dict[VerificationStatus, float] = {
    VerificationStatus.CONFIRMED: 1.0,
    VerificationStatus.PROVISIONAL: 0.6,
    VerificationStatus.UNVERIFIED: 0.25,
    VerificationStatus.REFUTED: 0.0,
}

ACTIVE_STATUSES = {MemoryStatus.CURRENT, MemoryStatus.NEEDS_REVIEW}
UNRESOLVED_STATUSES = {MemoryStatus.PENDING_REVIEW, MemoryStatus.DISPUTED}


@dataclass
class RetrievalBundle:
    """Structured retrieval result passed cleanly to the grounded QA synthesizer."""

    primary_memories: List[EvidenceItemOut] = field(default_factory=list)
    supporting_history: List[EvidenceItemOut] = field(default_factory=list)
    other_context_memories: List[EvidenceItemOut] = field(default_factory=list)
    target_conflict_memories: List[EvidenceItemOut] = field(default_factory=list)
    conflicts: List[ConflictSummaryOut] = field(default_factory=list)
    sources: List[SourceRefOut] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)

    entity_missing: bool = False
    ambiguous_contexts: bool = False
    future_date_unverified: bool = False
    incomplete_historical_evidence: bool = False


def _extract_sources(mem: Memory) -> List[SourceRefOut]:
    seen: Dict[str, SourceRefOut] = {}
    for prov in mem.provenances:
        src = prov.source
        if src and src.id not in seen:
            seen[src.id] = SourceRefOut(
                source_id=src.id,
                source_type=src.source_type,
                source_name=src.source_name,
                source_reference=src.source_reference,
                reliability_score=src.reliability_score,
                reported_at=ensure_utc(src.reported_at) or src.reported_at,
            )
    if mem.primary_source and mem.primary_source.id not in seen:
        src = mem.primary_source
        seen[src.id] = SourceRefOut(
            source_id=src.id,
            source_type=src.source_type,
            source_name=src.source_name,
            source_reference=src.source_reference,
            reliability_score=src.reliability_score,
            reported_at=ensure_utc(src.reported_at) or src.reported_at,
        )
    return list(seen.values())


def _score_memory(
    mem: Memory,
    query_embedding: List[float],
    interp: QueryInterpretation,
    temporal_score: float,
    settings: Settings,
) -> Tuple[float, ScoreBreakdownOut]:
    """Compute configurable 9-signal hybrid relevance score without relying solely on embeddings."""
    raw_sim = cosine_similarity(query_embedding, mem.embedding_json)
    semantic_rel = max(0.0, min(1.0, (raw_sim + 1.0) / 2.0 if raw_sim < 0 else raw_sim))

    entity_match = 1.0 if (interp.entity and mem.entity.canonical_name == interp.entity) else (0.5 if not interp.entity else 0.0)
    attribute_match = 1.0 if (interp.attribute and mem.attribute == interp.attribute) else (0.5 if not interp.attribute else 0.2)

    if interp.context_key:
        context_match = 1.0 if mem.context_key == interp.context_key else 0.0
    elif mem.context_key == "scope:default":
        context_match = 1.0
    else:
        context_match = 0.65

    verif_score = VERIFICATION_SCORES.get(mem.verification_status, 0.5)
    reliabilities = [p.source.reliability_score for p in mem.provenances if p.source] or [
        mem.primary_source.reliability_score if mem.primary_source else 0.8
    ]
    source_reliability = max(reliabilities)
    corroboration = min(1.0, max(1, len(mem.provenances)) / 3.0)

    total = (
        settings.rank_weight_semantic * semantic_rel
        + settings.rank_weight_entity * entity_match
        + settings.rank_weight_attribute * attribute_match
        + settings.rank_weight_context * context_match
        + settings.rank_weight_temporal * temporal_score
        + settings.rank_weight_confidence * mem.confidence
        + settings.rank_weight_verification * verif_score
        + settings.rank_weight_reliability * source_reliability
        + settings.rank_weight_corroboration * corroboration
    )
    breakdown = ScoreBreakdownOut(
        semantic_relevance=round(semantic_rel, 4),
        entity_match=round(entity_match, 4),
        attribute_match=round(attribute_match, 4),
        context_match=round(context_match, 4),
        temporal_validity=round(temporal_score, 4),
        confidence=round(mem.confidence, 4),
        verification_status=round(verif_score, 4),
        source_reliability=round(source_reliability, 4),
        corroboration=round(corroboration, 4),
        total_score=round(total, 4),
    )
    return breakdown.total_score, breakdown


def _to_evidence_item(
    mem: Memory,
    score: float,
    breakdown: ScoreBreakdownOut,
) -> EvidenceItemOut:
    return EvidenceItemOut(
        memory_id=mem.id,
        entity=mem.entity.canonical_name,
        entity_display_name=mem.entity.display_name,
        attribute=mem.attribute,
        value=mem.value,
        context_key=mem.context_key,
        context_json=mem.context_json,
        status=mem.status,
        verification_status=mem.verification_status,
        valid_from=ensure_utc(mem.valid_from),
        valid_to=ensure_utc(mem.valid_to),
        temporal_precision=mem.temporal_precision,
        confidence=mem.confidence,
        evidence_text=mem.evidence_text,
        retrieval_score=score,
        score_breakdown=breakdown,
        sources=_extract_sources(mem),
    )


class HybridRetriever:
    """Context-aware, temporally accurate, provenance-preserving hybrid memory retriever."""

    def __init__(
        self,
        embedder: Optional[Embedder] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._embedder = embedder or Embedder.from_settings(self._settings)

    def retrieve(
        self,
        db: Session,
        request: QueryRequest,
        interp: QueryInterpretation,
    ) -> RetrievalBundle:
        bundle = RetrievalBundle()

        if interp.intent == QueryIntent.UNKNOWN and not interp.entity and not interp.attribute:
            bundle.limitations.append("Query is too ambiguous to identify a target entity, attribute, or fact.")
            return bundle

        # 1. Entity lookup (strictly avoids returning unrelated entity facts on missing entity queries)
        entity_obj: Optional[Entity] = None
        if interp.entity:
            entity_obj = find_entity_by_name_or_alias(db, interp.entity, interp.raw_entity or interp.entity)
            if entity_obj is None:
                bundle.entity_missing = True
                bundle.limitations.append(f"No stored entity matches '{interp.raw_entity or interp.entity}'.")
                return bundle

        query_embedding = self._embedder.embed(request.question)
        base_query = (
            db.query(Memory)
            .options(
                joinedload(Memory.entity),
                joinedload(Memory.primary_source),
                joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
            )
            .filter(Memory.status != MemoryStatus.REJECTED)
        )
        if entity_obj is not None:
            base_query = base_query.filter(Memory.entity_id == entity_obj.id)

        all_entity_memories = base_query.order_by(Memory.recorded_at.desc()).all()
        if not all_entity_memories:
            bundle.limitations.append("No non-rejected memories exist for the requested entity.")
            return bundle

        # Narrow by requested attribute with strict attribute-aware gating when attr_matched is empty
        if interp.attribute:
            scoped_pool, attr_gate_note = self._filter_by_requested_attribute(
                all_entity_memories,
                interp,
            )
            if attr_gate_note:
                bundle.limitations.append(attr_gate_note)
            if not scoped_pool:
                # Allow CONFLICT_STATUS with explicit target_value (e.g. REJECTED claims logged only in ConflictRecord)
                has_target_conflict = bool(
                    entity_obj is not None
                    and interp.intent == QueryIntent.CONFLICT_STATUS
                    and interp.target_value
                    and any(
                        rec.incoming_claim_json.get("canonical_entity") == entity_obj.canonical_name
                        and (rec.incoming_claim_json.get("canonical_value") or "").strip().lower() == interp.target_value
                        for rec in db.query(ConflictRecord).all()
                    )
                )
                if not has_target_conflict:
                    return bundle
        else:
            scoped_pool = all_entity_memories

        # When no entity was specified in question, require minimum semantic/attribute signal
        if entity_obj is None:
            filtered = []
            for m in scoped_pool:
                sim = cosine_similarity(query_embedding, m.embedding_json)
                if (
                    sim >= 0.35
                    or (interp.attribute and m.attribute == interp.attribute)
                    or (interp.context_key and m.context_key == interp.context_key)
                    or (interp.target_value and m.normalized_value == interp.target_value)
                ):
                    filtered.append(m)
            scoped_pool = filtered
            if not scoped_pool:
                bundle.limitations.append("No sufficiently relevant memory matched the question.")
                return bundle

        # 2. Fetch relevant conflict records for transparency & conflict-aware answering
        mem_ids = {m.id for m in scoped_pool}
        conflict_rows = (
            db.query(ConflictRecord)
            .filter(
                (ConflictRecord.existing_memory_id.in_(mem_ids))
                | (ConflictRecord.incoming_memory_id.in_(mem_ids))
            )
            .order_by(ConflictRecord.created_at.desc())
            .all()
        )
        seen_conflict_ids = {rec.id for rec in conflict_rows}
        if entity_obj is not None:
            for rec in db.query(ConflictRecord).order_by(ConflictRecord.created_at.desc()).all():
                if rec.id in seen_conflict_ids:
                    continue
                if rec.incoming_claim_json.get("canonical_entity") == entity_obj.canonical_name:
                    conflict_rows.append(rec)
                    seen_conflict_ids.add(rec.id)
        mem_by_id = {m.id: m for m in all_entity_memories}
        for rec in conflict_rows:
            if rec.resolution_state == ResolutionState.OPEN or interp.intent in {
                QueryIntent.CONFLICT_STATUS,
                QueryIntent.EXPLANATION,
                QueryIntent.HISTORICAL_STATE,
            }:
                ex_m = mem_by_id.get(rec.existing_memory_id) if rec.existing_memory_id else None
                in_m = mem_by_id.get(rec.incoming_memory_id) if rec.incoming_memory_id else None
                bundle.conflicts.append(
                    ConflictSummaryOut(
                        conflict_id=rec.id,
                        resolution=rec.resolution,
                        resolution_state=rec.resolution_state,
                        detected_relationship=rec.detected_relationship,
                        existing_memory_id=rec.existing_memory_id,
                        existing_value=ex_m.value if ex_m else None,
                        incoming_memory_id=rec.incoming_memory_id,
                        incoming_value=in_m.value if in_m else rec.incoming_claim_json.get("raw_value"),
                        reasoning_summary=rec.reasoning_summary,
                    )
                )

        # 3. Context filtering
        if interp.context_key:
            context_pool = [m for m in scoped_pool if m.context_key == interp.context_key]
            if not context_pool:
                bundle.limitations.append(
                    f"No stored memory matched requested context '{interp.context_key}'."
                )
                return bundle
        else:
            context_pool = scoped_pool

        # 4. Temporal & intent routing
        reference_now = ensure_utc(request.reference_date) or datetime.now(timezone.utc)
        as_of = ensure_utc(interp.as_of)

        if as_of is not None and as_of > reference_now:
            # Future date query: do not fabricate future certainty unless a FUTURE memory explicitly applies
            future_matches = [
                m
                for m in context_pool
                if m.status == MemoryStatus.PENDING_REVIEW
                and m.valid_from is not None
                and ensure_utc(m.valid_from) <= as_of
            ]
            bundle.future_date_unverified = True
            bundle.limitations.append(
                f"Target date {as_of.date().isoformat()} is in the future relative to "
                f"{reference_now.date().isoformat()}; future validity is not confirmed."
            )
            for m in future_matches:
                s, b = _score_memory(m, query_embedding, interp, 0.7, self._settings)
                bundle.primary_memories.append(_to_evidence_item(m, s, b))
            # Also attach current baseline memories as context
            for m in context_pool:
                if m.status in ACTIVE_STATUSES:
                    s, b = _score_memory(m, query_embedding, interp, 0.4, self._settings)
                    bundle.supporting_history.append(_to_evidence_item(m, s, b))
            self._collect_unique_sources(bundle)
            return bundle

        if interp.intent == QueryIntent.HISTORICAL_STATE:
            self._populate_historical(context_pool, query_embedding, interp, as_of, bundle)
        elif interp.intent == QueryIntent.CONFLICT_STATUS:
            self._populate_conflict_status(context_pool, query_embedding, interp, bundle)
        elif interp.intent in {QueryIntent.EXPLANATION, QueryIntent.COMPARISON}:
            self._populate_explanation_or_comparison(context_pool, query_embedding, interp, bundle)
        else:
            self._populate_current_or_source(context_pool, query_embedding, interp, bundle)

        # Rank all lists by retrieval_score descending (except chronological history preserved when EXPLANATION/HISTORY)
        if interp.intent != QueryIntent.HISTORICAL_STATE or as_of is not None:
            bundle.primary_memories.sort(key=lambda item: item.retrieval_score, reverse=True)
        if interp.intent == QueryIntent.EXPLANATION:
            bundle.supporting_history.sort(
                key=lambda item: (
                    ensure_utc(item.valid_to) or ensure_utc(item.valid_from) or datetime.min.replace(tzinfo=timezone.utc),
                    item.retrieval_score,
                ),
                reverse=True,
            )
        else:
            bundle.supporting_history.sort(key=lambda item: item.retrieval_score, reverse=True)
        bundle.other_context_memories.sort(key=lambda item: item.retrieval_score, reverse=True)
        bundle.target_conflict_memories.sort(key=lambda item: item.retrieval_score, reverse=True)

        self._collect_unique_sources(bundle)
        return bundle

    def _populate_current_or_source(
        self,
        pool: List[Memory],
        query_embedding: List[float],
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
    ) -> None:
        active = [m for m in pool if m.status in ACTIVE_STATUSES]
        historical = [m for m in pool if m.status == MemoryStatus.HISTORICAL]
        unresolved = [m for m in pool if m.status in UNRESOLVED_STATUSES]

        if not interp.context_key:
            default_active = [m for m in active if m.context_key == "scope:default"]
            other_active = [m for m in active if m.context_key != "scope:default"]
            distinct_other_ctxs = {m.context_key for m in other_active}

            if default_active:
                primary_raw = default_active
                other_raw = other_active
            elif len(distinct_other_ctxs) > 1:
                # Multiple coexisting sub-contexts with no default scope -> present separately and clarify
                bundle.ambiguous_contexts = True
                primary_raw = active
                other_raw = []
            else:
                primary_raw = active
                other_raw = []
        else:
            primary_raw = active
            other_raw = []

        for m in primary_raw:
            s, b = _score_memory(m, query_embedding, interp, 1.0, self._settings)
            bundle.primary_memories.append(_to_evidence_item(m, s, b))
        for m in other_raw:
            s, b = _score_memory(m, query_embedding, interp, 0.8, self._settings)
            bundle.other_context_memories.append(_to_evidence_item(m, s, b))
        for m in historical:
            s, b = _score_memory(m, query_embedding, interp, 0.4, self._settings)
            bundle.supporting_history.append(_to_evidence_item(m, s, b))
        for m in unresolved:
            s, b = _score_memory(m, query_embedding, interp, 0.3, self._settings)
            bundle.target_conflict_memories.append(_to_evidence_item(m, s, b))

    def _populate_historical(
        self,
        pool: List[Memory],
        query_embedding: List[float],
        interp: QueryInterpretation,
        as_of: Optional[datetime],
        bundle: RetrievalBundle,
    ) -> None:
        eligible = [m for m in pool if m.status in (ACTIVE_STATUSES | {MemoryStatus.HISTORICAL})]
        if as_of is not None:
            if interp.temporal_mode == "BEFORE":
                boundary_matches = [m for m in eligible if is_valid_at(m.valid_from, m.valid_to, as_of)]
                disjoint_prior = sorted(
                    [
                        m
                        for m in eligible
                        if m.status == MemoryStatus.HISTORICAL
                        and m.valid_to is not None
                        and ensure_utc(m.valid_to) <= as_of
                        and m not in boundary_matches
                    ],
                    key=lambda item: ensure_utc(item.valid_to) or datetime.min.replace(tzinfo=timezone.utc),
                    reverse=True,
                )

                if not interp.context_key:
                    default_boundary = [m for m in boundary_matches if m.context_key == "scope:default"]
                    other_boundary = [m for m in boundary_matches if m.context_key != "scope:default"]
                    default_disjoint = [m for m in disjoint_prior if m.context_key == "scope:default"]
                    if default_boundary or default_disjoint:
                        scope_boundary = default_boundary
                        scope_disjoint = default_disjoint
                        other_hist = other_boundary
                    else:
                        scope_boundary = boundary_matches
                        scope_disjoint = disjoint_prior
                        other_hist = []
                else:
                    scope_boundary = boundary_matches
                    scope_disjoint = disjoint_prior
                    other_hist = []

                bounded_boundary = [m for m in scope_boundary if m.valid_from is not None]
                unbounded_boundary = [m for m in scope_boundary if m.valid_from is None]

                if bounded_boundary:
                    # Continuous bounded interval covers the instant before cutoff -> do not mix older superseded values
                    primary_hist = bounded_boundary
                    supporting_extra = scope_disjoint
                elif unbounded_boundary:
                    # Immediate predecessor has unknown valid_from -> include it plus earlier disjoint intervals
                    primary_hist = unbounded_boundary + scope_disjoint
                    supporting_extra = []
                    if scope_disjoint:
                        bundle.limitations.append(
                            "One or more prior intervals are disjoint and a pre-transition fact has an unknown start date."
                        )
                elif scope_disjoint:
                    primary_hist = scope_disjoint
                    supporting_extra = []
                    bundle.limitations.append(
                        f"Only earlier disjoint historical interval(s) exist before {as_of.date().isoformat()}; "
                        "no continuous memory covers the gap up to the cutoff date."
                    )
                else:
                    primary_hist = []
                    supporting_extra = []

                for m in primary_hist:
                    temp_score = 1.0 if m in bounded_boundary else (0.75 if m in unbounded_boundary else 0.7)
                    s, b = _score_memory(m, query_embedding, interp, temp_score, self._settings)
                    bundle.primary_memories.append(_to_evidence_item(m, s, b))
                    if m.valid_from is None:
                        bundle.limitations.append(
                            f"Memory '{m.value}' ({m.id}) has an unknown start date (valid_from=null); "
                            f"validity is known to end prior to {ensure_utc(m.valid_to).date().isoformat() if m.valid_to else 'N/A'}."
                        )
                for m in supporting_extra:
                    s, b = _score_memory(m, query_embedding, interp, 0.3, self._settings)
                    bundle.supporting_history.append(_to_evidence_item(m, s, b))
                for m in other_hist:
                    s, b = _score_memory(m, query_embedding, interp, 0.5, self._settings)
                    bundle.other_context_memories.append(_to_evidence_item(m, s, b))
                if not bundle.primary_memories:
                    bundle.limitations.append(
                        f"No confirmed memory was recorded before {as_of.isoformat()}."
                    )
                return

            # Exact point-in-time AS_OF lookup
            matched = [m for m in eligible if is_valid_at(m.valid_from, m.valid_to, as_of)]
            if not interp.context_key:
                default_matched = [m for m in matched if m.context_key == "scope:default"]
                other_matched = [m for m in matched if m.context_key != "scope:default"]
                scoped_matched = default_matched if default_matched else matched
                other_hist = other_matched if default_matched else []
            else:
                scoped_matched = matched
                other_hist = []

            bounded_exact = [m for m in scoped_matched if m.valid_from is not None]
            unbounded_exact = [m for m in scoped_matched if m.valid_from is None]

            if bounded_exact:
                for m in bounded_exact:
                    s, b = _score_memory(m, query_embedding, interp, 1.0, self._settings)
                    bundle.primary_memories.append(_to_evidence_item(m, s, b))
                for m in unbounded_exact:
                    s, b = _score_memory(m, query_embedding, interp, 0.4, self._settings)
                    bundle.supporting_history.append(_to_evidence_item(m, s, b))
                    bundle.limitations.append(
                        f"Memory '{m.value}' ({m.id}) has an unknown start date (valid_from=null) and was excluded in favor of bounded intervals."
                    )
            elif unbounded_exact:
                # Never assume continuous validity backwards to arbitrary earlier dates when valid_from is unknown
                bundle.incomplete_historical_evidence = True
                for m in unbounded_exact:
                    s, b = _score_memory(m, query_embedding, interp, 0.5, self._settings)
                    bundle.primary_memories.append(_to_evidence_item(m, s, b))
                    bundle.limitations.append(
                        f"Memory '{m.value}' ({m.id}) has an unknown start date (valid_from=null); "
                        f"validity at exact date {as_of.date().isoformat()} cannot be confirmed without fabricating a start date."
                    )
            for m in other_hist:
                s, b = _score_memory(m, query_embedding, interp, 0.5, self._settings)
                bundle.other_context_memories.append(_to_evidence_item(m, s, b))
            if not bundle.primary_memories:
                bundle.limitations.append(
                    f"No confirmed memory was valid at {as_of.isoformat()}."
                )
        else:
            # Timeline / open historical query -> separate default scope if present unless context requested
            if not interp.context_key:
                default_elig = [m for m in eligible if m.context_key == "scope:default"]
                timeline_pool = default_elig if default_elig else eligible
            else:
                timeline_pool = eligible
            ordered = sorted(
                timeline_pool,
                key=lambda m: (
                    ensure_utc(m.valid_from) or ensure_utc(m.valid_to) or ensure_utc(m.recorded_at),
                    0 if m.status == MemoryStatus.HISTORICAL else 1,
                    ensure_utc(m.recorded_at),
                ),
            )
            for m in ordered:
                temp_score = 0.9 if m.status == MemoryStatus.HISTORICAL else 0.75
                s, b = _score_memory(m, query_embedding, interp, temp_score, self._settings)
                bundle.primary_memories.append(_to_evidence_item(m, s, b))

    def _filter_by_requested_attribute(
        self,
        memories: List[Memory],
        interp: QueryInterpretation,
    ) -> Tuple[List[Memory], Optional[str]]:
        """Gate evidence strictly by exact attribute, target_value, or justified attribute equivalence."""
        req_attr = interp.attribute
        if not req_attr:
            return memories, None

        exact = [m for m in memories if m.attribute == req_attr]
        if exact:
            return exact, None

        if interp.target_value:
            target_hits = [m for m in memories if m.normalized_value == interp.target_value]
            if target_hits:
                return target_hits, None

        ignored_tokens = {"primary", "main", "default", "core"}
        req_tokens = set(req_attr.split("_")) - ignored_tokens
        equivalent: List[Memory] = []

        req_attr_emb: Optional[List[float]] = None
        if self._embedder.backend != "hash":
            req_attr_emb = self._embedder.embed(req_attr.replace("_", " "))

        for m in memories:
            mem_tokens = set(m.attribute.split("_")) - ignored_tokens
            if req_tokens and req_tokens.issubset(mem_tokens):
                equivalent.append(m)
                continue
            if req_attr_emb is not None:
                mem_attr_emb = self._embedder.embed(m.attribute.replace("_", " "))
                if cosine_similarity(req_attr_emb, mem_attr_emb) >= 0.58:
                    equivalent.append(m)

        if equivalent:
            return (
                equivalent,
                f"No exact '{req_attr}' attribute; matched semantically equivalent attribute(s).",
            )

        return (
            [],
            f"No stored memory matches requested attribute '{req_attr}'.",
        )

    def _populate_conflict_status(
        self,
        pool: List[Memory],
        query_embedding: List[float],
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
    ) -> None:
        target = interp.target_value
        target_matched_any = any(target and m.normalized_value == target for m in pool)
        conflict_matched_target = any(
            target and c.incoming_value and c.incoming_value.strip().lower() == target
            for c in bundle.conflicts
        )
        for m in pool:
            if target and m.normalized_value == target:
                if m.status in ACTIVE_STATUSES:
                    s, b = _score_memory(m, query_embedding, interp, 1.0, self._settings)
                    bundle.primary_memories.append(_to_evidence_item(m, s, b))
                elif m.status in UNRESOLVED_STATUSES:
                    s, b = _score_memory(m, query_embedding, interp, 0.5, self._settings)
                    bundle.target_conflict_memories.append(_to_evidence_item(m, s, b))
                elif m.status == MemoryStatus.HISTORICAL:
                    s, b = _score_memory(m, query_embedding, interp, 0.4, self._settings)
                    bundle.supporting_history.append(_to_evidence_item(m, s, b))
            elif m.status in ACTIVE_STATUSES and (
                interp.attribute is not None or target_matched_any or conflict_matched_target
            ):
                if target and not interp.attribute and m.attribute != "backend_framework":
                    continue
                s, b = _score_memory(m, query_embedding, interp, 0.9, self._settings)
                if not interp.context_key and m.context_key != "scope:default":
                    bundle.other_context_memories.append(_to_evidence_item(m, s, b))
                else:
                    bundle.primary_memories.append(_to_evidence_item(m, s, b))
            elif m.status in UNRESOLVED_STATUSES and not target:
                s, b = _score_memory(m, query_embedding, interp, 0.4, self._settings)
                bundle.target_conflict_memories.append(_to_evidence_item(m, s, b))

    def _populate_explanation_or_comparison(
        self,
        pool: List[Memory],
        query_embedding: List[float],
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
    ) -> None:
        for m in pool:
            if m.status in ACTIVE_STATUSES:
                s, b = _score_memory(m, query_embedding, interp, 1.0, self._settings)
                bundle.primary_memories.append(_to_evidence_item(m, s, b))
            elif m.status == MemoryStatus.HISTORICAL:
                s, b = _score_memory(m, query_embedding, interp, 0.8, self._settings)
                bundle.supporting_history.append(_to_evidence_item(m, s, b))
            elif m.status in UNRESOLVED_STATUSES:
                s, b = _score_memory(m, query_embedding, interp, 0.3, self._settings)
                bundle.target_conflict_memories.append(_to_evidence_item(m, s, b))

    @staticmethod
    def _collect_unique_sources(bundle: RetrievalBundle) -> None:
        unique: Dict[str, SourceRefOut] = {}
        for item in (
            bundle.primary_memories
            + bundle.supporting_history
            + bundle.other_context_memories
            + bundle.target_conflict_memories
        ):
            for src in item.sources:
                unique[src.source_id] = src
        bundle.sources = list(unique.values())

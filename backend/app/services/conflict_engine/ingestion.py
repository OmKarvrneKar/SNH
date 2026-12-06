"""Atomic ingestion orchestrator wiring extraction, matching, classification, and provenance."""

from datetime import datetime, timezone
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from app.core.config import CERTAINTY_MULTIPLIERS, Settings, get_settings
from app.core.enums import ResolutionCategory
from app.models.memory import ConflictRecord, Memory, MemoryRelationship, Source
from app.schemas.memory import (
    ConfidenceBreakdownOut,
    DecisionExplanationOut,
    IngestDecisionOut,
    IngestRequest,
    IngestResponse,
    MatchedMemoryRefOut,
    NormalizedClaim,
)
from app.services.conflict_engine.classifier import (
    ClaimSnapshot,
    ConflictThresholds,
    MemorySnapshot,
    classify_conflict,
)
from app.services.conflict_engine.matcher import CandidateMatchSet, find_candidate_memories
from app.services.conflict_engine.state_transition import (
    apply_classification_decision,
    get_or_create_entity,
)
from app.services.extraction.extractor import FactExtractor
from app.services.provenance.confidence import (
    compute_effective_confidence,
    resolve_source_reliability,
)
from app.services.provenance.tracker import find_identical_source, record_source
from app.services.retrieval.embedder import Embedder
from app.services.temporal.validity import ensure_utc, intervals_overlap


def _to_memory_snapshot(mem: Memory, sim: float = 0.0) -> MemorySnapshot:
    return MemorySnapshot(
        id=mem.id,
        attribute=mem.attribute,
        raw_value=mem.value,
        normalized_value=mem.normalized_value,
        context_key=mem.context_key,
        valid_from=ensure_utc(mem.valid_from),
        valid_to=ensure_utc(mem.valid_to),
        status=mem.status,
        verification_status=mem.verification_status,
        confidence=mem.confidence,
        semantic_similarity=sim,
    )


class IngestionService:
    """Coordinates end-to-end atomic ingestion from raw text into MemoryMesh."""

    def __init__(
        self,
        extractor: Optional[FactExtractor] = None,
        embedder: Optional[Embedder] = None,
        settings: Optional[Settings] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._extractor = extractor or FactExtractor.from_settings(self._settings)
        self._embedder = embedder or Embedder.from_settings(self._settings)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._thresholds = ConflictThresholds(
            supersede_confidence_threshold=self._settings.supersede_confidence_threshold,
            reject_confidence_threshold=self._settings.reject_confidence_threshold,
            reject_source_reliability_threshold=self._settings.reject_source_reliability_threshold,
            semantic_duplicate_threshold=max(0.85, self._settings.semantic_candidate_threshold),
        )

    def ingest(self, db: Session, request: IngestRequest) -> IngestResponse:
        """
        Execute extraction, matching, classification, and state updates in one atomic transaction.
        Never allows partial updates to persist if an unexpected exception occurs.
        """
        now_utc = ensure_utc(self._clock()) or datetime.now(timezone.utc)
        reported_at = ensure_utc(request.reported_at) or ensure_utc(request.reference_date) or now_utc
        reference_date = ensure_utc(request.reference_date) or ensure_utc(request.reported_at)

        # Idempotent replay check when idempotency_key or identical (source, raw_text, explicit reported_at) repeats
        explicit_reported = ensure_utc(request.reported_at)
        existing_source = find_identical_source(
            db=db,
            source_type=request.source_type,
            source_name=request.source_name,
            raw_text=request.text,
            reported_at=explicit_reported,
            idempotency_key=request.idempotency_key,
        )
        if existing_source is not None:
            return self._build_replay_response(db, existing_source)

        reliability = resolve_source_reliability(request.source_type, request.source_reliability)
        extraction = self._extractor.extract_and_normalize(
            raw_text=request.text,
            reference_date=reference_date,
            context_hint=request.context_hint,
        )

        decisions_out: List[IngestDecisionOut] = []
        notes = list(extraction.notes)

        try:
            source = record_source(
                db=db,
                source_type=request.source_type,
                source_name=request.source_name,
                raw_text=request.text,
                reliability_score=reliability,
                reported_at=reported_at,
                source_reference=request.source_reference,
                idempotency_key=request.idempotency_key,
            )

            for claim in extraction.claims:
                effective_conf, resolved_rel = compute_effective_confidence(
                    extraction_confidence=claim.extraction_confidence,
                    source_type=request.source_type,
                    certainty_level=claim.certainty_level,
                    source_reliability_override=request.source_reliability,
                )
                claim_embedding = self._embedder.embed(claim.summary_text)

                matches = find_candidate_memories(
                    db=db,
                    claim=claim,
                    claim_embedding=claim_embedding,
                    semantic_threshold=self._settings.semantic_candidate_threshold,
                )
                entity = matches.entity or get_or_create_entity(
                    db=db,
                    canonical_name=claim.canonical_entity,
                    display_name=claim.display_entity,
                    entity_type=claim.entity_type,
                    alias=claim.raw_subject,
                )

                claim_snapshot = ClaimSnapshot(
                    canonical_entity=claim.canonical_entity,
                    attribute=claim.canonical_attribute,
                    raw_value=claim.raw_value,
                    normalized_value=claim.canonical_value,
                    previous_normalized_value=claim.previous_canonical_value,
                    context_key=claim.context_key,
                    valid_from=claim.valid_from,
                    valid_to=claim.valid_to,
                    temporal_precision=claim.temporal_precision,
                    is_transition=claim.is_transition,
                    certainty_level=claim.certainty_level,
                    hedging_phrases=claim.hedging_phrases,
                    effective_confidence=effective_conf,
                    source_reliability=resolved_rel,
                    evidence_text=claim.evidence_text,
                    reference_now=reported_at,
                )

                same_ctx_snaps = [
                    _to_memory_snapshot(m, matches.similarity_by_id.get(m.id, 0.0))
                    for m in matches.same_context_active
                ]
                other_ctx_snaps = [
                    _to_memory_snapshot(m, matches.similarity_by_id.get(m.id, 0.0))
                    for m in matches.other_context_active
                ]

                decision = classify_conflict(
                    claim=claim_snapshot,
                    same_context_active=same_ctx_snaps,
                    other_context_active=other_ctx_snaps,
                    thresholds=self._thresholds,
                )

                target_before_mem = (
                    next(
                        (
                            m
                            for m in (matches.same_context_active + matches.other_context_active)
                            if m.id == decision.target_memory_id
                        ),
                        None,
                    )
                    if decision.target_memory_id
                    else None
                )
                target_status_before = target_before_mem.status.value if target_before_mem else None

                previous_embedding: Optional[List[float]] = None
                if (
                    decision.resolution in {ResolutionCategory.INSERT, ResolutionCategory.COEXIST}
                    and claim.is_transition
                    and claim.raw_previous_value
                    and claim.previous_canonical_value
                    and claim.previous_canonical_value != claim.canonical_value
                    and claim.valid_from is not None
                ):
                    prev_summary = (
                        f"{claim.display_entity} [{claim.context_key}] "
                        f"{claim.canonical_attribute} is {claim.raw_previous_value}"
                    )
                    previous_embedding = self._embedder.embed(prev_summary)

                resulting_mem, conflict_rec = apply_classification_decision(
                    db=db,
                    entity=entity,
                    source=source,
                    claim=claim,
                    claim_embedding=claim_embedding,
                    decision=decision,
                    effective_confidence=effective_conf,
                    recorded_at=now_utc,
                    supersede_threshold=self._settings.supersede_confidence_threshold,
                    previous_embedding=previous_embedding,
                )

                explanation = self._build_decision_explanation(
                    db=db,
                    request=request,
                    source=source,
                    claim=claim,
                    matches=matches,
                    target_before=target_before_mem,
                    target_status_before=target_status_before,
                    decision=decision,
                    resulting_mem=resulting_mem,
                    effective_conf=effective_conf,
                    resolved_rel=resolved_rel,
                )
                conflict_rec.incoming_claim_json = {
                    **(conflict_rec.incoming_claim_json or {}),
                    "_decision_explanation": explanation.model_dump(mode="json"),
                }
                db.flush()

                decisions_out.append(
                    IngestDecisionOut(
                        claim=claim,
                        resolution=decision.resolution,
                        resolution_state=decision.resolution_state,
                        detected_relationship=decision.detected_relationship,
                        existing_memory_id=decision.target_memory_id,
                        resulting_memory_id=resulting_mem.id if resulting_mem else None,
                        conflict_record_id=conflict_rec.id,
                        effective_confidence=effective_conf,
                        reasoning_summary=decision.reasoning_summary,
                        rule_trace=decision.rule_trace,
                        explanation=explanation,
                    )
                )

            db.commit()
        except Exception:
            db.rollback()
            raise

        return IngestResponse(
            source_id=source.id,
            idempotent_replay=False,
            decisions=decisions_out,
            ambiguous=extraction.is_ambiguous,
            notes=notes,
        )

    @staticmethod
    def _fmt_interval(vf: Optional[datetime], vt: Optional[datetime]) -> str:
        s = ensure_utc(vf).date().isoformat() if vf else "unknown"
        e = ensure_utc(vt).date().isoformat() if vt else "open"
        return f"[{s}, {e})"

    @classmethod
    def _build_decision_explanation(
        cls,
        db: Session,
        request: IngestRequest,
        source: Source,
        claim: NormalizedClaim,
        matches: CandidateMatchSet,
        target_before: Optional[Memory],
        target_status_before: Optional[str],
        decision,
        resulting_mem: Optional[Memory],
        effective_conf: float,
        resolved_rel: float,
    ) -> DecisionExplanationOut:
        candidates = matches.same_context_active + matches.other_context_active
        matched_refs = [
            MatchedMemoryRefOut(
                memory_id=m.id,
                value=m.value,
                context_key=m.context_key,
                status=m.status,
                semantic_similarity=round(matches.similarity_by_id.get(m.id, 0.0), 4),
                valid_from=ensure_utc(m.valid_from),
                valid_to=ensure_utc(m.valid_to),
            )
            for m in candidates[:6]
        ]

        if target_before is None:
            ctx_cmp = "NO_EXISTING"
            target_ctx = None
            overlap = None
            target_interval = None
        else:
            target_ctx = target_before.context_key
            ctx_cmp = "MATCH" if target_ctx == claim.context_key else "DISTINCT_CONTEXT"
            overlap = intervals_overlap(
                target_before.valid_from,
                target_before.valid_to,
                claim.valid_from,
                claim.valid_to,
            )
            target_interval = cls._fmt_interval(target_before.valid_from, target_before.valid_to)

        created_rels: List[str] = []
        if resulting_mem is not None:
            rels = (
                db.query(MemoryRelationship)
                .filter(
                    (MemoryRelationship.source_memory_id == resulting_mem.id)
                    | (MemoryRelationship.target_memory_id == resulting_mem.id)
                )
                .all()
            )
            created_rels = [f"{r.relation_type.value} ({r.source_memory_id[:8]} -> {r.target_memory_id[:8]})" for r in rels]

        if decision.resolution == ResolutionCategory.SUPERSEDE and target_before is not None:
            transition = (
                f"Existing {target_status_before} -> {target_before.status.value}; "
                f"Incoming -> {resulting_mem.status.value if resulting_mem else 'NONE'}"
            )
        elif decision.resolution == ResolutionCategory.DUPLICATE_MERGE and target_before is not None:
            transition = f"Corroborated existing {target_before.status.value} memory (no duplicate created)"
        elif decision.resolution == ResolutionCategory.REJECT:
            transition = "Incoming claim rejected (not stored in active memory)"
        else:
            transition = f"Incoming -> {resulting_mem.status.value if resulting_mem else 'NONE'}"

        return DecisionExplanationOut(
            matched_memories=matched_refs,
            incoming_context_key=claim.context_key,
            target_context_key=target_ctx,
            context_comparison=ctx_cmp,
            temporal_overlap=overlap,
            incoming_interval=cls._fmt_interval(claim.valid_from, claim.valid_to),
            target_interval=target_interval,
            confidence_components=ConfidenceBreakdownOut(
                extraction_confidence=round(claim.extraction_confidence, 4),
                source_type=request.source_type,
                source_reliability=round(resolved_rel, 4),
                certainty_level=claim.certainty_level,
                certainty_multiplier=CERTAINTY_MULTIPLIERS.get(claim.certainty_level.value, 1.0),
                effective_confidence=round(effective_conf, 4),
                is_calibrated=False,
            ),
            conflict_classification=decision.resolution,
            rule_identifiers=list(decision.rule_trace),
            state_transition=transition,
            created_relationships=created_rels,
            evidence_reference=claim.evidence_text,
            source_name=source.source_name,
            source_id=source.id,
        )

    @staticmethod
    def _build_replay_response(db: Session, source: Source) -> IngestResponse:
        records = (
            db.query(ConflictRecord)
            .filter(
                ConflictRecord.incoming_source_id == source.id,
                ConflictRecord.detected_relationship != "UPSTREAM_DEPENDENCY_CHANGED",
            )
            .order_by(ConflictRecord.created_at.asc())
            .all()
        )
        decisions: List[IngestDecisionOut] = []
        for rec in records:
            claim_payload = dict(rec.incoming_claim_json or {})
            exp_raw = claim_payload.pop("_decision_explanation", None)
            claim = NormalizedClaim.model_validate(claim_payload)
            exp = DecisionExplanationOut.model_validate(exp_raw) if isinstance(exp_raw, dict) else None
            decisions.append(
                IngestDecisionOut(
                    claim=claim,
                    resolution=rec.resolution,
                    resolution_state=rec.resolution_state,
                    detected_relationship=rec.detected_relationship,
                    existing_memory_id=rec.existing_memory_id,
                    resulting_memory_id=rec.incoming_memory_id,
                    conflict_record_id=rec.id,
                    effective_confidence=rec.confidence,
                    reasoning_summary=rec.reasoning_summary,
                    rule_trace=list(rec.rule_trace_json or []),
                    explanation=exp,
                )
            )
        return IngestResponse(
            source_id=source.id,
            idempotent_replay=True,
            decisions=decisions,
            ambiguous=len(decisions) == 0,
            notes=["Idempotent replay: identical source payload was already ingested."],
        )

